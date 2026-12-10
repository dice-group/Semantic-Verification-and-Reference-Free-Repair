"""WARD sandbox entry points (reference-free). Every job receives candidate programs only.

  diff_pair     witnesses of pi(S_A) \\ pi(S_B) and pi(S_B) \\ pi(S_A), with the constraints each witness violates in
                the model that rejects it
  members       membership of concrete projected points in pi(S_M)
  edit_regions  points of Rem = pi(S_M) \\ pi(S_M') and Add = pi(S_M') \\ pi(S_M), excluding known points
"""
from __future__ import annotations

import time

import cpmpy as cp
from cpmpy.expressions.core import Expression

from rwm.csp.equivalence import check_direction, explain_witness, member
from rwm.csp.program import Program, ProgramError, load_program, same_shape, solve


def nest(template, flat: list, pos: list):
    if isinstance(template, list):
        return [nest(t, flat, pos) for t in template]
    v = flat[pos[0]]
    pos[0] += 1
    return v


def structured(P: Program, keys, flat: list) -> dict:
    pos = [0]
    return {k: nest(P.outputs[k], flat, pos) for k in keys}


def block(P: Program, keys, y: list):
    """Constraint excluding the projected point y from P (None if P's outputs are all constants)."""
    lits = [x != int(v) for x, v in zip(P.flat_outputs(keys), y) if isinstance(x, Expression)]
    return cp.any(lits) if lits else None


def witnesses(A: Program, B: Program, keys, cfg, w: int, exclude=()) -> tuple[list, str]:
    """Up to w distinct points of pi(S_A) \\ pi(S_B), never returning a point of `exclude`."""
    blocks = [b for b in (block(A, keys, y) for y in exclude) if b is not None]
    found, evidence = [], "certified"
    for _ in range(w):
        d = check_direction(A, B, keys, cfg, extra_A=blocks)
        if d["found"] is not True:
            if d["found"] is None:
                evidence = d["evidence"]
            break
        found.append(d["witness"])
        b = block(A, keys, d["witness"])
        if b is None:
            break
        blocks.append(b)
    return found, evidence


def _load(code: str, T: float) -> Program:
    return load_program(code, kind="cand", solve_cap=T)


def diff_pair(job: dict) -> dict:
    cfg, keys = job["cfg"], job["keys"]
    T = cfg.get("timeout_s", 30)
    t0 = time.time()
    try:
        A, B = _load(job["code_a"], T), _load(job["code_b"], T)
    except ProgramError as e:
        return {"error": f"load:{e.kind}"}
    if not same_shape(A, B, keys):
        return {"error": "shape_mismatch"}
    out = {"directions": []}
    for name, X, Y in (("a_not_b", A, B), ("b_not_a", B, A)):
        ws, ev = witnesses(X, Y, keys, cfg, job.get("w", 3))
        out["directions"].append({"dir": name, "evidence": ev, "witnesses": [
            {"y": y, "values": structured(X, keys, y), "violated": explain_witness(Y, keys, y)} for y in ws]})
    out["seconds"] = round(time.time() - t0, 2)
    return out


def members(job: dict) -> dict:
    T = job.get("timeout_s", 30)
    try:
        M = _load(job["code"], T)
    except ProgramError as e:
        return {"error": f"load:{e.kind}"}
    keys = job["keys"]
    if not set(keys) <= set(M.outputs):
        return {"error": "contract"}
    n = len(M.flat_outputs(keys))
    return {"member": [member(M, keys, y, timeout=T) if len(y) == n else False for y in job["points"]]}


def edit_regions(job: dict) -> dict:
    """Rem and Add between M (current) and M2 (patched), each up to c points, excluding known adjudicated points."""
    cfg, keys = job["cfg"], job["keys"]
    T = cfg.get("timeout_s", 30)
    try:
        M, M2 = _load(job["code"], T), _load(job["code_new"], T)
    except ProgramError as e:
        return {"error": f"load:{e.kind}"}
    if not same_shape(M, M2, keys):
        return {"error": "shape_mismatch"}
    out = {}
    for name, X, Y, excl in (("rem", M, M2, job.get("exclude_rem", [])), ("add", M2, M, job.get("exclude_add", []))):
        any_pt, ev = witnesses(X, Y, keys, cfg, 1)  # is the region non-empty at all?
        pts, ev2 = witnesses(X, Y, keys, cfg, job.get("c", 3), exclude=excl)
        out[name] = {"nonempty": True if any_pt else (False if ev == "certified" else None), "evidence": ev,
                     "points": [{"y": y, "values": structured(X, keys, y)} for y in pts], "evidence_excl": ev2}
    return out


def status(job: dict) -> dict:
    """Execute a candidate: contract check and solver status (no reference)."""
    T = job.get("timeout_s", 30)
    try:
        M = _load(job["code"], T)
    except ProgramError as e:
        return {"ok": False, "error": e.kind, "msg": e.msg[:800]}
    if not set(job["keys"]) <= set(M.outputs):
        return {"ok": False, "error": "contract", "msg": f"outputs {sorted(M.outputs)}"}
    st, _ = solve(M.constraints, time_limit=T)
    return {"ok": True, "status": st, "is_opt": M.is_opt}
