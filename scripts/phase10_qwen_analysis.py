"""Exploratory Qwen3.8-27B repair evaluation (decisions.md D24): results/phase10_qwen/*.csv + summary.md.

Writes nothing outside results/phase10_qwen/ (paper tables and results/*.csv stay untouched). Raw numbers
(not audit-corrected), seed 2027 only, Phase 5 test items. Hosted models are shown for comparison on the same items.
"""
from __future__ import annotations

import sys
import warnings

import numpy as np
import pandas as pd

from rwm.analysis.glossary import QWEN_KEYS, glossary_md
from rwm.analysis.load import fol_false_alarm, load_eval
from rwm.analysis.stats import cluster_bootstrap, holm, mcnemar_exact, scr_counts
from rwm.config import RESULTS

warnings.filterwarnings("ignore", message=".*lsuffix.*")
OUT = RESULTS / "phase10_qwen"
MODELS = ["qwen38", "haiku", "sonnet", "gpt5"]
PIPES = ["zero_shot", "llm_diag", "drago", "cover_td"]
REL = ["equivalent", "over_constrained", "under_constrained", "mixed", "objective_only", "inconclusive",
       "probe_consistent", "probe_inconsistent"]


def accuracy(F: pd.DataFrame) -> pd.DataFrame:
    alpha = fol_false_alarm()
    rows = []
    for (b, m, p), g in F.groupby(["benchmark", "model", "pipeline"]):
        s = scr_counts(g)
        lo, hi = cluster_bootstrap(g, lambda d: scr_counts(d)["scr"])
        r = {"benchmark": b, "model": m, "pipeline": p, "n": g.instance_id.nunique(),
             "executable": g.executable.mean(), **s, "scr_ci_lo": lo, "scr_ci_hi": hi,
             "usd_per_item": g.usd.fillna(0).mean(), "llm_calls_per_item": g.n_calls.mean()}
        if g.formalism.iloc[0] == "fol" and not np.isnan(s["scr"]):
            r["scr_noise_corrected"] = max(0.0, (s["scr"] - alpha) / (1 - alpha))
        rows.append(r)
    return pd.DataFrame(rows)


def transitions(D: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for (b, m, p), g in D[D.pipeline != "zero_shot"].groupby(["benchmark", "model", "pipeline"]):
        j = g[g.side == "final"].set_index("instance_id").join(
            g[g.side == "initial"].set_index("instance_id"), lsuffix="_f", rsuffix="_i", how="inner")
        if j.empty:
            continue
        a_i, a_f = j.answer_correct_i.astype(bool), j.answer_correct_f.astype(bool)
        s_i, s_f = (j[c].fillna(False).astype(bool) for c in ("semantic_correct_i", "semantic_correct_f"))
        jj = pd.DataFrame({"instance_id": j.index, "da": a_f.astype(float).values - a_i.astype(float).values,
                           "ds": s_f.astype(float).values - s_i.astype(float).values})
        w2r_t, w2r_s = int((~a_i & a_f & s_f).sum()), int((~a_i & a_f & ~s_f).sum())
        rows.append({"benchmark": b, "model": m, "pipeline": p, "n": len(j), "changed_share": j.changed_f.mean(),
                     "W2R_true": w2r_t, "W2R_spurious": w2r_s, "R2W": int((a_i & ~a_f).sum()),
                     "R2R_still_spurious": int((a_i & a_f & ~s_i & ~s_f).sum()),
                     "R2R_spurious_to_true": int((a_i & a_f & ~s_i & s_f).sum()),
                     "R2R_true_to_spurious": int((a_i & a_f & s_i & ~s_f).sum()),
                     "answer_gain_pp": 100 * jj.da.mean(), "semantic_gain_pp": 100 * jj.ds.mean(),
                     "gap_pp": 100 * (jj.da.mean() - jj.ds.mean()),
                     "gap_ci": cluster_bootstrap(jj, lambda d: 100 * (d.da.mean() - d.ds.mean())),
                     "W2R_spurious_share": w2r_s / (w2r_t + w2r_s) if w2r_t + w2r_s else np.nan})
    return pd.DataFrame(rows)


def significance(F: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for (b, m), g in F.groupby(["benchmark", "model"]):
        base = g[g.pipeline == "zero_shot"].set_index("instance_id")
        for p in sorted(set(g.pipeline) - {"zero_shot"}):
            j = base.join(g[g.pipeline == p].set_index("instance_id"), lsuffix="_z", rsuffix="_p", how="inner")
            for metric, col in (("E0", "answer_correct"), ("semantic", "semantic_correct")):
                t = mcnemar_exact(j[f"{col}_z"].fillna(False).astype(bool).values,
                                  j[f"{col}_p"].fillna(False).astype(bool).values)
                rows.append({"benchmark": b, "model": m, "pipeline": p, "metric": metric, "n_pairs": len(j), **t})
    S = pd.DataFrame(rows)
    for metric in ("E0", "semantic"):
        idx = (S.metric == metric) & (S.model == "qwen38")
        S.loc[idx, "p_holm_qwen"] = holm(list(S.loc[idx, "p"]))
    return S


def relations(F: pd.DataFrame) -> pd.DataFrame:
    A = F[F.answer_correct & (F.model == "qwen38")]
    R = A.groupby(["benchmark", "pipeline"]).relation.value_counts(normalize=True).unstack(fill_value=0)
    return R[[c for c in REL if c in R.columns]].reset_index()


def pct(x):
    return "–" if x is None or (isinstance(x, float) and np.isnan(x)) else f"{100 * x:.1f}"


def summary(A, TR, S, R) -> str:
    L = ["# Exploratory repair evaluation with Qwen3.8-27B (D24)", "",
         "Outside the paper's scope: not preregistered, seed 2027, Phase 5 test items, raw (not audit-corrected) "
         "semantic labels. Hosted models are shown on the same items for comparison. COVER-TD is reference-informed.",
         "", "## Accuracy and SCR (%)", "",
         "| Benchmark | Model | Pipeline | n | Exec | E0 | Sem | SCR [lo, hi] | Inc |", "|---|---|---|---|---|---|---|---|---|"]
    A = A.assign(mo=A.model.map({m: i for i, m in enumerate(MODELS)}),
                 po=A.pipeline.map({p: i for i, p in enumerate(PIPES)})).sort_values(["benchmark", "mo", "po"])
    for r in A.itertuples():
        L.append(f"| {r.benchmark} | {r.model} | {r.pipeline} | {r.n} | {pct(r.executable)} | {pct(r.acc_e0)} | "
                 f"{pct(r.acc_sem)} | {pct(r.scr)} [{pct(r.scr_lower)}, {pct(r.scr_upper)}] | "
                 f"{pct(r.inconclusive_share)} |")
    L += ["", "## Repair transitions vs own zero-shot start (Qwen)", "",
          "| Benchmark | Pipeline | n | changed | W2R true | W2R spurious | R2W | ΔE0 (pp) | Δsem (pp) "
          "| gap (pp) [95% CI] |", "|---|---|---|---|---|---|---|---|---|---|"]
    for r in TR[TR.model == "qwen38"].itertuples():
        L.append(f"| {r.benchmark} | {r.pipeline} | {r.n} | {pct(r.changed_share)} | {r.W2R_true} | {r.W2R_spurious} "
                 f"| {r.R2W} | {r.answer_gain_pp:+.1f} | {r.semantic_gain_pp:+.1f} | {r.gap_pp:+.1f} "
                 f"[{r.gap_ci[0]:+.1f}, {r.gap_ci[1]:+.1f}] |")
    L += ["", "## Exact McNemar vs zero-shot (Qwen; Holm over Qwen tests per metric)", "",
          "| Benchmark | Pipeline | Metric | fixes/breaks | p | p_holm |", "|---|---|---|---|---|---|"]
    for r in S[S.model == "qwen38"].itertuples():
        L.append(f"| {r.benchmark} | {r.pipeline} | {r.metric} | {r.fixes}/{r.breaks} | {r.p:.3g} | "
                 f"{r.p_holm_qwen:.3g} |")
    L += ["", "## Relation classes among Qwen answer-correct artifacts (share)", "",
          "| " + " | ".join(R.columns) + " |", "|" + "---|" * len(R.columns)]
    L += ["| " + " | ".join(f"{v:.2f}" if isinstance(v, float) else str(v) for v in row) + " |"
          for row in R.itertuples(index=False)]
    return "\n".join(L) + "\n\n" + glossary_md(QWEN_KEYS)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    D = load_eval(include_exploratory=True)
    D = D[D.model.isin(MODELS) & D.pipeline.isin(PIPES) & (D.formalism == "csp")]  # CSP only (D24 scope update)
    q_items = set(zip(D[D.model == "qwen38"].benchmark, D[D.model == "qwen38"].instance_id))
    keep = np.array([(b, i) in q_items for b, i in zip(D.benchmark, D.instance_id)])
    D = D[keep & (D.seed == 2027).values]
    if D.empty:
        print("no Qwen evaluation data")
        return 1
    F = D[D.side == "final"]
    A, TR, S, R = accuracy(F), transitions(D), significance(F), relations(F)
    for name, df in (("accuracy", A), ("transitions", TR), ("significance", S), ("relations_qwen", R)):
        df.to_csv(OUT / f"{name}.csv", index=False)
    (OUT / "summary.md").write_text(summary(A, TR, S, R))
    print((OUT / "summary.md").read_text())
    return 0


if __name__ == "__main__":
    sys.exit(main())
