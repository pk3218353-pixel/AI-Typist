"""Pydantic request/response models for API endpoints."""
from pydantic import BaseModel, Field


class OcrWordOut(BaseModel):
    text: str
    confidence: float
    uncertain: bool
    line_index: int = 0


class OcrResponse(BaseModel):
    provider: str
    full_text: str
    words: list[OcrWordOut]
    threshold: float


class TextRun(BaseModel):
    text: str = ""
    bold: bool = False
    italic: bool = False
    underline: bool = False
    fontSize: int = 14
    uncertain: bool = False


class ParagraphBlock(BaseModel):
    type: str = "paragraph"
    align: str = "left"
    runs: list[TextRun] = Field(default_factory=list)


class DocxExportRequest(BaseModel):
    fontFamily: str = "mangal"
    blocks: list[ParagraphBlock] = Field(default_factory=list)


class ProofreadWordIn(BaseModel):
    word_id: str
    text: str
    confidence: float = 0.0
    line_index: int = 0


class ProofreadRequest(BaseModel):
    full_text: str
    words: list[ProofreadWordIn] = Field(default_factory=list)
    languages: str = "hin,eng"


class WordSuggestion(BaseModel):
    word_id: str
    original: str
    suggested: str
    reason: str = ""
    confidence: float = 0.0


class TextEditSuggestion(BaseModel):
    original: str
    suggested: str
    reason: str = ""


class ProofreadResponse(BaseModel):
    provider: str = "gemini"
    model: str
    word_suggestions: list[WordSuggestion] = Field(default_factory=list)
    text_edits: list[TextEditSuggestion] = Field(default_factory=list)
    summary: str = ""


class AgentStatusResponse(BaseModel):
    enabled: bool
    provider: str = "gemini"
    model: str
