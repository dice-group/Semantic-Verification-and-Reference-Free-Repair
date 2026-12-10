"""Relation classes between candidate and reference, computed from the two directed E2 checks (and E1)."""
from __future__ import annotations

CLASSES = ["equivalent", "over_constrained", "under_constrained", "mixed", "empty_candidate", "objective_only",
           "inconclusive"]


def relation(fp: dict | None, fn: dict | None, candidate_empty: bool = False, e1: bool | None = None,
             is_opt: bool = False) -> str:
    """fp: direction cand \\ ref; fn: direction ref \\ cand (each {"found": True|False|None, ...})."""
    if candidate_empty:
        return "empty_candidate"
    if fp is None or fn is None:
        return "inconclusive"
    f, n = fp.get("found"), fn.get("found")
    if f is True and n is True:
        return "mixed"
    if f is True and n is False:
        return "under_constrained"
    if f is False and n is True:
        return "over_constrained"
    if f is False and n is False:
        if is_opt and e1 is False:
            return "objective_only"
        if is_opt and e1 is None:
            return "inconclusive"
        return "equivalent"
    # one side found a witness, the other undetermined: the class is partially known
    if f is True and n is None:
        return "under_or_mixed"
    if n is True and f is None:
        return "over_or_mixed"
    return "inconclusive"


def evidence(fp: dict | None, fn: dict | None) -> str:
    if fp is None or fn is None:
        return "inconclusive"
    if fp.get("found") is True or fn.get("found") is True:
        return "certified"  # a non-equivalence witness is always checkable
    evs = {fp.get("evidence"), fn.get("evidence")}
    if evs == {"certified"}:
        return "certified"
    if "inconclusive" in evs:
        return "inconclusive"
    return "bounded"


def semantic_correct(rel: str, is_opt: bool) -> bool | None:
    """True/False when decided; None when inconclusive."""
    if rel == "equivalent":
        return True
    if rel in ("inconclusive",):
        return None
    return False
