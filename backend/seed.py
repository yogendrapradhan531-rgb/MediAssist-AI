"""
seed.py
-------
Creates one demo doctor account so you can log in to the dashboard
immediately, without building a registration flow first.

Run once:  python seed.py

Demo login (override with DEMO_DOCTOR_EMAIL / DEMO_DOCTOR_PASSWORD):
  email:    doctor@mediassist.local
  password: doctor123
"""

import os

import env_loader  # noqa: F401  (loads backend/.env)

from database import SessionLocal, init_db
import models
from auth import hash_password

EMAIL = os.getenv("DEMO_DOCTOR_EMAIL", "doctor@mediassist.local")
PASSWORD = os.getenv("DEMO_DOCTOR_PASSWORD", "doctor123")

init_db()

db = SessionLocal()

existing = db.query(models.Doctor).filter(models.Doctor.email == EMAIL).first()
if existing:
    print("Demo doctor already exists -- nothing to do.")
else:
    doctor = models.Doctor(
        name="Dr. Remka Devi",
        email=EMAIL,
        password_hash=hash_password(PASSWORD),
        specialization="General Medicine",
        role="admin",  # the first account manages other doctors and sees the audit log
    )
    db.add(doctor)
    db.commit()
    print("Created demo doctor:")
    print(f"  email:    {EMAIL}")
    print(f"  password: {PASSWORD}")

db.close()
