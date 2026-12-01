"""Run manager for the web app: bounded workers, live event logs, validation, rate limiting.

Kept free of any web framework so it can be tested directly:

* **Bounded work.** At most ``max_concurrent`` migrations run at once (each one drives Octave,
  Python and the LLM); the rest wait in a queue of at most ``max_queue`` and are told their
  position. Nothing a visitor does can start unbounded work (spec §4).
* **Event log + replay.** Every pipeline event is appended to the run's log with a sequence
  number. A browser streams from any position: it can connect late or reconnect after a network
  drop and still see the whole run. The run itself never depends on a browser being connected.
* **Validation before cost.** Size limits and the static pre-check (forbidden calls) run before
  anything is queued, so a rejected script never reaches Octave or the LLM.
* **Rate limit per client** (10 runs per hour by default, spec §7.7), sliding window.
"""
from __future__ import annotations

import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from typing import Callable, Iterator, Literal

from migrator.precheck import static_check

MAX_CHARS = 20_000
MODES = ("final", "checkpoint", "agent")


class InputError(ValueError):
    """A problem with the submission, shown to the user as is."""


class RateLimited(Exception):
    def __init__(self, retry_after: int):
        super().__init__(f"rate limit reached; retry in {retry_after} s")
        self.retry_after = retry_after


@dataclass
class Run:
    id: str
    source: str
    mode: str
    created: float
    status: Literal["queued", "running", "done", "error"] = "queued"
    events: list[dict] = field(default_factory=list)


def validate_source(source: str) -> str:
    if not isinstance(source, str) or not source.strip():
        raise InputError("The MATLAB source is empty.")
    if len(source) > MAX_CHARS:
        raise InputError(f"The MATLAB source is too long ({len(source)} characters, max {MAX_CHARS}).")
    if "\x00" in source or any(ord(c) < 32 and c not in "\t\r\n\f" for c in source):
        raise InputError("The file looks binary; paste a MATLAB .m script as text.")
    source = source.replace("\r\n", "\n").replace("\r", "\n")
    check = static_check(source)
    if not check.ok:
        raise InputError(check.reason or "The script was rejected by the pre-check.")
    return source


class RunManager:
    def __init__(self, migrate_fn: Callable | None = None, client_factory: Callable | None = None,
                 max_concurrent: int = 2, max_queue: int = 20, per_hour: int = 10, ttl: float = 3600,
                 clock: Callable[[], float] = time.time, repair_model: str | None = None,
                 global_per_hour: int = 100):
        if migrate_fn is None:
            from migrator.pipeline import migrate as migrate_fn
        if client_factory is None:
            from migrator.llm import MistralClient as client_factory
        self._migrate = migrate_fn
        self._client_factory = client_factory
        self._repair_model = repair_model
        self._max_queue, self._per_hour, self._ttl, self._clock = max_queue, per_hour, ttl, clock
        self._global_per_hour = global_per_hour   # caps API spending whoever asks (review finding)
        self._runs: dict[str, Run] = {}
        self._pending: deque[Run] = deque()
        self._submissions: dict[str, deque[float]] = {}
        self._cond = threading.Condition()
        for i in range(max_concurrent):
            threading.Thread(target=self._worker, name=f"migrate-worker-{i}", daemon=True).start()

    # ------------------------------------------------------------------ public API
    def submit(self, source: str, mode: str, client_key: str) -> Run:
        if mode not in MODES:
            raise InputError(f"Unknown mode {mode!r}; choose one of {', '.join(MODES)}.")
        source = validate_source(source)
        now = self._clock()
        with self._cond:
            self._cleanup(now)
            # Entries are created only for accepted runs, so rejected requests cost no memory.
            stamps = self._recent(client_key, now)
            if len(stamps) >= self._per_hour:
                raise RateLimited(int(stamps[0] + 3600 - now) + 1)
            everyone = self._recent("*", now)
            if len(everyone) >= self._global_per_hour:
                raise RateLimited(int(everyone[0] + 3600 - now) + 1)
            if len(self._pending) >= self._max_queue:
                raise InputError("The server is busy; please try again in a few minutes.")
            self._submissions[client_key] = stamps + deque([now])
            self._submissions["*"] = everyone + deque([now])
            run = Run(uuid.uuid4().hex[:12], source, mode, now)
            self._runs[run.id] = run
            self._pending.append(run)
            self._announce_positions()
            self._cond.notify_all()
            return run

    def _recent(self, key: str, now: float) -> deque:
        stamps = self._submissions.get(key, deque())
        while stamps and stamps[0] <= now - 3600:
            stamps.popleft()
        if not stamps:
            self._submissions.pop(key, None)
        return stamps

    def get(self, run_id: str) -> Run | None:
        with self._cond:
            return self._runs.get(run_id)

    def stream(self, run_id: str, start: int = 0, timeout: float = 15.0) -> Iterator[dict | None]:
        """Yield events from ``start``; ``None`` is a keep-alive tick. Ends after the run finishes."""
        i = max(0, start)
        while True:
            with self._cond:
                run = self._runs.get(run_id)
                if run is None:
                    return
                if i >= len(run.events) and run.status not in ("done", "error"):
                    self._cond.wait(timeout)
                batch = run.events[i:]
                finished = run.status in ("done", "error")
            if batch:
                for e in batch:
                    yield e
                i += len(batch)
            elif finished:
                return
            else:
                yield None

    def snapshot(self, run_id: str, start: int) -> tuple[list[dict], bool] | None:
        """Events from ``start`` and whether the run has finished; None for an unknown run.
        Never blocks (used by the asynchronous event stream)."""
        with self._cond:
            run = self._runs.get(run_id)
            if run is None:
                return None
            return list(run.events[max(0, start):]), run.status in ("done", "error")

    # ------------------------------------------------------------------ internals
    def _emit(self, run: Run, event: dict) -> None:
        with self._cond:
            run.events.append({**event, "seq": len(run.events)})
            self._cond.notify_all()

    def _announce_positions(self) -> None:   # caller holds the lock
        for pos, run in enumerate(self._pending, 1):
            run.events.append({"stage": "queued", "round": 0, "position": pos, "seq": len(run.events)})

    def _cleanup(self, now: float) -> None:  # caller holds the lock
        for rid in [r.id for r in self._runs.values()
                    if r.status in ("done", "error") and r.created < now - self._ttl]:
            del self._runs[rid]

    def _worker(self) -> None:
        while True:
            with self._cond:
                while not self._pending:
                    self._cond.wait()
                run = self._pending.popleft()
                run.status = "running"
                self._announce_positions()
                self._cond.notify_all()
            try:
                kwargs = {"feedback": run.mode}
                if self._repair_model:
                    kwargs["repair_model"] = self._repair_model
                self._migrate(run.source, self._client_factory(), on_event=lambda e: self._emit(run, e), **kwargs)
                status = "done"
            except Exception as e:  # keep the worker alive; show the failure in the run
                self._emit(run, {"stage": "error", "round": 0,
                                 "message": f"Internal error while migrating: {type(e).__name__}: {e}"})
                status = "error"
            with self._cond:
                run.status = status
                self._cond.notify_all()
