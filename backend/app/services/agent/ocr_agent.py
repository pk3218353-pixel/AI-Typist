"""Multimodal OCR agent using Gemini Interactions API function calling.

Sends both the document image and initial OCR result to Gemini, giving it
4 tools to inspect confidence and improve the output within a 5-step cap:
  1. preprocess_image
  2. retry_ocr
  3. flag_words_for_review
  4. export_to_word
"""
import base64
import io
import json
import logging
from dataclasses import dataclass, field
from typing import Any

import httpx
from PIL import Image

from app.config import settings
from app.models.schemas import (
    AgentFlaggedSuggestion,
    AgentStepOut,
    OcrAgentResponse,
    OcrWordOut,
)
from app.services.agent.proofreader import (
    GEMINI_INTERACTIONS_URL,
    ProofreaderError,
    _extract_output_text,
)
from app.services.document.docx_generator import build_docx
from app.services.ocr.base import OcrResult, OcrWord
from app.services.ocr.factory import get_fallback_provider
from app.services.ocr.google_vision import GoogleVisionOCR
from app.services.ocr.tesseract_ocr import TesseractOCR
from app.utils.image_preprocess import preprocess_image_mode

logger = logging.getLogger(__name__)

MAX_AGENT_STEPS = 5
MAX_IMAGE_SIDE = 1600

AGENT_SYSTEM_PROMPT = """You are an autonomous multilingual OCR quality agent for Hindi (Devanagari), English, and Indian regional documents.

You receive the document IMAGE plus the initial OCR text, word count, mean confidence, and low-confidence words.
You have 4 tools and a STRICT limit of 5 steps total.

Tools:
1. `preprocess_image(mode)`: Improve image clarity before retrying OCR (`adaptive_threshold`, `contrast_denoise`, or `upscale_sharpen`).
2. `retry_ocr(engine, languages, psm)`: Re-run OCR on the current (possibly preprocessed) image.
   - `tesseract`: fast CPU OCR (supports optional `psm`: 3=auto, 4=column, 6=uniform block, 11=sparse).
   - `gemini_vision`: accurate multimodal transcription fallback (great for noisy photos, handwriting, or Devanagari matras when Tesseract confidence is low).
   - `easyocr` / `google_vision`: available only if enabled on the server.
3. `flag_words_for_review(words, threshold)`: Flag specific uncertain or misread words (with optional `suggested` correction and short `reason`) for human review.
4. `export_to_word(font_family, reason)`: Build and prepare a Word `.docx` export (`mangal`, `noto-devanagari`, `lohit-devanagari`, or `arial`) once quality is acceptable.

Decision policy based on confidence:
- If initial OCR mean confidence >= 0.88 and there are very few low-confidence words AND the text matches the image cleanly, avoid unnecessary retries — flag any remaining suspect words (if any), optionally call `export_to_word`, and finish with a short summary.
- If mean confidence < 0.85, text is sparse/empty, or you visibly see misread words compared to the image:
  1. First try `preprocess_image` with the most suitable mode for the visual issue (blurry/small → `upscale_sharpen`, uneven lighting/shadows → `adaptive_threshold`, noisy scan → `contrast_denoise`), then `retry_ocr(engine="tesseract")`.
  2. If confidence or visual accuracy is still poor, call `retry_ocr(engine="gemini_vision")`.
  3. Always compare your OCR against the image, call `flag_words_for_review` for any remaining ambiguous words, and optionally call `export_to_word` (use `mangal` for Hindi/Devanagari or `arial` for English-only).
- Never exceed 5 steps. Finish with a concise 1-2 sentence summary describing what you improved and whether the document is ready to review or export."""

AGENT_TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "name": "preprocess_image",
        "description": "Enhance the working document image using OpenCV before retrying OCR.",
        "parameters": {
            "type": "object",
            "properties": {
                "mode": {
                    "type": "string",
                    "enum": ["adaptive_threshold", "contrast_denoise", "upscale_sharpen"],
                    "description": "Preprocessing strategy matched to the image quality issue.",
                }
            },
            "required": ["mode"],
        },
    },
    {
        "type": "function",
        "name": "retry_ocr",
        "description": "Run an OCR engine on the current working image and return new text + confidence stats.",
        "parameters": {
            "type": "object",
            "properties": {
                "engine": {
                    "type": "string",
                    "enum": ["tesseract", "easyocr", "google_vision", "gemini_vision"],
                    "description": "OCR engine to invoke.",
                },
                "languages": {
                    "type": "string",
                    "description": "Comma-separated language codes, e.g. 'hin,eng'.",
                },
                "psm": {
                    "type": "integer",
                    "description": "Optional Tesseract page segmentation mode (e.g. 3, 4, 6, 11).",
                },
            },
            "required": ["engine"],
        },
    },
    {
        "type": "function",
        "name": "flag_words_for_review",
        "description": "Flag uncertain or potentially misread words for human review in the editor.",
        "parameters": {
            "type": "object",
            "properties": {
                "words": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "text": {"type": "string"},
                            "suggested": {"type": "string"},
                            "reason": {"type": "string"},
                        },
                        "required": ["text"],
                    },
                    "description": "Words that should be highlighted for human verification.",
                },
                "threshold": {
                    "type": "number",
                    "description": "Optional confidence threshold (0.0-1.0) below which words stay flagged.",
                },
            },
            "required": ["words"],
        },
    },
    {
        "type": "function",
        "name": "export_to_word",
        "description": "Prepare a downloadable .docx Word export from the current OCR result.",
        "parameters": {
            "type": "object",
            "properties": {
                "font_family": {
                    "type": "string",
                    "enum": ["mangal", "noto-devanagari", "lohit-devanagari", "arial"],
                    "description": "Font family for the exported Word document.",
                },
                "reason": {
                    "type": "string",
                    "description": "Short reason why this export is ready.",
                },
            },
            "required": ["font_family"],
        },
    },
]


def _ocr_stats(result: OcrResult, threshold: float) -> tuple[float, int]:
    """Return (mean_confidence, low_confidence_count) for an OcrResult."""
    if not result.words:
        return 0.0, 0
    mean_conf = sum(w.confidence for w in result.words) / len(result.words)
    low_count = sum(1 for w in result.words if w.confidence < threshold)
    return round(mean_conf, 4), low_count


def _encode_image_for_gemini(image_bytes: bytes, mime_type: str | None) -> tuple[str, str]:
    """Resize huge images down to MAX_IMAGE_SIDE and base64-encode for inline upload."""
    safe_mime = mime_type if mime_type and mime_type.startswith("image/") else "image/png"
    try:
        with Image.open(io.BytesIO(image_bytes)) as img:
            if max(img.size) > MAX_IMAGE_SIDE or len(image_bytes) > 2_000_000:
                img = img.convert("RGB")
                img.thumbnail((MAX_IMAGE_SIDE, MAX_IMAGE_SIDE))
                buf = io.BytesIO()
                img.save(buf, format="JPEG", quality=82)
                return base64.b64encode(buf.getvalue()).decode("ascii"), "image/jpeg"
    except Exception:
        pass
    return base64.b64encode(image_bytes).decode("ascii"), safe_mime


def _ocr_result_to_docx_payload(
    result: OcrResult,
    font_family: str,
    flagged_texts: set[str],
    threshold: float,
) -> dict[str, Any]:
    """Convert an OcrResult into the dict format expected by build_docx()."""
    lines: dict[int, list[OcrWord]] = {}
    for word in result.words:
        lines.setdefault(word.line_index, []).append(word)

    blocks: list[dict[str, Any]] = []
    for line_num in sorted(lines):
        line_words = lines[line_num]
        runs = []
        for idx, word in enumerate(line_words):
            suffix = " " if idx < len(line_words) - 1 else ""
            is_uncertain = (
                word.confidence < threshold or word.text.strip() in flagged_texts
            )
            runs.append(
                {
                    "text": f"{word.text}{suffix}",
                    "bold": False,
                    "italic": False,
                    "underline": False,
                    "fontSize": 14,
                    "uncertain": is_uncertain,
                }
            )
        blocks.append({"type": "paragraph", "align": "left", "runs": runs})

    if not blocks and result.full_text.strip():
        for line in result.full_text.splitlines():
            blocks.append(
                {
                    "type": "paragraph",
                    "align": "left",
                    "runs": [{"text": line, "fontSize": 14, "uncertain": False}],
                }
            )

    return {"fontFamily": font_family, "blocks": blocks}


async def _call_gemini_interactions(body: dict[str, Any]) -> dict[str, Any]:
    """POST to Gemini stable v1 Interactions API with unified error mapping."""
    headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": settings.GEMINI_API_KEY or "",
    }
    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.post(GEMINI_INTERACTIONS_URL, headers=headers, json=body)
    except httpx.TimeoutException as exc:
        raise ProofreaderError(504, "Gemini agent request timed out. Please try again.") from exc
    except httpx.HTTPError as exc:
        raise ProofreaderError(502, "Could not reach Gemini API. Please try again.") from exc

    if response.status_code == 429:
        raise ProofreaderError(
            429,
            "Gemini free-tier rate limit reached. Please wait a moment and try again.",
        )
    if response.status_code >= 400:
        logger.warning("Gemini API returned %s: %s", response.status_code, response.text[:300])
        raise ProofreaderError(
            502,
            f"Gemini API error (HTTP {response.status_code}). Check GEMINI_API_KEY and model settings.",
        )

    try:
        return response.json()
    except ValueError as exc:
        raise ProofreaderError(502, "Gemini returned invalid JSON.") from exc


async def _run_gemini_vision_ocr(
    image_bytes: bytes,
    mime_type: str | None,
    languages: str,
) -> OcrResult:
    """Use Gemini Vision directly as a lightweight OCR fallback engine."""
    b64, safe_mime = _encode_image_for_gemini(image_bytes, mime_type)
    prompt = (
        f"Transcribe ALL visible text in this document image accurately in its original script "
        f"(languages hint: {languages}). Preserve line breaks. Return plain text only — no "
        f"markdown fences, no commentary."
    )
    body = {
        "model": settings.GEMINI_MODEL,
        "input": [
            {"type": "text", "text": prompt},
            {"type": "image", "data": b64, "mime_type": safe_mime},
        ],
        "store": False,
        "generation_config": {"temperature": 0.0},
    }
    data = await _call_gemini_interactions(body)
    text = _extract_output_text(data).strip()

    words: list[OcrWord] = []
    for line_idx, line in enumerate(text.splitlines()):
        for token in line.split():
            words.append(
                OcrWord(
                    text=token,
                    confidence=0.92,
                    bbox=None,
                    line_index=line_idx,
                )
            )
    return OcrResult(words=words, full_text=text, provider="gemini_vision")


@dataclass
class AgentState:
    """Mutable working state across the bounded 5-step tool loop."""

    original_image_bytes: bytes
    working_image_bytes: bytes
    mime_type: str | None
    languages: str
    threshold: float
    current_result: OcrResult
    flagged_suggestions: list[AgentFlaggedSuggestion] = field(default_factory=list)
    flagged_texts: set[str] = field(default_factory=set)
    export_ready: bool = False
    export_font_family: str = "mangal"
    export_docx_base64: str | None = None
    steps: list[AgentStepOut] = field(default_factory=list)


async def _execute_tool(
    state: AgentState,
    name: str,
    arguments: dict[str, Any],
) -> tuple[dict[str, Any], str]:
    """Execute one agent-selected tool and return (json_result, human_summary)."""
    if name == "preprocess_image":
        mode = str(arguments.get("mode", "adaptive_threshold"))
        if mode not in {"adaptive_threshold", "contrast_denoise", "upscale_sharpen"}:
            mode = "adaptive_threshold"
        state.working_image_bytes = preprocess_image_mode(state.original_image_bytes, mode=mode)
        summary = f"Preprocessed image with {mode}"
        return (
            {
                "ok": True,
                "mode": mode,
                "size_bytes": len(state.working_image_bytes),
            },
            summary,
        )

    if name == "retry_ocr":
        engine = str(arguments.get("engine", "tesseract")).lower()
        langs_raw = str(arguments.get("languages") or state.languages)
        lang_list = [l.strip() for l in langs_raw.split(",") if l.strip()]
        psm = arguments.get("psm")
        psm_int = int(psm) if isinstance(psm, (int, float)) else None

        try:
            if engine == "tesseract":
                new_result = TesseractOCR().extract(
                    state.working_image_bytes, lang_list, psm=psm_int
                )
            elif engine == "easyocr":
                if not settings.ENABLE_EASYOCR_FALLBACK:
                    return (
                        {
                            "ok": False,
                            "error": "EasyOCR fallback is disabled on this server (low-RAM config). Try preprocess_image + tesseract, or gemini_vision.",
                        },
                        "Skipped easyocr (disabled on server)",
                    )
                new_result = get_fallback_provider().extract(state.working_image_bytes, lang_list)
            elif engine == "google_vision":
                if not settings.USE_GOOGLE_VISION:
                    return (
                        {
                            "ok": False,
                            "error": "Google Vision is disabled on this server. Try gemini_vision or tesseract.",
                        },
                        "Skipped google_vision (disabled on server)",
                    )
                new_result = GoogleVisionOCR().extract(state.working_image_bytes, lang_list)
            elif engine == "gemini_vision":
                new_result = await _run_gemini_vision_ocr(
                    state.working_image_bytes, state.mime_type, langs_raw
                )
            else:
                return (
                    {"ok": False, "error": f"Unknown OCR engine: {engine}"},
                    f"Unknown engine: {engine}",
                )
        except Exception as exc:
            logger.warning("retry_ocr(%s) failed: %s", engine, exc)
            return (
                {"ok": False, "error": f"Engine '{engine}' failed: {exc}"},
                f"retry_ocr({engine}) failed",
            )

        old_mean, _ = _ocr_stats(state.current_result, state.threshold)
        new_mean, new_low = _ocr_stats(new_result, state.threshold)
        kept_new = False
        # Keep the new OCR if it improved confidence or replaced empty output.
        if new_result.words and (
            not state.current_result.words or new_mean >= old_mean or engine == "gemini_vision"
        ):
            state.current_result = new_result
            kept_new = True

        summary = (
            f"Retried OCR with {engine}: {len(new_result.words)} words, "
            f"{round(new_mean * 100)}% avg conf"
            + (" (kept)" if kept_new else " (kept previous)")
        )
        return (
            {
                "ok": True,
                "engine": engine,
                "kept": kept_new,
                "word_count": len(new_result.words),
                "mean_confidence": new_mean,
                "low_confidence_count": new_low,
                "full_text_preview": new_result.full_text[:1500],
            },
            summary,
        )

    if name == "flag_words_for_review":
        raw_threshold = arguments.get("threshold")
        if isinstance(raw_threshold, (int, float)):
            state.threshold = max(0.0, min(1.0, float(raw_threshold)))

        added = 0
        for entry in arguments.get("words", []) or []:
            text = str(entry.get("text", "")).strip()
            if not text:
                continue
            suggested = str(entry.get("suggested", "")).strip()
            reason = str(entry.get("reason", "")).strip()
            if text not in state.flagged_texts:
                state.flagged_texts.add(text)
                state.flagged_suggestions.append(
                    AgentFlaggedSuggestion(text=text, suggested=suggested, reason=reason)
                )
                added += 1

        summary = f"Flagged {added} word(s) for review (threshold {round(state.threshold * 100)}%)"
        return (
            {
                "ok": True,
                "newly_flagged": added,
                "total_flagged_custom": len(state.flagged_texts),
                "threshold": state.threshold,
            },
            summary,
        )

    if name == "export_to_word":
        font_family = str(arguments.get("font_family", "mangal"))
        if font_family not in {"mangal", "noto-devanagari", "lohit-devanagari", "arial"}:
            font_family = "mangal"
        payload = _ocr_result_to_docx_payload(
            state.current_result, font_family, state.flagged_texts, state.threshold
        )
        docx_bytes = build_docx(payload)
        state.export_ready = True
        state.export_font_family = font_family
        state.export_docx_base64 = base64.b64encode(docx_bytes).decode("ascii")
        summary = f"Prepared Word .docx export ({font_family}, {len(docx_bytes)} bytes)"
        return (
            {
                "ok": True,
                "ready": True,
                "font_family": font_family,
                "byte_size": len(docx_bytes),
            },
            summary,
        )

    return {"ok": False, "error": f"Unknown tool: {name}"}, f"Unknown tool: {name}"


def _build_initial_prompt(state: AgentState, max_steps: int) -> str:
    mean_conf, low_count = _ocr_stats(state.current_result, state.threshold)
    low_words = [
        {"text": w.text, "confidence": round(w.confidence, 3), "line_index": w.line_index}
        for w in state.current_result.words
        if w.confidence < state.threshold
    ][:40]
    return json.dumps(
        {
            "max_steps": max_steps,
            "languages": state.languages,
            "initial_provider": state.current_result.provider,
            "word_count": len(state.current_result.words),
            "mean_confidence": mean_conf,
            "confidence_threshold": state.threshold,
            "low_confidence_count": low_count,
            "low_confidence_words": low_words,
            "full_text": state.current_result.full_text[:3000],
            "server_capabilities": {
                "tesseract": True,
                "gemini_vision": True,
                "easyocr": settings.ENABLE_EASYOCR_FALLBACK,
                "google_vision": settings.USE_GOOGLE_VISION,
            },
        },
        ensure_ascii=False,
    )


async def run_ocr_agent(
    image_bytes: bytes,
    mime_type: str | None,
    initial_result: OcrResult,
    languages: str = "hin,eng",
    max_steps: int = MAX_AGENT_STEPS,
) -> OcrAgentResponse:
    """Run the multimodal tool-calling OCR agent with a strict step limit."""
    if not settings.USE_GEMINI_PROOFREAD:
        raise ProofreaderError(503, "AI agent is disabled on the server.")
    if not settings.GEMINI_API_KEY:
        raise ProofreaderError(
            503,
            "GEMINI_API_KEY is not configured on the server. Add it in Render environment variables to enable the AI OCR Agent.",
        )

    capped_steps = max(1, min(MAX_AGENT_STEPS, int(max_steps)))
    threshold = settings.OCR_CONFIDENCE_THRESHOLD
    initial_mean, initial_low = _ocr_stats(initial_result, threshold)

    state = AgentState(
        original_image_bytes=image_bytes,
        working_image_bytes=image_bytes,
        mime_type=mime_type,
        languages=languages,
        threshold=threshold,
        current_result=initial_result,
    )

    img_b64, safe_mime = _encode_image_for_gemini(image_bytes, mime_type)
    next_input: Any = [
        {"type": "text", "text": _build_initial_prompt(state, capped_steps)},
        {"type": "image", "data": img_b64, "mime_type": safe_mime},
    ]
    previous_id: str | None = None
    final_summary = ""
    steps_used = 0

    for _ in range(capped_steps):
        body: dict[str, Any] = {
            "model": settings.GEMINI_MODEL,
            "system_instruction": AGENT_SYSTEM_PROMPT,
            "input": next_input,
            "tools": AGENT_TOOLS,
            "store": True,  # Required for previous_interaction_id in tool-calling loops.
            "generation_config": {"temperature": 0.1},
        }
        if previous_id:
            body["previous_interaction_id"] = previous_id

        data = await _call_gemini_interactions(body)
        previous_id = data.get("id")
        response_steps = data.get("steps", []) or []

        function_calls = [s for s in response_steps if s.get("type") == "function_call"]
        if not function_calls:
            try:
                final_summary = _extract_output_text(data).strip()
            except ValueError:
                final_summary = ""
            break

        function_results: list[dict[str, Any]] = []
        for fc in function_calls:
            if steps_used >= capped_steps:
                break
            steps_used += 1
            fc_name = str(fc.get("name", ""))
            fc_args = fc.get("arguments") if isinstance(fc.get("arguments"), dict) else {}
            result_obj, result_summary = await _execute_tool(state, fc_name, fc_args)
            mean_after, _ = _ocr_stats(state.current_result, state.threshold)
            state.steps.append(
                AgentStepOut(
                    step=steps_used,
                    action=fc_name,
                    arguments=fc_args,
                    result_summary=result_summary,
                    mean_confidence=mean_after,
                )
            )
            function_results.append(
                {
                    "type": "function_result",
                    "name": fc_name,
                    "call_id": fc.get("id", ""),
                    "result": [{"type": "text", "text": json.dumps(result_obj, ensure_ascii=False)}],
                }
            )

        if steps_used >= capped_steps or not function_results:
            break
        next_input = function_results

    final_mean, final_low = _ocr_stats(state.current_result, state.threshold)
    if not final_summary:
        final_summary = (
            f"Completed {steps_used} step(s): {initial_result.provider} "
            f"({round(initial_mean * 100)}%) → {state.current_result.provider} "
            f"({round(final_mean * 100)}%)."
        )

    words_out = [
        OcrWordOut(
            text=w.text,
            confidence=w.confidence,
            uncertain=(w.confidence < state.threshold or w.text.strip() in state.flagged_texts),
            line_index=w.line_index,
        )
        for w in state.current_result.words
    ]

    return OcrAgentResponse(
        provider="gemini",
        model=settings.GEMINI_MODEL,
        max_steps=capped_steps,
        steps_used=steps_used,
        threshold=state.threshold,
        initial_provider=initial_result.provider,
        initial_mean_confidence=initial_mean,
        initial_low_confidence_count=initial_low,
        final_provider=state.current_result.provider,
        final_mean_confidence=final_mean,
        final_low_confidence_count=final_low,
        full_text=state.current_result.full_text,
        words=words_out,
        flagged_suggestions=state.flagged_suggestions,
        export_ready=state.export_ready,
        export_font_family=state.export_font_family,
        export_docx_base64=state.export_docx_base64,
        summary=final_summary,
        steps=state.steps,
    )
