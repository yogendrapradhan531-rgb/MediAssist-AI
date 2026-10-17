"""
Tests for the Alembic migrations:
  * a brand-new database migrated to head matches models.py exactly
  * a database created by an older version of the app (before Alembic) is adopted safely
  * migrations can be rolled back and re-applied

    pytest -q test_migrations.py
"""

import os
import tempfile

os.environ["MEDIASSIST_SKIP_ENV_FILE"] = "1"
os.environ.setdefault("DATABASE_URL", "sqlite:///" + os.path.join(tempfile.mkdtemp(), "unused.db"))

from alembic import command  # noqa: E402
from alembic.autogenerate import compare_metadata  # noqa: E402
from alembic.migration import MigrationContext  # noqa: E402
from alembic.script import ScriptDirectory  # noqa: E402
from sqlalchemy import create_engine, inspect, text  # noqa: E402

import database  # noqa: E402
import models  # noqa: E402,F401

CHECKED = {"add_table", "remove_table", "add_column", "remove_column", "add_index", "remove_index"}


def _engine():
    path = os.path.join(tempfile.mkdtemp(), "m.db")
    return create_engine(f"sqlite:///{path}")


def _schema_diffs(eng):
    with eng.connect() as conn:
        ctx = MigrationContext.configure(conn, opts={"compare_type": False})
        diffs = compare_metadata(ctx, database.Base.metadata)
    return [d for d in diffs if isinstance(d, tuple) and d[0] in CHECKED]


def _head():
    return ScriptDirectory.from_config(database.alembic_config()).get_current_head()


def _current(eng):
    with eng.connect() as conn:
        return MigrationContext.configure(conn).get_current_revision()


def test_fresh_database_matches_models():
    eng = _engine()
    database.init_db(eng)
    assert _current(eng) == _head()
    assert _schema_diffs(eng) == []


def test_pre_alembic_database_is_adopted_without_data_loss():
    eng = _engine()
    # Schema exactly as the very first version of the app created it (no Alembic, older columns)
    with eng.begin() as c:
        c.execute(text("CREATE TABLE patients (id INTEGER PRIMARY KEY, full_name VARCHAR(100) NOT NULL, age INTEGER NOT NULL, "
                       "gender VARCHAR(20) NOT NULL, contact_number VARCHAR(20) NOT NULL, symptoms TEXT NOT NULL, "
                       "medical_history TEXT, current_medications TEXT, status VARCHAR(20), created_at DATETIME)"))
        c.execute(text("CREATE INDEX ix_patients_id ON patients (id)"))
        c.execute(text("CREATE TABLE doctors (id INTEGER PRIMARY KEY, name VARCHAR(100) NOT NULL, email VARCHAR(120) NOT NULL, "
                       "password_hash VARCHAR(200) NOT NULL, specialization VARCHAR(100))"))
        c.execute(text("CREATE INDEX ix_doctors_id ON doctors (id)"))
        c.execute(text("CREATE UNIQUE INDEX ix_doctors_email ON doctors (email)"))
        c.execute(text("CREATE TABLE drafts (id INTEGER PRIMARY KEY, patient_id INTEGER NOT NULL REFERENCES patients(id), "
                       "ai_diagnosis_notes TEXT, ai_medication_suggestions TEXT, ai_diet_suggestions TEXT, "
                       "rule_engine_flags TEXT, source VARCHAR(20), created_at DATETIME)"))
        c.execute(text("CREATE INDEX ix_drafts_id ON drafts (id)"))
        c.execute(text("CREATE TABLE approvals (id INTEGER PRIMARY KEY, draft_id INTEGER NOT NULL REFERENCES drafts(id), "
                       "doctor_id INTEGER NOT NULL REFERENCES doctors(id), decision VARCHAR(20) NOT NULL, final_notes TEXT, "
                       "final_medications TEXT, final_diet TEXT, decided_at DATETIME)"))
        c.execute(text("CREATE INDEX ix_approvals_id ON approvals (id)"))
        c.execute(text("CREATE TABLE lab_reports (id INTEGER PRIMARY KEY, patient_id INTEGER NOT NULL REFERENCES patients(id), "
                       "original_filename VARCHAR(255) NOT NULL, ocr_text TEXT, uploaded_at DATETIME)"))
        c.execute(text("CREATE INDEX ix_lab_reports_id ON lab_reports (id)"))
        c.execute(text("INSERT INTO doctors (name, email, password_hash) VALUES ('Dr. Old', 'old@x.in', 'h')"))
        c.execute(text("INSERT INTO patients (full_name, age, gender, contact_number, symptoms, status) "
                       "VALUES ('Old Patient', 40, 'Male', '99999', 'cough', 'pending')"))

    database.init_db(eng)

    assert _current(eng) == _head()
    assert _schema_diffs(eng) == []
    with eng.connect() as c:
        assert c.execute(text("SELECT full_name FROM patients")).scalar() == "Old Patient"
        assert c.execute(text("SELECT role FROM doctors WHERE email = 'old@x.in'")).scalar() == "admin"
        assert c.execute(text("SELECT is_active FROM doctors")).scalar() in (1, True)
    assert "audit_logs" in inspect(eng).get_table_names()

    # Running again is a no-op
    database.init_db(eng)
    assert _current(eng) == _head()


def test_downgrade_and_upgrade_again():
    eng = _engine()
    database.init_db(eng)
    cfg = database.alembic_config()
    with eng.begin() as conn:
        cfg.attributes["connection"] = conn
        command.downgrade(cfg, "base")
    assert set(inspect(eng).get_table_names()) <= {"alembic_version"}
    with eng.begin() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "head")
    assert _schema_diffs(eng) == []
