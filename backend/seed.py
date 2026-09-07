"""
seed.py
-------
Creates one demo doctor account so you can log in to the dashboard
immediately, without building a registration flow first.

Run once:  python seed.py

Demo login:
  email:    doctor@mediassist.local
  password: doctor123
"""

from database import SessionLocal, engine, Base
import models
from auth import hash_password

Base.metadata.create_all(bind=engine)

db = SessionLocal()

existing = db.query(models.Doctor).filter(models.Doctor.email == "doctor@mediassist.local").first()
if existing:
    print("Demo doctor already exists -- nothing to do.")
else:
    doctor = models.Doctor(
        name="Dr. Remka Devi",
        email="doctor@mediassist.local",
        password_hash=hash_password("doctor123"),
        specialization="General Medicine",
    )
    db.add(doctor)
    db.commit()
    print("Created demo doctor:")
    print("  email:    doctor@mediassist.local")
    print("  password: doctor123")

db.close()
