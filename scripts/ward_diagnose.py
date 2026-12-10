"""Diagnose a WARD run with ground truth (analysis only; uses the reference, never imported by rwm.ward).

For every adjudicated point: was the verdict right (reference membership / optimality)? For every repair: did the
accepted (or rejected) program become semantically correct, and were its justifying verdicts right?

  python scripts/ward_diagnose.py --model haiku [--tag _norepair] [--items pilot|dev]
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

from rwm.config import RESULTS, RUNS, load_config  # noqa: E402
from rwm.csp.evaluate import _key, cache, print_keys, references  # noqa: E402
from rwm.sandbox.run_python import run_job  # noqa: E402


def truth(bench, iid, points):
    ref = references()[(bench, iid)]
    keys = print_keys(bench, iid)
    T = load_config().solver["timeout_s"]
    key = _key("truth-v1", ref["code"], keys, ref.get("optimum"), points, T)
    hit = cache().get(key)
    if hit is not None:
        return hit["truth"]
    res = run_job("rwm.pilot9a.pairs_worker:truth_points", {"ref_code": ref["code"], "keys": keys, "points": points,
                                                            "ref_optimum": ref.get("optimum"), "timeout_s": T},
                  timeout=600, mem_mb=4096)
    if "truth" not in res:
        return [None] * len(points)
    cache().put(key, res)
    return res["truth"]


def gold_label(t):
    """WARD adjudicates feasibility only (the prompt says to ignore the objective), so gold = reference membership."""
    if t is None or t.get("ref_feasible") is None:
        return None
    return "VALID" if t["ref_feasible"] else "INVALID"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="haiku")
    ap.add_argument("--tag", default="")
    ap.add_argument("--benchmarks", nargs="+", default=["cpbench101", "dcpbench_open"])
    a = ap.parse_args(argv)
    rows = []
    for b in a.benchmarks:
        p = RUNS / "ward" / b / f"{a.model}__2027{a.tag}.jsonl"
        for line in p.open():
            r = json.loads(line)
            iid = r["instance_id"]
            J = r["adjudicated"]
            if not J:
                continue
            is_opt = references()[(b, iid)].get("optimum") is not None
            ts = truth(b, iid, [d["y"] for d in J])
            for d, t in zip(J, ts):
                rows.append({"benchmark": b, "instance_id": iid, "source": d["source"], "label": d["label"],
                             "gold": gold_label(t), "is_opt": is_opt, "share": d["share"]})
    df = pd.DataFrame(rows)
    df["right"] = df.label == df.gold
    dec = df[df.gold.notna() & df.label.isin(["VALID", "INVALID"])]
    print(f"adjudicated points: {len(df)}; with gold: {df.gold.notna().sum()}; decided: {len(dec)}")
    print(dec.groupby(["benchmark", "is_opt", "source"]).right.agg(["mean", "size"]).round(3).to_string())
    print("confusion (label x gold):\n", pd.crosstab(dec.label, dec.gold).to_string())
    print("abstentions:", Counter(df.label))
    out = RESULTS / "phase9a" / f"ward_adjudication_truth_{a.model}{a.tag}.csv"
    df.to_csv(out, index=False)
    print("->", out)


if __name__ == "__main__":
    main()
