"""
database.py
-----------
Database connection setup. Set DATABASE_URL to point at PostgreSQL
(the project's chosen production database) or leave unset to fall
back to a local SQLite file for zero-config quick testing.
"""

import os
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+pg8000://mediassist:mediassist123@localhost:5432/mediassist",
)
connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}

engine = create_engine(DATABASE_URL, connect_args=connect_args)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
