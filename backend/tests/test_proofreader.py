"""Unit tests for the Gemini OCR proofreading agent."""
import asyncio
import json

import httpx
import pytest
from fastapi import HTTPException

from app.api.routes_agent import get_agent_status, proofread_document
from app.config import settings
from app.models.schemas import ProofreadRequest, ProofreadWordIn
from app.services.agent import proofreader
from app.services.agent.proofreader import (
    ProofreaderError,
    _filter_suggestions,
    proofread_ocr,
)


def _sample_request() -> ProofreadRequest:
    return ProofreadRequest(
        full_text="यह एक सस्ता दस्तावेज है ।",
        words=[
            ProofreadWordIn(word_id="0-2", text="सस्ता", confidence=0.62, line_index=0),
            ProofreadWordIn(word_id="0-3", text="दस्तावेज", confidence=0.58, line_index=0),
        ],
        languages="hin,eng",
    )


def test_filter_suggestions_prunes_invalid_and_noop():
    req = _sample_request()
    raw = {
        "word_suggestions": [
            {
                "word_id": "0-2",
                "original": "सस्ता",
                "suggested": "सही",
                "reason": "context fix",
                "confidence": 1.4,  # should clamp to 1.0
            },
            {
                "word_id": "0-3",
                "original": "दस्तावेज",
                "suggested": "दस्तावेज",  # no-op, should drop
                "reason": "unchanged",
                "confidence": 0.9,
            },
            {
                "word_id": "99-9",  # unknown word_id, should drop
                "original": "fake",
                "suggested": "real",
                "reason": "hallucinated",
                "confidence": 0.5,
            },
        ],
        "text_edits": [
            {"original": "है ।", "suggested": "है।", "reason": "extra space before purna viram"},
            {"original": "missing snippet", "suggested": "fixed", "reason": "not in text"},
            {"original": "है", "suggested": "है", "reason": "no-op"},
        ],
        "summary": "",
    }

    res = _filter_suggestions(raw, req)
    assert len(res.word_suggestions) == 1
    assert res.word_suggestions[0].word_id == "0-2"
    assert res.word_suggestions[0].suggested == "सही"
    assert res.word_suggestions[0].confidence == 1.0
    assert len(res.text_edits) == 1
    assert res.text_edits[0].original == "है ।"
    assert res.text_edits[0].suggested == "है।"
    assert "1 flagged word fix" in res.summary


def test_missing_api_key_returns_503(monkeypatch):
    monkeypatch.setattr(settings, "USE_GEMINI_PROOFREAD", True)
    monkeypatch.setattr(settings, "GEMINI_API_KEY", None)

    with pytest.raises(HTTPException) as exc:
        asyncio.run(proofread_document(_sample_request()))

    assert exc.value.status_code == 503
    assert "GEMINI_API_KEY" in exc.value.detail


def test_proofread_ocr_calls_gemini_and_returns_suggestions(monkeypatch):
    monkeypatch.setattr(settings, "USE_GEMINI_PROOFREAD", True)
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(settings, "GEMINI_MODEL", "gemini-3.5-flash-lite")

    captured: dict = {}

    class FakeAsyncClient:
        def __init__(self, timeout: float) -> None:
            captured["timeout"] = timeout

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, url: str, headers: dict, json: dict):
            captured["url"] = url
            captured["headers"] = headers
            captured["body"] = json
            payload = {
                "object": "interaction",
                "status": "completed",
                "steps": [
                    {
                        "type": "model_output",
                        "content": [
                            {
                                "type": "text",
                                "text": _json_dumps(
                                    {
                                        "word_suggestions": [
                                            {
                                                "word_id": "0-2",
                                                "original": "सस्ता",
                                                "suggested": "सटीक",
                                                "reason": "misread Devanagari characters",
                                                "confidence": 0.91,
                                            }
                                        ],
                                        "text_edits": [
                                            {
                                                "original": "है ।",
                                                "suggested": "है।",
                                                "reason": "remove space before purna viram",
                                            }
                                        ],
                                        "summary": "Found 1 word fix and 1 spacing fix.",
                                    }
                                ),
                            }
                        ],
                    }
                ],
            }
            return httpx.Response(200, json=payload)

    monkeypatch.setattr(proofreader.httpx, "AsyncClient", FakeAsyncClient)

    result = asyncio.run(proofread_ocr(_sample_request()))

    assert captured["headers"]["x-goog-api-key"] == "test-key"
    assert captured["url"] == "https://generativelanguage.googleapis.com/v1/interactions"
    assert captured["body"]["model"] == "gemini-3.5-flash-lite"
    assert captured["body"]["store"] is False
    assert captured["body"]["response_format"]["mime_type"] == "application/json"
    assert result.provider == "gemini"
    assert len(result.word_suggestions) == 1
    assert result.word_suggestions[0].suggested == "सटीक"
    assert len(result.text_edits) == 1
    assert result.summary == "Found 1 word fix and 1 spacing fix."


def test_rate_limit_maps_to_429(monkeypatch):
    monkeypatch.setattr(settings, "USE_GEMINI_PROOFREAD", True)
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "test-key")

    class FakeAsyncClient:
        def __init__(self, timeout: float) -> None:
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, url: str, headers: dict, json: dict):
            return httpx.Response(429, text="quota exceeded")

    monkeypatch.setattr(proofreader.httpx, "AsyncClient", FakeAsyncClient)

    with pytest.raises(ProofreaderError) as exc:
        asyncio.run(proofread_ocr(_sample_request()))

    assert exc.value.status_code == 429


def test_agent_status_reflects_api_key(monkeypatch):
    monkeypatch.setattr(settings, "USE_GEMINI_PROOFREAD", True)
    monkeypatch.setattr(settings, "GEMINI_API_KEY", None)
    status = get_agent_status()
    assert status.enabled is False
    assert status.provider == "gemini"

    monkeypatch.setattr(settings, "GEMINI_API_KEY", "test-key")
    status = get_agent_status()
    assert status.enabled is True
    assert status.model == settings.GEMINI_MODEL


def _json_dumps(obj: dict) -> str:
    return json.dumps(obj, ensure_ascii=False)
