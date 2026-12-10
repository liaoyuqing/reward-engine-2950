"""AC-2 static check: no float usage anywhere in reward_engine/ (production).

Reports AST-level violations and a raw-text grep of float-ish tokens.
Exit code 0 = clean, 1 = found violations.
"""

from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "reward_engine"
FORBIDDEN_CALLS = {"float", "round", "decimal", "Fraction", "as_integer_ratio"}
RAW_PATTERNS = [
    (re.compile(r"\bfloat\b"), "token 'float'"),
    (re.compile(r"\bDecimal\b|\bFraction\b"), "decimal/Fraction type"),
    (re.compile(r"\bround\s*\("), "round() call"),
    (re.compile(r"(?<![/<>=!])/(?!/)"), "single-slash division"),
    (re.compile(r"\d+\.\d+"), "decimal point literal"),
]


def _code_lines(source: str, tree: ast.AST) -> list[tuple[int, str]]:
    """Source lines with comments and docstrings blanked out (URLs in route
    decorators and version strings must not be flagged as code)."""
    skip: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            body = getattr(node, "body", [])
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) and isinstance(body[0].value.value, str):
                first, last = body[0].lineno, body[0].end_lineno or body[0].lineno
                skip.update(range(first, last + 1))
    from tokenize import COMMENT, STRING, TokenInfo, generate_tokens
    from io import StringIO

    masked: dict[int, list[TokenInfo]] = {}
    for token in generate_tokens(StringIO(source).readline):
        if token.type in (COMMENT, STRING) and token.start[0] not in skip:
            masked.setdefault(token.start[0], []).append(token)
    out = []
    for lineno, line in enumerate(source.splitlines(), start=1):
        if lineno in skip:
            continue
        for token in masked.get(lineno, []):
            start, end = token.start[1], token.end[1]
            if start == 0 and end == len(line) or (start == 0 and line[end:].strip() == ""):
                line = ""
            else:
                line = line.replace(token.string, " " * len(token.string), 1)
        code = line.strip()
        if code:
            out.append((lineno, code))
    return out



def violations(path: Path) -> list[str]:
    source = path.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(path))
    found: list[str] = []

    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, float):
            found.append(f"{path.name}:{node.lineno} float literal {node.value!r}")
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
            found.append(f"{path.name}:{node.lineno} true division '/' returns a float")
        if isinstance(node, ast.AugAssign) and isinstance(node.op, ast.Div):
            found.append(f"{path.name}:{node.lineno} '/=' returns a float")
        if isinstance(node, ast.Call):
            name = getattr(node.func, "id", getattr(node.func, "attr", ""))
            if name in FORBIDDEN_CALLS:
                found.append(f"{path.name}:{node.lineno} call {name}()")
        if isinstance(node, ast.Compare):
            for op in node.ops:
                if isinstance(op, (ast.Is, ast.IsNot)):
                    continue
    for lineno, code in _code_lines(source, tree):
        if not code or code.startswith("#"):
            continue
        for pattern, label in RAW_PATTERNS:
            if pattern.search(code):
                found.append(f"{path.name}:{lineno} raw grep hit ({label}): {code}")
    return found


def main() -> int:
    files = sorted(PACKAGE.glob("*.py"))
    if not files:
        print("FAIL: no production modules found")
        return 1
    problems: list[str] = []
    for path in files:
        problems.extend(violations(path))
    print(f"scanned {len(files)} files: " + ", ".join(p.name for p in files))
    if problems:
        print(f"FAIL: {len(problems)} float hits")
        for problem in problems:
            print("  " + problem)
        return 1
    print("PASS: no float literal, true division, float()/round()/Decimal/Fraction in reward_engine/")
    return 0


if __name__ == "__main__":
    sys.exit(main())