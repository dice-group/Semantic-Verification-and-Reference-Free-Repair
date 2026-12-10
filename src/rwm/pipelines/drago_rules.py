"""DRAGO diagnostic operator D(x, p, e): deterministic, reference-free, no LLM calls.

Findings are dicts (category, fragment, evidence, instruction, weight). Weight 0 = advisory. The diagnostic potential
is lexicographic: non-runnable (1000) > UNSAT / solver timeout / inconsistent (100) > contract (10) > semantic
findings (1 each).
"""
from __future__ import annotations

import ast
import re

from rwm.csp.evaluate import _key, cache
from rwm.fol.smt import split_artifact, sorts_declared
from rwm.sandbox.run_python import run_job

W_NONRUNNABLE, W_UNSAT, W_CONTRACT, W_SEMANTIC = 1000, 100, 10, 1


def finding(category, fragment, evidence, instruction, weight):
    return {"category": category, "fragment": fragment, "evidence": evidence, "instruction": instruction,
            "weight": weight}


def weight(findings: list[dict]) -> int:
    return sum(f["weight"] for f in findings)


# ------------------------------------------------------------------------------------------------- CSP

MIN_CUES = re.compile(r"\b(minimi[sz](e|es|ed|ing|ation)|as (few|little|small|short|low|cheap) as possible|"
                      r"(lowest|least|smallest|minimum|minimal|shortest|cheapest) (possible|total|number|cost|"
                      r"amount|value|sum|makespan|time|length))\b", re.I)
MAX_CUES = re.compile(r"\b(maximi[sz](e|es|ed|ing|ation)|as (many|much|large|high|long) as possible|"
                      r"(highest|largest|greatest|maximum|maximal|most) (possible|total|number|profit|amount|value|"
                      r"sum|revenue))\b", re.I)
BOUND_CUES = re.compile(r"\b(at most|at least|exactly|no more than|no less than|not more than|up to)\s+(\d+)\b", re.I)


def objective_direction(description: str) -> str | None:
    text = description.split("Print")[0] if "Print" in description else description
    mi, ma = bool(MIN_CUES.search(text)), bool(MAX_CUES.search(text))
    if mi and not ma:
        return "min"
    if ma and not mi:
        return "max"
    return None


def _unused_data(item: dict, code: str) -> list[str]:
    from rwm.csp.loader import data_variable_names
    names = data_variable_names(item["data_code"]) if item["data_code"].strip() else []
    if not names:
        return []
    lines = code.splitlines()
    try:
        s = next(i for i, l in enumerate(lines) if l.strip().lower() == "# data")
        e = next(i for i, l in enumerate(lines) if l.strip().lower() == "# end of data")
        body = "\n".join(lines[:s] + lines[e + 1:])
    except StopIteration:
        body = code
    try:
        used = {n.id for n in ast.walk(ast.parse(body)) if isinstance(n, ast.Name)}
    except SyntaxError:
        return []
    return [n for n in names if n not in used]


def unsat_core(code: str) -> dict:
    key = _key("drago-unsat-v1", code)
    hit = cache().get(key)
    if hit is not None:
        return hit
    r = run_job("rwm.csp.worker:unsat_core", {"code": code, "probe_timeout_s": 10, "budget_s": 90}, timeout=240,
                mem_mb=4096)
    cache().put(key, r)
    return r


def diagnose_csp(item: dict, code: str, e: dict) -> list[dict]:
    F = []
    if not e.get("executable"):
        return [finding("non_runnable", e.get("error_kind"), e.get("error", "")[:1200],
                        "Fix the error so that the program runs and defines `model` and `outputs`.", W_NONRUNNABLE)]
    if e.get("contract_error"):
        F.append(finding("contract", "outputs", e["contract_error"],
                         f"`outputs` must contain exactly the keys {item['print_keys']}.", W_CONTRACT))
    st = e.get("status")
    if st == "unsat":
        core = unsat_core(code)
        F.append(finding("unsat_conflict", "constraints", "The model is unsatisfiable. A deletion probe localizes a "
                         "conflicting block of constraints: " + " | ".join(core.get("core", []))[:2500],
                         "Find which of these constraints misreads the problem statement and correct it; do not "
                         "delete requirements that the statement imposes.", W_UNSAT))
    elif st == "unknown":
        F.append(finding("solver_timeout", "model", "The solver found no solution within the time limit.",
                         "Tighten variable domains or reformulate inefficient constraints without changing the "
                         "meaning.", W_UNSAT))
    expected = objective_direction(item["description"])
    if expected and not e.get("is_opt"):
        F.append(finding("missing_objective", "objective", f"The statement asks to {expected}imise "
                         f"(cue: '{(MIN_CUES if expected == 'min' else MAX_CUES).search(item['description']).group(0)}'"
                         ") but the model has no objective.", f"Add the objective with model.{expected}imize(...).",
                         W_SEMANTIC))
    elif expected and e.get("is_opt") and e.get("sense") != expected:
        F.append(finding("objective_direction", "objective", f"The statement asks to {expected}imise but the model "
                         f"{e.get('sense')}imises.", "Use the objective direction stated in the problem.", W_SEMANTIC))
    elif not expected and e.get("is_opt"):
        F.append(finding("objective_unstated", "objective", "The model has an objective but the statement has no "
                         "explicit optimisation cue.", "Check that an objective is required.", 0))
    for n in _unused_data(item, code):
        F.append(finding("unused_data", n, f"The input data item `{n}` is never used outside the data block.",
                         f"Check which requirement of the statement involves `{n}` and model it.", W_SEMANTIC))
    nums = set(re.findall(r"\b\d+\b", code))
    for m in BOUND_CUES.finditer(item["description"]):
        if m.group(2) not in nums:
            F.append(finding("stated_bound", m.group(0), f"The bound '{m.group(0)}' stated in the problem does not "
                             "appear as a constant in the model.", "Check that this bound is modelled.", 0))
    return F


# ------------------------------------------------------------------------------------------------- FOL

EXCL = re.compile(r"\bbut not both\b|\beither\b(?![^.]*\bor both\b)", re.I)


def fol_witness(script: str) -> dict:
    key = _key("drago-witness-v1", script)
    hit = cache().get(key)
    if hit is not None:
        return hit
    r = run_job("rwm.fol.label:witness_job", {"script": script, "timeout_ms": 10000}, timeout=60, mem_mb=3072)
    cache().put(key, r)
    return r


def diagnose_fol(item: dict, script: str, e: dict) -> list[dict]:
    lab = e["label"]
    if lab == "parse_error":
        return [finding("parse_error", "script", (e.get("error") or "")[:1200],
                        "Fix the script so that Z3 parses it.", W_NONRUNNABLE)]
    F = []
    parts = split_artifact(script)
    sorts = sorts_declared(parts["decls"])
    if len(sorts) != 1:
        F.append(finding("contract_sorts", "declare-sort", f"{len(sorts)} sorts declared: {sorts}",
                         "Use exactly one uninterpreted sort for all individuals.", W_CONTRACT))
    if parts["forbidden"]:
        F.append(finding("contract_commands", "; ".join(parts["forbidden"])[:200], "Solver-control commands present.",
                         "Remove solver commands; keep declarations, premise assertions and the conclusion "
                         "definition only.", W_CONTRACT))
    if lab == "inconsistent":
        F.append(finding("inconsistent_premises", "assertions", "The premise assertions are jointly unsatisfiable, so "
                         "every conclusion would be entailed.", "Find the assertion that misreads its sentence and "
                         "correct it.", W_UNSAT))
    elif lab == "solver_unknown":
        F.append(finding("solver_unknown", "assertions", "Z3 returned unknown.", "Simplify the formalization without "
                         "changing its meaning.", W_UNSAT))
    elif lab == "Uncertain":
        w = fol_witness(script)
        F.append(finding("underdetermined", "conclusion", "Both the conclusion and its negation are consistent with "
                         f"the premises. Model where the conclusion holds: {w.get('conclusion_true', '?')}. Model "
                         f"where it fails: {w.get('conclusion_false', '?')}.",
                         "Check whether a premise sentence was formalized too weakly (for example a missing "
                         "universal statement, an inclusive 'or' that should be exclusive, or a wrong predicate "
                         "or constant) so that the premises fail to settle the conclusion. Only make edits licensed "
                         "by the English sentences; if the premises genuinely do not settle it, keep the script.",
                         W_SEMANTIC))
    n_excl = len(EXCL.findall(item["premises"]))
    n_xor = len(re.findall(r"\(\s*xor\b", "\n".join(parts["asserts"])))
    if n_excl > n_xor:
        F.append(finding("exclusivity", "or/xor", f"The premises contain {n_excl} exclusive-disjunction cues "
                         f"('either ... or', 'but not both') but the script has {n_xor} xor.",
                         "Check whether these disjunctions should be exclusive.", 0))
    return F


def is_definite(label: str) -> bool:
    return label in ("True", "False")
