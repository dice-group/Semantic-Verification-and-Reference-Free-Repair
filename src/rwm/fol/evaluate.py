"""Main-process orchestration of sandboxed FOL labelling (E0) with a content-addressed cache."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from rwm.csp.evaluate import _key, cache
from rwm.sandbox.run_python import run_job

FOL_VERSION = "fol-v1"
LABEL_TIMEOUT_MS = 10000


def label(script: str, formulas: list[str | None] = (), with_conclusion: bool = True) -> dict:
    key = _key(FOL_VERSION, script, list(formulas), with_conclusion, LABEL_TIMEOUT_MS)
    hit = cache().get(key)
    if hit is not None:
        return hit
    job = {"script": script, "formulas": list(formulas), "with_conclusion": with_conclusion,
           "timeout_ms": LABEL_TIMEOUT_MS}
    n = (3 if with_conclusion else 0) + 3 * len(formulas)
    res = run_job("rwm.fol.label:label_job", job, timeout=30 + n * LABEL_TIMEOUT_MS / 1000, mem_mb=3072)
    if "sandbox_error" in res:
        res = {"label": "solver_unknown", "error": res["sandbox_error"],
               "probes": [{"label": "solver_unknown"} for _ in formulas]}
    else:
        cache().put(key, res)
    return res


def e0(script: str, gold: str) -> dict:
    r = label(script)
    return {"label": r["label"], "correct": r["label"] == gold, "error": r.get("error")}


def label_many(scripts: list[str], workers: int = 8) -> list[dict]:
    with ThreadPoolExecutor(workers) as ex:
        return list(ex.map(label, scripts))
