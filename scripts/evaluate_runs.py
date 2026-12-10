"""Evaluate stored artifacts: E0 (+ semantic levels / probes) for final and initial artifacts.

Writes runs/eval/<pipeline>/<benchmark>/<model>__<seed>.jsonl (one record per artifact, resumable).
Example: python scripts/evaluate_runs.py --pipelines zero_shot --benchmarks cpbench101 --semantic
"""
from __future__ import annotations

import argparse
import json
import logging
from concurrent.futures import ThreadPoolExecutor

from tqdm import tqdm

from rwm.config import RUNS
from rwm.pipelines.base import formalism

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
log = logging.getLogger("eval")


def eval_path(pipeline, benchmark, model, seed):
    return RUNS / "eval" / pipeline / benchmark / f"{model}__{seed}.jsonl"


def evaluate_artifact(rec: dict, semantic: bool, probes: bool, llm_phase: str | None) -> dict:
    b, iid = rec["benchmark"], rec["instance_id"]
    out = {k: rec[k] for k in ("benchmark", "instance_id", "model", "pipeline", "run_seed", "split")}
    if formalism(b) == "csp":
        from rwm.csp.evaluate import evaluate_one
        out["final"] = evaluate_one(b, iid, rec["artifact"], semantic=semantic, multi=True)
        if rec.get("initial_artifact") is not None and rec["initial_artifact"] != rec["artifact"]:
            out["initial"] = evaluate_one(b, iid, rec["initial_artifact"], semantic=semantic, multi=True)
        else:
            out["initial"] = "same"
    else:
        from rwm.fol.evaluate import e0
        from rwm.pipelines.base import items
        item = next(it for it in items(b) if it["instance_id"] == iid)
        out["final"] = {"e0": e0(rec["artifact"], item["label"])}
        if rec.get("initial_artifact") is not None and rec["initial_artifact"] != rec["artifact"]:
            out["initial"] = {"e0": e0(rec["initial_artifact"], item["label"])}
        else:
            out["initial"] = "same"
    return out


def add_probes(paths: list, phase: str) -> None:
    """Second pass (FOL): theory probing of every answer-correct artifact, in one batched probe-formalizer run."""
    from rwm.fol.probes import probe_many
    from rwm.pipelines.base import items
    todo, files = [], {}
    for ep, ap in paths:
        recs = {json.loads(l)["instance_id"]: json.loads(l) for l in ap.open()}
        evs = [json.loads(l) for l in ep.open()]
        files[ep] = evs
        for ev in evs:
            b = ev["benchmark"]
            item = next(it for it in items(b) if it["instance_id"] == ev["instance_id"])
            rec = recs[ev["instance_id"]]
            for side in ("final", "initial"):
                if isinstance(ev.get(side), dict) and ev[side]["e0"]["correct"] and "probe" not in ev[side]:
                    art = rec["artifact"] if side == "final" else rec["initial_artifact"]
                    todo.append((ev, side, item, art))
    if not todo:
        return
    log.info("probing %d answer-correct artifacts", len(todo))
    res = probe_many([(item, art) for _, _, item, art in todo], phase)
    for (ev, side, _, _), r in zip(todo, res):
        ev[side]["probe"] = r
    for ep, evs in files.items():
        with ep.open("w") as f:
            for ev in evs:
                f.write(json.dumps(ev) + "\n")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--pipelines", nargs="+", required=True)
    ap.add_argument("--benchmarks", nargs="+", required=True)
    ap.add_argument("--models", nargs="+", default=None)
    ap.add_argument("--semantic", action="store_true", help="CSP: E2/E1/E3 on answer-correct artifacts")
    ap.add_argument("--probes", action="store_true", help="FOL: theory probing on answer-correct artifacts")
    ap.add_argument("--phase", default=None, help="ledger phase for probe-formalizer LLM calls")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--redo", action="store_true")
    a = ap.parse_args(argv)
    fol_paths = []
    for pipe in a.pipelines:
        for b in a.benchmarks:
            for path in sorted((RUNS / "artifacts" / pipe / b).glob("*.jsonl")):
                model, seed = path.stem.split("__")
                if a.models and model not in a.models:
                    continue
                recs = {}
                for line in path.open():
                    r = json.loads(line)
                    recs[r["instance_id"]] = r
                ep = eval_path(pipe, b, model, int(seed))
                done = {}
                if ep.exists() and not a.redo:
                    for line in ep.open():
                        r = json.loads(line)
                        done[r["instance_id"]] = r
                todo = [r for iid, r in recs.items() if iid not in done or _needs_upgrade(done[iid], a)]
                if a.probes and formalism(b) == "fol":
                    fol_paths.append((ep, path))
                if not todo:
                    continue
                log.info("evaluating %s/%s/%s: %d artifacts", pipe, b, path.stem, len(todo))
                with ThreadPoolExecutor(a.workers) as ex:
                    res = list(tqdm(ex.map(lambda r: evaluate_artifact(r, a.semantic, False, a.phase), todo),
                                    total=len(todo), mininterval=15))
                for r in res:
                    done[r["instance_id"]] = r
                ep.parent.mkdir(parents=True, exist_ok=True)
                with ep.open("w") as f:
                    for iid in sorted(done):
                        f.write(json.dumps(done[iid]) + "\n")
    if a.probes and fol_paths:
        add_probes(fol_paths, a.phase or "probes")


def _needs_upgrade(r: dict, a) -> bool:
    """Re-evaluate when semantic/probe levels were requested but are missing on an answer-correct artifact."""
    for side in ("final", "initial"):
        ev = r.get(side)
        if not isinstance(ev, dict) or not ev.get("e0", {}).get("correct"):
            continue
        if a.semantic and "e0" in ev and formalism(r["benchmark"]) == "csp" and "semantic" not in ev:
            return True
    return False


if __name__ == "__main__":
    main()
