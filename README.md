# JUSTICE AI

AI-assisted FIR analysis and investigation support dashboard, built for hackathon demos.
Upload an FIR image, extract and clean text, generate investigative questions, profiles,
a roadmap, and locations, then export/share a concise PDF report.

## Feature Highlights

* Robust OCR pipeline (upscale → denoise → CLAHE → adaptive threshold → deskew) for noisy FIR scans.
* AI cleanup of OCR text, with automatic fallback from Gemini to OpenAI when Gemini is unavailable.
* Character questions, profiles, locations, and a chronological investigation roadmap generated from FIR context.
* Map visualization of detected locations (MapLibre + Nominatim) and a context-aware chat advisor.
* PDF report generation and optional email delivery via SMTP; rescan flow to iterate after manual edits.

## Requirements

* Python 3.10+
* System dependency: Tesseract OCR must be installed and on PATH.
* Python packages: see `requirements.txt`.

## Environment Variables

Copy `.env.example` to `.env` and fill in what you have:

| Variable | Required for | Notes |
|---|---|---|
| `GEMINI_API_KEY` | Gemini calls | Forwarded to your Apps Script proxy as part of the request body. |
| `GEMINI_APPS_SCRIPT_URL` | Gemini calls (primary path) | Deployed Apps Script Web App URL that fronts Gemini. |
| `OPENAI_API_KEY` | Fallback AI + non-chatbot features | Used automatically if Gemini fails/is unset. |
| `REPORT_EMAIL_USER` / `REPORT_EMAIL_PASSWORD` | Email delivery only | Gmail needs an **App Password**, not your normal login password. |

If neither Gemini nor OpenAI is configured, AI-dependent routes return a clear
JSON error (`AIServiceError`) instead of crashing — OCR and PDF export still work.

## Setup

```bash
python -m venv venv
# Windows PowerShell:
.\venv\Scripts\Activate.ps1
# Linux/Mac:
source venv/bin/activate

pip install -r requirements.txt
cp .env.example .env   # then edit .env
```

Install Tesseract:
* **Windows:** download from https://github.com/UB-Mannheim/tesseract/wiki and ensure `tesseract.exe` is on PATH.
* **Mac:** `brew install tesseract`
* **Linux:** `sudo apt-get install tesseract-ocr`

## Run (dev)

```bash
python run.py
# or:
export FLASK_APP=run.py   # Windows: set FLASK_APP=run.py
flask run
```

Open http://127.0.0.1:5000/ in your browser.

## Usage Flow

1. Upload an FIR image → OCR + AI cleanup runs automatically.
2. Review/edit the extracted text and hit **Rescan** to regenerate AI insights.
3. Explore character/entity cards, the roadmap, and the location map; chat with the FIR-aware advisor.
4. Download the PDF or send it via email (requires SMTP credentials in `.env`).

## Project Structure

```
justice-ai/
├── run.py                        Flask entrypoint
├── requirements.txt
├── .env.example
├── app/
│   ├── __init__.py                App factory (config, upload dirs, blueprint registration)
│   ├── routes.py                  All HTTP routes: upload, rescan, chat, PDF, email
│   ├── services/
│   │   ├── ocr_service.py         Image preprocessing + Tesseract OCR
│   │   ├── ai_service.py          Gemini/OpenAI provider abstraction + fallback + JSON parsing
│   │   ├── fir_analyzer.py        FIR-specific prompts: cleanup, questions, profiles, roadmap, locations, chat
│   │   ├── geocode_service.py     Nominatim geocoding for the map
│   │   ├── pdf_service.py         reportlab-based PDF report builder
│   │   └── email_service.py       SMTP report delivery
│   ├── templates/
│   │   ├── base.html
│   │   ├── landing.html
│   │   └── dashboard.html
│   └── static/
│       ├── css/style.css
│       └── js/dashboard.js        Upload, rescan, tabs, map rendering, chat — vanilla JS, no build step
├── uploads/                       Uploaded images + per-case JSON state (gitignored)
└── reports/                       Generated PDF reports (gitignored)
```

## How Each Piece Works

### OCR pipeline (`ocr_service.py`)
FIR scans are usually phone photos: low resolution relative to what Tesseract's
LSTM engine wants, unevenly lit, and slightly rotated. Each preprocessing step
targets one of those problems specifically:
- **Upscale** — small text becomes legible at higher pixel counts.
- **Denoise** (`fastNlMeansDenoising`) — removes camera/JPEG grain without blurring glyph edges.
- **CLAHE** — local contrast equalization, so a shadow across half the page doesn't wreck thresholding.
- **Adaptive threshold** — a per-region black/white cutoff instead of one global value.
- **Deskew** — corrects a few degrees of rotation, which measurably hurts OCR accuracy.

If the processed pipeline yields very little text, the code automatically retries
OCR on the untouched original image and keeps whichever result is longer.

### AI provider fallback (`ai_service.py`)
One function (`generate`) tries Gemini first, then OpenAI, and only raises if both
fail. Every other module calls through this single choke point, so the fallback
logic, timeout handling, and JSON-extraction-from-markdown-fences logic exist in
exactly one place.

### FIR analysis (`fir_analyzer.py`)
Each output (questions, profiles, roadmap, locations) is its own small prompt
rather than one giant prompt for everything. That means:
- Re-running just the roadmap after a manual text edit doesn't cost re-generating
  profiles too.
- A malformed JSON response from one call doesn't take down the rest of the page.
- Prompts stay small and easy to tune independently.

All prompts explicitly instruct the model to treat gaps as gaps (not to invent
facts), since this output is meant as investigative leads for a human to verify —
not as findings of fact.

### PDF report (`pdf_service.py`)
Built with `reportlab`'s Platypus flowables (`Paragraph`/`Table`) rather than
raw canvas drawing, so a case with 3 profiles and a case with 15 both lay out
correctly without extra code. The PDF is generated from whatever is currently
saved for the case — not re-run through AI — so it always matches what's on
screen.

### Frontend (`dashboard.html` / `dashboard.js` / `style.css`)
No build step, no framework — a single vanilla JS file talking to `/api/*`
JSON endpoints. This keeps the whole client auditable in one file, which
matters for a hackathon demo where someone will inevitably ask "wait, what
does this button actually do."

## Notes and Troubleshooting

* **Empty/poor OCR** — verify Tesseract is installed and on PATH (`tesseract --version`
  in a terminal), and that the uploaded image is reasonably legible; the pipeline
  upscales/denoises automatically but can't recover text that isn't visible in the source.
* **AI calls failing** — check `GEMINI_APPS_SCRIPT_URL`/`GEMINI_API_KEY` or
  `OPENAI_API_KEY` in `.env`. The app automatically falls back to OpenAI when Gemini
  is unavailable; if both are unset you'll get an explicit error, not silent failure.
* **Email fails** — Gmail requires an **App Password** (not your account password)
  when 2FA is enabled, and may block "less secure app" SMTP entirely depending on
  account settings.
* **Data sensitivity** — this is a hackathon demo. Uploaded images and extracted
  text are sent to third-party AI APIs (Gemini/OpenAI) and stored as plain JSON
  under `uploads/`. Do not use with real case data without adding proper access
  control, encryption at rest, and a data-retention policy.

## License

Internal hackathon project; adapt as needed.
