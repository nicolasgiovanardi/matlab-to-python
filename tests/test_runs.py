import threading
import time

import pytest

from app.runs import InputError, RateLimited, RunManager, validate_source


class FakeMigrate:
    """Emits a few events; can block until released, or raise."""

    def __init__(self, block: threading.Event | None = None, fail: bool = False):
        self.block, self.fail = block, fail
        self.running = 0
        self.max_running = 0
        self.lock = threading.Lock()

    def __call__(self, source, client, on_event=None, feedback="agent", **kw):
        with self.lock:
            self.running += 1
            self.max_running = max(self.max_running, self.running)
        try:
            on_event({"stage": "precheck", "round": 0})
            if self.block is not None:
                self.block.wait(5)
            if self.fail:
                raise RuntimeError("boom")
            on_event({"stage": "verdict", "round": 0, "verdict": "verified"})
        finally:
            with self.lock:
                self.running -= 1


def manager(fake, **kw):
    return RunManager(migrate_fn=fake, client_factory=lambda: object(), **kw)


def wait_done(m, run, timeout=5):
    end = time.time() + timeout
    while m.get(run.id).status not in ("done", "error") and time.time() < end:
        time.sleep(0.01)


@pytest.mark.parametrize("src,needle", [
    ("", "empty"),
    ("x = 1;\n" * 301, "300"),
    ("x" * 20001, "20000"),
    ("x = 1;\x00", "binary"),
    ("system('rm -rf /');", "system"),
])
def test_validation(src, needle):
    with pytest.raises(InputError, match=needle):
        validate_source(src)


def test_valid_source_passes():
    assert validate_source("x = 1;\r\ny = 2;") == "x = 1;\ny = 2;"


def test_run_streams_events_with_seq_and_finishes():
    m = manager(FakeMigrate())
    run = m.submit("x = 1;", "agent", "client")
    events = [e for e in m.stream(run.id) if e is not None]
    assert [e["stage"] for e in events][-2:] == ["precheck", "verdict"]
    assert [e["seq"] for e in events] == list(range(len(events)))
    assert m.get(run.id).status == "done"


def test_replay_after_completion():
    m = manager(FakeMigrate())
    run = m.submit("x = 1;", "agent", "c")
    wait_done(m, run)
    all_events = [e for e in m.stream(run.id) if e]
    tail = [e for e in m.stream(run.id, start=1) if e]
    assert tail == all_events[1:]


def test_rate_limit():
    m = manager(FakeMigrate(), per_hour=3)
    for _ in range(3):
        m.submit("x = 1;", "agent", "same")
    with pytest.raises(RateLimited) as e:
        m.submit("x = 1;", "agent", "same")
    assert e.value.retry_after > 0
    m.submit("x = 1;", "agent", "other")   # other clients unaffected


def test_rate_limit_window_slides():
    now = [1000.0]
    m = RunManager(migrate_fn=FakeMigrate(), client_factory=lambda: object(), per_hour=1, clock=lambda: now[0])
    m.submit("x = 1;", "agent", "c")
    now[0] += 3601
    m.submit("x = 1;", "agent", "c")


def test_concurrency_cap_and_queue_position():
    gate = threading.Event()
    fake = FakeMigrate(block=gate)
    m = manager(fake, max_concurrent=2)
    runs = [m.submit("x = 1;", "agent", f"c{i}") for i in range(3)]
    time.sleep(0.3)
    assert fake.max_running == 2
    queued = [e for e in m.get(runs[2].id).events if e["stage"] == "queued"]
    assert queued and queued[-1]["position"] == 1   # counts down as workers pick up runs
    gate.set()
    for r in runs:
        wait_done(m, r)
    assert fake.max_running == 2 and all(m.get(r.id).status == "done" for r in runs)


def test_queue_full():
    gate = threading.Event()
    m = manager(FakeMigrate(block=gate), max_concurrent=1, max_queue=1)
    m.submit("x = 1;", "agent", "a")
    time.sleep(0.1)
    m.submit("x = 1;", "agent", "b")
    with pytest.raises(InputError, match="busy"):
        m.submit("x = 1;", "agent", "c")
    gate.set()


def test_exception_becomes_error_event_and_worker_survives():
    m = manager(FakeMigrate(fail=True), max_concurrent=1)
    r1 = m.submit("x = 1;", "agent", "a")
    wait_done(m, r1)
    assert m.get(r1.id).status == "error" and m.get(r1.id).events[-1]["stage"] == "error"
    assert "internal error" in m.get(r1.id).events[-1]["message"].lower()
    m._migrate = FakeMigrate()
    r2 = m.submit("x = 1;", "agent", "b")
    wait_done(m, r2)
    assert m.get(r2.id).status == "done"


def test_bad_mode_rejected():
    with pytest.raises(InputError, match="mode"):
        manager(FakeMigrate()).submit("x = 1;", "nonsense", "c")


def test_ttl_cleanup():
    now = [1000.0]
    m = RunManager(migrate_fn=FakeMigrate(), client_factory=lambda: object(), ttl=60, clock=lambda: now[0])
    r = m.submit("x = 1;", "agent", "c")
    wait_done(m, r)
    now[0] += 61
    m.submit("x = 1;", "agent", "c2")   # submissions trigger cleanup
    assert m.get(r.id) is None


def test_stream_keepalive_while_waiting():
    gate = threading.Event()
    m = manager(FakeMigrate(block=gate))
    r = m.submit("x = 1;", "agent", "c")
    it = m.stream(r.id, timeout=0.05)
    got = [next(it) for _ in range(3)]
    assert None in got   # keep-alive ticks while the run is blocked
    gate.set()


def test_review_global_hourly_cap_on_live_runs():
    m = RunManager(migrate_fn=FakeMigrate(), client_factory=lambda: object(), per_hour=10, global_per_hour=2)
    m.submit("x = 1;", "agent", "a")
    m.submit("x = 1;", "agent", "b")
    with pytest.raises(RateLimited):
        m.submit("x = 1;", "agent", "c")


def test_review_rejected_submissions_leave_no_entries():
    m = RunManager(migrate_fn=FakeMigrate(), client_factory=lambda: object(), max_queue=0)
    for i in range(5):
        with pytest.raises(InputError):
            m.submit("x = 1;", "agent", f"client{i}")
    assert m._submissions == {}
