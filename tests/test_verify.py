import pytest

from migrator.verify import prepare_reference, verify_python

pytestmark = pytest.mark.octave


def test_correct_translation_verified():
    ref = prepare_reference("x = [1 2 3];\ny = cumsum(x);")
    v = verify_python(ref, "import numpy as np\nx = np.array([1, 2, 3])\ny = np.cumsum(x)\n")
    assert v.verified and v.checkpoints.matched == 2 and v.final.ok


def test_wrong_intermediate_fixed_later_is_not_verified():
    ref = prepare_reference("x = 1;\nx = x + 1;")
    v = verify_python(ref, "x = 5\nx = 2\n")
    assert v.final.ok and not v.checkpoints.ok and not v.verified


def test_unsupported_matlab_falls_back_to_final_only(monkeypatch):
    import migrator.verify as verify
    from migrator.instrument_m import InstrumentError

    def boom(src):
        raise InstrumentError("unsupported construct")

    monkeypatch.setattr(verify, "instrument_matlab", boom)
    ref = prepare_reference("y = 2;")
    assert ref.sites is None and "instrument" in ref.note
    v = verify_python(ref, "y = 2\n")
    assert v.final.ok and len(v.final.matched) == 1 and v.checkpoints is None and not v.verified


def test_failed_reference_never_compares():
    ref = prepare_reference("y = undefined_fn(2);")
    v = verify_python(ref, "y = 2\n")
    assert v.final is None and not v.final_ok and not v.verified


def test_python_syntax_error_reported_with_real_traceback():
    ref = prepare_reference("x = 1;")
    v = verify_python(ref, "x = = 1\n")
    assert not v.python_run.ok and "SyntaxError" in v.traceback and not v.verified


def test_python_crash_traceback_uses_original_lines():
    ref = prepare_reference("x = 1;\ny = 2;\nz = 3;")
    v = verify_python(ref, "x = 1\ny = 2\nz = undefined_name\n")
    assert 'line 3' in v.traceback and v.checkpoints.matched == 2


def test_summary_flags_aliasing_when_checkpoints_match_but_final_differs():
    m = "A = [1 2 3];\nB = A;\nA(2) = 0;"
    p = "import numpy as np\nA = np.array([1, 2, 3])\nB = A\nA[1] = 0\n"   # B aliases A
    v = verify_python(prepare_reference(m), p)
    assert v.checkpoints.ok and not v.final.ok
    s = v.summary(m)
    assert "B" in s and "memory" in s and ".copy()" in s
