"""Decides whether a question goes to the strong model, and says why."""
from .aggregator import Vote


def escalation_reason(vote: Vote) -> str | None:
    """None means the cheap answer is accepted."""
    if vote.winner is None:
        return f"all_failed: 0 of {vote.n_candidates} candidates executed"
    if vote.clear_majority:
        return None
    if vote.n_groups == 1:
        return (f"unconfirmed: {vote.votes} of {vote.n_candidates} candidates executed, "
                "too few for a majority")
    return (f"disagreement: best result set has {vote.votes} of {vote.n_candidates} votes, "
            f"{vote.n_groups} distinct results")
