"""The bridge to Member 2's pipeline core. No network: requests.post is replaced."""
import json
import sqlite3

import pytest
import requests

from src.orchestration import member2_adapter as m2
from src.orchestration.config import MODELS
from src.orchestration.interfaces import FatalError, LLMRequest, Question, RateLimitError, TransientError


@pytest.fixture
def executor(tmp_path):
    (tmp_path / "db").mkdir()
    with sqlite3.connect(tmp_path / "db" / "db.sqlite") as c:
        c.execute("CREATE TABLE t (x INTEGER)")
        c.executemany("INSERT INTO t VALUES (?)", [(1,), (2,)])
    return m2.Member2Executor(tmp_path, timeout_s=0.3)


def test_execute_reads_and_refuses_writes(executor, tmp_path):
    assert executor.execute("db", "SELECT x FROM t").rows == ((1,), (2,))
    for sql in ["DELETE FROM t", f"ATTACH '{tmp_path}/evil.db' AS e", "SELECT nope FROM t", ""]:
        assert not executor.execute("db", sql).ok
    assert executor.execute("db", "SELECT count(*) FROM t").rows == ((2,),)
    assert not (tmp_path / "evil.db").exists()


def test_timeout_fails_the_query(executor):
    r = executor.execute("db", "WITH RECURSIVE r(n) AS (SELECT 1 UNION ALL SELECT n+1 FROM r) "
                               "SELECT count(*) FROM r")
    assert not r.ok and "timeout" in r.error


@pytest.mark.parametrize("pred,gold,expected", [
    ("SELECT x FROM t ORDER BY x DESC", "SELECT x FROM t", ("correct", True)),  # BIRD: row sets
    ("SELECT 1", "SELECT x FROM t", ("incorrect", False)),
    ("SELECT nope", "SELECT x FROM t", ("prediction_failed", False)),
    ("SELECT 1", "SELECT nope", ("reference_failed", False)),
    ("", "SELECT x FROM t", ("invalid_response", False)),
])
def test_score_matches_member2_statuses(executor, pred, gold, expected):
    assert executor.score(Question(1, "db", "q", "", "simple", gold), pred) == expected


@pytest.fixture(autouse=True)
def dummy_keys(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "dummy-groq")
    monkeypatch.setenv("GEMINI_API_KEY", "dummy-gemini")


def reply(monkeypatch, status, body, headers=None):
    r = requests.Response()
    r.status_code, r._content = status, json.dumps(body).encode()
    r.headers.update(headers or {})
    sent = {}
    monkeypatch.setattr(m2.requests, "post", lambda url, **kw: sent.update(url=url, **kw) or r)
    return sent


GROQ_OK = {"choices": [{"message": {"content": "```sql\nSELECT 1\n```"}, "finish_reason": "stop"}],
           "usage": {"prompt_tokens": 7, "completion_tokens": 3}, "model": "openai/gpt-oss-20b"}


def test_groq_request_is_member2s(monkeypatch):
    sent = reply(monkeypatch, 200, GROQ_OK)
    r = m2.Member2Client("groq", MODELS).complete(LLMRequest("openai/gpt-oss-20b", "p", 0.7, 99), 5)
    assert (r.tokens_in, r.tokens_out) == (7, 3) and "SELECT 1" in r.text
    assert sent["json"] == {"model": "openai/gpt-oss-20b", "messages": [{"role": "user", "content": "p"}],
                            "temperature": 0.7, "max_completion_tokens": 99}


def test_gemini_counts_thinking_tokens_and_keeps_json_replies(monkeypatch):
    sent = reply(monkeypatch, 200, {
        "candidates": [{"content": {"parts": [{"text": "hmm", "thought": True}, {"text": '{"a": 1}'}]},
                        "finishReason": "STOP"}],
        "usageMetadata": {"promptTokenCount": 50, "candidatesTokenCount": 5, "thoughtsTokenCount": 20}})
    r = m2.Member2Client("gemini", MODELS).complete(LLMRequest("gemini-3.1-flash-lite", "p", 0, 9), 5)
    assert (r.text, r.tokens_in, r.tokens_out) == ('{"a": 1}', 50, 25)
    assert "dummy-gemini" not in sent["url"]


def test_truncated_reply_is_an_empty_candidate_but_still_billed(monkeypatch):
    body = {**GROQ_OK, "choices": [{"message": {"content": "SELECT"}, "finish_reason": "length"}]}
    reply(monkeypatch, 200, body)
    r = m2.Member2Client("groq", MODELS).complete(LLMRequest("openai/gpt-oss-20b", "p", 0, 9), 5)
    assert (r.text, r.tokens_in, r.tokens_out) == ("", 7, 3)


@pytest.mark.parametrize("body,headers,delay,daily", [
    ({"error": "Limit on tokens per minute (TPM)"}, {"retry-after": "7"}, 7, False),
    ({"error": "Limit on tokens per day (TPD)"}, {"retry-after": "900"}, 900, True),
    ({"details": [{"quotaId": "RequestsPerDayPerProject"}, {"retryDelay": "31s"}]}, {}, 31, True),
    ({"details": [{"quotaId": "RequestsPerMinutePerProject"}, {"retryDelay": "31.5s"}]}, {}, 31.5, False),
])
def test_rate_limit_parsing(monkeypatch, body, headers, delay, daily):
    reply(monkeypatch, 429, body, headers)
    with pytest.raises(RateLimitError) as e:
        m2.Member2Client("groq", MODELS).complete(LLMRequest("openai/gpt-oss-20b", "p", 0, 9), 5)
    assert (e.value.retry_after, e.value.daily) == (delay, daily)


@pytest.mark.parametrize("status,error", [(503, TransientError), (401, FatalError), (404, FatalError)])
def test_status_codes(monkeypatch, status, error):
    reply(monkeypatch, status, {})
    with pytest.raises(error):
        m2.Member2Client("groq", MODELS).complete(LLMRequest("openai/gpt-oss-20b", "p", 0, 9), 5)


def test_missing_keys_stop_before_any_call(monkeypatch):
    monkeypatch.setattr(m2, "get_api_key", lambda provider: None)
    with pytest.raises(FatalError, match="GROQ_API_KEY, GEMINI_API_KEY"):
        m2.make_clients(MODELS)


def test_extra_keys_are_found_in_numeric_order(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY10", "k10")
    monkeypatch.setenv("GROQ_API_KEY2", "k2")
    monkeypatch.setenv("GROQ_API_KEY3", "dummy-groq")  # same as GROQ_API_KEY: kept once
    monkeypatch.setenv("GROQ_API_KEY_OLD", "ignored")
    assert m2.api_keys("groq") == ["dummy-groq", "k2", "k10"]


DAILY = {"error": {"message": "Rate limit reached ... on requests per day (RPD): Limit 100"}}


def keyed_replies(monkeypatch, by_key):
    """requests.post answers by the key in the Authorization header."""
    used = []

    def post(url, headers=None, **kw):
        key = headers["Authorization"].removeprefix("Bearer ")
        used.append(key)
        status, body = by_key[key]
        r = requests.Response()
        r.status_code, r._content = status, json.dumps(body).encode()
        return r
    monkeypatch.setattr(m2.requests, "post", post)
    return used


def test_daily_limit_moves_to_the_next_key_and_stays_there(monkeypatch):
    used = keyed_replies(monkeypatch, {"a": (429, DAILY), "b": (200, GROQ_OK)})
    client = m2.Member2Client("groq", MODELS, keys=["a", "b"])
    req = LLMRequest("openai/gpt-oss-20b", "p", 0.7, 99)
    assert "SELECT 1" in client.complete(req, 5).text
    assert "SELECT 1" in client.complete(req, 5).text
    assert used == ["a", "b", "b"]


def test_daily_limit_on_every_key_stops_the_run(monkeypatch):
    used = keyed_replies(monkeypatch, {"a": (429, DAILY), "b": (429, DAILY)})
    with pytest.raises(RateLimitError) as err:
        m2.Member2Client("groq", MODELS, keys=["a", "b"]).complete(
            LLMRequest("openai/gpt-oss-20b", "p", 0.7, 99), 5)
    assert err.value.daily and used == ["a", "b"]


def test_per_minute_limit_does_not_switch_keys(monkeypatch):
    used = keyed_replies(monkeypatch, {"a": (429, {"error": {"message": "per minute"}}), "b": (200, GROQ_OK)})
    client = m2.Member2Client("groq", MODELS, keys=["a", "b"])
    with pytest.raises(RateLimitError) as err:
        client.complete(LLMRequest("openai/gpt-oss-20b", "p", 0.7, 99), 5)
    assert not err.value.daily and used == ["a"] and client._current == 0
