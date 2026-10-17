"""
End-to-end API tests for the fixes (uses a throwaway SQLite DB and the mock AI).

    pip install -r requirements-dev.txt
    pytest -q
"""

import io
import os
import tempfile

_db_file = os.path.join(tempfile.mkdtemp(), "test.db")
os.environ["DATABASE_URL"] = f"sqlite:///{_db_file}"
os.environ["JWT_SECRET"] = "test-secret"
os.environ["MEDIASSIST_SKIP_ENV_FILE"] = "1"  # ignore backend/.env so tests stay offline and use a temp DB
os.environ["GEMINI_API_KEY"] = ""
from cryptography.fernet import Fernet  # noqa: E402

os.environ["FILE_ENCRYPTION_KEY"] = Fernet.generate_key().decode()  # don't touch the real key file

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import models  # noqa: E402
from auth import hash_password  # noqa: E402
from database import SessionLocal  # noqa: E402
from main import app, _FAILED_ATTEMPTS  # noqa: E402

client = TestClient(app)

PATIENT = {
    "full_name": "Asha Rao",
    "age": 54,
    "gender": "Female",
    "contact_number": "9876543210",
    "symptoms": "headache and body pain",
    "medical_history": "chronic kidney disease",
    "current_medications": "Ecosprin 75mg daily",
    "consent": True,
}


@pytest.fixture(scope="module")
def doctor_headers():
    db = SessionLocal()
    if not db.query(models.Doctor).filter_by(email="doc@test.local").first():
        db.add(models.Doctor(name="Dr. Test", email="doc@test.local", password_hash=hash_password("pw123456")))
        db.commit()
    db.close()
    r = client.post("/auth/login", json={"email": "doc@test.local", "password": "pw123456"})
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture(autouse=True)
def _reset_rate_limit():
    _FAILED_ATTEMPTS.clear()


def _new_patient():
    r = client.post("/patients", json=PATIENT)
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {"id", "full_name", "status", "access_code"}
    return body


def test_patient_data_is_not_public():
    _new_patient()
    for path in ("/patients", "/patients/1", "/patients/1/lab-reports", "/patients/1/draft", "/doctor/patients"):
        assert client.get(path).status_code == 401, path
    assert client.post("/patients/1/generate-draft").status_code == 401


def test_full_flow_and_patient_portal(doctor_headers):
    p = _new_patient()

    # Pending result: no AI content leaks to the patient
    r = client.post("/patient-portal/status", json={"patient_id": p["id"], "access_code": p["access_code"]})
    assert r.status_code == 200 and r.json()["status"] == "pending"
    assert r.json()["final_medications"] is None

    # Wrong code -> generic 404
    r = client.post("/patient-portal/status", json={"patient_id": p["id"], "access_code": "AAAA-AAAA"})
    assert r.status_code == 404

    # Draft: rule engine catches aspirin(brand) + ibuprofen and kidney history
    r = client.post(f"/patients/{p['id']}/generate-draft", headers=doctor_headers)
    assert r.status_code == 200
    draft = r.json()
    assert "aspirin" in draft["rule_engine_flags"] and "kidney" in draft["rule_engine_flags"]

    # Empty approval is rejected
    r = client.post(f"/doctor/review/{draft['id']}", headers=doctor_headers, json={"decision": "approved"})
    assert r.status_code == 400

    r = client.post(
        f"/doctor/review/{draft['id']}",
        headers=doctor_headers,
        json={"decision": "approved", "final_notes": "Rest", "final_medications": "Paracetamol 500mg", "final_diet": "Fluids"},
    )
    assert r.status_code == 200

    # Second review of the same draft is blocked
    r = client.post(f"/doctor/review/{draft['id']}", headers=doctor_headers, json={"decision": "rejected"})
    assert r.status_code == 409

    # No new drafts after review
    assert client.post(f"/patients/{p['id']}/generate-draft", headers=doctor_headers).status_code == 409

    # Patient sees only the doctor-approved content (code is case/dash-insensitive)
    code = p["access_code"].replace("-", "").lower()
    r = client.post("/patient-portal/status", json={"patient_id": p["id"], "access_code": code})
    body = r.json()
    assert body["status"] == "approved"
    assert body["final_medications"] == "Paracetamol 500mg"
    assert body["doctor_name"] == "Dr. Test"
    assert "ibuprofen" not in str(body).lower()


def test_only_latest_draft_can_be_reviewed(doctor_headers):
    p = _new_patient()
    first = client.post(f"/patients/{p['id']}/generate-draft", headers=doctor_headers).json()
    client.post(f"/patients/{p['id']}/generate-draft", headers=doctor_headers)
    r = client.post(f"/doctor/review/{first['id']}", headers=doctor_headers, json={"decision": "rejected"})
    assert r.status_code == 409


def test_lab_upload_requires_access_code(doctor_headers):
    p = _new_patient()
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (600, 120), "white")
    ImageDraw.Draw(img).text((10, 40), "Glucose 165 mg/dL", fill="black")
    buf = io.BytesIO()
    img.save(buf, "PNG")
    files = {"file": ("report.png", buf.getvalue(), "image/png")}

    assert client.post(f"/patients/{p['id']}/upload-lab-report", files=files).status_code == 403
    r = client.post(
        f"/patients/{p['id']}/upload-lab-report", files=files, data={"access_code": p["access_code"]}
    )
    # 503 only if the Tesseract binary isn't installed on this machine
    assert r.status_code in (200, 503)
    if r.status_code == 200:
        assert "ocr_text" not in r.json()  # OCR text is for the doctor only
        reports = client.get(f"/patients/{p['id']}/lab-reports", headers=doctor_headers).json()
        assert len(reports) == 1


def test_access_code_bruteforce_is_rate_limited():
    p = _new_patient()
    codes = [client.post("/patient-portal/status", json={"patient_id": p["id"], "access_code": f"BAD{i}"}).status_code for i in range(11)]
    assert codes[:10] == [404] * 10 and codes[10] == 429


def test_invalid_intake_rejected():
    assert client.post("/patients", json={**PATIENT, "gender": "x"}).status_code == 422


def _png(text: str) -> bytes:
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (600, 120), "white")
    ImageDraw.Draw(img).text((10, 40), text, fill="black")
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def test_multi_upload_with_types_dates_and_later_upload(doctor_headers):
    p = _new_patient()
    files = [
        ("files", ("march.png", _png("HbA1c 7.9 %"), "image/png")),
        ("files", ("today.png", _png("HbA1c 6.8 %"), "image/png")),
        ("files", ("notes.docx", b"abc", "application/octet-stream")),
    ]
    data = {
        "access_code": p["access_code"],
        "report_types": ["previous", "current", "current"],
        "report_dates": ["2026-03-02", "", ""],
    }
    r = client.post(f"/patients/{p['id']}/lab-reports", files=files, data=data)
    assert r.status_code == 200, r.text
    body = r.json()
    if body["uploaded"] == 0:
        pytest.skip("Tesseract not installed on this machine")
    assert body["uploaded"] == 2 and body["failed"] == 1
    assert body["results"][0]["report_type"] == "previous" and body["results"][0]["report_date"] == "2026-03-02"
    assert "Unsupported" in body["results"][2]["error"]

    # Future date is rejected per file
    r = client.post(
        f"/patients/{p['id']}/lab-reports",
        files=[("files", ("x.png", _png("Glucose 100"), "image/png"))],
        data={"access_code": p["access_code"], "report_types": ["current"], "report_dates": ["2999-01-01"]},
    )
    assert r.json()["results"][0]["ok"] is False

    # Patient sees their uploads (no OCR text) on the result page and may upload more
    status = client.post("/patient-portal/status", json={"patient_id": p["id"], "access_code": p["access_code"]}).json()
    assert status["can_upload_lab_reports"] is True
    assert [x["original_filename"] for x in status["lab_reports"]] == ["march.png", "today.png"]
    assert "ocr_text" not in status["lab_reports"][0]

    # Draft uses both reports; a report uploaded afterwards is flagged for the doctor
    draft = client.post(f"/patients/{p['id']}/generate-draft", headers=doctor_headers).json()
    assert "2 lab report(s)" in draft["ai_diagnosis_notes"]
    card = client.get(f"/doctor/patients/{p['id']}", headers=doctor_headers).json()
    assert card["lab_report_count"] == 2 and card["has_new_lab_reports"] is False

    client.post(
        f"/patients/{p['id']}/lab-reports",
        files=[("files", ("later.png", _png("Creatinine 1.4"), "image/png"))],
        data={"access_code": p["access_code"]},
    )
    card = client.get(f"/doctor/patients/{p['id']}", headers=doctor_headers).json()
    assert card["has_new_lab_reports"] is True

    reports = client.get(f"/patients/{p['id']}/lab-reports", headers=doctor_headers).json()
    assert {r["report_type"] for r in reports} == {"previous", "current"}


def test_doctor_can_reset_lost_access_code(doctor_headers):
    p = _new_patient()
    assert client.post(f"/doctor/patients/{p['id']}/reset-access-code").status_code == 401
    r = client.post(f"/doctor/patients/{p['id']}/reset-access-code", headers=doctor_headers)
    new_code = r.json()["access_code"]
    assert r.status_code == 200 and new_code != p["access_code"]
    old = client.post("/patient-portal/status", json={"patient_id": p["id"], "access_code": p["access_code"]})
    new = client.post("/patient-portal/status", json={"patient_id": p["id"], "access_code": new_code})
    assert old.status_code == 404 and new.status_code == 200


def test_draft_has_detailed_diet_plan(doctor_headers):
    payload = {**PATIENT, "medical_history": "type 2 diabetes", "current_medications": "Metformin 500mg"}
    p = client.post("/patients", json=payload).json()
    draft = client.post(f"/patients/{p['id']}/generate-draft", headers=doctor_headers).json()
    diet = draft["ai_diet_suggestions"]
    for heading in ("FOODS TO AVOID", "EAT MORE OF", "SAMPLE DAY", "FOOD & MEDICINE"):
        assert heading in diet
    assert "Metformin" in diet and "jalebi" in diet.lower()



@pytest.fixture(scope="module")
def admin_headers():
    db = SessionLocal()
    if not db.query(models.Doctor).filter_by(email="admin@test.local").first():
        db.add(models.Doctor(name="Dr. Admin", email="admin@test.local", password_hash=hash_password("adminpass1"), role="admin"))
        db.commit()
    db.close()
    r = client.post("/auth/login", json={"email": "admin@test.local", "password": "adminpass1"})
    assert r.status_code == 200 and r.json()["role"] == "admin"
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_consent_is_required():
    payload = {k: v for k, v in PATIENT.items() if k != "consent"}
    assert client.post("/patients", json=payload).status_code == 422
    assert client.post("/patients", json={**payload, "consent": False}).status_code == 422


def test_ai_never_receives_name_or_phone(doctor_headers, monkeypatch):
    import json as _json
    import ai_service

    payload = {**PATIENT, "full_name": "Meera Iyer", "contact_number": "9123456789",
               "symptoms": "Meera Iyer has fever since 2 days, call 9123456789 or meera@example.com"}
    p = client.post("/patients", json=payload).json()
    sent = {}

    class FakeResp:
        status_code = 200

        def json(self):
            body = {"diagnosis_notes": "n", "medication_suggestions": ["Paracetamol 500 mg"],
                    "diet_plan": {"avoid": [{"food": "x", "reason": "y"}]}}
            return {"candidates": [{"content": {"parts": [{"text": _json.dumps(body)}]}}]}

    def fake_post(url, **kw):
        sent["prompt"] = kw["json"]["contents"][0]["parts"][0]["text"]
        return FakeResp()

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(ai_service.requests, "post", fake_post)
    draft = client.post(f"/patients/{p['id']}/generate-draft", headers=doctor_headers).json()
    assert draft["source"] == "gemini"
    prompt = sent["prompt"]
    assert "fever" in prompt
    for secret in ("Meera", "Iyer", "9123456789", "meera@example.com"):
        assert secret not in prompt, secret


def test_admin_only_endpoints_and_audit_log(doctor_headers, admin_headers):
    assert client.get("/admin/audit-log", headers=doctor_headers).status_code == 403
    assert client.get("/admin/doctors", headers=doctor_headers).status_code == 403
    p = _new_patient()
    client.post(f"/patients/{p['id']}/generate-draft", headers=doctor_headers)
    log = client.get(f"/admin/audit-log?patient_id={p['id']}", headers=admin_headers).json()
    actions = {e["action"] for e in log}
    assert {"patient.created", "draft.generated"} <= actions
    assert all("Asha" not in (e["detail"] or "") for e in log)


def test_admin_manages_doctors(admin_headers):
    new = {"name": "Dr. New", "email": "new@test.local", "password": "longpass1", "registration_number": "KMC-1234"}
    r = client.post("/admin/doctors", headers=admin_headers, json=new)
    assert r.status_code == 200, r.text
    doc_id = r.json()["id"]
    assert client.post("/admin/doctors", headers=admin_headers, json=new).status_code == 409
    assert client.post("/auth/login", json={"email": new["email"], "password": new["password"]}).status_code == 200
    client.post(f"/admin/doctors/{doc_id}/active", headers=admin_headers, json={"is_active": False})
    assert client.post("/auth/login", json={"email": new["email"], "password": new["password"]}).status_code == 401


def test_registration_number_reaches_patient(doctor_headers):
    client.put("/auth/me", headers=doctor_headers, json={"registration_number": "MMC-2026-77"})
    p = _new_patient()
    draft = client.post(f"/patients/{p['id']}/generate-draft", headers=doctor_headers).json()
    client.post(f"/doctor/review/{draft['id']}", headers=doctor_headers,
                json={"decision": "approved", "final_notes": "Rest"})
    body = client.post("/patient-portal/status", json={"patient_id": p["id"], "access_code": p["access_code"]}).json()
    assert body["doctor_registration_number"] == "MMC-2026-77"


def test_original_file_is_stored_encrypted_and_viewable(doctor_headers):
    p = _new_patient()
    png = _png("Glucose 165 mg/dL")
    r = client.post(f"/patients/{p['id']}/lab-reports", files=[("files", ("r.png", png, "image/png"))],
                    data={"access_code": p["access_code"]})
    if r.json()["uploaded"] == 0:
        pytest.skip("Tesseract not installed on this machine")
    rid = r.json()["results"][0]["id"]
    reports = client.get(f"/patients/{p['id']}/lab-reports", headers=doctor_headers).json()
    assert reports[0]["has_file"] is True
    db = SessionLocal()
    stored = db.query(models.LabReport).filter_by(id=rid).first().file_data
    db.close()
    assert stored != png  # encrypted at rest
    f = client.get(f"/patients/{p['id']}/lab-reports/{rid}/file", headers=doctor_headers)
    assert f.status_code == 200 and f.content == png and f.headers["content-type"] == "image/png"
    assert client.get(f"/patients/{p['id']}/lab-reports/{rid}/file").status_code == 401


def test_admin_can_erase_patient(doctor_headers, admin_headers):
    p = _new_patient()
    assert client.delete(f"/admin/patients/{p['id']}", headers=doctor_headers).status_code == 403
    assert client.delete(f"/admin/patients/{p['id']}", headers=admin_headers).status_code == 200
    assert client.get(f"/doctor/patients/{p['id']}", headers=doctor_headers).status_code == 404
    log = client.get(f"/admin/audit-log?patient_id={p['id']}", headers=admin_headers).json()
    assert "patient.deleted" in {e["action"] for e in log}
