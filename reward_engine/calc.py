"""The reward calculation pseudocode kept verbatim in the source tree.

``reward_engine.calculator`` is the executable implementation of exactly these
steps; this module is the reference text used by reviewers and by
``tools/check_no_float.py`` (which parses the AST of every production module,
this one included).
"""

from __future__ import annotations

from .models import Conversion, PayeeProfile, RewardComputation, RuleVersion


CALC_EQUATION = """
calculate_reward(conversion, rule_version):
  1. item      = rule_version.item_for(conversion.product_code)
     if conversion.paid_fen < item.min_paid_fen  -> gross = 0, reason = BELOW_MIN_PAID
  2. if item.rule_type == fixed:
         base = item.amount_fen
     else:  # percentage
         base = (paid_fen * item.rate_bp) // 10000          # floor to fen
  3. year       = conversion.converted_at.year
     count      = conversions of the same report_id converted earlier in the same
                  calendar year (idempotency key order) + 1
     tier       = last tier whose min_count <= count
     staged     = (base * tier.multiplier_bp) // 10000   # floor (applied even at 10000)
  4. gross      = min(staged, cap_fen) if cap_fen > 0 else staged
  5. if reward_entitlement == points and gross > 0:
         points = (gross * points_per_fen) // 10000, gross = 0
     status   = on_hold   if payee_type == external_referrer and not verified
              | pending   otherwise
  integer arithmetic only; every division is Python ``//`` (floor toward -inf,
  values are non-negative) - no binary point point appears anywhere in the path.
"""


def calculate_reward(
    conversion: Conversion,
    rule_version: RuleVersion,
) -> RewardComputation:
    """Name-compatible facade; the work happens in ``calculator``."""
    from .calculator import compute_reward

    return compute_reward(conversion, rule_version)