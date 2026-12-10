"""Phase 9a pilot (WARD.md §9.2), small version: 30 sampled test items per benchmark, all calls and checks cached.

  python scripts/phase9a_pilot.py coverage      # 9a.1 disagreement coverage (no LLM calls)
  python scripts/phase9a_pilot.py adjudicate    # 9a.2 adjudication accuracy (LLM calls)
  python scripts/phase9a_pilot.py fol           # 9a.3 FOL premise-restatement probes (LLM calls)
  python scripts/phase9a_pilot.py summary       # metrics -> results/phase9a/*.csv, summary.json

Raw records go to runs/phase9a/ (pairs.jsonl, adjudications.jsonl, fol_probes.jsonl). The reference is used only to
label witnesses with ground truth (pilot evaluation), never inside the WARD components (src/rwm/ward/).
"""
from __future__ import annotations

import itertools
import json
import random
import re
import sys
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd
import yaml
from tqdm import tqdm

from rwm.analysis.load import _csp_row, _fol_row
from rwm.config import RESULTS, ROOT, RUNS, load_config
from rwm.csp.evaluate import _key, cache, print_keys, references
from rwm.llm.client import LLM
from rwm.pipelines.base import formalism, split_items
from rwm.sandbox.run_python import run_job
from rwm.ward import adjudicate as adj

WCFG = yaml.safe_load(open(ROOT / "config" / "ward.yaml"))["pilot"]
OUT = RUNS / "phase9a"
RES = RESULTS / "phase9a"
PHASE = "phase9a"
PREREG = ("haiku", "sonnet")
BASE_PIPES = ("zero_shot", "llm_diag", "drago")
CSP = ("cpbench101", "dcpbench_open")
FOL = ("folio", "proverqa_hard")


# ------------------------------------------------------------------------------------------------ sampling / pools

def sample_ids(bench: str) -> list[str]:
    ids = sorted(it["instance_id"] for it in split_items(bench, "phase5"))
    rng = random.Random(f"{WCFG['sample_seed']}-{bench}")
    return sorted(rng.sample(ids, min(WCFG["n_items"], len(ids))))


def _jsonl(path: Path) -> dict:
    return {json.loads(l)["instance_id"]: json.loads(l) for l in path.open()} if path.exists() else {}


def artifacts(bench: str, models, pipes) -> list[dict]:
    """Final artifacts with their evaluation rows (one entry per model x pipeline x item)."""
    out = []
    for p in pipes:
        for m in models:
            arts = _jsonl(RUNS / "artifacts" / p / bench / f"{m}__2027.jsonl")
            evs = _jsonl(RUNS / "eval" / p / bench / f"{m}__2027.jsonl")
            for iid, a in arts.items():
                ev = evs.get(iid)
                if ev is None or not isinstance(ev.get("final"), dict):
                    continue
                row = (_csp_row if formalism(bench) == "csp" else _fol_row)(ev["final"])
                out.append({"benchmark": bench, "instance_id": iid, "model": m, "pipeline": p,
                            "code": a["artifact"], "eval": ev["final"], **row})
    return out


def csp_member_ok(a: dict) -> bool:
    e = a["eval"]
    return bool(e.get("executable")) and e.get("contract_ok") is not False and e.get("cand_status") in (
        "feasible", "optimal")


POOLS = {  # variant -> (models, pipelines)
    "main": (PREREG, BASE_PIPES),
    "with_cover": (PREREG, BASE_PIPES + ("cover_td",)),
    "with_gpt5": (PREREG + ("gpt5",), BASE_PIPES),
}


# ------------------------------------------------------------------------------------------------ 9a.1 coverage

def pair_job(bench, iid, code_a, code_b) -> dict:
    a, b = sorted([code_a, code_b])
    ref = references()[(bench, iid)]
    keys = print_keys(bench, iid)
    cfg = dict(load_config().solver, **WCFG["solver"])
    key = _key("pair-v1", a, b, ref["code"], keys, ref.get("optimum"), cfg, WCFG["w"])
    hit = cache().get(key)
    if hit is not None:
        return {"code_a": a, "code_b": b, **hit}
    job = {"code_a": a, "code_b": b, "ref_code": ref["code"], "keys": keys, "ref_optimum": ref.get("optimum"),
           "cfg": cfg, "w": WCFG["w"]}
    res = run_job("rwm.pilot9a.pairs_worker:pair_witnesses", job, timeout=WCFG["pair_wall_s"], mem_mb=4096)
    if "sandbox_error" in res:
        res = {"error": "sandbox_" + res["sandbox_error"], "stderr": str(res.get("stderr", ""))[-500:]}
    else:
        cache().put(key, res)
    return {"code_a": a, "code_b": b, **res}


def coverage():
    OUT.mkdir(parents=True, exist_ok=True)
    jobs = []
    for bench in CSP:
        ids = set(sample_ids(bench))
        union = [a for a in artifacts(bench, PREREG + ("gpt5",), BASE_PIPES + ("cover_td",))
                 if a["instance_id"] in ids and csp_member_ok(a)
                 and not (a["pipeline"] == "cover_td" and a["model"] == "gpt5")]
        by_item = defaultdict(set)
        for a in union:
            by_item[a["instance_id"]].add(a["code"])
        for iid, codes in by_item.items():
            for x, y in itertools.combinations(sorted(codes), 2):
                jobs.append((bench, iid, x, y))
    print(f"{len(jobs)} pair jobs")
    with ThreadPoolExecutor(WCFG["workers"]) as ex:
        res = list(tqdm(ex.map(lambda j: pair_job(*j), jobs), total=len(jobs), mininterval=20))
    with (OUT / "pairs.jsonl").open("w") as f:
        for (bench, iid, _, _), r in zip(jobs, res):
            f.write(json.dumps({"benchmark": bench, "instance_id": iid, **r}) + "\n")
    print(Counter(r.get("error", "ok") for r in res))


def load_pairs() -> dict:
    out = {}
    for l in (OUT / "pairs.jsonl").open():
        r = json.loads(l)
        out[(r["benchmark"], r["instance_id"], r["code_a"], r["code_b"])] = r
    return out


def oriented(pairs: dict, bench, iid, t_code, o_code) -> list[dict]:
    """Witnesses of the pair (t, o) from the target's perspective: side = 'accepts' (y in S_t \\ S_o) or
    'rejects' (y in S_o \\ S_t), with informativeness for the target."""
    a, b = sorted([t_code, o_code])
    r = pairs.get((bench, iid, a, b))
    if r is None or "error" in r:
        return []
    out = []
    for d in r["directions"]:
        t_first = (d["dir"] == "a_not_b") == (t_code == a)
        side = "accepts" if t_first else "rejects"
        for w in d["witnesses"]:
            tr = w["truth"]
            if d["level"] == "E2":
                inf = tr.get("ref_feasible") is False if side == "accepts" else tr.get("ref_feasible") is True
            else:
                inf = tr.get("ref_optimal") is False if side == "accepts" else tr.get("ref_optimal") is True
            out.append({"level": d["level"], "side": side, "informative": inf, **w})
    return out


def coverage_rows() -> pd.DataFrame:
    pairs = load_pairs()
    rows = []
    for bench in CSP:
        ids = set(sample_ids(bench))
        allart = [a for a in artifacts(bench, PREREG + ("gpt5",), BASE_PIPES + ("cover_td",))
                  if a["instance_id"] in ids]
        meta = {it["instance_id"]: it for it in split_items(bench, "phase5")}
        for variant, (models, pipes) in POOLS.items():
            for iid in sorted(ids):
                pool_art = [a for a in allart if a["instance_id"] == iid and a["model"] in models
                            and a["pipeline"] in pipes and csp_member_ok(a)]
                codes = sorted({a["code"] for a in pool_art})
                targets = [a for a in pool_art if a["answer_correct"] and a["model"] in PREREG
                           and a["pipeline"] in BASE_PIPES]
                for t in targets:
                    others = [c for c in codes if c != t["code"]]
                    per_other = []
                    for o in others:
                        ws = oriented(pairs, bench, iid, t["code"], o)
                        a_, b_ = sorted([t["code"], o])
                        pr = pairs.get((bench, iid, a_, b_), {})
                        per_other.append({"any": bool(ws), "inf": any(w["informative"] for w in ws),
                                          "error": pr.get("error"), "n_w": len(ws),
                                          "bounded": any(d.get("evidence") != "certified"
                                                         for d in pr.get("directions", []))})
                    rows.append({"variant": variant, "benchmark": bench, "instance_id": iid, "model": t["model"],
                                 "pipeline": t["pipeline"], "is_opt": meta[iid]["is_opt"],
                                 "semantic_correct": t["semantic_correct"], "relation": t["relation"],
                                 "pool_size": len(codes), "n_others": len(others),
                                 "any": any(p["any"] for p in per_other), "inf": any(p["inf"] for p in per_other),
                                 "pair_errors": sum(p["error"] is not None for p in per_other),
                                 "bounded_pairs": sum(p["bounded"] for p in per_other),
                                 "inf_vector": [p["inf"] for p in per_other]})
    return pd.DataFrame(rows)


def k_curve(df: pd.DataFrame) -> pd.DataFrame:
    rows = []
    sp = df[df.semantic_correct == False]  # noqa: E712
    for (variant, bench), g in sp.groupby(["variant", "benchmark"]):
        for K in range(2, 8):
            vals = []
            for vec in g.inf_vector:
                if len(vec) < K - 1:
                    continue
                combos = list(itertools.combinations(vec, K - 1))
                vals.append(sum(any(c) for c in combos) / len(combos))
            if vals:
                rows.append({"variant": variant, "benchmark": bench, "K": K, "n_targets": len(vals),
                             "cov_inf": sum(vals) / len(vals)})
    return pd.DataFrame(rows)


def diversity() -> pd.DataFrame:
    pairs = load_pairs()
    rows = []
    for bench in CSP:
        ids = set(sample_ids(bench))
        allart = [a for a in artifacts(bench, PREREG, BASE_PIPES) if a["instance_id"] in ids]
        for iid in sorted(ids):
            pool = [a for a in allart if a["instance_id"] == iid and csp_member_ok(a)]
            codes = sorted({a["code"] for a in pool})
            if not codes:
                rows.append({"benchmark": bench, "instance_id": iid, "state": "no_executable_member"})
                continue
            agree, undecided = True, False
            for x, y in itertools.combinations(codes, 2):
                r = pairs.get((bench, iid, x, y), {})
                if "error" in r or not r:
                    undecided = True
                    continue
                if any(d["witnesses"] for d in r["directions"]):
                    agree = False
                if any(d.get("evidence") != "certified" for d in r["directions"]):
                    undecided = True
            if not agree:
                state = "disagreement"
            elif undecided:
                state = "agree_undecided"
            else:
                rep = next(a for a in pool if a["code"] == codes[0])
                state = "all_equivalent_right" if rep["semantic_correct"] is True else (
                    "all_equivalent_wrong" if rep["semantic_correct"] is False else "all_equivalent_inconclusive")
            rows.append({"benchmark": bench, "instance_id": iid, "state": state, "pool_size": len(codes)})
    return pd.DataFrame(rows)


# ------------------------------------------------------------------------------------------------ 9a.2 adjudication

def witness_sample() -> list[dict]:
    pairs = load_pairs()
    out = []
    for bench in CSP:
        ids = set(sample_ids(bench))
        items = {it["instance_id"]: it for it in split_items(bench, "phase5")}
        allart = [a for a in artifacts(bench, PREREG, BASE_PIPES) if a["instance_id"] in ids and csp_member_ok(a)]
        cands, seen = [], set()
        for iid in sorted(ids):
            pool = [a for a in allart if a["instance_id"] == iid]
            correct = {a["code"] for a in pool if a["answer_correct"]}
            codes = sorted({a["code"] for a in pool})
            for x, y in itertools.combinations(codes, 2):
                if not ({x, y} & correct):
                    continue
                r = pairs.get((bench, iid, x, y))
                if not r or "error" in r:
                    continue
                for d in r["directions"]:
                    for w in d["witnesses"]:
                        sig = (iid, json.dumps(w["y"]))
                        valid = w["truth"].get("ref_feasible")
                        if sig in seen or valid is None:
                            continue
                        seen.add(sig)
                        cands.append({"benchmark": bench, "instance_id": iid, "is_opt": items[iid]["is_opt"],
                                      "level": d["level"], "dir": d["dir"], "valid": valid, **w})
        # stratified, label-balanced draw: round-robin over strata (kind x level x label)
        rng = random.Random(f"{WCFG['sample_seed']}-adj-{bench}")
        strata = defaultdict(list)
        for c in cands:
            strata[(c["is_opt"], c["level"], c["valid"])].append(c)
        for v in strata.values():
            rng.shuffle(v)
        chosen, n = [], WCFG["n_witnesses_per_benchmark"]
        for label in (True, False):  # balance VALID / INVALID
            lane = [strata[k] for k in sorted(strata, key=str) if k[2] is label]
            quota = n // 2
            while quota and any(lane):
                for s in lane:
                    if s and quota:
                        chosen.append(s.pop())
                        quota -= 1
        if len(chosen) < n:  # fill from whichever label remains
            rest = [c for v in strata.values() for c in v]
            rng.shuffle(rest)
            chosen += rest[: n - len(chosen)]
        out += chosen
    for i, w in enumerate(out):
        w["wid"] = f"W{i:03d}"
    return out


def adjudicate_cmd(dry: bool = False):
    ws = witness_sample()
    items = {(b, it["instance_id"]): it for b in CSP for it in split_items(b, "phase5")}
    reqs, meta = [], []
    for w in ws:
        it = items[(w["benchmark"], w["instance_id"])]
        for variant in WCFG["prompt_variants"]:
            prompt = adj.validity_prompt(it, w["values"], variant, w.get("violated_in_other"))
            for m in PREREG:
                for s in WCFG["vote_seeds"]:
                    reqs.append(adj.request(m, prompt, s, f"ward_adj_{variant}",
                                            max_tokens=3000 if variant == "P2" else 1200))
                    meta.append({"wid": w["wid"], "q": "validity", "variant": variant, "model": m, "seed": s})
        p = w.get("partner_values")
        if w["level"] == "E1" and p is not None:
            for variant in ("P1", "P2"):
                prompt = adj.pairwise_prompt(it, w["values"], p, variant)
                for m in PREREG:
                    for s in WCFG["vote_seeds"]:
                        reqs.append(adj.request(m, prompt, s, f"ward_pair_{variant}", max_tokens=2000))
                        meta.append({"wid": w["wid"], "q": "pairwise", "variant": variant, "model": m, "seed": s})
    llm = LLM(PHASE)
    todo = [r for r in reqs if llm.cache.get(llm.key(r)) is None]
    est = llm.estimate(todo)
    print(f"{len(ws)} witnesses, {len(reqs)} requests ({len(todo)} new), estimated ${est:.2f}; "
          f"phase spent ${llm.ledger.spent(PHASE):.2f}, cap ${WCFG['budget_usd']}")
    if dry:
        return
    if llm.ledger.spent(PHASE) + est > WCFG["budget_usd"]:
        sys.exit("refused: pilot budget cap")
    resps = llm.complete_many(reqs)
    OUT.mkdir(parents=True, exist_ok=True)
    with (OUT / "witnesses.jsonl").open("w") as f:
        for w in ws:
            f.write(json.dumps(w) + "\n")
    with (OUT / "adjudications.jsonl").open("w") as f:
        for mt, r in zip(meta, resps):
            if mt["q"] == "validity":
                v, quote = adj.parse_validity(r.text)
                mt.update(vote=v, quote=quote[:300])
            else:
                mt.update(vote=adj.parse_pairwise(r.text))
            mt.update(call=r.key, usd=r.usd, error=r.stop_reason == "error")
            f.write(json.dumps(mt) + "\n")


def adjudication_metrics() -> tuple[pd.DataFrame, pd.DataFrame]:
    ws = {w["wid"]: w for w in map(json.loads, (OUT / "witnesses.jsonl").open())}
    votes = defaultdict(list)
    for r in map(json.loads, (OUT / "adjudications.jsonl").open()):
        votes[(r["wid"], r["q"], r["variant"], r["model"])].append(r["vote"])
    rows = []
    for (wid, q, variant, model), vs in votes.items():
        w = ws[wid]
        lab, share = adj.majority(vs)
        if q == "validity":
            truth = "VALID" if w["valid"] else "INVALID"
        else:
            o1, o2 = w["truth"].get("ref_objective"), (w.get("partner_truth") or {}).get("ref_objective")
            if o1 is None or o2 is None:
                continue
            minimize = True
            sense = references()[(w["benchmark"], w["instance_id"])].get("sense")
            minimize = sense != "max"
            truth = "EQUAL" if o1 == o2 else ("Y1" if (o1 < o2) == minimize else "Y2")
        n_out = len(w["y"])
        rows.append({"wid": wid, "q": q, "variant": variant, "model": model, "benchmark": w["benchmark"],
                     "is_opt": w["is_opt"], "level": w["level"], "truth": truth, "label": lab, "share": share,
                     "abstain": lab == "ABSTAIN", "correct": lab == truth, "n_outputs": n_out,
                     "size_bin": "1-10" if n_out <= 10 else ("11-50" if n_out <= 50 else ">50")})
    df = pd.DataFrame(rows)
    summ = []
    for keys, g in df.groupby(["q", "variant", "model"]):
        dec = g[~g.abstain]
        tp = ((dec.label == "VALID") & (dec.truth == "VALID")).sum()
        summ.append({"q": keys[0], "variant": keys[1], "model": keys[2], "n": len(g),
                     "abstention": g.abstain.mean(), "acc_decided": dec.correct.mean() if len(dec) else None,
                     "acc_all": g.correct.mean(),
                     "prec_valid": tp / max(1, (dec.label == "VALID").sum()),
                     "rec_valid": tp / max(1, (dec.truth == "VALID").sum()),
                     **{f"acc_{b}": dec[dec.size_bin == b].correct.mean() if (dec.size_bin == b).any() else None
                        for b in ("1-10", "11-50", ">50")}})
    s = pd.DataFrame(summ)
    # agreement between the two adjudicators (majority labels, same witness / variant)
    agr = []
    for (q, variant), g in df.groupby(["q", "variant"]):
        p = g.pivot_table(index="wid", columns="model", values="label", aggfunc="first").dropna()
        if set(PREREG) <= set(p.columns) and len(p):
            agr.append({"q": q, "variant": variant, "n": len(p), "agreement": (p[PREREG[0]] == p[PREREG[1]]).mean()})
    return df, s.merge(pd.DataFrame(agr), on=["q", "variant"], how="left") if agr else s


# ------------------------------------------------------------------------------------------------ 9a.3 FOL premises

def sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+|\n+", text.strip())
    return [p.strip() for p in parts if len(p.strip()) > 3]


def fol_theories() -> list[dict]:
    """Sampled items' theories (pool of the preregistered models x base pipelines) plus every audited FOL case."""
    from rwm.fol.smt import split_artifact
    audit = json.load(open(ROOT / "audit" / "key.json"))
    labels = pd.read_csv(ROOT / "audit" / "labels.csv")
    bill = labels[labels.annotator == "bill"].set_index("case_id").label.to_dict()
    out = []
    for bench in FOL:
        ids = set(sample_ids(bench))
        arts = artifacts(bench, PREREG, BASE_PIPES)
        aud = {(c["instance_id"], c["model"], c["pipeline"], c["side"]): c for c in audit if c["benchmark"] == bench}
        initial = {}
        for p in BASE_PIPES:
            for m in PREREG:
                for iid, a in _jsonl(RUNS / "artifacts" / p / bench / f"{m}__2027.jsonl").items():
                    initial[(iid, m, p)] = a.get("initial_artifact")
        for a in arts:
            key = (a["instance_id"], a["model"], a["pipeline"], "final")
            if a["instance_id"] in ids or key in aud:
                out.append({**{k: a[k] for k in ("benchmark", "instance_id", "model", "pipeline", "code",
                                                 "answer_correct", "semantic_correct", "pred_label")},
                            "side": "final", "sampled": a["instance_id"] in ids,
                            "audit_case": aud[key]["case_id"] if key in aud else None})
        for (iid, m, p, side), c in aud.items():  # audited initial-side artifacts
            if side == "initial":
                evs = _jsonl(RUNS / "eval" / p / bench / f"{m}__2027.jsonl")
                ev = evs[iid]["initial"] if evs[iid]["initial"] != "same" else evs[iid]["final"]
                row = _fol_row(ev)
                out.append({"benchmark": bench, "instance_id": iid, "model": m, "pipeline": p,
                            "code": initial[(iid, m, p)], "answer_correct": row["answer_correct"],
                            "semantic_correct": row["semantic_correct"], "pred_label": row["pred_label"],
                            "side": side, "sampled": iid in ids, "audit_case": c["case_id"]})
    for t in out:
        t["audit_label"] = bill.get(t["audit_case"]) if t["audit_case"] else None
        parts = split_artifact(t["code"]) if t["code"] else {"decls": [], "asserts": []}
        t["theory"] = "\n".join(parts["decls"] + parts["asserts"])
    return out


def fol_cmd(dry: bool = False):
    from rwm.fol.gold_fol import theory_script
    from rwm.fol.loader import load_folio
    from rwm.fol.probes import probe_many, probe_request, _positive_probes
    ths = [t for t in fol_theories() if t["pred_label"] not in (None, "parse_error") and t["theory"]]
    items = {(b, it["instance_id"]): it for b in FOL for it in split_items(b, "all")}
    pairs, meta = [], []
    for t in ths:
        it = items[(t["benchmark"], t["instance_id"])]
        probes = [{"probe_id": f"s{i}", "nl": s, "label": "True", "source": "premise"}
                  for i, s in enumerate(sentences(it["premises"]))]
        pairs.append(({"premises": it["premises"], "probes": probes}, t["code"]))
        meta.append(("artifact", t))
    stories = {}
    for it in load_folio():
        stories.setdefault(it["story_id"], it)
    for sid, it in sorted(stories.items()):
        probes = [{"probe_id": f"s{i}", "nl": s, "label": "True", "source": "premise"}
                  for i, s in enumerate(sentences(it["premises"]))]
        pairs.append(({"premises": it["premises"], "probes": probes},
                      theory_script(it["gold"]["premises_fol"][:1])))
        meta.append(("gold", {"benchmark": "folio", "story_id": sid}))
    llm = LLM(PHASE)
    from rwm.fol.smt import split_artifact, theory_text
    reqs = [probe_request(p, theory_text(split_artifact(s)), _positive_probes(p)) for p, s in pairs]
    todo = [r for r in reqs if llm.cache.get(llm.key(r)) is None]
    est = llm.estimate(todo)
    print(f"{len(pairs)} theories ({sum(m[0] == 'gold' for m in meta)} gold), {len(todo)} new calls, "
          f"estimated ${est:.2f}; phase spent ${llm.ledger.spent(PHASE):.2f}")
    if dry:
        return
    if llm.ledger.spent(PHASE) + est > WCFG["budget_usd"]:
        sys.exit("refused: pilot budget cap")
    res = probe_many(pairs, PHASE)
    with (OUT / "fol_probes.jsonl").open("w") as f:
        for (kind, t), r in zip(meta, res):
            rec = {"kind": kind, **{k: v for k, v in t.items() if k not in ("code", "theory")}, **r}
            f.write(json.dumps(rec) + "\n")


def fol_metrics() -> pd.DataFrame:
    rows = [json.loads(l) for l in (OUT / "fol_probes.jsonl").open()]
    for r in rows:
        r["flag"] = (r["n_fail"] or 0) > 0 if r["n_conclusive"] else None
    df = pd.DataFrame(rows)
    out = []

    def pr(g, pos):
        g = g[g.flag.notna()]
        tp = (g.flag & pos(g)).sum()
        fl, P = g.flag.sum(), pos(g).sum()
        return {"n": len(g), "flag_rate": g.flag.mean() if len(g) else None,
                "precision": tp / fl if fl else None, "recall": tp / P if P else None, "n_pos": int(P)}
    art = df[df.kind == "artifact"]
    for bench, g in list(art.groupby("benchmark")) + [("all", art)]:
        s = g[g.sampled]
        ac = s[s.answer_correct == True]  # noqa: E712
        out.append({"benchmark": bench, "set": "sampled answer-correct, gold=not probe-consistent",
                    **pr(ac[ac.semantic_correct.notna()], lambda x: x.semantic_correct == False)})  # noqa: E712
        out.append({"benchmark": bench, "set": "sampled all, gold=not semantic-correct",
                    **pr(s[s.semantic_correct.notna()], lambda x: x.semantic_correct == False)})  # noqa: E712
        for grp, sel in (("spurious-correct", (ac.semantic_correct == False)),  # noqa: E712
                         ("semantic-correct", (ac.semantic_correct == True)),  # noqa: E712
                         ("answer-wrong", None)):
            gg = s[s.answer_correct == False] if sel is None else ac[sel]  # noqa: E712
            gg = gg[gg.flag.notna()]
            out.append({"benchmark": bench, "set": f"failure rate: {grp}", "n": len(gg),
                        "flag_rate": gg.flag.mean() if len(gg) else None})
        a = g[g.audit_label.notna()]
        out.append({"benchmark": bench, "set": "audited, gold=candidate_error",
                    **pr(a, lambda x: x.audit_label == "candidate_error")})
    gold = df[df.kind == "gold"]
    gold = gold[gold.flag.notna()]
    n_conc = gold.n_conclusive.sum()
    out.append({"benchmark": "folio", "set": "noise floor: gold theories (theory-level flag rate)", "n": len(gold),
                "flag_rate": gold.flag.mean(), "probe_error_rate": gold.n_fail.sum() / n_conc if n_conc else None})
    return pd.DataFrame(out)


# ------------------------------------------------------------------------------------------------ summary

def summary():
    RES.mkdir(parents=True, exist_ok=True)
    out = {}
    cov = coverage_rows()
    cov.drop(columns=["inf_vector"]).to_csv(RES / "coverage_targets.csv", index=False)
    rows = []
    for keys, g in cov.groupby(["variant", "benchmark"]):
        sp, ok = g[g.semantic_correct == False], g[g.semantic_correct == True]  # noqa: E712
        rows.append({"variant": keys[0], "benchmark": keys[1], "n_targets": len(g), "n_spurious": len(sp),
                     "cov_any": sp["any"].mean() if len(sp) else None,
                     "cov_inf": sp["inf"].mean() if len(sp) else None, "n_correct": len(ok),
                     "dis_rate_correct": ok["any"].mean() if len(ok) else None,
                     "pair_errors": int(g.pair_errors.sum()), "bounded_pairs": int(g.bounded_pairs.sum())})
    for keys, g in cov.groupby(["variant"]):
        sp, ok = g[g.semantic_correct == False], g[g.semantic_correct == True]  # noqa: E712
        rows.append({"variant": keys[0], "benchmark": "both", "n_targets": len(g), "n_spurious": len(sp),
                     "cov_any": sp["any"].mean(), "cov_inf": sp["inf"].mean(), "n_correct": len(ok),
                     "dis_rate_correct": ok["any"].mean(), "pair_errors": int(g.pair_errors.sum()),
                     "bounded_pairs": int(g.bounded_pairs.sum())})
    cdf = pd.DataFrame(rows)
    cdf.to_csv(RES / "coverage.csv", index=False)
    main = cov[cov.variant == "main"]
    by = []
    for col in ("benchmark", "is_opt", "model"):
        for k, g in main.groupby(col):
            sp, ok = g[g.semantic_correct == False], g[g.semantic_correct == True]  # noqa: E712
            by.append({"by": col, "value": k, "n_spurious": len(sp), "cov_inf": sp["inf"].mean() if len(sp) else None,
                       "cov_any": sp["any"].mean() if len(sp) else None, "n_correct": len(ok),
                       "dis_rate_correct": ok["any"].mean() if len(ok) else None})
    pd.DataFrame(by).to_csv(RES / "coverage_by.csv", index=False)
    k_curve(cov).to_csv(RES / "coverage_k.csv", index=False)
    div = diversity()
    div.to_csv(RES / "diversity_items.csv", index=False)
    out["diversity"] = div.groupby("benchmark").state.value_counts().unstack(fill_value=0).to_dict("index")
    out["coverage"] = cdf.to_dict("records")
    if (OUT / "adjudications.jsonl").exists():
        adf, asum = adjudication_metrics()
        adf.to_csv(RES / "adjudication_items.csv", index=False)
        asum.to_csv(RES / "adjudication.csv", index=False)
        out["adjudication"] = asum.to_dict("records")
    if (OUT / "fol_probes.jsonl").exists():
        fdf = fol_metrics()
        fdf.to_csv(RES / "fol_premise_probes.csv", index=False)
        out["fol"] = fdf.to_dict("records")
    from rwm.llm.cost import Ledger
    out["usd_phase9a"] = Ledger().spent(PHASE)
    (RES / "summary.json").write_text(json.dumps(out, indent=1, default=str))
    print(json.dumps(out, indent=1, default=str)[:6000])


if __name__ == "__main__":
    cmd = sys.argv[1]
    dry = "--dry" in sys.argv
    {"coverage": coverage, "adjudicate": lambda: adjudicate_cmd(dry), "fol": lambda: fol_cmd(dry),
     "summary": summary}[cmd]()
