"""Reward lifecycle states for ``reward_items.status``."""

from enum import StrEnum


class RewardStatus(StrEnum):
    """pending: waiting for settlement; on_hold: external referrer unverified;
    settled: included in a settlement run; reversed: clawed back."""

    PENDING = "pending"
    ON_HOLD = "on_hold"
    SETTLED = "settled"
    REVERSED = "reversed"


#: statuses owned by the settlement flow; a recalculation must not overwrite
#: them (CALC_SPEC.md section "status_reason").
FROZEN_STATUSES = frozenset({RewardStatus.SETTLED, RewardStatus.REVERSED})