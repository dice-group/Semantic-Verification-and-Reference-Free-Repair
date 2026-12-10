"""Statistics: instance-clustered bootstrap, SCR with inconclusive bounds, exact McNemar with Holm correction."""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.stats import binomtest, kendalltau
from statsmodels.stats.multitest import multipletests

N_BOOT = 1000
RNG_SEED = 2027


def scr_counts(df: pd.DataFrame) -> dict:
    """df: rows (final side) of one configuration. SCR = P(not semantic | answer-correct)."""
    c = df[df.answer_correct]
    n = len(c)
    non = int((c.semantic_correct == False).sum())  # noqa: E712
    inc = int(c.semantic_correct.isna().sum())
    dec = n - inc
    return {"n": len(df), "n_correct": n, "n_spurious": non, "n_inconclusive": inc,
            "scr": non / dec if dec else np.nan, "scr_lower": non / n if n else np.nan,
            "scr_upper": (non + inc) / n if n else np.nan,
            "acc_e0": n / len(df) if len(df) else np.nan,
            "acc_sem": int((c.semantic_correct == True).sum()) / len(df) if len(df) else np.nan,  # noqa: E712
            "acc_sem_upper": (n - non) / len(df) if len(df) else np.nan,
            "inconclusive_share": inc / n if n else np.nan}


def cluster_bootstrap(df: pd.DataFrame, stat, n_boot: int = N_BOOT, seed: int = RNG_SEED) -> tuple[float, float]:
    """95% percentile CI, resampling instances (all seeds/rows of an instance move together)."""
    groups = [g for _, g in df.groupby("instance_id")]
    if not groups:
        return (np.nan, np.nan)
    rng = np.random.default_rng(seed)
    vals = []
    for _ in range(n_boot):
        idx = rng.integers(0, len(groups), len(groups))
        sample = pd.concat([groups[i] for i in idx])
        v = stat(sample)
        if v is not None and not np.isnan(v):
            vals.append(v)
    if not vals:
        return (np.nan, np.nan)
    return float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))


def mcnemar_exact(a: np.ndarray, b: np.ndarray) -> dict:
    """Paired item-level correctness (bool arrays). Exact binomial test on discordant pairs."""
    a, b = np.asarray(a, bool), np.asarray(b, bool)
    fixes = int((~a & b).sum())
    breaks = int((a & ~b).sum())
    n = fixes + breaks
    p = binomtest(fixes, n, 0.5).pvalue if n else 1.0
    return {"fixes": fixes, "breaks": breaks, "p": p}


def holm(pvals: list[float]) -> list[float]:
    if not pvals:
        return []
    return list(multipletests(pvals, method="holm")[1])


def kendall(x, y) -> tuple[float, float]:
    if len(x) < 2:
        return (np.nan, np.nan)
    t = kendalltau(x, y)
    return float(t.statistic), float(t.pvalue)
