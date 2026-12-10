from types import SimpleNamespace

import pytest

from rwm.llm.client import LLM, Request
from rwm.llm.cost import usd


def test_complete_many_raises_when_realtime_call_fails():
    llm = object.__new__(LLM)
    llm.key = lambda request: "request-key"
    llm.cache = SimpleNamespace(get=lambda key: None)
    llm.ledger = SimpleNamespace(check=lambda phase, estimate: None)
    llm.phase = "test"
    llm.max_workers = 1
    llm.estimate = lambda requests: 0.0
    llm.cfg = SimpleNamespace(model=lambda model_id: SimpleNamespace(provider="openai_compatible"))

    def fail(request, key):
        raise ValueError("invalid credentials")

    llm._call_realtime = fail
    request = Request("qwen38", "system", (("user", "prompt"),))

    with pytest.raises(RuntimeError, match="LLM call failed after retries for request request-key") as exc:
        llm.complete_many([request])

    assert isinstance(exc.value.__cause__, ValueError)


def test_explicit_token_rates_support_models_absent_from_litellm():
    assert usd("unlisted-model", 1_000_000, 1_000_000, input_usd_per_million=2.0,
               output_usd_per_million=10.0) == 12.0


def test_compat_clients_are_scoped_to_their_endpoint(monkeypatch):
    monkeypatch.setenv("DICE_LLM_API_KEY", "dice-key")
    monkeypatch.setenv("AI_GATEWAY_API_KEY", "gateway-key")
    llm = object.__new__(LLM)
    dice = SimpleNamespace(id="qwen38", api_base="https://dice.example/v1", api_key_env="DICE_LLM_API_KEY")
    gateway = SimpleNamespace(id="sonnet55", api_base="https://gateway.example/v1", api_key_env="AI_GATEWAY_API_KEY")

    assert llm._compat_client(dice) is llm._compat_client(dice)
    assert llm._compat_client(dice) is not llm._compat_client(gateway)
