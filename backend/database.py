"""
database.py
-----------
Database connection setup. Set DATABASE_URL to point at PostgreSQL
(the project's chosen production database) or leave it unset to use a
local SQLite file (backend/mediassist.db) for zero-config testing.

The schema is managed with Alembic migrations (backend/migrations). On startup the app runs
`alembic upgrade head` automatically (set AUTO_MIGRATE=0 to do it yourself, e.g. in a deploy step).
"""

import os
from sqlalchemy import MetaData, create_engine, event, inspect, text
from sqlalchemy.orm import sessionmaker, declarative_base

BACKEND_DIR = os.path.dirname(os.path.abspath(__file__))
# The first migration; databases created before Alembic was added are "stamped" at this revision.
BASELINE_REVISION = "0001"

_DEFAULT_SQLITE = "sqlite:///" + os.path.join(BACKEND_DIR, "mediassist.db")

# No DATABASE_URL -> a local SQLite file next to this script (zero setup).
# For PostgreSQL set e.g. DATABASE_URL=postgresql://mediassist:mediassist123@localhost:5432/mediassist
DATABASE_URL = os.getenv("DATABASE_URL", "").strip() or _DEFAULT_SQLITE

# Use the psycopg2-binary driver we install. Newer SQLAlchemy (2.1+) otherwise assumes the
# separate "psycopg" (v3) package for plain postgresql:// URLs. Render/Heroku also hand out
# postgres:// URLs, which SQLAlchemy doesn't accept.
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = "postgresql://" + DATABASE_URL[len("postgres://"):]
if DATABASE_URL.startswith("postgresql://"):
    DATABASE_URL = "postgresql+psycopg2://" + DATABASE_URL[len("postgresql://"):]

_IS_SQLITE = DATABASE_URL.startswith("sqlite")
connect_args = {"check_same_thread": False, "timeout": 15} if _IS_SQLITE else {}

engine = create_engine(DATABASE_URL, connect_args=connect_args, pool_pre_ping=True)

if _IS_SQLITE:
    @event.listens_for(engine, "connect")
    def _configure_sqlite(dbapi_conn, _connection_record):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA busy_timeout=5000")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.close()
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
# Predictable constraint/index names, so future migrations can alter them (SQLite needs names in batch mode).
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}
Base = declarative_base(metadata=MetaData(naming_convention=NAMING_CONVENTION))


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def alembic_config():
    from alembic.config import Config

    cfg = Config(os.path.join(BACKEND_DIR, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(BACKEND_DIR, "migrations"))
    cfg.attributes["configure_logger"] = False  # keep uvicorn's logging as it is
    return cfg


def _patch_pre_alembic_schema(eng) -> None:
    """Brings a database created BEFORE Alembic was added up to the baseline schema (revision 0001),
    so it can be stamped and then upgraded normally. Only ever runs once per database."""
    import models  # noqa: F401  (registers the tables on Base)

    Base.metadata.create_all(bind=eng)  # creates any missing tables (never alters existing ones)
    pg = eng.dialect.name == "postgresql"
    added_columns = {
        "patients": {
            "access_code_hash": "VARCHAR(200)",
            "consent_given_at": "TIMESTAMP",
            "consent_version": "VARCHAR(20)",
        },
        "lab_reports": {
            "report_type": "VARCHAR(20) DEFAULT 'current' NOT NULL",
            "report_date": "DATE",
            "file_data": "BYTEA" if pg else "BLOB",
            "file_size": "INTEGER",
        },
        "drafts": {"last_lab_report_id": "INTEGER"},
        "doctors": {
            "registration_number": "VARCHAR(50)",
            "role": "VARCHAR(20) DEFAULT 'doctor' NOT NULL",
            "is_active": "BOOLEAN DEFAULT TRUE NOT NULL" if pg else "BOOLEAN DEFAULT 1 NOT NULL",
        },
    }
    inspector = inspect(eng)
    for table, columns in added_columns.items():
        existing = {c["name"] for c in inspector.get_columns(table)}
        for name, ddl in columns.items():
            if name not in existing:
                with eng.begin() as conn:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"))


def run_migrations(eng=None) -> None:
    """Upgrades the database to the latest schema. Handles three cases:
    a brand-new database, an Alembic-managed one, and one created before Alembic was added."""
    from alembic import command

    eng = eng or engine
    cfg = alembic_config()
    tables = set(inspect(eng).get_table_names())
    if "alembic_version" not in tables and "patients" in tables:
        print("[MediAssist] Existing database found -- adopting it into Alembic migrations.", flush=True)
        _patch_pre_alembic_schema(eng)
        with eng.begin() as conn:
            cfg.attributes["connection"] = conn
            command.stamp(cfg, BASELINE_REVISION)
    with eng.begin() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "head")


def ensure_admin(eng=None) -> None:
    """Make sure someone can manage the system: if there is no admin yet, the first doctor becomes admin."""
    eng = eng or engine
    with eng.begin() as conn:
        has_admin = conn.execute(text("SELECT COUNT(*) FROM doctors WHERE role = 'admin'")).scalar()
        if not has_admin:
            first = conn.execute(text("SELECT MIN(id) FROM doctors")).scalar()
            if first is not None:
                conn.execute(text("UPDATE doctors SET role = 'admin' WHERE id = :id"), {"id": first})
                print(f"[MediAssist] No admin account found -- doctor #{first} is now the admin.", flush=True)


def init_db(eng=None) -> None:
    eng = eng or engine
    if os.getenv("AUTO_MIGRATE", "1") != "0":
        run_migrations(eng)
    try:
        ensure_admin(eng)
    except Exception as e:  # e.g. AUTO_MIGRATE=0 and the tables don't exist yet
        print(f"[MediAssist] Database not ready ({type(e).__name__}) -- run: alembic upgrade head", flush=True)
