"""Unit tests for the pure calculation: ordering, determinism, trace shape."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

import pytest

from conftest import BASE_RULES, make_conversion
from reward_engine.calculator import RuleConfigError, compute_batch, compute_reward
from reward_engine.models import PayeeProfile, Tier


def _trace_steps(result) -> list[str]:
    return [step["step"] for step in result.calc_trace["steps"]]


def test_steps_follow_documented_order():
    conv = make_conversion(paid_fen=2000000)
    result = compute_reward(conv, BASE_RULES, annual_ordinal=6)
    assert _trace_steps(result) == [
        "select_rule",
        "min_paid_gate",
        "base_amount",
        "annual_tier",
        "cap",
        "status",
    ]


def test_below_min_paid_stops_after_gate():
    conv = make_conversion(product_code="PRD-ROOM", paid_fen=100)
    result = compute_reward(conv, BASE_RULES)
    assert _trace_steps(result) == ["select_rule", "min_paid_gate", "status"]
    assert result.gross_fen == 0 and result.points == 0


def test_same_conversion_same_result_and_same_trace_bytes():
    conv = make_conversion(paid_fen=1234567, when=datetime(2026, 7, 1, tzinfo=timezone.utc))
    first = compute_reward(conv, BASE_RULES, annual_ordinal=3)
    second = compute_reward(conv, BASE_RULES, annual_ordinal=3)
    import json

    assert first.fingerprint == second.fingerprint
    assert json.dumps(first.calc_trace, sort_keys=True) == json.dumps(second.calc_trace, sort_keys=True)


def test_no_cap_item_has_zero_cap():
    conv = make_conversion(product_code="PRD-ANNUAL", paid_fen=100000000)
    result = compute_reward(conv, BASE_RULES)
    assert result.gross_fen == 2500000


def test_tier_is_applied_to_fixed_items_too():
    rules = BASE_RULES
    conv = make_conversion(product_code="PRD-ROOM", paid_fen=600000)
    tier1 = compute_reward(conv, rules, annual_ordinal=1)
    tier3 = compute_reward(conv, rules, annual_ordinal=11)
    assert (tier1.gross_fen, tier3.gross_fen) == (30000, 45000)


def test_multiplier_below_10000_also_floors():
    rules = BASE_RULES.__class__(
        version=99,
        items=BASE_RULES.items,
        tiers=(Tier(min_count=1, multiplier_bp=9999),),
        points_per_fen=2500,
    )
    conv = make_conversion(product_code="PRD-ANNUAL", paid_fen=2000001)
    # raw 50000.025 * 0.9999 = 49995.025 -> floor 49995 (one floor per division)
    assert compute_reward(conv, rules).gross_fen == 49995


def test_points_never_apply_without_payout():
    conv = make_conversion(product_code="PRD-SUITE", paid_fen=1000, entitlement="points")
    result = compute_reward(conv, BASE_RULES)
    assert result.points == 0 and result.gross_fen == 0


def test_member_referrer_verified_status_pending():
    conv = make_conversion(payee_type="member_referrer")
    payee = PayeeProfile(payee_type="member_referrer", payee_id=conv.payee_id)
    assert compute_reward(conv, BASE_RULES, payee=payee).status == "pending"


def test_external_unverified_is_on_hold_even_on_verified_profile_mismatch():
    conv = make_conversion(payee_type="external_referrer")
    payee = PayeeProfile(payee_type="external_referrer", payee_id=conv.payee_id, external_verified=False)
    assert compute_reward(conv, BASE_RULES, payee=payee).status == "on_hold"


def test_unknown_product_raises_rule_config_error():
    conv = make_conversion(product_code="PRD-MISSING")
    with pytest.raises(RuleConfigError):
        compute_reward(conv, BASE_RULES)


def test_batch_order_independent():
    report = str(uuid.uuid4())
    convs = [
        make_conversion(report_id=report, paid_fen=1000000, conversion_id=str(uuid.uuid4()))
        for _ in range(7)
    ]
    forward = compute_batch(convs, BASE_RULES)
    backward = compute_batch(list(reversed(convs)), BASE_RULES)
    assert [(r.conversion_id, r.gross_fen) for r in forward] == [
        (r.conversion_id, r.gross_fen) for r in backward
    ]


def test_ordinal_must_be_positive():
    conv = make_conversion()
    with pytest.raises(ValueError):
        compute_reward(conv, BASE_RULES, annual_ordinal=0)