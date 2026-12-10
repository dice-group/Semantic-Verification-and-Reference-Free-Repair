"""Main-process orchestration of sandboxed CSP evaluation, with a content-addressed result cache."""
from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache

from tqdm import tqdm

from rwm.config import PROCESSED, RUNS, load_config
from rwm.csp.loader import distinct_extra_instances, load_all
from rwm.sandbox.run_python import run_job

EVAL_VERSION = "csp-v3"


@lru_cache(maxsize=1)
def references() -> dict:
    return {(r["benchmark"], r["instance_id"]): r for r in map(json.loads, (PROCESSED / "refs.jsonl").open())}


@lru_cache(maxsize=1)
def problems() -> dict:
    return {(r["benchmark"], r["instance_id"]): r for r in load_all()}


class EvalCache:
    def __init__(self, path=None):
        self.path = path or RUNS / "eval_cache.sqlite"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.Lock()
        self.conn = sqlite3.connect(self.path, check_same_thread=False, timeout=60)
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("CREATE TABLE IF NOT EXISTS ev (key TEXT PRIMARY KEY, result TEXT)")
        self.conn.commit()

    def get(self, key):
        with self.lock:
            row = self.conn.execute("SELECT result FROM ev WHERE key=?", (key,)).fetchone()
        return json.loads(row[0]) if row else None

    def put(self, key, result):
        with self.lock:
            self.conn.execute("INSERT OR REPLACE INTO ev VALUES (?,?)", (key, json.dumps(result)))
            self.conn.commit()


_CACHE = None


def cache() -> EvalCache:
    global _CACHE
    if _CACHE is None:
        _CACHE = EvalCache()
    return _CACHE


def _key(*parts) -> str:
    return hashlib.sha256(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()


def evaluate_one(benchmark: str, instance_id: str, code: str, semantic: bool = True, multi: bool = True,
                 cfg_override: dict | None = None) -> dict:
    cfg = dict(load_config().solver, **(cfg_override or {}))
    ref = references()[(benchmark, instance_id)]
    extra = distinct_extra_instances(problems()[(benchmark, instance_id)]) if multi else []
    keys = print_keys(benchmark, instance_id)
    key = _key(EVAL_VERSION, code, ref["code"], keys, ref.get("optimum"), extra, semantic, cfg)
    hit = cache().get(key)
    if hit is not None:
        return hit
    job = {"cand_code": code, "ref_code": ref["code"], "keys": keys, "ref_optimum": ref.get("optimum"),
           "semantic": semantic, "extra_instances": extra, "cfg": cfg}
    budget = 120 + (4 * cfg["enum_timeout_s"] + 300 if semantic else 0) + 150 * len(extra)
    res = run_job("rwm.csp.worker:evaluate", job, timeout=budget, mem_mb=4096)
    if res.get("sandbox_error") == "timeout" and semantic:
        # E0 must not be lost because the semantic levels exhausted the wall clock: recompute E0 alone.
        base = run_job("rwm.csp.worker:evaluate", dict(job, semantic=False), timeout=120 + 150 * len(extra),
                       mem_mb=4096)
        if "sandbox_error" not in base:
            base["semantic"] = {"relation": "inconclusive", "evidence": "inconclusive", "error": "wall_timeout"}
            res = base
    if "sandbox_error" in res and "e0" not in res:
        res = {"executable": False, "exec_error": "sandbox_" + res["sandbox_error"], "exec_msg":
               str(res.get("stderr") or res.get("error", ""))[-800:], "e0": {"correct": False,
                                                                           "reason": "sandbox_" + res["sandbox_error"]}}
    if not (res.get("e0", {}).get("reason", "").startswith("sandbox_")):
        cache().put(key, res)
    return res


def print_keys(benchmark: str, instance_id: str) -> list[str]:
    """Output keys requested by the print statement: reference keys that the NL description names (the reference
    of 2 CP-Bench problems prints an extra key that the statement does not request)."""
    import re
    ref, desc = references()[(benchmark, instance_id)], problems()[(benchmark, instance_id)]["description"]
    keys = [k for k in ref["keys"] if re.search(r"\b" + re.escape(k) + r"\b", desc)]
    return keys or ref["keys"]


def execute_one(code: str, keys: list[str] | None, timeout_s: float | None = None) -> dict:
    T = timeout_s or load_config().solver["timeout_s"]
    key = _key("exec-v1", code, keys, T)
    hit = cache().get(key)
    if hit is not None:
        return hit
    res = run_job("rwm.csp.worker:execute", {"code": code, "keys": keys, "timeout_s": T}, timeout=3 * T + 60,
                  mem_mb=4096)
    if "sandbox_error" in res:
        res = {"executable": False, "error_kind": "sandbox_" + res["sandbox_error"],
               "error": str(res.get("error") or res.get("stderr", ""))[-800:]}
    if not res.get("error_kind", "").startswith("sandbox_timeout"):
        cache().put(key, res)
    return res


def evaluate_many(jobs: list[tuple], workers: int = 6, desc: str = "eval") -> list[dict]:
    """jobs: (benchmark, instance_id, code, semantic) tuples."""
    with ThreadPoolExecutor(workers) as ex:
        futs = [ex.submit(evaluate_one, *j) for j in jobs]
        return [f.result() for f in tqdm(futs, desc=desc, mininterval=10)]


def execute_many(items: list[tuple], workers: int = 6) -> list[dict]:
    with ThreadPoolExecutor(workers) as ex:
        return list(ex.map(lambda a: execute_one(*a), items))
