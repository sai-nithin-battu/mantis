"""Initial job and audit tables.

Revision ID: 0001_initial
Revises:
Create Date: 2026-12-06
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "audit_job",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("idempotency_key", sa.String(200), nullable=True),
        sa.Column("state", sa.String(32), nullable=False),
        sa.Column("attempt", sa.Integer(), nullable=False),
        sa.Column("max_attempts", sa.Integer(), nullable=False),
        sa.Column("lease_owner", sa.String(80), nullable=True),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_category", sa.String(80), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("idempotency_key"),
    )
    op.create_index("ix_audit_job_state_lease", "audit_job", ["state", "lease_expires_at"])
    op.create_table(
        "stored_audit",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("job_id", sa.String(64), sa.ForeignKey("audit_job.id"), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.UniqueConstraint("job_id"),
    )
    op.create_table(
        "stored_document",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("audit_id", sa.String(64), sa.ForeignKey("stored_audit.id"), nullable=False),
        sa.Column("document_name", sa.String(300), nullable=False),
        sa.Column("role", sa.String(40), nullable=False),
    )
    op.create_index("ix_stored_document_audit_id", "stored_document", ["audit_id"])
    op.create_table(
        "stored_finding",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("audit_id", sa.String(64), sa.ForeignKey("stored_audit.id"), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("finding_state", sa.String(40), nullable=False),
    )
    op.create_index("ix_stored_finding_audit_id", "stored_finding", ["audit_id"])
    op.create_table(
        "stored_evidence",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("finding_id", sa.Integer(), sa.ForeignKey("stored_finding.id"), nullable=False),
        sa.Column("document_name", sa.String(300), nullable=False),
        sa.Column("page_number", sa.Integer(), nullable=False),
    )
    op.create_index("ix_stored_evidence_finding_id", "stored_evidence", ["finding_id"])
    op.create_table(
        "stored_calculation",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("finding_id", sa.Integer(), sa.ForeignKey("stored_finding.id"), nullable=False),
        sa.Column("amount", sa.Numeric(18, 2), nullable=True),
        sa.Column("currency", sa.String(3), nullable=True),
        sa.Column("effect", sa.String(32), nullable=False),
        sa.UniqueConstraint("finding_id"),
    )
    op.create_table(
        "stored_event",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("audit_id", sa.String(64), sa.ForeignKey("stored_audit.id"), nullable=False),
        sa.Column("name", sa.String(80), nullable=False),
    )
    op.create_index("ix_stored_event_audit_id", "stored_event", ["audit_id"])
    op.create_table(
        "stored_review",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("audit_id", sa.String(64), sa.ForeignKey("stored_audit.id"), nullable=False),
        sa.Column("status", sa.String(40), nullable=False),
        sa.UniqueConstraint("audit_id"),
    )


def downgrade() -> None:
    op.drop_table("stored_review")
    op.drop_index("ix_stored_event_audit_id", table_name="stored_event")
    op.drop_table("stored_event")
    op.drop_table("stored_calculation")
    op.drop_index("ix_stored_evidence_finding_id", table_name="stored_evidence")
    op.drop_table("stored_evidence")
    op.drop_index("ix_stored_finding_audit_id", table_name="stored_finding")
    op.drop_table("stored_finding")
    op.drop_index("ix_stored_document_audit_id", table_name="stored_document")
    op.drop_table("stored_document")
    op.drop_table("stored_audit")
    op.drop_index("ix_audit_job_state_lease", table_name="audit_job")
    op.drop_table("audit_job")
