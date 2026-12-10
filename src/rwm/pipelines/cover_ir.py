"""COVER typed IR I = (A, X, K, O): validator, deterministic IR -> CPMpy compiler (cid-preserving) and patch language.

Constraint records are (cid, template, q, g, args) with templates linearLeq, linearGeq, allDifferent, element,
cumulative; equality is linearLeq + linearGeq. Expressions are strings in a restricted Python syntax (names,
constants, arithmetic, comparisons, `&`/`|`/`~`, subscripts, list comprehensions over range, and the functions
sum/abs/min/max/len/range); comparisons inside linear expressions are 0/1 terms (documented in decisions.md).
Validator diagnostics: malformedIR, outOfTemplate, typeOrShapeMismatch.
"""
from __future__ import annotations

import ast
import copy
import json
import re

TEMPLATES = {
    "linearLeq": ("lhs", "rhs"),
    "linearGeq": ("lhs", "rhs"),
    "allDifferent": ("vars",),
    "element": ("array", "index", "value"),
    "cumulative": ("start", "duration", "demand", "capacity"),
}
FUNCS = {"sum": "cp.sum", "abs": "cp.abs", "min": "cp.min", "max": "cp.max", "len": "len", "range": "range"}
ALLOWED_NODES = (ast.Expression, ast.Name, ast.Load, ast.Store, ast.Constant, ast.BinOp, ast.UnaryOp, ast.Compare,
                 ast.Subscript, ast.Index if hasattr(ast, "Index") else ast.Slice, ast.Slice, ast.Tuple, ast.List,
                 ast.Call, ast.ListComp, ast.GeneratorExp, ast.comprehension, ast.Add, ast.Sub, ast.Mult,
                 ast.FloorDiv, ast.Mod, ast.Pow, ast.USub, ast.UAdd, ast.Invert, ast.Not, ast.BitAnd, ast.BitOr,
                 ast.BitXor, ast.Eq, ast.NotEq, ast.Lt, ast.LtE, ast.Gt, ast.GtE, ast.IfExp, ast.BoolOp, ast.And,
                 ast.Or)
PATCH_OPS = ("AddConstraint", "DeleteConstraint", "EditConstraint", "EditVarDomain", "EditVarShape", "EditObjective",
             "EditOutputs")  # EditOutputs: extension required by our output contract (decisions.md D14)


class IRError(Exception):
    def __init__(self, kind: str, msg: str, cid: str | None = None):
        super().__init__(f"{kind}: {msg}")
        self.kind, self.msg, self.cid = kind, msg, cid


def parse_ir(text: str) -> dict:
    blocks = re.findall(r"```(?:json)?\s*\n(.*?)```", text, re.S)
    for cand in (blocks[::-1] if blocks else []) + [text]:
        s, e = cand.find("{"), cand.rfind("}")
        if s >= 0 and e > s:
            try:
                return json.loads(cand[s:e + 1])
            except json.JSONDecodeError:
                continue
    raise IRError("malformedIR", "no parseable JSON object")


def _check_expr(src, where: str, cid=None, allow_bool=True) -> str:
    if isinstance(src, (int, float)) and not isinstance(src, bool):
        return str(int(src))
    if not isinstance(src, str) or not src.strip():
        raise IRError("malformedIR", f"{where}: expression must be a non-empty string", cid)
    try:
        tree = ast.parse(src.strip(), mode="eval")
    except SyntaxError as e:
        raise IRError("malformedIR", f"{where}: syntax error in {src!r}: {e.msg}", cid)
    for node in ast.walk(tree):
        if not isinstance(node, ALLOWED_NODES):
            raise IRError("outOfTemplate", f"{where}: construct {type(node).__name__} not allowed in {src!r}", cid)
        if isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name) or node.func.id not in FUNCS:
                raise IRError("outOfTemplate", f"{where}: only {sorted(FUNCS)} may be called ({src!r})", cid)
        if isinstance(node, ast.Name) and node.id.startswith("_"):
            raise IRError("malformedIR", f"{where}: names may not start with '_'", cid)
    return src.strip()


class _Funcs(ast.NodeTransformer):
    def visit_Call(self, node):
        self.generic_visit(node)
        if isinstance(node.func, ast.Name) and node.func.id in ("sum", "abs", "min", "max"):
            node.func = ast.Attribute(value=ast.Name(id="cp", ctx=ast.Load()), attr=node.func.id, ctx=ast.Load())
            if node.func.attr in ("min", "max", "sum") and len(node.args) == 1 and isinstance(
                    node.args[0], ast.GeneratorExp):
                g = node.args[0]
                node.args[0] = ast.ListComp(elt=g.elt, generators=g.generators)
            if node.func.attr in ("min", "max") and len(node.args) > 1:
                node.args = [ast.List(elts=node.args, ctx=ast.Load())]
        return node


def _py(src: str) -> str:
    tree = _Funcs().visit(ast.parse(src, mode="eval"))
    return ast.unparse(ast.fix_missing_locations(tree))


def validate(ir: dict) -> dict:
    """Return a normalized copy or raise IRError."""
    if not isinstance(ir, dict):
        raise IRError("malformedIR", "IR must be a JSON object")
    ir = copy.deepcopy(ir)
    for k in ("variables", "constraints"):
        if not isinstance(ir.get(k), list):
            raise IRError("malformedIR", f"missing list field '{k}'")
    ir.setdefault("parameters", [])
    ir.setdefault("objective", None)
    if not isinstance(ir.get("outputs"), dict) or not ir["outputs"]:
        raise IRError("malformedIR", "missing non-empty object field 'outputs'")
    names = set()
    for p in ir["parameters"]:
        if not isinstance(p, dict) or not isinstance(p.get("name"), str) or "value" not in p:
            raise IRError("malformedIR", f"bad parameter record {p!r}")
        if isinstance(p["value"], str):
            p["value"] = _check_expr(p["value"], f"parameter {p['name']}")
        names.add(p["name"])
    for v in ir["variables"]:
        if not isinstance(v, dict) or not isinstance(v.get("name"), str):
            raise IRError("malformedIR", f"bad variable record {v!r}")
        v.setdefault("type", "int")
        v.setdefault("shape", [])
        if v["type"] not in ("int", "bool"):
            raise IRError("typeOrShapeMismatch", f"variable {v['name']}: type must be int or bool")
        if isinstance(v["shape"], int):
            v["shape"] = [v["shape"]]
        if not isinstance(v["shape"], list):
            raise IRError("typeOrShapeMismatch", f"variable {v['name']}: shape must be a list")
        v["shape"] = [_check_expr(s, f"shape of {v['name']}") for s in v["shape"]]
        if v["type"] == "int":
            if "lb" not in v or "ub" not in v:
                raise IRError("malformedIR", f"int variable {v['name']} needs lb and ub")
            v["lb"], v["ub"] = _check_expr(v["lb"], f"lb of {v['name']}"), _check_expr(v["ub"], f"ub of {v['name']}")
        if v["name"] in names:
            raise IRError("malformedIR", f"duplicate name {v['name']}")
        names.add(v["name"])
    seen = set()
    for c in ir["constraints"]:
        if not isinstance(c, dict):
            raise IRError("malformedIR", f"bad constraint record {c!r}")
        cid = str(c.get("cid") or "")
        if not cid or cid in seen:
            raise IRError("malformedIR", f"missing or duplicate cid {cid!r}", cid or None)
        seen.add(cid)
        t = c.get("template")
        if t not in TEMPLATES:
            raise IRError("outOfTemplate", f"template {t!r} is not in the library {sorted(TEMPLATES)}", cid)
        args = c.get("args")
        if not isinstance(args, dict):
            raise IRError("malformedIR", "args must be an object", cid)
        for a in TEMPLATES[t]:
            if a not in args:
                raise IRError("malformedIR", f"template {t} requires argument '{a}'", cid)
            args[a] = _check_expr(args[a], f"{cid}.{a}", cid)
        q = c.get("q") or []
        if not isinstance(q, list):
            raise IRError("malformedIR", "q must be a list of [index, range-expression] pairs", cid)
        nq = []
        for pair in q:
            if isinstance(pair, dict):
                pair = [pair.get("index"), pair.get("range")]
            if not (isinstance(pair, list) and len(pair) == 2 and isinstance(pair[0], str)):
                raise IRError("malformedIR", f"bad quantifier {pair!r}", cid)
            nq.append([pair[0], _check_expr(pair[1], f"{cid}.q", cid)])
        c["q"] = nq
        c["g"] = _check_expr(c["g"], f"{cid}.g", cid) if c.get("g") not in (None, "", "true", "True") else None
    if ir["objective"] is not None:
        o = ir["objective"]
        if not isinstance(o, dict) or o.get("sense") not in ("min", "max"):
            raise IRError("malformedIR", "objective must be null or {sense: min|max, expr: ...}")
        o["expr"] = _check_expr(o.get("expr"), "objective")
    ir["outputs"] = {str(k): _check_expr(v, f"output {k}") for k, v in ir["outputs"].items()}
    return ir


def _constraint_expr(c) -> str:
    a = {k: _py(v) for k, v in c["args"].items()}
    t = c["template"]
    if t == "linearLeq":
        return f"({a['lhs']}) <= ({a['rhs']})"
    if t == "linearGeq":
        return f"({a['lhs']}) >= ({a['rhs']})"
    if t == "allDifferent":
        return f"cp.AllDifferent(cp.cpm_array({a['vars']}).flatten())"
    if t == "element":
        return f"cp.cpm_array({a['array']})[{a['index']}] == ({a['value']})"
    return (f"cp.Cumulative(start=list({a['start']}), duration=list({a['duration']}), "
            f"demand=list({a['demand']}) if not isinstance({a['demand']}, int) else {a['demand']}, "
            f"capacity={a['capacity']})")


def compile_ir(ir: dict, data_code: str = "") -> str:
    try:
        return _compile_ir(ir, data_code)
    except IRError:
        raise
    except Exception as e:  # noqa: BLE001  (anything the validator missed is a repairable diagnostic)
        raise IRError("malformedIR", f"compilation failed: {type(e).__name__}: {e}"[:300])


def _compile_ir(ir: dict, data_code: str = "") -> str:
    """Deterministic compiler to CPMpy source (defines model, outputs and __cid__: cid -> instantiated constraints)."""
    L = ["import cpmpy as cp", "import json", ""]
    if data_code.strip():
        L += ["# Data", data_code, "# End of data", ""]
    for p in ir["parameters"]:
        L.append(f"{p['name']} = {json.dumps(p['value']) if not isinstance(p['value'], str) else _py(p['value'])}")
    for v in ir["variables"]:
        shape = "(" + ", ".join(_py(s) for s in v["shape"]) + ("," if len(v["shape"]) == 1 else "") + ")"
        sh = f", shape={shape}" if v["shape"] else ""
        if v["type"] == "bool":
            L.append(f"{v['name']} = cp.boolvar(name={v['name']!r}{sh})")
        else:
            L.append(f"{v['name']} = cp.intvar({_py(v['lb'])}, {_py(v['ub'])}, name={v['name']!r}{sh})")
    L += ["", "model = cp.Model()", "__cid__ = {}"]
    for c in ir["constraints"]:
        L.append(f"# cid {c['cid']} ({c['template']})")
        L.append(f"__cid__[{c['cid']!r}] = []")
        ind = ""
        for idx, rng in c["q"]:
            L.append(f"{ind}for {idx} in {_py(rng)}:")
            ind += "    "
        if c["g"]:
            L.append(f"{ind}if {_py(c['g'])}:")
            ind += "    "
        L.append(f"{ind}__c = {_constraint_expr(c)}")
        L.append(f"{ind}model += __c")
        L.append(f"{ind}__cid__[{c['cid']!r}].append(__c)")
    if ir["objective"]:
        o = ir["objective"]
        L.append(f"model.{'minimize' if o['sense'] == 'min' else 'maximize'}({_py(o['expr'])})")
    L.append("outputs = {" + ", ".join(f"{k!r}: {_py(v)}" for k, v in ir["outputs"].items()) + "}")
    return "\n".join(L) + "\n"


def apply_patch(ir: dict, ops: list) -> tuple[dict, int]:
    """Apply typed patch operations. Returns (new IR, patch size = number of IR nodes modified)."""
    ir = copy.deepcopy(ir)
    if not isinstance(ops, list) or not ops:
        raise IRError("malformedIR", "patch must be a non-empty JSON array of operations")
    size = 0
    for op in ops:
        if not isinstance(op, dict) or op.get("op") not in PATCH_OPS:
            raise IRError("malformedIR", f"unknown patch operation {op!r}; allowed: {PATCH_OPS}")
        kind = op["op"]
        if kind == "AddConstraint":
            c = op.get("constraint")
            if not isinstance(c, dict):
                raise IRError("malformedIR", "AddConstraint needs 'constraint'")
            ir["constraints"].append(c)
        elif kind == "DeleteConstraint":
            n0 = len(ir["constraints"])
            ir["constraints"] = [c for c in ir["constraints"] if str(c.get("cid")) != str(op.get("cid"))]
            if len(ir["constraints"]) == n0:
                raise IRError("malformedIR", f"DeleteConstraint: unknown cid {op.get('cid')!r}")
        elif kind == "EditConstraint":
            c = next((c for c in ir["constraints"] if str(c.get("cid")) == str(op.get("cid"))), None)
            if c is None:
                raise IRError("malformedIR", f"EditConstraint: unknown cid {op.get('cid')!r}")
            fields = op.get("fields") or {}
            for k, v in fields.items():
                if k == "args" and isinstance(v, dict):
                    c.setdefault("args", {}).update(v)
                elif k in ("template", "q", "g", "args"):
                    c[k] = v
        elif kind in ("EditVarDomain", "EditVarShape"):
            v = next((v for v in ir["variables"] if v.get("name") == op.get("name")), None)
            if v is None:  # pragmatic extension: declaring a new variable (documented)
                v = {"name": op.get("name"), "type": op.get("type", "int"), "shape": []}
                ir["variables"].append(v)
            for k in (("lb", "ub", "type") if kind == "EditVarDomain" else ("shape", "type")):
                if k in op:
                    v[k] = op[k]
        elif kind == "EditObjective":
            ir["objective"] = op.get("objective")
        elif kind == "EditOutputs":
            if not isinstance(op.get("outputs"), dict):
                raise IRError("malformedIR", "EditOutputs needs an 'outputs' object {key: expression}")
            ir["outputs"] = dict(op["outputs"])
        size += 1
    return ir, size


IR_SPEC = """### Typed intermediate representation (IR)
Model the problem as ONE JSON object with these fields:
- "parameters": list of {"name": str, "value": int | nested list of ints | expression string} for derived constants
  (the input data names are already defined and can be used directly);
- "variables": list of {"name": str, "type": "int"|"bool", "shape": [] or [dim, ...] (ints or expressions),
  "lb": int|expr, "ub": int|expr} (lb/ub only for int);
- "constraints": list of records {"cid": "c1", "template": T, "q": [[index, range-expression], ...], "g": guard
  expression or null, "args": {...}} meaning: for all quantified indices (nested, in order), if g holds, the template
  holds. Templates T and their args:
  * "linearLeq": {"lhs": expr, "rhs": expr}  (lhs <= rhs)
  * "linearGeq": {"lhs": expr, "rhs": expr}  (lhs >= rhs); write an equality as one linearLeq plus one linearGeq
  * "allDifferent": {"vars": list/array expression}
  * "element": {"array": list/array expression, "index": expr, "value": expr}  (array[index] == value)
  * "cumulative": {"start": list, "duration": list, "demand": list or int, "capacity": expr}
- "objective": null or {"sense": "min"|"max", "expr": expr};
- "outputs": {print-request key: expression (usually a variable name)}.
Expressions are strings in Python syntax over data names, parameters, variables and quantified indices: arithmetic
(+ - * // %), comparisons (which count as 0/1 terms, e.g. "sum(x[i] == 3 for i in range(n)) <= 2"), logical
& | ~ on comparisons in parentheses, subscripts (x[i][j] or x[i, j]), list comprehensions over range(...), and the
functions sum, abs, min, max, len, range. Example: {"cid": "c2", "template": "linearLeq", "q": [["d", "range(D)"]],
"g": null, "args": {"lhs": "sum(w[n][d] for n in range(N))", "rhs": "3"}}."""
