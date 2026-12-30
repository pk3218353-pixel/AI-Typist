# OCR Agent 20-Page Benchmark

Evaluates **baseline Tesseract OCR** vs. the **5-step multimodal Gemini OCR Agent** on Hindi and English pages, recording Character Error Rate (CER), Word Error Rate (WER), mean confidence, and tool steps taken.

## 1. Prepare 20 Test Pages

Place 20 image + ground-truth text pairs in a folder (e.g., `eval_pages/`):

```text
eval_pages/
├── hi_01.jpg
├── hi_01.txt   # Exact UTF-8 ground-truth text
├── ...
├── hi_10.jpg
├── hi_10.txt
├── en_01.png
├── en_01.txt
├── ...
├── en_10.png
└── en_10.txt
```

## 2. Run the Benchmark

From `backend/` (with `GEMINI_API_KEY` set in `.env` or environment):

```powershell
.\.venv\Scripts\python.exe scripts\eval_ocr_agent.py --dataset eval_pages --out eval_output --languages hin,eng --max-steps 5
```

Or check baseline Tesseract only (no API calls):

```powershell
.\.venv\Scripts\python.exe scripts\eval_ocr_agent.py --dataset eval_pages --out eval_output --baseline-only
```

## 3. Outputs

- `eval_output/results.csv` — per-page metrics (`before_cer`, `after_cer`, `before_wer`, `after_wer`, `steps_used`, `actions`)
- `eval_output/report.md` — Markdown summary table grouped by `all`, `hindi`, `english`, and `mixed`
