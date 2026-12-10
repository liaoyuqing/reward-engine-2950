"""Rule version JSON validation."""

from __future__ import annotations

import pytest

from reward_engine.rules import RuleConfigError, rule_version_from_config


def test_valid_config_builds_tiers_sorted():
    rules = rule_version_from_config(3, {
        "items": [{"product_code": "P", "rule_type": "percentage", "min_paid_fen": 0, "rate_bp": 100}],
        "tiers": [{"min_count": 5, "multiplier_bp": 12000}, {"min_count": 1, "multiplier_bp": 10000}],
        "points_per_fen": 100,
    })
    assert [t.min_count for t in rules.tiers] == [1, 5]
    assert rules.version == 3


@pytest.mark.parametrize(
    "config",
    [
        {"items": [], "tiers": [], "points_per_fen": 1},
        {"items": [{"product_code": "P", "rule_type": "percent", "min_paid_fen": 0}], "tiers": [], "points_per_fen": 1},
        {"items": [{"product_code": "P", "rule_type": "fixed", "min_paid_fen": 0, "amount_fen": True}], "tiers": [], "points_per_fen": 1},
        {"items": [{"product_code": "P", "rule_type": "fixed", "min_paid_fen": 0, "amount_fen": 1}], "tiers": [], "points_per_fen": 0},
    ],
)
def test_invalid_configs_rejected(config):
    with pytest.raises((RuleConfigError, TypeError, AttributeError)):
        rule_version_from_config(1, config)


def test_rate_must_be_basis_points_integer():
    with pytest.raises(RuleConfigError):
        rule_version_from_config(1, {
            "items": [{"product_code": "P", "rule_type": "percentage", "min_paid_fen": 0, "rate_bp": 0.25}],
            "tiers": [],
            "points_per_fen": 100,
        })