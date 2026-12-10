"""Input models for the reward engine.

Everything that influences the result is captured here; the engine itself is a
pure function of these values so that recomputation is reproducible.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Literal


RuleType = Literal["fixed", "percentage"]
PayeeType = Literal["external_referrer", "member_referrer"]
Entitlement = Literal["cash", "points"]
Status = Literal["pending", "on_hold", "settled", "reversed"]


@dataclass(frozen=True, slots=True)
class RuleItem:
    """One reward rule row for an intended product (fractions are basis points)."""

    product_code: str
    rule_type: RuleType
    min_paid_fen: int
    amount_fen: int = 0
    rate_bp: int = 0
    cap_fen: int = 0  # 0 = no per-conversion cap


@dataclass(frozen=True, slots=True)
class Tier:
    """Annual tier: from the min conversions (inclusive) upwards."""

    min_count: int
    multiplier_bp: int


@dataclass(frozen=True, slots=True)
class RuleVersion:
    """Immutable, versioned rule configuration."""

    version: int
    items: tuple[RuleItem, ...]
    tiers: tuple[Tier, ...]
    points_per_fen: int


@dataclass(frozen=True, slots=True)
class Conversion:
    """The conversion to reward (all money in integer fen)."""

    conversion_id: str
    report_id: str
    payee_type: PayeeType
    payee_id: str
    product_code: str
    paid_fen: int
    converted_at: datetime
    reward_entitlement: Entitlement = "cash"


@dataclass(frozen=True, slots=True)
class PayeeProfile:
    """The payee as known by the CRM; irrelevant for member referrers."""

    payee_type: PayeeType
    payee_id: str
    external_verified: bool = False


@dataclass(frozen=True, slots=True)
class RewardComputation:
    """Engine result. ``status`` is the status *before* an existing row is considered."""

    payee_type: str
    payee_id: str
    report_id: str
    conversion_id: str
    rule_version: int
    gross_fen: int
    points: int
    status: Status
    calc_trace: dict
    idempotency_key: str

    @property
    def fingerprint(self) -> dict:
        """Fields that must be identical when the same conversion is recalculated."""
        return {
            "payee_type": self.payee_type,
            "payee_id": self.payee_id,
            "report_id": self.report_id,
            "conversion_id": self.conversion_id,
            "rule_version": self.rule_version,
            "gross_fen": self.gross_fen,
            "points": self.points,
        }