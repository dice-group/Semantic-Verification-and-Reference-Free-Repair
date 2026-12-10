"""Semantic error detection (SED) and localization by the diagnostic signals the repair pipelines already compute.

No LLM calls: every signal is read from runs/artifacts, every gold label from runs/eval (decisions.md D19).

Detectors, each applied to the artifact it diagnoses (its pipeline's initial artifact):
- drago:    the deterministic, reference-free diagnostic operator; flags iff a blocking finding (weight > 0) fires.
- llm_diag: execution error (non-runnable) or the same model's self-review; flags unless the review answers NO_ISSUES.
- cover_td: COVER's verifier on the IR0 compilation with tests sampled from the reference (reference-informed); flags
            iff a test fails or the IR is invalid.

Gold: positive = semantic error (not semantic-correct, answer-wrong included); inconclusive verdicts are excluded.
Scope `answer_correct` restricts to answer-correct artifacts, where positive = spurious correctness.

Localization (CSP only): gold location = identifiers of the candidate constraints violated by the FN witness
(over-constrained / mixed artifacts; an under-constrained error is a missing constraint and has no location in the
candidate). A true positive is localized iff the detector's report names at least one gold identifier.
"""
from __future__ import annotations

import ast
import json
import re

import numpy as np
import pandas as pd

from rwm.analysis.stats import cluster_bootstrap
from rwm.config import RUNS

DETECTORS = ("drago", "llm_diag", "cover_td")
KEY = ["benchmark", "instance_id", "model", "seed"]
_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
# identifiers too generic to count as pointing at a constraint (harness names, numpy/cpmpy, English words)
_GENERIC = {"model", "outputs", "cp", "np", "json", "cpmpy", "numpy", "range", "len", "sum", "min", "max", "abs",
            "the", "a", "an", "in", "is", "of", "for", "and", "or", "not", "if", "to", "at", "by", "on", "as",
            "all", "it", "be", "i", "j", "k", "t", "s", "d", "x", "y", "e", "p", "v", "c"}


def _no_issues(feedback: str) -> bool:
    return any(line.strip().strip("#*`. ").upper() == "NO_ISSUES" for line in feedback.splitlines())


def _signal(pipe: str, art: dict) -> tuple[bool, str] | None:
    """(flagged, report text) for the detector of `pipe` on its initial artifact."""
    steps = art.get("steps") or []
    if not steps:
        return None
    s0 = steps[0]
    if pipe == "drago":
        # a first step other than `diagnose` means the initial weight was > 0 (a repair was attempted); the
        # initial findings are those of the first step that records them
        F = next((s["findings"] for s in steps if "findings" in s), [])
        blocking = [f for f in F if f.get("weight", 0) > 0]
        flagged = s0.get("stage") != "diagnose" or bool(blocking)
        return flagged, "\n".join(f"{f['fragment']} {f['evidence']}" for f in blocking)
    if pipe == "llm_diag":
        fb = s0.get("feedback") or ""
        if s0.get("stage") == "error_feedback":
            return True, fb
        return (not _no_issues(fb)), fb
    if pipe == "cover_td":
        v = s0.get("verify") or {}
        return (not v.get("pass")), (s0.get("diag") or "")
    return None


def _cand_identifiers(code: str) -> set[str]:
    """Python names assigned in the candidate plus CPMpy `name=` strings (what witness explanations print)."""
    names = set(re.findall(r"name\s*=\s*['\"]([A-Za-z_]\w*)", code or ""))
    try:
        for node in ast.walk(ast.parse(code or "")):
            if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
                names.add(node.id)
    except SyntaxError:
        pass
    return names - _GENERIC


def _idents(text: str, vocab: set[str]) -> set[str]:
    return set(_IDENT.findall(text or "")) & vocab


def _eval_side(rec: dict, side: str) -> dict | None:
    ev = rec.get(side)
    if ev == "same":
        ev = rec.get("final")
    return ev if isinstance(ev, dict) else None


def _gold_locations(pipe: str) -> dict:
    """KEY -> fn_violated list of the artifact the detector sees (zero-shot final; cover_td initial)."""
    src, side = ("cover_td", "initial") if pipe == "cover_td" else ("zero_shot", "final")
    out = {}
    for ep in sorted((RUNS / "eval" / src).glob("*/*.jsonl")):
        for line in ep.open():
            r = json.loads(line)
            ev = _eval_side(r, side) or {}
            out[(r["benchmark"], r["instance_id"], r["model"], r["run_seed"])] = (ev.get("semantic") or {}).get(
                "fn_violated") or []
    return out


def detection_frame(D: pd.DataFrame) -> pd.DataFrame:
    """One row per (detector, artifact): flagged, gold error, localization fields."""
    gold_zs = D[(D.pipeline == "zero_shot") & (D.side == "final")].set_index(KEY)
    gold_cov = D[(D.pipeline == "cover_td") & (D.side == "initial")].set_index(KEY)
    rows = []
    for pipe in DETECTORS:
        gold = gold_cov if pipe == "cover_td" else gold_zs
        locs = _gold_locations(pipe)
        for ap in sorted((RUNS / "artifacts" / pipe).glob("*/*.jsonl")):
            for line in ap.open():
                a = json.loads(line)
                k = (a["benchmark"], a["instance_id"], a["model"], a["run_seed"])
                if k not in gold.index:
                    continue  # dev split or not evaluated
                sig = _signal(pipe, a)
                g = gold.loc[k]
                if sig is None or pd.isna(g.semantic_correct):
                    continue
                flagged, report = sig
                row = dict(zip(KEY, k), detector=pipe, formalism=g.formalism, flagged=flagged,
                           error=not bool(g.semantic_correct), answer_correct=bool(g.answer_correct),
                           relation=g.relation, localizable=False, localized=None, loc_precision=None)
                gl = locs.get(k) or []
                if flagged and row["error"] and gl and g.formalism == "csp":
                    vocab = _cand_identifiers(a.get("initial_artifact") or "")
                    G = set().union(*(_idents(c, vocab) for c in gl))
                    if G:
                        R = _idents(report, vocab)
                        row.update(localizable=True, localized=bool(R & G),
                                   loc_precision=len(R & G) / len(R) if R else 0.0)
                rows.append(row)
    return pd.DataFrame(rows)


def _prf(g: pd.DataFrame) -> tuple[float, float, float]:
    tp = int((g.flagged & g.error).sum())
    fp = int((g.flagged & ~g.error).sum())
    fn = int((~g.flagged & g.error).sum())
    p = tp / (tp + fp) if tp + fp else np.nan
    r = tp / (tp + fn) if tp + fn else np.nan
    f = 2 * p * r / (p + r) if tp else (0.0 if tp + fp + fn else np.nan)
    return p, r, f


def detection_table(X: pd.DataFrame) -> pd.DataFrame:
    out = []
    for scope in ("all", "answer_correct"):
        S = X if scope == "all" else X[X.answer_correct]
        for (det, b, m), g in S.groupby(["detector", "benchmark", "model"]):
            p, r, f = _prf(g)
            prev = g.error.mean()
            lo, hi = cluster_bootstrap(g, lambda s: _prf(s)[2])
            L = g[g.localizable]
            out.append({"scope": scope, "detector": det, "benchmark": b, "model": m, "n": len(g),
                        "n_error": int(g.error.sum()), "n_flagged": int(g.flagged.sum()),
                        "tp": int((g.flagged & g.error).sum()), "precision": p, "recall": r, "f1": f,
                        "f1_ci_low": lo, "f1_ci_high": hi, "prevalence": prev,
                        "f1_flag_all": 2 * prev / (1 + prev) if prev else 0.0,
                        "n_localizable": len(L),
                        "loc_accuracy": L.localized.mean() if len(L) else np.nan,
                        "loc_precision": L.loc_precision.mean() if len(L) else np.nan})
    return pd.DataFrame(out)
