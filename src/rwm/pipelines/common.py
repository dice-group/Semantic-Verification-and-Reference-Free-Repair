"""Helpers shared by the repair pipelines: step-synchronous driver, executor summaries, prompt fragments.

Each item's repair procedure is a generator that yields a list of `Request`s and receives the list of `Response`s;
the driver gathers the pending requests of all items, sends them together (Message Batches when large) and resumes
the generators in a thread pool (generators run local sandbox work between LLM steps).
"""
from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor

from rwm.llm.client import LLM, Request
from rwm.pipelines.base import formalism, load_records
from rwm.pipelines.prompts import (CSP_SYSTEM, FOL_CONTRACT, FOL_SYSTEM, csp_user_prompt, extract_python,
                                   fol_user_prompt)
from rwm.fol.smt import extract_smt


def drive(gens: list, llm: LLM, workers: int = 6) -> list:
    results = [None] * len(gens)
    pending: dict[int, list] = {}

    def advance(i, value):
        try:
            return i, "req", gens[i].send(value)
        except StopIteration as e:
            return i, "done", e.value

    with ThreadPoolExecutor(workers) as ex:
        steps = list(ex.map(lambda i: advance(i, None), range(len(gens))))
        while True:
            for i, kind, val in steps:
                if kind == "done":
                    results[i] = val
                else:
                    pending[i] = val
            if not pending:
                break
            order = sorted(pending)
            flat = [r for i in order for r in pending[i]]
            resps = llm.complete_many(flat) if flat else []
            out, k = {}, 0
            for i in order:
                n = len(pending[i])
                out[i] = resps[k:k + n]
                k += n
            pending = {}
            steps = list(ex.map(lambda i: advance(i, out[i]), order))
    return results


# --------------------------------------------------------------------------------------------- per formalism

def system_prompt(item) -> str:
    return CSP_SYSTEM if formalism(item["benchmark"]) == "csp" else FOL_SYSTEM


def problem_prompt(item) -> str:
    return csp_user_prompt(item) if formalism(item["benchmark"]) == "csp" else fol_user_prompt(item)


def lang(item) -> tuple[str, str]:
    return ("python", "CPMpy program") if formalism(item["benchmark"]) == "csp" else ("smt2", "SMT-LIB 2 script")


def extract(item, text: str) -> str:
    return extract_python(text) if formalism(item["benchmark"]) == "csp" else extract_smt(text)


def contract_reminder(item) -> str:
    if formalism(item["benchmark"]) == "csp":
        return ("Keep the output contract: define `model` and `outputs` (exactly the print-request keys), keep the "
                "`# Data` ... `# End of data` block, and keep the solve-and-print code.")
    return "Keep the SMT-LIB 2 contract:\n" + FOL_CONTRACT


def execute(item, artifact: str) -> dict:
    """Reference-free executor S."""
    if formalism(item["benchmark"]) == "csp":
        from rwm.csp.evaluate import execute_one
        r = execute_one(artifact, item["print_keys"])
        r["runnable"] = bool(r.get("executable")) and not r.get("contract_error")
        return r
    from rwm.fol.evaluate import label
    r = label(artifact)
    return {"label": r["label"], "error": r.get("error"), "runnable": r["label"] != "parse_error"}


def exec_summary(item, e: dict) -> str:
    if formalism(item["benchmark"]) == "csp":
        if not e.get("executable"):
            return f"Execution failed ({e.get('error_kind')}): {e.get('error', '')[:1500]}"
        if e.get("contract_error"):
            return f"Output contract violated: {e['contract_error']}"
        s = f"Solver status: {e.get('status')}."
        if e.get("values") is not None:
            s += f" Solution (outputs): {json.dumps(e['values'])[:1500]}"
        if e.get("objective") is not None:
            s += f" Objective value: {e['objective']} ({e.get('sense')})."
        return s
    if e["label"] == "parse_error":
        return f"Z3 failed to parse the script: {e.get('error', '')[:1500]}"
    return {"True": "Z3 result: the premises entail the conclusion (answer True).",
            "False": "Z3 result: the premises entail the negation of the conclusion (answer False).",
            "Uncertain": "Z3 result: neither the conclusion nor its negation is entailed (answer Uncertain).",
            "inconsistent": "Z3 result: the premise assertions are jointly unsatisfiable (inconsistent premises).",
            "solver_unknown": "Z3 returned unknown / timed out."}.get(e["label"], e["label"])


def initial_artifacts(items: list[dict], model: str, seed: int, llm: LLM) -> dict:
    """Zero-shot artifacts of the same model/seed are the repair pipelines' starting point (generated if missing)."""
    from rwm.pipelines import zero_shot
    from rwm.pipelines.base import append_records
    out = {}
    by_b: dict[str, list] = {}
    for it in items:
        by_b.setdefault(it["benchmark"], []).append(it)
    for b, its in by_b.items():
        done = load_records("zero_shot", b, model, seed)
        missing = [it for it in its if it["instance_id"] not in done]
        if missing:
            recs = zero_shot.run(missing, model, seed, llm)
            append_records("zero_shot", b, model, seed, recs)
            done.update({r["instance_id"]: r for r in recs})
        for it in its:
            if it["instance_id"] in done:
                out[it["instance_id"]] = done[it["instance_id"]]
    return out


def code_block(item, artifact: str) -> str:
    tag, _ = lang(item)
    return f"```{tag}\n{artifact}\n```"


def req(item, model, seed, user: str, tag: str, max_tokens: int | None = None) -> Request:
    mt = max_tokens or (4096 if formalism(item["benchmark"]) == "csp" else 3000)
    return Request(model, system_prompt(item), (("user", user),), mt, seed=seed, tag=tag)
