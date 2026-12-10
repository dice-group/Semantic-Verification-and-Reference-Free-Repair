"""cover_oracle: COVER in oracle mode (verifier = E2/E1 against the reference). Upper-bound sanity check only."""
from __future__ import annotations

from rwm.pipelines import cover_td
from rwm.pipelines.base import formalism


def supports(benchmark: str) -> bool:
    return formalism(benchmark) == "csp"


def run(items, model, seed, llm):
    return cover_td.run(items, model, seed, llm, mode="oracle", name="cover_oracle")
