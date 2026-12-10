"""Theory probing: the FOL analogue of test-suite accuracy.

For an artifact theory T_i (declarations + premise assertions), a fixed probe formalizer (the strongest configured
model, cached) translates a set of NL statements with known gold labels about the same premises into T_i's signature.
Each probe formula is labelled against T_i with z3. T_i is probe-consistent iff every conclusive probe gets its gold
label. A probe that needs new symbols, does not parse, or gets `solver_unknown` is inconclusive.
"""
from __future__ import annotations

import json
import re

from rwm.config import load_config
from rwm.fol.evaluate import label
from rwm.fol.smt import split_artifact, theory_text
from rwm.llm.client import LLM, Request

PROBE_SYSTEM = "You are an expert in first-order logic and in the SMT-LIB 2 language."

PROBE_TEMPLATE = """Below are natural-language premises and an SMT-LIB 2 theory that formalizes them. Translate each \
additional natural-language statement into an SMT-LIB 2 Boolean formula over the theory's EXISTING signature, so that \
it can be checked against the theory.

Rules:
- Use only the sorts, constants, functions and predicates declared in the theory. Do not declare new symbols and do \
not modify the theory.
- Translate each statement faithfully according to its natural-language meaning; do not adapt it to make it agree or \
disagree with the theory.
- You may use quantifiers over the declared sort(s), e.g. (forall ((x Entity)) ...).
- If a statement cannot be expressed with the existing symbols, give "formula": null and "needs_new_symbol": true.

Natural-language premises:
{premises}

Theory:
```smt2
{theory}
```

Statements:
{statements}

Answer with a JSON array only, one object per statement, in order:
[{{"id": "S1", "formula": "(...)", "needs_new_symbol": false}}, ...]"""

CONCLUSIVE = {"True", "False", "Uncertain"}


def _positive_probes(item: dict) -> list[dict]:
    return [p for p in item["probes"] if "negates" not in p]


def probe_request(item: dict, theory: str, probes: list[dict], phase_seed: int = 2027) -> Request:
    model = load_config().strongest_model.id
    stmts = "\n".join(f"S{i + 1}: {p['nl']}" for i, p in enumerate(probes))
    user = PROBE_TEMPLATE.format(premises=item["premises"], theory=theory, statements=stmts)
    return Request(model, PROBE_SYSTEM, (("user", user),), max_tokens=min(4096, 300 + 250 * len(probes)),
                   seed=phase_seed, tag="probe_formalize")


def parse_probe_response(text: str, n: int) -> list[dict]:
    out = [{"formula": None, "needs_new_symbol": False, "parse": "missing"} for _ in range(n)]
    arr = _last_json_array(text)
    if arr is None:
        return out
    for k, obj in enumerate(arr):
        if not isinstance(obj, dict):
            continue
        idx = k
        mid = re.match(r"S(\d+)$", str(obj.get("id", "")))
        if mid:
            idx = int(mid.group(1)) - 1
        if 0 <= idx < n:
            f = obj.get("formula")
            out[idx] = {"formula": f.strip() if isinstance(f, str) and f.strip() else None,
                        "needs_new_symbol": bool(obj.get("needs_new_symbol")), "parse": "ok"}
    return out


def _last_json_array(text: str):
    """The last parseable JSON array in the text (fenced ```json blocks first; the model sometimes reasons first)."""
    for block in reversed(re.findall(r"```(?:json)?\s*\n(.*?)```", text, re.S)):
        try:
            arr = json.loads(block)
            if isinstance(arr, list):
                return arr
        except json.JSONDecodeError:
            pass
    end = text.rfind("]")
    for start in [i for i, ch in enumerate(text) if ch == "["][::-1]:
        if start >= end:
            continue
        try:
            arr = json.loads(text[start:end + 1])
            if isinstance(arr, list) and (not arr or isinstance(arr[0], dict)):
                return arr
        except json.JSONDecodeError:
            continue
    return None


def score_probes(item: dict, script_for_labels: str, probes: list[dict], parsed: list[dict]) -> dict:
    """Label positive probes and derived negation probes against the theory; summarise."""
    formulas = [p["formula"] for p in parsed]
    neg = [p for p in item["probes"] if "negates" in p]
    pos_index = {p["probe_id"]: i for i, p in enumerate(probes)}
    neg_formulas = [f"(not {formulas[pos_index[p['negates']]]})" if formulas[pos_index.get(p["negates"], 0)]
                    and p["negates"] in pos_index else None for p in neg]
    res = label(script_for_labels, formulas + neg_formulas, with_conclusion=False)
    labs = [r["label"] for r in res["probes"]]
    details = []
    for p, q, lab in zip(probes + neg, parsed + [{"needs_new_symbol": False}] * len(neg), labs):
        status = ("needs_new_symbol" if q.get("needs_new_symbol") else
                  "no_formula" if lab == "no_formula" else
                  "conclusive" if lab in CONCLUSIVE else "inconclusive")
        details.append({"probe_id": p["probe_id"], "source": p["source"], "gold": p["label"], "label": lab,
                        "status": status, "ok": (lab == p["label"]) if status == "conclusive" else None})
    # negation probes are logically redundant (decisions.md D8): summary statistics use positive probes only
    main = [d for d in details if d["source"] != "chain_fact_negation"]
    conclusive = [d for d in main if d["status"] == "conclusive"]
    fails = [d for d in conclusive if not d["ok"]]
    return {"n_probes": len(main), "n_conclusive": len(conclusive), "n_fail": len(fails),
            "n_needs_new_symbol": sum(d["status"] == "needs_new_symbol" for d in main),
            "consistent": (len(fails) == 0) if conclusive else None, "details": details}


def probe_many(pairs: list[tuple[dict, str]], phase: str) -> list[dict]:
    """pairs: (item, artifact script). One probe-formalizer call per artifact theory (batched, cached)."""
    llm = LLM(phase)
    reqs, metas, out = [], [], [None] * len(pairs)
    for k, (item, script) in enumerate(pairs):
        probes = _positive_probes(item)
        if not probes:
            out[k] = {"n_probes": 0, "n_conclusive": 0, "n_fail": 0, "n_needs_new_symbol": 0, "consistent": None,
                      "details": [], "reason": "no_probes"}
            continue
        parts = split_artifact(script)
        theory = theory_text(parts)
        reqs.append(probe_request(item, theory, probes))
        metas.append((k, item, probes, "\n".join(parts["decls"] + parts["asserts"])))
    if reqs:
        resps = llm.complete_many(reqs)
        for (k, item, probes, theory_script), resp in zip(metas, resps):
            parsed = parse_probe_response(resp.text, len(probes))
            r = score_probes(item, theory_script, probes, parsed)
            r["call"] = resp.key
            out[k] = r
    return out


def probe_artifact(item: dict, script: str, phase: str | None) -> dict:
    return probe_many([(item, script)], phase or "probes")[0]
