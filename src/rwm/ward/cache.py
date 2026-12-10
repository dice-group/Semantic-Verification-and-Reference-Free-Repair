"""Content-addressed cache of WARD sandbox jobs (runs/ward_cache.sqlite). Re-runs are free and deterministic."""
from __future__ import annotations

import hashlib
import json
import sqlite3
import threading

from rwm.config import RUNS
from rwm.sandbox.run_python import run_job

VERSION = "ward-v1"
_LOCK = threading.Lock()
_CONN = None


def _conn():
    global _CONN
    if _CONN is None:
        RUNS.mkdir(parents=True, exist_ok=True)
        _CONN = sqlite3.connect(RUNS / "ward_cache.sqlite", check_same_thread=False, timeout=60)
        _CONN.execute("PRAGMA journal_mode=WAL")
        _CONN.execute("CREATE TABLE IF NOT EXISTS job (key TEXT PRIMARY KEY, result TEXT)")
        _CONN.commit()
    return _CONN


def cached_job(entry: str, job: dict, timeout: float, mem_mb: int = 4096) -> dict:
    key = hashlib.sha256(json.dumps([VERSION, entry, job], sort_keys=True, default=str).encode()).hexdigest()
    with _LOCK:
        row = _conn().execute("SELECT result FROM job WHERE key=?", (key,)).fetchone()
    if row:
        return json.loads(row[0])
    res = run_job(entry, job, timeout=timeout, mem_mb=mem_mb)
    if res.get("sandbox_error") == "timeout":
        return {"error": "sandbox_timeout"}  # not cached: may succeed with more wall time
    if "sandbox_error" in res:
        res = {"error": "sandbox_" + res["sandbox_error"]}
    with _LOCK:
        _conn().execute("INSERT OR REPLACE INTO job VALUES (?,?)", (key, json.dumps(res)))
        _conn().commit()
    return res
