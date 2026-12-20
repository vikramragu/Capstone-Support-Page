"""The staff team: who may use the staff area, and their role (phase 8).

Revision ID: 8a3f6c1d9e72
Revises: 5c1e9a7d2b40
Create Date: 2026-12-20 13:20:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "8a3f6c1d9e72"
down_revision = "5c1e9a7d2b40"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "staff_members",
        sa.Column("email", sa.Text, primary_key=True, comment="Lower case, as Cloudflare Access reports it"),
        sa.Column("role", sa.Text, nullable=False, comment="admin, approver or viewer"),
        sa.Column("added_by", sa.Text, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("role in ('admin', 'approver', 'viewer')", name="staff_role"),
    )


def downgrade() -> None:
    op.drop_table("staff_members")
