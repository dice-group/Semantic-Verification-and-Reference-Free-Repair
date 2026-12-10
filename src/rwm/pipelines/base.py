"""Shared pipeline infrastructure: items, splits, resumable JSONL artifact store."""
from __future__ import annotations

import json
import random
import re
from functools import lru_cache
from pathlib import Path

from rwm.config import PROCESSED, RUNS

CSP_BENCHMARKS = ("cpbench101", "dcpbench_open")
FOL_BENCHMARKS = ("folio", "proverqa_hard")
SPLIT_SEED = 2027


def formalism(benchmark: str) -> str:
    return "csp" if benchmark in CSP_BENCHMARKS else "fol"


@lru_cache(maxsize=None)
def items(benchmark: str) -> list[dict]:
    if benchmark in CSP_BENCHMARKS:
        from rwm.csp.evaluate import problems, references
        out = []
        for (b, iid), p in sorted(problems().items()):
            if b != benchmark:
                continue
            ref = references()[(b, iid)]
            if not ref.get("ok"):
                continue
            keys = [k for k in ref["keys"] if re.search(r"\b" + re.escape(k) + r"\b", p["description"])]
            out.append({**p, "print_keys": keys or ref["keys"], "is_opt": ref["is_opt"]})
        return out
    from rwm.fol.loader import load_folio, load_proverqa
    return load_folio() if benchmark == "folio" else load_proverqa()


def make_splits() -> dict:
    """10% dev per benchmark (fixed seed). FOLIO is split by story so that sibling probes stay together."""
    splits = {}
    for b in CSP_BENCHMARKS + FOL_BENCHMARKS:
        its = items(b)
        groups = sorted({it.get("story_id", it["instance_id"]) if b == "folio" else it["instance_id"] for it in its})
        rng = random.Random(f"{SPLIT_SEED}-{b}")
        n_dev = max(1, round(0.10 * len(groups)))
        dev_groups = set(rng.sample(groups, n_dev))
        dev = [it["instance_id"] for it in its
               if (it.get("story_id") if b == "folio" else it["instance_id"]) in dev_groups]
        splits[b] = {"dev": sorted(dev), "test": sorted(it["instance_id"] for it in its if it["instance_id"] not in dev)}
    (PROCESSED / "splits.json").write_text(json.dumps({"seed": SPLIT_SEED, "splits": splits}, indent=1))
    return splits


@lru_cache(maxsize=1)
def splits() -> dict:
    p = PROCESSED / "splits.json"
    return json.loads(p.read_text())["splits"] if p.exists() else make_splits()


def split_items(benchmark: str, split: str) -> list[dict]:
    """split in {dev, test, all, phase5}; phase5 = test, except the fixed 200-item ProverQA subsample (D12)."""
    if split == "phase5":
        split = "phase5" if "phase5" in splits()[benchmark] else "test"
    ids = set(splits()[benchmark][split]) if split != "all" else None
    return [it for it in items(benchmark) if ids is None or it["instance_id"] in ids]


def split_of(benchmark: str, instance_id: str) -> str:
    return "dev" if instance_id in set(splits()[benchmark]["dev"]) else "test"


# ----------------------------------------------------------------------------------------------- store

def store_path(pipeline: str, benchmark: str, model: str, seed: int) -> Path:
    return RUNS / "artifacts" / pipeline / benchmark / f"{model}__{seed}.jsonl"


def load_records(pipeline: str, benchmark: str, model: str, seed: int) -> dict:
    p = store_path(pipeline, benchmark, model, seed)
    if not p.exists():
        return {}
    out = {}
    for line in p.open():
        r = json.loads(line)
        out[r["instance_id"]] = r
    return out


def append_records(pipeline: str, benchmark: str, model: str, seed: int, records: list[dict]) -> None:
    p = store_path(pipeline, benchmark, model, seed)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a") as f:
        for r in records:
            f.write(json.dumps(r) + "\n")


def base_record(item: dict, model: str, pipeline: str, seed: int) -> dict:
    return {"benchmark": item["benchmark"], "instance_id": item["instance_id"], "model": model, "pipeline": pipeline,
            "run_seed": seed, "split": split_of(item["benchmark"], item["instance_id"])}
