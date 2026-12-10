"""E2E demo: migrate app tables into reward_schema, insert fictional data, call the
HTTP API twice for one conversion and print the resulting rows. The script
creates its own schema first and drops it again at the end.
"""

from __future__ import annotations

import json
import os
import sys
import uuid
from pathlib import Path
from datetime import datetime, timezone

import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from reward_engine import api
from reward_engine.db import Base, ConversionRow, ReferralReportRow, RewardRuleVersionRow


def main() -> int:
    url = os.environ["DATABASE_URL"]
    schema = os.environ.get("DEMO_SCHEMA", "clawhunt_2950_reward")
    admin = sa.create_engine(url, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(sa.text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))
        conn.execute(sa.text(f"CREATE SCHEMA {schema}"))
    engine = sa.create_engine(url, connect_args={"options": f"-csearch_path={schema}"})
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False)

    org, site = uuid.uuid4(), uuid.uuid4()
    session = factory()
    report = ReferralReportRow(
        id=uuid.uuid4(), org_id=org, site_id=site, report_no="RPT-DEMO-01",
        referrer_type="external_referrer", referrer_id=uuid.uuid4(),
        intended_product_code="PRD-ANNUAL", created_by="demo",
    )
    conv = ConversionRow(
        id=uuid.uuid4(), org_id=org, site_id=site, report_id=report.id, report=report,
        conversion_no="CNV-DEMO-01", paid_fen=2000000,
        converted_at=datetime(2026, 3, 15, 8, 0, tzinfo=timezone.utc),
        reward_entitlement="cash", created_by="demo",
    )
    version = RewardRuleVersionRow(
        id=uuid.uuid4(), org_id=org, site_id=site, version=1,
        config_json=json.loads(
            (Path(__file__).with_name("demo_rules.json")).read_text(encoding="utf-8")
        ),
        effective_from=datetime(2026, 1, 1, tzinfo=timezone.utc), created_by="demo",
    )
    session.add_all([report, conv, version])
    session.commit()
    session.close()

    api.app.dependency_overrides[api.get_session] = _session(factory)
    client = TestClient(api.app)
    body = {"conversion_id": str(conv.id), "rule_version": 1}
    first = client.post("/api/v1/rewards/calculate", json=body)
    second = client.post("/api/v1/rewards/calculate", json=body)
    check = factory()
    rows = check.execute(sa.text(f"SELECT count(*) FROM {schema}.reward_items")).scalar()
    check.close()
    print(json.dumps({
        "first_status": first.status_code,
        "first_created": first.json().get("created"),
        "second_status": second.status_code,
        "second_created": second.json().get("created"),
        "same_reward_item_id": first.json().get("reward_item_id") == second.json().get("reward_item_id"),
        "gross_fen": first.json().get("gross_fen"),
        "points": first.json().get("points"),
        "status": first.json().get("status"),
        "reward_items_rows": rows,
        "trace_steps": [s["step"] for s in first.json().get("calc_trace", {}).get("steps", [])],
    }, ensure_ascii=False, indent=2))

    with admin.connect() as conn:
        conn.execute(sa.text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))
    engine.dispose()
    admin.dispose()
    return 0


def _session(factory):
    def dependency():
        session = factory()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    return dependency


if __name__ == "__main__":
    sys.exit(main())
