"""cover_td: re-implementation of COVER (Wu, 2026) §3, test-driven mode (REFERENCE-INFORMED: tests are sampled from
the reference model). Typed IR -> deterministic CPMpy compiler -> verifier (k = 5 tests: feasible examples, boundary
points, an invariant, and for optimisation an objective bound) -> symbolic describer -> typed patch -> regression
guard. Budget B = 5; returns the best model by the verifier signal. `cover_oracle` reuses this with the E2/E1
verifier against the reference (upper-bound sanity check).
"""
from __future__ import annotations

import json

from rwm.csp.evaluate import _key, cache, print_keys, references
from rwm.llm.client import LLM, Request
from rwm.pipelines.base import base_record, formalism
from rwm.pipelines.common import drive
from rwm.pipelines.cover_ir import IR_SPEC, IRError, apply_patch, compile_ir, parse_ir, validate
from rwm.sandbox.run_python import run_job

NAME = "cover_td"
B = 5
K_TESTS = 5
SYSTEM = "You are an expert in constraint programming and in modelling combinatorial problems."

IR_GEN = """{description}
{data}
{spec}

The "outputs" object must contain exactly the keys requested in the print statement of the problem: {keys}.
Return only the IR, as one JSON object in a single ```json code block."""

PATCH_SPEC = """Propose a small typed patch to the IR that fixes the diagnosed mismatch. Return a JSON array of \
operations in a single ```json code block. Available operations:
- {"op": "AddConstraint", "constraint": {complete constraint record}}
- {"op": "DeleteConstraint", "cid": "..."}
- {"op": "EditConstraint", "cid": "...", "fields": {"template"?: ..., "q"?: ..., "g"?: ..., "args"?: {...}}}
- {"op": "EditVarDomain", "name": "...", "lb": ..., "ub": ...}
- {"op": "EditVarShape", "name": "...", "shape": [...]}
- {"op": "EditObjective", "objective": {"sense": "min"|"max", "expr": "..."} or null}
- {"op": "EditOutputs", "outputs": {print-request key: expression, ...}}
Prioritize edits to the implicated cids and keep the patch as small as possible."""

PATCH = """{problem}

Current IR:
```json
{ir}
```

Verification diagnoses:
{diag}

Repair history:
{hist}

{spec}"""

REGEN = """{problem}

The previous IR could not be validated or compiled:
{diag}

{spec}

Return a corrected complete IR as one JSON object in a single ```json code block."""


def supports(benchmark: str) -> bool:
    return formalism(benchmark) == "csp"


def _problem(item) -> str:
    data = f"### Input data:\n{item['data_code']}\n### End of input data\n" if item["data_code"].strip() else ""
    return f"{item['description']}\n{data}"


def tests_for(item: dict, seed: int) -> list:
    ref = references()[(item["benchmark"], item["instance_id"])]
    keys = print_keys(item["benchmark"], item["instance_id"])
    key = _key("cover-tests-v1", ref["code"], keys, K_TESTS, seed, item["instance_id"])
    hit = cache().get(key)
    if hit is not None:
        return hit
    r = run_job("rwm.csp.cover_worker:sample_tests", {"ref_code": ref["code"], "keys": keys, "k": K_TESTS,
                                                      "seed": f"{item['instance_id']}-{seed}",
                                                      "optimum": ref.get("optimum"), "timeout_s": 30},
                timeout=600, mem_mb=4096)
    tests = r.get("tests", [])
    if "sandbox_error" not in r:
        cache().put(key, tests)
    return tests


def verify(item, code: str, tests: list, mode: str) -> dict:
    ref = references()[(item["benchmark"], item["instance_id"])]
    keys = print_keys(item["benchmark"], item["instance_id"])
    key = _key("cover-verify-v2", mode, code, ref["code"], keys, tests)
    hit = cache().get(key)
    if hit is not None:
        return hit
    if mode == "td":
        r = run_job("rwm.csp.cover_worker:run_tests", {"cand_code": code, "ref_code": ref["code"], "keys": keys,
                                                       "tests": tests, "timeout_s": 30}, timeout=900, mem_mb=4096)
        if "sandbox_error" in r:
            r = {"executable": False, "kind": "typeOrShapeMismatch", "error": f"verifier {r['sandbox_error']}",
                 "results": [False] * len(tests)}
        r["n_pass"] = sum(r["results"])
        r["pass"] = bool(tests) and all(r["results"])
    else:
        r = run_job("rwm.csp.cover_worker:oracle_verify", {"cand_code": code, "ref_code": ref["code"], "keys": keys,
                                                           "optimum": ref.get("optimum"), "timeout_s": 30,
                                                           "enum_timeout_s": 60}, timeout=900, mem_mb=4096)
        if "sandbox_error" in r:
            r = {"pass": False, "executable": False, "kind": "undecided", "error": r["sandbox_error"]}
        r["n_pass"] = int(r.get("pass", False))
    cache().put(key, r)
    return r


def render_diag(v: dict, tests: list) -> str:
    if not v.get("executable", True):
        return f"[{v.get('kind', 'typeOrShapeMismatch')}] the compiled model fails: {v.get('error', '')[:1200]}"
    lines = []
    if "results" in v:
        for i, (ok, d) in enumerate(zip(v["results"], v.get("diagnoses", []))):
            if ok or d is None:
                continue
            s = f"- test {i + 1} ({tests[i]['type']}) failed [{d.get('kind')}]: {d.get('msg', '')}"
            if d.get("witness") is not None:
                s += f"\n  witness: {json.dumps(d['witness'])[:800]}"
            for dg in d.get("diagnoses", []) or []:
                s += f"\n  violated: cid={dg['cid']} :: {dg['pred']}"
            for req_ in d.get("violated_requirements", []) or []:
                s += f"\n  requirement: {req_}"
            lines.append(s)
    else:
        s = f"- verification failed [{v.get('kind')}]: {v.get('msg', '')}"
        if v.get("witness") is not None:
            s += f"\n  witness: {json.dumps(v['witness'])[:800]}"
        for dg in v.get("diagnoses", []) or []:
            s += f"\n  violated: cid={dg['cid']} :: {dg['pred']}"
        for req_ in v.get("violated_requirements", []) or []:
            s += f"\n  requirement: {req_}"
        lines.append(s)
    return "\n".join(lines) or "(no details)"


def _score(v: dict) -> tuple:
    return (bool(v.get("pass")), bool(v.get("executable", True)), v.get("n_pass", 0))


def _procedure(item, model, seed, mode: str):
    tests = tests_for(item, seed) if mode == "td" else []
    problem = _problem(item)
    steps, n_calls, usd = [], 0, 0.0
    [r] = yield [Request(model, SYSTEM, (("user", IR_GEN.format(description=item["description"],
                                                                 data=problem[len(item["description"]):],
                                                                 spec=IR_SPEC, keys=", ".join(
                                                                     f'"{k}"' for k in item["print_keys"]))),),
                         4096, seed=seed,
                         tag="cover_ir_generate")]
    n_calls += 1
    usd += r.usd
    ir, diag, code0 = None, None, ""
    try:
        ir = validate(parse_ir(r.text))
        code0 = compile_ir(ir, item["data_code"])
    except IRError as e:
        diag = f"[{e.kind}]{' cid=' + e.cid if e.cid else ''}: {e.msg}"
        ir = None
    best, best_code, passed, history = None, code0, set(), []
    v = None
    if ir is not None:
        v = verify(item, code0, tests, mode)
        best = _score(v)
        passed = {i for i, ok in enumerate(v.get("results", [])) if ok}
        diag = None if v.get("pass") else render_diag(v, tests)
    steps.append({"stage": "ir0", "call": r.key, "ir": ir, "artifact": code0, "verify": _slim(v), "diag": diag})
    it = 0
    while diag is not None and it < B:
        it += 1
        if ir is None:
            prompt = REGEN.format(problem=problem, diag=diag, spec=IR_SPEC)
        else:
            prompt = PATCH.format(problem=problem, ir=json.dumps(ir, indent=1), diag=diag,
                                  hist="\n".join(history[-6:]) or "(none)", spec=PATCH_SPEC)
        [r] = yield [Request(model, SYSTEM, (("user", prompt),), 2048 if ir is not None else 4096, seed=seed,
                             tag="cover_patch")]
        n_calls += 1
        usd += r.usd
        step = {"stage": f"patch{it}", "call": r.key}
        try:
            if ir is None:
                new_ir = validate(parse_ir(r.text))
                size = None
            else:
                ops = _parse_ops(r.text)
                new_ir, size = apply_patch(ir, ops)
                new_ir = validate(new_ir)
                step["ops"] = [o.get("op") for o in ops]
            code = compile_ir(new_ir, item["data_code"])
        except IRError as e:
            diag = f"[{e.kind}]{' cid=' + e.cid if e.cid else ''}: {e.msg} (patch rejected)"
            history.append(f"- patch {it}: rejected ({e.kind}: {e.msg[:150]})")
            steps.append({**step, "accepted": False, "reason": e.kind})
            continue
        nv = verify(item, code, tests, mode)
        now = {i for i, ok in enumerate(nv.get("results", [])) if ok}
        if mode == "td" and ir is not None and not passed <= now:
            diag = render_diag(v, tests) + f"\n(The last patch was rejected: it broke previously passing tests " \
                                           f"{sorted(i + 1 for i in passed - now)}.)"
            history.append(f"- patch {it}: rejected by the regression guard")
            steps.append({**step, "accepted": False, "reason": "regression", "artifact": code, "verify": _slim(nv)})
            continue
        ir, v, passed = new_ir, nv, now
        history.append(f"- patch {it}: accepted ({', '.join(step.get('ops', ['full IR']))}; size {size})")
        steps.append({**step, "accepted": True, "artifact": code, "verify": _slim(nv), "patch_size": size})
        if best is None or _score(nv) > best:
            best, best_code = _score(nv), code
        diag = None if nv.get("pass") else render_diag(nv, tests)
    if best_code == "" and ir is not None:
        best_code = compile_ir(ir, item["data_code"])
    return {"artifact": best_code, "initial": code0, "steps": steps, "n_calls": n_calls, "usd": usd,
            "tests": tests, "final_verify": best}


def _parse_ops(text: str) -> list:
    import re
    blocks = re.findall(r"```(?:json)?\s*\n(.*?)```", text, re.S)
    for cand in (blocks[::-1] if blocks else []) + [text]:
        s, e = cand.find("["), cand.rfind("]")
        if s >= 0 and e > s:
            try:
                ops = json.loads(cand[s:e + 1])
                if isinstance(ops, list):
                    return ops
            except json.JSONDecodeError:
                continue
        s, e = cand.find("{"), cand.rfind("}")
        if s >= 0 and e > s:
            try:
                op = json.loads(cand[s:e + 1])
                if isinstance(op, dict) and "op" in op:
                    return [op]
            except json.JSONDecodeError:
                continue
    raise IRError("malformedIR", "patch is not a JSON array of operations")


def _slim(v):
    if v is None:
        return None
    return {k: v.get(k) for k in ("pass", "executable", "n_pass", "kind", "results", "status")}


def run(items: list[dict], model: str, seed: int, llm: LLM, mode: str = "td", name: str | None = None) -> list[dict]:
    results = drive([_procedure(it, model, seed, mode) for it in items], llm)
    out = []
    for it, res in zip(items, results):
        rec = base_record(it, model, name or NAME, seed)
        rec.update(artifact=res["artifact"], initial_artifact=res["initial"], steps=res["steps"],
                   n_calls=res["n_calls"], usd=res["usd"], tests=res["tests"], final_verify=res["final_verify"],
                   reference_informed=True)
        out.append(rec)
    return out
