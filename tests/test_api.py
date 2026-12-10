"""API smoke test on PostgreSQL (FastAPI TestClient, schema-scoped engine)."""

from __future__ import annotations

import functools
import uuid
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker


@pytest.fixture()
def client(pg_schema):
    engine, _schema = pg_schema
    from reward_engine import api

    factory = sessionmaker(engine, expire_on_commit=False)

    api.app.dependency_overrides[api.get_session] = functools.partial(_session_generator, factory)
    with TestClient(api.app) as test_client:
        yield test_client, sessionmaker(engine, expire_on_commit=False)
    api.app.dependency_overrides.clear()


def _session_generator(factory):
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def test_calculate_twice_returns_one_reward(client):
    test_client, factory = client
    from reward_engine.db import ConversionRow, ReferralReportRow, RewardRuleVersionRow

    session = factory()
    org, site = uuid.uuid4(), uuid.uuid4()
    report = ReferralReportRow(
        id=uuid.uuid4(), org_id=org, site_id=site, report_no="RPT-API",
        referrer_type="member_referrer", referrer_id=uuid.uuid4(),
        intended_product_code="PRD-ANNUAL", created_by="seed",
    )
    conv = ConversionRow(
        id=uuid.uuid4(), org_id=org, site_id=site, report_id=report.id, report=report,
        conversion_no="CNV-API", paid_fen=2000000,
        converted_at=datetime(2026, 3, 3, tzinfo=timezone.utc), reward_entitlement="cash",
        created_by="seed",
    )
    session.add_all([
        report,
        conv,
        RewardRuleVersionRow(
            id=uuid.uuid4(), org_id=org, site_id=site, version=7,
            config_json={
                "items": [{"product_code": "PRD-ANNUAL", "rule_type": "percentage", "min_paid_fen": 0, "rate_bp": 250, "cap_fen": 0}],
                "tiers": [],
                "points_per_fen": 2500,
            },
            effective_from=datetime(2026, 1, 1, tzinfo=timezone.utc), created_by="seed",
        ),
    ])
    session.commit()
    payee, cid = str(report.referrer_id), str(conv.id)
    session.close()

    body = {"conversion_id": cid, "rule_version": 7}
    first = test_client.post("/api/v1/rewards/calculate", json=body)
    second = test_client.post("/api/v1/rewards/calculate", json=body)
    assert first.status_code == second.status_code == 200
    assert first.json()["created"] is True and second.json()["created"] is False
    assert first.json()["reward_item_id"] == second.json()["reward_item_id"]
    assert first.json()["gross_fen"] == 50000 and first.json()["status"] == "pending"
    got = test_client.get(f"/api/v1/conversions/{cid}/reward")
    assert got.json()["payee_type"] == "member_referrer" and got.json()["payee_id"] == payee
    listing = [row for row in test_client.get("/api/v1/rewards").json() if row["conversion_id"] == cid]
    assert len(listing) == 1


def test_unknown_conversion_404(client):
    test_client, _factory = client
    resp = test_client.post("/api/v1/rewards/calculate", json={"conversion_id": str(uuid.uuid4()), "rule_version": 1})
    assert resp.status_code == 404