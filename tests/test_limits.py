"""Resource limits and edge cases: output size, asynchronous event stream, random-number edge
cases, Last-Event-ID parsing, memory limit and Docker ignore rules."""
import inspect
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from migrator import randomness, run
from migrator.run import run_octave, run_python
from migrator.verify import prepare_reference, verify_python

ROOT = Path(__file__).resolve().parent.parent


# Compressed -v7 output: a few KB of zeros must not make the server load gigabytes.
@pytest.mark.octave
def test_octave_output_is_capped_by_the_file_size_limit():
    res = run_octave("A = zeros(3000);")          # 72 MB of doubles, a few KB compressed
    assert not res.ok and "50 MB" in res.error
    assert run_octave("A = zeros(300);").ok       # 720 KB: fine


# An open event stream must not hold a server thread.
def test_event_stream_is_asynchronous():
    from app.runs import RunManager
    from app.server import create_app
    from tests.test_runs import FakeMigrate
    m = RunManager(migrate_fn=FakeMigrate(), client_factory=lambda: object())
    app = create_app(manager=m)
    run_id = TestClient(app).post("/api/runs", json={"source": "x = 1;", "mode": "agent"}).json()["run_id"]
    route = next(r for r in app.routes if getattr(r, "path", "") == "/api/runs/{run_id}/events")
    assert inspect.iscoroutinefunction(route.endpoint)


# Random-number edge cases.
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


# Non-ASCII digits in Last-Event-ID must not cause a server error.
def test_unicode_digit_last_event_id_is_ignored():
    from app.runs import RunManager
    from app.server import create_app
    from tests.test_runs import FakeMigrate
    client = TestClient(create_app(manager=RunManager(migrate_fn=FakeMigrate(), client_factory=lambda: object())))
    run_id = client.post("/api/runs", json={"source": "x = 1;", "mode": "agent"}).json()["run_id"]
    with client.stream("GET", f"/api/runs/{run_id}/events", headers={"Last-Event-ID": b"\xb2"}) as resp:
        assert resp.status_code == 200


# Limits and ignore rules match the spec.
def test_python_memory_limit_matches_spec():
    assert run._MEM_LIMIT_PYTHON == 512 << 20


def test_dockerignore_covers_env_variants_and_local_tooling():
    lines = (ROOT / ".dockerignore").read_text().split()
    assert ".env*" in lines and "!.env.example" in lines and ".claude" in lines
