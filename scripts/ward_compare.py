"""Compare WARD with the cached baselines on the Phase 9a pilot items (same items, same evaluator, same metrics).

Writes results/phase9a/ward_compare[_dev].csv (per benchmark x model x method) and ward_mcnemar[_dev].csv.
New model rows are added to prior results, existing model rows are refreshed, and pooled/McNemar totals are updated.
Transitions are relative to the zero-shot artifact R1(m), which is every method's starting point.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd
from scipy.stats import binomtest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from phase9a_pilot import RES, sample_ids  # noqa: E402
from rwm.analysis.load import load_eval  # noqa: E402
from rwm.pipelines.base import split_items  # noqa: E402

METHODS = ["zero_shot", "llm_diag", "drago", "ward_target", "ward_select", "ward_select_norepair", "ward_select_same",
           "ward_select_cross", "cover_td"]
LABEL = {"cover_td": "cover_td (ref-informed)"}
COMPARE_KEY = ["benchmark", "model", "method"]
MCNEMAR_KEY = ["method", "vs", "benchmark"]
MCNEMAR_COLUMNS = MCNEMAR_KEY + ["n", "sem_wins", "sem_losses", "mcnemar_p"]


def merge_ward_results(current: pd.DataFrame, previous: pd.DataFrame) -> pd.DataFrame:
    """Upsert per-model comparisons, preserve prior models, and recalculate pooled rows."""
    current = current[current.model != "pooled"]
    if not previous.empty:
        previous = previous[previous.model != "pooled"]
    per_model = (pd.concat([previous, current], ignore_index=True, sort=False)
                 .drop_duplicates(subset=COMPARE_KEY, keep="last"))
    pooled = []
    for (b, p), g in per_model.groupby(["benchmark", "method"]):
        w = g.n
        pooled.append({"benchmark": b, "model": "pooled", "method": p, "n": int(w.sum()),
                       **{c: (g[c] * w).sum() / w.sum() for c in ("E0", "Sem", "usd_per_item", "calls_per_item")},
                       **{c: int(g[c].sum()) for c in ("W2R_true", "W2R_spurious", "R2W", "S2notS", "notS2S",
                                                       "inconclusive")}})
    return pd.concat([per_model, pd.DataFrame(pooled)], ignore_index=True)


def merge_mcnemar_results(current: pd.DataFrame, previous: pd.DataFrame) -> pd.DataFrame:
    """Add new-model McNemar counts to prior aggregates and recompute exact p-values."""
    if not previous.empty:
        previous = previous.drop_duplicates(subset=MCNEMAR_KEY, keep="last")
    if not current.empty:
        current = current.drop_duplicates(subset=MCNEMAR_KEY, keep="last")
    combined = pd.concat([previous, current], ignore_index=True, sort=False)
    if combined.empty:
        return pd.DataFrame(columns=MCNEMAR_COLUMNS)
    out = combined.groupby(MCNEMAR_KEY, as_index=False)[["n", "sem_wins", "sem_losses"]].sum()
    out["mcnemar_p"] = [binomtest(int(w), int(w + l)).pvalue if w + l else 1.0
                        for w, l in zip(out.sem_wins, out.sem_losses)]
    return out[MCNEMAR_COLUMNS]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--items", default="pilot", choices=["pilot", "dev"])
    items = ap.parse_args(argv).items
    df = load_eval(METHODS, include_dev=items == "dev", include_exploratory=True)
    df = df[df.benchmark.isin(["cpbench101", "dcpbench_open"])]
    ids = {b: set(sample_ids(b)) if items == "pilot" else {it["instance_id"] for it in split_items(b, "dev")}
           for b in ("cpbench101", "dcpbench_open")}
    df = df[[iid in ids[b] for b, iid in zip(df.benchmark, df.instance_id)]]
    fin = df[df.side == "final"].set_index(["benchmark", "model", "pipeline", "instance_id"])
    zs = fin.xs("zero_shot", level="pipeline")
    rows, trans = [], []
    for (b, m, p), g in fin.groupby(level=["benchmark", "model", "pipeline"]):
        g = g.droplevel(["benchmark", "model", "pipeline"])
        base = zs.loc[(b, m)].reindex(g.index)
        ac = g.answer_correct.astype(bool)
        sem = g.semantic_correct.fillna(False).astype(bool)  # inconclusive counted as not semantic (lower bound)
        b_ac, b_sem = base.answer_correct.astype(bool), base.semantic_correct.fillna(False).astype(bool)
        w2r = (~b_ac) & ac
        rows.append({"benchmark": b, "model": m, "method": LABEL.get(p, p), "n": len(g),
                     "E0": ac.mean(), "Sem": sem.mean(),
                     "SCR": ((ac & ~sem).sum() / ac.sum()) if ac.sum() else None,
                     "inconclusive": int((ac & g.semantic_correct.isna()).sum()),
                     "W2R_true": int((w2r & sem).sum()), "W2R_spurious": int((w2r & ~sem).sum()),
                     "R2W": int((b_ac & ~ac).sum()), "S2notS": int((b_sem & ~sem).sum()),
                     "notS2S": int((~b_sem & sem).sum()),
                     "usd_per_item": pd.to_numeric(g.usd, errors="coerce").mean(),
                     "calls_per_item": pd.to_numeric(g.n_calls, errors="coerce").mean()})
    current = pd.DataFrame(rows)
    RES.mkdir(parents=True, exist_ok=True)
    sfx = "" if items == "pilot" else "_dev"
    out_path = RES / f"ward_compare{sfx}.csv"
    mcnemar_path = RES / f"ward_mcnemar{sfx}.csv"
    previous = pd.read_csv(out_path) if out_path.exists() else pd.DataFrame()
    prior_models = set(previous.loc[previous.model != "pooled", "model"]) if not previous.empty else set()
    new_models = set(current.model) - prior_models
    out = merge_ward_results(current, previous)
    # exact McNemar on semantic correctness: each method vs DRAGO and vs zero-shot, pooled over models
    new_fin = fin[fin.index.get_level_values("model").isin(new_models)]
    for ref in ("drago", "zero_shot"):
        for p in METHODS[1:-1]:
            if p == ref:
                continue
            for b in ("cpbench101", "dcpbench_open", "both"):
                sel = new_fin if b == "both" else new_fin[
                    new_fin.index.get_level_values("benchmark") == b]
                try:
                    a = sel.xs(p, level="pipeline").semantic_correct.fillna(False).astype(bool)
                    r = sel.xs(ref, level="pipeline").semantic_correct.fillna(False).astype(bool)
                except KeyError:
                    continue
                a, r = a.align(r, join="inner")
                win, loss = int((a & ~r).sum()), int((~a & r).sum())
                pv = binomtest(win, win + loss).pvalue if win + loss else 1.0
                trans.append({"method": p, "vs": ref, "benchmark": b, "n": len(a), "sem_wins": win,
                              "sem_losses": loss, "mcnemar_p": pv})
    previous_mcnemar = pd.read_csv(mcnemar_path) if mcnemar_path.exists() else pd.DataFrame()
    mcnemar = merge_mcnemar_results(pd.DataFrame(trans, columns=MCNEMAR_COLUMNS), previous_mcnemar)
    out.to_csv(out_path, index=False)
    mcnemar.to_csv(mcnemar_path, index=False)
    with pd.option_context("display.width", 250, "display.max_columns", 30):
        print(out.round(3).to_string())
        print(mcnemar.round(4).to_string())


if __name__ == "__main__":
    main()
