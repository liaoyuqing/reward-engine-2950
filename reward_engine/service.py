"""Persistence layer: idempotent reward_items upsert with row lock."""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .calculator import calendar_year, compute_reward
from .db import ConversionRow, ReferralReportRow, RewardItemRow, RewardRuleVersionRow
from .models import Conversion, PayeeProfile, RewardComputation
from .rules import rule_version_from_config
from .statuses import FROZEN_STATUSES, RewardStatus


def fingerprint_of(computation: RewardComputation) -> str:
    payload = json.dumps(computation.fingerprint, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _conversion_of(row: ConversionRow) -> Conversion:
    return Conversion(
        conversion_id=str(row.id),
        report_id=str(row.report_id),
        payee_type=row.report.referrer_type,
        payee_id=str(row.report.referrer_id),
        product_code=row.report.intended_product_code,
        paid_fen=row.paid_fen,
        converted_at=row.converted_at,
        reward_entitlement=row.reward_entitlement,
    )


@dataclass(slots=True)
class RewardResult:
    row_id: uuid.UUID
    created: bool
    computation: RewardComputation
    status: str


def annual_ordinal(session: Session, conversion: ConversionRow) -> int:
    """1-based count of this report conversions in the conversion calendar year.

    Ordering uses the immutable conversion id (uuids are time-ordered) so the
    ordinal does not depend on insertion order or on the row being processed.
    """
    year = calendar_year(conversion.converted_at)
    lower = datetime(year, 1, 1, tzinfo=timezone.utc)
    upper = datetime(year + 1, 1, 1, tzinfo=timezone.utc)
    count = session.scalar(
        select(func.count())
        .select_from(ConversionRow)
        .where(
            ConversionRow.report_id == conversion.report_id,
            ConversionRow.deleted_at.is_(None),
            ConversionRow.converted_at >= lower,
            ConversionRow.converted_at < upper,
            ConversionRow.id <= conversion.id,
        )
    )
    return int(count or 0)


def _verified(payee_type: str, report: ReferralReportRow) -> bool:
    if payee_type != "external_referrer":
        return True
    return report.external_verified_at is not None


def calculate_for_conversion(
    session: Session,
    conversion_id: uuid.UUID,
    rule_version_no: int,
    *,
    actor: str = "reward-engine",
) -> RewardResult:
    """Recalculate one conversion and upsert exactly one reward_items row.

    Idempotency is carried by the unique index on
    ``reward_items.conversion_id``: a second call finds the row, refreshes it
    while its status is still mutable (pending / on_hold), and returns
    ``created=False``; settled or reversed rewards are returned untouched.
    """
    conversion = session.get(ConversionRow, conversion_id)
    if conversion is None:
        raise LookupError(f"conversion {conversion_id} not found")
    version_row = session.scalar(
        select(RewardRuleVersionRow).where(
            RewardRuleVersionRow.version == rule_version_no,
            RewardRuleVersionRow.deleted_at.is_(None),
        )
    )
    if version_row is None:
        raise LookupError(f"rule version {rule_version_no} not found")
    rule_version = rule_version_from_config(version_row.version, version_row.config_json)

    report = conversion.report
    conv = _conversion_of(conversion)
    payee = PayeeProfile(
        payee_type=conv.payee_type,
        payee_id=conv.payee_id,
        external_verified=_verified(conv.payee_type, report),
    )
    computation = compute_reward(
        conv, rule_version, payee=payee, annual_ordinal=annual_ordinal(session, conversion)
    )

    existing = session.scalar(
        select(RewardItemRow).where(RewardItemRow.conversion_id == conversion_id).with_for_update()
    )
    fp = fingerprint_of(computation)
    if existing is not None:
        if str(existing.status) in FROZEN_STATUSES:
            return RewardResult(existing.id, False, computation, str(existing.status))
        existing.calc_trace = computation.calc_trace
        existing.calc_fingerprint = fp
        existing.gross_fen = computation.gross_fen
        existing.points = computation.points
        existing.status = str(computation.status)
        existing.status_reason = computation.calc_trace["steps"][-1]["result"]["status_reason"]
        existing.rule_version = computation.rule_version
        existing.updated_by = actor
        session.flush()
        return RewardResult(existing.id, False, computation, str(existing.status))

    row = RewardItemRow(
        conversion_id=conversion_id,
        report_id=conversion.report_id,
        payee_type=computation.payee_type,
        payee_id=uuid.UUID(computation.payee_id),
        rule_version=computation.rule_version,
        gross_fen=computation.gross_fen,
        points=computation.points,
        status=str(computation.status),
        status_reason=computation.calc_trace["steps"][-1]["result"]["status_reason"],
        calc_trace=computation.calc_trace,
        calc_fingerprint=fp,
        org_id=conversion.org_id,
        site_id=conversion.site_id,
        created_by=actor,
    )
    session.add(row)
    try:
        session.flush()
    except IntegrityError:
        # Concurrent insert lost the race on uq_reward_items_conversion: reuse that row.
        session.rollback()
        again = session.scalar(
            select(RewardItemRow).where(RewardItemRow.conversion_id == conversion_id)
        )
        assert again is not None
        return RewardResult(again.id, False, computation, str(again.status))
    return RewardResult(row.id, True, computation, str(row.status))


def recalc_all(
    session: Session, rule_version_no: int, *, actor: str = "reward-engine"
) -> list[RewardResult]:
    """Recalculate every conversion, in id order, so the annual ladder is stable."""
    ids = session.scalars(
        select(ConversionRow.id)
        .where(ConversionRow.deleted_at.is_(None))
        .order_by(ConversionRow.id)
    ).all()
    return [calculate_for_conversion(session, cid, rule_version_no, actor=actor) for cid in ids]


def settled_count(session: Session, status: str = str(RewardStatus.SETTLED)) -> int:
    return int(session.scalar(select(func.count()).select_from(RewardItemRow).where(RewardItemRow.status == status)) or 0)