"""AC-3: recalculating one conversion keeps exactly one reward_items row."""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timezone

import pytest
from sqlalchemy import func, select

from reward_engine.db import ConversionRow, ReferralReportRow, RewardItemRow, RewardRuleVersionRow
from reward_engine.service import calculate_for_conversion, fingerprint_of


CONFIG = {
    "items": [
        {"product_code": "PRD-ROOM", "rule_type": "fixed", "min_paid_fen": 500000, "amount_fen": 30000, "cap_fen": 50000},
        {"product_code": "PRD-ANNUAL", "rule_type": "percentage", "min_paid_fen": 0, "rate_bp": 250, "cap_fen": 0},
    ],
    "tiers": [{"min_count": 1, "multiplier_bp": 10000}, {"min_count": 6, "multiplier_bp": 12000}],
    "points_per_fen": 2500,
}


def _seed(session, *, referrer_type="member_referrer", verified=True, paid_fen=2000000):
    org, site = uuid.uuid4(), uuid.uuid4()
    report = ReferralReportRow(
        id=uuid.uuid4(),
        org_id=org,
        site_id=site,
        report_no="RPT-" + uuid.uuid4().hex[:8],
        referrer_type=referrer_type,
        referrer_id=uuid.uuid4(),
        external_verified_at=datetime(2026, 1, 2, tzinfo=timezone.utc) if verified else None,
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
        paid_fen=paid_fen,
        converted_at=datetime(2026, 3, 15, 8, 0, tzinfo=timezone.utc),
        reward_entitlement="cash",
        created_by="seed",
    )
    version = RewardRuleVersionRow(
        id=uuid.uuid4(),
        org_id=org,
        site_id=site,
        version=1,
        config_json=CONFIG,
        effective_from=datetime(2026, 1, 1, tzinfo=timezone.utc),
        created_by="seed",
    )
    session.add_all([report, conv, version])
    session.commit()
    return conv.id


def _rows(session, conversion_id):
    return session.scalars(
        select(RewardItemRow).where(RewardItemRow.conversion_id == conversion_id)
    ).all()


def test_two_calculations_create_one_row(pg_session):
    cid = _seed(pg_session)
    first = calculate_for_conversion(pg_session, cid, 1)
    pg_session.commit()
    second = calculate_for_conversion(pg_session, cid, 1)
    pg_session.commit()
    rows = _rows(pg_session, cid)
    assert first.created is True and second.created is False
    assert len(rows) == 1
    assert first.row_id == second.row_id == rows[0].id
    assert rows[0].gross_fen == 50000


def test_five_calculations_still_one_row_with_identical_trace(pg_session):
    cid = _seed(pg_session)
    traces = []
    for _ in range(5):
        result = calculate_for_conversion(pg_session, cid, 1)
        pg_session.commit()
        traces.append(json.dumps(result.computation.calc_trace, sort_keys=True))
    assert len(set(traces)) == 1
    total = pg_session.scalar(select(func.count()).select_from(RewardItemRow))
    assert total == 1


def test_recalculation_keeps_settled_status(pg_session):
    cid = _seed(pg_session)
    calculate_for_conversion(pg_session, cid, 1)
    pg_session.commit()
    row = _rows(pg_session, cid)[0]
    row.status = "settled"
    pg_session.commit()
    again = calculate_for_conversion(pg_session, cid, 1)
    pg_session.commit()
    assert again.status == "settled"
    assert _rows(pg_session, cid)[0].status == "settled"


def test_fingerprint_is_stable_and_detects_change(pg_session):
    cid = _seed(pg_session)
    first = calculate_for_conversion(pg_session, cid, 1)
    pg_session.commit()
    conv = pg_session.get(ConversionRow, cid)
    conv.paid_fen = 4000000
    pg_session.commit()
    changed = calculate_for_conversion(pg_session, cid, 1)
    pg_session.commit()
    assert fingerprint_of(first.computation) != fingerprint_of(changed.computation)
    rows = _rows(pg_session, cid)
    assert len(rows) == 1 and rows[0].gross_fen == 100000


def test_unique_index_exists(pg_session):
    from sqlalchemy import text

    name = pg_session.scalar(
        text("SELECT indexname FROM pg_indexes WHERE tablename = 'reward_items' AND indexname = 'uq_reward_items_conversion'")
    )
    assert name == "uq_reward_items_conversion"


def test_missing_conversion_raises(pg_session):
    with pytest.raises(LookupError):
        calculate_for_conversion(pg_session, uuid.uuid4(), 1)