/**
 * Rich text editor component using TipTap — word-processor-like editing experience.
 */
import { useCallback, useEffect, useMemo, useState } from 'react';
import { EditorContent, useEditor } from '@tiptap/react';
import StarterKit from '@tiptap/starter-kit';
import Underline from '@tiptap/extension-underline';
import TextAlign from '@tiptap/extension-text-align';
import TextStyle from '@tiptap/extension-text-style';
import FontFamily from '@tiptap/extension-font-family';
import type { Editor } from '@tiptap/react';

import axios from 'axios';
import { UncertainWord } from './extensions/UncertainWord';
import { FontSize } from './extensions/FontSize';
import Toolbar from './Toolbar';
import UncertainWordPanel, { type UncertainItem } from './UncertainWordPanel';
import { proofreadOcr } from '../../api/client';
import {
  FONT_OPTIONS,
  type TextEditSuggestion,
  type WordSuggestion,
} from '../../types';

export interface RichTextEditorProps {
  initialContent?: Record<string, unknown>;
  fontFamily?: string;
  onFontFamilyChange?: (font: string) => void;
  onEditorReady?: (editor: Editor) => void;
  onExport?: (editor: Editor) => void;
  exportLabel?: string;
  toolbarExtra?: React.ReactNode;
  showUncertainPanel?: boolean;
  aiModeEnabled?: boolean;
  aiAvailable?: boolean | null;
  proofreadLanguages?: string;
  onChange?: (content: Record<string, unknown>) => void;
  title?: string;
  onTitleChange?: (value: string) => void;
}

/**
 * Scan document for uncertainWord marks and return panel items with positions.
 */
function collectUncertainItems(editor: Editor): UncertainItem[] {
  const items: UncertainItem[] = [];
  const { doc } = editor.state;

  doc.descendants((node, pos) => {
    if (!node.isText) return;
    const mark = node.marks.find((m) => m.type.name === 'uncertainWord');
    if (mark) {
      items.push({
        wordId: String(mark.attrs.wordId ?? pos),
        text: node.text ?? '',
        from: pos,
        to: pos + (node.text?.length ?? 0),
        confidence: Number(mark.attrs.confidence ?? 0),
        lineIndex: Number(mark.attrs.lineIndex ?? 0),
      });
    }
  });

  return items;
}

/**
 * Preserve surrounding whitespace when replacing an OCR word node in TipTap.
 */
function preserveSurroundingSpace(originalText: string, replacement: string): string {
  const leading = originalText.match(/^\s*/)?.[0] ?? '';
  const trailing = originalText.match(/\s*$/)?.[0] ?? '';
  return `${leading}${replacement.trim()}${trailing}`;
}

/**
 * Locate the first occurrence of a text snippet within a TipTap textblock.
 */
function findSnippetRange(editor: Editor, snippet: string): { from: number; to: number } | null {
  if (!snippet) return null;
  let found: { from: number; to: number } | null = null;

  editor.state.doc.descendants((node, pos) => {
    if (found || !node.isTextblock) return;

    const segments: { start: number; end: number; docStart: number }[] = [];
    let combined = '';
    node.forEach((child, offset) => {
      if (child.isText && child.text) {
        const start = combined.length;
        combined += child.text;
        segments.push({ start, end: combined.length, docStart: pos + 1 + offset });
      }
    });

    const matchStart = combined.indexOf(snippet);
    if (matchStart === -1) return;
    const matchEnd = matchStart + snippet.length;

    const startSeg = segments.find((s) => matchStart >= s.start && matchStart < s.end);
    const endSeg = segments.find((s) => matchEnd > s.start && matchEnd <= s.end);
    if (startSeg && endSeg) {
      found = {
        from: startSeg.docStart + (matchStart - startSeg.start),
        to: endSeg.docStart + (matchEnd - endSeg.start),
      };
    }
  });

  return found;
}

export default function RichTextEditor({
  initialContent,
  fontFamily: initialFont = 'mangal',
  onFontFamilyChange,
  onEditorReady,
  onExport,
  exportLabel,
  toolbarExtra,
  showUncertainPanel = true,
  aiModeEnabled = true,
  aiAvailable = null,
  proofreadLanguages = 'hin,eng',
  onChange,
  title = 'Untitled Document',
  onTitleChange,
}: RichTextEditorProps) {
  const [fontFamily, setFontFamily] = useState(initialFont);
  const [uncertainItems, setUncertainItems] = useState<UncertainItem[]>([]);
  const [proofreading, setProofreading] = useState(false);
  const [proofreadError, setProofreadError] = useState<string | null>(null);
  const [proofreadSummary, setProofreadSummary] = useState<string | null>(null);
  const [wordSuggestions, setWordSuggestions] = useState<WordSuggestion[]>([]);
  const [textEdits, setTextEdits] = useState<TextEditSuggestion[]>([]);

  const fontCss = useMemo(
    () => FONT_OPTIONS.find((f) => f.value === fontFamily)?.css ?? 'Mangal, sans-serif',
    [fontFamily],
  );

  const editor = useEditor({
    extensions: [
      StarterKit,
      Underline,
      TextStyle,
      FontFamily,
      FontSize,
      TextAlign.configure({ types: ['heading', 'paragraph'] }),
      UncertainWord,
    ],
    content: initialContent ?? { type: 'doc', content: [{ type: 'paragraph' }] },
    editorProps: {
      attributes: {
        class:
          'prose prose-slate max-w-none min-h-[320px] focus:outline-none px-4 py-3',
        style: `font-family: ${fontCss}; font-size: 14px;`,
      },
    },
    onUpdate: ({ editor: ed }) => {
      setUncertainItems(collectUncertainItems(ed));
      onChange?.(ed.getJSON());
    },
  });

  useEffect(() => {
    if (editor && onEditorReady) onEditorReady(editor);
  }, [editor, onEditorReady]);

  useEffect(() => {
    if (editor && initialContent) {
      editor.commands.setContent(initialContent);
      setUncertainItems(collectUncertainItems(editor));
    }
  }, [editor, initialContent]);

  useEffect(() => {
    if (editor) {
      editor.chain().focus().setFontFamily(fontCss).run();
    }
  }, [editor, fontCss]);

  const handleConfirm = useCallback(
    (item: UncertainItem) => {
      if (!editor) return;
      editor
        .chain()
        .focus()
        .setTextSelection({ from: item.from, to: item.to })
        .unsetMark('uncertainWord')
        .run();
      setUncertainItems(collectUncertainItems(editor));
    },
    [editor],
  );

  const handleCorrect = useCallback(
    (item: UncertainItem, newText: string) => {
      if (!editor) return;
      const replacement = preserveSurroundingSpace(item.text, newText);
      editor
        .chain()
        .focus()
        .setTextSelection({ from: item.from, to: item.to })
        .insertContent(replacement)
        .unsetMark('uncertainWord')
        .run();
      setUncertainItems(collectUncertainItems(editor));
      setWordSuggestions((prev) => prev.filter((s) => s.word_id !== item.wordId));
    },
    [editor],
  );

  const handleProofread = useCallback(async () => {
    if (!editor) return;
    setProofreading(true);
    setProofreadError(null);
    setProofreadSummary(null);
    try {
      const items = collectUncertainItems(editor);
      const response = await proofreadOcr({
        full_text: editor.getText(),
        words: items.map((item) => ({
          word_id: item.wordId,
          text: item.text.trim(),
          confidence: item.confidence,
          line_index: item.lineIndex,
        })),
        languages: proofreadLanguages,
      });
      setWordSuggestions(response.word_suggestions);
      setTextEdits(response.text_edits);
      setProofreadSummary(response.summary);
    } catch (err: unknown) {
      let message = 'AI proofreading failed. Please try again.';
      if (axios.isAxiosError(err)) {
        if (err.response?.data?.detail) {
          message = String(err.response.data.detail);
        } else if (err.code === 'ERR_NETWORK' || err.message.includes('Network Error')) {
          message = 'Unable to reach backend server. Please try again in a moment.';
        } else {
          message = err.message;
        }
      } else if (err instanceof Error) {
        message = err.message;
      }
      setProofreadError(message);
    } finally {
      setProofreading(false);
    }
  }, [editor, proofreadLanguages]);

  const handleApplyAllSuggestions = useCallback(() => {
    if (!editor || wordSuggestions.length === 0) return;
    const suggestionMap = new Map(wordSuggestions.map((s) => [s.word_id, s]));
    const items = collectUncertainItems(editor)
      .filter((item) => suggestionMap.has(item.wordId))
      .sort((a, b) => b.from - a.from);

    if (items.length === 0) return;

    const { tr, schema } = editor.state;
    const uncertainMarkType = schema.marks.uncertainWord;
    for (const item of items) {
      const suggestion = suggestionMap.get(item.wordId)!;
      const replacement = preserveSurroundingSpace(item.text, suggestion.suggested);
      tr.insertText(replacement, item.from, item.to);
      if (uncertainMarkType) {
        tr.removeMark(item.from, item.from + replacement.length, uncertainMarkType);
      }
    }
    editor.view.dispatch(tr);
    setUncertainItems(collectUncertainItems(editor));
    setWordSuggestions([]);
  }, [editor, wordSuggestions]);

  const handleApplyTextEdit = useCallback(
    (edit: TextEditSuggestion, index: number) => {
      if (!editor) return;
      const range = findSnippetRange(editor, edit.original);
      if (range) {
        editor.chain().focus().insertContentAt(range, edit.suggested).run();
        setUncertainItems(collectUncertainItems(editor));
      } else {
        setProofreadError(`Could not find "${edit.original}" in the document (it may have already changed).`);
      }
      setTextEdits((prev) => prev.filter((_, idx) => idx !== index));
    },
    [editor],
  );

  const handleDismissWordSuggestion = useCallback((wordId: string) => {
    setWordSuggestions((prev) => prev.filter((s) => s.word_id !== wordId));
  }, []);

  const handleDismissTextEdit = useCallback((index: number) => {
    setTextEdits((prev) => prev.filter((_, idx) => idx !== index));
  }, []);

  const handleClearSuggestions = useCallback(() => {
    setWordSuggestions([]);
    setTextEdits([]);
    setProofreadSummary(null);
    setProofreadError(null);
  }, []);

  const stats = useMemo(() => {
    if (!editor) return { words: 0, characters: 0, readTime: 0 };
    const text = editor.getText();
    const cleanText = text.trim();
    const words = cleanText ? cleanText.split(/\s+/).length : 0;
    const characters = text.length;
    const readTime = Math.ceil(words / 200);
    return { words, characters, readTime };
  }, [editor?.state.doc]);

  return (
    <div className="overflow-hidden rounded-3xl border border-slate-200 bg-white shadow-sm dark:border-slate-800 dark:bg-slate-900 transition-colors duration-300">
      <Toolbar
        editor={editor}
        fontFamily={fontFamily}
        onFontFamilyChange={(font) => {
          setFontFamily(font);
          onFontFamilyChange?.(font);
        }}
        onExport={onExport && editor ? () => onExport(editor) : undefined}
        exportLabel={exportLabel}
        extra={toolbarExtra}
      />
      
      {onTitleChange !== undefined && (
        <div className="px-6 pt-5 pb-3 border-b border-slate-100 dark:border-slate-800/80">
          <label className="block text-[9px] font-extrabold uppercase tracking-wider text-slate-400 dark:text-slate-500 mb-1 select-none">
            Document Title
          </label>
          <input
            type="text"
            value={title}
            onChange={(e) => onTitleChange(e.target.value)}
            className="w-full bg-transparent text-xl md:text-2xl font-black text-slate-800 dark:text-slate-100 placeholder-slate-300 dark:placeholder-slate-700 focus:outline-none"
            placeholder="Name your document..."
          />
        </div>
      )}

      <div className="dark:text-slate-100">
        <EditorContent editor={editor} />
      </div>

      {editor && (
        <div className="flex items-center justify-between border-t border-slate-100 bg-slate-50/50 px-5 py-3 text-[10px] font-bold uppercase tracking-wider text-slate-400 dark:border-slate-800/80 dark:bg-slate-950/20 select-none">
          <div className="flex gap-4">
            <span>Words: <strong className="text-slate-600 dark:text-slate-400">{stats.words}</strong></span>
            <span>Characters: <strong className="text-slate-600 dark:text-slate-400">{stats.characters}</strong></span>
          </div>
          <span>Est. Reading Time: <strong className="text-slate-600 dark:text-slate-400">{stats.readTime} min</strong></span>
        </div>
      )}
      {showUncertainPanel && (
        <div className="border-t border-slate-200 dark:border-slate-800/80 p-4 bg-slate-50/20 dark:bg-slate-950/10">
          <UncertainWordPanel
            items={uncertainItems}
            editor={editor}
            onConfirm={handleConfirm}
            onCorrect={handleCorrect}
            aiModeEnabled={aiModeEnabled}
            aiAvailable={aiAvailable}
            onProofread={aiModeEnabled ? handleProofread : undefined}
            proofreading={proofreading}
            proofreadError={proofreadError}
            proofreadSummary={proofreadSummary}
            wordSuggestions={wordSuggestions}
            textEdits={textEdits}
            onApplyAllSuggestions={handleApplyAllSuggestions}
            onDismissWordSuggestion={handleDismissWordSuggestion}
            onApplyTextEdit={handleApplyTextEdit}
            onDismissTextEdit={handleDismissTextEdit}
            onClearSuggestions={handleClearSuggestions}
          />
        </div>
      )}
    </div>
  );
}
