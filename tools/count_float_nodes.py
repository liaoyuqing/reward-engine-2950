"""AST count of true-division nodes and float constants in reward_engine/."""

import ast
import pathlib

FILES = sorted(pathlib.Path("reward_engine").glob("*.py"))
TREES = [ast.parse(p.read_text(encoding="utf-8")) for p in FILES]
TRUEDIV = sum(1 for t in TREES for n in ast.walk(t) if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Div))
FLOAT_CONST = sum(1 for t in TREES for n in ast.walk(t) if isinstance(n, ast.Constant) and isinstance(n.value, float))
print(f"files={len(FILES)} truediv_nodes={TRUEDIV} float_constants={FLOAT_CONST}")