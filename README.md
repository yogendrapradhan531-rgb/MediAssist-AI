# MediAssist AI

**A human-in-the-loop clinical decision support system.** A patient submits their details and lab reports, the system drafts clinical notes, medication and diet suggestions, a deterministic rule engine screens the draft for safety conflicts, and a **doctor reviews, edits and approves** before anything reaches the patient.

> **Academic prototype.** Not a certified medical device. The AI never diagnoses or prescribes on its own, and the AI's raw output is never shown to patients. Final decisions always stay with a qualified healthcare professional.

![CI](https://github.com/yogendrapradhan531-rgb/MediAssist-AI/actions/workflows/ci.yml/badge.svg)

---

## Key Features

| Area | What it does |
|---|---|
| **Patient intake** | Form with consent checkbox, reference number and one-time access code |
| **Lab report OCR** | Upload PDFs, photos and scans (10 per upload, 20 per case); PyTesseract reads them, phone photos are straightened and enlarged first |
| **Report comparison** | Each report is marked *current* or *previous* with a date; the AI sees all of them, oldest first, so it can compare values |
| **AI drafting** | Diagnosis notes, medications and a dietitian-style diet plan from Gemini, or a clearly labelled mock generator when no key is set |
| **Safety rule engine** | Screens suggested drugs against the patient's medications and history (interactions, contraindications) **independently of the LLM**; flags show in red |
| **Doctor review** | JWT login, dashboard with every patient, draft and flag; edit, then approve or reject (one review per draft) |
| **Patient result page** | Reference number + access code shows only the doctor-approved advice |
| **Privacy** | De-identification before AI calls, encrypted lab files, audit log, consent and privacy notice |
| **Admin** | Add or deactivate doctors, view the audit log, permanently delete a patient's data |

## Safety Design

1. Emergency and conflict detection (`rule_engine.py`) is **deterministic code, not the LLM**. The AI cannot override it.
2. Every draft passes through the rule engine **before** a doctor sees it.
3. Only a **logged-in doctor's approval** releases anything to the patient.
4. Names, phone numbers, emails, Aadhaar/PAN-like numbers and identifier lines are **removed before text is sent to Gemini** (`deid.py`).

## Tech Stack

| Layer | Technology |
|---|---|
| Frontend | React 19, Vite, Tailwind CSS v4, React Router, lucide-react |
| Backend | Python, FastAPI, SQLAlchemy 2, Pydantic 2 |
| Database | PostgreSQL (SQLite fallback for local use), Alembic migrations |
| Auth | JWT (python-jose), bcrypt password hashing, roles: `admin` and `doctor` |
| AI | Google Gemini API (mock fallback) |
| OCR | PyTesseract, pdf2image / Poppler, pypdf, Pillow |
| Security | Fernet encryption for stored files, in-memory rate limiting |
| DevOps | Docker, docker-compose, GitHub Actions CI |
| Testing | pytest, httpx |

## Project Structure

```
MediAssist-AI/
├── backend/
│   ├── main.py             All API endpoints
│   ├── models.py           Patient, Doctor, Draft, Approval, LabReport, AuditLog tables
│   ├── schemas.py          Request/response validation
│   ├── database.py         PostgreSQL / SQLite connection
│   ├── auth.py             JWT login and password hashing
│   ├── ai_service.py       Draft generation (Gemini or mock)
│   ├── rule_engine.py      Medication / history conflict screening
│   ├── diet_planner.py     Rule-based diet plan (used when Gemini is off)
│   ├── ocr_service.py      OCR for lab report photos, scans and PDFs
│   ├── lab_context.py      Combines all of a patient's reports for the AI
│   ├── deid.py             De-identification before AI calls
│   ├── file_crypto.py      Fernet encryption of stored lab files
│   ├── audit.py            Audit logging (no medical details stored)
│   ├── env_loader.py       Reads backend/.env
│   ├── seed.py             Creates the first (admin) doctor
│   ├── migrate.py          Applies Alembic migrations
│   ├── migrations/         Alembic revisions
│   ├── check_gemini.py     Checks that your Gemini key works
│   ├── test_api.py         End-to-end API tests
│   ├── test_migrations.py  Migration tests
│   ├── Dockerfile
│   ├── requirements.txt
│   └── requirements-dev.txt
├── frontend-react/
│   ├── src/
│   │   ├── pages/          PatientIntake, PatientStatus, DoctorLogin,
│   │   │                   DoctorDashboard, AdminPage, PrivacyNotice
│   │   ├── components/     LabReportUploader, DietPlanView
│   │   ├── lib/api.js      Central API client
│   │   └── App.jsx         Routing
│   ├── Dockerfile, nginx.conf
│   ├── vercel.json, public/_redirects     SPA routing for Vercel / Netlify
│   └── package.json
├── testing/
│   └── make_nhanes_lab_reports.py          Builds test lab images from NHANES data
├── .github/workflows/ci.yml                Tests + frontend build + Docker builds
├── docker-compose.yml
└── .env.docker.example
```

## How It Works

1. **Intake:** the patient fills the form and ticks consent. The case is saved as `pending` and the patient gets a reference number and a one-time access code.
2. **Lab reports (optional):** the patient uploads reports, marked current or previous. OCR text is saved, and the original file is stored encrypted.
3. **Draft:** a doctor clicks *Generate AI Draft*. All lab reports go to the AI (de-identified), which produces notes, medications and a diet plan. Status becomes `draft_generated`.
4. **Screening:** the rule engine checks the suggested drugs against the patient's medications and history. Warnings are stored with the draft.
5. **Review:** the doctor edits, then approves or rejects. Status becomes `approved` or `rejected`.
6. **Result:** the patient enters their reference number and access code on `/status` and sees only the approved advice (or a "please visit the clinic" message).

Lost access code? A doctor can issue a new one from the patient's card; the old code stops working.

## Quick Start (Docker)

```bash
cp .env.docker.example .env        # fill in POSTGRES_PASSWORD, JWT_SECRET, FILE_ENCRYPTION_KEY
docker compose up --build
docker compose exec backend python seed.py     # first time only
```

- App: http://localhost:5500
- API docs: http://localhost:8000/docs

Generate the secrets:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"                      # JWT_SECRET
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"   # FILE_ENCRYPTION_KEY
```

## Run Locally

### 1. Database (optional)

If `DATABASE_URL` is not set, the backend uses a local SQLite file (`backend/mediassist.db`). For PostgreSQL:

```bash
sudo -u postgres psql -c "CREATE USER mediassist WITH PASSWORD 'mediassist123';"
sudo -u postgres psql -c "CREATE DATABASE mediassist OWNER mediassist;"
```

### 2. Backend

```bash
cd backend
python -m venv venv
source venv/bin/activate            # Windows: venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                # then edit .env
python seed.py                      # creates the first doctor (run once)
uvicorn main:app --reload
```

Backend: http://127.0.0.1:8000 (interactive docs at `/docs`).
Demo login created by `seed.py`: `doctor@mediassist.local` / `doctor123`. **Change this outside local testing** by setting `DEMO_DOCTOR_EMAIL` and `DEMO_DOCTOR_PASSWORD` before running `seed.py`.

### 3. Frontend

```bash
cd frontend-react
npm install
npm run dev
```

Opens at http://127.0.0.1:5500.

| Page | URL |
|---|---|
| Patient intake | `/` |
| Check my result | `/status` |
| Doctor login | `/doctor/login` |
| Doctor dashboard | `/doctor/dashboard` |
| Admin (users, audit log) | `/doctor/admin` |
| Privacy notice | `/privacy` |

### 4. OCR tools

The Tesseract **program** must be installed separately from the Python package.

| OS | Tesseract | Poppler (scanned PDFs only) |
|---|---|---|
| Ubuntu/Debian | `sudo apt-get install tesseract-ocr` | `sudo apt-get install poppler-utils` |
| macOS | `brew install tesseract` | `brew install poppler` |
| Windows | [UB-Mannheim installer](https://github.com/UB-Mannheim/tesseract/wiki) | [poppler-windows](https://github.com/oschwartz10612/poppler-windows) |

If they are not on `PATH`, set `TESSERACT_CMD` and `POPPLER_PATH` in `backend/.env`.

## Configuration

Set these in `backend/.env` (see `backend/.env.example`):

| Variable | Purpose |
|---|---|
| `GEMINI_API_KEY` | Real AI drafts from [Google AI Studio](https://aistudio.google.com/apikey). Empty means the mock generator |
| `GEMINI_MODEL` | Optional. Default auto-picks a Flash model your key can use |
| `JWT_SECRET` | Keeps doctors logged in across restarts (random if unset) |
| `DATABASE_URL` | PostgreSQL URL. Empty means SQLite |
| `ALLOWED_ORIGINS` | Comma-separated frontend URLs allowed to call the API |
| `FILE_ENCRYPTION_KEY` | Key for encrypted lab files. If empty, one is created in `backend/secrets/`. **Back it up** |
| `AI_DEIDENTIFY` | `1` removes names, phones and IDs before AI calls (recommended) |
| `REQUIRE_REGISTRATION_NUMBER` | `1` requires a doctor's registration number before approving |
| `AUTO_MIGRATE` | `1` runs migrations on startup. Use `0` with several server processes and run `python migrate.py` per deploy |
| `MAX_UPLOAD_MB` | Upload size limit (default 10) |
| `TESSERACT_CMD`, `POPPLER_PATH` | OCR tool locations if not on `PATH` |

Frontend (`frontend-react/.env`): `VITE_API_BASE` is the backend URL.

## API Access Rules

| Endpoint | Access |
|---|---|
| `POST /patients` | Public (returns the access code once) |
| `POST /patients/{id}/lab-reports`, `/upload-lab-report` | Patient's access code or doctor token; only until the case is reviewed |
| `POST /patient-portal/status` | Reference number + access code (rate-limited) |
| `POST /auth/login`, `POST /auth/token` | Public (rate-limited) |
| `GET /patients…`, `generate-draft`, `/doctor/…`, original lab files | Doctor JWT |
| `/admin/doctors`, `/admin/audit-log`, `DELETE /admin/patients/{id}` | Admin JWT |

On first start, the earliest doctor becomes the admin.

## Database Migrations (Alembic)

```bash
python migrate.py                                    # bring the database up to date
alembic current                                      # show current revision
alembic history                                      # list migrations
alembic revision --autogenerate -m "add allergies"   # after editing models.py (review the file!)
alembic downgrade -1                                 # undo the last migration
```

Databases made by older versions are adopted automatically without data loss. Back up production data before migrating.

## Testing

```bash
cd backend
pip install -r requirements-dev.txt
pytest -q
```

Covers the full API flow (intake, OCR, draft, rules, login, approval) and the migrations. GitHub Actions runs the tests, the frontend build and both Docker builds on every push.

**Sample lab reports:** `testing/make_nhanes_lab_reports.py` turns real, de-identified CDC NHANES 2017-2018 results into uploadable images:

```bash
pip install pandas
python ../testing/make_nhanes_lab_reports.py --diabetic      # or --kidney, --anemic, --count 10
```

## Deployment

| Part | Where |
|---|---|
| Backend | [Render](https://render.com) web service + Render PostgreSQL. Set `DATABASE_URL`, `JWT_SECRET`, `ALLOWED_ORIGINS`, optionally `GEMINI_API_KEY` |
| Frontend | [Vercel](https://vercel.com) or [Netlify](https://netlify.com). Build: `npm run build`, output: `dist`, env: `VITE_API_BASE` |

**Before going live:** change the demo doctor password, set a persistent `JWT_SECRET` and `FILE_ENCRYPTION_KEY`, and use a shared store like Redis for rate limiting if you run more than one server process (the current limiter is in-memory).

## Limitations (Prototype Scope)

- The rule engine's interaction data is **illustrative, not a certified clinical drug database**. It demonstrates the architecture (screen before the doctor sees it), not production medical logic.
- The mock AI generator is keyword-based. Set `GEMINI_API_KEY` for real LLM drafts.
- OCR accuracy depends on image quality. Handwritten or noisy scans may be read poorly.
- There is no retrieval over a clinical knowledge base (RAG) yet; the AI uses the patient's data and lab reports only.

## Future Work

- RAG over an approved clinical knowledge base (e.g. ChromaDB)
- Certified drug-interaction database
- Redis-backed rate limiting
- Automated end-to-end UI tests

## Disclaimer

For educational use only. Not a substitute for professional medical judgment. Do not use with real patient data without proper security, compliance and clinical validation.
