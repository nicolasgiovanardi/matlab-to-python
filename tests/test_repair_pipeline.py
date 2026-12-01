import json

import pytest

import eval as ev
from migrator.pipeline import MigrationResult, migrate
from tests.test_repair import BUGGY, FIXED, MATLAB, ToolClient, call

pytestmark = pytest.mark.octave


def text(code):
    return {"role": "assistant", "content": f"```python\n{code}```"}


def test_agent_fixes_wrong_translation():
    fc = ToolClient([text(BUGGY), call("get_divergence"),
                     call("submit_fix", diagnosis="extra -1", python_source=FIXED)])
    events = []
    r = migrate(MATLAB, fc, feedback="agent", on_event=events.append)
    assert r.verdict == "verified" and len(r.rounds) == 2 and r.tool_calls == 2
    assert r.rounds[1].diagnosis == "extra -1" and r.rounds[1].tool_calls == 2
    assert [e["tool"] for e in events if e["stage"] == "repair"] == ["get_divergence", "submit_fix"]
    assert any(e["stage"] == "diagnosis" and e["diagnosis"] == "extra -1" for e in events)


def test_round_without_submission_keeps_program_and_continues():
    fc = ToolClient([text(BUGGY)] + [call("read_python", start=1, end=2)] * 8 +
                    [call("submit_fix", diagnosis="extra -1", python_source=FIXED)])
    r = migrate(MATLAB, fc, feedback="agent", max_rounds=3)
    assert r.verdict == "verified" and len(r.rounds) == 3
    assert r.rounds[1].python_src.strip() == BUGGY.strip() and r.rounds[1].diagnosis == ""


def test_history_passed_to_next_round():
    wrong_fix = BUGGY.replace("- 1", "- 2")
    fc = ToolClient([text(BUGGY)] + [call("submit_fix", diagnosis="first idea", python_source=wrong_fix)]
                    + [call("read_python", start=1, end=2)] * 7
                    + [call("submit_fix", diagnosis="second idea", python_source=FIXED)])
    r = migrate(MATLAB, fc, feedback="agent")
    assert r.verdict == "verified" and len(r.rounds) == 3
    round3_user = next(m for m in fc.requests[9]["messages"] if m["role"] == "user")["content"]
    assert "first idea" in round3_user


def test_api_error_during_repair():
    class Failing(ToolClient):
        def chat(self, *a, **k):
            if len(self.requests) >= 1:
                raise RuntimeError("API gave up")
            return super().chat(*a, **k)

    r = migrate(MATLAB, Failing([text(BUGGY)]), feedback="agent")
    assert r.api_error and r.verdict == "partial"


def test_eval_records_tool_calls(tmp_path, monkeypatch):
    d = tmp_path / "s"
    d.mkdir()
    (d / "t1_a.m").write_text("x = 1;")
    seen = {}

    def fake(src, client, **kw):
        seen.update(kw)
        return MigrationResult("verified", total=1, tool_calls=5)

    monkeypatch.setattr(ev, "migrate", fake)
    md = ev.run_eval("ag", client=object(), scripts_dir=d, results_dir=tmp_path / "r",
                     feedback="agent", repair_model="mistral-large-latest")
    rec = json.loads((md.parent / "results.jsonl").read_text().splitlines()[0])
    assert seen["feedback"] == "agent" and seen["repair_model"] == "mistral-large-latest"
    assert rec["tool_calls"] == 5 and rec["repair_model"] == "mistral-large-latest"


def test_cli_repair_model_flag(tmp_path, monkeypatch):
    import migrator.__main__ as cli
    seen = {}

    def fake(src, client, **kw):
        seen.update(kw)
        return MigrationResult("verified", total=1)

    monkeypatch.setattr(cli, "migrate", fake)
    src = tmp_path / "t.m"
    src.write_text("y = 1;")
    cli.main([str(src), "--repair-model", "mistral-large-latest"], client=object())
    assert seen["repair_model"] == "mistral-large-latest" and seen["feedback"] == "agent"


def test_eval_agent_defaults_to_repair_model(tmp_path, monkeypatch):
    d = tmp_path / "s"
    d.mkdir()
    (d / "t1_a.m").write_text("x = 1;")
    seen = {}

    def fake(src, client, **kw):
        seen.update(kw)
        return MigrationResult("verified", total=1)

    monkeypatch.setattr(ev, "migrate", fake)
    md = ev.run_eval("dflt", client=object(), scripts_dir=d, results_dir=tmp_path / "r", feedback="agent")
    rec = json.loads((md.parent / "results.jsonl").read_text().splitlines()[0])
    assert seen["repair_model"] == "mistral-large-latest" and rec["repair_model"] == "mistral-large-latest"


def test_review_5_pipeline_verifies_best_after_api_error():
    better = "import numpy as np\nx = np.array([1, 2, 3])\ny = np.cumsum(x)\nz = 0\n"

    class Failing(ToolClient):
        def chat(self, *a, **k):
            if len(self.requests) >= 2:
                raise RuntimeError("429 exhausted")
            return super().chat(*a, **k)

    r = migrate(MATLAB, Failing([text(BUGGY), call("submit_fix", diagnosis="better", python_source=better)]),
                feedback="agent")
    assert r.api_error and r.checkpoints_matched == 2 and r.best_python.strip() == better.strip()


def test_internal_repair_bug_is_not_an_api_error(monkeypatch):
    import migrator.pipeline as pl

    def broken(*a, **k):
        raise ValueError("bug in repair")

    monkeypatch.setattr(pl, "repair", broken)
    r = migrate(MATLAB, ToolClient([text(BUGGY)]), feedback="agent")
    assert r.api_error is None and "bug in repair" in r.message


def test_eval_saves_best_python(tmp_path, monkeypatch):
    d = tmp_path / "s"
    d.mkdir()
    (d / "t1_a.m").write_text("x = 1;")
    monkeypatch.setattr(ev, "migrate", lambda *a, **k: MigrationResult("verified", total=1, best_python="x = 1"))
    md = ev.run_eval("bp", client=object(), scripts_dir=d, results_dir=tmp_path / "r")
    assert (md.parent / "python" / "t1_a.py").read_text().strip() == "x = 1"
