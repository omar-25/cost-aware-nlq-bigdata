"""Votes on candidate result sets. Pure code: no LLM, no I/O, deterministic."""
from dataclasses import dataclass

from .interfaces import ExecResult


@dataclass(frozen=True)
class Candidate:
    index: int  # sample order
    model: str
    family: str
    sql: str
    result: ExecResult


@dataclass(frozen=True)
class Vote:
    winner: Candidate | None  # None when every candidate failed
    votes: int  # candidates agreeing with the winner, itself included
    n_candidates: int
    n_valid: int
    n_groups: int  # distinct result sets

    @property
    def clear_majority(self) -> bool:
        """More than half of all sampled candidates, so failures count against it."""
        return 2 * self.votes > self.n_candidates


def result_key(result: ExecResult) -> frozenset:
    """Set of rows: the same equality BIRD uses to score execution accuracy."""
    return frozenset(result.rows)


def aggregate(candidates: list[Candidate]) -> Vote:
    """Drop failures, group by result set, return the largest group.

    Ties, in order: a non-empty result, more model families in agreement, then
    the lowest sample index.
    """
    valid = sorted((c for c in candidates if c.result.ok), key=lambda c: c.index)
    groups: dict[frozenset, list[Candidate]] = {}
    for c in valid:
        groups.setdefault(result_key(c.result), []).append(c)
    if not groups:
        return Vote(None, 0, len(candidates), 0, 0)
    best = min(groups.items(), key=lambda kv: (
        -len(kv[1]), not kv[0], -len({c.family for c in kv[1]}), kv[1][0].index))[1]
    return Vote(best[0], len(best), len(candidates), len(valid), len(groups))
