"""Inter-annotator agreement (Cohen's kappa) and audit-corrected SCR inputs from audit/labels.csv.

Run: python -m rwm.audit.agreement
"""
from __future__ import annotations

import json

import pandas as pd
from sklearn.metrics import cohen_kappa_score

from rwm.audit.sample import AUDIT

# Disagreements are resolved in favour of this annotator (decisions.md D20).
ADJUDICATOR = "bill"


def load_labels() -> pd.DataFrame:
    df = pd.read_csv(AUDIT / "labels.csv", dtype=str).fillna("")
    df["label"] = df.label.str.strip()
    return df[df.label != ""]


def final_labels(df: pd.DataFrame) -> pd.Series:
    """One label per case: the shared label, else the adjudicator's, else the only label given."""
    def pick(g: pd.DataFrame) -> str:
        labs = set(g.label)
        if len(labs) == 1:
            return labs.pop()
        adj = g[g.annotator == ADJUDICATOR]
        return adj.label.iloc[0] if len(adj) else g.label.mode().iloc[0]
    return df.groupby("case_id")[["annotator", "label"]].apply(pick)


def agreement() -> dict:
    df = load_labels()
    if df.empty:
        return {"status": "pending", "n_labelled": 0}
    piv = df.pivot_table(index="case_id", columns="annotator", values="label", aggfunc="first")
    anns = list(piv.columns)
    out = {"status": "ok", "annotators": anns, "n_labelled": int(len(piv))}
    if len(anns) >= 2:
        both = piv.dropna(subset=anns[:2])
        out["n_double"] = int(len(both))
        out["kappa"] = float(cohen_kappa_score(both[anns[0]], both[anns[1]])) if len(both) else None
        out["n_disagree"] = int((both[anns[0]] != both[anns[1]]).sum())
    out["adjudication"] = f"disagreements resolved by {ADJUDICATOR}"
    key = pd.DataFrame(json.loads((AUDIT / "key.json").read_text())).set_index("case_id")
    merged = key.join(final_labels(df).rename("label"), how="inner")
    sp = merged[merged.kind == "spurious"]
    ctl = merged[merged.kind == "control"]
    out["label_counts"] = {k: merged[merged.kind == k].label.value_counts().to_dict() for k in ("spurious", "control")}
    out["control_flagged_rate"] = float((ctl.label != "equivalent_after_all").mean()) if len(ctl) else None
    out["harness_bug_rate"] = float((sp.label == "harness_bug").mean()) if len(sp) else None
    out["candidate_error_share_by_benchmark"] = sp.groupby("benchmark").label.apply(
        lambda s: float((s == "candidate_error").mean())).to_dict()
    out["reference_errors"] = merged[merged.label == "reference_error"].reset_index()[
        ["case_id", "benchmark", "instance_id"]].to_dict("records")
    return out


if __name__ == "__main__":
    res = agreement()
    (AUDIT / "agreement.json").write_text(json.dumps(res, indent=2) + "\n")
    print(json.dumps(res, indent=2))
