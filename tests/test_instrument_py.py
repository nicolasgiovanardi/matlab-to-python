import pytest

from migrator.instrument_m import InstrumentError
from migrator.instrument_py import instrument_python
from migrator.run import run_python


def record(src):
    code, sites = instrument_python(src)
    r = run_python(code, checkpoints=True)
    return r, [(c.name, c.value.tolist() if hasattr(c.value, "tolist") else c.value) for c in r.checkpoints], sites


def test_top_level_assignments():
    r, ck, sites = record("x = 1\ny = x + 1\nprint(y)\n")
    # print(y) is a call used as a statement, so y is recorded again (harmless: extra
    # Python recordings are skipped by the alignment)
    assert r.ok and ck == [("x", 1), ("y", 2), ("y", 2)] and [s.line for s in sites] == [1, 2, 3]


def test_final_variables_unchanged():
    r, _, _ = record("import numpy as np\nx = np.arange(3)\ny = x * 2\n")
    assert set(r.variables) == {"x", "y"}


def test_block_records_union_once():
    _, ck, _ = record("s = 0\nfor k in range(1, 5):\n    s = s + k\nz = s * 2\n")
    assert ck == [("s", 0), ("k", 4), ("s", 10), ("z", 20)]


def test_mutators_and_subscripts_count_as_assignment():
    _, ck, _ = record("x = []\nx.append(3)\na = [0, 0]\na[1] = 5\nd = {}\nd['k'] = 1\n")
    assert ck == [("x", []), ("x", [3]), ("a", [0, 0]), ("a", [0, 5]), ("d", {}), ("d", {"k": 1})]


def test_recorded_values_are_copies():
    _, ck, _ = record("import numpy as np\nx = np.zeros(2)\nx += 1\nx[0] = 7\n")
    assert ck == [("x", [0.0, 0.0]), ("x", [1.0, 1.0]), ("x", [7.0, 1.0])]


def test_function_returns():
    src = "def f(x):\n    return x, 2 * x\n\ndef g(x):\n    return x + 1\n\nm, s = f(2)\nq = g(1)\n"
    _, ck, sites = record(src)
    assert ck == [("f#1", 2), ("f#2", 4), ("m", 2), ("s", 4), ("g#1", 2), ("q", 2)]
    assert {s.function for s in sites if s.function} == {"f", "g"}


def test_crash_keeps_earlier_checkpoints():
    r, ck, _ = record("x = 1\ny = undefined_name\n")
    assert not r.ok and ck == [("x", 1)]


def test_imports_and_defs_are_not_checkpoints():
    _, ck, _ = record("import math\nfrom math import pi\ndef h():\n    pass\nv = pi\n")
    assert [n for n, _ in ck] == ["v"]


def test_with_and_walrus():
    _, ck, _ = record("if (n := 3) > 2:\n    w = n\n")
    assert ck == [("n", 3), ("w", 3)]


def test_function_calls_sampled_per_function():
    r, ck, _ = record("def h(x):\n    return x + 1\ns = 0\nfor i in range(6000):\n    s = h(s)\n")
    assert r.ok and not r.truncated and sum(n == "h#1" for n, _ in ck) == 200


def test_truncation():
    funcs = "".join(f"def f{j}(x):\n    return x\n" for j in range(101))
    calls = "".join(f"    s = f{j}(s)\n" for j in range(101))
    r, ck, _ = record(f"{funcs}s = 0\nfor i in range(200):\n{calls}")
    assert r.truncated and len(ck) == 20000 and r.ok


def test_forged_checkpoint_calls_refused():
    with pytest.raises(InstrumentError):
        instrument_python("_mm_ckpt(1, ['x'])\nx = 1\n")


def test_syntax_error_raises_instrument_error():
    with pytest.raises(InstrumentError, match="line 1"):
        instrument_python("x = = 1\n")


def test_comments_kept_and_traceback_lines_remapped():
    from migrator.instrument_py import remap_traceback
    src = "# header comment\nx = 1\ny = 2\nz = undefined_name\n"
    code, sites, line_map = instrument_python(src, with_line_map=True)
    assert "# header comment" in code
    r = run_python(code, checkpoints=True)
    tb = remap_traceback(r.traceback, line_map)
    assert 'line 4' in tb and "NameError" in tb


def test_assignment_through_method_call_records_base():
    _, ck, _ = record("import numpy as np\nA = np.arange(3)\nA.flatten()[1] = -1\n")
    assert [n for n, _ in ck] == ["A", "A"]
