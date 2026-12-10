"""FOL benchmarks: corrected FOLIO validation (Brunello et al. release) and ProverQA-hard.

Record: benchmark, instance_id, story_id, premises (NL text), conclusion (NL), label (True/False/Uncertain),
probes [{probe_id, nl, label, source}], gold (gold FOL for noise floor; never shown to generators).
"""
from __future__ import annotations

import json
import re

from rwm.config import RAW

FOLIO_FIXED = RAW / "folio_fixed" / "core" / "dataset" / "datasets" / "folio" / "dataset_rawpairs.jsonl"
PROVERQA_HARD = RAW / "hf" / "opendatalab__ProverQA" / "dev" / "hard.json"

# Stories whose curated gold premises are jointly unsatisfiable (gold labels follow by explosion); excluded,
# see docs/decisions.md.
FOLIO_INCONSISTENT_STORIES = {"368", "435"}


def load_folio(include_inconsistent: bool = False) -> list[dict]:
    rows = [json.loads(l) for l in FOLIO_FIXED.open()]
    stories = {r["id"].split("_")[1]: r for r in rows if r["id"].startswith("story")}
    concl = [r for r in rows if r["id"].startswith("concl")]
    by_story: dict[str, list] = {}
    for c in concl:
        by_story.setdefault(c["id"].split("_")[1], []).append(c)
    out = []
    for c in concl:
        sid = c["id"].split("_")[1]
        if sid in FOLIO_INCONSISTENT_STORIES and not include_inconsistent:
            continue
        s = stories[sid]
        sibs = [x for x in by_story[sid] if x["id"] != c["id"]]
        out.append({
            "benchmark": "folio", "instance_id": c["id"], "story_id": sid,
            "premises": s["NL_sentence"].strip(), "conclusion": c["NL_sentence"].strip(), "label": c["label"],
            "probes": [{"probe_id": x["id"], "nl": x["NL_sentence"].strip(), "label": x["label"], "source": "sibling"}
                       for x in sibs],
            "gold": {"premises_fol": [s["FOL_sentence_new"]] + ([c["NLI_requires_more_info"]]
                                                                 if c.get("NLI_requires_more_info") else []),
                     "conclusion_fol": c["FOL_sentence_new"],
                     "sibling_fol": {x["id"]: x["FOL_sentence_new"] for x in sibs},
                     "needs_background": bool(c.get("NLI_requires_more_info"))},
        })
    return out


ANSWER = {"A": "True", "B": "False", "C": "Uncertain"}


def _proverqa_conclusion(question: str) -> str:
    m = re.search(r"true, false, or uncertain\?\s*(.*)$", question, re.S)
    return (m.group(1) if m else question).strip()


def load_proverqa() -> list[dict]:
    data = json.load(PROVERQA_HARD.open())
    out = []
    for x in data:
        concl = _proverqa_conclusion(x["question"])
        facts = re.findall(r"^conclusion:\s*(.+?)\s*$", x["reasoning"], re.M)
        seen, probes = set(), []
        for i, f in enumerate(facts):
            if f.lower() == concl.lower() or f in seen:
                continue
            seen.add(f)
            pid = f"pqa{x['id']}_f{i}"
            probes.append({"probe_id": pid, "nl": f, "label": "True", "source": "chain_fact"})
            # negation probe: gold False; formalized as (not phi) of the positive probe's formula (no extra LLM call)
            probes.append({"probe_id": pid + "_neg", "nl": f"It is not the case that: {f}", "label": "False",
                           "source": "chain_fact_negation", "negates": pid})
        out.append({"benchmark": "proverqa_hard", "instance_id": f"pqa_hard_{x['id']}", "story_id": str(x["id"]),
                    "premises": x["context"].strip(), "conclusion": concl, "label": ANSWER[x["answer"]],
                    "probes": [{"probe_id": f"pqa{x['id']}_concl", "nl": concl, "label": ANSWER[x["answer"]],
                                "source": "instance_conclusion"}] + probes,
                    "gold": {"nl2fol": x["nl2fol"], "conclusion_fol": x["conclusion_fol"]}})
    return out
