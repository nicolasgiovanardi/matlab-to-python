import json

import pytest
from fastapi.testclient import TestClient

from app.runs import RunManager
from app.server import EXAMPLES, create_app
from tests.test_runs import FakeMigrate


@pytest.fixture
def client():
    m = RunManager(migrate_fn=FakeMigrate(), client_factory=lambda: object(), per_hour=3)
    return TestClient(create_app(manager=m))


def sse_events(resp):
    events, current = [], {}
    for line in resp.iter_lines():
        if line.startswith("id: "):
            current["id"] = int(line[4:])
        elif line.startswith("data: "):
            current["data"] = json.loads(line[6:])
        elif line.startswith("event: "):
            current["event"] = line[7:]
        elif line == "" and current:
            if current.get("event", "message") == "message":
                events.append(current)
            current = {}
    return events


def test_index_served(client):
    r = client.get("/")
    assert r.status_code == 200 and "text/html" in r.headers["content-type"]


def test_health_has_no_secrets(client, monkeypatch):
    monkeypatch.setenv("MISTRAL_API_KEY", "sk-secret-value")
    r = client.get("/api/health")
    assert r.json() == {"ok": True} and "secret" not in r.text


def test_examples(client):
    ex = client.get("/api/examples").json()
    assert len(ex) == len(EXAMPLES) >= 4
    assert all({"id", "title", "description", "source"} <= set(e) for e in ex)
    assert all(e["source"].strip() for e in ex)


def test_create_run_and_stream(client):
    r = client.post("/api/runs", json={"source": "x = 1;", "mode": "agent"})
    assert r.status_code == 200 and "mm_client" in r.cookies
    run_id = r.json()["run_id"]
    with client.stream("GET", f"/api/runs/{run_id}/events") as resp:
        assert resp.headers["content-type"].startswith("text/event-stream")
        events = sse_events(resp)
    stages = [e["data"]["stage"] for e in events]
    assert stages[-1] == "verdict" and [e["id"] for e in events] == list(range(len(events)))
    status = client.get(f"/api/runs/{run_id}").json()
    assert status["status"] == "done" and status["result"]["verdict"] == "verified"


def test_stream_resume_from_last_event_id(client):
    run_id = client.post("/api/runs", json={"source": "x = 1;", "mode": "agent"}).json()["run_id"]
    with client.stream("GET", f"/api/runs/{run_id}/events") as resp:
        full = sse_events(resp)
    with client.stream("GET", f"/api/runs/{run_id}/events", headers={"Last-Event-ID": "0"}) as resp:
        resumed = sse_events(resp)
    assert [e["id"] for e in resumed] == [e["id"] for e in full[1:]]


def test_bad_input_400(client):
    r = client.post("/api/runs", json={"source": "system('ls');", "mode": "agent"})
    assert r.status_code == 400 and "system" in r.json()["detail"]


def test_bad_body_422(client):
    assert client.post("/api/runs", json={"nope": 1}).status_code == 422


def test_rate_limit_429(client):
    for _ in range(3):
        assert client.post("/api/runs", json={"source": "x = 1;", "mode": "agent"}).status_code == 200
    r = client.post("/api/runs", json={"source": "x = 1;", "mode": "agent"})
    assert r.status_code == 429 and int(r.headers["Retry-After"]) > 0


def test_unknown_run_404(client):
    assert client.get("/api/runs/doesnotexist").status_code == 404
    assert client.get("/api/runs/doesnotexist/events").status_code == 404


def test_index_speaks_to_students(client):
    html = client.get("/").text
    assert "You'd rather work in Python" in html


def test_examples_framed_as_course_work(client):
    titles = [e["title"] for e in client.get("/api/examples").json()]
    assert all(t.startswith(("Lab:", "Homework:")) for t in titles)


def test_review_dropping_the_cookie_does_not_reset_the_limit(client):
    for _ in range(3):
        client.cookies.clear()
        assert client.post("/api/runs", json={"source": "x = 1;", "mode": "agent"}).status_code == 200
    client.cookies.clear()
    assert client.post("/api/runs", json={"source": "x = 1;", "mode": "agent"}).status_code == 429


def test_review_forwarded_ip_used_only_behind_a_trusted_proxy(client, monkeypatch):
    monkeypatch.setenv("MM_TRUST_PROXY", "1")
    for i in range(4):   # four different visitors behind the proxy: none is limited
        r = client.post("/api/runs", json={"source": "x = 1;", "mode": "agent"},
                        headers={"X-Forwarded-For": f"203.0.113.{i}, 10.0.0.1"})
        assert r.status_code == 200
