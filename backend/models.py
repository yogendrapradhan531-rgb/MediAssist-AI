"""
models.py
---------
Database tables, matching the ER diagram: Patient, Draft, Doctor, Approval, LabReport.
"""

from sqlalchemy import Column, Integer, String, Text, DateTime, ForeignKey
from sqlalchemy.orm import relationship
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


class Draft(Base):
    """The AI's draft output for one patient's intake -- never shown to the patient directly."""
    __tablename__ = "drafts"

    id = Column(Integer, primary_key=True, index=True)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=False)

    ai_diagnosis_notes = Column(Text, nullable=True)
    ai_medication_suggestions = Column(Text, nullable=True)
    ai_diet_suggestions = Column(Text, nullable=True)
    rule_engine_flags = Column(Text, nullable=True)  # JSON-encoded list of warning strings
    source = Column(String(20), default="mock")       # "gemini" or "mock"

    created_at = Column(DateTime(timezone=True), server_default=func.now())

    patient = relationship("Patient", back_populates="drafts")
    approval = relationship("Approval", back_populates="draft", uselist=False, cascade="all, delete-orphan")


class Approval(Base):
    """The doctor's final, human-reviewed decision on a draft."""
    __tablename__ = "approvals"

    id = Column(Integer, primary_key=True, index=True)
    draft_id = Column(Integer, ForeignKey("drafts.id"), nullable=False)
    doctor_id = Column(Integer, ForeignKey("doctors.id"), nullable=False)

    decision = Column(String(20), nullable=False)  # "approved" or "rejected"
    final_notes = Column(Text, nullable=True)
    final_medications = Column(Text, nullable=True)
    final_diet = Column(Text, nullable=True)

    decided_at = Column(DateTime(timezone=True), server_default=func.now())

    draft = relationship("Draft", back_populates="approval")
    doctor = relationship("Doctor")


class LabReport(Base):
    """Phase 4 (optional): OCR'd text from an uploaded lab report file."""
    __tablename__ = "lab_reports"

    id = Column(Integer, primary_key=True, index=True)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=False)

    original_filename = Column(String(255), nullable=False)
    ocr_text = Column(Text, nullable=True)

    uploaded_at = Column(DateTime(timezone=True), server_default=func.now())

    patient = relationship("Patient", back_populates="lab_reports")
