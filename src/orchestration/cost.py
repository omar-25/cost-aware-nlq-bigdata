"""Per-phase accounting. One CallEvent per HTTP request, successful or not."""
from dataclasses import asdict, dataclass

PHASES = ("linking", "generation", "retries", "escalation")


@dataclass(frozen=True)
class CallEvent:
    phase: str
    model: str
    tokens_in: int = 0
    tokens_out: int = 0
    latency_s: float = 0.0
    error: str = ""  # set on failed attempts; their token usage is unknown, logged as 0


def call_cost(event: CallEvent, models: dict) -> float:
    spec = models[event.model]
    return (event.tokens_in * spec.usd_in + event.tokens_out * spec.usd_out) / 1e6


def summarise(events: list[CallEvent], models: dict) -> dict:
    """Record fields for a question: tokens, cost, calls and latency per phase."""
    tokens = {p: {"in": 0, "out": 0} for p in PHASES}
    cost = dict.fromkeys(PHASES, 0.0)
    calls = dict.fromkeys(PHASES, 0)
    latency = dict.fromkeys(PHASES, 0.0)
    for e in events:
        tokens[e.phase]["in"] += e.tokens_in
        tokens[e.phase]["out"] += e.tokens_out
        cost[e.phase] += call_cost(e, models)
        calls[e.phase] += 1
        latency[e.phase] += e.latency_s
    return {
        "tokens": tokens,
        "cost": {p: round(c, 10) for p, c in cost.items()},
        "calls": sum(calls.values()),
        "calls_by_phase": calls,
        # Summed API time. Parallel calls overlap, so this exceeds latency_s.
        "api_time_by_phase": {p: round(s, 4) for p, s in latency.items()},
        "models": sorted({e.model for e in events}),
        "call_log": [asdict(e) for e in events],
    }
