"""LLM client: cached, budget-guarded, realtime (threaded) or Anthropic Message Batches.

All calls go through `LLM.complete_many`. Every response is stored in the sqlite cache with token usage,
USD cost and the exact provider model id, so re-runs are free and deterministic.
"""
from __future__ import annotations

import logging
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from tenacity import retry, retry_if_exception, stop_after_attempt, wait_exponential

from rwm.config import load_config
from rwm.llm.cache import Cache, request_key
from rwm.llm.cost import BudgetExceeded, Ledger, usd

log = logging.getLogger("rwm.llm")

CACHE_SYSTEM_MIN_CHARS = 6000  # prompt-cache long system prompts (Anthropic ephemeral cache)
REASONING_HEADROOM = 16000  # extra completion tokens for OpenAI reasoning models (reasoning counts as output)


@dataclass(frozen=True)
class Request:
    model_id: str
    system: str
    messages: tuple  # tuple of (role, content)
    max_tokens: int = 4096
    temperature: float | None = None  # None -> config sampling.temperature
    seed: int = 2027
    tag: str = ""  # stage label for logging / output-length estimation (not part of the key)


@dataclass
class Response:
    text: str
    key: str
    provider_model: str
    input_tokens: int
    output_tokens: int
    usd: float
    cached: bool
    stop_reason: str = ""
    meta: dict = field(default_factory=dict)


class _Pacer:
    """Process-wide minimum spacing between requests to an endpoint with a requests-per-minute limit."""
    _lock = threading.Lock()
    _next: dict[str, float] = {}

    @classmethod
    def wait(cls, name: str, rpm: int) -> None:
        gap = 60.0 / rpm * 1.05
        with cls._lock:
            now = time.monotonic()
            slot = max(now, cls._next.get(name, 0.0))
            cls._next[name] = slot + gap
        if slot > now:
            time.sleep(slot - now)


def _retryable(exc: Exception) -> bool:
    name = type(exc).__name__
    return name in {"RateLimitError", "APIConnectionError", "APITimeoutError", "InternalServerError",
                    "OverloadedError", "ServiceUnavailableError"} or "overloaded" in str(exc).lower()


class LLM:
    def __init__(self, phase: str, cache: Cache | None = None, ledger: Ledger | None = None,
                 max_workers: int = 8):
        self.cfg = load_config()
        self.phase = phase
        self.cache = cache or Cache()
        self.ledger = ledger or Ledger()
        self.max_workers = max_workers
        self._anthropic = None
        self._openai = None

    # ---------------------------------------------------------------- helpers
    def _spec(self, req: Request):
        spec = self.cfg.model(req.model_id)
        temp = self.cfg.sampling["temperature"] if req.temperature is None else req.temperature
        params = {"max_tokens": req.max_tokens, "temperature": temp}
        if spec.reasoning_effort:  # only for OpenAI reasoning models, so Anthropic cache keys are unchanged
            params["reasoning_effort"] = spec.reasoning_effort
        return spec, params

    def key(self, req: Request) -> str:
        spec, params = self._spec(req)
        return request_key(spec.litellm, req.system, req.messages, params, req.seed)

    def _client(self):
        if self._anthropic is None:
            import anthropic
            self._anthropic = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"], max_retries=4)
        return self._anthropic

    def _openai_client(self):
        if self._openai is None:
            import openai
            self._openai = openai.OpenAI(api_key=os.environ["OPENAI_API_KEY"], max_retries=4)
        return self._openai

    def _compat_client(self, spec):
        if not spec.api_base:
            raise RuntimeError(f"Model {spec.id} requires a configured API base URL")
        import openai
        key = (spec.api_base, spec.api_key_env)
        if not hasattr(self, "_compat"):
            self._compat = {}
        if key not in self._compat:
            api_key = os.environ.get(spec.api_key_env or "")
            if not api_key:
                raise RuntimeError(f"Model {spec.id} requires {spec.api_key_env} to be set")
            self._compat[key] = openai.OpenAI(base_url=spec.api_base, api_key=api_key, max_retries=6)
        return self._compat[key]

    def _openai_params(self, req: Request) -> dict:
        spec, params = self._spec(req)
        # GPT-5 accepts only the default temperature: provider-default sampling, as for Anthropic (D9, D17).
        body = {"model": spec.litellm.split("/", 1)[1], "seed": req.seed,
                "messages": [{"role": "system", "content": req.system}]
                + [{"role": r, "content": c} for r, c in req.messages],
                "max_completion_tokens": params["max_tokens"] + (REASONING_HEADROOM if spec.reasoning_effort else 0)}
        if spec.reasoning_effort:
            body["reasoning_effort"] = spec.reasoning_effort
        return body

    @staticmethod
    def _openai_usage(u: dict) -> dict:
        cached = ((u.get("prompt_tokens_details") or {}).get("cached_tokens")) or 0
        return {"input_tokens": u.get("prompt_tokens", 0) - cached, "output_tokens": u.get("completion_tokens", 0),
                "cache_read_input_tokens": cached}

    def _record_openai(self, req: Request, key: str, body: dict, batch: bool) -> Response:
        choice = body["choices"][0]
        return self._record(req, key, choice["message"].get("content") or "", body.get("model", ""),
                            choice.get("finish_reason") or "", self._openai_usage(body.get("usage") or {}), batch)

    def _anthropic_params(self, req: Request) -> dict:
        spec, params = self._spec(req)
        system = [{"type": "text", "text": req.system}]
        if len(req.system) >= CACHE_SYSTEM_MIN_CHARS:
            system[0]["cache_control"] = {"type": "ephemeral"}
        # Since 2026-10-21 the Messages API rejects temperature/top_p/top_k on every model: provider-default
        # sampling is used (the configured temperature stays part of the cache key only). See decisions.md D9.
        return {"model": spec.litellm.split("/", 1)[1], "system": system,
                "messages": [{"role": r, "content": c} for r, c in req.messages], "max_tokens": params["max_tokens"]}

    def estimate(self, reqs: list[Request]) -> float:
        total = 0.0
        for r in reqs:
            spec, _ = self._spec(r)
            in_tok = (len(r.system) + sum(len(c) for _, c in r.messages)) / 3.2
            out_tok = self.cache.mean_output_tokens(r.tag, spec.litellm) or r.max_tokens * 0.35
            total += usd(spec.litellm, int(in_tok), int(out_tok), zero_cost=spec.zero_cost,
                         input_usd_per_million=spec.input_usd_per_million,
                         output_usd_per_million=spec.output_usd_per_million)
        return total

    def _record(self, req: Request, key: str, text: str, provider_model: str, stop: str, u: dict,
                batch: bool) -> Response:
        spec, params = self._spec(req)
        cost = usd(spec.litellm, u.get("input_tokens", 0), u.get("output_tokens", 0),
                   u.get("cache_read_input_tokens", 0) or 0, u.get("cache_creation_input_tokens", 0) or 0, batch,
                   zero_cost=spec.zero_cost, input_usd_per_million=spec.input_usd_per_million,
                   output_usd_per_million=spec.output_usd_per_million)
        self.cache.put(key, model=spec.litellm, provider_model=provider_model, tag=req.tag, phase=self.phase,
                       request=repr((req.system[:200], req.messages[-1][1][:2000] if req.messages else "")),
                       response=text, stop_reason=stop, input_tokens=u.get("input_tokens", 0),
                       output_tokens=u.get("output_tokens", 0),
                       cache_read_tokens=u.get("cache_read_input_tokens", 0) or 0,
                       cache_write_tokens=u.get("cache_creation_input_tokens", 0) or 0, usd=cost, batch=int(batch))
        self.ledger.add(self.phase, cost)
        return Response(text, key, provider_model, u.get("input_tokens", 0), u.get("output_tokens", 0), cost,
                        False, stop)

    @staticmethod
    def _from_cache(row: dict) -> Response:
        return Response(row["response"], row["key"], row["provider_model"], row["input_tokens"],
                        row["output_tokens"], row["usd"], True, row["stop_reason"] or "")

    # ---------------------------------------------------------------- realtime
    @retry(retry=retry_if_exception(_retryable), wait=wait_exponential(min=4, max=120), stop=stop_after_attempt(8))
    def _call_realtime(self, req: Request, key: str) -> Response:
        spec, params = self._spec(req)
        if spec.provider == "anthropic":
            msg = self._client().messages.create(**self._anthropic_params(req))
            text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
            u = msg.usage.model_dump() if hasattr(msg.usage, "model_dump") else dict(msg.usage)
            return self._record(req, key, text, msg.model, msg.stop_reason or "", u, batch=False)
        if spec.provider == "openai":
            resp = self._openai_client().chat.completions.create(**self._openai_params(req))
            return self._record_openai(req, key, resp.model_dump(), batch=False)
        msgs = [{"role": "system", "content": req.system}] + [{"role": r, "content": c} for r, c in req.messages]
        if spec.provider == "openai_compatible" and spec.api_base:  # self-hosted vLLM endpoint (D24)
            if spec.rpm_limit:
                _Pacer.wait(spec.api_base, spec.rpm_limit)
            body = self._compat_client(spec).chat.completions.create(
                model=spec.litellm, messages=msgs, seed=req.seed, timeout=600, **params,
                extra_body=({"chat_template_kwargs": {"enable_thinking": spec.enable_thinking}}
                            if spec.enable_thinking is not None else None)).model_dump()
            return self._record_openai(req, key, body, batch=False)
        import litellm
        kw = {"api_base": spec.api_base, "api_key": os.environ.get("VLLM_API_KEY")} if spec.api_base else {}
        resp = litellm.completion(model=spec.litellm, messages=msgs, seed=req.seed, **params, **kw)
        u = {"input_tokens": resp.usage.prompt_tokens, "output_tokens": resp.usage.completion_tokens}
        return self._record(req, key, resp.choices[0].message.content or "", resp.model,
                            resp.choices[0].finish_reason or "", u, batch=False)

    # ---------------------------------------------------------------- batch
    def _run_batch(self, todo: list[tuple[Request, str]]) -> dict[str, Response]:
        client = self._client()
        out: dict[str, Response] = {}
        for start in range(0, len(todo), 5000):
            chunk = todo[start:start + 5000]
            batch = client.messages.batches.create(requests=[
                {"custom_id": key, "params": self._anthropic_params(req)} for req, key in chunk])
            log.info("batch %s submitted (%d requests)", batch.id, len(chunk))
            delay = 20
            while True:
                batch = client.messages.batches.retrieve(batch.id)
                if batch.processing_status == "ended":
                    break
                time.sleep(delay)
                delay = min(delay * 1.5, 120)
            by_key = {key: req for req, key in chunk}
            for item in client.messages.batches.results(batch.id):
                req = by_key[item.custom_id]
                if item.result.type == "succeeded":
                    msg = item.result.message
                    text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
                    out[item.custom_id] = self._record(req, item.custom_id, text, msg.model, msg.stop_reason or "",
                                                       msg.usage.model_dump(), batch=True)
        return out

    def _run_openai_batch(self, todo: list[tuple[Request, str]]) -> dict[str, Response]:
        """OpenAI Batch API (50% price). Failed items are left out and fall back to realtime."""
        import json
        client = self._openai_client()
        out: dict[str, Response] = {}
        for start in range(0, len(todo), 20000):
            chunk = todo[start:start + 20000]
            lines = [json.dumps({"custom_id": key, "method": "POST", "url": "/v1/chat/completions",
                                 "body": self._openai_params(req)}) for req, key in chunk]
            f = client.files.create(file=("batch.jsonl", "\n".join(lines).encode()), purpose="batch")
            batch = client.batches.create(input_file_id=f.id, endpoint="/v1/chat/completions",
                                          completion_window="24h")
            log.info("openai batch %s submitted (%d requests)", batch.id, len(chunk))
            delay = 20
            while batch.status not in ("completed", "failed", "expired", "cancelled"):
                time.sleep(delay)
                delay = min(delay * 1.5, 120)
                batch = client.batches.retrieve(batch.id)
            if batch.status != "completed":
                log.error("openai batch %s ended with status %s", batch.id, batch.status)
            by_key = {key: req for req, key in chunk}
            if batch.output_file_id:
                for line in client.files.content(batch.output_file_id).text.splitlines():
                    item = json.loads(line)
                    resp = item.get("response") or {}
                    if resp.get("status_code") == 200:
                        out[item["custom_id"]] = self._record_openai(by_key[item["custom_id"]], item["custom_id"],
                                                                     resp["body"], batch=True)
        return out

    # ---------------------------------------------------------------- public
    def complete_many(self, reqs: list[Request], mode: str = "auto", progress: bool = False) -> list[Response]:
        keys = [self.key(r) for r in reqs]
        results: dict[str, Response] = {}
        todo: dict[str, Request] = {}
        for r, k in zip(reqs, keys):
            row = self.cache.get(k)
            if row is not None:
                results[k] = self._from_cache(row)
            else:
                todo.setdefault(k, r)
        if todo:
            est = self.estimate(list(todo.values()))
            self.ledger.check(self.phase, est)
            providers = {self.cfg.model(r.model_id).provider for r in todo.values()}
            use_batch = (len(providers) == 1 and providers <= {"anthropic", "openai"}
                         and (mode == "batch" or (mode == "auto" and len(todo) >= 40)))
            log.info("LLM %s: %d cached, %d new (est. $%.2f, %s)", self.phase, len(results), len(todo), est,
                     "batch" if use_batch else "realtime")
            pending = list(todo.items())
            if use_batch:
                run_batch = self._run_openai_batch if providers == {"openai"} else self._run_batch
                results.update(run_batch([(r, k) for k, r in pending]))
                pending = [(k, r) for k, r in pending if k not in results]  # errored items fall back to realtime
            if pending:
                with ThreadPoolExecutor(self.max_workers) as ex:
                    futs = {k: ex.submit(self._call_realtime, r, k) for k, r in pending}
                    for k, f in futs.items():
                        try:
                            results[k] = f.result()
                        except BudgetExceeded:
                            raise
                        except Exception as e:
                            log.error("LLM call failed after retries: %s", e)
                            raise RuntimeError(f"LLM call failed after retries for request {k}: {e}") from e
        return [results[k] for k in keys]

    def complete(self, req: Request) -> Response:
        return self.complete_many([req], mode="realtime")[0]
