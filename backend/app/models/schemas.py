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


class AgentStepOut(BaseModel):
    step: int
    action: str
    arguments: dict = Field(default_factory=dict)
    result_summary: str = ""
    mean_confidence: float | None = None


class AgentFlaggedSuggestion(BaseModel):
    text: str
    suggested: str = ""
    reason: str = ""


class OcrAgentResponse(BaseModel):
    provider: str = "gemini"
    model: str
    max_steps: int = 5
    steps_used: int = 0
    threshold: float
    initial_provider: str
    initial_mean_confidence: float
    initial_low_confidence_count: int
    final_provider: str
    final_mean_confidence: float
    final_low_confidence_count: int
    full_text: str
    words: list[OcrWordOut] = Field(default_factory=list)
    flagged_suggestions: list[AgentFlaggedSuggestion] = Field(default_factory=list)
    export_ready: bool = False
    export_font_family: str = "mangal"
    export_docx_base64: str | None = None
    summary: str = ""
    steps: list[AgentStepOut] = Field(default_factory=list)
