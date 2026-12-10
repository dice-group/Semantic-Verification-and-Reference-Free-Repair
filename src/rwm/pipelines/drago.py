"""drago: re-implementation of DRAGO (Vaccarino et al., 2026), §3 + Appendix A.2, for CPMpy (CSP) and SMT-LIB2 (FOL).

Loop (Algorithm 1): e <- S(p); z <- D(x, p, e); stop if w(z) = 0; q ~ R(x, p, e, z, h); keep q only if the
evidence-gated acceptance A holds; otherwise stop. Budgets follow A.5: CSP = 2 ordinary error-repair attempts,
2 UNSAT diagnosis rounds, `semantic_rounds` semantic rounds; FOL = one semantic round with a 2-sample cap (4 for
parse-error / inconsistent-premise cases) and corroboration of undetermined->definite flips by an independent
neutral formalization (with the false-salvage exception for False).
"""
from __future__ import annotations

from rwm.llm.client import LLM
from rwm.pipelines import zero_shot
from rwm.pipelines.base import base_record, formalism
from rwm.pipelines.common import (code_block, contract_reminder, drive, exec_summary, execute, extract,
                                  initial_artifacts, lang, problem_prompt, req)
from rwm.pipelines.drago_rules import (W_NONRUNNABLE, W_UNSAT, diagnose_csp, diagnose_fol, is_definite, weight)

NAME = "drago"
SEMANTIC_ROUNDS = 1

REPAIR = """{problem}

Current candidate {what}:
{code}

Executor status:
{exec}

Deterministic diagnostic findings (computed without any reference solution):
{findings}

Repair the candidate so that the blocking findings are resolved. Make only the edits that are licensed by the \
problem statement and by the diagnostic evidence, and keep everything else unchanged. {contract}
Return the complete {what} in a single code block."""


def supports(benchmark: str) -> bool:
    return True


def render_findings(F: list[dict]) -> str:
    blocking = [f for f in F if f["weight"] > 0]
    advisory = [f for f in F if f["weight"] == 0]
    lines = [f"{i}. [blocking: {f['category']}] fragment: {f['fragment']}\n   evidence: {f['evidence']}\n"
             f"   instruction: {f['instruction']}" for i, f in enumerate(blocking, 1)]
    if blocking and advisory:  # advisory findings only ride along when a blocking finding fired
        lines += [f"- [advisory: {f['category']}] {f['evidence']} {f['instruction']}" for f in advisory]
    return "\n".join(lines)


def diagnose(item, artifact, e):
    return diagnose_csp(item, artifact, e) if formalism(item["benchmark"]) == "csp" else diagnose_fol(item, artifact, e)


def _accept_csp(p_e, q_e, wp, wq) -> tuple[bool, str]:
    if not q_e.get("executable"):
        return False, "not_well_formed"
    if q_e.get("contract_error"):
        return False, "contract"
    if wq >= wp:
        return False, "no_diagnostic_descent"
    if p_e.get("status") in ("optimal", "feasible") and q_e.get("status") not in ("optimal", "feasible"):
        return False, "status_regression"
    if (p_e.get("is_opt") and q_e.get("is_opt") and p_e.get("sense") == q_e.get("sense")
            and p_e.get("objective") is not None and q_e.get("objective") is not None):
        better = q_e["objective"] < p_e["objective"] if p_e["sense"] == "min" else q_e["objective"] > p_e["objective"]
        if better:
            return False, "relaxation_improves_objective"
    return True, "accepted"


def _procedure(item, model, seed, start, semantic_rounds):
    p = start["artifact"]
    _, what = lang(item)
    steps, n_calls, usd = [], 0, 0.0
    csp = formalism(item["benchmark"]) == "csp"
    counters = {"error": 0, "unsat": 0, "semantic": 0}
    caps = {"error": 2, "unsat": 2, "semantic": semantic_rounds}
    history = []
    while True:
        e = execute(item, p)
        F = diagnose(item, p, e)
        wp = weight(F)
        if wp == 0:
            steps.append({"stage": "diagnose", "weight": 0, "findings": F})
            break
        kind = "error" if wp >= W_NONRUNNABLE else ("unsat" if wp >= W_UNSAT and csp else "semantic")
        if counters[kind] >= caps[kind]:
            steps.append({"stage": "budget_exhausted", "kind": kind, "weight": wp, "findings": F})
            break
        counters[kind] += 1
        prompt = REPAIR.format(problem=problem_prompt(item), what=what, code=code_block(item, p),
                               exec=exec_summary(item, e), findings=render_findings(F),
                               contract=contract_reminder(item))
        if history:
            prompt += "\n\nEarlier repair attempts on this problem:\n" + "\n".join(history[-3:])
        n_samples = 1 if csp else (4 if e.get("label") in ("parse_error", "inconsistent") else 2)
        accepted = False
        for k in range(n_samples):
            [r] = yield [req(item, model, seed + 1000 * k, prompt, f"drago_repair_{'csp' if csp else 'fol'}")]
            n_calls += 1
            usd += r.usd
            q = extract(item, r.text) if r.text else ""
            if not q or q.strip() == p.strip():
                steps.append({"stage": "repair", "call": r.key, "accepted": False, "reason": "unchanged_or_empty"})
                continue
            q_e = execute(item, q)
            wq = weight(diagnose(item, q, q_e))
            if csp:
                ok, why = _accept_csp(e, q_e, wp, wq)
            else:
                ok, why, extra_calls, extra_usd = yield from _accept_fol(item, model, seed, e, q, q_e, wp, wq)
                n_calls += extra_calls
                usd += extra_usd
            steps.append({"stage": "repair", "call": r.key, "artifact": q, "weight_before": wp, "weight_after": wq,
                          "accepted": ok, "reason": why, "findings": F})
            if ok:
                history.append(f"- accepted a repair for [{', '.join(f['category'] for f in F if f['weight'])}]")
                p = q
                accepted = True
                break
            if why not in ("not_well_formed", "parse_error"):
                break  # sample caps apply to structurally rejected samples only
        if not accepted:
            break
    return {"artifact": p, "steps": steps, "n_calls": n_calls, "usd": usd}


def _accept_fol(item, model, seed, p_e, q, q_e, wp, wq):
    """Evidence-gated acceptance for FOL. Generator: may yield one corroboration request."""
    from rwm.fol.smt import split_artifact, sorts_declared
    if q_e["label"] == "parse_error":
        return False, "parse_error", 0, 0.0
    if q_e["label"] == "inconsistent":
        return False, "inconsistent_premises", 0, 0.0
    if len(sorts_declared(split_artifact(q)["decls"])) != 1:
        return False, "signature", 0, 0.0
    if wq >= wp:
        return False, "no_diagnostic_descent", 0, 0.0
    lp, lq = p_e["label"], q_e["label"]
    answer_change = lp in ("True", "False", "Uncertain") and lq != lp and is_definite(lq)
    if not answer_change:
        return True, "accepted", 0, 0.0
    # independent neutral formalization from scratch (different sample), reference-free
    neutral_req = zero_shot.generation_request(item, model, seed + 7919)
    [r] = yield [neutral_req]
    n = zero_shot.extract_artifact(item, r.text) if r.text else ""
    ne = execute(item, n) if n else {"label": "parse_error"}
    valid = ne["label"] in ("True", "False", "Uncertain")
    if valid and ne["label"] == lq:
        return True, "corroborated", 1, r.usd
    if valid and lq == "False" and ne["label"] == "Uncertain":
        return True, "false_salvage", 1, r.usd
    return False, f"not_corroborated(neutral={ne['label']})", 1, r.usd


def run(items: list[dict], model: str, seed: int, llm: LLM, semantic_rounds: int | None = None,
        name: str | None = None) -> list[dict]:
    rounds = semantic_rounds or SEMANTIC_ROUNDS
    starts = initial_artifacts(items, model, seed, llm)
    its = [it for it in items if it["instance_id"] in starts]
    results = drive([_procedure(it, model, seed, starts[it["instance_id"]], rounds) for it in its], llm)
    out = []
    for it, res in zip(its, results):
        rec = base_record(it, model, name or NAME, seed)
        z = starts[it["instance_id"]]
        rec.update(artifact=res["artifact"], initial_artifact=z["artifact"], steps=res["steps"],
                   n_calls=z.get("n_calls", 1) + res["n_calls"], usd=z.get("usd", 0.0) + res["usd"])
        out.append(rec)
    return out
