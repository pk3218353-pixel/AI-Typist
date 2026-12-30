/**
 * API client for backend OCR and document export endpoints.
 */
import axios from 'axios';
import { API_BASE_URL } from '../config';
import type {
  AgentStatusResponse,
  DocxExportPayload,
  OcrAgentResponse,
  OcrResponse,
  ProofreadRequest,
  ProofreadResponse,
} from '../types';

const api = axios.create({
  baseURL: API_BASE_URL,
  timeout: 120000,
});

/**
 * Upload an image for OCR extraction (backend: Tesseract/EasyOCR/Google Vision).
 */
export async function extractOcr(
  file: File,
  languages: string,
  preprocess = false,
): Promise<OcrResponse> {
  const form = new FormData();
  form.append('file', file);
  form.append('languages', languages);
  form.append('use_fallback', 'false');
  form.append('preprocess', String(preprocess));

  const { data } = await api.post<OcrResponse>('/api/ocr/extract', form, {
    headers: { 'Content-Type': 'multipart/form-data' },
  });
  return data;
}

/**
 * Export editor content to .docx (backend: python-docx).
 */
export async function exportDocx(payload: DocxExportPayload): Promise<Blob> {
  const { data } = await api.post('/api/document/export-docx', payload, {
    responseType: 'blob',
  });
  return data;
}

export async function getAgentStatus(): Promise<AgentStatusResponse> {
  const { data } = await api.get<AgentStatusResponse>('/api/agent/status', {
    timeout: 8000,
  });
  return data;
}

/**
 * Ask the Gemini proofreading agent for suggested OCR fixes (human-in-the-loop).
 */
export async function proofreadOcr(payload: ProofreadRequest): Promise<ProofreadResponse> {
  const { data } = await api.post<ProofreadResponse>('/api/agent/proofread', payload);
  return data;
}

/**
 * Run the multimodal Gemini OCR agent (image + initial OCR + up to 5 tool steps).
 */
export async function runOcrAgent(
  file: File,
  languages: string,
  preprocess = false,
  maxSteps = 5,
): Promise<OcrAgentResponse> {
  const form = new FormData();
  form.append('file', file);
  form.append('languages', languages);
  form.append('preprocess', String(preprocess));
  form.append('max_steps', String(maxSteps));

  const { data } = await api.post<OcrAgentResponse>('/api/agent/ocr-run', form, {
    headers: { 'Content-Type': 'multipart/form-data' },
  });
  return data;
}

/**
 * Trigger browser download of a blob as a file.
 */
export function downloadBlob(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = filename;
  anchor.click();
  URL.revokeObjectURL(url);
}
