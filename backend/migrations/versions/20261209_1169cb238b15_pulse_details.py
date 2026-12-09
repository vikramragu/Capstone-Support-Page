"""pulse details

Revision ID: 1169cb238b15
Revises: b17a134bea92
Create Date: 2026-12-09 21:27:12.428714
"""
from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from alembic import op


revision = '1169cb238b15'
down_revision = 'b17a134bea92'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "pulses",
        sa.Column(
            "details",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
            comment="The pulse's parts for the staff screen: headline, themes with quotes, repeated questions, "
            "actions, review counts, fetch status",
        ),
    )


def downgrade() -> None:
    op.drop_column("pulses", "details")
