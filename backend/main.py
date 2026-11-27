"""
main.py
-------
The full MediAssist AI backend, covering Phases 1-4.

  Public (patient-facing)
    POST /patients                              patient intake -> returns a one-time access code
    POST /patients/{id}/lab-reports             upload 1-10 lab reports (current/previous + date each);
                                                needs the access code, or a doctor token
    POST /patients/{id}/upload-lab-report       older single-file version of the above
    POST /patient-portal/status                 patient checks their result with id + access code
                                                (only doctor-approved content is ever returned)

  Doctor-only (JWT required)
    POST /auth/login                            doctor login (JSON) -> JWT
    POST /auth/token                            same, OAuth2 form version (for the /docs "Authorize" button)
    GET  /patients, /patients/{id}              raw patient records
    GET  /patients/{id}/lab-reports             OCR'd lab reports
    POST /patients/{id}/generate-draft          AI draft + rule-engine screening
    GET  /patients/{id}/draft                   latest draft
    GET  /doctor/patients[/{id}]                dashboard data (patient + latest draft)
    POST /doctor/review/{draft_id}              approve / reject (once per draft)
    GET  /patients/{id}/lab-reports/{rid}/file  view the original uploaded file (decrypted)
    GET/PUT /auth/me                            own profile (registration number)

  Admin-only
    GET/POST /admin/doctors, POST /admin/doctors/{id}/active   manage doctor accounts
    GET  /admin/audit-log                       who did what, when
    DELETE /admin/patients/{id}                 erase a patient's data (DPDP right to erasure)

Run with: uvicorn main:app --reload
"""

import env_loader  # noqa: F401  (must be first: loads backend/.env before other modules read settings)

import asyncio
import json
import os
import time
from collections import defaultdict, deque
from datetime import date, datetime, timezone

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.concurrency import run_in_threadpool
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload, load_only

import models
import schemas
import triage
import file_crypto
from ai_service import AIUnavailableError, check_gemini, describe_gemini_setup, generate_draft
from audit import log_event
from auth import (
    create_access_token,
    generate_access_code,
    get_current_admin,
    get_current_doctor,
    get_optional_doctor,
    hash_password,
    normalize_access_code,
    verify_password,
)
from database import get_db, init_db
from deid import build_deidentifier
from lab_context import build_lab_context
from ocr_service import OCRUnavailableError, extract_text
from rule_engine import screen_draft

MAX_UPLOAD_BYTES = int(os.getenv("MAX_UPLOAD_MB", "10")) * 1024 * 1024
MAX_FILES_PER_UPLOAD = 10
MAX_REPORTS_PER_PATIENT = 20
REPORT_TYPES = ("current", "previous")
# Remove names, phone numbers and IDs from text before it goes to the external AI (on by default)
AI_DEIDENTIFY = os.getenv("AI_DEIDENTIFY", "1") != "0"
# Production: refuse approvals from doctors without a medical registration number on file
REQUIRE_REGISTRATION_NUMBER = os.getenv("REQUIRE_REGISTRATION_NUMBER", "0") == "1"
FILE_TYPES = {
    ".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
    ".bmp": "image/bmp", ".tif": "image/tiff", ".tiff": "image/tiff", ".webp": "image/webp",
}
ALLOWED_ORIGINS = [
    o.strip()
    for o in os.getenv("ALLOWED_ORIGINS", "http://127.0.0.1:5500,http://localhost:5500").split(",")
    if o.strip()
]

init_db()
print(f"[MediAssist] {describe_gemini_setup()}", flush=True)
if "GEMINI_API_KEY" in env_loader.OVERRIDDEN:
    print("[MediAssist] Note: an older GEMINI_API_KEY set in Windows/terminal was ignored; the .env value is used.", flush=True)

app = FastAPI(title="MediAssist AI - Full Backend (Phases 1-4)")

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)


@app.get("/")
def root():
    return {"message": "MediAssist AI backend is running. See /docs for the API."}


# ---------------------------------------------------------
# Helpers
# ---------------------------------------------------------
def _doctor_specialty(doctor: models.Doctor) -> str:
    """The specialty whose cases this doctor sees (no/unknown specialization = General Medicine)."""
    return triage.normalize_specialty(doctor.specialization) or triage.DEFAULT_SPECIALTY


def _patient_specialty(patient: models.Patient) -> str:
    return patient.specialty or triage.DEFAULT_SPECIALTY


def _can_access(doctor: models.Doctor, patient: models.Patient) -> bool:
    """Admins see every case; a doctor sees only cases routed to their own specialty."""
    return doctor.role == "admin" or _patient_specialty(patient) == _doctor_specialty(doctor)


def _visible_patients(db: Session, doctor: models.Doctor):
    q = db.query(models.Patient)
    if doctor.role != "admin":
        spec = _doctor_specialty(doctor)
        cond = models.Patient.specialty == spec
        if spec == triage.DEFAULT_SPECIALTY:
            cond = or_(cond, models.Patient.specialty.is_(None))
        q = q.filter(cond)
    return q


def _get_patient_or_404(db: Session, patient_id: int, doctor: models.Doctor | None = None) -> models.Patient:
    """With `doctor`, also enforces that the case belongs to that doctor's specialty."""
    patient = db.query(models.Patient).filter(models.Patient.id == patient_id).first()
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")
    if doctor is not None and not _can_access(doctor, patient):
        raise HTTPException(
            status_code=403,
            detail=f"This case is assigned to {_patient_specialty(patient)}, outside your specialty "
                   f"({_doctor_specialty(doctor)}). Ask the assigned department, or an admin, to transfer it.",
        )
    return patient


def _latest_draft(db: Session, patient_id: int) -> models.Draft | None:
    return (
        db.query(models.Draft)
        .filter(models.Draft.patient_id == patient_id)
        .order_by(models.Draft.created_at.desc(), models.Draft.id.desc())
        .first()
    )


def _access_code_matches(patient: models.Patient | None, code: str) -> bool:
    if not patient or not patient.access_code_hash:
        return False
    return verify_password(normalize_access_code(code), patient.access_code_hash)


# Very small in-memory limiter so access codes can't be brute-forced quickly.
# (Per process; use a shared store such as Redis if you run several workers.)
_FAILED_ATTEMPTS: dict[str, deque] = defaultdict(deque)
_MAX_FAILURES = 10
_WINDOW_SECONDS = 15 * 60


def _prune_attempts(attempts: deque, now: float) -> None:
    while attempts and now - attempts[0] > _WINDOW_SECONDS:
        attempts.popleft()


def _check_rate_limit(key: str):
    now = time.monotonic()
    if len(_FAILED_ATTEMPTS) > 1000:
        stale = []
        for k, q in _FAILED_ATTEMPTS.items():
            _prune_attempts(q, now)
            if not q:
                stale.append(k)
        for k in stale:
            _FAILED_ATTEMPTS.pop(k, None)
    attempts = _FAILED_ATTEMPTS.get(key)
    if not attempts:
        return
    _prune_attempts(attempts, now)
    if not attempts:
        _FAILED_ATTEMPTS.pop(key, None)
        return
    if len(attempts) >= _MAX_FAILURES:
        raise HTTPException(status_code=429, detail="Too many failed attempts. Please try again later.")


def _record_failure(key: str):
    _FAILED_ATTEMPTS[key].append(time.monotonic())


def _client_key(request: Request) -> str:
    return request.client.host if request.client else "unknown"


# =========================================================
# Phase 1 -- Patient intake (public)
# =========================================================
@app.post("/patients", response_model=schemas.PatientCreated)
def create_patient(patient: schemas.PatientCreate, request: Request, db: Session = Depends(get_db)):
    access_code = generate_access_code()
    specialty, reason = triage.route(patient.symptoms, patient.gender, patient.specialty)
    db_patient = models.Patient(
        **patient.model_dump(exclude={"consent", "specialty"}),
        specialty=specialty,
        routing_reason=reason,
        access_code_hash=hash_password(normalize_access_code(access_code)),
        consent_given_at=datetime.now(timezone.utc),
        consent_version=schemas.CONSENT_VERSION,
    )
    db.add(db_patient)
    db.commit()
    db.refresh(db_patient)
    log_event(db, "patient.created", request, patient_id=db_patient.id, actor_type="patient",
              detail=f"consent version {schemas.CONSENT_VERSION}; routed to {specialty}")
    return {
        "id": db_patient.id,
        "full_name": db_patient.full_name,
        "status": db_patient.status,
        "access_code": access_code,
        "specialty": specialty,
        "routing_reason": reason,
    }


@app.get("/specialties")
def list_specialties():
    """Departments a patient can pick at intake and an admin can assign to a doctor."""
    return {"specialties": triage.SPECIALTIES, "default": triage.DEFAULT_SPECIALTY}


@app.post("/patient-portal/status", response_model=schemas.PatientResult)
def patient_status(payload: schemas.PatientStatusRequest, request: Request, db: Session = Depends(get_db)):
    key = _client_key(request)
    _check_rate_limit(key)

    patient = db.query(models.Patient).filter(models.Patient.id == payload.patient_id).first()
    if not _access_code_matches(patient, payload.access_code):
        _record_failure(key)
        log_event(db, "portal.access_denied", request, patient_id=patient.id if patient else None)
        # Same message whether the id or the code is wrong, so ids can't be probed.
        raise HTTPException(status_code=404, detail="No submission matches that reference number and access code.")
    log_event(db, "portal.viewed", request, patient_id=patient.id, actor_type="patient")

    result = {
        "patient_id": patient.id,
        "full_name": patient.full_name,
        "status": patient.status,
        "submitted_at": patient.created_at,
        "can_upload_lab_reports": patient.status in ("pending", "draft_generated"),
        "lab_reports": [
            schemas.LabReportSummary.model_validate(r)
            for r in db.query(models.LabReport)
            .options(
                load_only(
                    models.LabReport.id,
                    models.LabReport.original_filename,
                    models.LabReport.report_type,
                    models.LabReport.report_date,
                    models.LabReport.uploaded_at,
                )
            )
            .filter(models.LabReport.patient_id == patient.id)
            .order_by(models.LabReport.uploaded_at.asc(), models.LabReport.id.asc())
            .all()
        ],
    }

    if patient.status in ("approved", "rejected"):
        approval = (
            db.query(models.Approval)
            .options(joinedload(models.Approval.doctor))
            .join(models.Draft, models.Approval.draft_id == models.Draft.id)
            .filter(models.Draft.patient_id == patient.id)
            .order_by(models.Approval.decided_at.desc(), models.Approval.id.desc())
            .first()
        )
        if approval:
            result["doctor_name"] = approval.doctor.name if approval.doctor else None
            result["doctor_registration_number"] = approval.doctor.registration_number if approval.doctor else None
            result["decided_at"] = approval.decided_at

        if patient.status == "approved" and approval:
            result.update(
                final_notes=approval.final_notes,
                final_medications=approval.final_medications,
                final_diet=approval.final_diet,
                message="Your doctor has reviewed your case. Please follow the advice below and contact the clinic if your symptoms get worse.",
            )
        else:
            result["message"] = "Your doctor has reviewed your case and would like to see you in person. Please contact the clinic to book a visit."
    else:
        result["message"] = "Your submission is waiting for a doctor's review. Please check back later."

    return result


# =========================================================
# Phase 4 -- OCR for lab reports (feeds into Phase 2 drafting)
# =========================================================
def _patient_for_upload(
    db: Session, request: Request, patient_id: int, access_code: str | None, doctor: models.Doctor | None
) -> models.Patient:
    """Doctors can upload for any patient; patients need their access code."""
    if doctor is None:
        key = _client_key(request)
        _check_rate_limit(key)
        patient = db.query(models.Patient).filter(models.Patient.id == patient_id).first()
        if not _access_code_matches(patient, access_code or ""):
            _record_failure(key)
            raise HTTPException(status_code=403, detail="A valid access code is required to upload lab reports.")
    else:
        patient = _get_patient_or_404(db, patient_id, doctor)

    if patient.status in ("approved", "rejected"):
        raise HTTPException(status_code=409, detail="This case has already been reviewed by a doctor.")
    return patient


def _parse_report_date(raw: str | None) -> date | None:
    raw = (raw or "").strip()
    if not raw:
        return None
    try:
        parsed = date.fromisoformat(raw)
    except ValueError:
        raise ValueError("Report date must be a valid date (YYYY-MM-DD).")
    if parsed > date.today():
        raise ValueError("Report date can't be in the future.")
    if parsed.year < 1900:
        raise ValueError("Report date looks wrong.")
    return parsed


_MAX_CONCURRENT_OCR = max(1, min(4, os.cpu_count() or 2))


def _ocr_and_encrypt(filename: str, data: bytes) -> tuple[str, bytes]:
    text = extract_text(filename, data)
    encrypted = file_crypto.encrypt(data)
    return text, encrypted


async def _process_upload(
    file: UploadFile, report_type: str, raw_date: str | None, sem: asyncio.Semaphore
) -> tuple[dict, str | None, bytes | None, int]:
    """Validate + OCR + encrypt one file. Returns (result dict, ocr_text or None, encrypted bytes or None, raw size)."""
    filename = os.path.basename(file.filename or "upload")[:255]
    result = {"filename": filename, "ok": False, "report_type": report_type}
    try:
        async with sem:
            if report_type not in REPORT_TYPES:
                raise ValueError("Report type must be 'current' or 'previous'.")
            result["report_date"] = _parse_report_date(raw_date)

            data = await file.read(MAX_UPLOAD_BYTES + 1)
            if len(data) > MAX_UPLOAD_BYTES:
                raise ValueError(f"File is larger than {MAX_UPLOAD_BYTES // (1024 * 1024)} MB.")
            if not data:
                raise ValueError("The file is empty.")

            raw_size = len(data)
            # OCR and encryption are CPU/subprocess-bound: run them off the event loop.
            text, encrypted = await run_in_threadpool(_ocr_and_encrypt, filename, data)
    except (ValueError, OCRUnavailableError) as e:
        result["error"] = str(e)
        return result, None, None, 0
    finally:
        await file.close()

    result.update(ok=True, characters_extracted=len(text))
    if len(text) < 20:
        result["warning"] = "Very little text could be read. If this is a photo, try a sharper, well-lit, straight-on shot."
    return result, text, encrypted, raw_size


def _prepare_upload_batch(
    db: Session,
    request: Request,
    patient_id: int,
    access_code: str | None,
    doctor: models.Doctor | None,
    file_count: int,
) -> models.Patient:
    patient = _patient_for_upload(db, request, patient_id, access_code, doctor)
    existing = db.query(func.count(models.LabReport.id)).filter(models.LabReport.patient_id == patient.id).scalar() or 0
    if existing + file_count > MAX_REPORTS_PER_PATIENT:
        raise HTTPException(
            status_code=400,
            detail=f"A case can have at most {MAX_REPORTS_PER_PATIENT} lab reports ({existing} already uploaded).",
        )
    return patient


def _save_uploaded_reports(
    db: Session,
    request: Request,
    patient_id: int,
    doctor: models.Doctor | None,
    processed: list[tuple[dict, str | None, bytes | None, int]],
) -> tuple[int, list[dict]]:
    results, saved = [], []
    for result, text, encrypted, raw_size in processed:
        results.append(result)
        if text is not None:
            report = models.LabReport(
                patient_id=patient_id,
                original_filename=result["filename"],
                ocr_text=text,
                report_type=result["report_type"],
                report_date=result.get("report_date"),
                file_data=encrypted,  # original kept, encrypted at rest
                file_size=raw_size,
            )
            db.add(report)
            saved.append((result, report))

    if saved:
        db.commit()
        for result, report in saved:
            result["id"] = report.id
        log_event(db, "lab_reports.uploaded", request, doctor=doctor, patient_id=patient_id,
                  actor_type=None if doctor else "patient", detail=f"{len(saved)} file(s)")
    return len(saved), results


@app.post("/patients/{patient_id}/lab-reports", response_model=schemas.LabUploadResponse)
async def upload_lab_reports(
    patient_id: int,
    request: Request,
    files: list[UploadFile] = File(..., description="One or more PDFs / images"),
    report_types: list[str] | None = Form(None, description="'current' or 'previous', one per file"),
    report_dates: list[str] | None = Form(None, description="YYYY-MM-DD or empty, one per file"),
    access_code: str | None = Form(None),
    db: Session = Depends(get_db),
    doctor: models.Doctor | None = Depends(get_optional_doctor),
):
    """Upload several lab reports at once, each marked as a current or previous report with an
    optional report date. Each file succeeds or fails on its own; see `results`."""
    if not 1 <= len(files) <= MAX_FILES_PER_UPLOAD:
        raise HTTPException(status_code=400, detail=f"Upload between 1 and {MAX_FILES_PER_UPLOAD} files at a time.")
    report_types = report_types or ["current"] * len(files)
    report_dates = report_dates or [""] * len(files)
    if len(report_types) != len(files) or len(report_dates) != len(files):
        raise HTTPException(status_code=400, detail="Send one report type and one report date (may be empty) per file.")

    patient = await run_in_threadpool(_prepare_upload_batch, db, request, patient_id, access_code, doctor, len(files))

    sem = asyncio.Semaphore(_MAX_CONCURRENT_OCR)
    processed = await asyncio.gather(
        *(
            _process_upload(file, (rtype or "current").strip().lower(), rdate, sem)
            for file, rtype, rdate in zip(files, report_types, report_dates)
        )
    )

    uploaded, results = await run_in_threadpool(_save_uploaded_reports, db, request, patient.id, doctor, list(processed))
    return {"uploaded": uploaded, "failed": len(results) - uploaded, "results": results}


@app.post("/patients/{patient_id}/upload-lab-report", response_model=schemas.LabReportReceipt)
async def upload_lab_report(
    patient_id: int,
    request: Request,
    file: UploadFile = File(...),
    access_code: str | None = Form(None),
    report_type: str = Form("current"),
    report_date: str | None = Form(None),
    db: Session = Depends(get_db),
    doctor: models.Doctor | None = Depends(get_optional_doctor),
):
    """Single-file version (kept for older clients). Prefer POST /patients/{id}/lab-reports."""
    response = await upload_lab_reports(
        patient_id, request, [file], [report_type], [report_date or ""], access_code, db, doctor
    )
    result = response["results"][0]
    if not result["ok"]:
        err = result["error"] or ""
        status = 503 if "not installed" in err or "Poppler" in err else 400  # OCR tool missing vs. bad file
        raise HTTPException(status_code=status, detail=result["error"])
    return {"id": result["id"], "original_filename": result["filename"], "characters_extracted": result["characters_extracted"]}


@app.get("/patients/{patient_id}/lab-reports", response_model=list[schemas.LabReportOut])
def list_lab_reports(
    patient_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_doctor: models.Doctor = Depends(get_current_doctor),
):
    _get_patient_or_404(db, patient_id, current_doctor)
    log_event(db, "lab_reports.viewed", request, doctor=current_doctor, patient_id=patient_id)
    return (
        db.query(models.LabReport)
        .filter(models.LabReport.patient_id == patient_id)
        .order_by(models.LabReport.uploaded_at.desc(), models.LabReport.id.desc())
        .all()
    )


@app.get("/patients/{patient_id}/lab-reports/{report_id}/file")
def get_lab_report_file(
    patient_id: int,
    report_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_doctor: models.Doctor = Depends(get_current_doctor),
):
    """The original uploaded file, so the doctor can check what OCR read."""
    _get_patient_or_404(db, patient_id, current_doctor)
    report = (
        db.query(models.LabReport)
        .filter(models.LabReport.id == report_id, models.LabReport.patient_id == patient_id)
        .first()
    )
    if not report:
        raise HTTPException(status_code=404, detail="Lab report not found")
    if not report.file_size or report.file_data is None:
        raise HTTPException(status_code=404, detail="The original file was not stored for this report (uploaded before this feature).")
    try:
        content = file_crypto.decrypt(report.file_data)
    except ValueError as e:
        raise HTTPException(status_code=500, detail=str(e))
    log_event(db, "lab_report.file_viewed", request, doctor=current_doctor, patient_id=patient_id,
              detail=f"report {report_id}")
    ext = os.path.splitext(report.original_filename.lower())[1]
    safe_name = "".join(c for c in report.original_filename if c.isalnum() or c in "._- ")[:100] or "report"
    return Response(
        content=content,
        media_type=FILE_TYPES.get(ext, "application/octet-stream"),
        headers={
            "Content-Disposition": f'inline; filename="{safe_name}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )


# =========================================================
# Raw patient records (doctor-only)
# =========================================================
@app.get("/patients", response_model=list[schemas.PatientOut])
def list_patients(db: Session = Depends(get_db), current_doctor: models.Doctor = Depends(get_current_doctor)):
    return _visible_patients(db, current_doctor).order_by(models.Patient.created_at.desc(), models.Patient.id.desc()).all()


@app.get("/patients/{patient_id}", response_model=schemas.PatientOut)
def get_patient(
    patient_id: int,
    db: Session = Depends(get_db),
    current_doctor: models.Doctor = Depends(get_current_doctor),
):
    return _get_patient_or_404(db, patient_id, current_doctor)


# =========================================================
# Phase 2 -- AI draft generation + rule engine screening (doctor-only)
# =========================================================
@app.post("/patients/{patient_id}/generate-draft", response_model=schemas.DraftOut)
def generate_patient_draft(
    patient_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_doctor: models.Doctor = Depends(get_current_doctor),
):
    patient = _get_patient_or_404(db, patient_id, current_doctor)
    if patient.status in ("approved", "rejected"):
        raise HTTPException(status_code=409, detail="This case has already been reviewed; a new draft can't be generated.")

    # Fold in ALL of the patient's OCR'd lab reports (previous + current, oldest first)
    lab_reports = (
        db.query(models.LabReport)
        .options(
            load_only(
                models.LabReport.id,
                models.LabReport.original_filename,
                models.LabReport.ocr_text,
                models.LabReport.report_type,
                models.LabReport.report_date,
                models.LabReport.uploaded_at,
            )
        )
        .filter(models.LabReport.patient_id == patient.id)
        .all()
    )
    lab_text = build_lab_context(lab_reports)

    # Only clinical content goes to the AI -- names, phone numbers and IDs are removed first.
    clean = build_deidentifier(patient.full_name, patient.contact_number) if AI_DEIDENTIFY else (lambda t: t)
    try:
        ai_result = generate_draft(
            clean(patient.symptoms), clean(patient.medical_history or ""), clean(patient.current_medications or ""),
            clean(lab_text), age=patient.age, sex=patient.gender,
        )
    except AIUnavailableError as e:
        # No substitute draft is ever created: the doctor is told plainly and can retry.
        raise HTTPException(status_code=503, detail=str(e))

    flags = screen_draft(
        current_medications=patient.current_medications or "",
        medical_history=patient.medical_history or "",
        suggested_medications=ai_result.get("medication_suggestions", []),
    )

    draft = models.Draft(
        patient_id=patient.id,
        ai_diagnosis_notes=ai_result.get("diagnosis_notes", ""),
        ai_medication_suggestions=", ".join(ai_result.get("medication_suggestions", [])),
        ai_diet_suggestions=ai_result.get("diet_text") or "; ".join(ai_result.get("diet_suggestions", [])),
        rule_engine_flags=json.dumps(flags),
        source=ai_result["source"],
        last_lab_report_id=max((r.id for r in lab_reports), default=None),
    )
    db.add(draft)
    patient.status = "draft_generated"
    db.commit()
    db.refresh(draft)
    log_event(db, "draft.generated", request, doctor=current_doctor, patient_id=patient.id,
              detail=f"source={draft.source}; deidentified={'yes' if AI_DEIDENTIFY else 'no'}")
    return draft


@app.get("/patients/{patient_id}/draft", response_model=schemas.DraftOut)
def get_latest_draft(
    patient_id: int,
    db: Session = Depends(get_db),
    current_doctor: models.Doctor = Depends(get_current_doctor),
):
    _get_patient_or_404(db, patient_id, current_doctor)
    draft = _latest_draft(db, patient_id)
    if not draft:
        raise HTTPException(status_code=404, detail="No draft found for this patient yet")
    return draft


# =========================================================
# Phase 3 -- Doctor auth + review dashboard
# =========================================================
def _authenticate(db: Session, email: str, password: str) -> models.Doctor:
    doctor = db.query(models.Doctor).filter(func.lower(models.Doctor.email) == email.strip().lower()).first()
    if not doctor or not verify_password(password, doctor.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    if not doctor.is_active:
        raise HTTPException(status_code=401, detail="This account has been deactivated.")
    return doctor


@app.post("/auth/login", response_model=schemas.TokenResponse)
def login(payload: schemas.LoginRequest, request: Request, db: Session = Depends(get_db)):
    key = "login:" + _client_key(request)
    _check_rate_limit(key)
    try:
        doctor = _authenticate(db, payload.email, payload.password)
    except HTTPException:
        _record_failure(key)
        log_event(db, "auth.login_failed", request)
        raise
    log_event(db, "auth.login", request, doctor=doctor)
    return {
        "access_token": create_access_token(doctor.id),
        "doctor_name": doctor.name,
        "role": doctor.role,
        "registration_number": doctor.registration_number,
    }


@app.post("/auth/token", response_model=schemas.TokenResponse)
def login_form(request: Request, form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    """OAuth2 form login so the 'Authorize' button in /docs works."""
    return login(schemas.LoginRequest(email=form.username, password=form.password), request, db)


def _with_draft(db: Session, patient: models.Patient) -> schemas.PatientWithDraft:
    item = schemas.PatientWithDraft.model_validate(patient)
    latest = _latest_draft(db, patient.id)
    if latest:
        item.latest_draft = schemas.DraftOut.model_validate(latest)
    report_count, max_report_id = (
        db.query(func.count(models.LabReport.id), func.max(models.LabReport.id))
        .filter(models.LabReport.patient_id == patient.id)
        .one()
    )
    item.lab_report_count = report_count or 0
    if latest and max_report_id is not None:
        item.has_new_lab_reports = max_report_id > (latest.last_lab_report_id or 0)
    return item


def _with_drafts_batch(db: Session, patients: list[models.Patient]) -> list[schemas.PatientWithDraft]:
    """Attach latest draft and lab report stats in O(1) bulk queries instead of 2N per-patient queries."""
    if not patients:
        return []
    patient_ids = [p.id for p in patients]
    latest_by_patient: dict[int, models.Draft] = {}
    stats_by_patient: dict[int, tuple[int, int | None]] = {}

    # Chunk IDs to stay well below SQLite's bind-parameter limit even on large clinics.
    for i in range(0, len(patient_ids), 500):
        chunk = patient_ids[i : i + 500]
        ranked = (
            db.query(
                models.Draft.id.label("draft_id"),
                func.row_number()
                .over(
                    partition_by=models.Draft.patient_id,
                    order_by=(models.Draft.created_at.desc(), models.Draft.id.desc()),
                )
                .label("rn"),
            )
            .filter(models.Draft.patient_id.in_(chunk))
            .subquery()
        )
        for draft in db.query(models.Draft).join(ranked, models.Draft.id == ranked.c.draft_id).filter(ranked.c.rn == 1).all():
            latest_by_patient[draft.patient_id] = draft

        for pid, cnt, max_id in (
            db.query(
                models.LabReport.patient_id,
                func.count(models.LabReport.id),
                func.max(models.LabReport.id),
            )
            .filter(models.LabReport.patient_id.in_(chunk))
            .group_by(models.LabReport.patient_id)
            .all()
        ):
            stats_by_patient[pid] = (cnt or 0, max_id)

    out = []
    for p in patients:
        item = schemas.PatientWithDraft.model_validate(p)
        latest = latest_by_patient.get(p.id)
        if latest:
            item.latest_draft = schemas.DraftOut.model_validate(latest)
        cnt, max_id = stats_by_patient.get(p.id, (0, None))
        item.lab_report_count = cnt
        if latest and max_id is not None:
            item.has_new_lab_reports = max_id > (latest.last_lab_report_id or 0)
        out.append(item)
    return out


@app.get("/doctor/patients", response_model=list[schemas.PatientWithDraft])
def doctor_list_patients(
    request: Request,
    db: Session = Depends(get_db),
    current_doctor: models.Doctor = Depends(get_current_doctor),
):
    log_event(db, "patients.list_viewed", request, doctor=current_doctor)
    patients = _visible_patients(db, current_doctor).order_by(models.Patient.created_at.desc(), models.Patient.id.desc()).all()
    return _with_drafts_batch(db, patients)


@app.get("/doctor/patients/{patient_id}", response_model=schemas.PatientWithDraft)
def doctor_get_patient(
    patient_id: int,
    db: Session = Depends(get_db),
    current_doctor: models.Doctor = Depends(get_current_doctor),
):
    return _with_draft(db, _get_patient_or_404(db, patient_id, current_doctor))


@app.post("/doctor/patients/{patient_id}/transfer", response_model=schemas.PatientWithDraft)
def transfer_patient(
    patient_id: int,
    payload: schemas.TransferRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_doctor: models.Doctor = Depends(get_current_doctor),
):
    """Moves a case to another specialty (e.g. a gastro doctor finds it is cardiac). After a transfer
    a non-admin doctor no longer sees the case. The reason is stored with the case, not in the audit log."""
    patient = _get_patient_or_404(db, patient_id, current_doctor)
    old, new = _patient_specialty(patient), payload.specialty
    if new == old:
        raise HTTPException(status_code=400, detail=f"The case is already assigned to {old}.")
    if patient.status in ("approved", "rejected"):
        raise HTTPException(status_code=409, detail="This case has already been reviewed and can't be transferred.")
    patient.specialty = new
    patient.routing_reason = f"Transferred from {old} by {current_doctor.name}: {payload.reason.strip()}"[:200]
    db.commit()
    db.refresh(patient)
    log_event(db, "patient.transferred", request, doctor=current_doctor, patient_id=patient.id, detail=f"{old} -> {new}")
    return _with_draft(db, patient)


@app.post("/doctor/patients/{patient_id}/reset-access-code")
def reset_access_code(
    patient_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_doctor: models.Doctor = Depends(get_current_doctor),
):
    """For a patient who lost their code: issues a new one (the old one stops working).
    Codes are stored scrambled, so the old code can't be looked up -- only replaced.
    Staff should confirm the patient's identity (e.g. name + phone number) before sharing it."""
    patient = _get_patient_or_404(db, patient_id, current_doctor)
    new_code = generate_access_code()
    patient.access_code_hash = hash_password(normalize_access_code(new_code))
    db.commit()
    log_event(db, "access_code.reset", request, doctor=current_doctor, patient_id=patient.id)
    return {"patient_id": patient.id, "full_name": patient.full_name, "access_code": new_code}


@app.get("/doctor/ai-status")
def ai_status(current_doctor: models.Doctor = Depends(get_current_doctor)):
    """Checks whether Gemini is configured and actually answering (makes one tiny test call)."""
    return check_gemini()


@app.post("/doctor/review/{draft_id}", response_model=schemas.ApprovalOut)
def review_draft(
    draft_id: int,
    payload: schemas.ReviewRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_doctor: models.Doctor = Depends(get_current_doctor),
):
    draft = (
        db.query(models.Draft)
        .options(joinedload(models.Draft.approval), joinedload(models.Draft.patient))
        .filter(models.Draft.id == draft_id)
        .first()
    )
    if not draft:
        raise HTTPException(status_code=404, detail="Draft not found")

    if draft.approval is not None:
        raise HTTPException(status_code=409, detail="This draft has already been reviewed.")

    patient = draft.patient
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")
    if not _can_access(current_doctor, patient):
        raise HTTPException(
            status_code=403,
            detail=f"This case is assigned to {_patient_specialty(patient)}, outside your specialty "
                   f"({_doctor_specialty(current_doctor)}). Ask the assigned department, or an admin, to transfer it.",
        )
    if patient.status != "draft_generated":
        raise HTTPException(status_code=409, detail="This patient's case is not awaiting review.")

    latest = _latest_draft(db, patient.id)
    if latest is None or latest.id != draft.id:
        raise HTTPException(status_code=409, detail="A newer draft exists for this patient; review that one instead.")

    if payload.decision == "approved" and REQUIRE_REGISTRATION_NUMBER and not (current_doctor.registration_number or "").strip():
        raise HTTPException(status_code=400, detail="Add your medical registration number (profile) before approving advice.")

    if payload.decision == "approved" and not any(
        (v or "").strip() for v in (payload.final_notes, payload.final_medications, payload.final_diet)
    ):
        raise HTTPException(status_code=400, detail="An approval needs at least one of notes, medications or diet filled in.")

    approval = models.Approval(
        draft_id=draft.id,
        doctor_id=current_doctor.id,
        decision=payload.decision,
        final_notes=payload.final_notes,
        final_medications=payload.final_medications,
        final_diet=payload.final_diet,
    )
    db.add(approval)
    patient.status = payload.decision
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="This draft has already been reviewed.")
    db.refresh(approval)
    log_event(db, f"draft.{payload.decision}", request, doctor=current_doctor, patient_id=patient.id,
              detail=f"draft {draft.id}")
    return approval


# =========================================================
# Own profile
# =========================================================
@app.get("/auth/me", response_model=schemas.DoctorOut)
def get_me(current_doctor: models.Doctor = Depends(get_current_doctor)):
    return current_doctor


@app.put("/auth/me", response_model=schemas.DoctorOut)
def update_me(
    payload: schemas.DoctorSelfUpdate,
    request: Request,
    db: Session = Depends(get_db),
    current_doctor: models.Doctor = Depends(get_current_doctor),
):
    if payload.registration_number is not None:
        current_doctor.registration_number = payload.registration_number.strip() or None
    if payload.specialization is not None:
        current_doctor.specialization = payload.specialization.strip() or None
    db.commit()
    db.refresh(current_doctor)
    log_event(db, "doctor.profile_updated", request, doctor=current_doctor)
    return current_doctor


# =========================================================
# Admin
# =========================================================
@app.get("/admin/doctors", response_model=list[schemas.DoctorOut])
def admin_list_doctors(db: Session = Depends(get_db), admin: models.Doctor = Depends(get_current_admin)):
    return db.query(models.Doctor).order_by(models.Doctor.id).all()


@app.post("/admin/doctors", response_model=schemas.DoctorOut)
def admin_create_doctor(
    payload: schemas.DoctorCreate,
    request: Request,
    db: Session = Depends(get_db),
    admin: models.Doctor = Depends(get_current_admin),
):
    email = payload.email.strip().lower()
    if db.query(models.Doctor).filter(func.lower(models.Doctor.email) == email).first():
        raise HTTPException(status_code=409, detail="A doctor with this email already exists.")
    doctor = models.Doctor(
        name=payload.name.strip(),
        email=email,
        password_hash=hash_password(payload.password),
        specialization=payload.specialization,
        registration_number=(payload.registration_number or "").strip() or None,
        role=payload.role,
        is_active=True,
    )
    db.add(doctor)
    db.commit()
    db.refresh(doctor)
    log_event(db, "admin.doctor_created", request, doctor=admin, detail=f"doctor {doctor.id} ({doctor.role})")
    return doctor


@app.post("/admin/doctors/{doctor_id}/active", response_model=schemas.DoctorOut)
def admin_set_active(
    doctor_id: int,
    payload: schemas.DoctorActiveUpdate,
    request: Request,
    db: Session = Depends(get_db),
    admin: models.Doctor = Depends(get_current_admin),
):
    doctor = db.query(models.Doctor).filter(models.Doctor.id == doctor_id).first()
    if not doctor:
        raise HTTPException(status_code=404, detail="Doctor not found")
    if doctor.id == admin.id and not payload.is_active:
        raise HTTPException(status_code=400, detail="You can't deactivate your own account.")
    doctor.is_active = payload.is_active
    db.commit()
    db.refresh(doctor)
    log_event(db, "admin.doctor_" + ("activated" if payload.is_active else "deactivated"), request,
              doctor=admin, detail=f"doctor {doctor.id}")
    return doctor


@app.get("/admin/audit-log", response_model=list[schemas.AuditLogOut])
def admin_audit_log(
    patient_id: int | None = None,
    limit: int = 200,
    db: Session = Depends(get_db),
    admin: models.Doctor = Depends(get_current_admin),
):
    q = db.query(models.AuditLog)
    if patient_id is not None:
        q = q.filter(models.AuditLog.patient_id == patient_id)
    return q.order_by(models.AuditLog.id.desc()).limit(max(1, min(limit, 1000))).all()


@app.delete("/admin/patients/{patient_id}")
def admin_delete_patient(
    patient_id: int,
    request: Request,
    db: Session = Depends(get_db),
    admin: models.Doctor = Depends(get_current_admin),
):
    """Permanently erases a patient's data -- intake, lab reports (incl. files), drafts and approvals --
    e.g. on the patient's request under the DPDP Act. The audit log keeps only that it happened."""
    patient = _get_patient_or_404(db, patient_id)
    db.delete(patient)  # cascades to lab reports, drafts and approvals
    db.commit()
    log_event(db, "patient.deleted", request, doctor=admin, patient_id=patient_id)
    return {"deleted": True, "patient_id": patient_id}
