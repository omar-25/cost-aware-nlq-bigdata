"""Provider-independent SQL generation through the Gemini and Groq REST APIs."""

from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from math import isfinite
import os
import re
from time import perf_counter, sleep
from typing import Any, Literal
from urllib.parse import quote

import requests

from .response_cache import ResponseCache, response_key


Provider = Literal["gemini", "groq"]
_KEY_NAMES = {"gemini": ("GEMINI_API_KEY", "GOOGLE_API_KEY"), "groq": ("GROQ_API_KEY",)}
_SQL_START = re.compile(r"(?:SELECT|WITH|VALUES)\b", re.I)
_FENCE = re.compile(r"```(?:sql|sqlite)?[ \t]*\r?\n(.*?)```", re.I | re.S)


@dataclass(frozen=True)
class ModelConfig:
    """A model ID, generation settings, and optional USD prices per million tokens."""

    provider: Provider
    model: str
    input_price_per_million: float | None = None
    output_price_per_million: float | None = None
    temperature: float = 0.0
    max_output_tokens: int = 8192

    def __post_init__(self) -> None:
        if self.provider not in _KEY_NAMES or not self.model.strip():
            raise ValueError("Specify a Gemini or Groq model ID")
        if not isfinite(self.temperature) or not 0 <= self.temperature <= 2:
            raise ValueError("temperature must be between 0 and 2")
        if type(self.max_output_tokens) is not int or self.max_output_tokens < 1:
            raise ValueError("max_output_tokens must be a positive integer")
        for price in (self.input_price_per_million, self.output_price_per_million):
            if price is not None and (not isfinite(price) or price < 0):
                raise ValueError("Token prices must be finite and nonnegative")

    def estimate_cost(self, input_tokens: int | None, output_tokens: int | None) -> float | None:
        """Estimate standard list-price cost for the token counts, in USD."""
        if (
            input_tokens is None or output_tokens is None
            or self.input_price_per_million is None or self.output_price_per_million is None
        ):
            return None
        return (
            input_tokens * self.input_price_per_million
            + output_tokens * self.output_price_per_million
        ) / 1_000_000


@dataclass(frozen=True)
class LLMResult:
    """A generation outcome and telemetry from its original provider request(s)."""

    status: str
    sql: str | None = None
    reported_model: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    api_calls: int = 0
    latency_ms: float = 0.0
    error: str | None = None
    cache_hit: bool = False


def get_api_key(provider: Provider) -> str | None:
    """Read a configured key from the environment, then from Colab Secrets."""
    names = _KEY_NAMES[provider]
    for name in names:
        value = os.environ.get(name, "").strip()
        if value:
            return value
    try:
        from google.colab import userdata
    except ImportError:
        return None
    for name in names:
        try:
            value = userdata.get(name)
        except (userdata.SecretNotFoundError, userdata.NotebookAccessError, userdata.TimeoutException):
            continue
        if value and value.strip():
            return value.strip()
    return None


def extract_sql(text: str) -> str:
    """Extract plain SQL or the sole SQL/SQLite Markdown block from a reply."""
    blocks = _FENCE.findall(text)
    if "```" in text and (len(blocks) != 1 or text.count("```") != 2):
        raise ValueError("Expected one SQL code block")
    sql = (blocks[0] if blocks else text).strip()
    query = sql
    while query.startswith(("--", "/*")):
        delimiter = "\n" if query.startswith("--") else "*/"
        query = query[2:].partition(delimiter)[2].lstrip()
    if not _SQL_START.match(query):
        raise ValueError("Response did not contain a SELECT, WITH, or VALUES query")
    return sql


def _request(config: ModelConfig, prompt: str, key: str) -> requests.Request:
    if config.provider == "gemini":
        model = quote(config.model.removeprefix("models/"), safe="")
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        headers = {"x-goog-api-key": key}
        body = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": config.temperature, "maxOutputTokens": config.max_output_tokens,
            },
        }
    else:
        url = "https://api.groq.com/openai/v1/chat/completions"
        headers = {"Authorization": f"Bearer {key}"}
        body = {
            "model": config.model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": config.temperature,
            "max_completion_tokens": config.max_output_tokens,
        }
    return requests.Request("POST", url, json=body, headers=headers)


def _post(request: requests.Request, timeout: float) -> dict[str, Any]:
    with requests.post(
        request.url, json=request.json, headers=request.headers, timeout=timeout,
        allow_redirects=False,
    ) as response:
        response.raise_for_status()
        if not 200 <= response.status_code < 300:
            raise requests.HTTPError(response=response)
        payload = response.json()
        if not isinstance(payload, dict):
            raise ValueError("Expected a JSON response object")
        return payload


def _count(value: Any) -> int | None:
    return value if type(value) is int and value >= 0 else None


def _parse_response(provider: Provider, body: dict[str, Any]) -> LLMResult:
    if provider == "gemini":
        items = body.get("candidates") or [{}]
        candidate = items[0]
        parts = (candidate.get("content") or {}).get("parts") or []
        text = "".join(part.get("text", "") for part in parts if not part.get("thought"))
        finish = candidate.get("finishReason")
        success_reasons = (None, "STOP")
        usage = body.get("usageMetadata") or {}
        model = body.get("modelVersion")
        input_tokens = _count(usage.get("promptTokenCount"))
        visible = _count(usage.get("candidatesTokenCount"))
        thoughts = _count(usage.get("thoughtsTokenCount", 0))
        output_tokens = visible + thoughts if visible is not None and thoughts is not None else None
    else:
        choice = (body.get("choices") or [{}])[0]
        text = (choice.get("message") or {}).get("content") or ""
        finish = choice.get("finish_reason")
        success_reasons = (None, "stop")
        usage = body.get("usage") or {}
        model = body.get("model")
        input_tokens = _count(usage.get("prompt_tokens"))
        output_tokens = _count(usage.get("completion_tokens"))

    metadata = LLMResult(
        "invalid_response", reported_model=model if isinstance(model, str) else None,
        input_tokens=input_tokens, output_tokens=output_tokens,
    )
    if finish not in success_reasons:
        return replace(metadata, error="Provider stopped without a complete SQL response")
    try:
        return replace(metadata, status="success", sql=extract_sql(text))
    except (ValueError, TypeError):
        return replace(metadata, error="Provider did not return a single SQL candidate")


def _retry_after(header: str | None) -> float:
    if not header:
        return 0
    try:
        return max(0.0, float(header))
    except ValueError:
        try:
            when = parsedate_to_datetime(header)
            if when.tzinfo is None:
                when = when.replace(tzinfo=timezone.utc)
            return max(0.0, (when - datetime.now(timezone.utc)).total_seconds())
        except (ValueError, TypeError, OverflowError):
            return 0


class LLMClient:
    """Generate one SQL candidate with bounded retries and optional replay."""

    def __init__(
        self,
        config: ModelConfig,
        *,
        cache: ResponseCache | None = None,
        max_attempts: int = 3,
        request_timeout: float = 60.0,
        max_retry_delay: float = 30.0,
        transport: Callable[[requests.Request, float], dict[str, Any]] = _post,
        credential_lookup: Callable[[Provider], str | None] = get_api_key,
    ):
        if type(max_attempts) is not int or not 1 <= max_attempts <= 10:
            raise ValueError("max_attempts must be an integer from 1 to 10")
        if not isfinite(request_timeout) or request_timeout <= 0:
            raise ValueError("request_timeout must be finite and positive")
        if not isfinite(max_retry_delay) or max_retry_delay < 0:
            raise ValueError("max_retry_delay must be finite and nonnegative")
        self.config = config
        self.cache = cache
        self.max_attempts = max_attempts
        self.request_timeout = request_timeout
        self.max_retry_delay = max_retry_delay
        self._transport = transport
        self._credential_lookup = credential_lookup

    def generate_sql(self, prompt: str) -> LLMResult:
        """Return SQL and observed telemetry, or a structured generation failure."""
        config = self.config
        key = response_key(config.provider, config.model, prompt, {
            "temperature": config.temperature, "max_output_tokens": config.max_output_tokens,
        })
        if self.cache is not None:
            cached = self.cache.load(key)
            if cached is not None:
                return replace(LLMResult(**cached), cache_hit=True)

        credential = self._credential_lookup(config.provider)
        if not credential:
            return LLMResult("configuration_error", error=f"Missing {config.provider} API key")
        request = _request(config, prompt, credential)
        started = perf_counter()
        for attempt in range(1, self.max_attempts + 1):
            retry = False
            wait = min(self.max_retry_delay, 2 ** (attempt - 1))
            try:
                result = _parse_response(config.provider, self._transport(request, self.request_timeout))
            except requests.HTTPError as exc:
                response = exc.response
                code = response.status_code if response is not None else None
                after = _retry_after(response.headers.get("Retry-After") if response is not None else None)
                wait = max(wait, after)
                retry = code in (408, 429, 500, 502, 503, 504)
                status = "api_error"
                if code == 429:
                    status = "rate_limited"
                elif code in (401, 403, 404):
                    status = "configuration_error"
                elif retry:
                    status = "service_unavailable"
                error = f"{config.provider} returned HTTP {code}" if code is not None else "HTTP request failed"
                result = LLMResult(status, error=error)
            except requests.exceptions.JSONDecodeError:
                result = LLMResult("invalid_response", error=f"{config.provider} returned malformed JSON")
            except requests.RequestException:
                retry = True
                result = LLMResult("network_error", error=f"{config.provider} connection failed")
            except (ValueError, TypeError, AttributeError, IndexError, KeyError):
                result = LLMResult("invalid_response", error=f"{config.provider} returned malformed data")

            if not retry or attempt == self.max_attempts or wait > self.max_retry_delay:
                result = replace(result, api_calls=attempt, latency_ms=(perf_counter() - started) * 1000)
                if result.status == "success" and self.cache is not None:
                    self.cache.store(key, asdict(result))
                return result
            sleep(wait)
