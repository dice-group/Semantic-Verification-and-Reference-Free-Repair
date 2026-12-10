"""Run a pipeline over benchmarks x models x seeds, resumably, with dry-run cost estimation and hard budget caps.

Example: python scripts/run_pipeline.py --phase phase1 --pipeline zero_shot --benchmarks cpbench101 folio \
             --models haiku sonnet --seeds 2027 --split dev
"""
from __future__ import annotations

import argparse
import importlib
import logging
import sys

from rwm.llm.client import LLM
from rwm.llm.cost import BudgetExceeded, Ledger
from rwm.pipelines.base import append_records, load_records, split_items

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
log = logging.getLogger("run")

PIPELINES = {p: f"rwm.pipelines.{p}" for p in ("zero_shot", "llm_diag", "cover_td", "cover_oracle", "drago",
                                                "drago3")}


def pipeline_module(name: str):
    return importlib.import_module(PIPELINES[name])


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--phase", required=True)
    ap.add_argument("--pipeline", required=True, choices=sorted(PIPELINES))
    ap.add_argument("--benchmarks", nargs="+", required=True)
    ap.add_argument("--models", nargs="+", required=True)
    ap.add_argument("--seeds", nargs="+", type=int, default=[2027])
    ap.add_argument("--split", default="test", choices=["dev", "test", "all", "phase5"])
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--chunk", type=int, default=400)
    ap.add_argument("--estimate-only", action="store_true")
    a = ap.parse_args(argv)
    mod = pipeline_module(a.pipeline)
    llm = LLM(a.phase)
    ledger = Ledger()

    combos = []
    for b in a.benchmarks:
        if not mod.supports(b):
            log.info("%s does not support %s; skipped", a.pipeline, b)
            continue
        its = split_items(b, a.split)[: a.limit]
        for m in a.models:
            for s in a.seeds:
                done = load_records(a.pipeline, b, m, s)
                todo = [it for it in its if it["instance_id"] not in done]
                if todo:
                    combos.append((b, m, s, todo))
    if not combos:
        log.info("nothing to do")
        return 0
    # ---- dry run: 3 instances of the first seed of each (benchmark, model), then extrapolate
    est_total = 0.0
    for b, m, s, todo in combos:
        first_seed = min(c[2] for c in combos if c[0] == b and c[1] == m)
        if s == first_seed:
            before = ledger.spent()
            dry = todo[:3]
            recs = mod.run(dry, m, s, llm)
            append_records(a.pipeline, b, m, s, recs)
            per_item = (ledger.spent() - before) / max(1, len(dry))
            nominal = sum(r.get("usd", 0.0) for r in recs) / max(1, len(recs))
            log.info("dry run %s/%s/%s: spent %.4f/item (nominal %.4f/item)", a.pipeline, b, m, per_item, nominal)
        n_left = len(todo) - (3 if s == first_seed else 0)
        # per-item cost of the realtime dry run; batch mode halves it, but keep the conservative estimate
        est_total += max(per_item_cache(b, m, a.pipeline, llm), 0.0) * max(0, n_left)
    log.info("estimated remaining cost: $%.2f (phase %s spent %.2f, total spent %.2f)", est_total, a.phase,
             ledger.spent(a.phase), ledger.spent())
    try:
        ledger.check(a.phase, est_total * 0.6)  # batch discount (0.5) + 20% margin
    except BudgetExceeded as e:
        log.error("BUDGET: %s", e)
        print(f"BUDGET_EXCEEDED estimate={est_total:.2f}", file=sys.stderr)
        return 2
    if a.estimate_only:
        return 0
    for b, m, s, todo in combos:
        todo = [it for it in todo if it["instance_id"] not in load_records(a.pipeline, b, m, s)]
        for i in range(0, len(todo), a.chunk):
            recs = mod.run(todo[i:i + a.chunk], m, s, llm)
            append_records(a.pipeline, b, m, s, recs)
            log.info("%s %s %s %s: %d/%d", a.pipeline, b, m, s, min(i + a.chunk, len(todo)), len(todo))
    log.info("done; phase %s spent $%.2f, total $%.2f", a.phase, ledger.spent(a.phase), ledger.spent())
    return 0


_PER_ITEM: dict = {}


def per_item_cache(b, m, pipeline, llm) -> float:
    """Mean nominal cost per item of already-stored records (all seeds) for this pipeline/benchmark/model."""
    key = (b, m, pipeline)
    if key not in _PER_ITEM:
        from rwm.pipelines.base import store_path
        import json
        costs = []
        for p in store_path(pipeline, b, m, 0).parent.glob(f"{m}__*.jsonl"):
            costs += [json.loads(l).get("usd", 0.0) for l in p.open()]
        _PER_ITEM[key] = sum(costs) / len(costs) if costs else 0.05
    return _PER_ITEM[key]


if __name__ == "__main__":
    sys.exit(main())
