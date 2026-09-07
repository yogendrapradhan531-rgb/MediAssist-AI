"""
schemas.py
----------
Request/response validation models.
"""

from datetime import datetime
from pydantic import BaseModel, Field


class PatientCreate(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=100)
    age: int = Field(..., ge=0, le=120)
    gender: str
    contact_number: str
    symptoms: str
    medical_history: str | None = None
    current_medications: str | None = None


class PatientOut(PatientCreate):
    id: int
    status: str
    created_at: datetime

    class Config:
        from_attributes = True


class DraftOut(BaseModel):
    id: int
    patient_id: int
    ai_diagnosis_notes: str | None
    ai_medication_suggestions: str | None
    ai_diet_suggestions: str | None
    rule_engine_flags: str | None
    source: str
    created_at: datetime

    class Config:
        from_attributes = True


class PatientWithDraft(PatientOut):
    latest_draft: DraftOut | None = None


class LoginRequest(BaseModel):
    email: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    doctor_name: str


class ReviewRequest(BaseModel):
    decision: str
    final_notes: str | None = None
    final_medications: str | None = None
    final_diet: str | None = None


class ApprovalOut(BaseModel):
    id: int
    draft_id: int
    doctor_id: int
    decision: str
    final_notes: str | None
    final_medications: str | None
    final_diet: str | None
    decided_at: datetime

    class Config:
        from_attributes = True


class LabReportOut(BaseModel):
    id: int
    patient_id: int
    original_filename: str
    ocr_text: str | None
    uploaded_at: datetime

    class Config:
        from_attributes = True
