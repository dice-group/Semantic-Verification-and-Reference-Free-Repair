"""Flatten runs/eval into one DataFrame: one row per (benchmark, instance, model, pipeline, seed, side)."""
from __future__ import annotations

import json

import pandas as pd

from rwm.config import RESULTS, RUNS
from rwm.pipelines.base import formalism

FOL_FALSE_ALARM_FILE = RESULTS / "noise_floor_summary.json"


def _csp_row(ev: dict) -> dict:
    e0 = ev.get("e0", {})
    sem = ev.get("semantic") or {}
    rel = sem.get("relation")
    correct = e0.get("correct") is True
    if not correct:
        semantic = False
    elif rel is None:
        semantic = None
    elif rel == "equivalent":
        semantic = True
    elif rel in ("inconclusive",):
        semantic = None
    else:
        semantic = False
    multi = ev.get("multi") or []
    decided = [m for m in multi if m.get("status") == "ok" or m.get("status", "").startswith("candidate")]
    return {
        "answer_correct": correct, "e0_reason": e0.get("reason"), "executable": bool(ev.get("executable")),
        "timeout": e0.get("reason") in ("candidate_unknown", "sandbox_timeout"),
        "relation": rel if correct else None, "evidence": sem.get("evidence") if correct else None,
        "semantic_correct": semantic, "e1": sem.get("e1"), "e3_violation": (sem.get("e3") or {}).get("found"),
        "jaccard": (sem.get("counts") or {}).get("jaccard"), "n_cand": (sem.get("counts") or {}).get("cand"),
        "n_ref": (sem.get("counts") or {}).get("ref"),
        "fp_witness": json.dumps((sem.get("fp") or {}).get("witness")) if (sem.get("fp") or {}).get("found") else None,
        "fn_witness": json.dumps((sem.get("fn") or {}).get("witness")) if (sem.get("fn") or {}).get("found") else None,
        "multi_n": len(decided), "multi_wrong": sum(1 for m in decided if not m.get("correct")),
        "eval_seconds": (ev.get("timing") or {}).get("total"),
        "domain_only": sem.get("domain_only"), "ordering_only": bool(sem.get("fn_ordering_only")
                                                                     or sem.get("fp_ordering_only")),
    }


def _fol_row(ev: dict) -> dict:
    e0 = ev.get("e0", {})
    pr = ev.get("probe")
    correct = e0.get("correct") is True
    if not correct:
        semantic, rel = False, None
    elif pr is None:
        semantic, rel = None, None
    elif pr.get("consistent") is None:
        semantic, rel = None, "inconclusive"
    else:
        semantic, rel = bool(pr["consistent"]), ("probe_consistent" if pr["consistent"] else "probe_inconsistent")
    return {"answer_correct": correct, "pred_label": e0.get("label"), "executable": e0.get("label") != "parse_error",
            "timeout": e0.get("label") == "solver_unknown", "relation": rel,
            "evidence": "bounded" if rel in ("probe_consistent", "probe_inconsistent") else (
                "inconclusive" if correct else None),
            "semantic_correct": semantic, "n_probes": (pr or {}).get("n_probes"),
            "n_conclusive": (pr or {}).get("n_conclusive"), "n_probe_fail": (pr or {}).get("n_fail"),
            "n_needs_new_symbol": (pr or {}).get("n_needs_new_symbol")}


def load_eval(pipelines=None, include_dev: bool = False, include_exploratory: bool | tuple = False) -> pd.DataFrame:
    """Exploratory models (config `exploratory: true`, D24) are left out unless include_exploratory is True or lists their ids."""
    from rwm.config import load_config
    from rwm.pipelines.base import items
    keep = set(include_exploratory) if isinstance(include_exploratory, (tuple, list, set)) else set()
    skip_models = set() if include_exploratory is True else {
        m.id for m in load_config().models if m.exploratory and m.id not in keep}
    gold = {}
    meta = {}
    rows = []
    for ep in sorted((RUNS / "eval").glob("*/*/*.jsonl")):
        pipe, bench = ep.parent.parent.name, ep.parent.name
        if pipelines and pipe not in pipelines:
            continue
        if bench not in gold:
            its = items(bench)
            gold[bench] = {it["instance_id"]: it.get("label") for it in its}
            meta[bench] = {it["instance_id"]: it for it in its}
        art_path = RUNS / "artifacts" / pipe / bench / ep.name
        arts = {}
        if art_path.exists():
            for line in art_path.open():
                r = json.loads(line)
                arts[r["instance_id"]] = r
        for line in ep.open():
            r = json.loads(line)
            if r["model"] in skip_models:
                continue
            if r["split"] == "dev" and not include_dev:
                continue
            art = arts.get(r["instance_id"], {})
            for side in ("final", "initial"):
                ev = r.get(side)
                if ev == "same":
                    ev = r["final"]
                if not isinstance(ev, dict):
                    continue
                base = {"benchmark": bench, "formalism": formalism(bench), "instance_id": r["instance_id"],
                        "model": r["model"], "pipeline": pipe, "seed": r["run_seed"], "split": r["split"],
                        "side": side, "changed": art.get("artifact") != art.get("initial_artifact"),
                        "n_calls": art.get("n_calls"), "usd": art.get("usd")}
                if formalism(bench) == "csp":
                    base.update(_csp_row(ev))
                    base["is_opt"] = meta[bench][r["instance_id"]].get("is_opt")
                    base["gold_label"] = None
                else:
                    base.update(_fol_row(ev))
                    base["is_opt"] = None
                    base["gold_label"] = gold[bench].get(r["instance_id"])
                rows.append(base)
    return pd.DataFrame(rows)


def fol_false_alarm() -> float:
    if FOL_FALSE_ALARM_FILE.exists():
        return float(json.loads(FOL_FALSE_ALARM_FILE.read_text())["item_level_false_alarm"])
    return 0.0
