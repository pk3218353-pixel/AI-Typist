/** Shared TypeScript types for OCR and document export */

export interface OcrWord {
  text: string;
  confidence: number;
  uncertain: boolean;
  line_index: number;
}

export interface OcrResponse {
  provider: string;
  full_text: string;
  words: OcrWord[];
  threshold: number;
}

export interface TextRun {
  text: string;
  bold: boolean;
  italic: boolean;
  underline: boolean;
  fontSize: number;
  uncertain: boolean;
}

export interface ParagraphBlock {
  type: 'paragraph';
  align: 'left' | 'center' | 'right';
  runs: TextRun[];
}

export interface DocxExportPayload {
  fontFamily: string;
  blocks: ParagraphBlock[];
}

export type SpeechLang =
  | 'hi-IN'
  | 'en-IN'
  | 'en-US'
  | 'ta-IN'
  | 'te-IN'
  | 'mr-IN'
  | 'gu-IN'
  | 'bn-IN';

export const SPEECH_LANG_OPTIONS: { value: SpeechLang; label: string }[] = [
  { value: 'hi-IN', label: 'Hindi (India)' },
  { value: 'en-IN', label: 'English (India)' },
  { value: 'en-US', label: 'English (US)' },
  { value: 'ta-IN', label: 'Tamil' },
  { value: 'te-IN', label: 'Telugu' },
  { value: 'mr-IN', label: 'Marathi' },
  { value: 'gu-IN', label: 'Gujarati' },
  { value: 'bn-IN', label: 'Bengali' },
];

export const FONT_OPTIONS = [
  { value: 'mangal', label: 'Mangal', css: 'Mangal, sans-serif' },
  { value: 'noto-devanagari', label: 'Noto Sans Devanagari', css: '"Noto Sans Devanagari", sans-serif' },
  { value: 'lohit-devanagari', label: 'Lohit Devanagari', css: '"Lohit Devanagari", sans-serif' },
  { value: 'arial', label: 'Arial', css: 'Arial, sans-serif' },
];

export interface LocalDocument {
  id: string;
  title: string;
  content: Record<string, unknown>;
  fontFamily: string;
  updatedAt: string;
  type: 'ocr' | 'voice';
}

export interface ProofreadWordIn {
  word_id: string;
  text: string;
  confidence: number;
  line_index: number;
}

export interface ProofreadRequest {
  full_text: string;
  words: ProofreadWordIn[];
  languages: string;
}

export interface WordSuggestion {
  word_id: string;
  original: string;
  suggested: string;
  reason: string;
  confidence: number;
}

export interface TextEditSuggestion {
  original: string;
  suggested: string;
  reason: string;
}

export interface ProofreadResponse {
  provider: string;
  model: string;
  word_suggestions: WordSuggestion[];
  text_edits: TextEditSuggestion[];
  summary: string;
}

export interface AgentStatusResponse {
  enabled: boolean;
  provider: string;
  model: string;
}

export interface AgentStep {
  step: number;
  action: string;
  arguments: Record<string, unknown>;
  result_summary: string;
  mean_confidence: number | null;
}

export interface AgentFlaggedSuggestion {
  text: string;
  suggested: string;
  reason: string;
}

export interface OcrAgentResponse {
  provider: string;
  model: string;
  max_steps: number;
  steps_used: number;
  threshold: number;
  initial_provider: string;
  initial_mean_confidence: number;
  initial_low_confidence_count: number;
  final_provider: string;
  final_mean_confidence: number;
  final_low_confidence_count: number;
  full_text: string;
  words: OcrWord[];
  flagged_suggestions: AgentFlaggedSuggestion[];
  export_ready: boolean;
  export_font_family: string;
  export_docx_base64: string | null;
  summary: string;
  steps: AgentStep[];
}

