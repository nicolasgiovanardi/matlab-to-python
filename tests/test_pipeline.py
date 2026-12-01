import pytest

from migrator.__main__ import main
from migrator.llm import Usage
from migrator.pipeline import migrate

pytestmark = pytest.mark.octave


class FakeClient:
    """Returns scripted replies in order; records every message list it was sent."""

    def __init__(self, replies, fail_after=None):
        self.replies, self.messages, self.usage = list(replies), [], Usage()
        self.fail_after = fail_after

    def chat(self, messages, model, tools=None, temperature=0.0):
        if self.fail_after is not None and len(self.messages) >= self.fail_after:
            raise RuntimeError("API gave up")
        self.messages.append(messages)
        self.usage.add(Usage(10, 5, 1))
        return {"role": "assistant", "content": self.replies.pop(0)}


def py(code):
    return f"```python\n{code}\n```"


def test_verified_first_round():
    r = migrate("x = [1 2 3];\ny = sum(x);", FakeClient([py("import numpy as np\nx=np.array([1,2,3])\ny=x.sum()")]))
    assert r.verdict == "verified" and len(r.rounds) == 1
    assert r.matched == r.total == 2
    assert r.checkpoints_matched == r.checkpoints_total == 2
    assert r.usage.calls == 1 and r.usage.prompt_tokens == 10


def test_retry_fixes_mismatch_and_feedback_contains_report():
    fc = FakeClient([py("x=[1,2,3]\ny=4"), py("x=[1,2,3]\ny=6")])
    r = migrate("x = [1 2 3];\ny = sum(x);", fc)
    assert r.verdict == "verified" and len(r.rounds) == 2
    feedback = fc.messages[1][-1]["content"]
    assert "y: value" in feedback and "y=4" in feedback


def test_python_error_traceback_fed_back():
    fc = FakeClient([py("y = undefined_thing"), py("y = 6")])
    r = migrate("y = 6;", fc)
    assert r.verdict == "verified"
    assert r.rounds[0].report is None and r.rounds[0].run.status == "error"
    assert "NameError" in fc.messages[1][-1]["content"]


def test_gives_up_after_max_rounds():
    r = migrate("y = 6;", FakeClient([py("y=5")] * 5), max_rounds=3)
    assert r.verdict == "failed" and len(r.rounds) == 3 and r.best_python == "y=5"


def test_partial():
    r = migrate("x = 1;\ny = 2;", FakeClient([py("x=1\ny=5")] * 2), max_rounds=2)
    assert r.verdict == "partial" and r.matched == 1 and r.total == 2


def test_best_round_is_kept():
    fc = FakeClient([py("x=1\ny=2\nz=0"), py("x=0\ny=0\nz=0")])
    r = migrate("x = 1;\ny = 2;\nz = 3;", fc, max_rounds=2)
    assert r.matched == 2 and r.best_python == "x=1\ny=2\nz=0"


def test_api_failure_mid_loop_returns_best_so_far():
    r = migrate("x = 1;\ny = 2;", FakeClient([py("x=1\ny=5")], fail_after=1))
    assert r.verdict == "partial" and len(r.rounds) == 1 and "API gave up" in r.message


def test_cant_verify():
    r = migrate("x = nope_fn(1);", FakeClient([]))
    assert r.verdict == "cant_verify" and r.rounds == [] and "Octave" in r.message


def test_rejected():
    assert migrate("system('ls');", FakeClient([])).verdict == "rejected"


def test_no_variables_is_cant_verify():
    r = migrate("disp(3);", FakeClient([]))
    assert r.verdict == "cant_verify" and "no variables" in r.message.lower()


def test_events_order():
    events = []
    migrate("y = 6;", FakeClient([py("y = 6")]), on_event=events.append)
    assert [e["stage"] for e in events] == ["precheck", "translate", "run", "compare", "verdict"]


def test_cli_writes_output_and_exit_code(tmp_path, capsys):
    src = tmp_path / "t.m"
    src.write_text("y = 6;")
    out = tmp_path / "t_out.py"
    code = main([str(src), "-o", str(out)], client=FakeClient([py("y = 6")]))
    assert code == 0 and out.read_text().strip() == "y = 6"
    assert "verified" in capsys.readouterr().out


# --- final review I3: API failures are not ordinary verdicts
def test_api_failure_on_translate_is_flagged():
    r = migrate("y = 6;", FakeClient([], fail_after=0))
    assert r.api_error and "API gave up" in r.api_error


def test_api_failure_mid_loop_is_flagged():
    r = migrate("x = 1;\ny = 2;", FakeClient([py("x=1\ny=5")], fail_after=1))
    assert r.api_error is not None


def test_normal_run_has_no_api_error():
    assert migrate("y = 6;", FakeClient([py("y = 6")])).api_error is None


# --- Phase 2a: checkpoint-level verification
def test_wrong_intermediate_is_partial_even_if_final_matches():
    r = migrate("x = 1;\nx = x + 1;", FakeClient([py("x = 5\nx = 2")] * 2), max_rounds=2)
    assert r.verdict == "partial" and r.matched == r.total == 1
    assert r.checkpoints_matched == 1 and r.checkpoints_total == 2


def test_unsupported_matlab_falls_back_to_final_only(monkeypatch):
    import migrator.verify as verify
    from migrator.instrument_m import InstrumentError

    def boom(src):
        raise InstrumentError("unsupported construct")

    monkeypatch.setattr(verify, "instrument_matlab", boom)
    r = migrate("y = 2;", FakeClient([py("y = 2")]))
    assert r.verdict == "verified_final_only" and "unsupported construct" in r.instrument_note
    assert r.checkpoints_total == 0


def test_checkpoint_feedback_cites_matlab_line():
    fc = FakeClient([py("x = [1, 2, 3]\ny = [9, 9, 9]\nz = 6"), py("x = [1, 2, 3]\ny = [1, 3, 6]\nz = 6")])
    r = migrate("x = [1 2 3];\ny = cumsum(x);\nz = sum(x);", fc, feedback="checkpoint")
    assert r.verdict == "verified"
    fb = fc.messages[1][-1]["content"]
    assert "y = cumsum(x);" in fb and "First divergence" in fb


def test_final_feedback_does_not_reveal_location():
    fc = FakeClient([py("x = [1, 2, 3]\ny = [9, 9, 9]\nz = 6"), py("x = [1, 2, 3]\ny = [1, 3, 6]\nz = 6")])
    migrate("x = [1 2 3];\ny = cumsum(x);\nz = sum(x);", fc, feedback="final")
    assert "First divergence" not in fc.messages[1][-1]["content"]


def test_crash_feedback_has_original_line_numbers():
    fc = FakeClient([py("x = 1\ny = undefined_name"), py("x = 1\ny = 2")])
    migrate("x = 1;\ny = 2;", fc, feedback="checkpoint")
    fb = fc.messages[1][-1]["content"]
    assert "line 2" in fb and "NameError" in fb and "Checkpoints matched: 1/2" in fb


def test_compare_event_carries_checkpoint_statuses():
    events = []
    migrate("x = 1;\ny = 2;", FakeClient([py("x = 1\ny = 3")] * 1), max_rounds=1, on_event=events.append)
    cmp = next(e for e in events if e["stage"] == "compare")
    assert [(c["name"], c["status"], c["line"]) for c in cmp["checkpoints"]] == [("x", "match", 1), ("y", "mismatch", 2)]


# --- Phase 3: events carry everything the web UI needs
def test_events_carry_ui_payload_and_are_json():
    import json
    events = []
    migrate("x = 1;\ny = 2;", FakeClient([py("x = 1\ny = 3"), py("x = 1\ny = 2")]), on_event=events.append)
    for e in events:
        json.dumps(e)
    runs = [e for e in events if e["stage"] == "run"]
    assert runs[0]["python_src"].strip() == "x = 1\ny = 3"
    cmp1 = next(e for e in events if e["stage"] == "compare")
    assert cmp1["final_mismatches"] == ["y"]
    assert "First divergence" in cmp1["divergence"] and "y = 2;" in cmp1["divergence"]
    v = events[-1]
    assert v["stage"] == "verdict" and v["best_python"].strip() == "x = 1\ny = 2"
    for key in ("checkpoints_matched", "checkpoints_total", "usage", "elapsed", "flags",
                "instrument_note", "api_error", "tool_calls", "rounds"):
        assert key in v
    assert v["usage"]["calls"] == 2
