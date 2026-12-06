"""Fence token and content hash for audit jobs.

Revision ID: 0002_job_fence
Revises: 0001_initial
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0002_job_fence"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("audit_job", sa.Column("content_sha256", sa.String(64), nullable=True))
    op.add_column("audit_job", sa.Column("fence", sa.Integer(), nullable=False, server_default="0"))


def downgrade() -> None:
    op.drop_column("audit_job", "fence")
    op.drop_column("audit_job", "content_sha256")
