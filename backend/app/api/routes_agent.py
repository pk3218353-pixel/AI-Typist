"""AI agent endpoints — human-in-the-loop OCR proofreading via Gemini."""
from fastapi import APIRouter, HTTPException

from app.config import settings
from app.models.schemas import AgentStatusResponse, ProofreadRequest, ProofreadResponse
from app.services.agent.proofreader import ProofreaderError, proofread_ocr

router = APIRouter(prefix="/agent", tags=["agent"])


@router.get("/status", response_model=AgentStatusResponse)
def get_agent_status():
    """Report whether the Gemini proofreading agent is configured on the server."""
    return AgentStatusResponse(
        enabled=settings.USE_GEMINI_PROOFREAD and bool(settings.GEMINI_API_KEY),
        provider="gemini",
        model=settings.GEMINI_MODEL,
    )


@router.post("/proofread", response_model=ProofreadResponse)
async def proofread_document(body: ProofreadRequest):
    """Suggest OCR corrections for flagged words and full text without auto-modifying."""
    try:
        return await proofread_ocr(body)
    except ProofreaderError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
