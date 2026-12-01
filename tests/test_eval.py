import json

import pytest

import eval as ev
from migrator.llm import Usage
from migrator.pipeline import MigrationResult


def make_scripts(tmp_path, names):
    d = tmp_path / "scripts"
    d.mkdir()
    for n in names:
        (d / n).write_text("x = 1;")
    return d


calls_kw = []


def fake_migrate(verdicts, calls):
    def migrate(src, client, max_rounds=5, model=None, **kw):
        calls.append(src)
        v = verdicts.pop(0)
        if isinstance(v, BaseException):
            raise v
        kw["feedback_seen"] = kw.get("feedback")
        calls_kw.append(kw)
        return MigrationResult(v, matched=1 if v != "failed" else 0, total=1,
                               usage=Usage(100, 50, 1), elapsed=0.5, message="m",
                               checkpoints_matched=3 if v != "failed" else 1, checkpoints_total=3)
    return migrate


def read_jsonl(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def test_resumes_skipping_done_scripts(tmp_path, monkeypatch):
    scripts = make_scripts(tmp_path, ["t1_a.m", "t1_b.m", "t2_c.m"])
    out = tmp_path / "results" / "run1"
    out.mkdir(parents=True)
    (out / "results.jsonl").write_text(json.dumps({"script": "t1_a.m", "tier": "t1",
                                                   "verdict": "verified"}) + "\n")
    calls = []
    monkeypatch.setattr(ev, "migrate", fake_migrate(["failed", "verified"], calls))
    ev.run_eval("run1", client=object(), scripts_dir=scripts, results_dir=tmp_path / "results")
    assert len(calls) == 2
    assert [r["script"] for r in read_jsonl(out / "results.jsonl")] == ["t1_a.m", "t1_b.m", "t2_c.m"]


def test_markdown_totals(tmp_path, monkeypatch):
    scripts = make_scripts(tmp_path, ["t1_a.m", "t1_b.m", "t2_c.m"])
    monkeypatch.setattr(ev, "migrate", fake_migrate(["verified", "failed", "verified"], []))
    md = ev.run_eval("run2", client=object(), scripts_dir=scripts, results_dir=tmp_path / "results")
    text = md.read_text()
    assert "2/3" in text and "t1_b.m" in text and "| t2 | 1/1 |" in text
    rec = read_jsonl(md.parent / "results.jsonl")[0]
    assert rec["prompt_tokens"] == 100 and rec["completion_tokens"] == 50 and rec["tier"] == "t1"


def test_one_script_crash_does_not_stop_run(tmp_path, monkeypatch):
    scripts = make_scripts(tmp_path, ["t1_a.m", "t1_b.m"])
    monkeypatch.setattr(ev, "migrate", fake_migrate([RuntimeError("boom"), "verified"], []))
    md = ev.run_eval("run3", client=object(), scripts_dir=scripts, results_dir=tmp_path / "results")
    recs = read_jsonl(md.parent / "results.jsonl")
    assert recs[0]["verdict"] == "failed" and "boom" in recs[0]["message"]
    assert recs[1]["verdict"] == "verified"


def test_only_filter_and_external_tier(tmp_path, monkeypatch):
    scripts = make_scripts(tmp_path, ["t1_a.m", "t2_c.m"])
    (scripts / "external").mkdir()
    (scripts / "external" / "lpc.m").write_text("x = 1;")
    calls = []
    monkeypatch.setattr(ev, "migrate", fake_migrate(["verified"] * 3, calls))
    md = ev.run_eval("run4", client=object(), scripts_dir=scripts, results_dir=tmp_path / "results",
                     only="external/*")
    recs = read_jsonl(md.parent / "results.jsonl")
    assert len(calls) == 1 and recs[0]["script"] == "external/lpc.m" and recs[0]["tier"] == "external"


def test_interrupt_still_writes_markdown(tmp_path, monkeypatch):
    scripts = make_scripts(tmp_path, ["t1_a.m", "t1_b.m"])
    monkeypatch.setattr(ev, "migrate", fake_migrate(["verified", KeyboardInterrupt()], []))
    with pytest.raises(KeyboardInterrupt):
        ev.run_eval("run5", client=object(), scripts_dir=scripts, results_dir=tmp_path / "results")
    assert "1/1" in (tmp_path / "results" / "run5" / "results.md").read_text()


# --- final review I3: API errors are retried on resume and counted separately
def test_api_error_is_not_done_and_reported(tmp_path, monkeypatch):
    scripts = make_scripts(tmp_path, ["t1_a.m"])

    def migrate_api_err(src, client, **kw):
        return MigrationResult("failed", total=1, usage=Usage(), message="x", api_error="429 exhausted")

    monkeypatch.setattr(ev, "migrate", migrate_api_err)
    md = ev.run_eval("r6", client=object(), scripts_dir=scripts, results_dir=tmp_path / "results")
    assert read_jsonl(md.parent / "results.jsonl")[0]["verdict"] == "api_error"
    assert "API errors: 1" in md.read_text()

    calls = []
    monkeypatch.setattr(ev, "migrate", fake_migrate(["verified"], calls))
    md = ev.run_eval("r6", client=object(), scripts_dir=scripts, results_dir=tmp_path / "results")
    assert len(calls) == 1 and "1/1" in md.read_text() and "API errors" not in md.read_text()


def test_feedback_mode_passed_and_checkpoints_recorded(tmp_path, monkeypatch):
    scripts = make_scripts(tmp_path, ["t1_a.m"])
    calls_kw.clear()
    monkeypatch.setattr(ev, "migrate", fake_migrate(["verified"], []))
    md = ev.run_eval("r7", client=object(), scripts_dir=scripts, results_dir=tmp_path / "results",
                     feedback="checkpoint")
    rec = read_jsonl(md.parent / "results.jsonl")[0]
    assert calls_kw[0]["feedback"] == "checkpoint"
    assert rec["feedback"] == "checkpoint" and rec["checkpoints_matched"] == 3 and rec["checkpoints_total"] == 3
    assert "3/3" in md.read_text() and "feedback=checkpoint" in md.read_text()


def test_cost_unknown_when_repair_model_has_no_price():
    assert ev._cost({"model": "codestral-latest", "prompt_tokens": 10, "completion_tokens": 10}) is not None
    assert ev._cost({"model": "codestral-latest", "repair_model": "devstral-medium-latest",
                     "prompt_tokens": 10, "completion_tokens": 10}) is None
