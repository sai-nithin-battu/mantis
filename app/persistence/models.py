"""Normalised audit tables. Money is ``Numeric``, never a binary float."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from sqlalchemy import DateTime, ForeignKey, Index, Integer, Numeric, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class Job(Base):
    __tablename__ = "audit_job"
    __table_args__ = (Index("ix_audit_job_state_lease", "state", "lease_expires_at"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(200), unique=True)
    state: Mapped[str] = mapped_column(String(32), nullable=False)
    attempt: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    lease_owner: Mapped[str | None] = mapped_column(String(80))
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error_category: Mapped[str | None] = mapped_column(String(80))
    content_sha256: Mapped[str | None] = mapped_column(String(64))
    fence: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    audit: Mapped[StoredAudit | None] = relationship(back_populates="job")


class StoredAudit(Base):
    __tablename__ = "stored_audit"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("audit_job.id"), unique=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    job: Mapped[Job] = relationship(back_populates="audit")
    documents: Mapped[list[StoredDocument]] = relationship(back_populates="audit")
    findings: Mapped[list[StoredFinding]] = relationship(back_populates="audit")
    events: Mapped[list[StoredEvent]] = relationship(back_populates="audit")
    review: Mapped[StoredReview | None] = relationship(back_populates="audit")


class StoredDocument(Base):
    __tablename__ = "stored_document"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    audit_id: Mapped[str] = mapped_column(ForeignKey("stored_audit.id"), index=True)
    document_name: Mapped[str] = mapped_column(String(300), nullable=False)
    role: Mapped[str] = mapped_column(String(40), nullable=False, default="unknown")
    audit: Mapped[StoredAudit] = relationship(back_populates="documents")


class StoredFinding(Base):
    __tablename__ = "stored_finding"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    audit_id: Mapped[str] = mapped_column(ForeignKey("stored_audit.id"), index=True)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    finding_state: Mapped[str] = mapped_column(String(40), nullable=False)
    audit: Mapped[StoredAudit] = relationship(back_populates="findings")
    evidence: Mapped[list[StoredEvidence]] = relationship(back_populates="finding")
    calculation: Mapped[StoredCalculation | None] = relationship(back_populates="finding")


class StoredEvidence(Base):
    __tablename__ = "stored_evidence"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    finding_id: Mapped[int] = mapped_column(ForeignKey("stored_finding.id"), index=True)
    document_name: Mapped[str] = mapped_column(String(300), nullable=False)
    page_number: Mapped[int] = mapped_column(Integer, nullable=False)
    finding: Mapped[StoredFinding] = relationship(back_populates="evidence")


class StoredCalculation(Base):
    __tablename__ = "stored_calculation"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    finding_id: Mapped[int] = mapped_column(ForeignKey("stored_finding.id"), unique=True)
    amount: Mapped[Decimal | None] = mapped_column(Numeric(18, 2))
    currency: Mapped[str | None] = mapped_column(String(3))
    effect: Mapped[str] = mapped_column(String(32), nullable=False)
    finding: Mapped[StoredFinding] = relationship(back_populates="calculation")


class StoredEvent(Base):
    __tablename__ = "stored_event"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    audit_id: Mapped[str] = mapped_column(ForeignKey("stored_audit.id"), index=True)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    audit: Mapped[StoredAudit] = relationship(back_populates="events")


class StoredReview(Base):
    __tablename__ = "stored_review"
    __table_args__ = (UniqueConstraint("audit_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    audit_id: Mapped[str] = mapped_column(ForeignKey("stored_audit.id"))
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="pending")
    audit: Mapped[StoredAudit] = relationship(back_populates="review")
