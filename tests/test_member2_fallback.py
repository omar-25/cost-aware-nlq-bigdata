import json
import sqlite3

import pytest
import requests

from src.orchestration import member2_fallback as m2
from src.orchestration.config import MODELS
from src.orchestration.interfaces import FatalError, LLMRequest, Question, RateLimitError, TransientError


@pytest.fixture
def executor(tmp_path):
    (tmp_path / "db").mkdir()
    with sqlite3.connect(tmp_path / "db" / "db.sqlite") as c:
        c.execute("CREATE TABLE t (x INTEGER)")
        c.executemany("INSERT INTO t VALUES (?)", [(1,), (2,)])
    return m2.SQLiteExecutor(tmp_path, m2.FileCache(tmp_path / "cache"), timeout_s=0.3, max_rows=100)


def test_select_and_cte(executor):
    assert executor.execute("db", "SELECT x FROM t").rows == ((1,), (2,))
    assert executor.execute("db", "WITH a AS (SELECT max(x) m FROM t) SELECT m FROM a").rows == ((2,),)


@pytest.mark.parametrize("sql", ["DELETE FROM t", "DROP TABLE t", "INSERT INTO t VALUES (3)",
                                 "ATTACH '{}/evil.db' AS e", "SELECT nope FROM t", ""])
def test_writes_and_bad_sql_fail(executor, tmp_path, sql):
    assert not executor.execute("db", sql.format(tmp_path)).ok
    assert executor.execute("db", "SELECT count(*) FROM t").rows == ((2,),)
    assert not (tmp_path / "evil.db").exists()


def test_timeout_and_row_cap(executor):
    endless = "WITH RECURSIVE r(n) AS (SELECT 1 UNION ALL SELECT n+1 FROM r) SELECT {} FROM r"
    assert "interrupted" in executor.execute("db", endless.format("count(*)")).error
    assert "rows" in executor.execute("db", endless.format("n")).error


def test_gold_is_cached_and_round_trips(executor):
    q = Question(1, "db", "q", "", "simple", "SELECT x, x * 0.1, 'é', NULL FROM t")
    assert executor.gold(q) .rows == executor.gold(q).rows == ((1, 0.1, "é", None), (2, 0.2, "é", None))


@pytest.mark.parametrize("text,sql", [
    ("```sql\nSELECT 1;\n```", "SELECT 1"),
    ("<think>SELECT 9</think>SELECT 1", "SELECT 1"),
    ("Here is a query with a filter:\nselect 1", "select 1"),
    ("WITH a AS (SELECT 1) SELECT * FROM a", "WITH a AS (SELECT 1) SELECT * FROM a"),
    ("I cannot answer", ""),
])
def test_extract_sql(text, sql):
    assert m2.extract_sql(text) == sql


def reply(monkeypatch, status, body, headers=None):
    r = requests.Response()
    r.status_code, r._content = status, json.dumps(body).encode()
    r.headers.update(headers or {})
    sent = {}
    monkeypatch.setattr(m2.requests, "post", lambda url, **kw: sent.update(url=url, **kw) or r)
    return sent


def test_gemini_counts_thinking_tokens_and_hides_the_key_from_the_url(monkeypatch):
    sent = reply(monkeypatch, 200, {
        "candidates": [{"content": {"parts": [{"text": "hmm", "thought": True}, {"text": "SELECT 1"}]}}],
        "usageMetadata": {"promptTokenCount": 50, "candidatesTokenCount": 5, "thoughtsTokenCount": 20}})
    r = m2.GeminiClient("KEY", MODELS).complete(LLMRequest("gemini-3.8-flash", "p", 0, 9), 5)
    assert (r.text, r.tokens_in, r.tokens_out) == ("SELECT 1", 50, 25) and "KEY" not in sent["url"]


def test_groq_response(monkeypatch):
    reply(monkeypatch, 200, {"choices": [{"message": {"content": "SELECT 1"}}],
                             "usage": {"prompt_tokens": 7, "completion_tokens": 3}})
    r = m2.GroqClient("KEY", MODELS).complete(LLMRequest("openai/gpt-oss-20b", "p", 0, 9), 5)
    assert (r.text, r.tokens_in, r.tokens_out) == ("SELECT 1", 7, 3)


@pytest.mark.parametrize("body,headers,delay,daily", [
    ({"error": "Limit on tokens per minute (TPM)"}, {"retry-after": "7"}, 7, False),
    ({"error": "Limit on tokens per day (TPD)"}, {"retry-after": "900"}, 900, True),
    ({"details": [{"quotaId": "RequestsPerDayPerProject"}, {"retryDelay": "31s"}]}, {}, 31, True),
    ({"details": [{"quotaId": "RequestsPerMinutePerProject"}, {"retryDelay": "31.5s"}]}, {}, 31.5, False),
])
def test_rate_limit_parsing(monkeypatch, body, headers, delay, daily):
    reply(monkeypatch, 429, body, headers)
    with pytest.raises(RateLimitError) as e:
        m2._post("u", {}, {}, 5)
    assert (e.value.retry_after, e.value.daily) == (delay, daily)


@pytest.mark.parametrize("status,error", [(503, TransientError), (401, FatalError), (404, FatalError)])
def test_status_codes(monkeypatch, status, error):
    reply(monkeypatch, status, {})
    with pytest.raises(error):
        m2._post("u", {}, {}, 5)
