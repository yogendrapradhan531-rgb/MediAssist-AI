"""Index patient_id on drafts and lab_reports (faster dashboard and report lookups).

Revision ID: 0002
Revises: 0001
Create Date: 2026-10-05
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: Union[str, None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

INDEXES = [("ix_drafts_patient_id", "drafts"), ("ix_lab_reports_patient_id", "lab_reports")]


def _existing(table: str) -> set[str]:
    return {ix["name"] for ix in sa.inspect(op.get_bind()).get_indexes(table)}


def upgrade() -> None:
    for name, table in INDEXES:
        # Databases adopted from before Alembic may already have it (created by create_all)
        if name not in _existing(table):
            op.create_index(name, table, ["patient_id"], unique=False)


def downgrade() -> None:
    for name, table in INDEXES:
        if name in _existing(table):
            op.drop_index(name, table_name=table)
