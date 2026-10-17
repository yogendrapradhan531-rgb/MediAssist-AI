"""
auth.py
-------
Doctor authentication: password hashing + JWT issuing/verification.
"""

import logging
import os
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from passlib.context import CryptContext
from sqlalchemy.orm import Session

import models
from database import get_db

logger = logging.getLogger("mediassist.auth")

SECRET_KEY = os.getenv("JWT_SECRET")
if not SECRET_KEY:
    # No hard-coded fallback: a random secret per process means a leaked default can't be
    # used to forge tokens. Doctors are logged out whenever the server restarts until
    # JWT_SECRET is set (required in production).
    SECRET_KEY = secrets.token_urlsafe(48)
    logger.warning("JWT_SECRET is not set -- using a random secret; logins reset on every restart.")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 8

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/token")
optional_oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/token", auto_error=False)


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain: str, hashed: str) -> bool:
    return pwd_context.verify(plain, hashed)


def create_access_token(doctor_id: int) -> str:
    expire = datetime.now(timezone.utc) + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    payload = {"sub": str(doctor_id), "exp": expire}
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)


def _doctor_from_token(token: str, db: Session) -> models.Doctor:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        doctor_id = int(payload.get("sub"))
    except (JWTError, TypeError, ValueError):
        raise credentials_exception

    doctor = db.query(models.Doctor).filter(models.Doctor.id == doctor_id).first()
    if doctor is None or not doctor.is_active:
        raise credentials_exception
    return doctor


def get_current_doctor(token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)) -> models.Doctor:
    return _doctor_from_token(token, db)


def get_current_admin(doctor: models.Doctor = Depends(get_current_doctor)) -> models.Doctor:
    if doctor.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin access required.")
    return doctor


def get_optional_doctor(
    token: str | None = Depends(optional_oauth2_scheme), db: Session = Depends(get_db)
) -> models.Doctor | None:
    """Returns the logged-in doctor if a valid token was sent, otherwise None."""
    if not token:
        return None
    try:
        return _doctor_from_token(token, db)
    except HTTPException:
        return None


def generate_access_code() -> str:
    """Short, human-friendly code (no 0/O/1/I) a patient uses to check their result."""
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    raw = "".join(secrets.choice(alphabet) for _ in range(8))
    return f"{raw[:4]}-{raw[4:]}"


def normalize_access_code(code: str) -> str:
    return (code or "").strip().upper().replace(" ", "").replace("-", "")
