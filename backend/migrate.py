"""
migrate.py
----------
Brings the database up to the latest schema. Safe to run any time, for any database:
  * new database            -> creates all tables
  * created by an older app  -> adopts it into Alembic (no data lost), then upgrades
  * already up to date       -> does nothing

    python migrate.py

(Plain `alembic upgrade head` also works once a database is managed by Alembic.)
"""

import env_loader  # noqa: F401  (loads backend/.env)
from database import DATABASE_URL, ensure_admin, run_migrations

if __name__ == "__main__":
    safe_url = DATABASE_URL.split("@")[-1] if "@" in DATABASE_URL else DATABASE_URL
    print(f"Migrating {safe_url} ...")
    run_migrations()  # always runs, whatever AUTO_MIGRATE says
    ensure_admin()
    print("Database is up to date.")
