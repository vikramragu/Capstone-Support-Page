"""Who decided: the signed-in staff email on approvals and reviewed replies (phase 8).

Revision ID: 5c1e9a7d2b40
Revises: 1169cb238b15
Create Date: 2026-12-20 11:30:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op


revision = "5c1e9a7d2b40"
down_revision = "1169cb238b15"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "approvals",
        sa.Column("decided_by", sa.Text, nullable=True, comment="Staff email from Cloudflare Access, or 'staff'"),
    )
    op.add_column(
        "replies",
        sa.Column("reviewed_by", sa.Text, nullable=True, comment="Staff email from Cloudflare Access, or 'staff'"),
    )


def downgrade() -> None:
    op.drop_column("replies", "reviewed_by")
    op.drop_column("approvals", "decided_by")
