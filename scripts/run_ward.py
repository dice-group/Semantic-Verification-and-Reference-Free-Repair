"""Run WARD (CSP) and store two pipelines evaluable by scripts/evaluate_runs.py:
  ward_target  the repaired target R1(m) (initial artifact = zero-shot R1(m), for transition analysis)
  ward_select  the selected pool member (deployable output; initial artifact = R1(m))
Full logs (witnesses, verdicts, patches, acceptance decisions) go to runs/ward/<benchmark>/<model>__<seed>.jsonl.

  python scripts/run_ward.py --items pilot --models haiku sonnet              # the Phase 9a pilot sample (30/benchmark)
  python scripts/run_ward.py --items dev --limit 3 --models haiku --dry       # cost probe on 3 dev items
  python scripts/run_ward.py --items dev --limit 3 --models haiku55 --dry    # gateway Haiku 5.5 cost probe
  python scripts/run_ward.py --items dev --limit 3 --models qwen38 --dry      # Qwen-only cost probe

Pool per target model m (K=3): R1(m) = cached zero-shot (seed 2027), R1'(m) = a fresh zero-shot sample (seed 2028),
R4 = cached zero-shot of the other preregistered model. Qwen, Gemma and gateway Haiku use only their own routes,
so their pools omit R4/D4.
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from copy import deepcopy
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))

from rwm.config import ROOT, RUNS
from rwm.llm.client import LLM
from rwm.llm.cost import BudgetExceeded
from rwm.pipelines import zero_shot
from rwm.pipelines.base import append_records, base_record, load_records, split_items
from rwm.pipelines.common import drive
from rwm.ward.loop import procedure

logging.basicConfig(level=logging.WARNING)
WCFG = yaml.safe_load(open(ROOT / "config" / "ward.yaml"))["ward"]
OTHER = {"haiku": "sonnet", "sonnet": "haiku"}
OWN_ONLY_MODELS = {"qwen38", "qwen38_gateway", "gemma4", "haiku55"}
SEED = 2027


def select_items(bench: str, which: str, limit: int | None) -> list[dict]:
    if which == "pilot":
        from phase9a_pilot import sample_ids
        ids = set(sample_ids(bench))
        its = [it for it in split_items(bench, "phase5") if it["instance_id"] in ids]
    else:
        its = split_items(bench, which)
    return its[:limit] if limit else its


POOLS = {  # route name -> (pipeline, model role); "fresh" = a new zero-shot sample (seed 2028) of the target model
    "zs": [("R1", "zero_shot", "own"), ("R1b", "fresh", "own"), ("R4", "zero_shot", "other")],
    "same": [("D1", "drago", "own"), ("L1", "llm_diag", "own"), ("R1b", "fresh", "own")],
    "cross": [("D1", "drago", "own"), ("R1b", "fresh", "own"), ("D4", "drago", "other")],
}


def ward_config_for(model: str) -> dict:
    """Apply a target-model adjudicator override without changing the shared WARD configuration."""
    wcfg = deepcopy(WCFG)
    overrides = wcfg.pop("adjudicator_by_target_model", {})
    wcfg["adjudicator"].update(overrides.get(model, {}))
    return wcfg


def pool_routes(model: str, pool: str) -> list[tuple[str, str, str]]:
    """Return configured routes; exploratory targets without a paired model use no cross-model member."""
    routes = POOLS[pool]
    return [route for route in routes if model not in OWN_ONLY_MODELS or route[2] != "other"]


def routes_for(items, model, llm, pool="zs") -> dict:
    """Pool routes per item from cached pipeline artifacts plus one fresh zero-shot sample (seed 2028)."""
    by_b = {}
    for it in items:
        by_b.setdefault(it["benchmark"], []).append(it)
    out = {}
    for b, its in by_b.items():
        recs = {(p, role): load_records(p, b, model if role == "own" else OTHER[model], SEED)
                for _, p, role in pool_routes(model, pool) if p != "fresh"}
        resp = llm.complete_many([zero_shot.generation_request(it, model, SEED + 1) for it in its])
        for it, r in zip(its, resp):
            iid = it["instance_id"]
            out[iid] = [{"route": name, "code": zero_shot.extract_artifact(it, r.text) if r.text else "", "usd": r.usd}
                        if p == "fresh" else {"route": name, "code": (recs[(p, role)].get(iid) or {}).get("artifact", ""),
                                             "usd": (recs[(p, role)].get(iid) or {}).get("usd", 0.0)}
                        for name, p, role in pool_routes(model, pool)]
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--benchmarks", nargs="+", default=["cpbench101", "dcpbench_open"])
    ap.add_argument("--models", nargs="+", default=["haiku", "sonnet"])
    ap.add_argument("--items", default="pilot", choices=["pilot", "dev", "test", "phase5"])
    ap.add_argument("--limit", type=int)
    ap.add_argument("--phase", default="phase9b")
    ap.add_argument("--tag", default="", help="suffix for ablation runs, e.g. _nocollateral")
    ap.add_argument("--ablation", default="{}", help='JSON, e.g. {"no_collateral": true}')
    ap.add_argument("--pool", default="zs", choices=sorted(POOLS), help="pool composition (see POOLS)")
    ap.add_argument("--dry", action="store_true", help="report the spend of this run and do not store records")
    a = ap.parse_args(argv)
    llm = LLM(a.phase)
    ablation = json.loads(a.ablation)
    spent0 = llm.ledger.spent(a.phase)
    for b in a.benchmarks:
        items = select_items(b, a.items, a.limit)
        for m in a.models:
            wcfg = ward_config_for(m)
            done = load_records("ward_target" + a.tag, b, m, SEED)
            todo = [it for it in items if it["instance_id"] not in done]
            if not todo:
                continue
            routes = routes_for(todo, m, llm, a.pool)
            zs = {iid: r.get("artifact", "") for iid, r in load_records("zero_shot", b, m, SEED).items()}
            gens = [procedure(it, routes[it["instance_id"]], m, SEED, wcfg, ablation) for it in todo]
            try:
                res = drive(gens, llm, workers=wcfg["workers"])
            except BudgetExceeded as e:
                sys.exit(f"BUDGET: {e}")
            if a.dry:
                continue
            logs, tgt, sel = [], [], []
            for it, r in zip(todo, res):
                rt = routes[it["instance_id"]]
                gen_usd = sum(x.get("usd", 0.0) for x in rt)
                for pipe, art, acc in (("ward_target", r["target"], tgt), ("ward_select", r["select"], sel)):
                    rec = base_record(it, m, pipe + a.tag, SEED)
                    rec.update(artifact=art, initial_artifact=zs[it["instance_id"]], n_calls=r["n_calls"] + 1,
                               usd=r["usd"] + gen_usd, n_adjudications=r["n_adjudications"],
                               select_route=r["select_route"])
                    acc.append(rec)
                logs.append({**base_record(it, m, "ward" + a.tag, SEED), "routes": rt, **r})
            append_records("ward_target" + a.tag, b, m, SEED, tgt)
            append_records("ward_select" + a.tag, b, m, SEED, sel)
            p = RUNS / "ward" / b / f"{m}__{SEED}{a.tag}.jsonl"
            p.parent.mkdir(parents=True, exist_ok=True)
            with p.open("a") as f:
                for r in logs:
                    f.write(json.dumps(r) + "\n")
            print(f"{b} {m}: {len(todo)} items done; phase {a.phase} spent ${llm.ledger.spent(a.phase):.2f}")
    print(f"this run: ${llm.ledger.spent(a.phase) - spent0:.2f}")


if __name__ == "__main__":
    main()
