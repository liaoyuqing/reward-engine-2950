"""AC-2: the calculation path contains no float (AST static check)."""

from __future__ import annotations

import ast
import pathlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
PRODUCTION = sorted((ROOT / "reward_engine").glob("*.py"))
FORBIDDEN_CALLS = {"float", "round", "decimal", "Fraction", "as_integer_ratio", "__truediv__"}


def _violations(tree: ast.AST) -> list[str]:
    found: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, float):
            found.append(f"line {node.lineno}: float literal {node.value!r}")
        elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
            found.append(f"line {node.lineno}: true division '/' produces a float (use '//')")
        elif isinstance(node, ast.AugAssign) and isinstance(node.op, ast.Div):
            found.append(f"line {node.lineno}: true division '/=' produces a float (use '//=')")
        elif isinstance(node, ast.Call):
            name = getattr(node.func, "id", getattr(node.func, "attr", ""))
            if name in FORBIDDEN_CALLS:
                found.append(f"line {node.lineno}: call to {name}()")
    return found


def test_production_modules_do_not_use_float():
    assert PRODUCTION, "no production modules found"
    problems: list[str] = []
    for path in PRODUCTION:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        problems.extend(f"{path.relative_to(ROOT)}: {v}" for v in _violations(tree))
    assert not problems, "float in calculation path:\n" + "\n".join(problems)


def test_checker_catches_a_deliberate_float():
    bad = ast.parse("x = paid * rate // 10000\ny = 1.5\nz = x / 3\n")
    found = _violations(bad)
    assert len(found) == 2, found  # the float literal and the true division