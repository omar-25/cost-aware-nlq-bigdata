"""In-memory doubles. Nothing here touches the network."""
import threading
import time
from dataclasses import replace

from src.orchestration.interfaces import ExecResult, LLMResponse


class DictCache(dict):
    def put(self, key, value):
        self[key] = value


class ScriptedClient:
    """`script(request)` returns text, or an exception instance to raise."""

    def __init__(self, script, delay=0.0):
        self.script, self.delay, self.requests = script, delay, []
        self.active = self.peak = 0
        self.lock = threading.Lock()

    def complete(self, request, timeout_s):
        with self.lock:
            self.requests.append(request)
            self.active += 1
            self.peak = max(self.peak, self.active)
        try:
            time.sleep(self.delay)
            out = self.script(request)
        finally:
            with self.lock:
                self.active -= 1
        if isinstance(out, Exception):
            raise out
        return LLMResponse(out, 100, 10, 0.5)


class TableExecutor:
    """Maps SQL text to rows; an unknown query fails like a bad one would."""

    def __init__(self, rows, gold):
        self.rows, self.gold_rows = rows, gold

    def execute(self, db_id, sql):
        return ExecResult(True, self.rows[sql]) if sql in self.rows else ExecResult(False, error="bad SQL")

    def gold(self, question):
        return ExecResult(True, self.gold_rows)


def unthrottled(config):
    """Tests use a fake sleep, which would spin in the real-time throttle."""
    models = {n: replace(m, rpm=10**6, tpm=10**9) for n, m in config.models.items()}
    return replace(config, models=models)
