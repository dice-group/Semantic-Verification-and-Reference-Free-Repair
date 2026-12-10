"""Load and solve CPMpy programs (candidate or normalized reference). Runs INSIDE the sandbox only.

A program is Python source that defines `model` (cpmpy.Model) and `outputs` (dict key -> var/array/expression/int).
Loading re-executes the source (optionally with a different data instance), silences its prints, caps any solve
it performs itself, and renames every decision variable with a unique prefix so that several programs (and
several copies of the same program) can be combined in one solver without name clashes.
"""
from __future__ import annotations

import contextlib
import io
import json
import time
from dataclasses import dataclass, field

import numpy as np

import cpmpy as cp
from cpmpy.expressions.core import Expression
from cpmpy.expressions.variables import NDVarArray, _NumVarImpl
from cpmpy.solvers.solver_interface import ExitStatus
from cpmpy.transformations.get_variables import get_variables
from cpmpy.transformations.normalize import toplevel_list

SOLVER_OPTS = {"num_workers": 1, "keep_all_feasible_solutions_in_presolve": True}
_COUNTER = [0]


class ProgramError(Exception):
    def __init__(self, kind: str, msg: str):
        super().__init__(f"{kind}: {msg}")
        self.kind, self.msg = kind, msg


def replace_data(code: str, data: dict) -> str | None:
    """Replace the `# Data` ... `# End of data` block by assignments from `data`. None if no unique block."""
    lines = code.splitlines()
    starts = [i for i, l in enumerate(lines) if l.strip().lower() == "# data"]
    ends = [i for i, l in enumerate(lines) if l.strip().lower() == "# end of data"]
    if len(starts) != 1 or len(ends) != 1 or starts[0] >= ends[0]:
        return None
    body = [f"{k} = {v!r}" for k, v in data.items()]
    return "\n".join(lines[:starts[0] + 1] + body + lines[ends[0]:])


@dataclass
class Program:
    model: cp.Model
    outputs: dict  # key -> nested list structure of scalar items (Expression or int)
    constraints: list = field(default_factory=list)
    load_seconds: float = 0.0
    cids: dict | None = None  # COVER-compiled programs: cid -> instantiated constraints

    @property
    def is_opt(self) -> bool:
        return self.model.has_objective()

    def flat_outputs(self, keys) -> list:
        out = []
        for k in keys:
            out.extend(_flatten(self.outputs[k]))
        return out

    def variables(self) -> set:
        vs = set(get_variables(self.constraints))
        if self.is_opt:
            vs |= set(get_variables(self.model.objective_))
        return vs

    def output_variables(self, keys=None) -> set:
        vs = set()
        for k in (self.outputs if keys is None else keys):
            for e in _flatten(self.outputs[k]):
                if isinstance(e, Expression):
                    vs |= set(get_variables(e))
        return vs

    def has_aux(self, keys=None) -> bool:
        """True unless every projected output item (keys; default all outputs) is a plain variable/constant and the
        constraints only use those output variables. Outputs outside `keys` are auxiliaries of the projection."""
        seen = set()
        for k in (self.outputs if keys is None else keys):
            for e in _flatten(self.outputs[k]):
                if isinstance(e, Expression) and not isinstance(e, _NumVarImpl):
                    return True
                if isinstance(e, _NumVarImpl):
                    if e.name in seen:  # the same variable at two output positions breaks direct linking
                        return True
                    seen.add(e.name)
        return not set(get_variables(self.constraints)) <= self.output_variables(keys)

    def objective_min_form(self):
        """Objective as an expression to minimise (negated for maximisation)."""
        return self.model.objective_ if self.model.objective_is_min else -self.model.objective_


def _flatten(x) -> list:
    if isinstance(x, (list, tuple)):
        return [y for e in x for y in _flatten(e)]
    return [x]


def _normalize_output(v):
    """Convert an output value to nested lists of scalar items (Expression or python int)."""
    if isinstance(v, (NDVarArray, np.ndarray)):
        return [_normalize_output(e) for e in v.tolist()] if v.ndim > 0 else _normalize_output(v.item())
    if isinstance(v, (list, tuple)):
        return [_normalize_output(e) for e in v]
    if isinstance(v, Expression):
        return v
    if isinstance(v, (bool, np.bool_)):
        return int(v)
    if isinstance(v, (int, np.integer)):
        return int(v)
    raise ProgramError("contract", f"output value of unsupported type {type(v).__name__}")


def shape_of(x):
    if isinstance(x, list):
        return [shape_of(e) for e in x]
    return 0


def load_program(code: str, data: dict | None = None, solve_cap: float = 30.0, kind: str = "cand",
                 require_outputs: bool = True) -> Program:
    t0 = time.time()
    if data is not None:
        new = replace_data(code, data)
        if new is None:
            raise ProgramError("no_data_block", "program has no unique `# Data` ... `# End of data` block")
        code = new
    real_solve = cp.Model.solve

    def capped_solve(self, solver=None, time_limit=None, **kw):
        tl = solve_cap if time_limit is None else min(float(time_limit), solve_cap)
        return real_solve(self, solver=solver, time_limit=tl, **kw)

    ns: dict = {"__name__": "__main__"}
    cp.Model.solve = capped_solve
    try:
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            exec(compile(code, f"<{kind}>", "exec"), ns)
    except SystemExit:
        pass
    except ProgramError:
        raise
    except Exception as e:
        raise ProgramError("runtime_error", f"{type(e).__name__}: {e}"[:1500])
    finally:
        cp.Model.solve = real_solve
    model = ns.get("model")
    if not isinstance(model, cp.Model):
        raise ProgramError("contract", "program does not define `model` as a cpmpy.Model")
    outputs = ns.get("outputs")
    if outputs is None and require_outputs:
        raise ProgramError("contract", "program does not define `outputs`")
    if not isinstance(outputs, dict):
        raise ProgramError("contract", "`outputs` is not a dict")
    outs = {str(k): _normalize_output(v) for k, v in outputs.items()}
    constraints = toplevel_list(model.constraints, merge_and=False)
    prog = Program(model=model, outputs=outs, constraints=constraints,
                   cids=ns.get("__cid__") if isinstance(ns.get("__cid__"), dict) else None)
    _rename(prog, kind)
    prog.load_seconds = time.time() - t0
    return prog


def _rename(prog: Program, kind: str) -> None:
    _COUNTER[0] += 1
    tag = f"{kind}{_COUNTER[0]}"
    allv = prog.variables() | prog.output_variables()
    for i, v in enumerate(sorted(allv, key=lambda v: v.name)):
        v.name = f"{tag}_{i}__{v.name}"


def ensure_vars(prog: Program) -> list:
    """Trivially true constraints that make every output variable known to the solver (so .value() is set)."""
    return [v >= v.lb for v in prog.output_variables()]


def solve(constraints, objective=None, minimize=True, time_limit: float = 30.0, extra_vars=()):
    """Solve and return (status_str, solver). status in {optimal, feasible, unsat, unknown}."""
    m = cp.Model(list(constraints) + [v >= v.lb for v in extra_vars])
    if objective is not None:
        m.minimize(objective) if minimize else m.maximize(objective)
    s = cp.SolverLookup.get("ortools", m)
    s.solve(time_limit=max(0.05, time_limit), **SOLVER_OPTS)
    return status_str(s), s


def status_str(s) -> str:
    st = s.status().exitstatus
    return {ExitStatus.OPTIMAL: "optimal", ExitStatus.FEASIBLE: "feasible",
            ExitStatus.UNSATISFIABLE: "unsat"}.get(st, "unknown")


def value_of(x):
    if isinstance(x, list):
        return [value_of(e) for e in x]
    if isinstance(x, Expression):
        v = x.value()
        return None if v is None else int(v)
    return int(x)


def output_values(prog: Program, keys=None) -> dict:
    return {k: value_of(v) for k, v in prog.outputs.items() if keys is None or k in keys}


def bind(exprs: list, values: list) -> list:
    """Constraints expr_i == value_i for flattened expressions/values."""
    out = []
    for e, v in zip(exprs, values):
        if isinstance(e, Expression):
            out.append(e == int(v))
        elif int(e) != int(v):
            out.append(cp.BoolVal(False))
    return out


def flatten_values(values: dict, keys) -> list:
    out = []
    for k in keys:
        out.extend(_flatten(values[k]))
    return out


def same_shape(a: Program, b: Program, keys) -> bool:
    return all(k in a.outputs and k in b.outputs and shape_of(a.outputs[k]) == shape_of(b.outputs[k]) for k in keys)


def to_json(x) -> str:
    return json.dumps(x, default=str)
