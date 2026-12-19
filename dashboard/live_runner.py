"""Runs one question through the pipeline in a background thread and paces its
events for the live view. No Streamlit code here, so it can be tested directly.

Saved answers replay in a few milliseconds, so without pacing the whole timeline
would appear at once. `Player` shows each step no earlier than it happened in the
original run: a call that took 2.1 s appears 2.1 s after its phase started.
"""
import queue
import threading
import time
from dataclasses import dataclass, field

from src.orchestration.coordinator import CallExhausted, StopRun
from src.orchestration.interfaces import FatalError, Question

# Each "done" step and the step that started its timer.
TIMED = {"linking_done": "linking_start", "sample_done": "k", "escalation_done": "escalation_start"}
BEAT_S = 0.35  # pause before an untimed step, so each one is seen arriving


@dataclass
class Event:
    step: str
    data: dict
    arrived: float  # time.monotonic() when the pipeline sent it


class Run:
    """One pipeline run in a thread; events arrive on `self.events`."""

    def __init__(self, pipeline, question: Question, condition: str):
        self.events: "queue.Queue[Event]" = queue.Queue()
        self.record: dict | None = None
        self.error: str | None = None
        self.started = time.monotonic()
        self._thread = threading.Thread(target=self._work, args=(pipeline, question, condition),
                                        daemon=True)
        self._thread.start()

    def _emit(self, step: str, data: dict) -> None:
        self.events.put(Event(step, data, time.monotonic()))

    def _work(self, pipeline, question, condition) -> None:
        try:
            self.record = pipeline.run(question, condition, trace=self._emit)
            self._emit("finished", {"record": self.record})
        except StopRun as err:
            self._fail(f"A free-tier daily limit was reached: {err}")
        except CallExhausted as err:
            self._fail(f"The model did not answer after every retry: {err}")
        except FatalError as err:
            self._fail(str(err))
        except Exception as err:  # noqa: BLE001 - shown on the page instead of lost in a thread
            self._fail(f"{type(err).__name__}: {err}")

    def _fail(self, message: str) -> None:
        self.error = message
        self._emit("failed", {"message": message})


@dataclass
class Player:
    """Decides when each event may be shown. `speed` 1 = as recorded, 0 = instant."""

    speed: float = 1.0
    pending: list = field(default_factory=list)
    shown_at: dict = field(default_factory=dict)  # step -> time its last event was shown
    cursor: float = field(default_factory=time.monotonic)

    def add(self, event: Event) -> None:
        self.pending.append(event)

    def _due(self, e: Event) -> float:
        if e.step in TIMED and TIMED[e.step] in self.shown_at:
            due = self.shown_at[TIMED[e.step]] + e.data.get("latency_s", 0) * self.speed
        else:
            due = self.cursor + BEAT_S * self.speed
        return max(due, e.arrived)

    def ready(self, now: float) -> list[Event]:
        """Events to show now, in order. Parallel samples may overtake each other;
        nothing else may overtake an earlier event."""
        out = []
        while self.pending:
            head = self.pending[0]
            if head.step == "sample_done":
                run = []
                for e in self.pending:
                    if e.step != "sample_done":
                        break
                    run.append(e)
                due = [e for e in run if self._due(e) <= now]
                for e in sorted(due, key=self._due):
                    self._show(e, now, out)
                if len(due) < len(run):
                    break
                continue
            if self._due(head) > now:
                break
            self._show(head, now, out)
        return out

    def _show(self, e: Event, now: float, out: list) -> None:
        self.pending.remove(e)
        self.shown_at[e.step] = now
        self.cursor = now
        out.append(e)

    def next_due(self) -> float | None:
        return min((self._due(e) for e in self.pending), default=None)
