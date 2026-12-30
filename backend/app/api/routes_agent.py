"""AI agent endpoints — human-in-the-loop OCR proofreading & multimodal agent via Gemini."""
from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from app.config import settings
from app.models.schemas import (
    AgentStatusResponse,
    OcrAgentResponse,
    ProofreadRequest,
    ProofreadResponse,
)
from app.services.agent.ocr_agent import MAX_AGENT_STEPS, run_ocr_agent
from app.services.agent.proofreader import ProofreaderError, proofread_ocr
from app.services.ocr.base import OcrResult
from app.services.ocr.factory import get_ocr_provider
from app.utils.image_preprocess import preprocess_image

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


@router.post("/ocr-run", response_model=OcrAgentResponse)
async def run_multimodal_ocr_agent(
    file: UploadFile = File(...),
    languages: str = Form("hin,eng"),
    preprocess: bool = Form(False),
    max_steps: int = Form(MAX_AGENT_STEPS),
):
    """Run initial OCR, then invoke the 5-step multimodal Gemini tool-calling agent."""
    if not file.content_type or not file.content_type.startswith("image/"):
        raise HTTPException(status_code=400, detail="Upload must be an image file")

    raw_bytes = await file.read()
    working_bytes = preprocess_image(raw_bytes) if preprocess else raw_bytes
    lang_list = [lang.strip() for lang in languages.split(",") if lang.strip()]

    try:
        initial_result = get_ocr_provider().extract(working_bytes, lang_list)
    except Exception:
        initial_result = OcrResult(words=[], full_text="", provider="tesseract")

    try:
        return await run_ocr_agent(
            image_bytes=raw_bytes,
            mime_type=file.content_type,
            initial_result=initial_result,
            languages=languages,
            max_steps=max_steps,
        )
    except ProofreaderError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
