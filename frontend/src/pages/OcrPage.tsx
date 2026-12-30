import { useCallback, useRef, useState, useEffect } from 'react';
import { useSearchParams, useOutletContext } from 'react-router-dom';
import type { Editor } from '@tiptap/react';
import type { LayoutOutletContext } from '../components/Layout';

import axios from 'axios';
import OcrUpload from '../components/OcrUpload';
import RichTextEditor from '../components/RichTextEditor/RichTextEditor';
import { extractOcr, runOcrAgent, exportDocx, downloadBlob } from '../api/client';
import { ocrWordsToTipTapDoc } from '../utils/ocrToEditor';
import { editorToDocxPayload } from '../utils/editorExport';
import { getDocument, saveDocument } from '../utils/storage';
import type { OcrAgentResponse } from '../types';

export default function OcrPage() {
  const { aiMode, aiAvailable } = useOutletContext<LayoutOutletContext>();
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [languages, setLanguages] = useState('hin,eng');
  const [preprocess, setPreprocess] = useState(false);
  const [useAiAgent, setUseAiAgent] = useState(true);
  const [agentReport, setAgentReport] = useState<OcrAgentResponse | null>(null);
  const [editorContent, setEditorContent] = useState<Record<string, unknown> | undefined>();
  const [contentKey, setContentKey] = useState(0);
  const [ocrMeta, setOcrMeta] = useState<{ provider: string; threshold: number } | null>(null);
  const [exporting, setExporting] = useState(false);
  const [imageUrl, setImageUrl] = useState<string | null>(null);
  const [searchParams, setSearchParams] = useSearchParams();
  const [documentTitle, setDocumentTitle] = useState('Untitled OCR Document');
  const fontFamilyRef = useRef('mangal');

  const docId = searchParams.get('id');

  // Load existing document if id parameter is set
  useEffect(() => {
    if (docId) {
      const doc = getDocument(docId);
      if (doc && doc.type === 'ocr') {
        setEditorContent(doc.content);
        setDocumentTitle(doc.title);
        fontFamilyRef.current = doc.fontFamily;
        setContentKey((k) => k + 1);
      }
    }
  }, [docId]);

  const handleUpload = useCallback(
    async (file: File) => {
      setImageUrl(URL.createObjectURL(file));
      setLoading(true);
      setError(null);
      setAgentReport(null);
      try {
        const shouldUseAgent = aiMode && useAiAgent && aiAvailable !== false;
        let doc;
        let providerName = '';
        let thresholdValue = 0.75;

        if (shouldUseAgent) {
          const agentRes = await runOcrAgent(file, languages, preprocess, 5);
          doc = ocrWordsToTipTapDoc(agentRes.words);
          providerName = agentRes.final_provider;
          thresholdValue = agentRes.threshold;
          setAgentReport(agentRes);
        } else {
          const result = await extractOcr(file, languages, preprocess);
          doc = ocrWordsToTipTapDoc(result.words);
          providerName = result.provider;
          thresholdValue = result.threshold;
        }

        // Generate a new ID and save the document
        const newId = typeof crypto !== 'undefined' && crypto.randomUUID
          ? crypto.randomUUID()
          : Math.random().toString(36).substring(2, 9);
        const newTitle = `Scan - ${new Date().toLocaleDateString()}`;

        const newDoc = {
          id: newId,
          title: newTitle,
          content: doc as unknown as Record<string, unknown>,
          fontFamily: fontFamilyRef.current,
          updatedAt: new Date().toISOString(),
          type: 'ocr' as const,
        };
        saveDocument(newDoc);

        setDocumentTitle(newTitle);
        setEditorContent(doc as unknown as Record<string, unknown>);
        setContentKey((k) => k + 1);
        setOcrMeta({ provider: providerName, threshold: thresholdValue });
        setSearchParams({ id: newId });
      } catch (err: unknown) {
        let message = 'OCR extraction failed';
        if (axios.isAxiosError(err)) {
          if (err.response?.data?.detail) {
            message = String(err.response.data.detail);
          } else if (err.code === 'ERR_NETWORK' || err.message.includes('Network Error')) {
            message = 'Unable to reach backend server. If using the free cloud tier, the server may be waking up (cold start ~30s). Please try again in a few moments.';
          } else {
            message = err.message;
          }
        } else if (err instanceof Error) {
          message = err.message;
        }
        setError(message);
        setImageUrl(null);
      } finally {
        setLoading(false);
      }
    },
    [languages, preprocess, setSearchParams, aiMode, useAiAgent, aiAvailable],
  );

  const handleReset = useCallback(() => {
    setEditorContent(undefined);
    setImageUrl(null);
    setOcrMeta(null);
    setAgentReport(null);
    setError(null);
    setSearchParams({});
  }, [setSearchParams]);

  const handleDownloadAgentDocx = useCallback(() => {
    if (!agentReport?.export_docx_base64) return;
    const binary = atob(agentReport.export_docx_base64);
    const bytes = new Uint8Array(binary.length);
    for (let i = 0; i < binary.length; i += 1) {
      bytes[i] = binary.charCodeAt(i);
    }
    const blob = new Blob([bytes], {
      type: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    });
    downloadBlob(blob, 'ocr-agent-document.docx');
  }, [agentReport]);

  const handleEditorChange = useCallback(
    (content: Record<string, unknown>) => {
      if (docId) {
        const doc = getDocument(docId);
        if (doc) {
          const updated = {
            ...doc,
            content,
            updatedAt: new Date().toISOString(),
          };
          saveDocument(updated);
        }
      }
    },
    [docId],
  );

  const handleTitleChange = (newTitle: string) => {
    setDocumentTitle(newTitle);
    if (docId) {
      const doc = getDocument(docId);
      if (doc) {
        const updated = {
          ...doc,
          title: newTitle,
          updatedAt: new Date().toISOString(),
        };
        saveDocument(updated);
      }
    }
  };

  const handleExport = useCallback(async (editor: Editor) => {
    setExporting(true);
    setError(null);
    try {
      const payload = editorToDocxPayload(editor, fontFamilyRef.current);
      const blob = await exportDocx(payload);
      downloadBlob(blob, 'ocr-document.docx');
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Export failed';
      setError(message);
    } finally {
      setExporting(false);
    }
  }, []);

  return (
    <div className="space-y-8">
      <div className="flex flex-wrap items-center justify-between gap-4 border-b border-slate-100 dark:border-slate-800/80 pb-4">
        <div>
          <h1 className="text-3xl font-extrabold text-slate-900 dark:text-slate-100 tracking-tight">Image to Document</h1>
          <p className="text-sm text-slate-500 dark:text-slate-400 font-semibold mt-1">
            Convert image text into an editable Word document with Hindi and regional font support.
          </p>
        </div>
        {editorContent && (
          <button
            type="button"
            onClick={handleReset}
            className="rounded-xl border border-slate-200 bg-white px-4 py-2.5 text-xs font-bold uppercase tracking-wider text-slate-600 dark:bg-slate-900 dark:border-slate-800 dark:text-slate-350 hover:border-red-200 hover:text-red-600 hover:bg-red-50/30 dark:hover:border-red-900/60 dark:hover:text-red-400 dark:hover:bg-red-950/20 transition-all shadow-sm"
          >
            Start New Scan
          </button>
        )}
      </div>

      {!editorContent ? (
        <OcrUpload
          onFileSelect={handleUpload}
          loading={loading}
          languages={languages}
          onLanguagesChange={setLanguages}
          preprocess={preprocess}
          onPreprocessChange={setPreprocess}
          useAiAgent={useAiAgent}
          onUseAiAgentChange={setUseAiAgent}
          aiModeEnabled={aiMode}
          aiAvailable={aiAvailable}
        />
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-8 items-start">
          {/* Left Side: Uploaded Image Preview */}
          <div className="lg:col-span-5 space-y-4 lg:sticky lg:top-24">
            <div className="rounded-3xl border border-slate-200/80 bg-white p-4 shadow-sm overflow-hidden flex flex-col dark:bg-slate-900 dark:border-slate-800">
              <div className="flex items-center justify-between pb-3 border-b border-slate-100 dark:border-slate-800">
                <span className="text-xs font-bold tracking-wide uppercase text-slate-700 dark:text-slate-300">Reference Document</span>
                {ocrMeta && (
                  <span className="inline-flex items-center rounded-full bg-slate-100 dark:bg-slate-800 px-2.5 py-0.5 text-[10px] font-bold text-slate-600 dark:text-slate-350 uppercase tracking-wider">
                    {ocrMeta.provider} OCR
                  </span>
                )}
              </div>
              <div className="relative flex justify-center items-center bg-slate-100/50 dark:bg-slate-950/20 rounded-2xl overflow-hidden mt-3 max-h-[300px] md:max-h-[500px] border border-slate-100 dark:border-slate-800">
                {imageUrl && (
                  <img
                    src={imageUrl}
                    alt="Original Uploaded Reference"
                    className="max-h-[300px] md:max-h-[500px] w-full object-contain rounded-2xl select-none"
                  />
                )}
              </div>
            </div>
            {ocrMeta && (
              <div className="rounded-2xl bg-slate-100/80 dark:bg-slate-900/60 p-4 border border-slate-200/40 dark:border-slate-800/40 text-xs font-semibold text-slate-600 dark:text-slate-400 flex items-center justify-between shadow-sm">
                <span>Confidence Threshold: <strong>{(ocrMeta.threshold * 100).toFixed(0)}%</strong></span>
                <span>Flagged low confidence words in orange</span>
              </div>
            )}

            {agentReport && (
              <div className="rounded-2xl border border-indigo-200/70 bg-indigo-50/50 p-4 space-y-3 text-xs dark:border-indigo-900/50 dark:bg-indigo-950/25">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-extrabold uppercase tracking-wider text-indigo-800 dark:text-indigo-300">
                    AI Agent Trace ({agentReport.steps_used}/{agentReport.max_steps} steps)
                  </span>
                  <span className="rounded-full bg-white px-2.5 py-0.5 text-[11px] font-bold text-indigo-700 border border-indigo-200/70 dark:bg-slate-900 dark:text-indigo-300 dark:border-indigo-800">
                    {agentReport.initial_provider} {Math.round(agentReport.initial_mean_confidence * 100)}% → {agentReport.final_provider} {Math.round(agentReport.final_mean_confidence * 100)}%
                  </span>
                </div>

                {agentReport.summary && (
                  <p className="font-medium text-slate-700 dark:text-slate-300">{agentReport.summary}</p>
                )}

                {agentReport.steps.length > 0 && (
                  <ol className="space-y-1.5">
                    {agentReport.steps.map((s) => (
                      <li
                        key={s.step}
                        className="flex items-start gap-2 rounded-xl bg-white/80 px-3 py-2 border border-indigo-100/80 dark:bg-slate-900/80 dark:border-slate-800"
                      >
                        <span className="shrink-0 rounded-md bg-indigo-100 px-1.5 py-0.5 text-[10px] font-bold text-indigo-700 dark:bg-indigo-950 dark:text-indigo-300">
                          {s.step}
                        </span>
                        <div className="min-w-0">
                          <span className="font-bold text-slate-800 dark:text-slate-200">{s.action}</span>
                          {s.result_summary && (
                            <span className="text-slate-500 dark:text-slate-400"> — {s.result_summary}</span>
                          )}
                        </div>
                      </li>
                    ))}
                  </ol>
                )}

                {agentReport.flagged_suggestions.length > 0 && (
                  <div className="space-y-1 border-t border-indigo-200/60 pt-2 dark:border-indigo-900/50">
                    <span className="font-bold text-indigo-700 dark:text-indigo-300">
                      Agent-flagged words ({agentReport.flagged_suggestions.length}):
                    </span>
                    <ul className="space-y-1">
                      {agentReport.flagged_suggestions.map((item, idx) => (
                        <li key={`${item.text}-${idx}`} className="text-[11px] text-slate-600 dark:text-slate-300">
                          <strong className="text-orange-600 dark:text-orange-400">{item.text}</strong>
                          {item.suggested && (
                            <>
                              {' '}→ <strong className="text-emerald-700 dark:text-emerald-400">{item.suggested}</strong>
                            </>
                          )}
                          {item.reason && <span className="text-slate-500"> ({item.reason})</span>}
                        </li>
                      ))}
                    </ul>
                  </div>
                )}

                {agentReport.export_ready && agentReport.export_docx_base64 && (
                  <button
                    type="button"
                    onClick={handleDownloadAgentDocx}
                    className="w-full rounded-xl bg-emerald-600 px-3.5 py-2 text-xs font-bold uppercase tracking-wider text-white hover:bg-emerald-700 transition shadow-sm"
                  >
                    Download Agent .docx ({agentReport.export_font_family})
                  </button>
                )}
              </div>
            )}
          </div>

          {/* Right Side: TipTap Editor Workspace */}
          <div className="lg:col-span-7">
            <RichTextEditor
              key={contentKey}
              initialContent={editorContent}
              onChange={handleEditorChange}
              title={documentTitle}
              onTitleChange={handleTitleChange}
              fontFamily={fontFamilyRef.current}
              onFontFamilyChange={(f) => {
                fontFamilyRef.current = f;
                if (docId) {
                  const doc = getDocument(docId);
                  if (doc) {
                    const updated = {
                      ...doc,
                      fontFamily: f,
                      updatedAt: new Date().toISOString(),
                    };
                    saveDocument(updated);
                  }
                }
              }}
              onExport={handleExport}
              exportLabel={exporting ? 'Exporting…' : 'Download .docx'}
              showUncertainPanel
              aiModeEnabled={aiMode}
              aiAvailable={aiAvailable}
              proofreadLanguages={languages}
            />
          </div>
        </div>
      )}

      {error && (
        <div className="rounded-2xl bg-red-50 dark:bg-red-950/20 p-4 border border-red-100 dark:border-red-900/40 text-sm font-bold text-red-700 dark:text-red-400 max-w-xl mx-auto shadow-sm">
          ⚠️ {error}
        </div>
      )}
    </div>
  );
}
