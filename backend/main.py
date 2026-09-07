"""
main.py
-------
The full MediAssist AI backend, covering Phases 1-4:

  Phase 1  POST /patients                         patient intake
           GET  /patients                         list submissions

  Phase 2  POST /patients/{id}/generate-draft      AI drafts + rule engine screening

  Phase 3  POST /auth/login                        doctor login -> JWT
           GET  /doctor/patients                   list patients awaiting review (protected)
           GET  /doctor/patients/{id}               one patient + latest draft (protected)
           POST /doctor/review/{draft_id}          approve/reject/edit a draft (protected)

  Phase 4  POST /patients/{id}/upload-lab-report    OCR a lab report image/PDF (optional)
           GET  /patients/{id}/lab-reports          list OCR'd lab reports for a patient

Run with: uvicorn main:app --reload
"""

import json

from fastapi import FastAPI, Depends, HTTPException, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session

import models
import schemas
from database import engine, get_db
from auth import verify_password, create_access_token, get_current_doctor
from ai_service import generate_draft
from rule_engine import screen_draft
from ocr_service import extract_text

models.Base.metadata.create_all(bind=engine)

app = FastAPI(title="MediAssist AI - Full Backend (Phases 1-4)")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
def root():
    return {"message": "MediAssist AI backend is running. See /docs for the API."}


# =========================================================
# Phase 1 -- Patient intake
# =========================================================
@app.post("/patients", response_model=schemas.PatientOut)
def create_patient(patient: schemas.PatientCreate, db: Session = Depends(get_db)):
    db_patient = models.Patient(**patient.model_dump())
    db.add(db_patient)
    db.commit()
    db.refresh(db_patient)
    return db_patient


@app.get("/patients", response_model=list[schemas.PatientOut])
def list_patients(db: Session = Depends(get_db)):
    return db.query(models.Patient).order_by(models.Patient.created_at.desc()).all()


@app.get("/patients/{patient_id}", response_model=schemas.PatientOut)
def get_patient(patient_id: int, db: Session = Depends(get_db)):
    patient = db.query(models.Patient).filter(models.Patient.id == patient_id).first()
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")
    return patient


# =========================================================
# Phase 4 -- OCR for lab reports (optional, feeds into Phase 2 drafting)
# =========================================================
@app.post("/patients/{patient_id}/upload-lab-report", response_model=schemas.LabReportOut)
async def upload_lab_report(patient_id: int, file: UploadFile = File(...), db: Session = Depends(get_db)):
    patient = db.query(models.Patient).filter(models.Patient.id == patient_id).first()
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")

    file_bytes = await file.read()
    try:
        ocr_text = extract_text(file.filename, file_bytes)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    lab_report = models.LabReport(
        patient_id=patient.id,
        original_filename=file.filename,
        ocr_text=ocr_text,
    )
    db.add(lab_report)
    db.commit()
    db.refresh(lab_report)
    return lab_report


@app.get("/patients/{patient_id}/lab-reports", response_model=list[schemas.LabReportOut])
def list_lab_reports(patient_id: int, db: Session = Depends(get_db)):
    return (
        db.query(models.LabReport)
        .filter(models.LabReport.patient_id == patient_id)
        .order_by(models.LabReport.uploaded_at.desc())
        .all()
    )


# =========================================================
# Phase 2 -- AI draft generation + rule engine screening
# =========================================================
@app.post("/patients/{patient_id}/generate-draft", response_model=schemas.DraftOut)
def generate_patient_draft(patient_id: int, db: Session = Depends(get_db)):
    patient = db.query(models.Patient).filter(models.Patient.id == patient_id).first()
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")

    # Fold in any OCR'd lab report text as extra context for the AI draft
    latest_lab = (
        db.query(models.LabReport)
        .filter(models.LabReport.patient_id == patient.id)
        .order_by(models.LabReport.uploaded_at.desc())
        .first()
    )
    lab_text = latest_lab.ocr_text if latest_lab else ""

    ai_result = generate_draft(patient.symptoms, patient.medical_history, patient.current_medications, lab_text)

    flags = screen_draft(
        current_medications=patient.current_medications or "",
        medical_history=patient.medical_history or "",
        suggested_medications=ai_result.get("medication_suggestions", []),
    )

    draft = models.Draft(
        patient_id=patient.id,
        ai_diagnosis_notes=ai_result.get("diagnosis_notes", ""),
        ai_medication_suggestions=", ".join(ai_result.get("medication_suggestions", [])),
        ai_diet_suggestions=", ".join(ai_result.get("diet_suggestions", [])),
        rule_engine_flags=json.dumps(flags),
        source=ai_result.get("source", "mock"),
    )
    db.add(draft)

    patient.status = "draft_generated"
    db.add(patient)

    db.commit()
    db.refresh(draft)
    return draft


@app.get("/patients/{patient_id}/draft", response_model=schemas.DraftOut)
def get_latest_draft(patient_id: int, db: Session = Depends(get_db)):
    draft = (
        db.query(models.Draft)
        .filter(models.Draft.patient_id == patient_id)
        .order_by(models.Draft.created_at.desc())
        .first()
    )
    if not draft:
        raise HTTPException(status_code=404, detail="No draft found for this patient yet")
    return draft


# =========================================================
# Phase 3 -- Doctor auth + review dashboard
# =========================================================
@app.post("/auth/login", response_model=schemas.TokenResponse)
def login(payload: schemas.LoginRequest, db: Session = Depends(get_db)):
    doctor = db.query(models.Doctor).filter(models.Doctor.email == payload.email).first()
    if not doctor or not verify_password(payload.password, doctor.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    token = create_access_token(doctor.id)
    return {"access_token": token, "doctor_name": doctor.name}


@app.get("/doctor/patients", response_model=list[schemas.PatientWithDraft])
def doctor_list_patients(
    db: Session = Depends(get_db),
    current_doctor: models.Doctor = Depends(get_current_doctor),
):
    patients = db.query(models.Patient).order_by(models.Patient.created_at.desc()).all()
    results = []
    for p in patients:
        latest_draft = (
            db.query(models.Draft)
            .filter(models.Draft.patient_id == p.id)
            .order_by(models.Draft.created_at.desc())
            .first()
        )
        item = schemas.PatientWithDraft.model_validate(p)
        if latest_draft:
            item.latest_draft = schemas.DraftOut.model_validate(latest_draft)
        results.append(item)
    return results


@app.get("/doctor/patients/{patient_id}", response_model=schemas.PatientWithDraft)
def doctor_get_patient(
    patient_id: int,
    db: Session = Depends(get_db),
    current_doctor: models.Doctor = Depends(get_current_doctor),
):
    patient = db.query(models.Patient).filter(models.Patient.id == patient_id).first()
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")

    latest_draft = (
        db.query(models.Draft)
        .filter(models.Draft.patient_id == patient.id)
        .order_by(models.Draft.created_at.desc())
        .first()
    )
    item = schemas.PatientWithDraft.model_validate(patient)
    if latest_draft:
        item.latest_draft = schemas.DraftOut.model_validate(latest_draft)
    return item


@app.post("/doctor/review/{draft_id}", response_model=schemas.ApprovalOut)
def review_draft(
    draft_id: int,
    payload: schemas.ReviewRequest,
    db: Session = Depends(get_db),
    current_doctor: models.Doctor = Depends(get_current_doctor),
):
    draft = db.query(models.Draft).filter(models.Draft.id == draft_id).first()
    if not draft:
        raise HTTPException(status_code=404, detail="Draft not found")

    if payload.decision not in ("approved", "rejected"):
        raise HTTPException(status_code=400, detail="decision must be 'approved' or 'rejected'")

    approval = models.Approval(
        draft_id=draft.id,
        doctor_id=current_doctor.id,
        decision=payload.decision,
        final_notes=payload.final_notes,
        final_medications=payload.final_medications,
        final_diet=payload.final_diet,
    )
    db.add(approval)

    patient = db.query(models.Patient).filter(models.Patient.id == draft.patient_id).first()
    if patient:
        patient.status = payload.decision
        db.add(patient)

    db.commit()
    db.refresh(approval)
    return approval
