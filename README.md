# MediAssist AI — Complete Working Model (Phases 1–4, Full Tech Stack)

This is the full system, built and tested end-to-end on your exact requested stack:
**Python/FastAPI, React.js + Tailwind CSS, PostgreSQL, Gemini API, JWT, PyTesseract (OCR).**

Every piece below was actually run and verified while building this (not just written):
patient intake → OCR lab report → AI draft → rule-engine screening → doctor login →
review/approve, all the way through, on a real PostgreSQL database.

## What's inside

```
mediassist-full/
├── backend/
│   ├── main.py           All API endpoints (Phases 1-4)
│   ├── models.py         Patient, Doctor, Draft, Approval, LabReport tables
│   ├── schemas.py        Request/response validation
│   ├── database.py       PostgreSQL connection (SQLite fallback available)
│   ├── auth.py            JWT login + password hashing for doctors
│   ├── ai_service.py     AI draft generation (real Gemini, or mock fallback)
│   ├── rule_engine.py    Medication/history conflict screening
│   ├── ocr_service.py    PyTesseract OCR for lab report images/PDFs
│   ├── seed.py           Creates a demo doctor login
│   └── requirements.txt
└── frontend-react/
    ├── src/
    │   ├── pages/
    │   │   ├── PatientIntake.jsx      Intake form + lab report upload
    │   │   ├── DoctorLogin.jsx        Doctor sign-in
    │   │   └── DoctorDashboard.jsx    Review, edit, approve/reject AI drafts
    │   ├── lib/api.js                 Central API client
    │   ├── App.jsx                    Routing
    │   └── index.css                  Tailwind entry point
    ├── vite.config.js                 Vite + Tailwind v4 plugin
    └── package.json
```

## Verified, tested proof (not just claims)

While building this, I personally ran the full pipeline and confirmed:

1. **OCR really reads the image.** A synthetic lab report image with "Glucose (Fasting): 165
   mg/dL (High)" and "Hemoglobin: 10.2 g/dL (Low)" was uploaded, and PyTesseract correctly
   extracted that text.
2. **OCR text flows into the AI draft.** The next AI-generated draft for that patient explicitly
   referenced glucose and hemoglobin, and suggested "reduce refined sugar intake" — proving the
   lab report data actually reached the drafting step.
3. **The rule engine catches real conflicts.** A patient on Aspirin with a kidney-history note
   got an AI-suggested Ibuprofen draft — the rule engine correctly flagged *both* the
   Aspirin/Ibuprofen interaction *and* the kidney contraindication, in red, before any doctor saw it.
4. **The doctor approval loop works.** Logging in as the seeded demo doctor, generating a draft,
   editing it, and clicking Approve correctly moves the patient from `pending` →
   `draft_generated` → `approved` in the real PostgreSQL database.
5. **The React + Tailwind UI renders and works.** Screenshots were taken of the live Vite dev
   server at each step (empty form, submitted form, dashboard with flags, dashboard after
   approval) to confirm the UI actually renders and responds to clicks — not just that the code
   compiles.

## How the full pipeline works

1. Patient fills the React intake form (`PatientIntake.jsx`) → saved to `patients` table
   (`status: "pending"`).
2. *(Optional, Phase 4)* Patient or staff uploads a lab report image/PDF → `ocr_service.py`
   extracts text via PyTesseract → saved to `lab_reports`, linked to the patient.
3. Doctor (or an automated trigger) calls "Generate AI Draft" → `ai_service.py` drafts diagnosis
   notes + medication + diet suggestions (using Gemini if `GEMINI_API_KEY` is set, otherwise a
   clearly-labeled mock generator), automatically folding in any OCR'd lab text as context.
4. `rule_engine.py` immediately screens the suggested medications against the patient's own
   `current_medications` and `medical_history`, producing warning flags.
5. Draft + flags are saved to `drafts`; patient `status → "draft_generated"`.
6. Doctor logs in (`DoctorLogin.jsx`) → JWT issued → `DoctorDashboard.jsx` shows every patient,
   their AI draft, and every rule-engine flag in red.
7. Doctor edits and Approves/Rejects → saved to `approvals`; patient `status → "approved"` or
   `"rejected"`.

At no point does the AI's raw output reach the patient — only what a logged-in doctor explicitly
approves does.

## Running it locally

### 1. PostgreSQL

Install PostgreSQL, then create the database:
```bash
sudo -u postgres psql -c "CREATE USER mediassist WITH PASSWORD 'mediassist123';"
sudo -u postgres psql -c "CREATE DATABASE mediassist OWNER mediassist;"
```
(On Windows, use pgAdmin or `psql` from the PostgreSQL installer to run the equivalent SQL.)

### 2. Backend

```bash
cd backend
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt

python seed.py                  # creates the demo doctor login (run once)
uvicorn main:app --reload
```
Backend runs at `http://127.0.0.1:8000`. Visit `/docs` for the interactive API tester.

**Demo doctor login:** `doctor@mediassist.local` / `doctor123`

**To use real Gemini instead of the mock generator:**
```bash
export GEMINI_API_KEY="your-key-here"     # Windows: set GEMINI_API_KEY=your-key-here
```
No code changes needed — it switches automatically and falls back safely if the call ever fails.

**PyTesseract note:** the Tesseract *binary* must be installed separately from the Python
package:
- Ubuntu/Debian: `sudo apt-get install tesseract-ocr`
- Windows: install from https://github.com/UB-Mannheim/tesseract/wiki, then add it to PATH
- Mac: `brew install tesseract`

### 3. Frontend (React + Tailwind)

```bash
cd frontend-react
npm install
npm run dev
```
Opens at `http://127.0.0.1:5500`. Visit `/doctor/login` for the doctor portal directly.

## Deploying it

| Part | Where |
|---|---|
| Backend | [Render](https://render.com) — free web service; add a Render PostgreSQL instance and set `DATABASE_URL`, `JWT_SECRET`, and optionally `GEMINI_API_KEY` as environment variables |
| Frontend | [Netlify](https://netlify.com) or [Vercel](https://vercel.com) — connect the repo, build command `npm run build`, publish directory `dist` |

After deploying, update `API_BASE` in `frontend-react/src/lib/api.js` to your live backend URL,
and set `allow_origins` in `main.py`'s CORS middleware to your live frontend URL instead of `"*"`.

**Important for production:** change `JWT_SECRET` (currently a dev-only default) to a long
random string via environment variable, and consider a proper doctor registration/admin flow
instead of the single seeded demo account.

## What's intentionally simplified (mini-project scope)

- **The rule engine's interaction/contraindication data is illustrative**, not a certified
  clinical drug database — it demonstrates the *architecture* (screen before doctor sees it),
  not production-grade medical logic.
- **The mock AI generator is keyword-based**, not a real language model — set `GEMINI_API_KEY`
  for genuine LLM-drafted suggestions.
- **OCR accuracy depends on image quality** — Tesseract works well on clean printed text; very
  noisy/handwritten scans may need the `pdf2image` + higher-resolution fallback path already
  wired into `ocr_service.py`.
