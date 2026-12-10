"""zero_shot: one generation call per item; the artifact is executed and scored later by the shared evaluators."""
from __future__ import annotations

from rwm.fol.smt import extract_smt
from rwm.llm.client import LLM, Request
from rwm.pipelines.base import base_record, formalism
from rwm.pipelines.prompts import CSP_SYSTEM, FOL_SYSTEM, csp_user_prompt, extract_python, fol_user_prompt

MAX_TOKENS = {"csp": 4096, "fol": 3000}


def generation_request(item: dict, model: str, seed: int) -> Request:
    f = formalism(item["benchmark"])
    if f == "csp":
        return Request(model, CSP_SYSTEM, (("user", csp_user_prompt(item)),), MAX_TOKENS["csp"], seed=seed,
                       tag="csp_generate")
    return Request(model, FOL_SYSTEM, (("user", fol_user_prompt(item)),), MAX_TOKENS["fol"], seed=seed,
                   tag="fol_generate")


def extract_artifact(item: dict, text: str) -> str:
    return extract_python(text) if formalism(item["benchmark"]) == "csp" else extract_smt(text)


def run(items: list[dict], model: str, seed: int, llm: LLM) -> list[dict]:
    reqs = [generation_request(it, model, seed) for it in items]
    resps = llm.complete_many(reqs)
    out = []
    for it, req, resp in zip(items, reqs, resps):
        if resp.meta.get("error"):
            continue  # not stored: retried on the next run
        art = extract_artifact(it, resp.text)
        rec = base_record(it, model, "zero_shot", seed)
        rec.update(artifact=art, initial_artifact=art, raw_response=resp.text, provider_model=resp.provider_model,
                   steps=[{"stage": "generate", "call": resp.key, "stop": resp.stop_reason}],
                   n_calls=1, usd=resp.usd, llm_error=resp.meta.get("error"))
        out.append(rec)
    return out


def supports(benchmark: str) -> bool:
    return True
