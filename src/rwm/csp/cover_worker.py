"""Sandbox entry points for COVER: test sampling from the reference, test-driven verification with the symbolic
describer, and oracle-mode verification (E2/E1 witnesses)."""
from __future__ import annotations

import random
import re
import time

import cpmpy as cp
from cpmpy.expressions.core import Expression
from cpmpy.expressions.variables import _NumVarImpl

from rwm.csp.equivalence import _vars_of_items, check_direction, optimum
from rwm.csp.program import (ProgramError, bind, flatten_values, load_program, output_values, solve, value_of)


def _pretty(c) -> str:
    return re.sub(r"\b(?:cand|ref)\d+_\d+__", "", str(c))[:300]


def _unflatten(values: list, like: dict, keys) -> dict:
    out, k = {}, 0

    def build(shape):
        nonlocal k
        if isinstance(shape, list):
            return [build(s) for s in shape]
        k += 1
        return values[k - 1]
    for key in keys:
        out[key] = build(_shape(like[key]))
    return out


def _shape(x):
    return [_shape(e) for e in x] if isinstance(x, list) else 0


def sample_tests(job: dict) -> dict:
    """k tests sampled from the reference (feasible examples, boundary points, invariants, objective bound)."""
    rng = random.Random(job["seed"])
    T = job.get("timeout_s", 30)
    ref = load_program(job["ref_code"], kind="ref", solve_cap=T)
    keys = job["keys"]
    items = ref.flat_outputs(keys)
    var_items = [x for x in items if isinstance(x, Expression)]
    is_opt = ref.is_opt
    plan = (["feasible", "feasible", "boundary", "invariant", "objective"] if is_opt
            else ["feasible", "feasible", "boundary", "boundary", "invariant"])[: job.get("k", 5)]
    tests, examples = [], []
    for attempt in range(12):  # diverse feasible examples via random linear objectives over the outputs
        if len(examples) >= 3:
            break
        w = [rng.randint(-5, 5) for _ in var_items]
        obj = cp.sum([wi * x for wi, x in zip(w, var_items)]) if var_items else None
        st, s = solve(ref.constraints + [cp.any([x != v for x, v in zip(items, ex) if isinstance(x, Expression)])
                                         for ex in examples if var_items],
                      objective=obj, time_limit=min(T, 10), extra_vars=_vars_of_items(items))
        if st not in ("optimal", "feasible"):
            break
        examples.append([value_of(x) for x in items])
    for t in plan:
        if t == "feasible" and examples:
            ex = examples[len([x for x in tests if x["type"] == "feasible"]) % len(examples)]
            tests.append({"type": "feasible", "values": ex})
        elif t == "boundary" and examples:
            base = rng.choice(examples)
            for _ in range(40):
                v = list(base)
                idx = [i for i, x in enumerate(items) if isinstance(x, _NumVarImpl)]
                if not idx:
                    break
                for i in rng.sample(idx, min(len(idx), rng.choice([1, 1, 2]))):
                    x = items[i]
                    choices = [val for val in (v[i] - 1, v[i] + 1) if x.lb <= val <= x.ub]
                    if choices:
                        v[i] = rng.choice(choices)
                if v == base:
                    continue
                st, _ = solve(ref.constraints + bind(items, v), time_limit=min(T, 10))
                if st == "unsat":
                    viol = _violated_ref(ref, items, v, T)
                    tests.append({"type": "boundary", "values": v, "property": viol})
                    break
        elif t == "invariant" and ref.constraints:
            j = rng.randrange(len(ref.constraints))
            tests.append({"type": "invariant", "index": j, "property": _pretty(ref.constraints[j])})
        elif t == "objective" and is_opt and job.get("optimum") is not None:
            tests.append({"type": "objective", "optimum": job["optimum"],
                          "sense": "min" if ref.model.objective_is_min else "max"})
    return {"tests": tests}


def _violated_ref(ref, items, v, T) -> list[str]:
    from cpmpy.tools.explain import mus
    try:
        core = mus(soft=list(ref.constraints), hard=bind(items, v))
        return [_pretty(c) for c in core][:5]
    except Exception:  # noqa: BLE001
        return []


def describe_fn(cand, keys, values, T) -> list[dict]:
    """Candidate-side diagnoses for an assignment the candidate rejects: violated instantiated constraints
    (direct evaluation without auxiliaries, otherwise a deletion-based core over cid groups)."""
    items = cand.flat_outputs(keys)
    out = []
    for x, val in zip(items, values):
        if isinstance(x, _NumVarImpl) and not (x.lb <= val <= x.ub):
            out.append({"cid": "domain", "pred": f"{_pretty(x)} in [{x.lb},{x.ub}]", "obs": val})
    if out:
        return out
    from cpmpy.transformations.normalize import toplevel_list
    groups: dict[str, list] = {}
    if cand.cids:  # compiled IR: group the instantiated constraints by their stable cid
        for cid, cs in cand.cids.items():
            groups[cid] = toplevel_list(list(cs), merge_and=False)
    else:
        groups["model"] = list(cand.constraints)
    if not cand.has_aux(keys):
        solve(bind(items, values), time_limit=T, extra_vars=_vars_of_items(items))
        for cid, cs in groups.items():
            for c in cs:
                try:
                    if c.value() is False:
                        out.append({"cid": cid, "pred": _pretty(c), "obs": None})
                except Exception:  # noqa: BLE001
                    pass
        return out[:12]
    # greedy pruning over cid groups: drop groups whose removal keeps the mismatch
    hard = bind(items, values)
    core = list(groups)
    t0 = time.time()
    i = 0
    while i < len(core) and time.time() - t0 < 60:
        trial = core[:i] + core[i + 1:]
        st, _ = solve(hard + [c for g in trial for c in groups[g]], time_limit=min(T, 10))
        if st == "unsat":
            core = trial
        else:
            i += 1
    return [{"cid": g, "pred": "; ".join(_pretty(c) for c in groups[g][:3]), "obs": None} for g in core][:12]


def run_tests(job: dict) -> dict:
    T = job.get("timeout_s", 30)
    keys = job["keys"]
    try:
        cand = load_program(job["cand_code"], kind="cand", solve_cap=T)
    except ProgramError as e:
        return {"executable": False, "kind": "typeOrShapeMismatch" if e.kind == "runtime_error" else e.kind,
                "error": e.msg, "results": [False] * len(job["tests"])}
    if not set(keys) <= set(cand.outputs):
        return {"executable": False, "kind": "typeOrShapeMismatch",
                "error": f"outputs {sorted(cand.outputs)} must contain {keys}", "results": [False] * len(job["tests"])}
    ref = load_program(job["ref_code"], kind="ref", solve_cap=T)
    st, s = solve(cand.constraints, objective=cand.model.objective_ if cand.is_opt else None,
                  minimize=cand.model.objective_is_min if cand.is_opt else True, time_limit=T,
                  extra_vars=list(cand.output_variables()))
    sol = output_values(cand, keys) if st in ("optimal", "feasible") else None
    citems, ritems = cand.flat_outputs(keys), ref.flat_outputs(keys)
    shape_ok = all(_shape_of(cand.outputs[k]) == _shape_of(ref.outputs[k]) for k in keys)
    results, diags = [], []
    for t in job["tests"]:
        ok, d = True, None
        if not shape_ok:
            ok, d = False, {"kind": "typeOrShapeMismatch", "msg": "output shapes differ from the required format"}
        elif t["type"] == "feasible":
            st2, _ = solve(cand.constraints + bind(citems, t["values"]), time_limit=T)
            if st2 != "optimal" and st2 != "feasible":
                ok = False
                d = {"kind": "FN", "witness": _unflatten(t["values"], cand.outputs, keys),
                     "msg": "this assignment is a valid solution of the problem but the model rejects it",
                     "diagnoses": describe_fn(cand, keys, t["values"], T)}
        elif t["type"] == "boundary":
            st2, _ = solve(cand.constraints + bind(citems, t["values"]), time_limit=T)
            if st2 in ("optimal", "feasible"):
                ok = False
                d = {"kind": "FP", "witness": _unflatten(t["values"], cand.outputs, keys),
                     "msg": "this assignment violates the problem requirements but the model accepts it",
                     "violated_requirements": t.get("property", [])}
        elif t["type"] == "invariant":
            if sol is None:
                ok, d = False, {"kind": "no_solution", "msg": f"the model returns no solution (status {st})"}
            else:
                c = ref.constraints[t["index"]]
                st2, _ = solve([c] + bind(ritems, flatten_values(sol, keys)), time_limit=T)
                if st2 == "unsat":
                    ok = False
                    d = {"kind": "invariant", "witness": sol, "msg": "the returned solution violates a required "
                         "property", "violated_requirements": [t["property"]]}
        elif t["type"] == "objective":
            if sol is None:
                ok, d = False, {"kind": "no_solution", "msg": f"the model returns no solution (status {st})"}
            else:
                fix = bind(ritems, flatten_values(sol, keys))
                st2, s2 = solve(ref.constraints + fix, objective=ref.model.objective_,
                                minimize=ref.model.objective_is_min, time_limit=T)
                val = int(s2.objective_value()) if st2 == "optimal" else None
                if val is None or val != t["optimum"]:
                    ok = False
                    d = {"kind": "objective", "witness": sol, "msg": f"the returned solution has objective value "
                         f"{val} but the optimal value is {t['optimum']} ({t['sense']})"}
        results.append(ok)
        diags.append(d)
    return {"executable": True, "status": st, "solution": sol, "results": results, "diagnoses": diags}


def _shape_of(x):
    return [_shape_of(e) for e in x] if isinstance(x, list) else 0


def oracle_verify(job: dict) -> dict:
    """Oracle mode: E2 (+E1) against the reference with reduced budgets; returns the first witness."""
    T = job.get("timeout_s", 30)
    cfg = dict(timeout_s=T, enum_solution_limit=job.get("limit", 5000), enum_timeout_s=job.get("enum_timeout_s", 60))
    keys = job["keys"]
    try:
        cand = load_program(job["cand_code"], kind="cand", solve_cap=T)
    except ProgramError as e:
        return {"pass": False, "executable": False, "kind": "typeOrShapeMismatch", "error": e.msg}
    if not set(keys) <= set(cand.outputs):
        return {"pass": False, "executable": False, "kind": "typeOrShapeMismatch", "error": "outputs"}
    ref = load_program(job["ref_code"], kind="ref", solve_cap=T)
    if any(_shape_of(cand.outputs[k]) != _shape_of(ref.outputs[k]) for k in keys):
        return {"pass": False, "executable": True, "kind": "typeOrShapeMismatch", "error": "output shapes"}
    fp = check_direction(cand, ref, keys, cfg)
    if fp.get("found"):
        from rwm.csp.equivalence import explain_witness
        return {"pass": False, "executable": True, "kind": "FP",
                "witness": _unflatten(fp["witness"], cand.outputs, keys),
                "violated_requirements": explain_witness(ref, keys, fp["witness"])}
    fn = check_direction(ref, cand, keys, cfg)
    if fn.get("found"):
        return {"pass": False, "executable": True, "kind": "FN", "witness": _unflatten(fn["witness"], cand.outputs,
                                                                                         keys),
                "diagnoses": describe_fn(cand, keys, fn["witness"], T)}
    if ref.is_opt:
        if not cand.is_opt or (cand.model.objective_is_min != ref.model.objective_is_min):
            return {"pass": False, "executable": True, "kind": "objective",
                    "msg": "objective sense mismatch or missing objective"}
        f_ref = job.get("optimum")
        _, f_c = optimum(cand, T)
        if f_c is not None and f_ref is not None:
            o = check_direction(cand, ref, keys, cfg, extra_A=[cand.model.objective_ == f_c],
                                extra_B=[ref.model.objective_ == f_ref])
            if o.get("found"):
                return {"pass": False, "executable": True, "kind": "objective",
                        "witness": _unflatten(o["witness"], cand.outputs, keys),
                        "msg": "this solution is optimal for the model but not optimal for the problem"}
    undecided = None in (fp.get("found"), fn.get("found"))
    return {"pass": not undecided, "executable": True, "kind": "undecided" if undecided else "pass"}
