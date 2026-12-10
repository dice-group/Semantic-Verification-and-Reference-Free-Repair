"""Label function for SMT-LIB2 theories (z3).

True if T ∧ ¬c UNSAT; False if T ∧ c UNSAT; Unknown if both SAT; `inconsistent` if T alone is UNSAT;
`solver_unknown` on z3 unknown / timeout; `parse_error` if the script does not parse.
Wrong-counting labels: inconsistent, solver_unknown, parse_error.
"""
from __future__ import annotations

import z3

from rwm.fol.smt import clean_script, split_artifact

LABELS = ("True", "False", "Uncertain")


def parse_theory_and_formula(script: str, formula_sexpr: str | None = None):
    """Return (premise assertions, conclusion expr). `formula_sexpr` overrides the script's conclusion."""
    parts = split_artifact(script)
    base = "\n".join(parts["decls"] + parts["asserts"])
    premises = list(z3.parse_smt2_string(base))
    if formula_sexpr is not None:
        c = z3.parse_smt2_string("\n".join(parts["decls"]) + f"\n(assert {formula_sexpr})")[-1]
        return premises, c
    if parts["conclusion"] is None:
        raise ValueError("no (define-fun conclusion () Bool ...)")
    c = z3.parse_smt2_string("\n".join(parts["decls"]) + "\n" + parts["conclusion"] + "\n(assert conclusion)")[-1]
    return premises, c


def _check(premises, extra, timeout_ms: int):
    s = z3.Solver()
    s.set("timeout", timeout_ms)
    s.add(*premises)
    if extra is not None:
        s.add(extra)
    return s.check()


def label_of(premises, conclusion, timeout_ms: int = 10000) -> str:
    base = _check(premises, None, timeout_ms)
    if base == z3.unsat:
        return "inconsistent"
    if base == z3.unknown:
        return "solver_unknown"
    neg = _check(premises, z3.Not(conclusion), timeout_ms)
    pos = _check(premises, conclusion, timeout_ms)
    if neg == z3.unknown or pos == z3.unknown:
        # one side decided UNSAT is still conclusive
        if neg == z3.unsat:
            return "True"
        if pos == z3.unsat:
            return "False"
        return "solver_unknown"
    if neg == z3.unsat:
        return "True"
    if pos == z3.unsat:
        return "False"
    return "Uncertain"


def label_script(script: str, formula_sexpr: str | None = None, timeout_ms: int = 10000) -> dict:
    try:
        premises, c = parse_theory_and_formula(script, formula_sexpr)
    except Exception as e:  # noqa: BLE001
        return {"label": "parse_error", "error": f"{type(e).__name__}: {e}"[:500]}
    return {"label": label_of(premises, c, timeout_ms)}


def label_job(job: dict) -> dict:
    """Sandbox entry point: label one script and optional extra formulas (probes) against the same theory."""
    out = label_script(job["script"], None, job.get("timeout_ms", 10000)) if job.get("with_conclusion", True) else {}
    probes = []
    for f in job.get("formulas", []):
        probes.append(label_script(job["script"], f, job.get("timeout_ms", 10000)) if f else
                      {"label": "no_formula"})
    out["probes"] = probes
    return out


def normalize_script(script: str) -> str:
    return clean_script(split_artifact(script))


def witness_job(job: dict) -> dict:
    """Witness models for both readings of an undetermined conclusion (DRAGO FOL solver probe)."""
    try:
        premises, c = parse_theory_and_formula(job["script"])
    except Exception as e:  # noqa: BLE001
        return {"error": str(e)[:300]}
    out = {}
    for name, extra in (("conclusion_true", c), ("conclusion_false", z3.Not(c))):
        s = z3.Solver()
        s.set("timeout", job.get("timeout_ms", 10000))
        s.add(*premises, extra)
        if s.check() == z3.sat:
            m = s.model()
            atoms = []
            for d in m.decls():
                if d.arity() == 0 and d.range() == z3.BoolSort():
                    atoms.append(f"{d.name()}={m[d]}")
                elif d.arity() >= 1 and d.range() == z3.BoolSort():
                    atoms.append(f"{d.name()}: {m[d]}")
            out[name] = "; ".join(atoms)[:1200]
    return out
