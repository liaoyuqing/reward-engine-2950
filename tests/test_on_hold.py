"""AC-4: an unverified external referrer keeps the reward on_hold."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import select

from reward_engine.db import ConversionRow, ReferralReportRow, RewardItemRow, RewardRuleVersionRow
from reward_engine.service import calculate_for_conversion

CONFIG = {
    "items": [{"product_code": "PRD-ANNUAL", "rule_type": "percentage", "min_paid_fen": 0, "rate_bp": 250, "cap_fen": 0}],
    "tiers": [{"min_count": 1, "multiplier_bp": 10000}],
    "points_per_fen": 2500,
}


def _seed(session, referrer_type: str, verified: bool):
    org, site = uuid.uuid4(), uuid.uuid4()
    report = ReferralReportRow(
        id=uuid.uuid4(),
        org_id=org,
        site_id=site,
        report_no="RPT-" + uuid.uuid4().hex[:8],
        referrer_type=referrer_type,
        referrer_id=uuid.uuid4(),
        external_verified_at=datetime(2026, 2, 1, tzinfo=timezone.utc) if verified else None,
        intended_product_code="PRD-ANNUAL",
        created_by="seed",
    )
    conv = ConversionRow(
        id=uuid.uuid4(),
        org_id=org,
        site_id=site,
        report_id=report.id,
        report=report,
        conversion_no="CNV-" + uuid.uuid4().hex[:8],
        paid_fen=2000000,
        converted_at=datetime(2026, 5, 1, tzinfo=timezone.utc),
        reward_entitlement="cash",
        created_by="seed",
    )
    version = RewardRuleVersionRow(
        id=uuid.uuid4(), org_id=org, site_id=site, version=1, config_json=CONFIG,
        effective_from=datetime(2026, 1, 1, tzinfo=timezone.utc), created_by="seed",
    )
    session.add_all([report, conv, version])
    session.commit()
    return conv.id


def test_unverified_external_referrer_is_on_hold(pg_session):
    cid = _seed(pg_session, "external_referrer", verified=False)
    result = calculate_for_conversion(pg_session, cid, 1)
    pg_session.commit()
    row = pg_session.scalar(select(RewardItemRow).where(RewardItemRow.conversion_id == cid))
    assert result.computation.status == "on_hold"
    assert row is not None and row.status == "on_hold"
    assert row.status_reason == "EXTERNAL_REFERRER_UNVERIFIED"
    assert row.gross_fen == 50000  # amount is known, payment is waiting


def test_verified_external_referrer_is_pending(pg_session):
    cid = _seed(pg_session, "external_referrer", verified=True)
    calculate_for_conversion(pg_session, cid, 1)
    pg_session.commit()
    row = pg_session.scalar(select(RewardItemRow).where(RewardItemRow.conversion_id == cid))
    assert row.status == "pending"


def test_member_referrer_never_needs_verification(pg_session):
    cid = _seed(pg_session, "member_referrer", verified=False)
    calculate_for_conversion(pg_session, cid, 1)
    pg_session.commit()
    row = pg_session.scalar(select(RewardItemRow).where(RewardItemRow.conversion_id == cid))
    assert row.status == "pending"


def test_verification_later_flips_on_hold_to_pending(pg_session):
    cid = _seed(pg_session, "external_referrer", verified=False)
    calculate_for_conversion(pg_session, cid, 1)
    pg_session.commit()
    conv = pg_session.get(ConversionRow, cid)
    conv.report.external_verified_at = datetime(2026, 6, 1, tzinfo=timezone.utc)
    pg_session.commit()
    again = calculate_for_conversion(pg_session, cid, 1)
    pg_session.commit()
    assert again.status == "pending"