# AI Typist

Web-based AI typist application with **Image-to-Document (OCR)**, a **Gemini AI Proofreading & 5-step Multimodal OCR Agent**, and **Voice-to-Text** features.

- **Backend:** Python FastAPI — OCR on server, Gemini tool-calling agent, `.docx` export
- **Frontend:** React + TailwindCSS + TipTap rich text editor with header **AI Mode** toggle
- **Free defaults:** Tesseract OCR, EasyOCR fallback (optional), Web Speech API, Google Gemini API free tier (`gemini-3.5-flash-lite`)
- **Paid upgrades (config flags):** Google Cloud Vision, Google Speech-to-Text, OpenAI Whisper

---

## Screenshots

| Home (Light Mode) | Home (Dark Mode) |
|---|---|
| ![AI Typist Home — Light Mode](docs/screenshots/home-light.png) | ![AI Typist Home — Dark Mode](docs/screenshots/home-dark.png) |

| Image to Document & Smart AI Agent (`/ocr`) | Voice Typist (`/voice`) |
|---|---|
| ![Image to Document with Smart AI Agent](docs/screenshots/ocr-agent.png) | ![Voice Typist](docs/screenshots/voice-typist.png) |

---

## Features

| Feature | Free (default) | Paid / Optional upgrade (`.env` flag) |
|--------|----------------|---------------------------------------|
| OCR | Tesseract → optional EasyOCR fallback | `USE_GOOGLE_VISION=true` |
| AI OCR Agent | Gemini `gemini-3.5-flash-lite` (5-step tool-calling loop with image + confidence trace) | — |
| AI Proofreading | Human-in-the-loop Gemini proofreading for Hindi, English & regional scripts | — |
| Voice | Web Speech API (browser) | `USE_WHISPER` / `USE_GOOGLE_SPEECH` (hooks ready) |
| Export | python-docx | — |

Low-confidence OCR words are highlighted **orange** in the editor. Confirm, accept AI suggestions, or correct them before exporting.

---

## Prerequisites (Windows)

1. **Python 3.11+** — [python.org](https://www.python.org/downloads/)
2. **Node.js 20+** — [nodejs.org](https://nodejs.org/)
3. **Tesseract OCR** — [UB Mannheim installer](https://github.com/UB-Mannheim/tesseract/wiki)
   - During install, select **Hindi**, **English**, and any regional language packs you need
   - Default path: `C:\Program Files\Tesseract-OCR\tesseract.exe`
4. **Chrome or Edge** — required for Web Speech API (Hindi/English voice typing)

---

## Project structure

```
ai-typist/
├── backend/          # FastAPI, OCR providers, docx export
├── frontend/         # React + TipTap + Tailwind
├── docker-compose.yml
└── README.md
```

---

## Backend setup (Windows)

```powershell
cd ai-typist\backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
```

Edit `backend\.env`:

```env
TESSERACT_CMD=C:\Program Files\Tesseract-OCR\tesseract.exe
USE_GOOGLE_VISION=false
OCR_CONFIDENCE_THRESHOLD=0.75
CORS_ORIGINS=http://localhost:5173
# Optional — enables AI Proofreading & Smart AI OCR Agent (free tier available)
USE_GEMINI_PROOFREAD=true
GEMINI_MODEL=gemini-3.5-flash-lite
GEMINI_API_KEY=your_gemini_api_key_here
```

Start the API:

```powershell
uvicorn app.main:app --reload --port 8000
```

Health check: http://localhost:8000/health

---

## Frontend setup (Windows)

```powershell
cd ai-typist\frontend
npm install
copy .env.example .env
npm run dev
```

Open http://localhost:5173

The Vite dev server proxies `/api` to `http://localhost:8000` (see `vite.config.ts`).

---

## Usage

### Image to Document (`/ocr`)

1. Upload a photo of a handwritten or printed document
2. Set languages (e.g. `hin,eng` for Hindi + English)
3. With **AI Mode On** in the header (green dot when `GEMINI_API_KEY` is configured on the server) and **Smart AI Agent** checked, the backend runs up to **5 tool-calling steps** using the image + OCR confidence via Gemini:
   - `preprocess_image` (`adaptive_threshold`, `contrast_denoise`, `upscale_sharpen`)
   - `retry_ocr` (`tesseract`, `gemini_vision`, and optional `easyocr` / `google_vision`)
   - `flag_words_for_review` (marks suspect words with suggested fixes and reasons)
   - `export_to_word` (prepares a one-click `.docx` download)
4. Inspect the **AI Agent Trace** card (steps used, engine & confidence before/after) and review orange-highlighted uncertain words in the side panel
5. Optionally click **AI Proofread** for a human-in-the-loop cleanup pass — accept, edit, or keep each suggestion before exporting
6. Click **Download .docx** — uses Mangal / Noto Devanagari fonts when installed on Windows

### AI Mode Toggle (Header)

The header switch (**AI Mode On / Off**, saved in `localStorage`) controls AI features and shows live backend status from `GET /api/agent/status`:

- **Green dot:** AI Mode on and `GEMINI_API_KEY` is configured on the server
- **Amber dot:** AI Mode on, but `GEMINI_API_KEY` is not configured on the server
- **Indigo dot:** AI Mode on (backend status unreachable / waking up)
- **Gray dot:** AI Mode off

### Voice Typist (`/voice`)

1. Select speech language (e.g. Hindi India `hi-IN`)
2. Click **Start recording** — text appears live in the editor
3. Click anywhere to edit manually while or after speaking
4. Export to `.docx` when done

---

## Enabling Gemini AI & paid APIs

### Google Gemini AI (free tier available)

1. Get a free API key from [Google AI Studio](https://aistudio.google.com/apikey)
2. Set `GEMINI_API_KEY` in `backend/.env` (local) or in your Render service environment variables (production):

```env
USE_GEMINI_PROOFREAD=true
GEMINI_MODEL=gemini-3.5-flash-lite
GEMINI_API_KEY=your_gemini_api_key_here
```

The backend uses the Gemini **Interactions API** (`v1/interactions`) with `gemini-3.5-flash-lite` (no extra Python SDK required — uses `httpx`). Proofreading calls set `store: false`.

### Paid OCR / Speech upgrades

Set flags in `backend/.env` — no code changes required:

```env
USE_GOOGLE_VISION=true
GOOGLE_APPLICATION_CREDENTIALS=C:\path\to\service-account.json
```

```env
USE_WHISPER=true
OPENAI_API_KEY=sk-...
```

Restart the backend after changing `.env`.

---

## Docker (optional)

```powershell
cd ai-typist
docker compose up --build
```

---

## API endpoints

| Method | Path | Description |
|--------|------|-------------|
| GET | `/health` | Health + feature flags (includes `use_gemini_proofread`) |
| POST | `/api/ocr/extract` | Upload image → OCR JSON |
| POST | `/api/document/export-docx` | Editor JSON → `.docx` file |
| GET | `/api/agent/status` | Reports whether Gemini AI agent is configured on the server |
| POST | `/api/agent/proofread` | Text-only human-in-the-loop OCR proofreading suggestions |
| POST | `/api/agent/ocr-run` | Multimodal 5-step tool-calling OCR agent (image + initial OCR + trace) |

---

## Benchmarking (Hindi & English Pages)

Compare baseline Tesseract OCR vs. the 5-step Gemini OCR agent (CER/WER before & after, CSV + Markdown report). See [backend/scripts/README.md](backend/scripts/README.md) for dataset setup:

```powershell
cd ai-typist\backend
.\.venv\Scripts\python.exe scripts\eval_ocr_agent.py --dataset eval_pages --out eval_output --languages hin,eng --max-steps 5
```

---

## Troubleshooting

| Issue | Fix |
|-------|-----|
| `TesseractNotFoundError` | Set `TESSERACT_CMD` in `.env` to your `tesseract.exe` path |
| OCR returns empty text | Install `hin` / `eng` language packs; try **Preprocess image** |
| Voice not working | Use Chrome/Edge; allow microphone permission |
| Hindi font missing in Word | Install Mangal or Noto Sans Devanagari on Windows |

---

## License

MIT — uses open-source libraries (Tesseract, EasyOCR, TipTap, FastAPI).
