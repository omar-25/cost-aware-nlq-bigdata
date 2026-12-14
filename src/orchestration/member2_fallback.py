"""STAND-INS for Member 2's modules: prompt, SQL parsing, clients, cache, executor.

Nothing from Member 2 was in the repository when conditions D and E were
written. These are deliberately minimal. When `src/pipeline/` lands, import
from there and delete this file; `interfaces.py` lists what must match. A-C and
D-E must use the SAME prompt builder and executor or they are not comparable.
"""
import hashlib
import json
import os
import re
import sqlite3
import time
from pathlib import Path

import requests

from .config import ModelSpec
from .interfaces import (ExecResult, FatalError, LLMRequest, LLMResponse, Question,
                         RateLimitError, TransientError)


# ---------- prompt ----------
def render_schema(schema: dict) -> str:
    lines = []
    for table, d in schema.items():
        cols = [f"  `{c['name']}` {c['type']}{' PRIMARY KEY' if c['primary_key'] else ''}"
                for c in d["columns"]]
        cols += [f"  FOREIGN KEY (`{f['from_column']}`) REFERENCES `{f['referenced_table']}`"
                 + (f" (`{f['to_column']}`)" if f["to_column"] else "")
                 for f in d["foreign_keys"]]
        lines.append(f"CREATE TABLE `{table}` (\n" + ",\n".join(cols) + "\n);")
    return "\n".join(lines)


def build_sql_prompt(q: Question, schema: dict) -> str:
    return f"""Write one SQLite query that answers the question.

Schema:
{render_schema(schema)}

Question: {q.question}
Evidence: {q.evidence or "none"}

Rules:
- Return only the columns the question asks for, in the order asked.
- Quote names that contain spaces or symbols with backticks.
- Reply with the SQL only, no explanation."""


def extract_sql(text: str) -> str:
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL)
    fenced = re.search(r"```(?:\w+)?\s*(.*?)```", text, re.DOTALL)
    text = fenced.group(1) if fenced else text
    # Prefer a statement at the start of a line: prose may contain the word "with".
    start = (re.search(r"^\s*(SELECT|WITH)\b", text, re.IGNORECASE | re.MULTILINE)
             or re.search(r"\bSELECT\b", text, re.IGNORECASE))
    return text[start.start():].strip().rstrip(";").strip() if start else ""


# ---------- model clients ----------
def _post(url: str, headers: dict, body: dict, timeout_s: float) -> tuple[dict, float]:
    started = time.monotonic()
    try:
        r = requests.post(url, headers=headers, json=body, timeout=(10, timeout_s))
    except requests.RequestException as err:
        raise TransientError(type(err).__name__) from err
    if r.status_code == 429:
        daily = re.search(r"per ?day|\((?:TPD|RPD)\)", r.text, re.IGNORECASE) is not None
        delay = r.headers.get("retry-after") or next(
            iter(re.findall(r'"retryDelay":\s*"([\d.]+)s"', r.text)), None)
        raise RateLimitError(r.text[:200], float(delay) if delay else None, daily)
    if r.status_code >= 500 or r.status_code == 408:
        raise TransientError(f"HTTP {r.status_code}")
    if r.status_code != 200:
        raise FatalError(f"HTTP {r.status_code}: {r.text[:400]}")
    try:
        return r.json(), time.monotonic() - started
    except ValueError as err:
        raise TransientError("response was not JSON") from err


class GroqClient:
    def __init__(self, api_key: str, models: dict[str, ModelSpec]):
        self.key, self.models = api_key, models

    def complete(self, request: LLMRequest, timeout_s: float) -> LLMResponse:
        data, latency = _post(
            "https://api.groq.com/openai/v1/chat/completions",
            {"Authorization": f"Bearer {self.key}"},
            {"model": request.model, "messages": [{"role": "user", "content": request.prompt}],
             "temperature": request.temperature, "max_completion_tokens": request.max_tokens,
             "reasoning_effort": self.models[request.model].reasoning}, timeout_s)
        usage = data["usage"]  # completion_tokens already includes reasoning
        return LLMResponse(data["choices"][0]["message"].get("content") or "",
                           usage["prompt_tokens"], usage["completion_tokens"], round(latency, 4))


class GeminiClient:
    def __init__(self, api_key: str, models: dict[str, ModelSpec]):
        self.key, self.models = api_key, models

    def complete(self, request: LLMRequest, timeout_s: float) -> LLMResponse:
        # Gemini 3.6+ ignores temperature and returns a deprecation warning for it.
        data, latency = _post(
            f"https://generativelanguage.googleapis.com/v1beta/models/{request.model}:generateContent",
            {"x-goog-api-key": self.key},
            {"contents": [{"role": "user", "parts": [{"text": request.prompt}]}],
             "generationConfig": {
                 "temperature": request.temperature, "maxOutputTokens": request.max_tokens,
                 "thinkingConfig": {"thinkingLevel": self.models[request.model].reasoning}}},
            timeout_s)
        parts = (data.get("candidates") or [{}])[0].get("content", {}).get("parts", [])
        usage = data.get("usageMetadata", {})
        return LLMResponse("".join(p.get("text", "") for p in parts if not p.get("thought")),
                           usage.get("promptTokenCount", 0),
                           usage.get("candidatesTokenCount", 0) + usage.get("thoughtsTokenCount", 0),
                           round(latency, 4))


def make_clients(models: dict[str, ModelSpec]) -> dict:
    keys = {"groq": "GROQ_API_KEY", "gemini": "GEMINI_API_KEY"}
    missing = [v for v in keys.values() if not os.environ.get(v)]
    if missing:
        raise FatalError(f"missing API keys: {', '.join(missing)} (put them in .env)")
    return {"groq": GroqClient(os.environ["GROQ_API_KEY"], models),
            "gemini": GeminiClient(os.environ["GEMINI_API_KEY"], models)}


# ---------- cache ----------
class FileCache:
    """One JSON file per key, written atomically."""

    def __init__(self, root: Path):
        self.root = Path(root)

    def _path(self, key: str) -> Path:
        return self.root / key[:2] / f"{key}.json"

    def get(self, key: str) -> dict | None:
        try:
            return json.loads(self._path(key).read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None

    def put(self, key: str, value: dict) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
        tmp.replace(path)


# ---------- SQL ----------
_ALLOWED = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION,
            sqlite3.SQLITE_RECURSIVE}


class SQLiteExecutor:
    """Read-only execution of untrusted model SQL, with a timeout and a row cap."""

    GOLD_TIMEOUT_S = 900  # gold for question 701 needs over five minutes

    def __init__(self, databases_dir: Path, gold_cache: FileCache, timeout_s: float = 30.0,
                 max_rows: int = 200_000):
        self.dir, self.gold_cache = Path(databases_dir), gold_cache
        self.timeout_s, self.max_rows = timeout_s, max_rows

    def execute(self, db_id: str, sql: str) -> ExecResult:
        return self._execute(db_id, sql, self.timeout_s)

    def _execute(self, db_id: str, sql: str, timeout_s: float) -> ExecResult:
        if not sql:
            return ExecResult(False, error="no SQL in response")
        path = (self.dir / db_id / f"{db_id}.sqlite").resolve()
        started = time.monotonic()
        conn = sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)
        try:
            conn.text_factory = lambda b: b.decode("utf-8", "replace")
            # mode=ro alone still lets ATTACH create new files.
            conn.set_authorizer(lambda action, *_: sqlite3.SQLITE_OK if action in _ALLOWED
                                else sqlite3.SQLITE_DENY)
            conn.set_progress_handler(lambda: time.monotonic() - started > timeout_s, 10_000)
            rows = conn.execute(sql).fetchmany(self.max_rows + 1)
            if len(rows) > self.max_rows:
                raise sqlite3.Error(f"more than {self.max_rows} rows")
        except (sqlite3.Error, sqlite3.Warning, ValueError) as err:
            return ExecResult(False, error=str(err)[:300],
                              latency_s=round(time.monotonic() - started, 4))
        finally:
            conn.close()
        return ExecResult(True, tuple(rows), latency_s=round(time.monotonic() - started, 4))

    def gold(self, question: Question) -> ExecResult:
        key = hashlib.sha256(f"{question.db_id}\n{question.gold_sql}".encode()).hexdigest()
        hit = self.gold_cache.get(key)
        if hit:
            return ExecResult(True, tuple(map(tuple, hit["rows"])))
        result = self._execute(question.db_id, question.gold_sql, self.GOLD_TIMEOUT_S)
        if not result.ok:
            raise FatalError(f"gold SQL for question {question.question_id}: {result.error}")
        self.gold_cache.put(key, {"rows": result.rows})
        return result
