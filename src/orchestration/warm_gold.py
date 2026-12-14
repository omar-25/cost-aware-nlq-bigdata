"""Precompute gold result sets (no API calls).   python -m src.orchestration.warm_gold"""
import os
from pathlib import Path

from .member2_fallback import FileCache, SQLiteExecutor
from .run import ROOT, load_questions


def main() -> None:
    bird = Path(os.environ.get("BIRD_DIR", ROOT / "data" / "dev_20240627"))
    questions = load_questions(bird, ROOT / "subset_ids.json")
    executor = SQLiteExecutor(bird / "dev_databases", FileCache(ROOT / ".cache" / "gold"))
    for q in questions:
        executor.gold(q)
    print(len(questions), "gold results cached")


if __name__ == "__main__":
    main()
