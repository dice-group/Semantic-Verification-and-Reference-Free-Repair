"""Sandbox entry points for CSP: reference checking and full candidate evaluation (E0, E2, E1, E3, multi-instance)."""
from __future__ import annotations

import re
import time
import traceback

from rwm.csp.answer_check import e0
from rwm.csp.equivalence import (_link, check_direction, e3_search, explain_witness, optimum, projected_count)
from rwm.csp.program import Program, ProgramError, load_program, output_values, same_shape, shape_of, solve
from cpmpy.expressions.variables import _NumVarImpl

from rwm.csp.relation import evidence, relation


def check_reference(job: dict) -> dict:
    """Load a normalized reference, solve it (to optimality if needed), report its outputs and structure."""
    t0 = time.time()
    try:
        ref = load_program(job["code"], data=job.get("data"), kind="ref", solve_cap=job.get("timeout", 120))
    except ProgramError as e:
        return {"ok": False, "error": e.kind, "msg": e.msg}
    keys = job["keys"]
    if set(ref.outputs) != set(keys):
        return {"ok": False, "error": "keys", "msg": f"{sorted(ref.outputs)} vs {sorted(keys)}"}
    st, s = solve(ref.constraints, objective=ref.model.objective_ if ref.is_opt else None,
                  minimize=ref.model.objective_is_min if ref.is_opt else True,
                  time_limit=job.get("timeout", 120), extra_vars=list(ref.output_variables()))
    info = {"ok": st in ("optimal", "feasible") and (st == "optimal" or not ref.is_opt), "status": st,
            "is_opt": ref.is_opt, "sense": ("min" if ref.model.objective_is_min else "max") if ref.is_opt else None,
            "optimum": int(s.objective_value()) if ref.is_opt and st == "optimal" else None,
            "values": output_values(ref) if st in ("optimal", "feasible") else None,
            "shapes": {k: shape_of(v) for k, v in ref.outputs.items()}, "has_aux": ref.has_aux(),
            "n_constraints": len(ref.constraints), "n_vars": len(ref.variables()),
            "seconds": round(time.time() - t0, 2)}
    if not info["ok"]:
        info["error"] = "reference_" + st
    return info


def _solve_candidate(cand: Program, timeout: float) -> tuple[str, dict | None, int | None]:
    try:
        return _solve_candidate_inner(cand, timeout)
    except Exception as e:  # noqa: BLE001  (e.g. domains outside the solver's integer range)
        return "solver_error", None, None


def _solve_candidate_inner(cand: Program, timeout: float):
    st, s = solve(cand.constraints, objective=cand.model.objective_ if cand.is_opt else None,
                  minimize=cand.model.objective_is_min if cand.is_opt else True, time_limit=timeout,
                  extra_vars=list(cand.output_variables()))
    if st in ("optimal", "feasible"):
        return st, output_values(cand), (int(s.objective_value()) if cand.is_opt else None)
    return st, None, None


def evaluate(job: dict) -> dict:
    cfg = job["cfg"]
    T = cfg.get("timeout_s", 30)
    keys = job["keys"]
    res: dict = {"timing": {}}
    t0 = time.time()
    # ---- execute candidate
    try:
        cand = load_program(job["cand_code"], kind="cand", solve_cap=T)
    except ProgramError as e:
        res.update(executable=False, exec_error=e.kind, exec_msg=e.msg, e0={"correct": False, "reason": e.kind})
        return res
    res["executable"] = True
    if not set(keys) <= set(cand.outputs):  # extra keys are ignored
        res["contract_ok"] = False
        res["e0"] = {"correct": False, "reason": "wrong_output_keys",
                     "detail": f"got {sorted(cand.outputs)} expected {sorted(keys)}"}
        return res
    res["contract_ok"] = True
    st, values, obj = _solve_candidate(cand, T)
    res.update(cand_status=st, cand_values=values, cand_objective=obj, cand_is_opt=cand.is_opt,
               cand_has_aux=cand.has_aux(), cand_n_constraints=len(cand.constraints))
    res["timing"]["candidate"] = round(time.time() - t0, 2)
    # ---- E0
    ref = load_program(job["ref_code"], kind="ref", solve_cap=T)
    t1 = time.time()
    res["e0"] = e0(ref, keys, values, st, job.get("ref_optimum"), T)
    res["timing"]["e0"] = round(time.time() - t1, 2)
    # ---- multi-instance lens (DCP-Bench-Open hidden instances)
    if job.get("extra_instances"):
        res["multi"] = [_other_instance(job, inst, keys, T) for inst in job["extra_instances"]]
    # ---- semantic levels (only for answer-correct artifacts unless forced)
    if job.get("semantic") and (res["e0"]["correct"] or job.get("force_semantic")):
        try:
            res["semantic"] = _semantic(cand, ref, keys, job, cfg)
        except Exception as e:  # noqa: BLE001
            res["semantic"] = {"error": f"{type(e).__name__}: {e}", "trace": traceback.format_exc()[-1500:],
                               "relation": "inconclusive", "evidence": "inconclusive"}
    res["timing"]["total"] = round(time.time() - t0, 2)
    return res


ORDERING = re.compile(r"^\(?[\w\[\], ]+\)?\s*[<>]=?\s*\(?[\w\[\], ]+\)?$|^(increasing|decreasing|strictly_increasing|"
                      r"strictly_decreasing|lex\w*)\(")


def _sensitivity(cand: Program, ref: Program, keys, cfg, out) -> dict:
    """Sensitivity flags for the audit/analysis (never change the verdict):
    - domain_only: the models agree once every output is restricted to the common box of both models' declared
      output domains (the difference stems only from bounds such as arbitrary big-M upper bounds);
    - fp/fn_ordering_only: every violated constraint listed for a witness is a plain ordering between outputs
      (typical of symmetry breaking)."""
    from rwm.csp.equivalence import _vars_of_items
    res = {}
    a_items, b_items = cand.flat_outputs(keys), ref.flat_outputs(keys)
    box_a, box_b = [], []
    for a, b in zip(a_items, b_items):
        if isinstance(a, _NumVarImpl) and isinstance(b, _NumVarImpl):
            lo, hi = max(a.lb, b.lb), min(a.ub, b.ub)
            box_a += [a >= lo, a <= hi]
            box_b += [b >= lo, b <= hi]
    if box_a:
        small = dict(cfg, enum_timeout_s=min(60, cfg.get("enum_timeout_s", 300)))
        bfp = check_direction(cand, ref, keys, small, extra_A=box_a, extra_B=box_b)
        bfn = check_direction(ref, cand, keys, small, extra_A=box_b, extra_B=box_a)
        res["domain_only"] = (bfp["found"] is False and bfn["found"] is False) if None not in (
            bfp["found"], bfn["found"]) else None
    for side in ("fp", "fn"):
        v = out.get(f"{side}_violated")
        if v:
            res[f"{side}_ordering_only"] = all(ORDERING.search(x.strip()) for x in v)
    return res


def _other_instance(job, inst, keys, T) -> dict:
    out = {}
    try:
        ref = load_program(job["ref_code"], data=inst, kind="ref", solve_cap=T)
    except ProgramError as e:
        return {"status": "reference_error", "msg": e.msg}
    rst, ropt = optimum(ref, max(T, 60)) if ref.is_opt else (None, None)
    if ref.is_opt and ropt is None:
        return {"status": "reference_timeout"}
    try:
        cand = load_program(job["cand_code"], data=inst, kind="cand", solve_cap=T)
    except ProgramError as e:
        return {"status": "candidate_error", "kind": e.kind, "correct": False}
    if not set(keys) <= set(cand.outputs):
        return {"status": "candidate_contract", "correct": False}
    st, values, _ = _solve_candidate(cand, T)
    r = e0(ref, keys, values, st, ropt, T)
    if st == "unsat":  # hidden instances are not guaranteed satisfiable: compare with the reference status
        rs, _ = solve(ref.constraints, time_limit=T)
        r = {"correct": rs == "unsat", "reason": "both_unsat" if rs == "unsat" else "candidate_unsat"}
    out.update(status="ok", correct=r["correct"], reason=r["reason"], cand_status=st)
    return out


def _semantic(cand: Program, ref: Program, keys, job, cfg) -> dict:
    T = cfg.get("timeout_s", 30)
    out: dict = {}
    if not same_shape(cand, ref, keys):
        return {"relation": "inconclusive", "evidence": "inconclusive", "error": "shape_mismatch"}
    t0 = time.time()
    st, _ = solve(cand.constraints, time_limit=T)
    if st == "unsat":
        return {"relation": "empty_candidate", "evidence": "certified"}
    # ---- E2: feasible-set equivalence on outputs
    fp = check_direction(cand, ref, keys, cfg, force_enum=job.get("force_enum", False))
    fn = check_direction(ref, cand, keys, cfg, force_enum=job.get("force_enum", False))
    out["fp"], out["fn"] = dict(fp), dict(fn)
    out["e2"] = (fp["found"] is False and fn["found"] is False) if None not in (fp["found"], fn["found"]) else (
        False if True in (fp["found"], fn["found"]) else None)
    out["timing_e2"] = round(time.time() - t0, 2)
    # witness explanations: FP -> violated reference constraints, FN -> violated candidate constraints
    if fp.get("found"):
        out["fp_violated"] = explain_witness(ref, keys, fp["witness"])
    if fn.get("found"):
        out["fn_violated"] = explain_witness(cand, keys, fn["witness"])
    # graded distance when both sides are enumerable
    if out["e2"] is False and job.get("counts", True):
        small = dict(cfg, enum_timeout_s=min(60, cfg.get("enum_timeout_s", 300)))
        nc, nr = projected_count(cand, keys, small), projected_count(ref, keys, small)
        ni = None
        if nc is not None and nr is not None:
            ni = projected_count(cand, keys, small, extra_A=list(ref.constraints) + _link(cand.flat_outputs(keys), ref.flat_outputs(keys)))
        out["counts"] = {"cand": nc, "ref": nr, "inter": ni,
                         "jaccard": (ni / (nc + nr - ni)) if None not in (nc, nr, ni) and (nc + nr - ni) else None}
    # ---- E1: optimal-set equivalence (optimisation problems)
    is_opt = ref.is_opt
    e1 = None
    if is_opt:
        f_ref = job.get("ref_optimum")
        cst, f_cand = optimum(cand, T) if cand.is_opt else ("none", None)
        out["cand_optimum"] = f_cand
        if f_ref is not None and (not cand.is_opt or f_cand is not None):
            xa = [cand.model.objective_ == f_cand] if cand.is_opt else []
            xb = [ref.model.objective_ == f_ref]
            o_fp = check_direction(cand, ref, keys, cfg, extra_A=xa, extra_B=xb)
            o_fn = check_direction(ref, cand, keys, cfg, extra_A=xb, extra_B=xa)
            out["e1_fp"], out["e1_fn"] = dict(o_fp), dict(o_fn)
            if True in (o_fp["found"], o_fn["found"]):
                e1 = False
            elif o_fp["found"] is False and o_fn["found"] is False:
                e1 = True
        out["e1"] = e1
        # ---- E3 (bounded): objective-order agreement on pi(S_ref)
        if cand.is_opt and job.get("e3", True):
            try:
                R1 = load_program(job["ref_code"], kind="ref", solve_cap=T)
                R2 = load_program(job["ref_code"], kind="ref", solve_cap=T)
                C1 = load_program(job["cand_code"], kind="cand", solve_cap=T)
                C2 = load_program(job["cand_code"], kind="cand", solve_cap=T)
                out["e3"] = e3_search(R1, R2, C1, C2, keys, T)
            except Exception as e:  # noqa: BLE001
                out["e3"] = {"found": None, "evidence": "bounded", "error": str(e)[:300]}
    out["relation"] = relation(fp, fn, False, e1, is_opt)
    out["evidence"] = evidence(fp, fn)
    if out["e2"] is False:
        out.update(_sensitivity(cand, ref, keys, cfg, out))
    out["timing"] = round(time.time() - t0, 2)
    return out


def run_original(job: dict) -> dict:
    """Execute an original benchmark file and return the last JSON object it prints (self-consistency check)."""
    import contextlib
    import io
    import json as _json
    buf = io.StringIO()
    ns = {"__name__": "__main__"}
    try:
        with contextlib.redirect_stdout(buf):
            exec(compile(job["source"], "<original>", "exec"), ns)
    except SystemExit:
        pass
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"{type(e).__name__}: {e}"[:500]}
    lines = buf.getvalue().strip().splitlines()
    for i in reversed(range(len(lines))):  # last JSON object, possibly pretty-printed over several lines
        if lines[i].lstrip().startswith("{"):
            try:
                obj = _json.loads("\n".join(lines[i:]))
                if isinstance(obj, dict):
                    return {"ok": True, "solution": obj}
            except Exception:
                continue
    return {"ok": False, "error": "no JSON output", "stdout": buf.getvalue()[-500:]}


def execute(job: dict) -> dict:
    """Reference-free execution of a candidate (the executor S used inside repair pipelines)."""
    T = job.get("timeout_s", 30)
    try:
        cand = load_program(job["code"], kind="cand", solve_cap=T)
    except ProgramError as e:
        return {"executable": False, "error_kind": e.kind, "error": e.msg}
    keys = job.get("keys")
    out = {"executable": True, "keys": sorted(cand.outputs), "is_opt": cand.is_opt,
           "sense": ("min" if cand.model.objective_is_min else "max") if cand.is_opt else None,
           "n_constraints": len(cand.constraints), "has_aux": cand.has_aux()}
    if keys is not None and not set(keys) <= set(cand.outputs):
        out["contract_error"] = f"outputs keys {sorted(cand.outputs)} differ from required {sorted(keys)}"
    st, values, obj = _solve_candidate(cand, T)
    out.update(status=st, values=values, objective=obj)
    return out


def unsat_core(job: dict) -> dict:
    """DRAGO solver probe on an UNSAT candidate: deletion-based MUS over its top-level constraints (reference-free)."""
    import re as _re
    T = job.get("probe_timeout_s", 10)
    budget = job.get("budget_s", 90)
    try:
        cand = load_program(job["code"], kind="cand", solve_cap=T)
    except ProgramError as e:
        return {"error": e.kind}
    cons = list(cand.constraints)
    st, _ = solve(cons, time_limit=T)
    if st != "unsat":
        return {"status": st}
    if len(cons) > 400:  # group into blocks to keep the probe bounded
        size = (len(cons) + 399) // 400
        groups = [cons[i:i + size] for i in range(0, len(cons), size)]
    else:
        groups = [[c] for c in cons]
    t0 = time.time()
    core = list(range(len(groups)))
    i = 0
    while i < len(core) and time.time() - t0 < budget:
        trial = core[:i] + core[i + 1:]
        st, _ = solve([c for g in trial for c in groups[g]], time_limit=T)
        if st == "unsat":
            core = trial
        else:
            i += 1
    pretty = lambda c: _re.sub(r"\bcand\d+_\d+__", "", str(c))[:300]
    return {"status": "unsat", "core": [pretty(c) for g in core for c in groups[g]][:25], "n_core": len(core),
            "complete": time.time() - t0 < budget, "n_constraints": len(cons)}
