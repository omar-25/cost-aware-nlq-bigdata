"""Runs LLM calls: parallel fan-out, timeouts, backoff, throttling, caching."""
import hashlib
import json
import random
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass

from .config import Config
from .cost import CallEvent
from .interfaces import LLMRequest, ModelClient, RateLimitError, ResponseCache, TransientError


class StopRun(Exception):
    """Daily quota reached: save progress and resume later."""


class CallExhausted(Exception):
    """Retries used up. The question is left unrecorded so a rerun can finish it."""


@dataclass(frozen=True)
class CallResult:
    text: str
    events: tuple  # failed attempts (phase "retries"), then the successful call

    @property
    def latency_s(self) -> float:
        """API time including failed attempts, excluding backoff and throttle waits."""
        return sum(e.latency_s for e in self.events)


class Throttle:
    """Keeps one model under its requests- and tokens-per-minute limits."""

    def __init__(self, rpm: int, tpm: int, clock=time.monotonic, sleep=time.sleep):
        self.rpm, self.tpm, self.clock, self.sleep = rpm, tpm, clock, sleep
        self.window: deque = deque()
        self.lock = threading.Lock()

    def acquire(self, tokens: int) -> None:
        tokens = min(tokens, self.tpm)
        while True:
            with self.lock:
                now = self.clock()
                while self.window and now - self.window[0][0] >= 60:
                    self.window.popleft()
                if len(self.window) < self.rpm and sum(t for _, t in self.window) + tokens <= self.tpm:
                    self.window.append((now, tokens))
                    return
                wait = 60 - (now - self.window[0][0])
            self.sleep(max(wait, 0.05))


def cache_key(request: LLMRequest, reasoning: str) -> str:
    payload = json.dumps([asdict(request), reasoning], sort_keys=True)
    return hashlib.sha256(payload.encode()).hexdigest()


class Coordinator:
    def __init__(self, config: Config, clients: dict[str, ModelClient], cache: ResponseCache,
                 sleep=time.sleep):
        self.config, self.clients, self.cache, self.sleep = config, clients, cache, sleep
        self.throttles = {n: Throttle(s.rpm, s.tpm, sleep=sleep) for n, s in config.models.items()}

    def call(self, request: LLMRequest, phase: str) -> CallResult:
        """Cached entries replay their original tokens, latency and failed attempts,

        so a rerun costs no quota but reports the same numbers as the first run.
        """
        spec = self.config.models[request.model]
        key = cache_key(request, spec.reasoning)
        entry = self.cache.get(key) or {"failed_attempts": []}
        failed = [CallEvent(**e) for e in entry["failed_attempts"]]
        if "text" in entry:
            done = CallEvent(phase, request.model, entry["tokens_in"], entry["tokens_out"],
                             entry["latency_s"])
            return CallResult(entry["text"], (*failed, done))

        for attempt in range(self.config.max_attempts):
            self.throttles[request.model].acquire(len(request.prompt) // 3 + self.config.expected_output_tokens)
            started = time.monotonic()
            try:
                r = self.clients[spec.provider].complete(request, self.config.timeout_s)
            except TransientError as err:
                failed.append(CallEvent("retries", request.model,
                                        latency_s=round(time.monotonic() - started, 4),
                                        error=f"{type(err).__name__}: {err}"[:300]))
                # Saved at once, so attempts survive a stopped run and stay counted.
                self.cache.put(key, {"failed_attempts": [asdict(e) for e in failed]})
                retry_after = getattr(err, "retry_after", None) or 0
                if getattr(err, "daily", False) or retry_after > self.config.max_wait_s:
                    raise StopRun(f"{request.model}: {err}") from err
                if attempt + 1 == self.config.max_attempts:
                    raise CallExhausted(f"{request.model}: {err}") from err
                backoff = self.config.backoff_base_s * 2**attempt * random.uniform(1, 1.25)
                self.sleep(max(retry_after, min(backoff, self.config.max_wait_s)))
                continue
            self.cache.put(key, {"failed_attempts": [asdict(e) for e in failed], **asdict(r),
                                 "model": request.model})
            done = CallEvent(phase, request.model, r.tokens_in, r.tokens_out, r.latency_s)
            return CallResult(r.text, (*failed, done))
        raise ValueError("max_attempts must be at least 1")

    def generate(self, prompt: str, k: int, on_done=None) -> list[tuple[str, CallResult]]:
        """k candidates in parallel, returned in sample order as (model, result).

        Every call is allowed to finish (and be cached) before an error is raised.
        `on_done(request, result)`, if given, runs in the worker thread as each call
        finishes (the dashboard uses it to show samples arriving).
        """
        pool, cfg = self.config.voting_pool, self.config
        requests = [
            LLMRequest(pool[i % len(pool)], prompt,
                       cfg.first_temperature if i < len(pool) else cfg.resample_temperature,
                       cfg.max_tokens, sample_index=i)
            for i in range(k)
        ]
        with ThreadPoolExecutor(max_workers=k) as executor:
            futures = [executor.submit(self._sample, r, on_done) for r in requests]
        return [(r.model, f.result()) for r, f in zip(requests, futures)]

    def _sample(self, request: LLMRequest, on_done) -> CallResult:
        result = self.call(request, "generation")
        if on_done:
            on_done(request, result)
        return result
