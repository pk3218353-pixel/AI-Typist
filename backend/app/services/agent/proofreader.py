"""OCR proofreading & cleanup agent backed by the Google Gemini Interactions API.

Uses httpx (already installed) against Gemini's stable v1 /interactions endpoint
with structured JSON output so Render free-tier builds stay lightweight.
"""
import json
import logging

import httpx

from app.config import settings
from app.models.schemas import (
    ProofreadRequest,
    ProofreadResponse,
    TextEditSuggestion,
    WordSuggestion,
)

logger = logging.getLogger(__name__)

GEMINI_INTERACTIONS_URL = "https://generativelanguage.googleapis.com/v1/interactions"

SYSTEM_PROMPT = """You are an expert multilingual OCR proofreading agent specializing in Hindi (Devanagari), English, and Indian regional scripts.

Your job is to inspect OCR output and propose accurate, minimal corrections for a human reviewer to approve or reject.

Rules:
1. Review each flagged low-confidence word using surrounding sentence context.
   - Return an entry in `word_suggestions` ONLY if a correction is genuinely needed.
   - Keep `word_id` and `original` EXACTLY as provided in the input list.
   - Fix OCR mistakes such as misread Devanagari matras, conjuncts, visually similar characters (e.g., ब/व, म/भ, घ/ध, र/द, 0/O, 1/l/I), and garbled words.
2. Check the full text for clear OCR errors outside the flagged words (broken punctuation, stray OCR symbols, missing/extra spaces, split or merged words, obvious typos).
   - Return each as an entry in `text_edits` with the exact short snippet `original` as it appears in `full_text`, its `suggested` replacement, and a concise `reason`.
   - Avoid stylistic rewrites or changing meaning; keep edits minimal and faithful to the source.
3. Preserve the original language and script of each word (never translate Hindi into English or vice versa).
4. Set `confidence` between 0.0 and 1.0 reflecting how sure you are about the correction.
5. Keep `reason` short (under 12 words) and clear for a human reviewer.
6. Write a one-sentence `summary` of what you found."""

RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "word_suggestions": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "word_id": {"type": "string"},
                    "original": {"type": "string"},
                    "suggested": {"type": "string"},
                    "reason": {"type": "string"},
                    "confidence": {"type": "number"},
                },
                "required": ["word_id", "original", "suggested", "reason", "confidence"],
            },
        },
        "text_edits": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "original": {"type": "string"},
                    "suggested": {"type": "string"},
                    "reason": {"type": "string"},
                },
                "required": ["original", "suggested", "reason"],
            },
        },
        "summary": {"type": "string"},
    },
    "required": ["word_suggestions", "text_edits", "summary"],
}


class ProofreaderError(Exception):
    """Domain error with an HTTP status code for clean API responses."""

    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def _build_user_prompt(payload: ProofreadRequest) -> str:
    flagged = [
        {
            "word_id": w.word_id,
            "text": w.text.strip(),
            "confidence": round(w.confidence, 3),
            "line_index": w.line_index,
        }
        for w in payload.words
        if w.text.strip()
    ]
    return json.dumps(
        {
            "languages": payload.languages,
            "full_text": payload.full_text,
            "flagged_low_confidence_words": flagged,
        },
        ensure_ascii=False,
    )


def _filter_suggestions(
    raw: dict,
    payload: ProofreadRequest,
) -> ProofreadResponse:
    """Validate and prune model output so only real, grounded edits reach the UI."""
    allowed_words = {w.word_id: w.text.strip() for w in payload.words if w.text.strip()}
    seen_ids: set[str] = set()
    word_suggestions: list[WordSuggestion] = []

    for item in raw.get("word_suggestions", []):
        word_id = str(item.get("word_id", ""))
        if word_id not in allowed_words or word_id in seen_ids:
            continue
        original = allowed_words[word_id]
        suggested = str(item.get("suggested", "")).strip()
        if not suggested or suggested == original:
            continue
        conf = float(item.get("confidence", 0.0))
        conf = max(0.0, min(1.0, conf))
        seen_ids.add(word_id)
        word_suggestions.append(
            WordSuggestion(
                word_id=word_id,
                original=original,
                suggested=suggested,
                reason=str(item.get("reason", "")).strip(),
                confidence=conf,
            )
        )

    text_edits: list[TextEditSuggestion] = []
    seen_edits: set[tuple[str, str]] = set()
    for item in raw.get("text_edits", []):
        original = str(item.get("original", ""))
        suggested = str(item.get("suggested", ""))
        if not original.strip() or original == suggested:
            continue
        if original not in payload.full_text:
            continue
        key = (original, suggested)
        if key in seen_edits:
            continue
        seen_edits.add(key)
        text_edits.append(
            TextEditSuggestion(
                original=original,
                suggested=suggested,
                reason=str(item.get("reason", "")).strip(),
            )
        )

    summary = str(raw.get("summary", "")).strip()
    if not summary:
        if word_suggestions or text_edits:
            summary = (
                f"Suggested {len(word_suggestions)} flagged word fix(es) "
                f"and {len(text_edits)} text cleanup(s)."
            )
        else:
            summary = "No obvious OCR errors found."

    return ProofreadResponse(
        provider="gemini",
        model=settings.GEMINI_MODEL,
        word_suggestions=word_suggestions,
        text_edits=text_edits,
        summary=summary,
    )


def _extract_output_text(data: dict) -> str:
    """Extract concatenated text from trailing model_output steps of an Interaction."""
    steps = data.get("steps")
    if not isinstance(steps, list):
        raise ValueError("Missing steps in Interaction response")

    chunks: list[str] = []
    for step in reversed(steps):
        if step.get("type") != "model_output":
            if chunks:
                break
            continue
        for item in step.get("content", []):
            if item.get("type") == "text" and isinstance(item.get("text"), str):
                chunks.append(item["text"])
        if chunks:
            break

    if not chunks:
        raise ValueError("No text output found in Interaction response")
    return "".join(chunks)


async def proofread_ocr(payload: ProofreadRequest) -> ProofreadResponse:
    """Call Gemini Interactions API to propose OCR proofreading corrections."""
    if not settings.USE_GEMINI_PROOFREAD:
        raise ProofreaderError(503, "AI proofreading is disabled on the server.")
    if not settings.GEMINI_API_KEY:
        raise ProofreaderError(
            503,
            "GEMINI_API_KEY is not configured on the server. Add it in Render environment variables to enable AI Proofreading.",
        )
    if not payload.full_text.strip() and not payload.words:
        return ProofreadResponse(
            provider="gemini",
            model=settings.GEMINI_MODEL,
            summary="No text to proofread.",
        )

    body = {
        "model": settings.GEMINI_MODEL,
        "system_instruction": SYSTEM_PROMPT,
        "input": _build_user_prompt(payload),
        "store": False,
        "generation_config": {"temperature": 0.1},
        "response_format": {
            "type": "text",
            "mime_type": "application/json",
            "schema": RESPONSE_SCHEMA,
        },
    }
    headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": settings.GEMINI_API_KEY,
    }

    try:
        async with httpx.AsyncClient(timeout=45.0) as client:
            response = await client.post(GEMINI_INTERACTIONS_URL, headers=headers, json=body)
    except httpx.TimeoutException as exc:
        logger.warning("Gemini proofreading request timed out: %s", exc)
        raise ProofreaderError(504, "AI proofreading timed out. Please try again.") from exc
    except httpx.HTTPError as exc:
        logger.warning("Gemini HTTP error: %s", exc)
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
        data = response.json()
        text = _extract_output_text(data)
        parsed = json.loads(text)
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        logger.warning("Unexpected Gemini response payload: %s", exc)
        raise ProofreaderError(502, "Gemini returned an unexpected response format.") from exc

    return _filter_suggestions(parsed, payload)
