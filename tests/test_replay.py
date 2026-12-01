import json
import re
from pathlib import Path

import pytest

from app.replay import ReplayMigrate, recording_key, save_recording


def test_frontend_never_uses_innerhtml():
    js = Path(__file__).parent.parent.joinpath("app/static/app.js").read_text()
    code = "\n".join(line for line in js.splitlines() if not line.lstrip().startswith("//"))
    assert not re.search(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write", code)


def test_record_and_replay(tmp_path):
    events = [{"stage": "precheck", "round": 0}, {"stage": "verdict", "round": 0, "verdict": "verified"}]
    save_recording(tmp_path, "x = 1;\r\n", "agent", events, [0.0, 0.2])
    rec = json.loads(next(tmp_path.glob("*.json")).read_text())
    assert rec["mode"] == "agent" and rec["events"][1]["t"] == 0.2
    got, sleeps = [], []
    replay = ReplayMigrate(tmp_path, speed=2.0, sleep=sleeps.append)
    replay("x = 1;\n", None, on_event=got.append, feedback="agent")
    assert got == events and sleeps == [0.0, pytest.approx(0.1)]


def test_key_ignores_line_endings():
    assert recording_key("a;\r\nb;", "agent") == recording_key("a;\nb;", "agent")
    assert recording_key("a;", "agent") != recording_key("a;", "final")


def test_unrecorded_script_uses_fallback_or_fails(tmp_path):
    calls = []
    replay = ReplayMigrate(tmp_path, fallback=lambda *a, **k: calls.append(1))
    replay("y = 2;", None, on_event=lambda e: None, feedback="agent")
    assert calls == [1]
    with pytest.raises(RuntimeError, match="No recording"):
        ReplayMigrate(tmp_path)("y = 2;", None, on_event=lambda e: None, feedback="agent")
