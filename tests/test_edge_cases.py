"""Edge cases in comparison, the API client, code extraction and the evaluation script."""
import httpx
import numpy as np
import pytest

import eval as ev
from migrator.compare import compare_values, compare_workspaces
from migrator.llm import MistralClient
from migrator.pipeline import MigrationResult
from migrator.run import run_python
from migrator.translate import extract_code


def test_m1_output_flood_is_reported_as_output_limit():
    r = run_python("while True:\n    print('x' * 10000)\n", timeout=10)
    assert r.status == "error" and "output limit" in r.error.lower()


def test_m2_unsupported_python_value_is_type_mismatch():
    r = run_python("y = None\n")
    m = compare_workspaces({"y": 1.0}, r.variables).mismatches[0]
    assert m.kind == "type" and "NoneType" in m.got_desc


def test_m3_transposed_square_matrix():
    a = np.array([[1.0, 2], [3, 4]])
    assert compare_values("A", a, a.T).kind == "transposed"


def test_m3_symmetric_value_error_is_not_transposed():
    a = np.array([[1.0, 2], [2, 4]])
    assert compare_values("A", a, a * 2).kind == "value"


def test_m5_retry_after_capped():
    calls, sleeps = [], []

    def handler(req):
        calls.append(1)
        return httpx.Response(429, headers={"Retry-After": "3600"}) if len(calls) == 1 else \
            httpx.Response(200, json={"choices": [{"message": {"content": "hi"}}], "usage": {}})

    MistralClient(api_key="k", transport=httpx.MockTransport(handler), sleep=sleeps.append).chat(
        [{"role": "user", "content": "x"}], model="m")
    assert sleeps == [120.0]


def test_m6_capitalised_fence():
    assert extract_code("```matlab\nx = 1;\n```\n```Python\nx = 1\n```") == "x = 1"


def test_m7_flags_in_results(tmp_path, monkeypatch):
    d = tmp_path / "s"
    d.mkdir()
    (d / "t1_a.m").write_text("x = 1;")
    monkeypatch.setattr(ev, "migrate", lambda *a, **k: MigrationResult("verified", total=1, flags=["random"]))
    md = ev.run_eval("f", client=object(), scripts_dir=d, results_dir=tmp_path / "r")
    assert "random" in md.read_text()


def test_m8_eval_refuses_to_mix_settings(tmp_path, monkeypatch):
    d = tmp_path / "s"
    d.mkdir()
    (d / "t1_a.m").write_text("x = 1;")
    (d / "t1_b.m").write_text("x = 1;")
    monkeypatch.setattr(ev, "migrate", lambda *a, **k: MigrationResult("verified", total=1))
    ev.run_eval("mix", client=object(), scripts_dir=d, results_dir=tmp_path / "r", only="t1_a.m")
    with pytest.raises(SystemExit, match="feedback"):
        ev.run_eval("mix", client=object(), scripts_dir=d, results_dir=tmp_path / "r", feedback="checkpoint")


@pytest.mark.octave
def test_m9_cli_does_not_overwrite_without_force(tmp_path):
    from migrator.__main__ import main
    from tests.test_pipeline import FakeClient, py

    src = tmp_path / "t.m"
    src.write_text("y = 6;")
    out = tmp_path / "t.py"
    out.write_text("# my hand-written file\n")
    main([str(src)], client=FakeClient([py("y = 6")]))
    assert out.read_text() == "# my hand-written file\n"
    main([str(src), "--force"], client=FakeClient([py("y = 6")]))
    assert out.read_text().strip() == "y = 6"
