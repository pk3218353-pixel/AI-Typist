/**
 * Side panel listing uncertain OCR words — supports manual review plus
 * human-in-the-loop Gemini AI proofreading suggestions.
 */
import { useEffect, useMemo, useState } from 'react';
import type { Editor } from '@tiptap/react';
import type { TextEditSuggestion, WordSuggestion } from '../../types';

export interface UncertainItem {
  wordId: string;
  text: string;
  from: number;
  to: number;
  confidence: number;
  lineIndex: number;
}

interface UncertainWordPanelProps {
  items: UncertainItem[];
  editor: Editor | null;
  onConfirm: (item: UncertainItem) => void;
  onCorrect: (item: UncertainItem, newText: string) => void;
  aiModeEnabled?: boolean;
  aiAvailable?: boolean | null;
  onProofread?: () => void;
  proofreading?: boolean;
  proofreadError?: string | null;
  proofreadSummary?: string | null;
  wordSuggestions?: WordSuggestion[];
  textEdits?: TextEditSuggestion[];
  onApplyAllSuggestions?: () => void;
  onDismissWordSuggestion?: (wordId: string) => void;
  onApplyTextEdit?: (edit: TextEditSuggestion, index: number) => void;
  onDismissTextEdit?: (index: number) => void;
  onClearSuggestions?: () => void;
}

export default function UncertainWordPanel({
  items,
  editor,
  onConfirm,
  onCorrect,
  aiModeEnabled = true,
  aiAvailable = null,
  onProofread,
  proofreading = false,
  proofreadError = null,
  proofreadSummary = null,
  wordSuggestions = [],
  textEdits = [],
  onApplyAllSuggestions,
  onDismissWordSuggestion,
  onApplyTextEdit,
  onDismissTextEdit,
  onClearSuggestions,
}: UncertainWordPanelProps) {
  const [drafts, setDrafts] = useState<Record<string, string>>({});

  const suggestionMap = useMemo(() => {
    const map = new Map<string, WordSuggestion>();
    for (const s of wordSuggestions) {
      map.set(s.word_id, s);
    }
    return map;
  }, [wordSuggestions]);

  // Keep controlled inputs seeded with AI suggestions (when present) or current word text.
  useEffect(() => {
    setDrafts((prev) => {
      const next: Record<string, string> = {};
      for (const item of items) {
        const ai = suggestionMap.get(item.wordId);
        if (ai) {
          next[item.wordId] = ai.suggested;
        } else if (prev[item.wordId] !== undefined) {
          next[item.wordId] = prev[item.wordId];
        } else {
          next[item.wordId] = item.text.trim();
        }
      }
      return next;
    });
  }, [items, suggestionMap]);

  const activeWordSuggestions = useMemo(
    () => items.filter((item) => suggestionMap.has(item.wordId)),
    [items, suggestionMap],
  );

  const hasAnySuggestions = activeWordSuggestions.length > 0 || textEdits.length > 0;
  const allConfirmed = items.length === 0;

  return (
    <div
      className={`rounded-2xl border p-5 space-y-4 ${
        allConfirmed
          ? 'border-green-200 bg-green-50/50 dark:border-green-900/40 dark:bg-green-950/20'
          : 'border-orange-100 bg-orange-50/40 dark:border-orange-900/30 dark:bg-orange-950/10'
      }`}
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          {allConfirmed ? (
            <>
              <h3 className="text-sm font-extrabold tracking-wider uppercase text-green-800 dark:text-green-400">
                All flagged words confirmed
              </h3>
              <p className="text-xs text-green-700/80 dark:text-green-300/80 font-medium mt-1">
                Ready to export — or run AI Proofread for a final OCR cleanup pass.
              </p>
            </>
          ) : (
            <>
              <h3 className="text-sm font-extrabold tracking-wider uppercase text-orange-800 dark:text-orange-400 flex items-center gap-2">
                <span className="flex h-5 w-5 items-center justify-center rounded-full bg-orange-100 dark:bg-orange-950/50 text-orange-600 dark:text-orange-400 text-xs">
                  ⚠️
                </span>
                Review flagged words ({items.length})
              </h3>
              <p className="text-xs text-orange-700/80 dark:text-orange-300/80 font-medium mt-1">
                Words with low OCR confidence are highlighted. Verify manually or ask AI to suggest fixes.
              </p>
            </>
          )}
        </div>

        {aiModeEnabled && onProofread ? (
          <div className="flex flex-col items-end gap-1">
            <button
              type="button"
              disabled={proofreading}
              onClick={onProofread}
              className="inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-3.5 py-2 text-xs font-bold uppercase tracking-wider text-white shadow-sm hover:bg-indigo-700 disabled:opacity-60 disabled:cursor-not-allowed transition"
            >
              {proofreading && (
                <span className="h-3.5 w-3.5 animate-spin rounded-full border-2 border-white/40 border-t-white" />
              )}
              {proofreading ? 'Proofreading…' : 'AI Proofread'}
            </button>
            {aiAvailable === false && (
              <span className="text-[10px] font-semibold text-amber-700 dark:text-amber-400">
                Server key not configured yet
              </span>
            )}
          </div>
        ) : (
          <span className="inline-flex items-center gap-1.5 rounded-full border border-slate-200 bg-white/70 px-3 py-1 text-[10px] font-bold uppercase tracking-wider text-slate-500 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-400">
            <span className="h-1.5 w-1.5 rounded-full bg-slate-400" />
            AI Mode Off
          </span>
        )}
      </div>

      {proofreadError && (
        <div className="rounded-xl border border-red-200 bg-red-50 px-3.5 py-2.5 text-xs font-semibold text-red-700 dark:border-red-900/40 dark:bg-red-950/30 dark:text-red-400">
          {proofreadError}
        </div>
      )}

      {(proofreadSummary || hasAnySuggestions) && !proofreadError && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-indigo-200/70 bg-indigo-50/70 px-3.5 py-2.5 text-xs dark:border-indigo-900/50 dark:bg-indigo-950/30">
          <span className="font-semibold text-indigo-800 dark:text-indigo-300">
            {proofreadSummary || 'AI suggestions ready for review.'}
          </span>
          <div className="flex items-center gap-2">
            {activeWordSuggestions.length > 0 && onApplyAllSuggestions && (
              <button
                type="button"
                onClick={onApplyAllSuggestions}
                className="rounded-lg bg-emerald-600 px-3 py-1.5 text-[11px] font-bold uppercase tracking-wider text-white hover:bg-emerald-700 transition"
              >
                Accept all word fixes ({activeWordSuggestions.length})
              </button>
            )}
            {onClearSuggestions && (
              <button
                type="button"
                onClick={onClearSuggestions}
                className="rounded-lg border border-indigo-200 bg-white px-2.5 py-1.5 text-[11px] font-bold text-indigo-700 hover:bg-indigo-50 dark:border-indigo-800 dark:bg-slate-900 dark:text-indigo-300 transition"
              >
                Clear
              </button>
            )}
          </div>
        </div>
      )}

      {items.length > 0 && (
        <ul className="max-h-80 space-y-3 overflow-y-auto pr-1">
          {items.map((item) => {
            const ai = suggestionMap.get(item.wordId);
            const value = drafts[item.wordId] ?? item.text.trim();

            return (
              <li
                key={item.wordId}
                className={`rounded-2xl border bg-white p-3 shadow-sm hover:shadow dark:bg-slate-900 transition duration-200 space-y-2 ${
                  ai
                    ? 'border-indigo-200 dark:border-indigo-900/60'
                    : 'border-orange-100/50 dark:border-slate-800'
                }`}
              >
                <div className="flex flex-wrap items-center gap-3">
                  <button
                    type="button"
                    className="text-sm font-bold text-orange-600 dark:text-orange-400 hover:text-orange-700 dark:hover:text-orange-300 underline underline-offset-4 cursor-pointer"
                    onClick={() => {
                      editor?.chain().focus().setTextSelection({ from: item.from, to: item.to }).run();
                    }}
                    title="Click to jump to word"
                  >
                    {item.text.trim()}
                  </button>

                  <input
                    type="text"
                    value={value}
                    onChange={(e) =>
                      setDrafts((prev) => ({ ...prev, [item.wordId]: e.target.value }))
                    }
                    className="min-w-[120px] flex-1 rounded-xl border border-slate-200 bg-slate-50/50 px-3 py-2 text-xs font-semibold text-slate-800 focus:outline-none focus:ring-2 focus:ring-orange-500/50 focus:bg-white dark:border-slate-800 dark:bg-slate-950/40 dark:text-slate-200 dark:focus:bg-slate-950 transition"
                    onKeyDown={(e) => {
                      if (e.key === 'Enter') {
                        onCorrect(item, value);
                      }
                    }}
                  />

                  <div className="flex gap-2">
                    <button
                      type="button"
                      className="rounded-xl bg-green-500 px-3.5 py-2 text-xs font-bold uppercase tracking-wider text-white hover:bg-green-600 shadow-sm transition"
                      onClick={() => {
                        onConfirm(item);
                        onDismissWordSuggestion?.(item.wordId);
                      }}
                    >
                      {ai ? 'Keep' : 'Confirm'}
                    </button>
                    <button
                      type="button"
                      className={`rounded-xl px-3.5 py-2 text-xs font-bold uppercase tracking-wider text-white shadow-sm transition ${
                        ai
                          ? 'bg-indigo-600 hover:bg-indigo-700'
                          : 'bg-slate-700 hover:bg-slate-800 dark:bg-slate-800 dark:hover:bg-slate-700'
                      }`}
                      onClick={() => onCorrect(item, value)}
                    >
                      {ai ? 'Accept' : 'Apply'}
                    </button>
                  </div>
                </div>

                {ai && (
                  <div className="flex flex-wrap items-center gap-2 rounded-lg bg-indigo-50/60 px-2.5 py-1.5 text-[11px] dark:bg-indigo-950/30">
                    <span className="font-bold text-indigo-600 dark:text-indigo-400">AI:</span>
                    <span className="line-through text-red-600/80 dark:text-red-400/80">
                      {ai.original}
                    </span>
                    <span className="text-slate-400">→</span>
                    <span className="font-bold text-emerald-700 dark:text-emerald-400">
                      {ai.suggested}
                    </span>
                    {ai.reason && (
                      <span className="text-slate-600 dark:text-slate-400">({ai.reason})</span>
                    )}
                    <span className="ml-auto text-[10px] font-bold text-slate-500 dark:text-slate-400">
                      {Math.round(ai.confidence * 100)}% sure
                    </span>
                  </div>
                )}
              </li>
            );
          })}
        </ul>
      )}

      {textEdits.length > 0 && (
        <div className="space-y-2 border-t border-slate-200/70 pt-3 dark:border-slate-800">
          <h4 className="text-xs font-extrabold uppercase tracking-wider text-indigo-700 dark:text-indigo-400">
            Suggested text cleanups ({textEdits.length})
          </h4>
          <ul className="space-y-2">
            {textEdits.map((edit, idx) => (
              <li
                key={`${edit.original}-${edit.suggested}-${idx}`}
                className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-indigo-100 bg-white px-3.5 py-2.5 text-xs shadow-sm dark:border-slate-800 dark:bg-slate-900"
              >
                <div className="space-y-0.5 min-w-[180px] flex-1">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="rounded bg-red-50 px-1.5 py-0.5 font-semibold text-red-700 line-through dark:bg-red-950/40 dark:text-red-400">
                      {edit.original}
                    </span>
                    <span className="text-slate-400">→</span>
                    <span className="rounded bg-emerald-50 px-1.5 py-0.5 font-semibold text-emerald-700 dark:bg-emerald-950/40 dark:text-emerald-400">
                      {edit.suggested}
                    </span>
                  </div>
                  {edit.reason && (
                    <p className="text-[11px] text-slate-500 dark:text-slate-400">{edit.reason}</p>
                  )}
                </div>
                <div className="flex gap-2">
                  {onDismissTextEdit && (
                    <button
                      type="button"
                      onClick={() => onDismissTextEdit(idx)}
                      className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-[11px] font-bold text-slate-600 hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-300 transition"
                    >
                      Dismiss
                    </button>
                  )}
                  {onApplyTextEdit && (
                    <button
                      type="button"
                      onClick={() => onApplyTextEdit(edit, idx)}
                      className="rounded-lg bg-indigo-600 px-3 py-1.5 text-[11px] font-bold uppercase tracking-wider text-white hover:bg-indigo-700 transition"
                    >
                      Apply
                    </button>
                  )}
                </div>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
