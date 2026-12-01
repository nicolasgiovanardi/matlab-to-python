import numpy as np

from migrator.checkpoints import compare_checkpoints
from migrator.instrument_m import Site
from migrator.run import Checkpoint as C

SRC = "x = [1 2 3];\ny = cumsum(x);\nfor k = 1:2\n  x(k) = 0;\nend\nz = sum(y);\n"
SITES = [Site(1, 1, 1, ["x"]), Site(2, 2, 2, ["y"]), Site(3, 3, 5, ["k", "x"]), Site(4, 6, 6, ["z"])]
MATLAB = [C("x", 1, np.array([1.0, 2, 3])), C("y", 2, np.array([1.0, 3, 6])),
          C("k", 3, 2.0), C("x", 3, np.array([0.0, 0, 3])), C("z", 4, 10.0)]


def py(*pairs):
    return [C(n, 0, v) for n, v in pairs]


GOOD = py(("x", [1, 2, 3]), ("y", [1, 3, 6]), ("k", 2), ("x", [0, 0, 3]), ("z", 10))


def test_all_match():
    r = compare_checkpoints(MATLAB, GOOD, SITES, python_crashed=False)
    assert r.ok and r.matched == r.total == 5 and r.first_divergence is None


def test_first_divergence_has_name_occurrence_and_line():
    bad = py(("x", [1, 2, 3]), ("y", [1, 2, 3]), ("k", 2), ("x", [0, 0, 3]), ("z", 6))
    r = compare_checkpoints(MATLAB, bad, SITES, python_crashed=False)
    d = r.first_divergence
    assert (d.name, d.occurrence, d.site.line, d.status) == ("y", 1, 2, "mismatch")
    assert d.mismatch.kind == "value" and r.matched == 3 and not r.ok


def test_extra_python_intermediate_is_skipped():
    extra = py(("x", [1, 2, 3]), ("y", [1, 3, 6]), ("k", 2), ("x", [9, 9, 9]), ("x", [0, 0, 3]), ("z", 10))
    assert compare_checkpoints(MATLAB, extra, SITES, python_crashed=False).ok


def test_order_is_enforced_per_name():
    # Python produced x's values in the wrong order: the 1st MATLAB x matches the 2nd Python x,
    # so the 2nd MATLAB x has nothing left to match.
    swapped = py(("x", [0, 0, 3]), ("x", [1, 2, 3]), ("y", [1, 3, 6]), ("k", 2), ("z", 10))
    r = compare_checkpoints(MATLAB, swapped, SITES, python_crashed=False)
    assert r.first_divergence.name == "x" and r.first_divergence.occurrence == 2


def test_suffix_m_aligns():
    sites = [Site(1, 1, 1, ["sum"])]
    r = compare_checkpoints([C("sum", 1, 3.0)], py(("sum_m", 3)), sites, python_crashed=False)
    assert r.ok


def test_function_outputs_align_with_suffix():
    r = compare_checkpoints([C("max#1", 1, 3.0)], py(("max_m#1", 3)), [Site(1, 5, 5, ["m"], "max")], False)
    assert r.ok


def test_crash_gives_not_reached():
    r = compare_checkpoints(MATLAB, GOOD[:2], SITES, python_crashed=True)
    assert [s.status for s in r.statuses] == ["match", "match", "not_reached", "not_reached", "not_reached"]
    assert r.first_divergence.name == "k"


def test_no_crash_gives_missing():
    r = compare_checkpoints(MATLAB, GOOD[:4], SITES, python_crashed=False)
    assert r.statuses[-1].status == "missing"


def test_summary_cites_matlab_line():
    bad = py(("x", [1, 2, 3]), ("y", [1, 2, 3]), ("k", 2), ("x", [0, 0, 3]), ("z", 6))
    s = compare_checkpoints(MATLAB, bad, SITES, python_crashed=False).summary(SRC)
    assert "y = cumsum(x);" in s and "line 2" in s and "3/5" in s and len(s) <= 2000


def test_summary_block_shows_range():
    bad = py(("x", [1, 2, 3]), ("y", [1, 3, 6]), ("k", 1), ("x", [0, 0, 3]), ("z", 10))
    s = compare_checkpoints(MATLAB, bad, SITES, python_crashed=False).summary(SRC)
    assert "lines 3-5" in s and "for k = 1:2" in s


def test_truncated_is_not_ok():
    assert not compare_checkpoints(MATLAB, GOOD, SITES, python_crashed=False, truncated=True).ok


def test_empty_matlab_recording_is_not_ok():
    assert not compare_checkpoints([], [], [], python_crashed=False).ok


def test_missing_after_matches_reports_difference_to_last_python_value():
    sites = [Site(1, 1, 1, ["A"]), Site(2, 2, 2, ["A"])]
    m = [C("A", 1, np.array([1.0, 2, 5])), C("A", 2, np.array([1.0, 2, -1]))]
    r = compare_checkpoints(m, [C("A", 0, np.array([1, 2, 5]))], sites, python_crashed=False)
    d = r.first_divergence
    assert d.status == "missing" and d.mismatch is not None and d.mismatch.first_bad_index == (2,)
    assert "still differs" in r.summary()
