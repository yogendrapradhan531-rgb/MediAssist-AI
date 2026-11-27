"""
schemas.py
----------
Request/response validation models.
"""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

import triage

# Bump this when the privacy notice text changes; stored with each patient's consent.
CONSENT_VERSION = "2026-10"


def _canonical_specialty(value: str | None) -> str | None:
    """Blank -> None. A known specialty (or a common alias such as "cardiologist") -> its official
    name. Anything else is rejected so typos can't silently send a case to the wrong department."""
    if value is None or not value.strip():
        return None
    name = triage.normalize_specialty(value)
    if name is None:
        raise ValueError(f"Unknown specialty. Choose one of: {', '.join(triage.SPECIALTIES)}.")
    return name


class PatientCreate(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=100)
    age: int = Field(..., ge=0, le=120)
    gender: Literal["Male", "Female", "Other"]
    contact_number: str = Field(..., min_length=5, max_length=20)
    symptoms: str = Field(..., min_length=3, max_length=5000)
    medical_history: str | None = Field(None, max_length=5000)
    current_medications: str | None = Field(None, max_length=5000)
    # Optional department chosen by the patient. Blank or "auto" lets the symptoms decide (triage.py).
    specialty: str | None = Field(None, max_length=50)
    consent: bool = Field(..., description="Patient agreed to the privacy notice (required)")

    @field_validator("specialty")
    @classmethod
    def specialty_known(cls, v: str | None) -> str | None:
        if v is not None and v.strip().lower() == "auto":
            return None
        return _canonical_specialty(v)

    @field_validator("consent")
    @classmethod
    def consent_required(cls, v: bool) -> bool:
        if not v:
            raise ValueError("Please read and accept the privacy notice to continue.")
        return v


class PatientOut(BaseModel):
    """Full patient record -- only ever returned to a logged-in doctor.
    Plain types (no input constraints) so older rows always serialize."""
    model_config = ConfigDict(from_attributes=True)

    id: int
    full_name: str
    age: int
    gender: str
    contact_number: str
    symptoms: str
    medical_history: str | None = None
    current_medications: str | None = None
    specialty: str | None = None  # None on very old rows = General Medicine
    routing_reason: str | None = None
    status: str
    created_at: datetime


class TransferRequest(BaseModel):
    """A doctor moves a case to another department."""
    specialty: str = Field(..., max_length=50)
    reason: str = Field(..., min_length=3, max_length=150)

    @field_validator("specialty")
    @classmethod
    def specialty_known(cls, v: str) -> str:
        name = _canonical_specialty(v)
        if name is None:
            raise ValueError("Choose a specialty to transfer the case to.")
        return name


class PatientCreated(BaseModel):
    """Returned to the patient once, right after intake. The access code is never shown again."""
    id: int
    full_name: str
    status: str
    access_code: str
    specialty: str
    routing_reason: str | None = None


class DraftOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    patient_id: int
    ai_diagnosis_notes: str | None
    ai_medication_suggestions: str | None
    ai_diet_suggestions: str | None
    rule_engine_flags: str | None
    source: str
    created_at: datetime


class PatientWithDraft(PatientOut):
    latest_draft: DraftOut | None = None
    lab_report_count: int = 0
    # True when lab reports arrived after the latest draft was generated (doctor should regenerate)
    has_new_lab_reports: bool = False


class LoginRequest(BaseModel):
    email: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    doctor_name: str
    role: str = "doctor"
    registration_number: str | None = None


class DoctorOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    email: str
    specialization: str | None = None
    registration_number: str | None = None
    role: str = "doctor"
    is_active: bool = True


class DoctorCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=100)
    email: str = Field(..., min_length=5, max_length=120, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(..., min_length=8, max_length=72)
    specialization: str | None = Field(None, max_length=100)
    registration_number: str | None = Field(None, max_length=50)
    role: Literal["doctor", "admin"] = "doctor"

    @field_validator("specialization")
    @classmethod
    def specialization_known(cls, v: str | None) -> str | None:
        return _canonical_specialty(v)  # blank -> None (= General Medicine); aliases are normalised


class DoctorSelfUpdate(BaseModel):
    registration_number: str | None = Field(None, max_length=50)
    specialization: str | None = Field(None, max_length=100)

    @field_validator("specialization")
    @classmethod
    def specialization_known(cls, v: str | None) -> str | None:
        # "" is kept (not turned into None) because update_me treats "" as "clear my specialization"
        if v is not None and not v.strip():
            return ""
        return _canonical_specialty(v)


class DoctorActiveUpdate(BaseModel):
    is_active: bool


class AuditLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    at: datetime
    actor_type: str
    actor_id: int | None
    action: str
    patient_id: int | None
    detail: str | None
    ip: str | None


class ReviewRequest(BaseModel):
    decision: Literal["approved", "rejected"]
    final_notes: str | None = None
    final_medications: str | None = None
    final_diet: str | None = None


class ApprovalOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    draft_id: int
    doctor_id: int
    decision: str
    final_notes: str | None
    final_medications: str | None
    final_diet: str | None
    decided_at: datetime


class LabReportOut(BaseModel):
    """Full lab report incl. OCR text -- doctor-only."""
    model_config = ConfigDict(from_attributes=True)

    id: int
    patient_id: int
    original_filename: str
    ocr_text: str | None
    report_type: str = "current"
    report_date: date | None = None
    has_file: bool = False
    uploaded_at: datetime


class LabReportSummary(BaseModel):
    """What the patient sees about their own uploads -- never the OCR text."""
    model_config = ConfigDict(from_attributes=True)

    id: int
    original_filename: str
    report_type: str = "current"
    report_date: date | None = None
    uploaded_at: datetime


class LabUploadResult(BaseModel):
    """Outcome for one file in an upload batch."""
    filename: str
    ok: bool
    id: int | None = None
    report_type: str | None = None
    report_date: date | None = None
    characters_extracted: int = 0
    warning: str | None = None
    error: str | None = None


class LabUploadResponse(BaseModel):
    uploaded: int
    failed: int
    results: list[LabUploadResult]


class LabReportReceipt(BaseModel):
    """Response of the older single-file endpoint (kept for compatibility)."""
    id: int
    original_filename: str
    characters_extracted: int


class PatientStatusRequest(BaseModel):
    patient_id: int
    access_code: str


class PatientResult(BaseModel):
    """The patient's view. Contains ONLY doctor-approved content, never the raw AI draft."""
    patient_id: int
    full_name: str
    status: str
    submitted_at: datetime
    doctor_name: str | None = None
    doctor_registration_number: str | None = None
    decided_at: datetime | None = None
    final_notes: str | None = None
    final_medications: str | None = None
    final_diet: str | None = None
    message: str
    can_upload_lab_reports: bool = False
    lab_reports: list[LabReportSummary] = []
