"""drago3: DRAGO with a 3-round semantic repair budget (analysis variant)."""
from __future__ import annotations

from rwm.pipelines import drago


def supports(benchmark: str) -> bool:
    return True


def run(items, model, seed, llm):
    return drago.run(items, model, seed, llm, semantic_rounds=3, name="drago3")
