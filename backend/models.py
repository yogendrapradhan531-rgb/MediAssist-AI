"""
models.py
---------
Database tables, matching the ER diagram: Patient, Draft, Doctor, Approval, LabReport,
plus AuditLog (who did what, when).
"""

from sqlalchemy import Boolean, Column, Date, Integer, LargeBinary, String, Text, DateTime, ForeignKey
from sqlalchemy.orm import deferred, relationship
from sqlalchemy.sql import func
from database import Base


class Patient(Base):
    __tablename__ = "patients"

    id = Column(Integer, primary_key=True, index=True)
    full_name = Column(String(100), nullable=False)
    age = Column(Integer, nullable=False)
    gender = Column(String(20), nullable=False)
    contact_number = Column(String(20), nullable=False)
    symptoms = Column(Text, nullable=False)
    medical_history = Column(Text, nullable=True)
    current_medications = Column(Text, nullable=True)

    # Hash of the code the patient gets at intake to view their doctor-approved result
    access_code_hash = Column(String(200), nullable=True)

    # Consent to process their data (DPDP Act 2023): when, and which version of the privacy notice
    consent_given_at = Column(DateTime(timezone=True), nullable=True)
    consent_version = Column(String(20), nullable=True)

    # Which specialty's doctors see this case, and why (see triage.py). NULL is treated as General Medicine.
    specialty = Column(String(50), nullable=True)
    routing_reason = Column(String(200), nullable=True)

    # pending -> draft_generated -> approved / rejected
    status = Column(String(20), default="pending")
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    drafts = relationship("Draft", back_populates="patient", cascade="all, delete-orphan")
    lab_reports = relationship("LabReport", back_populates="patient", cascade="all, delete-orphan")


class Doctor(Base):
    __tablename__ = "doctors"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), nullable=False)
    email = Column(String(120), unique=True, nullable=False, index=True)
    password_hash = Column(String(200), nullable=False)
    specialization = Column(String(100), nullable=True)
    # Medical council registration number (NMC / state council) -- shown on approved advice
    registration_number = Column(String(50), nullable=True)
    role = Column(String(20), nullable=False, default="doctor")  # "doctor" or "admin"
    is_active = Column(Boolean, nullable=False, default=True)


class Draft(Base):
    """The AI's draft output for one patient's intake -- never shown to the patient directly."""
    __tablename__ = "drafts"

    id = Column(Integer, primary_key=True, index=True)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=False, index=True)

    ai_diagnosis_notes = Column(Text, nullable=True)
    ai_medication_suggestions = Column(Text, nullable=True)
    ai_diet_suggestions = Column(Text, nullable=True)
    rule_engine_flags = Column(Text, nullable=True)  # JSON-encoded list of warning strings
    source = Column(String(20), default="gemini")      # which AI wrote the draft (older rows may say "mock")
    # Highest lab report id that was included in this draft (to spot reports uploaded later)
    last_lab_report_id = Column(Integer, nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now())

    patient = relationship("Patient", back_populates="drafts")
    approval = relationship("Approval", back_populates="draft", uselist=False, cascade="all, delete-orphan")


class Approval(Base):
    """The doctor's final, human-reviewed decision on a draft."""
    __tablename__ = "approvals"

    id = Column(Integer, primary_key=True, index=True)
    draft_id = Column(Integer, ForeignKey("drafts.id"), nullable=False, unique=True)
    doctor_id = Column(Integer, ForeignKey("doctors.id"), nullable=False)

    decision = Column(String(20), nullable=False)  # "approved" or "rejected"
    final_notes = Column(Text, nullable=True)
    final_medications = Column(Text, nullable=True)
    final_diet = Column(Text, nullable=True)

    decided_at = Column(DateTime(timezone=True), server_default=func.now())

    draft = relationship("Draft", back_populates="approval")
    doctor = relationship("Doctor")


class LabReport(Base):
    """Phase 4: OCR'd text from an uploaded lab report file (a patient can upload several)."""
    __tablename__ = "lab_reports"

    id = Column(Integer, primary_key=True, index=True)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=False, index=True)

    original_filename = Column(String(255), nullable=False)
    ocr_text = Column(Text, nullable=True)
    report_type = Column(String(20), nullable=False, default="current")  # "current" or "previous"
    report_date = Column(Date, nullable=True)  # date printed on the report, if the patient gave it

    # The original file, encrypted (see file_crypto.py). Deferred so lists don't load the bytes.
    file_data = deferred(Column(LargeBinary, nullable=True))
    file_size = Column(Integer, nullable=True)

    uploaded_at = Column(DateTime(timezone=True), server_default=func.now())

    patient = relationship("Patient", back_populates="lab_reports")

    @property
    def has_file(self) -> bool:
        return bool(self.file_size)


class AuditLog(Base):
    """Append-only record of sensitive actions. Never stores medical content or contact details.
    patient_id is a plain number (not a foreign key) so the log survives a patient's data being deleted."""
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True, index=True)
    at = Column(DateTime(timezone=True), server_default=func.now(), index=True)
    actor_type = Column(String(20), nullable=False)  # "doctor", "patient", "anonymous"
    actor_id = Column(Integer, nullable=True)         # doctor id, or patient id for patient actions
    action = Column(String(60), nullable=False, index=True)
    patient_id = Column(Integer, nullable=True, index=True)
    detail = Column(String(300), nullable=True)
    ip = Column(String(64), nullable=True)
