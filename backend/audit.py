"""
audit.py
--------
Records who did what, and when, to the audit_logs table (DPDP Act accountability).
Rule: never put medical content, names or contact details in `detail`.
"""

from fastapi import Request
from sqlalchemy.orm import Session

import models


def log_event(
    db: Session,
    action: str,
    request: Request | None = None,
    doctor: models.Doctor | None = None,
    patient_id: int | None = None,
    actor_type: str | None = None,
    detail: str = "",
) -> None:
    """Writes one audit entry and commits it immediately, so it is kept even if the request fails later."""
    entry = models.AuditLog(
        actor_type=actor_type or ("doctor" if doctor else "anonymous"),
        actor_id=doctor.id if doctor else (patient_id if actor_type == "patient" else None),
        action=action,
        patient_id=patient_id,
        detail=(detail or "")[:300],
        ip=(request.client.host if request and request.client else None),
    )
    db.add(entry)
    db.commit()
