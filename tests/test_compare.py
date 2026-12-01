import numpy as np
import pytest

from migrator.compare import compare_values, compare_workspaces
from migrator.run import run_octave, run_python


def ok(e, g):
    return compare_values("v", e, g) is None


def test_scalars():
    assert ok(6.0, 6) and ok(np.float64(2.0), np.array(2.0))


def test_vector_orientation():
    assert ok(np.array([1.0, 2, 3]), np.array([[1.0], [2], [3]]))


def test_transposed():
    assert compare_values("v", np.ones((2, 3)), np.ones((3, 2))).kind == "transposed"


def test_shape():
    assert compare_values("v", np.ones((2, 3)), np.ones((2, 2))).kind == "shape"


def test_tolerance():
    assert ok(1.0, 1.0 + 1e-8) and not ok(1.0, 1.001)


def test_nan_equal():
    assert ok(np.array([np.nan, 1]), np.array([np.nan, 1]))
    assert not ok(np.array([np.nan, 1]), np.array([0.0, 1]))


def test_complex():
    assert ok(np.array([1 + 2j]), np.array([1 + 2j])) and not ok(1 + 2j, 1 - 2j)


def test_char_str():
    assert ok("hello", "hello") and not ok("hello", "hellO")
    assert compare_values("v", "hello", 5.0).kind == "type"


def test_logical():
    assert ok(np.array([1, 0], dtype=np.uint8), np.array([True, False]))
    assert ok(1, True)


def test_cell_list():
    assert ok([1.0, "a", np.array([1.0, 2])], [1, "a", [1, 2]])


def test_cell_as_object_array():  # what loadmat actually returns for a cell
    cell = np.array([1.0, "a", np.array([1.0, 2])], dtype=object)
    assert ok(cell, [1, "a", np.array([1, 2])])


def test_cell_inner_mismatch_has_path():
    m = compare_values("c", [1.0, "a"], [1, "b"])
    assert m is not None and m.name.startswith("c{2}")


def test_struct_dict():
    assert ok({"a": 1.0, "b": {"c": "x"}}, {"a": 1, "b": {"c": "x"}})
    m = compare_values("s", {"a": 1.0, "b": 2.0}, {"a": 1})
    assert m.kind == "missing" and m.name == "s.b"


def test_struct_array():
    assert ok([{"a": 1.0}, {"a": 2.0}], [{"a": 1}, {"a": 2}])


def test_empty():
    assert ok(np.array([]), []) and ok(np.zeros((0,)), np.zeros((0, 0)))


def test_off_by_one():
    m = compare_values("idx", np.array([2.0, 3, 4]), np.array([1, 2, 3]))
    assert m.kind == "off_by_one"


def test_value_report_has_index():
    m = compare_values("v", np.array([1.0, 2, 3]), np.array([1.0, 2, 9]))
    assert m.kind == "value" and m.first_bad_index == (2,) and m.max_abs_err == 6
    assert len(m.preview) <= 200


def test_workspace_missing_and_suffix():
    r = compare_workspaces({"x": 1.0, "sum": 3.0, "y": 2.0}, {"x": 1, "sum_m": 3})
    assert r.matched == ["x", "sum"] and [m.name for m in r.mismatches] == ["y"]
    assert r.mismatches[0].kind == "missing" and not r.ok


def test_summary_mentions_mismatch_and_is_bounded():
    exp = {f"v{i}": np.arange(100.0) for i in range(50)}
    got = {f"v{i}": np.arange(100.0) + 1.5 for i in range(50)}
    s = compare_workspaces(exp, got).summary()
    assert "v0" in s and len(s) <= 2000


@pytest.mark.octave
def test_octave_vs_python_roundtrip():
    m = run_octave("A = [1 2; 3 4];\nv = A(:)';\nc = {1, 'a'};\ns.k = 2;\nb = A > 2;\nt = true;")
    p = run_python(
        "import numpy as np\nA = np.array([[1,2],[3,4]])\nv = A.flatten(order='F')\n"
        "c = [1, 'a']\ns = {'k': 2}\nb = A > 2\nt = True"
    )
    report = compare_workspaces(m.variables, p.variables)
    assert report.ok, report.summary()


@pytest.mark.octave
def test_octave_vs_python_detects_row_major_bug():
    m = run_octave("A = [1 2; 3 4];\nv = A(:)';")
    p = run_python("import numpy as np\nA = np.array([[1,2],[3,4]])\nv = A.flatten()")
    report = compare_workspaces(m.variables, p.variables)
    assert report.matched == ["A"] and report.mismatches[0].name == "v"


def test_scalar_preview_has_no_empty_index():
    m = compare_values("v", 6.0, 4.0)
    assert m.preview == "expected 6. got 4."


# --- final review C1: char matrices must never match by type alone
def test_char_matrix_vs_numeric_is_mismatch():
    assert compare_values("c", np.array(["ab", "cd"]), np.zeros(3)).kind == "type"


def test_char_matrix_matches_list_of_rows_ignoring_padding():
    assert ok(np.array(["alpha", "beta "]), ["alpha", "beta"])
    assert not ok(np.array(["alpha", "beta "]), ["alpha", "gamma"])


def test_unknown_types_compare_by_equality():
    assert compare_values("v", None, 0.0) is not None


@pytest.mark.octave
def test_octave_char_matrix_not_falsely_verified():
    m = run_octave('c = ["ab";"cd"];\nnames = char("alpha","beta");')
    p = run_python("import numpy as np\nc = np.zeros(3)\nnames = 42")
    assert compare_workspaces(m.variables, p.variables).matched == []


def test_singleton_container_matches_its_element():
    # MATLAB fleet(1).id = 101 is a 1x1 struct array; loadmat squeezes it to a dict.
    assert ok({"id": 101.0}, [{"id": 101}])
    assert ok("a", ["a"])  # c = {'a'}
    assert not ok({"id": 101.0}, [{"id": 102}])
