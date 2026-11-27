"""Route each patient to a specialty: patients.specialty and patients.routing_reason.

Existing patients are assigned to General Medicine.

Revision ID: 0003
Revises: 0002
Create Date: 2026-10-29
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: Union[str, None] = "0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    existing = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("patients")}
    with op.batch_alter_table("patients") as batch:
        if "specialty" not in existing:
            batch.add_column(sa.Column("specialty", sa.String(length=50), nullable=True))
        if "routing_reason" not in existing:
            batch.add_column(sa.Column("routing_reason", sa.String(length=200), nullable=True))
    op.execute(
        "UPDATE patients SET specialty = 'General Medicine', "
        "routing_reason = 'Existing case (created before specialty routing)' WHERE specialty IS NULL"
    )


def downgrade() -> None:
    existing = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("patients")}
    with op.batch_alter_table("patients") as batch:
        if "routing_reason" in existing:
            batch.drop_column("routing_reason")
        if "specialty" in existing:
            batch.drop_column("specialty")
