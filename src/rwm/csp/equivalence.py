"""Projection-based semantic equivalence for CPMpy models (E2, E1, E3). Runs inside the sandbox.

Direction "find x in A \\ B" over the projected output vector:
  * direct mode (certified): when B has no auxiliary variables (outputs are plain variables and B's constraints only
    mention output variables). One query: A's constraints, A-outputs linked to B-outputs, and the disjunction of
    the negated B constraints (reification); plus a separate query for A-values outside B's variable domains.
  * enumeration mode (CEGAR-style): solve A, read the projected vector v, test membership of v in B (B + outputs==v),
    block v in A, repeat. Completing the enumeration certifies; hitting the solution or time limit gives `bounded`.
"""
from __future__ import annotations

import time

import cpmpy as cp
from cpmpy.expressions.core import Expression
from cpmpy.expressions.variables import _NumVarImpl

from rwm.csp.program import SOLVER_OPTS, Program, bind, solve, status_str, value_of


class Direction(dict):
    """{"found": bool|None, "evidence": certified|bounded|inconclusive, "mode": direct|enumeration,
    "witness": [...]|None, "count": int|None (size of projected A when enumeration completed)}"""


def _negated_constraints(prog: Program):
    return cp.any([~c for c in prog.constraints]) if prog.constraints else cp.BoolVal(False)


def _domain_violation(a_items: list, b_items: list):
    viol = []
    for a, b in zip(a_items, b_items):
        if isinstance(b, _NumVarImpl):
            viol.append((a < b.lb) | (a > b.ub)) if isinstance(a, Expression) else (
                viol.append(cp.BoolVal(not (b.lb <= int(a) <= b.ub))))
    return viol


def _link(a_items: list, b_items: list) -> list:
    out = []
    for a, b in zip(a_items, b_items):
        if isinstance(a, Expression) or isinstance(b, Expression):
            out.append(a == b)
        elif int(a) != int(b):
            out.append(cp.BoolVal(False))
    return out


def _vars_of_items(items):
    return [x for x in items if isinstance(x, _NumVarImpl)]


def direct(A: Program, B: Program, keys, extra_A=(), extra_B=(), timeout: float = 30.0) -> Direction:
    a_items, b_items = A.flat_outputs(keys), B.flat_outputs(keys)
    a_cons = list(A.constraints) + list(extra_A)
    # (1) values outside B's declared domains
    dom = _domain_violation(a_items, b_items)
    unknown = False
    if dom:
        st, s = solve(a_cons + [cp.any(dom)], time_limit=timeout, extra_vars=_vars_of_items(a_items))
        if st in ("optimal", "feasible"):
            return Direction(found=True, evidence="certified", mode="direct",
                             witness=[value_of(x) for x in a_items], witness_kind="domain")
        unknown |= st == "unknown"
    # (2) some B constraint violated
    b_cons = list(B.constraints) + list(extra_B)
    neg = cp.any([~c for c in b_cons]) if b_cons else cp.BoolVal(False)
    st, s = solve(a_cons + _link(a_items, b_items) + [neg], time_limit=timeout,
                  extra_vars=_vars_of_items(a_items) + _vars_of_items(b_items))
    if st in ("optimal", "feasible"):
        return Direction(found=True, evidence="certified", mode="direct",
                         witness=[value_of(x) for x in a_items], witness_kind="constraint")
    if st == "unknown" or unknown:
        return Direction(found=None, evidence="inconclusive", mode="direct", witness=None)
    return Direction(found=False, evidence="certified", mode="direct", witness=None)


def member(B: Program, keys, values: list, extra_B=(), timeout: float = 30.0) -> bool | None:
    b_items = B.flat_outputs(keys)
    st, _ = solve(list(B.constraints) + list(extra_B) + bind(b_items, values), time_limit=timeout)
    return {"unsat": False, "unknown": None}.get(st, True)


def _enum_chunks(A: Program, keys, extra_A, budget_s: float, limit: int, chunk: int = 1000):
    """Yield (new_projected_vectors, exhausted) chunks of pi(S_A) using CP-SAT native enumeration plus blocking
    clauses on already-seen projections. `exhausted` is True when the last chunk completed the enumeration."""
    a_items = A.flat_outputs(keys)
    a_vars = _vars_of_items(a_items)
    expr_items = [x for x in a_items if isinstance(x, Expression)]
    s = cp.SolverLookup.get("ortools", cp.Model(list(A.constraints) + list(extra_A) + [v >= v.lb for v in a_vars]))
    deadline = time.time() + budget_s
    seen: set = set()
    while True:
        left = deadline - time.time()
        if left <= 0:
            yield [], None  # time budget exhausted
            return
        new: list = []

        def cb():
            v = tuple(value_of(x) for x in a_items)
            if v not in seen:
                seen.add(v)
                new.append(list(v))
        n = s.solveAll(display=cb, solution_limit=chunk, time_limit=left, **SOLVER_OPTS)
        st = s.status().exitstatus
        from cpmpy.solvers.solver_interface import ExitStatus
        exhausted = (n < chunk and st in (ExitStatus.OPTIMAL, ExitStatus.UNSATISFIABLE)) or not expr_items
        if n == 0 and st not in (ExitStatus.OPTIMAL, ExitStatus.UNSATISFIABLE):
            yield [], None  # could not decide within the time limit
            return
        yield new, exhausted
        if exhausted or len(seen) >= limit:
            return
        for v in new:
            s += cp.any([x != val for x, val in zip(a_items, v) if isinstance(x, Expression)])


def enumerate_direction(A: Program, B: Program, keys, extra_A=(), extra_B=(), limit: int = 20000,
                        budget_s: float = 300.0, timeout: float = 30.0) -> Direction:
    t0 = time.time()
    count, member_unknown = 0, 0
    for new, exhausted in _enum_chunks(A, keys, extra_A, budget_s, limit):
        for v in new:
            mem = member(B, keys, v, extra_B, timeout=min(timeout, max(1.0, budget_s - (time.time() - t0))))
            if mem is False:
                return Direction(found=True, evidence="certified", mode="enumeration", witness=v,
                                 witness_kind="membership", explored=count + 1)
            member_unknown += mem is None
            count += 1
            if time.time() - t0 > budget_s:
                return Direction(found=None, evidence="bounded", mode="enumeration", witness=None, count=None,
                                 explored=count, stop="time")
        if exhausted is None:
            return Direction(found=None, evidence="bounded", mode="enumeration", witness=None, count=None,
                             explored=count, stop="time")
        if exhausted:
            ok = member_unknown == 0
            return Direction(found=False if ok else None, evidence="certified" if ok else "bounded",
                             mode="enumeration", witness=None, count=count, explored=count,
                             member_unknown=member_unknown)
        if count >= limit:
            return Direction(found=None, evidence="bounded", mode="enumeration", witness=None, count=None,
                             explored=count, stop="limit")
    return Direction(found=None, evidence="bounded", mode="enumeration", witness=None, count=None, explored=count,
                     stop="time")


def check_direction(A: Program, B: Program, keys, cfg: dict, extra_A=(), extra_B=(), force_enum=False) -> Direction:
    timeout = cfg.get("timeout_s", 30)
    if not force_enum and not B.has_aux(keys) and not extra_B_has_aux(B, extra_B, keys):
        d = direct(A, B, keys, extra_A, extra_B, timeout=timeout)
        if d["evidence"] != "inconclusive":
            return d
    return enumerate_direction(A, B, keys, extra_A, extra_B, limit=cfg.get("enum_solution_limit", 20000),
                               budget_s=cfg.get("enum_timeout_s", 300), timeout=timeout)


def extra_B_has_aux(B: Program, extra_B, keys=None) -> bool:
    from cpmpy.transformations.get_variables import get_variables
    return bool(extra_B) and not set(get_variables(list(extra_B))) <= B.output_variables(keys)


def projected_count(A: Program, keys, cfg: dict, extra_A=()) -> int | None:
    """|pi(S_A)| by enumeration (None if limits hit)."""
    n = 0
    limit = cfg.get("enum_solution_limit", 20000)
    for new, exhausted in _enum_chunks(A, keys, extra_A, cfg.get("enum_timeout_s", 300), limit):
        n += len(new)
        if exhausted is None or (n >= limit and not exhausted):
            return None
        if exhausted:
            return n
    return None


def explain_witness(B: Program, keys, witness: list, max_constraints: int = 400, timeout: float = 20.0) -> list:
    """Constraints of B violated by the projected witness: direct evaluation when B has no auxiliaries, otherwise
    a MUS of B's constraints under the hard fixing outputs == witness."""
    b_items = B.flat_outputs(keys)
    out = []
    for x, val in zip(b_items, witness):
        if isinstance(x, _NumVarImpl) and not (x.lb <= val <= x.ub):
            out.append(f"domain: {x.name.split('__', 1)[-1]} in [{x.lb},{x.ub}] but witness={val}")
    if out:
        return out
    if not B.has_aux(keys):
        st, s = solve(bind(b_items, witness), time_limit=timeout, extra_vars=_vars_of_items(b_items))
        for c in B.constraints:
            try:
                if c.value() is False:
                    out.append(_pretty(c))
            except Exception:
                continue
        return out[:20]
    if len(B.constraints) > max_constraints:
        return ["(too many constraints for MUS explanation)"]
    try:
        from cpmpy.tools.explain import mus
        core = mus(soft=list(B.constraints), hard=bind(b_items, witness))
        return [_pretty(c) for c in core][:20]
    except Exception as e:  # noqa: BLE001
        return [f"(explanation failed: {type(e).__name__})"]


def _pretty(c) -> str:
    import re
    return re.sub(r"\b(?:cand|ref|copy)\d+_\d+__", "", str(c))[:300]


# ------------------------------------------------------------------------- optimisation levels

def optimum(P: Program, timeout: float) -> tuple[str, int | None]:
    if not P.is_opt:
        return "none", None
    st, s = solve(P.constraints, objective=P.model.objective_, minimize=P.model.objective_is_min,
                  time_limit=timeout)
    if st == "optimal":
        return st, int(s.objective_value())
    return st, None


def e3_search(R1: Program, R2: Program, C1: Program, C2: Program, keys, timeout: float) -> dict:
    """Bounded search for x, y in pi(S_ref) ordered differently by reference and candidate objectives."""
    if not (R1.is_opt and C1.is_opt):
        return {"found": None, "evidence": "bounded", "reason": "no_objective"}
    gR1, gR2 = R1.objective_min_form(), R2.objective_min_form()
    gC1, gC2 = C1.objective_min_form(), C2.objective_min_form()
    cons = (list(R1.constraints) + list(R2.constraints) + list(C1.constraints) + list(C2.constraints)
            + _link(C1.flat_outputs(keys), R1.flat_outputs(keys)) + _link(C2.flat_outputs(keys), R2.flat_outputs(keys))
            + [gR1 < gR2, gC1 > gC2])
    st, s = solve(cons, time_limit=timeout)
    if st in ("optimal", "feasible"):
        return {"found": True, "evidence": "bounded",
                "witness": {"x": [value_of(e) for e in R1.flat_outputs(keys)],
                            "y": [value_of(e) for e in R2.flat_outputs(keys)]}}
    return {"found": False if st == "unsat" else None, "evidence": "bounded"}
