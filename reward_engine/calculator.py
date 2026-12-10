"""Pure, deterministic reward calculation - integer arithmetic only."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Iterable, Sequence

from .models import Conversion, PayeeProfile, RewardComputation, RuleItem, RuleVersion


class RuleConfigError(ValueError):
    """The versioned rule set cannot answer this conversion."""


def _pick_item(rule_version: RuleVersion, product_code: str) -> RuleItem:
    for item in rule_version.items:
        if item.product_code == product_code:
            return item
    raise RuleConfigError(f"no rule item for product_code={product_code!r} in rule_version={rule_version.version}")


def calendar_year(converted_at: datetime) -> int:
    """Calendar year of the conversion time, taken in the site local timezone."""
    if converted_at.tzinfo is None:
        return converted_at.year
    return converted_at.astimezone(timezone.utc).astimezone().year


def annual_tier(
    *,
    converted_at: datetime,
    ordinal: int,
    rule_version: RuleVersion,
) -> tuple[int, int, int]:
    """Return (tier_index, multiplier_bp, matched_min_count)."""
    multiplier = 10000
    tier_index = -1
    matched = 0
    tiers = sorted(rule_version.tiers, key=lambda t: t.min_count)
    for index, tier in enumerate(tiers):
        if tier.min_count <= ordinal:
            tier_index = index
            multiplier = tier.multiplier_bp
            matched = tier.min_count
    return tier_index, multiplier, matched


def compute_reward(
    conversion: Conversion,
    rule_version: RuleVersion,
    *,
    payee: PayeeProfile | None = None,
    annual_ordinal: int = 1,
) -> RewardComputation:
    """Compute one reward; ``annual_ordinal`` is the 1-based count of this
    report in the same calendar year (the annual ladder position)."""

    year = calendar_year(conversion.converted_at)
    if annual_ordinal < 1:
        raise ValueError("annual_ordinal must be >= 1")
    paid = conversion.paid_fen
    if paid < 0:
        raise ValueError("paid_fen must be >= 0")

    item = _pick_item(rule_version, conversion.product_code)
    steps: list[dict] = []

    steps.append({
        "step": "select_rule",
        "inputs": {"product_code": conversion.product_code, "rule_version": rule_version.version},
        "formula": "rule item of the intended product",
        "result": {
            "rule_type": item.rule_type,
            "min_paid_fen": item.min_paid_fen,
            "amount_fen": item.amount_fen,
            "rate_bp": item.rate_bp,
            "cap_fen": item.cap_fen,
        },
    })

    gross = 0
    reason = "OK"
    if paid < item.min_paid_fen:
        reason = "BELOW_MIN_PAID"
        steps.append({
            "step": "min_paid_gate",
            "inputs": {"paid_fen": paid, "min_paid_fen": item.min_paid_fen},
            "formula": "paid_fen < min_paid_fen -> reward = 0",
            "result": {"passed": False, "gross_fen": 0, "reason": "BELOW_MIN_PAID"},
        })
    else:
        steps.append({
            "step": "min_paid_gate",
            "inputs": {"paid_fen": paid, "min_paid_fen": item.min_paid_fen},
            "formula": "paid_fen >= min_paid_fen -> continue",
            "result": {"passed": True},
        })
        if item.rule_type == "fixed":
            base = item.amount_fen
            steps.append({
                "step": "base_amount",
                "inputs": {"rule_type": "fixed", "amount_fen": item.amount_fen},
                "formula": "base = amount_fen",
                "result": {"base_fen": base},
            })
        else:
            product = paid * item.rate_bp
            base = product // 10000
            steps.append({
                "step": "base_amount",
                "inputs": {"rule_type": "percentage", "paid_fen": paid, "rate_bp": item.rate_bp},
                "formula": "base = (paid_fen * rate_bp) // 10000",
                "result": {"base_fen": base,
                           "exact_numerator": product,
                           "remainder": product - base * 10000},
            })

        tier_index, multiplier, matched = annual_tier(
            converted_at=conversion.converted_at, ordinal=annual_ordinal, rule_version=rule_version
        )
        staged = (base * multiplier) // 10000
        steps.append({
            "step": "annual_tier",
            "inputs": {"year": year, "annual_conversion_count": annual_ordinal,
                       "tier_min_count": matched, "multiplier_bp": multiplier,
                       "tier_index": tier_index},
            "formula": "staged = (base * multiplier_bp) // 10000",
            "result": {"stage_fen": staged},
        })

        if item.cap_fen > 0:
            gross = min(staged, item.cap_fen)
            steps.append({
                "step": "cap",
                "inputs": {"stage_fen": staged, "cap_fen": item.cap_fen},
                "formula": "gross = min(stage_fen, cap_fen)",
                "result": {"gross_fen": gross, "capped": staged > item.cap_fen},
            })
        else:
            gross = staged
            steps.append({
                "step": "cap",
                "inputs": {"stage_fen": staged, "cap_fen": 0},
                "formula": "no cap -> gross = stage_fen",
                "result": {"gross_fen": gross, "capped": False},
            })

    points = 0
    if gross > 0 and conversion.reward_entitlement == "points":
        points = (gross * rule_version.points_per_fen) // 10000
        steps.append({
            "step": "points",
            "inputs": {"gross_fen": gross, "points_per_fen": rule_version.points_per_fen},
            "formula": "points = (gross_fen * points_per_fen) // 10000; gross_fen = 0",
            "result": {"points": points, "gross_fen_after": 0},
        })
        gross = 0
    elif conversion.reward_entitlement == "points":
        steps.append({
            "step": "points",
            "inputs": {"gross_fen": 0, "points_per_fen": rule_version.points_per_fen},
            "formula": "gross_fen == 0 -> nothing convertible to points",
            "result": {"points": 0, "gross_fen_after": 0},
        })

    needs_verification = conversion.payee_type == "external_referrer"
    verified = bool(payee.external_verified) if payee is not None else False
    if needs_verification and not verified:
        status = "on_hold"
        status_reason = "EXTERNAL_REFERRER_UNVERIFIED"
    else:
        status = "pending"
        status_reason = "NOT_YET_SETTLED"
    steps.append({
        "step": "status",
        "inputs": {"payee_type": conversion.payee_type, "external_verified": verified},
        "formula": "external_referrer without verification -> on_hold, else pending",
        "result": {"status": status, "status_reason": status_reason},
    })

    trace = {
        "rule_version": rule_version.version,
        "year": year,
        "payee": {"payee_type": conversion.payee_type, "payee_id": conversion.payee_id},
        "entitlement": conversion.reward_entitlement,
        "points_per_fen": rule_version.points_per_fen,
        "steps": steps,
        "gross_fen": gross,
        "points": points,
        "reason": reason,
    }

    return RewardComputation(
        payee_type=conversion.payee_type,
        payee_id=conversion.payee_id,
        report_id=conversion.report_id,
        conversion_id=conversion.conversion_id,
        rule_version=rule_version.version,
        gross_fen=gross,
        points=points,
        status=status,
        calc_trace=trace,
        idempotency_key=f"conversion:{conversion.conversion_id}",
    )


def compute_batch(
    conversions: Sequence[Conversion],
    rule_version: RuleVersion,
    *,
    payees: Iterable[PayeeProfile] = (),
    previous: Iterable[Conversion] = (),
) -> list[RewardComputation]:
    """Compute rewards for ``conversions`` in id order (input order is irrelevant)."""
    profiles = {(p.payee_type, p.payee_id): p for p in payees}
    seen: dict[tuple[str, int], int] = {}
    for conv in previous:
        key = (conv.report_id, calendar_year(conv.converted_at))
        seen[key] = seen.get(key, 0) + 1
    results: list[RewardComputation] = []
    for conv in sorted(conversions, key=lambda c: c.conversion_id):
        key = (conv.report_id, calendar_year(conv.converted_at))
        seen[key] = seen.get(key, 0) + 1
        results.append(
            compute_reward(
                conv,
                rule_version,
                payee=profiles.get((conv.payee_type, conv.payee_id)),
                annual_ordinal=seen[key],
            )
        )
    return results