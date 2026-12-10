"""Answer-level check E0 (CP-Bench solution-level criterion). Runs inside the sandbox.

Fix the reference model's output expressions to the candidate's returned values and solve: correct iff feasible,
and for optimisation iff the reference objective can additionally attain the reference optimum f*.
"""
from __future__ import annotations

from rwm.csp.program import Program, bind, flatten_values, shape_of, solve


def e0(ref: Program, keys: list[str], cand_values: dict | None, cand_status: str, ref_optimum: int | None,
       timeout: float) -> dict:
    """Return {"correct": bool|None, "reason": str}. None = check itself timed out."""
    if cand_status == "unsat":
        # The candidate claims infeasibility; references are satisfiable by benchmark design.
        return {"correct": False, "reason": "candidate_unsat"}
    if cand_values is None or cand_status not in ("optimal", "feasible"):
        return {"correct": False, "reason": f"candidate_{cand_status}"}
    if not set(keys) <= set(cand_values):
        return {"correct": False, "reason": "wrong_output_keys"}
    cand_values = {k: cand_values[k] for k in keys}
    for k in keys:
        if shape_of(cand_values[k]) != shape_of(ref.outputs[k]):
            return {"correct": False, "reason": f"wrong_shape:{k}"}
    flat = flatten_values(cand_values, keys)
    if any(v is None for v in flat):
        return {"correct": False, "reason": "unassigned_output"}
    fix = bind(ref.flat_outputs(keys), flat)
    st, _ = solve(ref.constraints + fix, time_limit=timeout)
    if st == "unknown":
        return {"correct": None, "reason": "check_timeout"}
    if st == "unsat":
        return {"correct": False, "reason": "infeasible_under_reference"}
    if ref.is_opt:
        if ref_optimum is None:
            return {"correct": None, "reason": "reference_optimum_unknown"}
        st, _ = solve(ref.constraints + fix + [ref.model.objective_ == ref_optimum], time_limit=timeout)
        if st == "unknown":
            return {"correct": None, "reason": "check_timeout"}
        if st == "unsat":
            return {"correct": False, "reason": "suboptimal"}
    return {"correct": True, "reason": "ok"}
