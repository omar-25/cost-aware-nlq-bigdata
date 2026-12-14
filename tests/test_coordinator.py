import json

import pytest

from src.orchestration.config import Config
from src.orchestration.coordinator import CallExhausted, Coordinator, StopRun, Throttle
from src.orchestration.interfaces import FatalError, LLMRequest, RateLimitError, TransientError
from tests.fakes import DictCache, ScriptedClient, unthrottled

REQ = LLMRequest("openai/gpt-oss-20b", "hi", 0.0, 10)


def make(script, cache=None, **kw):
    client, sleeps = ScriptedClient(script, kw.pop("delay", 0)), []
    cache = DictCache() if cache is None else cache
    c = Coordinator(unthrottled(Config(**kw)), {"groq": client, "gemini": client}, cache, sleep=sleeps.append)
    return c, client, sleeps


def flaky(*errors):
    left = list(errors)
    return lambda r: left.pop(0) if left else "ok"


def test_failed_attempts_are_logged_as_retries_and_retry_after_is_respected():
    c, _, sleeps = make(flaky(RateLimitError("slow down", 20), TransientError("timeout")))
    r = c.call(REQ, "generation")
    assert [e.phase for e in r.events] == ["retries", "retries", "generation"]
    assert r.text == "ok" and sleeps[0] == 20 and 4 <= sleeps[1] <= 5


def test_cached_call_replays_the_same_accounting_without_a_request():
    cache = DictCache()
    first = make(flaky(TransientError("x")), cache)[0].call(REQ, "generation")
    c, client, _ = make(lambda r: pytest.fail("network used"), cache)
    assert c.call(REQ, "generation") == first and client.requests == []


def test_exhausted_retries_raise_and_stay_counted_on_the_next_run():
    cache = DictCache()
    with pytest.raises(CallExhausted):
        make(lambda r: TransientError("down"), cache, max_attempts=2)[0].call(REQ, "generation")
    r = make(lambda r: "ok", cache)[0].call(REQ, "generation")
    assert [e.phase for e in r.events] == ["retries", "retries", "generation"]


@pytest.mark.parametrize("err", [RateLimitError("tpd", 5, daily=True), RateLimitError("long", 3600)])
def test_daily_limit_stops_the_run_without_waiting(err):
    c, client, sleeps = make(lambda r: err)
    with pytest.raises(StopRun):
        c.call(REQ, "generation")
    assert len(client.requests) == 1 and sleeps == []


def test_fatal_error_is_not_retried():
    c, client, _ = make(lambda r: FatalError("bad key"))
    with pytest.raises(FatalError):
        c.call(REQ, "generation")
    assert len(client.requests) == 1


def test_generate_runs_in_parallel_mixes_families_and_keeps_order():
    c, client, _ = make(lambda r: f"{r.model}#{r.sample_index}", delay=0.1)
    out = c.generate("p", 5)
    assert client.peak == 5
    assert [r.text for _, r in out] == [f"{m}#{i}" for i, (m, _) in enumerate(out)]
    assert len({m for m, _ in out[:2]}) == 2
    assert [q.temperature for q in sorted(client.requests, key=lambda q: q.sample_index)] \
        == [0.0, 0.0, 0.7, 0.7, 0.7]


def test_one_failing_sample_does_not_lose_the_others():
    cache = DictCache()
    c, _, _ = make(lambda r: TransientError("x") if r.sample_index == 1 else "ok", cache, max_attempts=1)
    with pytest.raises(CallExhausted):
        c.generate("p", 3)
    assert sum("text" in v for v in cache.values()) == 2


def test_throttle_waits_for_the_window():
    now = [0.0]
    t = Throttle(2, 1000, clock=lambda: now[0], sleep=lambda s: now.__setitem__(0, now[0] + s))
    t.acquire(10), t.acquire(10)
    assert now[0] == 0
    t.acquire(10)
    assert now[0] == 60
    t.acquire(5000)  # larger than the limit: admitted alone instead of hanging
    assert now[0] == 120


def test_cache_entries_are_json_serialisable():
    cache = DictCache()
    make(flaky(TransientError("x")), cache)[0].call(REQ, "generation")
    assert json.loads(json.dumps(cache)) == cache
