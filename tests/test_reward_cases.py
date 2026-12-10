"""20 hand-computed table-driven cases (all values fictional).

Each case pins product, paid_fen, annual ordinal and expected result. The
``why`` column writes out the arithmetic (including every floor) so a reviewer
can re-derive each number with a calculator. ``payout(...)`` is the literal
expectation text parsed back by ``_parse``; gross and points default to 0.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pytest

from conftest import BASE_RULES, make_conversion
from reward_engine.calculator import compute_reward
from reward_engine.models import PayeeProfile


@dataclass(frozen=True)
class Case:
    case_id: int
    category: str
    conv: dict = field(default_factory=dict)
    expected: str = ""
    why: str = ""


def payout(**values) -> str:
    return " ".join(f"{k}={v}" for k, v in values.items())


CASES: list[Case] = [
    Case(1, "threshold", dict(product_code='PRD-ROOM', paid_fen=499999),
         payout(gross=0, points=0, reason='BELOW_MIN_PAID'),
         "one fen below the 500000 threshold is zero with reason BELOW_MIN_PAID"),
    Case(2, "threshold", dict(product_code='PRD-ROOM', paid_fen=500000),
         payout(gross=30000, reason='OK', status='on_hold'),
         "exactly at the threshold pays the fixed amount; external referrer unverified -> on_hold"),
    Case(3, "fixed", dict(product_code='PRD-ROOM', paid_fen=800000),
         payout(gross=30000),
         "fixed item ignores how much was paid above the threshold"),
    Case(4, "fixed", dict(product_code='PRD-BOX', paid_fen=0),
         payout(gross=12345),
         "min_paid_fen=0 item with zero payment still pays the fixed amount (0 >= 0)"),
    Case(5, "percentage", dict(product_code='PRD-ANNUAL', paid_fen=2000000),
         payout(gross=50000),
         "2000000 * 250 // 10000 = 50000"),
    Case(6, "percentage", dict(product_code='PRD-ANNUAL', paid_fen=2000001),
         payout(gross=50000),
         "2000001 * 250 = 500000250, // 10000 = 50000 (floor)"),
    Case(7, "percentage", dict(product_code='PRD-SUITE', paid_fen=199999),
         payout(gross=15999),
         "199999 * 800 = 159999200, // 10000 = 15999 (floor to fen)"),
    Case(8, "percentage", dict(product_code='PRD-SUITE', paid_fen=99999),
         payout(gross=0, reason='BELOW_MIN_PAID'),
         "below the 100000 threshold, zero regardless of the rate"),
    Case(9, "percentage", dict(product_code='PRD-SUITE', paid_fen=100000),
         payout(gross=8000),
         "100000 * 800 // 10000 = 8000 exactly at the threshold"),
    Case(10, "tier", dict(product_code='PRD-ANNUAL', paid_fen=2000000, ordinal=5),
         payout(gross=50000),
         "5th conversion of the year: tier 1 (x1.00) -> 50000"),
    Case(11, "tier", dict(product_code='PRD-ANNUAL', paid_fen=2000000, ordinal=6),
         payout(gross=60000),
         "6th conversion: tier 2 (x1.20) -> 50000 * 12000 // 10000 = 60000"),
    Case(12, "tier", dict(product_code='PRD-SUITE', paid_fen=200000, ordinal=6),
         payout(gross=19200),
         "base 200000*800//10000 = 16000; tier 2 -> 16000*12000//10000 = 19200"),
    Case(13, "tier", dict(product_code='PRD-SUITE', paid_fen=123456, ordinal=6),
         payout(gross=11851),
         "base 123456*800//10000 = 9876; 9876*12000 = 118512000, // 10000 = 11851 (floor after the ladder)"),
    Case(14, "tier", dict(product_code='PRD-ROOM', paid_fen=600000, ordinal=11),
         payout(gross=45000),
         "fixed 30000 also goes through the ladder: 30000*15000//10000 = 45000"),
    Case(15, "cap", dict(product_code='PRD-ROOM', paid_fen=1000000, ordinal=11),
         payout(gross=45000),
         "30000 * 1.5 = 45000 stays below the 50000 cap"),
    Case(16, "cap", dict(product_code='PRD-ROOM', paid_fen=1000000, ordinal=11, entitlement='points'),
         payout(gross=0, points=11250),
         "cap first: 45000 (not 60000) * 2500 // 10000 = 11250 points; an uncapped 60000 would give 15000"),
    Case(17, "points", dict(product_code='PRD-ANNUAL', paid_fen=3600000, entitlement='points'),
         payout(gross=0, points=22500),
         "3600000*250//10000 = 90000 cash -> 90000*2500//10000 = 22500 points, cash 0"),
    Case(18, "points", dict(product_code='PRD-SUITE', paid_fen=123456, ordinal=6, entitlement='points'),
         payout(gross=0, points=2962),
         "tiered 11851 -> 11851*2500 = 29627500, // 10000 = 2962 points (floor)"),
    Case(19, "points", dict(product_code='PRD-SUITE', paid_fen=50000, entitlement='points'),
         payout(gross=0, points=0, reason='BELOW_MIN_PAID'),
         "below the threshold nothing converts to points either"),
    Case(20, "cap", dict(product_code='PRD-SUITE', paid_fen=2000000, ordinal=11),
         payout(gross=100000),
         "base 160000, x1.5 = 240000, capped at 100000"),
]


def _parse(expr: str) -> dict:
    out: dict = {"gross": 0, "points": 0}
    for part in expr.split():
        key, _sep, raw = part.partition("=")
        out[key] = int(raw) if raw.isdigit() else raw.strip("'")
    return out


def _run(case: Case):
    params = {k: v for k, v in case.conv.items() if k != "ordinal"}
    conv = make_conversion(payee_type="external_referrer", **params)
    payee = PayeeProfile(payee_type=conv.payee_type, payee_id=conv.payee_id)
    return compute_reward(conv, BASE_RULES, payee=payee, annual_ordinal=case.conv.get("ordinal", 1))


@pytest.mark.parametrize("case", CASES, ids=[f"{c.case_id}-{c.category}" for c in CASES])
def test_hand_computed_case(case: Case):
    expected = _parse(case.expected)
    got = _run(case)
    assert got.gross_fen == expected["gross"], case.why
    assert got.points == expected["points"], case.why
    assert got.calc_trace["reason"] == expected.get("reason", "OK"), case.why
    if "status" in expected:
        assert got.status == expected["status"], case.why


def test_table_has_twenty_cases():
    assert len(CASES) == 20


def test_categories_cover_all_six():
    covered = {c.category for c in CASES}
    assert covered == {"threshold", "fixed", "percentage", "tier", "cap", "points"}