"""The WARD loop (WARD.md §9.3.7) for CSP: differential witnesses -> adjudication -> localized repair -> evidence-
justified acceptance -> selection. Reference-free: items are reduced to whitelisted fields on entry.

`procedure` is a generator in the style of the repair pipelines (it yields lists of LLM requests and receives the
responses), so `rwm.pipelines.common.drive` batches the LLM calls of all items together.
"""
from __future__ import annotations

import itertools

from rwm.config import load_config
from rwm.ward import adjudicate as adj
from rwm.ward.acceptance import Facts, decide, violations
from rwm.ward.cache import cached_job
from rwm.ward.repair import case_text, changed_lines, extract, repair_request

PUBLIC = ("benchmark", "instance_id", "description", "data_code", "print_keys")
W = "rwm.ward.worker:"


def public(item: dict) -> dict:
    return {k: item[k] for k in PUBLIC}


class Env:
    def __init__(self, item: dict, wcfg: dict):
        self.item = public(item)
        self.keys = self.item["print_keys"]
        self.w = wcfg
        self.cfg = dict(load_config().solver, **wcfg.get("solver", {}))
        self.T = self.cfg["timeout_s"]

    def status(self, code: str) -> dict:
        return cached_job(W + "status", {"code": code, "keys": self.keys, "timeout_s": self.T}, 4 * self.T + 60)

    def diff(self, a: str, b: str) -> dict:
        return cached_job(W + "diff_pair", {"code_a": a, "code_b": b, "keys": self.keys, "cfg": self.cfg,
                                            "w": self.w["w"]}, self.w["pair_wall_s"])

    def members(self, code: str, points: list) -> list:
        if not points:
            return []
        r = cached_job(W + "members", {"code": code, "keys": self.keys, "points": [list(p) for p in points],
                                       "timeout_s": self.T}, 60 + 2 * self.T * len(points))
        return r.get("member") or [None] * len(points)

    def regions(self, code: str, new: str, excl_rem: list, excl_add: list) -> dict:
        return cached_job(W + "edit_regions", {"code": code, "code_new": new, "keys": self.keys, "cfg": self.cfg,
                                               "c": self.w["collateral_c"], "exclude_rem": [list(p) for p in excl_rem],
                                               "exclude_add": [list(p) for p in excl_add]}, self.w["pair_wall_s"])


def _adjudication_requests(env: Env, values: dict, explanations: list) -> list:
    a = env.w["adjudicator"]
    prompt = adj.validity_prompt(env.item, values, a["variant"], explanations)
    return [adj.request(a["model"], prompt, s, f"ward_adj_{a['variant']}",
                        max_tokens=3000 if a["variant"] == "P2" else 1200) for s in a["vote_seeds"]]


def _verdict(resps) -> dict:
    votes, quotes = [], []
    for r in resps:
        v, q = adj.parse_validity(r.text)
        votes.append(v)
        if v == "INVALID":
            quotes.append(q)
    lab, share = adj.majority(votes)
    return {"label": lab, "share": share, "votes": votes, "quote": quotes[0][:400] if quotes else ""}


def procedure(item: dict, routes: list[dict], model: str, seed: int, wcfg: dict, ablation: dict | None = None):
    """routes: [{"route": name, "code": program}], target first. Returns the WARD record (target, select, log)."""
    ab = ablation or {}
    env = Env(item, wcfg)
    log, usd, calls, n_adj = [], 0.0, 0, 0
    J: dict[tuple, dict] = {}  # adjudicated point -> verdict (+ values)
    pool = []
    for r in routes:
        st = env.status(r["code"]) if r["code"] else {"ok": False, "error": "empty"}
        pool.append({**r, "initial": r["code"], "status": st,
                     "live": bool(st.get("ok")) and st.get("status") in ("optimal", "feasible")})
    log.append({"stage": "pool", "routes": [{"route": m["route"], "status": m["status"]} for m in pool]})

    def AN():
        A = [p for p, v in J.items() if v["label"] == "VALID"]
        N = [p for p, v in J.items() if v["label"] == "INVALID"]
        return A, N

    def viol(code):
        A, N = AN()
        pts = A + N
        return violations(A, N, dict(zip(pts, env.members(code, pts))))

    for rnd in range(wcfg["rounds"]):
        live = [m for m in pool if m["live"]]
        # ---- differential witnesses among live members
        found: dict[tuple, dict] = {}
        for x, y in itertools.combinations(range(len(live)), 2):
            r = env.diff(live[x]["code"], live[y]["code"])
            for d in r.get("directions", []):
                rej = live[y] if d["dir"] == "a_not_b" else live[x]
                for w in d["witnesses"]:
                    p = tuple(w["y"])
                    e = found.setdefault(p, {"values": w["values"], "violated": {}})
                    e["violated"][rej["route"]] = w["violated"]
        pts = list(found)
        acc = {m["route"]: env.members(m["code"], pts) for m in live}
        clusters: dict[tuple, list] = {}
        for i, p in enumerate(pts):
            accepts = tuple(sorted(rt for rt, v in acc.items() if v[i] is True))
            sig = (accepts, tuple(sorted(c for vs in found[p]["violated"].values() for c in vs[:3])))
            clusters.setdefault(sig, []).append(p)
        n_live = max(1, len(live))
        order = sorted(clusters, key=lambda s: (abs(2 * len(s[0]) - n_live), -len(clusters[s])))
        chosen = [p for s in order for p in clusters[s][:2] if p not in J][: wcfg["max_witnesses_per_item"]]
        chosen = chosen[: max(0, wcfg["max_adjudications_per_item"] - n_adj)]
        log.append({"stage": "differential", "round": rnd, "n_witnesses": len(pts), "n_clusters": len(clusters),
                    "n_new": len(chosen)})
        if chosen:
            reqs = [_adjudication_requests(env, found[p]["values"],
                                           [c for vs in found[p]["violated"].values() for c in vs][:8])
                    for p in chosen]
            resps = yield [q for rs in reqs for q in rs]
            k = len(wcfg["adjudicator"]["vote_seeds"])
            for i, p in enumerate(chosen):
                rs = resps[i * k:(i + 1) * k]
                usd += sum(r.usd for r in rs)
                J[p] = {**_verdict(rs), "values": found[p]["values"], "round": rnd, "source": "differential"}
                n_adj += 1
            log.append({"stage": "adjudicate", "round": rnd, "verdicts": [
                {"y": list(p), "label": J[p]["label"], "share": J[p]["share"], "quote": J[p]["quote"]}
                for p in chosen]})
        if ab.get("no_repair"):  # ablation: adjudicated selection only (round-0 witnesses, no repair)
            break
        A, N = AN()
        bad = [m for m in live if viol(m["code"]) > 0]
        if not bad and not chosen:
            break
        if not bad:
            continue
        # ---- localized repair of members that contradict the adjudicated witnesses (target first)
        for m in bad[: wcfg["max_repairs_per_round"]]:
            if calls >= wcfg["max_llm_calls_per_item"]:
                log.append({"stage": "cap", "what": "max_llm_calls_per_item"})
                break
            A, N = AN()
            mem_old = dict(zip(A + N, env.members(m["code"], A + N)))
            wrong = [p for p in A + N if (p in A) != (mem_old.get(p) is True)]
            wrong = sorted(wrong, key=lambda p: -J[p]["share"])[:3]
            cases = [case_text(i + 1, J[p]["values"], J[p]["label"], J[p]["quote"], p in N,
                               (found.get(p) or {}).get("violated", {}).get(m["route"], []))
                     for i, p in enumerate(wrong)]
            [resp] = yield [repair_request(env.item, m["code"], cases, model, seed + 100 * rnd)]
            calls += 1
            usd += resp.usd
            new = extract(resp.text)
            rec = {"stage": "repair", "round": rnd, "route": m["route"], "call": resp.key, "artifact": new,
                   "patch_lines": changed_lines(m["code"], new) if new else None}
            if not new or new.strip() == m["code"].strip():
                rec.update(accepted=False, reason="unchanged_or_empty")
                log.append(rec)
                continue
            if rec["patch_lines"] > wcfg["max_patch_lines"]:
                rec.update(accepted=False, reason="patch_too_large")
                log.append(rec)
                continue
            st = env.status(new)
            all_unsat = all(x["status"].get("status") == "unsat" for x in pool if x["status"].get("ok"))
            wf = bool(st.get("ok")) and (st.get("status") in ("optimal", "feasible") or all_unsat)
            facts = Facts(well_formed=wf, A=A, N=N, in_old=mem_old)
            if wf:
                facts.in_new = dict(zip(A + N, env.members(new, A + N)))
                reg = env.regions(m["code"], new, N, A)
                facts.rem_nonempty = (reg.get("rem") or {}).get("nonempty")
                facts.add_nonempty = (reg.get("add") or {}).get("nonempty")
                rec["regions"] = {k: {"nonempty": (reg.get(k) or {}).get("nonempty"),
                                      "n_points": len((reg.get(k) or {}).get("points", []))} for k in ("rem", "add")}
                # collateral check: adjudicate sampled Rem / Add points (only if the earlier conditions pass)
                pre_ok, pre_why = decide(facts, collateral=False, justification=not ab.get("no_justification"))
                if pre_ok and not ab.get("no_collateral"):
                    col = [(k, q) for k in ("rem", "add") for q in (reg.get(k) or {}).get("points", [])
                           if tuple(q["y"]) not in J]
                    col = col[: max(0, wcfg["max_adjudications_per_item"] - n_adj)]
                    if col:
                        reqs = [_adjudication_requests(env, q["values"], []) for _, q in col]
                        resps = yield [x for rs in reqs for x in rs]
                        k = len(wcfg["adjudicator"]["vote_seeds"])
                        for i, (side, q) in enumerate(col):
                            rs = resps[i * k:(i + 1) * k]
                            usd += sum(r.usd for r in rs)
                            v = _verdict(rs)
                            J[tuple(q["y"])] = {**v, "values": q["values"], "round": rnd, "source": f"collateral_{side}"}
                            n_adj += 1
                            (facts.collateral_rem if side == "rem" else facts.collateral_add).append(v["label"])
                        rec["collateral"] = {"rem": facts.collateral_rem, "add": facts.collateral_add}
            ok, why = decide(facts, collateral=not ab.get("no_collateral"),
                             justification=not ab.get("no_justification"))
            rec.update(accepted=ok, reason=why, well_formed=wf, viol_before=violations(A, N, mem_old),
                       viol_after=violations(A, N, facts.in_new) if wf else None)
            log.append(rec)
            if ok:
                m["code"] = new
    # ---- selection: fewest violated adjudicated witnesses, then E2-cluster size, then route priority
    live = [m for m in pool if m["live"]]
    if not live:
        return {"target": pool[0]["code"], "select": pool[0]["code"], "select_route": pool[0]["route"],
                "log": log, "usd": usd, "n_calls": calls, "n_adjudications": n_adj, "adjudicated": _dump(J)}
    score = {m["route"]: viol(m["code"]) for m in live}
    cluster = {m["route"]: 1 for m in live}
    for x, y in itertools.combinations(live, 2):
        r = env.diff(x["code"], y["code"])
        if "error" not in r and all(not d["witnesses"] and d["evidence"] == "certified" for d in r["directions"]):
            cluster[x["route"]] += 1
            cluster[y["route"]] += 1
    prio = {m["route"]: i for i, m in enumerate(pool)}
    best = min(live, key=lambda m: (score[m["route"]], -cluster[m["route"]], prio[m["route"]]))
    log.append({"stage": "select", "scores": score, "clusters": cluster, "selected": best["route"]})
    return {"target": pool[0]["code"], "select": best["code"], "select_route": best["route"], "log": log,
            "usd": usd, "n_calls": calls, "n_adjudications": n_adj, "adjudicated": _dump(J)}


def _dump(J: dict) -> list:
    return [{"y": list(p), **{k: v for k, v in d.items()}} for p, d in J.items()]
