"""Audit sampling: up to 100 answer-correct-but-non-equivalent artifacts, stratified by benchmark x relation class,
plus 30 equivalent controls. Cases are shuffled and blind (the key with the automatic verdict is kept apart)."""
from __future__ import annotations

import json
import random

import pandas as pd

from rwm.config import ROOT, RUNS

AUDIT = ROOT / "audit"
N_SPURIOUS, N_CONTROL, SEED = 100, 30, 2027


def _artifact(row) -> str:
    p = RUNS / "artifacts" / row.pipeline / row.benchmark / f"{row.model}__{row.seed}.jsonl"
    for line in p.open():
        r = json.loads(line)
        if r["instance_id"] == row.instance_id:
            return r["artifact"] if row.side == "final" else r["initial_artifact"]
    return ""


def _eval(row) -> dict:
    p = RUNS / "eval" / row.pipeline / row.benchmark / f"{row.model}__{row.seed}.jsonl"
    for line in p.open():
        r = json.loads(line)
        if r["instance_id"] == row.instance_id:
            ev = r[row.side]
            return r["final"] if ev == "same" else ev
    return {}


def sample(df: pd.DataFrame) -> list[dict]:
    rng = random.Random(SEED)
    c = df[(df.side == "final") & df.answer_correct]
    # one case per (benchmark, instance, artifact text) to avoid auditing duplicates across seeds/pipelines
    spur = c[c.semantic_correct == False].copy()  # noqa: E712
    ctrl = c[c.semantic_correct == True].copy()  # noqa: E712
    spur["stratum"] = spur.benchmark + "/" + spur.relation.astype(str)
    strata = {k: list(g.itertuples()) for k, g in spur.groupby("stratum")}
    for v in strata.values():
        rng.shuffle(v)
    chosen, seen = [], set()
    while len(chosen) < N_SPURIOUS and any(strata.values()):  # round-robin across strata
        for k in sorted(strata):
            while strata[k]:
                row = strata[k].pop()
                key = (row.benchmark, row.instance_id, hash(_artifact(row)))
                if key not in seen:
                    seen.add(key)
                    chosen.append(("spurious", row))
                    break
            if len(chosen) >= N_SPURIOUS:
                break
    ctl_rows = list(ctrl.itertuples())
    rng.shuffle(ctl_rows)
    by_b: dict[str, list] = {}
    for r in ctl_rows:
        by_b.setdefault(r.benchmark, []).append(r)
    k = 0
    while k < N_CONTROL and any(by_b.values()):
        for b in sorted(by_b):
            if by_b[b] and k < N_CONTROL:
                chosen.append(("control", by_b[b].pop()))
                k += 1
    rng.shuffle(chosen)
    cases = []
    for i, (kind, row) in enumerate(chosen, 1):
        cases.append({"case_id": f"A{i:03d}", "kind": kind, "benchmark": row.benchmark,
                      "instance_id": row.instance_id, "model": row.model, "pipeline": row.pipeline,
                      "seed": int(row.seed), "side": row.side, "relation": row.relation,
                      "artifact": _artifact(row), "eval": _eval(row)})
    return cases
