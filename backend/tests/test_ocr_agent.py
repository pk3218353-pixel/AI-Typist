"""Unit tests for the multimodal 5-step Gemini OCR tool-calling agent."""
import asyncio
import io
import json

import httpx
import pytest
from PIL import Image

from app.config import settings
from app.services.agent import ocr_agent
from app.services.agent.ocr_agent import MAX_AGENT_STEPS, run_ocr_agent
from app.services.agent.proofreader import ProofreaderError
from app.services.ocr.base import OcrResult, OcrWord


def _tiny_png_bytes() -> bytes:
    img = Image.new("RGB", (64, 32), color=(255, 255, 255))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _low_conf_ocr() -> OcrResult:
    return OcrResult(
        words=[
            OcrWord(text="दस्तावज", confidence=0.52, line_index=0),
            OcrWord(text="revlew", confidence=0.49, line_index=0),
        ],
        full_text="दस्तावज revlew",
        provider="tesseract",
    )


def test_agent_executes_tools_and_returns_trace_and_docx(monkeypatch):
    monkeypatch.setattr(settings, "USE_GEMINI_PROOFREAD", True)
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(settings, "GEMINI_MODEL", "gemini-3.5-flash-lite")

    call_log: list[dict] = []
    turn_idx = {"i": 0}

    responses = [
        # Turn 1: agent asks to preprocess the image
        {
            "id": "int_1",
            "status": "requires_action",
            "steps": [
                {
                    "type": "function_call",
                    "id": "fc_1",
                    "name": "preprocess_image",
                    "arguments": {"mode": "contrast_denoise"},
                }
            ],
        },
        # Turn 2: agent retries OCR with gemini_vision
        {
            "id": "int_2",
            "status": "requires_action",
            "steps": [
                {
                    "type": "function_call",
                    "id": "fc_2",
                    "name": "retry_ocr",
                    "arguments": {"engine": "gemini_vision", "languages": "hin,eng"},
                }
            ],
        },
        # Turn 3: agent flags one ambiguous word and prepares Word export
        {
            "id": "int_3",
            "status": "requires_action",
            "steps": [
                {
                    "type": "function_call",
                    "id": "fc_3",
                    "name": "flag_words_for_review",
                    "arguments": {
                        "words": [
                            {
                                "text": "दस्तावेज़",
                                "suggested": "दस्तावेज़",
                                "reason": "verify nukta mark",
                            }
                        ],
                        "threshold": 0.8,
                    },
                },
                {
                    "type": "function_call",
                    "id": "fc_4",
                    "name": "export_to_word",
                    "arguments": {"font_family": "mangal", "reason": "ready for review"},
                },
            ],
        },
        # Turn 4: agent finishes with final summary
        {
            "id": "int_4",
            "status": "completed",
            "steps": [
                {
                    "type": "model_output",
                    "content": [
                        {
                            "type": "text",
                            "text": "Preprocessed image, retried with gemini_vision, flagged 1 word, and prepared .docx export.",
                        }
                    ],
                }
            ],
        },
    ]

    async def fake_post(body: dict) -> dict:
        call_log.append(body)
        # Check if this is the inner gemini_vision transcription call (no tools)
        if "tools" not in body:
            return {
                "steps": [
                    {
                        "type": "model_output",
                        "content": [{"type": "text", "text": "दस्तावेज़ review"}],
                    }
                ]
            }
        idx = turn_idx["i"]
        turn_idx["i"] += 1
        return responses[idx]

    monkeypatch.setattr(ocr_agent, "_call_gemini_interactions", fake_post)

    res = asyncio.run(
        run_ocr_agent(
            image_bytes=_tiny_png_bytes(),
            mime_type="image/png",
            initial_result=_low_conf_ocr(),
            languages="hin,eng",
            max_steps=5,
        )
    )

    # First agent call sends both text + inline image + 4 tools
    first_call = call_log[0]
    assert first_call["store"] is True
    assert any(part.get("type") == "image" for part in first_call["input"])
    assert {t["name"] for t in first_call["tools"]} == {
        "preprocess_image",
        "retry_ocr",
        "flag_words_for_review",
        "export_to_word",
    }

    assert res.max_steps == 5
    assert res.steps_used == 4
    assert [s.action for s in res.steps] == [
        "preprocess_image",
        "retry_ocr",
        "flag_words_for_review",
        "export_to_word",
    ]
    assert res.initial_provider == "tesseract"
    assert res.final_provider == "gemini_vision"
    assert res.final_mean_confidence > res.initial_mean_confidence
    assert res.full_text == "दस्तावेज़ review"
    assert res.export_ready is True
    assert res.export_docx_base64 is not None
    assert len(res.flagged_suggestions) == 1
    assert "gemini_vision" in res.summary


def test_agent_enforces_five_step_limit(monkeypatch):
    monkeypatch.setattr(settings, "USE_GEMINI_PROOFREAD", True)
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "test-key")

    counter = {"n": 0}

    async def always_call_preprocess(body: dict) -> dict:
        counter["n"] += 1
        return {
            "id": f"int_{counter['n']}",
            "status": "requires_action",
            "steps": [
                {
                    "type": "function_call",
                    "id": f"fc_{counter['n']}",
                    "name": "preprocess_image",
                    "arguments": {"mode": "adaptive_threshold"},
                }
            ],
        }

    monkeypatch.setattr(ocr_agent, "_call_gemini_interactions", always_call_preprocess)

    res = asyncio.run(
        run_ocr_agent(
            image_bytes=_tiny_png_bytes(),
            mime_type="image/png",
            initial_result=_low_conf_ocr(),
            languages="hin,eng",
            max_steps=99,  # should be capped at MAX_AGENT_STEPS (5)
        )
    )

    assert res.max_steps == MAX_AGENT_STEPS == 5
    assert res.steps_used == 5
    assert len(res.steps) == 5


def test_agent_skips_easyocr_when_disabled(monkeypatch):
    monkeypatch.setattr(settings, "USE_GEMINI_PROOFREAD", True)
    monkeypatch.setattr(settings, "ENABLE_EASYOCR_FALLBACK", False)
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "test-key")

    turn = {"i": 0}

    async def fake_post(body: dict) -> dict:
        turn["i"] += 1
        if turn["i"] == 1:
            return {
                "id": "int_1",
                "steps": [
                    {
                        "type": "function_call",
                        "id": "fc_1",
                        "name": "retry_ocr",
                        "arguments": {"engine": "easyocr"},
                    }
                ],
            }
        # Confirm error message was returned to the model in function_result
        result_text = body["input"][0]["result"][0]["text"]
        assert "disabled" in json.loads(result_text)["error"].lower()
        return {
            "id": "int_2",
            "steps": [
                {
                    "type": "model_output",
                    "content": [{"type": "text", "text": "EasyOCR disabled; kept Tesseract output."}],
                }
            ],
        }

    monkeypatch.setattr(ocr_agent, "_call_gemini_interactions", fake_post)

    res = asyncio.run(
        run_ocr_agent(
            image_bytes=_tiny_png_bytes(),
            mime_type="image/png",
            initial_result=_low_conf_ocr(),
            languages="hin,eng",
        )
    )
    assert res.steps_used == 1
    assert "disabled" in res.steps[0].result_summary.lower()


def test_agent_missing_key_raises_503(monkeypatch):
    monkeypatch.setattr(settings, "USE_GEMINI_PROOFREAD", True)
    monkeypatch.setattr(settings, "GEMINI_API_KEY", None)

    with pytest.raises(ProofreaderError) as exc:
        asyncio.run(
            run_ocr_agent(
                image_bytes=_tiny_png_bytes(),
                mime_type="image/png",
                initial_result=_low_conf_ocr(),
            )
        )
    assert exc.value.status_code == 503
