"""Pricing (from litellm's price map, never hard-coded) and the running cost ledger with hard budget caps."""
from __future__ import annotations

import json
import threading
from pathlib import Path

from rwm.config import RUNS, load_config

BATCH_DISCOUNT = 0.5  # Anthropic Message Batches and OpenAI Batch API price factor


class BudgetExceeded(RuntimeError):
    pass


def prices(litellm_model: str) -> dict:
    import litellm
    name = litellm_model.split("/", 1)[-1]
    info = litellm.model_cost.get(litellm_model) or litellm.model_cost.get(name)
    if info is None and "/" not in litellm_model:  # self-hosted OpenAI-compatible endpoint: no USD cost (D24)
        return {"input": 0.0, "output": 0.0, "cache_read": 0.0, "cache_write": 0.0}
    if info is None:
        raise KeyError(f"No price information for {litellm_model}")
    inp = info["input_cost_per_token"]
    return {
        "input": inp,
        "output": info["output_cost_per_token"],
        "cache_read": info.get("cache_read_input_token_cost", inp * 0.1),
        "cache_write": info.get("cache_creation_input_token_cost", inp * 1.25),
    }


def usd(litellm_model: str, input_tokens: int, output_tokens: int, cache_read: int = 0, cache_write: int = 0,
        batch: bool = False, zero_cost: bool = False, input_usd_per_million: float | None = None,
        output_usd_per_million: float | None = None) -> float:
    if zero_cost:
        return 0.0
    if (input_usd_per_million is None) != (output_usd_per_million is None):
        raise ValueError("Both input and output token rates must be configured together")
    p = ({"input": input_usd_per_million / 1_000_000, "output": output_usd_per_million / 1_000_000,
          "cache_read": input_usd_per_million / 10_000_000,
          "cache_write": input_usd_per_million * 1.25 / 1_000_000}
         if input_usd_per_million is not None else prices(litellm_model))
    cost = (input_tokens * p["input"] + output_tokens * p["output"] + cache_read * p["cache_read"]
            + cache_write * p["cache_write"])
    return cost * (BATCH_DISCOUNT if batch else 1.0)


class Ledger:
    """runs/cost_ledger.json: spent USD per phase and in total. Enforces max_usd_per_phase / max_usd_total."""

    _lock = threading.Lock()

    def __init__(self, path: Path | None = None):
        self.path = Path(path or RUNS / "cost_ledger.json")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        budget = load_config().budget
        self.max_total = float(budget["max_usd_total"])
        self.max_phase = float(budget["max_usd_per_phase"])

    def _read(self) -> dict:
        if self.path.exists():
            return json.loads(self.path.read_text())
        return {"total_usd": 0.0, "phases": {}, "calls": 0}

    def add(self, phase: str, amount: float) -> None:
        with self._lock:
            d = self._read()
            d["total_usd"] = d["total_usd"] + amount
            d["phases"][phase] = d["phases"].get(phase, 0.0) + amount
            d["calls"] += 1
            self.path.write_text(json.dumps(d, indent=2))

    def spent(self, phase: str | None = None) -> float:
        d = self._read()
        return d["total_usd"] if phase is None else d["phases"].get(phase, 0.0)

    def check(self, phase: str, estimate: float) -> None:
        """Raise BudgetExceeded if spending `estimate` more would cross a hard cap."""
        phase_after = self.spent(phase) + estimate
        total_after = self.spent() + estimate
        if phase_after > self.max_phase:
            raise BudgetExceeded(f"phase {phase}: spent {self.spent(phase):.2f} + estimate {estimate:.2f} "
                                 f"> max_usd_per_phase {self.max_phase}")
        if total_after > self.max_total:
            raise BudgetExceeded(f"total: spent {self.spent():.2f} + estimate {estimate:.2f} "
                                 f"> max_usd_total {self.max_total}")
