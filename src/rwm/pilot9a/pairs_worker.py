"""Phase 9a pilot, sandbox entry: witnesses from the disagreement of two candidate programs, with ground truth.

Pairwise directed E2 checks (and E1 on optimisation problems) between two candidates A and B use the existing
checker with the candidates in both roles. Up to `w` distinct witnesses are extracted per direction (each found
witness is blocked in A and the direction is re-queried). Every witness is then labelled with ground truth from the
reference (feasibility, optimality, reference objective value). The reference is used ONLY for this ground truth:
the WARD method itself never sees it.
"""
from __future__ import annotations

import time

import cpmpy as cp
from cpmpy.expressions.core import Expression

from rwm.csp.equivalence import check_direction, explain_witness, member, optimum
from rwm.csp.program import Program, ProgramError, bind, load_program, same_shape, solve


def nest(template, flat: list, pos: list | None = None):
    """Rebuild the nested output structure of `template` (an outputs entry) from flat values."""
    pos = pos if pos is not None else [0]
    if isinstance(template, list):
        return [nest(t, flat, pos) for t in template]
    v = flat[pos[0]]
    pos[0] += 1
    return v


def structured(P: Program, keys, flat: list) -> dict:
    pos = [0]
    return {k: nest(P.outputs[k], flat, pos) for k in keys}


def _block(P: Program, keys, w: list):
    items = P.flat_outputs(keys)
    lits = [x != int(v) for x, v in zip(items, w) if isinstance(x, Expression)]
    return cp.any(lits) if lits else None


def _witnesses(A: Program, B: Program, keys, cfg, w: int, extra_A=(), extra_B=()) -> tuple[list, str]:
    """Up to w witnesses of pi(S_A) \\ pi(S_B) (under the extra constraints). Returns (witnesses, evidence)."""
    found, blocks, evidence = [], [], "certified"
    for _ in range(w):
        d = check_direction(A, B, keys, cfg, extra_A=list(extra_A) + blocks, extra_B=extra_B)
        if d["found"] is True:
            found.append(d["witness"])
            b = _block(A, keys, d["witness"])
            if b is None:
                break
            blocks.append(b)
        else:
            if d["found"] is None:
                evidence = d["evidence"]
            break
    return found, evidence


def ref_objective_at(R: Program, keys, y: list, timeout: float) -> int | None:
    """Best reference objective value reachable with outputs fixed to y (None if infeasible / unknown)."""
    st, s = solve(list(R.constraints) + bind(R.flat_outputs(keys), y), objective=R.model.objective_,
                  minimize=R.model.objective_is_min, time_limit=timeout)
    return int(s.objective_value()) if st == "optimal" else None


def _truth(R: Program, keys, y: list, f_ref, T: float) -> dict:
    feas = member(R, keys, y, timeout=T)
    out = {"ref_feasible": feas}
    if R.is_opt:
        out["ref_objective"] = ref_objective_at(R, keys, y, T) if feas else None
        out["ref_optimal"] = (out["ref_objective"] == f_ref) if (feas and f_ref is not None
                                                                  and out["ref_objective"] is not None) else (
            False if feas is False else None)
    return out


def pair_witnesses(job: dict) -> dict:
    cfg, keys, w = job["cfg"], job["keys"], job.get("w", 3)
    T = cfg.get("timeout_s", 30)
    t0 = time.time()
    try:
        A = load_program(job["code_a"], kind="cand", solve_cap=T)
        B = load_program(job["code_b"], kind="cand", solve_cap=T)
    except ProgramError as e:
        return {"error": f"load:{e.kind}"}
    if not same_shape(A, B, keys):
        return {"error": "shape_mismatch"}
    R = load_program(job["ref_code"], kind="ref", solve_cap=T)
    f_ref = job.get("ref_optimum")
    out: dict = {"directions": []}
    # ---- E2 directions
    for name, X, Y in (("a_not_b", A, B), ("b_not_a", B, A)):
        ws, ev = _witnesses(X, Y, keys, cfg, w)
        out["directions"].append({"level": "E2", "dir": name, "evidence": ev, "witnesses": [
            {"y": y, "values": structured(X, keys, y), "truth": _truth(R, keys, y, f_ref, T),
             "violated_in_other": explain_witness(Y, keys, y)} for y in ws]})
    # ---- E1 directions (both candidates optimise)
    if R.is_opt and A.is_opt and B.is_opt:
        sa, fa = optimum(A, T)
        sb, fb = optimum(B, T)
        out["opt_a"], out["opt_b"] = fa, fb
        if fa is not None and fb is not None:
            xa, xb = [A.model.objective_ == fa], [B.model.objective_ == fb]
            # one optimal solution of each candidate (the comparison partner for pairwise questions)
            partner = {}
            for nm, P, x in (("a", A, xa), ("b", B, xb)):
                st, _ = solve(list(P.constraints) + x, time_limit=T, extra_vars=list(P.output_variables()))
                partner[nm] = [v for v in _vals(P, keys)] if st in ("optimal", "feasible") else None
            for name, X, Y, ex, ey, other in (("a_not_b", A, B, xa, xb, "b"), ("b_not_a", B, A, xb, xa, "a")):
                ws, ev = _witnesses(X, Y, keys, cfg, w, extra_A=ex, extra_B=ey)
                p = partner[other]
                out["directions"].append({"level": "E1", "dir": name, "evidence": ev, "witnesses": [
                    {"y": y, "values": structured(X, keys, y), "truth": _truth(R, keys, y, f_ref, T),
                     "partner": p, "partner_values": structured(X, keys, p) if p else None,
                     "partner_truth": _truth(R, keys, p, f_ref, T) if p else None} for y in ws]})
    out["seconds"] = round(time.time() - t0, 2)
    return out


def _vals(P: Program, keys) -> list:
    from rwm.csp.program import value_of
    return [value_of(x) for x in P.flat_outputs(keys)]


def explain_ref(job: dict) -> dict:
    """Reference constraints (or declared domains) violated by a witness: is the ground-truth label domain-only?"""
    T = job.get("timeout_s", 30)
    R = load_program(job["ref_code"], kind="ref", solve_cap=T)
    return {"violated": explain_witness(R, job["keys"], job["y"])}


def truth_points(job: dict) -> dict:
    """Ground truth (reference feasibility / optimality) for a list of projected points; analysis only."""
    T = job.get("timeout_s", 30)
    R = load_program(job["ref_code"], kind="ref", solve_cap=T)
    return {"truth": [_truth(R, job["keys"], y, job.get("ref_optimum"), T) for y in job["points"]]}
