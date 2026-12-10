"""Experiment configuration: the only place model strings and budgets are read from."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
RAW = DATA / "raw"
PROCESSED = DATA / "processed"
RUNS = ROOT / "runs"
RESULTS = ROOT / "results"
DOCS = ROOT / "docs"
PAPER = ROOT / "paper"

SEEDS = (2027, 2028, 2029)

load_dotenv(ROOT / ".env")


def _expand(value):
    if isinstance(value, str):
        return re.sub(r"\$\{(\w+)\}", lambda m: os.environ.get(m.group(1), ""), value)
    if isinstance(value, dict):
        return {k: _expand(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_expand(v) for v in value]
    return value


@dataclass
class ModelSpec:
    id: str
    litellm: str
    api_base: str | None = None
    enabled: bool = True
    reasoning_effort: str | None = None  # OpenAI reasoning models only
    api_key_env: str | None = None  # env var holding the key of an OpenAI-compatible endpoint
    enable_thinking: bool | None = None  # vLLM chat_template_kwargs (Qwen); None = endpoint default
    rpm_limit: int | None = None  # client-side request pacing (requests per minute)
    exploratory: bool = False  # outside the paper's scope: excluded from make_results (D24)
    zero_cost: bool = False  # provider has no metered per-token charge; omit it from the USD budget ledger
    input_usd_per_million: float | None = None  # explicit rate for a model absent from LiteLLM's price map
    output_usd_per_million: float | None = None  # explicit rate for a model absent from LiteLLM's price map

    @property
    def provider(self) -> str:
        if self.api_base:
            return "openai_compatible"
        return self.litellm.split("/", 1)[0] if "/" in self.litellm else "openai_compatible"


@dataclass
class Config:
    raw: dict
    models: list[ModelSpec] = field(default_factory=list)

    @property
    def budget(self) -> dict:
        return self.raw["budget"]

    @property
    def solver(self) -> dict:
        return self.raw["solver"]

    @property
    def sampling(self) -> dict:
        return self.raw["sampling"]

    @property
    def enabled_models(self) -> list[ModelSpec]:
        return [m for m in self.models if m.enabled]

    def model(self, model_id: str) -> ModelSpec:
        return next(m for m in self.models if m.id == model_id)

    @property
    def strongest_model(self) -> ModelSpec:
        """Probe formalizer: `probe_formalizer` if set, else the last enabled hosted model in config order."""
        if self.raw.get("probe_formalizer"):
            return self.model(self.raw["probe_formalizer"])
        return self.enabled_models[-1]

    @property
    def seeds(self) -> tuple[int, ...]:
        return SEEDS[: int(self.sampling.get("runs_per_config", 3))]

    def benchmark_enabled(self, name: str) -> bool:
        return bool(self.raw["benchmarks"].get(name, False))


def load_config(path: Path | None = None) -> Config:
    raw = _expand(yaml.safe_load(open(path or ROOT / "config" / "experiment.yaml")))
    models = [ModelSpec(**m) for m in raw["models"]]
    return Config(raw=raw, models=models)
