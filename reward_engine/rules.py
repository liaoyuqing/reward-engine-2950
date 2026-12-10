"""Rule configuration helpers: version JSON <-> dataclasses (strict validation)."""

from __future__ import annotations

from typing import Any

from .models import RuleItem, RuleVersion, Tier


class RuleConfigError(ValueError):
    pass


def _int(value: Any, name: str, *, minimum: int = 0) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise RuleConfigError(f"{name} must be an integer, got {type(value).__name__}")
    if value < minimum:
        raise RuleConfigError(f"{name} must be >= {minimum}")
    return value


def rule_version_from_config(version: int, config: dict) -> RuleVersion:
    """Build a RuleVersion from the JSONB stored in reward_rule_versions.config_json."""
    items_raw = config.get("items")
    if not isinstance(items_raw, list) or not items_raw:
        raise RuleConfigError("config.items must be a non-empty list")
    items: list[RuleItem] = []
    for raw in items_raw:
        rule_type = raw.get("rule_type")
        if rule_type not in ("fixed", "percentage"):
            raise RuleConfigError(f"unsupported rule_type {rule_type!r}")
        item = RuleItem(
            product_code=str(raw.get("product_code", "")),
            rule_type=rule_type,
            min_paid_fen=_int(raw.get("min_paid_fen"), "min_paid_fen"),
            amount_fen=_int(raw.get("amount_fen", 0), "amount_fen"),
            rate_bp=_int(raw.get("rate_bp", 0), "rate_bp"),
            cap_fen=_int(raw.get("cap_fen", 0), "cap_fen"),
        )
        if item.rule_type == "percentage" and item.rate_bp == 0:
            raise RuleConfigError(f"percentage item {item.product_code} needs rate_bp > 0")
        items.append(item)
    tiers_raw = config.get("tiers") or []
    tiers = tuple(
        sorted(
            (
                Tier(
                    min_count=_int(t.get("min_count"), "min_count", minimum=1),
                    multiplier_bp=_int(t.get("multiplier_bp"), "multiplier_bp"),
                )
                for t in tiers_raw
            ),
            key=lambda t: t.min_count,
        )
    )
    return RuleVersion(
        version=version,
        items=tuple(items),
        tiers=tiers,
        points_per_fen=_int(config.get("points_per_fen"), "points_per_fen", minimum=1),
    )