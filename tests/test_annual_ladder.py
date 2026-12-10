"""Annual ladder on PostgreSQL: count comes from the DB, per report and per year."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import select

from reward_engine.db import ConversionRow, ReferralReportRow, RewardItemRow, RewardRuleVersionRow
from reward_engine.service import calculate_for_conversion, recalc_all


CONFIG = {
    "items": [{"product_code": "PRD-ANNUAL", "rule_type": "percentage", "min_paid_fen": 0, "rate_bp": 250, "cap_fen": 0}],
    "tiers": [
        {"min_count": 1, "multiplier_bp": 10000},
        {"min_count": 3, "multiplier_bp": 12000},
    ],
    "points_per_fen": 2500,
}


def _report(session, org, site):
    report = ReferralReportRow(
        id=uuid.uuid4(),
        org_id=org,
        site_id=site,
        report_no="RPT-" + uuid.uuid4().hex[:8],
        referrer_type="member_referrer",
        referrer_id=uuid.uuid4(),
        intended_product_code="PRD-ANNUAL",
        created_by="seed",
    )
    session.add(report)
    return report


def _conversion(session, report, when):
    conv = ConversionRow(
        id=uuid.uuid4(),
        org_id=report.org_id,
        site_id=report.site_id,
        report_id=report.id,
        report=report,
        conversion_no="CNV-" + uuid.uuid4().hex[:8],
        paid_fen=2000000,
        converted_at=when,
        reward_entitlement="cash",
        created_by="seed",
    )
    session.add(conv)
    return conv


def _version(session):
    row = RewardRuleVersionRow(
        id=uuid.uuid4(), org_id=uuid.uuid4(), site_id=uuid.uuid4(), version=1, config_json=CONFIG,
        effective_from=datetime(2026, 1, 1, tzinfo=timezone.utc), created_by="seed",
    )
    session.add(row)
    session.commit()


def test_ladder_by_report_within_calendar_year(pg_session):
    _version(pg_session)
    org, site = uuid.uuid4(), uuid.uuid4()
    report = _report(pg_session, org, site)
    other = _report(pg_session, org, site)
    times = [datetime(2026, month, 10, tzinfo=timezone.utc) for month in (1, 2, 3, 4)]
    convs = [_conversion(pg_session, report, t) for t in times]
    foreign = _conversion(pg_session, other, datetime(2026, 5, 1, tzinfo=timezone.utc))
    next_year = _conversion(pg_session, report, datetime(2027, 1, 5, tzinfo=timezone.utc))
    pg_session.commit()

    recalc_all(pg_session, 1)
    pg_session.commit()

    gross = {
        row.conversion_id: row.gross_fen
        for row in pg_session.scalars(select(RewardItemRow))
    }
    ordered = sorted(convs, key=lambda c: c.id)
    assert [gross[c.id] for c in ordered] == [50000, 50000, 60000, 60000]
    assert gross[foreign.id] == 50000  # another report starts its own count
    assert gross[next_year.id] == 50000  # new calendar year restarts the ladder


def test_single_conversion_calculation_reaches_tier_by_ordinal(pg_session):
    _version(pg_session)
    org, site = uuid.uuid4(), uuid.uuid4()
    report = _report(pg_session, org, site)
    convs = sorted(
        [_conversion(pg_session, report, datetime(2026, 2, day, tzinfo=timezone.utc)) for day in (1, 2, 3)],
        key=lambda c: c.id,
    )
    pg_session.commit()
    last = convs[-1]
    result = calculate_for_conversion(pg_session, last.id, 1)
    pg_session.commit()
    assert result.computation.calc_trace["steps"][3]["inputs"]["annual_conversion_count"] == 3
    assert result.computation.gross_fen == 60000