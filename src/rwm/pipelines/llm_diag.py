"""llm_diag: DRAGO's LLM-diagnostic repair baseline (one round, no acceptance gate).

Non-runnable artifacts receive the solver/parser error as feedback and one rewrite call. Runnable artifacts receive one
self-review call (same model) listing suspected modelling errors (or NO_ISSUES), then one rewrite call. Every rewrite
is accepted.
"""
from __future__ import annotations

from rwm.llm.client import LLM
from rwm.pipelines.base import base_record
from rwm.pipelines.common import (code_block, contract_reminder, drive, exec_summary, execute, extract,
                                  initial_artifacts, lang, problem_prompt, req)

REVIEW = """{problem}

A candidate {what} for this problem:
{code}

Execution result:
{exec}

Review the candidate against the problem statement. List the concrete modelling errors you find (for example missing \
or wrong constraints, wrong domains or quantifier scopes, wrong objective, wrong reading of a sentence). Be specific. \
If you find no issue, answer exactly NO_ISSUES."""

REWRITE = """{problem}

Current candidate {what}:
{code}

Execution result:
{exec}

Feedback:
{feedback}

Rewrite the complete {what}, fixing the problems described in the feedback. {contract}
Return the complete {what} in a single code block."""


def supports(benchmark: str) -> bool:
    return True


def _procedure(item, model, seed, start: dict):
    p0 = start["artifact"]
    _, what = lang(item)
    steps, n_calls, usd = [], 0, 0.0
    e = execute(item, p0)
    problem = problem_prompt(item)
    if not e["runnable"]:
        feedback = exec_summary(item, e)
        steps.append({"stage": "error_feedback", "feedback": feedback})
    else:
        [r] = yield [req(item, model, seed, REVIEW.format(problem=problem, what=what, code=code_block(item, p0),
                                                          exec=exec_summary(item, e)), "llm_diag_review", 2000)]
        n_calls += 1
        usd += r.usd
        feedback = r.text.strip()
        steps.append({"stage": "self_review", "call": r.key, "feedback": feedback[:4000]})
        if not feedback or feedback.strip().upper().startswith("NO_ISSUES") or feedback.strip() == "NO_ISSUES":
            return {"artifact": p0, "steps": steps, "n_calls": n_calls, "usd": usd, "rewritten": False}
    [r] = yield [req(item, model, seed, REWRITE.format(problem=problem, what=what, code=code_block(item, p0),
                                                       exec=exec_summary(item, e), feedback=feedback,
                                                       contract=contract_reminder(item)), "llm_diag_rewrite")]
    n_calls += 1
    usd += r.usd
    q = extract(item, r.text) if r.text else ""
    steps.append({"stage": "rewrite", "call": r.key, "artifact": q, "accepted": bool(q)})
    return {"artifact": q or p0, "steps": steps, "n_calls": n_calls, "usd": usd, "rewritten": bool(q)}


def run(items: list[dict], model: str, seed: int, llm: LLM) -> list[dict]:
    starts = initial_artifacts(items, model, seed, llm)
    its = [it for it in items if it["instance_id"] in starts]
    results = drive([_procedure(it, model, seed, starts[it["instance_id"]]) for it in its], llm)
    out = []
    for it, res in zip(its, results):
        rec = base_record(it, model, "llm_diag", seed)
        z = starts[it["instance_id"]]
        rec.update(artifact=res["artifact"], initial_artifact=z["artifact"], steps=res["steps"],
                   n_calls=z.get("n_calls", 1) + res["n_calls"], usd=z.get("usd", 0.0) + res["usd"],
                   rewritten=res["rewritten"])
        out.append(rec)
    return out
