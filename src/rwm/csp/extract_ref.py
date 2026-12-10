"""Reference extraction: turn a benchmark reference file into a normalized program defining `model` and `outputs`.

The source is cut just before its (first) top-level statement that calls `.solve(...)`; the solution-printing
code after the cut is parsed with `ast` to recover the output dict literal (assigned to a name, or passed to
`json.dumps`), and value accessors are stripped (`x.value()` -> `x`, `int(e)` -> `e`, `.tolist()` -> receiver,
`model.objective_value()` -> `model.objective_`). The result is validated by executing it in the sandbox.
Manual overrides live in data/processed/ref_outputs_manual.yaml.
"""
from __future__ import annotations

import ast
import copy

import yaml

from rwm.config import PROCESSED

MANUAL = PROCESSED / "ref_outputs_manual.yaml"


class ExtractionError(Exception):
    pass


class _StripValues(ast.NodeTransformer):
    def visit_Call(self, node):
        self.generic_visit(node)
        f = node.func
        if isinstance(f, ast.Name) and f.id in ("int", "bool", "list") and len(node.args) == 1 and not node.keywords:
            return node.args[0]
        if isinstance(f, ast.Attribute):
            if f.attr in ("value", "tolist", "astype", "item") :
                return f.value
            if f.attr == "objective_value":
                return ast.copy_location(ast.Attribute(value=f.value, attr="objective_", ctx=ast.Load()), node)
        return node


def _calls_solve(node) -> bool:
    return any(isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in ("solve", "solveAll")
               for n in ast.walk(node))


def _find_output_dict(tail: list[ast.stmt]) -> ast.Dict | None:
    dicts = []
    for stmt in tail:
        for n in ast.walk(stmt):
            if isinstance(n, ast.Assign) and isinstance(n.value, ast.Dict):
                dicts.append(n.value)
            elif (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "dumps"
                  and n.args and isinstance(n.args[0], ast.Dict)):
                dicts.append(n.args[0])
    good = [d for d in dicts if d.keys and all(isinstance(k, ast.Constant) and isinstance(k.value, str)
                                               for k in d.keys)]
    return good[0] if good else None


def manual_overrides() -> dict:
    if MANUAL.exists():
        return yaml.safe_load(MANUAL.read_text()) or {}
    return {}


def normalize_reference(instance_id: str, source: str) -> dict:
    """Return {"code": normalized program, "keys": [...], "method": "auto"|"manual"}."""
    manual = manual_overrides().get(instance_id)
    tree = ast.parse(source)
    cut = next((i for i, n in enumerate(tree.body) if _calls_solve(n)), None)
    if manual and "code" in manual:
        return {"code": manual["code"], "keys": manual["keys"], "method": "manual", "reason": manual.get("reason")}
    if cut is None:
        raise ExtractionError("no top-level solve call")
    tail = tree.body[cut:]
    if manual and "outputs" in manual:
        out_src = "outputs = {" + ", ".join(f"{k!r}: {v}" for k, v in manual["outputs"].items()) + "}"
        keys = list(manual["outputs"])
        method = "manual"
    else:
        d = _find_output_dict(tail)
        if d is None:
            raise ExtractionError("no literal output dict in the solution-printing code")
        d = _StripValues().visit(copy.deepcopy(d))
        ast.fix_missing_locations(d)
        keys = [k.value for k in d.keys]
        if len(set(keys)) != len(keys):
            raise ExtractionError("duplicate output keys")
        out_src = "outputs = " + ast.unparse(d)
        method = "auto"
    lines = source.splitlines()
    head = "\n".join(lines[:tree.body[cut].lineno - 1])
    # Statements in the tail that only define helpers used by output expressions are not needed: outputs refer
    # to names bound before the solve call.
    code = head + "\n\n# --- extracted outputs (rwm) ---\n" + out_src + "\n"
    return {"code": code, "keys": keys, "method": method, "reason": manual.get("reason") if manual else None}
