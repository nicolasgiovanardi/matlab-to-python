import pytest

from migrator.run import hoist_local_functions, run_octave, run_python

octave = pytest.mark.octave


@octave
def test_octave_final_vars():
    r = run_octave("x = [1 2 3];\ny = sum(x);\ns = 'hi';")
    assert r.ok, r.error
    assert r.variables["y"] == 6 and r.variables["s"] == "hi"
    assert "ans" not in r.variables


@octave
def test_octave_local_function_at_end():
    r = run_octave("y = sq(3);\nfunction out = sq(a)\n  out = a^2;\nend\n")
    assert r.ok, r.error
    assert r.variables["y"] == 9


@octave
def test_octave_error():
    r = run_octave("x = undefined_fn(1);")
    assert r.status == "error" and "undefined" in r.error


@octave
def test_octave_timeout():
    r = run_octave("while true\nend", timeout=2.0)
    assert r.status == "timeout"


def test_python_final_vars_filters_modules_and_privates():
    r = run_python("import numpy as np\nx = np.arange(3)\n_tmp = 1\ndef f(): pass\n")
    assert r.ok, r.error
    assert set(r.variables) == {"x"}


def test_python_error_has_traceback():
    r = run_python("x = 1\ny = undefined_name + 1\n")
    assert r.status == "error" and "NameError" in r.error and "undefined_name" in r.traceback


def test_python_timeout():
    r = run_python("while True: pass", timeout=1.0)
    assert r.status == "timeout" and not r.ok


def test_python_output_truncated():
    r = run_python("print('a' * 100_000)")
    assert len(r.stdout) <= 20_000


def test_python_env_has_no_api_key(monkeypatch):
    monkeypatch.setenv("MISTRAL_API_KEY", "secret")
    r = run_python("import os\nk = os.environ.get('MISTRAL_API_KEY', '')")
    assert r.variables["k"] == ""


def test_hoist():
    out = hoist_local_functions("a = f(1);\nfunction y = f(x)\ny = x;\nend")
    assert out.startswith("1;\nfunction y = f(x)")
    assert out.rstrip().endswith("a = f(1);")


def test_hoist_no_functions_unchanged():
    assert hoist_local_functions("x = 1;") == "x = 1;"


def test_hoist_ignores_function_in_comment():
    src = "% this function is nice\nx = 1;"
    assert hoist_local_functions(src) == src


# --- final review C2: function handles in the workspace must not break the run
@octave
def test_octave_function_handle_in_workspace():
    r = run_octave("f = @(x) x.^2;\ny = f(3);")
    assert r.ok, r.error
    assert r.variables["y"] == 9 and "f" not in r.variables


# --- final review I4: hoisting must ignore 'function' inside comments
def test_hoist_ignores_function_in_block_comment():
    src = "%{\nfunction usage: computes the mean\n%}\nx = 1;"
    assert hoist_local_functions(src) == src


@octave
def test_octave_block_comment_header_runs():
    r = run_octave("%{\nfunction usage: computes stuff\n%}\ny = sq(3);\nfunction o = sq(a)\no = a^2;\nend\n")
    assert r.ok, r.error
    assert r.variables["y"] == 9
