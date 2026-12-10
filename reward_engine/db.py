"""SQLAlchemy models (business tables carry the platform audit columns)."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def _uuid() -> uuid.UUID:
    return uuid.uuid4()


class Base(DeclarativeBase):
    pass


class AuditColumns:
    """Columns every business table in this platform carries; deleted_at is soft delete."""

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=_uuid)
    org_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    site_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    created_by: Mapped[str] = mapped_column(String(64), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )
    updated_by: Mapped[str | None] = mapped_column(String(64))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ReferralReportRow(Base, AuditColumns):
    """A referral report filed by a referrer (referrer_type: member/external)."""

    __tablename__ = "referral_reports"

    report_no: Mapped[str] = mapped_column(String(40), nullable=False)
    referrer_type: Mapped[str] = mapped_column(String(20), nullable=False)
    referrer_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    external_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    intended_product_code: Mapped[str] = mapped_column(String(40), nullable=False)


class ConversionRow(Base, AuditColumns):
    """Inflow of an external conversion (filled by the upstream conversion feed)."""

    __tablename__ = "conversions"

    report_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("referral_reports.id"), nullable=False
    )
    conversion_no: Mapped[str] = mapped_column(String(40), nullable=False)
    paid_fen: Mapped[int] = mapped_column(BigInteger, nullable=False)
    converted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    reward_entitlement: Mapped[str] = mapped_column(String(10), nullable=False, default="cash")

    report: Mapped[ReferralReportRow] = relationship(lazy="joined")


class RewardRuleVersionRow(Base, AuditColumns):
    """Versioned rule set; config_json holds items/tiers/points_per_fen."""

    __tablename__ = "reward_rule_versions"

    version: Mapped[int] = mapped_column(Integer, nullable=False)
    config_json: Mapped[dict] = mapped_column(JSONB, nullable=False)
    effective_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    note: Mapped[str | None] = mapped_column(String(200))


class RewardItemRow(Base, AuditColumns):
    """One reward per conversion; ``conversion_id`` is the idempotency key."""

    __tablename__ = "reward_items"

    conversion_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("conversions.id"), nullable=False
    )
    report_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("referral_reports.id"), nullable=False
    )
    payee_type: Mapped[str] = mapped_column(String(20), nullable=False)
    payee_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    rule_version: Mapped[int] = mapped_column(Integer, nullable=False)
    gross_fen: Mapped[int] = mapped_column(BigInteger, nullable=False)
    points: Mapped[int] = mapped_column(BigInteger, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    status_reason: Mapped[str] = mapped_column(String(40), nullable=False)
    calc_trace: Mapped[dict] = mapped_column(JSONB, nullable=False)
    calc_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)

    # idempotency: at most one reward per conversion
    __table_args__ = (
        Index("uq_reward_items_conversion", "conversion_id", unique=True),
    )