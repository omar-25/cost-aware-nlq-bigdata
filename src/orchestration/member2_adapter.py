"""Connects conditions D and E to Member 2's pipeline core (`src/pipeline`).

Request bodies, reply parsing, SQL extraction, SQL execution and scoring are all
Member 2's code, so D and E are built and scored exactly as A and B were.
Only two things stay on our side, because voting needs them:

* Retries, throttling and caching are done by `Coordinator`, so each call is made
  once by `LLMClient` (`max_attempts=1`, no cache). Member 2's cache key has no
  sample number; through it, every repeated sample would replay the first one.
* HTTP errors are turned into our exception types (rate limit with Retry-After,
  transient, fatal) inside the `transport` hook that `LLMClient` accepts.
"""
import os
import re
import threading
from pathlib import Path
from time import perf_counter

import requests

from src.pipeline import (BirdExample, EvaluationStatus, ExecutionStatus, LLMClient,
                          ModelConfig, evaluate_prediction, execute_sql, get_api_key)
from src.pipeline.llm_client import _retry_after

from .config import ModelSpec
from .interfaces import (ExecResult, FatalError, LLMRequest, LLMResponse, Question,
                         RateLimitError, TransientError)

# LLMClient's error text when the provider stopped early (e.g. hit max tokens).
_TRUNCATED = "Provider stopped without a complete SQL response"


def _reply_text(provider: str, payload: dict) -> str:
    """The reply text, read the same way as `src.pipeline.llm_client._parse_response`.

    Needed for linking, whose reply is JSON, not SQL.
    """
    if provider == "gemini":
        parts = (((payload.get("candidates") or [{}])[0]).get("content") or {}).get("parts") or []
        return "".join(p.get("text", "") for p in parts if not p.get("thought"))
    return (((payload.get("choices") or [{}])[0]).get("message") or {}).get("content") or ""


def _transport(request: requests.Request, timeout: float) -> dict:
    """Same POST as Member 2's `_post`, raising our error types instead of HTTPError."""
    try:
        response = requests.post(request.url, json=request.json, headers=request.headers,
                                 timeout=timeout, allow_redirects=False)
    except requests.RequestException as err:
        raise TransientError(type(err).__name__) from err
    code, text = response.status_code, response.text[:300]
    if code == 429:
        # Groq: "tokens per day (TPD)"; Gemini: quotaId "...PerDay...", delay in the body.
        daily = re.search(r"per ?day|\((?:TPD|RPD)\)", response.text, re.IGNORECASE) is not None
        delay = _retry_after(response.headers.get("Retry-After")) or next(
            (float(d) for d in re.findall(r'"retryDelay":\s*"([\d.]+)s"', response.text)), None)
        raise RateLimitError(text, delay or None, daily)
    if code in (408, 500, 502, 503, 504):
        raise TransientError(f"HTTP {code}")
    if not 200 <= code < 300:
        raise FatalError(f"HTTP {code}: {text}")
    try:
        payload = response.json()
    except ValueError as err:
        raise TransientError("response was not JSON") from err
    if not isinstance(payload, dict):
        raise TransientError("response was not a JSON object")
    return payload


_KEY_VARS = {"groq": "GROQ_API_KEY", "gemini": "GEMINI_API_KEY"}


def api_keys(provider: str) -> list[str]:
    """Every key for a provider: Member 2's lookup first, then GROQ_API_KEY2,
    GROQ_API_KEY3, ... (or GEMINI_API_KEY2, ...) in numeric order, without repeats."""
    prefix = _KEY_VARS[provider]
    extra = sorted((int(name[len(prefix):]), value.strip()) for name, value in os.environ.items()
                   if name.startswith(prefix) and name[len(prefix):].isdigit() and value.strip())
    keys = [get_api_key(provider)] + [value for _, value in extra]
    return list(dict.fromkeys(k for k in keys if k))


class Member2Client:
    """Our `ModelClient` protocol on top of Member 2's `LLMClient`.

    With several keys, a key that hits its daily limit is set aside and the same
    request is sent with the next one. Model, prompt and settings do not change, so
    the result is the same as with one key. Only when every key is used up does the
    daily RateLimitError reach the coordinator, which stops the run.
    """

    def __init__(self, provider: str, models: dict[str, ModelSpec], transport=_transport,
                 keys: list[str] | None = None):
        self.provider, self.models, self.transport = provider, models, transport
        self.keys = list(keys) if keys is not None else api_keys(provider)
        self._current = 0
        self._lock = threading.Lock()

    def complete(self, request: LLMRequest, timeout_s: float) -> LLMResponse:
        while True:
            with self._lock:
                index = self._current
            key = self.keys[index] if index < len(self.keys) else None
            try:
                return self._complete(request, timeout_s, key)
            except RateLimitError as err:
                if not err.daily:
                    raise
                with self._lock:
                    if self._current == index:  # another thread may have moved on already
                        self._current += 1
                    if self._current >= len(self.keys):
                        raise

    def _complete(self, request: LLMRequest, timeout_s: float, key: str | None) -> LLMResponse:
        spec = self.models[request.model]
        config = ModelConfig(self.provider, request.model, spec.usd_in, spec.usd_out,
                             request.temperature, request.max_tokens)
        seen: dict = {}

        def transport(req, timeout):
            seen["payload"] = self.transport(req, timeout)
            return seen["payload"]

        started = perf_counter()
        result = LLMClient(config, max_attempts=1, request_timeout=timeout_s, transport=transport,
                           credential_lookup=lambda provider: key).generate_sql(request.prompt)
        latency = round(perf_counter() - started, 4)
        if result.status == "configuration_error":
            raise FatalError(result.error or "configuration error")
        if "payload" not in seen:
            raise TransientError(result.error or result.status)
        # A truncated reply is a failed candidate, as in A/B. Its tokens are still billed.
        text = "" if result.error == _TRUNCATED else _reply_text(self.provider, seen["payload"])
        return LLMResponse(text, result.input_tokens or 0, result.output_tokens or 0, latency)


def make_clients(models: dict[str, ModelSpec]) -> dict:
    missing = [p for p in ("groq", "gemini") if not get_api_key(p)]
    if missing:
        names = {"groq": "GROQ_API_KEY", "gemini": "GEMINI_API_KEY"}
        raise FatalError(f"missing API keys: {', '.join(names[p] for p in missing)} (put them in .env)")
    return {p: Member2Client(p, models) for p in ("groq", "gemini")}


def _exec_result(result) -> ExecResult:
    ok = result.status == ExecutionStatus.SUCCESS
    return ExecResult(ok, result.rows if ok else (), result.error or "", round(result.latency_ms / 1000, 4))


class Member2Executor:
    """Member 2's read-only executor and BIRD-mode evaluator, same timeout as A/B."""

    def __init__(self, databases_dir: Path, timeout_s: float = 30.0):
        self.dir, self.timeout_s = Path(databases_dir), timeout_s

    def path(self, db_id: str) -> Path:
        return self.dir / db_id / f"{db_id}.sqlite"

    def execute(self, db_id: str, sql: str) -> ExecResult:
        if not sql:
            return ExecResult(False, error="no SQL in response")
        return _exec_result(execute_sql(self.path(db_id), sql, timeout_seconds=self.timeout_s))

    def score(self, q: Question, sql: str) -> tuple[str, bool]:
        """(status, correct) exactly as A/B: correct, incorrect, prediction_failed,
        reference_failed, or invalid_response when no candidate contained SQL."""
        if not sql:
            return "invalid_response", False
        example = BirdExample.from_bird({"question_id": q.question_id, "db_id": q.db_id,
                                         "question": q.question, "evidence": q.evidence,
                                         "SQL": q.gold_sql}, self.path(q.db_id))
        result = evaluate_prediction(example, sql, timeout_seconds=self.timeout_s,
                                     comparison_mode="bird")
        return result.status.value, result.status == EvaluationStatus.CORRECT
