"""Demo entrypoint: ``python -m reward_engine`` prints one traced reward."""

from __future__ import annotations

import json
from datetime import datetime, timezone

from .calculator import compute_reward
from .models import Conversion, PayeeProfile, RuleItem, RuleVersion, Tier


def demo() -> dict:
    version = RuleVersion(
        version=1,
        items=(
            RuleItem(product_code="P-ROOM", rule_type="fixed", min_paid_fen=500000, amount_fen=30000, cap_fen=50000),
            RuleItem(product_code="P-ANNUAL", rule_type="percentage", min_paid_fen=0, rate_bp=250, cap_fen=200000),
        ),
        tiers=(Tier(min_count=1, multiplier_bp=10000), Tier(min_count=6, multiplier_bp=12000)),
        points_per_fen=2500,
    )
    conversion = Conversion(
        conversion_id="00000000-0000-7000-8000-000000000001",
        report_id="00000000-0000-7000-8000-0000000000aa",
        payee_type="member_referrer",
        payee_id="00000000-0000-7000-8000-0000000000bb",
        product_code="P-ANNUAL",
        paid_fen=2000000,
        converted_at=datetime(2026, 3, 1, 10, 0, tzinfo=timezone.utc),
        reward_entitlement="points",
    )
    result = compute_reward(
        conversion,
        version,
        payee=PayeeProfile(payee_type="member_referrer", payee_id=conversion.payee_id),
        annual_ordinal=6,
    )
    return {
        "gross_fen": result.gross_fen,
        "points": result.points,
        "status": result.status,
        "calc_trace": result.calc_trace,
    }


if __name__ == "__main__":
    print(json.dumps(demo(), ensure_ascii=False, indent=2, default=str))