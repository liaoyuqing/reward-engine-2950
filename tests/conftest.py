"""Test fixtures. PostgreSQL is optional: without TEST_DATABASE_URL the DB tests
skip; with it they run inside an isolated schema that is dropped afterwards."""

from __future__ import annotations

import os
import uuid
from datetime import datetime, timezone

import pytest

from reward_engine.models import Conversion, PayeeProfile, RuleItem, RuleVersion, Tier


BASE_RULES = RuleVersion(
    version=1,
    items=(
        RuleItem(product_code="PRD-ROOM", rule_type="fixed", min_paid_fen=500000, amount_fen=30000, cap_fen=50000),
        RuleItem(product_code="PRD-ANNUAL", rule_type="percentage", min_paid_fen=0, rate_bp=250, cap_fen=0),
        RuleItem(product_code="PRD-SUITE", rule_type="percentage", min_paid_fen=100000, rate_bp=800, cap_fen=100000),
        RuleItem(product_code="PRD-BOX", rule_type="fixed", min_paid_fen=0, amount_fen=12345, cap_fen=0),
    ),
    tiers=(
        Tier(min_count=1, multiplier_bp=10000),
        Tier(min_count=6, multiplier_bp=12000),
        Tier(min_count=11, multiplier_bp=15000),
    ),
    points_per_fen=2500,
)


def make_conversion(
    *,
    product_code: str = "PRD-ANNUAL",
    paid_fen: int = 2000000,
    payee_type: str = "member_referrer",
    conversion_id: str | None = None,
    report_id: str | None = None,
    when: datetime | None = None,
    entitlement: str = "cash",
) -> Conversion:
    cid = conversion_id or str(uuid.uuid4())
    rid = report_id or str(uuid.uuid4())
    return Conversion(
        conversion_id=cid,
        report_id=rid,
        payee_type=payee_type,  # type: ignore[arg-type]
        payee_id=str(uuid.uuid4()),
        product_code=product_code,
        paid_fen=paid_fen,
        converted_at=when or datetime(2026, 4, 1, 9, 0, tzinfo=timezone.utc),
        reward_entitlement=entitlement,  # type: ignore[arg-type]
    )


@pytest.fixture(scope="session")
def pg_schema():
    """Create reward_test_<hex> in the server given by TEST_DATABASE_URL."""
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL not set; PostgreSQL tests skipped")
    from sqlalchemy import create_engine, text

    schema = "reward_test_" + uuid.uuid4().hex[:12]
    admin = create_engine(url, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f"CREATE SCHEMA {schema}"))
    scoped = url + ("&" if "?" in url else "?") + "options=" + "-csearch_path%3D" + schema
    engine = create_engine(scoped)
    from reward_engine.db import Base

    Base.metadata.create_all(engine)
    try:
        yield engine, schema
    finally:
        engine.dispose()
        with admin.connect() as conn:
            conn.execute(text(f"DROP SCHEMA {schema} CASCADE"))
        admin.dispose()


@pytest.fixture()
def pg_session(pg_schema):
    engine, _schema = pg_schema
    from sqlalchemy import delete
    from sqlalchemy.orm import sessionmaker

    from reward_engine.db import ConversionRow, ReferralReportRow, RewardItemRow, RewardRuleVersionRow

    factory = sessionmaker(engine, expire_on_commit=False)
    session = factory()
    for table in (RewardItemRow, ConversionRow, RewardRuleVersionRow, ReferralReportRow):
        session.execute(delete(table))
    session.commit()
    try:
        yield session
    finally:
        session.rollback()
        session.close()