"""Deferred minors from the final review of phases 3 and 4."""
import inspect
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from migrator import randomness, run
from migrator.run import run_octave, run_python
from migrator.verify import prepare_reference, verify_python

ROOT = Path(__file__).resolve().parent.parent


# 8: compressed -v7 output let a tiny script make the server load gigabytes.
@pytest.mark.octave
def test_octave_output_is_capped_by_the_file_size_limit():
    res = run_octave("A = zeros(3000);")          # 72 MB of doubles, a few KB compressed
    assert not res.ok and "50 MB" in res.error
    assert run_octave("A = zeros(300);").ok       # 720 KB: fine


# 9: synchronous SSE generators held a thread-pool thread per open stream.
def test_event_stream_is_asynchronous():
    from app.runs import RunManager
    from app.server import create_app
    from tests.test_runs import FakeMigrate
    m = RunManager(migrate_fn=FakeMigrate(), client_factory=lambda: object())
    app = create_app(manager=m)
    run_id = TestClient(app).post("/api/runs", json={"source": "x = 1;", "mode": "agent"}).json()["run_id"]
    route = next(r for r in app.routes if getattr(r, "path", "") == "/api/runs/{run_id}/events")
    assert inspect.iscoroutinefunction(route.endpoint)


# 10: randomness edge cases.
@pytest.mark.octave
@pytest.mark.parametrize("matlab, python", [
    ("a = rand(-1, 3);\nb = rand(1, 2);", "from mmrand import rand\na = rand(-1, 3)\nb = rand(1, 2)\n"),
    ("a = randi(5, -2, 2);\nb = rand(1, 2);", "from mmrand import rand, randi\na = randi(5, -2, 2)\nb = rand(1, 2)\n"),
    ("s = rng;\nx = rand(1, 2);", "from mmrand import rand, rng\ns = rng()\nx = rand(1, 2)\n"),
    ("a = rand(1, 2);\nclear functions;\nb = rand(1, 2);", "from mmrand import rand\na = rand(1, 2)\nb = rand(1, 2)\n"),
])
def test_random_edge_cases_match(matlab, python):
    v = verify_python(prepare_reference(matlab), python)
    assert v.verified, v.summary(matlab)


def test_randi_returns_integers_usable_as_indices():
    res = run_python("from mmrand import randi\nk = randi(3)\nv = [10, 20, 30][k - 1]\nc = randi(9, 2, 2)\n")
    assert res.ok, res.traceback
    assert np.asarray(res.variables["c"]).dtype.kind == "i"


def test_stream_covers_a_million_values():
    assert randomness.STREAM_LENGTH >= 1_000_000


# 11: non-ASCII digits in Last-Event-ID raised a 500.
def test_unicode_digit_last_event_id_is_ignored():
    from app.runs import RunManager
    from app.server import create_app
    from tests.test_runs import FakeMigrate
    client = TestClient(create_app(manager=RunManager(migrate_fn=FakeMigrate(), client_factory=lambda: object())))
    run_id = client.post("/api/runs", json={"source": "x = 1;", "mode": "agent"}).json()["run_id"]
    with client.stream("GET", f"/api/runs/{run_id}/events", headers={"Last-Event-ID": b"\xb2"}) as resp:
        assert resp.status_code == 200


# 12: config drift.
def test_python_memory_limit_matches_spec():
    assert run._MEM_LIMIT_PYTHON == 512 << 20


def test_dockerignore_covers_env_variants_and_local_tooling():
    lines = (ROOT / ".dockerignore").read_text().split()
    assert ".env*" in lines and "!.env.example" in lines and ".claude" in lines
