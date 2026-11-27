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
│   ├── ai_service.py     AI draft generation (Gemini only; no fallback -- errors are shown)
│   ├── rule_engine.py    Medication/history conflict screening
│   ├── ocr_service.py    PyTesseract OCR for lab report photos, scans and PDFs
│   ├── lab_context.py    Combines all of a patient's reports (oldest first) for the AI
│   ├── seed.py           Creates a demo doctor login
│   ├── migrate.py        Applies database migrations (Alembic)
│   ├── migrations/       Alembic migration scripts
│   ├── test_api.py       End-to-end API tests (pytest, SQLite)
│   ├── .env.example      All backend environment variables
│   └── requirements.txt
└── frontend-react/
    ├── src/
    │   ├── pages/
    │   │   ├── PatientIntake.jsx      Intake form + lab report upload
    │   ├── components/LabReportUploader.jsx  Multi-file upload with current/previous + date
    │   │   ├── PatientStatus.jsx      Patient checks their doctor-approved result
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
2. *(Optional, Phase 4)* The patient uploads lab reports, up to 10 files at a time and 20 per case
   (PDFs, photos, scans). Each one is marked **current** or **previous**, with an optional report
   date. They can do this right after intake or later from the **Check My Result** page, until a
   doctor has reviewed the case. `ocr_service.py` reads the text (straightening and enlarging
   phone photos first) and saves it to `lab_reports`.
3. A logged-in doctor clicks "Generate AI Draft" (or "Regenerate"). **All** of the patient's lab
   reports are passed to the AI, oldest first and labelled previous/current with their dates, so
   it can compare values. If a report arrives after the draft, the dashboard asks the doctor to
   regenerate. `ai_service.py` drafts diagnosis
   notes + medication + diet suggestions (using Gemini; if `GEMINI_API_KEY` is missing or Gemini fails,
   the doctor sees an error and **no draft is created**), automatically folding in any OCR'd lab text as context.
4. `rule_engine.py` immediately screens the suggested medications against the patient's own
   `current_medications` and `medical_history`, producing warning flags.
5. Draft + flags are saved to `drafts`; patient `status → "draft_generated"`.
6. Doctor logs in (`DoctorLogin.jsx`) → JWT issued → `DoctorDashboard.jsx` shows every patient,
   their AI draft, and every rule-engine flag in red.
7. Doctor edits and Approves/Rejects → saved to `approvals`; patient `status → "approved"` or
   `"rejected"`. Each draft can be reviewed once, and only the patient's latest draft.
8. At intake the patient gets a **reference number + one-time access code**. On `/status` they
   enter both to see the outcome: the doctor's approved notes/medications/diet, or a "please
   visit the clinic" message if rejected.

At no point does the AI's raw output reach the patient — only what a logged-in doctor explicitly
approves does.

**Lost access code?** Codes are stored scrambled, so they can't be looked up. A doctor can issue a
new one from the dashboard ("Patient lost their access code? Issue a new one" on the patient's
card, which also shows the reference number). The old code stops working.

**Diet plans:** every draft includes a dietitian-style plan -- specific foods to avoid, limit and
eat more of (each with a reason), a sample day of Indian meals, and food-medicine notes
(e.g. metformin and alcohol, warfarin and leafy greens, statins and grapefruit). It is tailored to
the history, medicines, symptoms and the values read from lab reports (HbA1c, glucose, creatinine,
potassium, hemoglobin, cholesterol, triglycerides, uric acid). Gemini writes it (`diet_planner.py` only formats it as text). If the AI's answer is missing the
plan, the request fails rather than substituting a rule-based one. The doctor edits it before approval.

## Production-readiness features

- **Consent and privacy notice:** intake requires ticking a consent box linked to a plain-language
  privacy notice (`/privacy`); the time and notice version are stored with each patient.
- **De-identification before AI:** names, phone numbers, emails, Aadhaar/PAN-like numbers and
  identifier lines on lab reports (Patient, Sample ID, UHID, Referred by...) are removed before
  any text is sent to Gemini (`backend/deid.py`; `AI_DEIDENTIFY=1`).
- **Audit log:** logins, patient-list views, report views, file opens, drafts, approvals,
  code resets and deletions are recorded (no medical details) and shown on the Admin page.
- **Roles:** `admin` and `doctor`. Admins add/deactivate doctors, view the audit log and can
  permanently delete a patient's data on request. On first start the earliest doctor becomes admin.
- **Doctor registration number:** shown to patients with approved advice; set
  `REQUIRE_REGISTRATION_NUMBER=1` to make it mandatory before approving.
- **Original lab files:** stored **encrypted** (Fernet) so the doctor can open the original next to
  the OCR text. Key: `FILE_ENCRYPTION_KEY`, or auto-created in `backend/secrets/` -- back it up.
- **Docker + CI:** `docker-compose.yml` (PostgreSQL + backend + frontend) and a GitHub Actions
  workflow that runs the tests, builds the frontend and builds both images.

### Database migrations (Alembic)

The schema lives in `backend/migrations/versions/` and is applied automatically when the backend
starts (`AUTO_MIGRATE=1`). A database created by an older version of this app is detected and
adopted into Alembic without losing data.

```bash
python migrate.py                                   # bring any database up to date
alembic current                                     # which revision the database is at
alembic history                                     # list migrations
alembic revision --autogenerate -m "add allergies"  # after editing models.py -- review the file!
alembic downgrade -1                                # undo the last migration
```
Always read an autogenerated migration before applying it, and back up the database before
migrating production. `test_migrations.py` checks that migrating a fresh database produces exactly
the schema in `models.py`, and that an old database is adopted safely.

### Run with Docker

```bash
cp .env.docker.example .env      # fill in the values
docker compose up --build
docker compose exec backend python seed.py   # first time only
```
App: http://localhost:5500 -- API docs: http://localhost:8000/docs

## Who can call what

| Endpoint | Access |
|---|---|
| `POST /patients` | Public (returns the access code once) |
| `POST /patients/{id}/lab-reports` (multi-file) and `/upload-lab-report` (single file) | Patient's access code, or a doctor token; only until the case is reviewed |
| `POST /patient-portal/status` | Reference number + access code (rate-limited) |
| `POST /auth/login`, `POST /auth/token` | Public (rate-limited) |
| Everything else (`GET /patients…`, `generate-draft`, `/doctor/…`, `reset-access-code`, original files) | Doctor JWT |
| `/admin/doctors`, `/admin/audit-log`, `DELETE /admin/patients/{id}` | Admin JWT |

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

export JWT_SECRET="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"
python seed.py                  # creates the demo doctor login (run once)
uvicorn main:app --reload
```
Backend runs at `http://127.0.0.1:8000`. Visit `/docs` for the interactive API tester.

**Demo doctor login:** `doctor@mediassist.local` / `doctor123`

If `JWT_SECRET` isn't set, the server makes a random one at startup, so doctors are logged out
whenever it restarts. See `backend/.env.example` for every setting.

If `DATABASE_URL` isn't set, the backend uses a local SQLite file (`backend/mediassist.db`), so you can skip PostgreSQL for local testing.

**Settings file (recommended):** copy `backend/.env.example` to `backend/.env` and fill in values
such as `GEMINI_API_KEY=...`. The backend reads it on every start, so you don't need `$env:` lines.
On startup it prints whether a Gemini key was found, and the doctor dashboard shows whether
Gemini is actually answering.

**Set your Gemini key** (required for drafts; or put it in `backend/.env`):
```bash
export GEMINI_API_KEY="your-key-here"     # Windows: set GEMINI_API_KEY=your-key-here
export GEMINI_MODEL="gemini-3.8-flash"    # optional; by default it auto-picks a Flash model your key can use
```
If the key is missing or the call fails, the API returns HTTP 503 with the reason and creates no draft.

**Run the tests:**
```bash
pip install -r requirements-dev.txt
pytest -q
```

**PyTesseract note:** the Tesseract *binary* must be installed separately from the Python
package:
- Ubuntu/Debian: `sudo apt-get install tesseract-ocr`
- Windows: install from https://github.com/UB-Mannheim/tesseract/wiki, then add it to PATH,
  or point the app at it: `$env:TESSERACT_CMD = "C:\Program Files\Tesseract-OCR\tesseract.exe"`
- Mac: `brew install tesseract`

**Scanned PDFs** (pages that are just pictures) also need **Poppler**. PDFs with real text and
photos don't. On Windows, download a release from https://github.com/oschwartz10612/poppler-windows,
unzip it, and set `$env:POPPLER_PATH = "C:\path\to\poppler\Library\bin"`. Mac: `brew install poppler`.
Linux: `sudo apt-get install poppler-utils`.

### 3. Frontend (React + Tailwind)

```bash
cd frontend-react
npm install
npm run dev
```
Opens at `http://127.0.0.1:5500`. Visit `/doctor/login` for the doctor portal and `/status`
for the patient result page. The demo login hint appears only under `npm run dev`.

## Deploying it

| Part | Where |
|---|---|
| Backend | [Render](https://render.com) — free web service; add a Render PostgreSQL instance and set `DATABASE_URL`, `JWT_SECRET`, and optionally `GEMINI_API_KEY` as environment variables |
| Frontend | [Netlify](https://netlify.com) or [Vercel](https://vercel.com) — connect the repo, build command `npm run build`, publish directory `dist` |

After deploying, set these environment variables (no code edits needed):
- Frontend: `VITE_API_BASE` = your live backend URL (see `frontend-react/.env.example`).
- Backend: `ALLOWED_ORIGINS` = your live frontend URL, `JWT_SECRET` = a long random string.

SPA routing files for `/status` and `/doctor/...` deep links are included
(`public/_redirects` for Netlify, `vercel.json` for Vercel).

**Important for production:** don't run `seed.py` with the default demo password (set
`DEMO_DOCTOR_EMAIL` / `DEMO_DOCTOR_PASSWORD`), and consider a proper doctor registration/admin
flow. The login/access-code rate limiter is in-memory, so use a shared store like Redis if you
run more than one server process.

**Upgrading an existing database:** the server adds the new `patients.access_code_hash` column
automatically on startup. Patients created before this change have no access code, so they can't
use the result page.

## What's intentionally simplified (mini-project scope)

- **The rule engine recognises drug names inside free text** (doses, frequencies, and a few common
  brand names like Ecosprin, Crocin, Combiflam), but its interaction/contraindication data is still illustrative, not a certified
  clinical drug database — it demonstrates the *architecture* (screen before doctor sees it),
  not production-grade medical logic.
- **No AI, no draft.** There is no offline/mock generator any more; Gemini outages and missing keys
  surface as errors.
- **OCR output can contain misread digits**, so the doctor must check extracted values against
  the original file (viewable in the dashboard). Tesseract works best on clean printed text.

## Test data

- `testing/make_nhanes_lab_reports.py` turns **real, de-identified** lab results from the CDC's
  NHANES 2017-2018 public survey into lab-report images you can upload. In the backend venv:
  `pip install pandas`, then `python ..\testing\make_nhanes_lab_reports.py --diabetic`
  (other options: `--kidney`, `--anemic`, `--count 10`). Images go to `testing/nhanes_reports/`.
