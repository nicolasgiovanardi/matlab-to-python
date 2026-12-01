"""Checkpoint regressions: `ans` never overwritten, catch variables, sampling of function calls,
internal calls of library functions, failed dumps, alignment, tuple returns and mutators."""
import numpy as np
import pytest

from migrator.checkpoints import compare_checkpoints
from migrator.instrument_m import Site
from migrator.pipeline import migrate
from migrator.run import Checkpoint as C
from migrator.verify import prepare_reference, verify_python
from tests.test_pipeline import FakeClient, py

octave = pytest.mark.octave


def verified(matlab, python):
    v = verify_python(prepare_reference(matlab), python)
    return v


# C1: the recorder must not touch `ans` or the workspace
@octave
def test_c1_ans_is_not_overwritten():
    m = "v = [3 9 2];\nmax(v);\nm = 1;\nbig = ans + 0;"
    assert not verified(m, "v = [3, 9, 2]\nm = 1\nbig = 1\n").verified
    assert verified(m, "v = [3, 9, 2]\nm = 1\nbig = 9\n").verified


@octave
def test_c1_who_is_not_polluted():
    assert verified("a = 1;\nn = numel(who);", "a = 1\nn = 1\n").verified


@octave
def test_c1_safety_net_falls_back_when_instrumentation_changes_results(monkeypatch):
    import migrator.verify as verify
    real = verify.instrument_matlab

    def sabotage(src):
        code, sites = real(src)
        return code.replace("y = 2", "y = 3"), sites

    monkeypatch.setattr(verify, "instrument_matlab", sabotage)
    ref = prepare_reference("y = 2;")
    assert ref.sites is None and "differ" in ref.note


# I1: catch variables are not compared
@octave
def test_i1_try_catch_err_verifies():
    m = "x = [1 2];\ntry\n  y = x(5);\ncatch err\n  y = -1;\nend"
    p = "import numpy as np\nx = np.array([1, 2])\ntry:\n    y = x[4]\nexcept IndexError as err:\n    y = -1\n"
    v = verified(m, p)
    assert v.verified, (v.final.summary(), v.checkpoints.summary(m))


# I2: many calls of a local function are sampled, not truncated
@octave
def test_i2_many_function_calls_still_verify():
    m = "acc = 0;\nfor k = 1:2600\n  acc = acc + f(k) + f(-k);\nend\nfunction o = f(x)\n  o = 2*x;\nend\n"
    p = "def f(x):\n    return 2 * x\nacc = 0\nfor k in range(1, 2601):\n    acc = acc + f(k) + f(-k)\n"
    v = verified(m, p)
    assert v.verified and not v.checkpoints.truncated


# I3: calls made by library routines are not recorded
@octave
def test_i3_function_passed_to_fzero():
    m = "r = fzero(@g, [0 2]);\nq = g(3);\nfunction o = g(x)\n  o = x.^2 - 2;\nend\n"
    p = ("from scipy.optimize import brentq\ndef g(x):\n    return x**2 - 2\n"
         "r = brentq(g, 0, 2, xtol=1e-14)\nq = g(3)\n")
    v = verified(m, p)
    assert v.verified, v.checkpoints.summary(m)


# I4: a value that can't be saved doesn't silently kill checkpoints
@octave
def test_i4_cell_with_function_handle():
    m = "c = {@sin, 3};\ny = c{2};\nclear c"
    v = verified(m, "import numpy as np\nc = [np.sin, 3]\ny = c[1]\ndel c\n")
    assert v.verified, (v.note, v.checkpoints and v.checkpoints.summary(m))


@octave
def test_i4_missing_dump_is_a_fallback_with_note(monkeypatch):
    import migrator.verify as verify
    real = verify.run_octave

    def no_dump(src, timeout=10.0, checkpoints=False):
        r = real(src, timeout, checkpoints)
        if checkpoints:
            r.checkpoints = None
        return r

    monkeypatch.setattr(verify, "run_octave", no_dump)
    ref = prepare_reference("y = 2;")
    assert ref.sites is None and "checkpoint" in ref.note


# I5: unchanged value across MATLAB assignments, prompt rules
def test_i5_unchanged_value_matches_same_python_recording():
    sites = [Site(1, 1, 1, ["x"]), Site(2, 2, 2, ["x"])]
    r = compare_checkpoints([C("x", 1, 1.0), C("x", 2, 1.0)], [C("x", 0, 1.0)], sites, python_crashed=False)
    assert r.ok


def test_i5_prompt_rules():
    from migrator.translate import SYSTEM_PROMPT
    assert "__main__" in SYSTEM_PROMPT and "preallocat" in SYSTEM_PROMPT.lower()
    assert "one top-level statement" in SYSTEM_PROMPT


def test_i5_retry_prompt_wording():
    from tests.test_translate import FakeClient as TC
    from migrator.translate import retry
    fc = TC("```python\nx = 1\n```")
    retry("x = 1;", "x = 2", "fb", fc)
    assert "comparing the final variables" not in fc.messages[0][-1]["content"]


# I6: one-output functions returning a tuple; function-form mutators
@octave
def test_i6_single_output_function_returning_tuple():
    m = "s = dims(ones(2, 3));\nfunction d = dims(A)\n  d = size(A);\nend\n"
    p = "import numpy as np\ndef dims(A):\n    return A.shape\ns = dims(np.ones((2, 3)))\n"
    assert verified(m, p).verified


@octave
def test_i6_function_form_mutator():
    m = "A = ones(3);\nA(logical(eye(3))) = 0;"
    p = "import numpy as np\nA = np.ones((3, 3))\nnp.fill_diagonal(A, 0)\n"
    assert verified(m, p).verified


# live run: report the closest Python recording, not the first
def test_mismatch_reported_against_closest_recording():
    sites = [Site(1, 1, 1, ["r"])]
    py_recs = [C("r", 0, np.array([0, 0, 1, 2, 2])), C("r", 0, np.array([1, 1, 2, 3, 3]))]
    r = compare_checkpoints([C("r", 1, np.array([1.0, 3, 1, 2, 3]))], py_recs, sites, python_crashed=False)
    m = r.first_divergence.mismatch
    assert m.first_bad_index == (1,) and m.max_abs_err == 2
