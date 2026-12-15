"""Atomic JSON storage and content-addressed LLM response caching."""

from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any


def atomic_write_text(path: Path, text: str) -> None:
    """Replace a UTF-8 file after its complete new contents are written."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
    try:
        with temporary.open("wb") as stream:
            stream.write(text.encode("utf-8"))
            stream.flush()
            os.fsync(stream.fileno())
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def response_key(provider: str, model: str, prompt: str, settings: dict[str, Any]) -> str:
    """Identify an API request without persisting the prompt or credentials."""
    prompt_hash = sha256(prompt.encode("utf-8")).hexdigest()
    identity = json.dumps([1, provider, model, prompt_hash, settings], sort_keys=True)
    return sha256(identity.encode("utf-8")).hexdigest()


class ResponseCache:
    """Store successful API responses in a caller-provided persistent directory."""

    def __init__(self, directory: str | Path):
        self.directory = Path(directory)

    def load(self, key: str) -> dict[str, Any] | None:
        try:
            record = json.loads((self.directory / f"{key}.json").read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None
        if not isinstance(record, dict) or record.get("status") != "success":
            raise ValueError(f"Invalid response cache entry: {key}")
        return record

    def store(self, key: str, record: dict[str, Any]) -> None:
        if record.get("status") != "success" or not record.get("sql"):
            raise ValueError("Only successful SQL responses may be cached")
        atomic_write_text(self.directory / f"{key}.json", json.dumps(record) + "\n")
