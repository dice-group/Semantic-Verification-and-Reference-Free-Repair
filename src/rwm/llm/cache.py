"""SQLite cache of every LLM call, keyed by sha256(model, system, messages, params, seed)."""
from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import time
from pathlib import Path

from rwm.config import RUNS

_SCHEMA = """
CREATE TABLE IF NOT EXISTS calls (
    key TEXT PRIMARY KEY,
    model TEXT, provider_model TEXT, tag TEXT, phase TEXT,
    request TEXT, response TEXT, stop_reason TEXT,
    input_tokens INTEGER, output_tokens INTEGER,
    cache_read_tokens INTEGER, cache_write_tokens INTEGER,
    usd REAL, batch INTEGER, created REAL
)
"""


def request_key(model: str, system: str, messages, params: dict, seed: int) -> str:
    blob = json.dumps([model, system, list(messages), params, seed], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(blob.encode()).hexdigest()


class Cache:
    def __init__(self, path: Path | None = None):
        self.path = Path(path or RUNS / "llm_cache.sqlite")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(self.path, check_same_thread=False, timeout=60)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute(_SCHEMA)
        self._conn.commit()

    def get(self, key: str) -> dict | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM calls WHERE key=?", (key,)).fetchone()
            cols = [d[0] for d in self._conn.execute("SELECT * FROM calls LIMIT 0").description]
        return dict(zip(cols, row)) if row else None

    def put(self, key: str, **rec) -> None:
        rec = {"key": key, "created": time.time(), **rec}
        cols = ",".join(rec)
        with self._lock:
            self._conn.execute(f"INSERT OR REPLACE INTO calls ({cols}) VALUES ({','.join('?' * len(rec))})",
                               list(rec.values()))
            self._conn.commit()

    def mean_output_tokens(self, tag: str, model: str) -> float | None:
        with self._lock:
            row = self._conn.execute("SELECT AVG(output_tokens), COUNT(*) FROM calls WHERE tag=? AND model=?",
                                     (tag, model)).fetchone()
        return row[0] if row and row[1] >= 3 else None

    def stats(self) -> dict:
        with self._lock:
            rows = self._conn.execute(
                "SELECT phase, model, COUNT(*), SUM(input_tokens), SUM(output_tokens), SUM(usd) FROM calls "
                "GROUP BY phase, model").fetchall()
        return [dict(zip(["phase", "model", "calls", "in", "out", "usd"], r)) for r in rows]
