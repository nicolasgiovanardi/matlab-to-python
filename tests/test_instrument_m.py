import pytest

from migrator.instrument_m import InstrumentError, instrument_matlab
from migrator.run import run_octave

octave = pytest.mark.octave


def record(src):
    code, sites = instrument_matlab(src)
    r = run_octave(code, checkpoints=True)
    return r, [(c.name, c.value) for c in r.checkpoints], sites


@octave
def test_top_level_statements():
    r, ck, sites = record("x = 1;\ny = x + 1;\ndisp(y)")
    assert r.ok and ck == [("x", 1), ("y", 2)]
    assert [s.line for s in sites] == [1, 2]


@octave
def test_final_workspace_unchanged_by_instrumentation():
    r, _, _ = record("x = 1;\ny = x + 1;")
    assert set(r.variables) == {"x", "y"}


@octave
def test_loop_recorded_once_after_block():
    r, ck, sites = record("s = 0;\nfor k = 1:4\n  s = s + k;\nend\nz = s * 2;")
    assert ck == [("s", 0), ("k", 4), ("s", 10), ("z", 20)]
    assert (sites[1].line, sites[1].end_line) == (2, 4)


@octave
def test_if_else_union():
    _, ck, _ = record("a = 3;\nif a > 2\n  b = 1;\nelse\n  c = 2;\nend")
    assert ck == [("a", 3), ("b", 1)]  # c never assigned at run time: skipped


@octave
def test_function_returns_each_call():
    src = "[m, s] = f(2);\n[m2, s2] = f(3);\nq = f(4);\nfunction [a, b] = f(x)\n  a = x;\n  b = 2*x;\nend\n"
    _, ck, sites = record(src)
    assert ck == [("f#1", 2), ("f#2", 4), ("m", 2), ("s", 4),
                  ("f#1", 3), ("f#2", 6), ("m2", 3), ("s2", 6),
                  ("f#1", 4), ("q", 4)]
    assert any(s.function == "f" for s in sites)


@octave
def test_function_early_return():
    src = "y = g(-1);\nz = g(2);\nfunction r = g(x)\n  r = 0;\n  if x < 0\n    return;\n  end\n  r = x;\nend\n"
    _, ck, _ = record(src)
    assert ck == [("g#1", 0), ("y", 0), ("g#1", 2), ("z", 2)]


@octave
def test_crash_keeps_earlier_checkpoints():
    r, ck, _ = record("x = 1;\ny = undefined_fn(2);")
    assert not r.ok and ck == [("x", 1)]


@octave
def test_function_handles_not_recorded():
    _, ck, _ = record("f = @(t) t + 1;\ny = f(1);")
    assert ck == [("y", 2)]


@octave
def test_function_calls_sampled_per_function():
    r, ck, _ = record("s = 0;\nfor i = 1:6000\n  s = h(s);\nend\nfunction o = h(x)\n  o = x + 1;\nend\n")
    assert r.ok and not r.truncated
    assert sum(n == "h#1" for n, _ in ck) == 200


@octave
def test_truncation():
    funcs = "".join(f"function o = f{j}(x)\n  o = x;\nend\n" for j in range(26))
    calls = "".join(f"  s = f{j}(s);\n" for j in range(26))
    r, ck, _ = record(f"s = 0;\nfor i = 1:200\n{calls}end\n{funcs}")
    assert r.truncated and len(ck) == 5000 and r.ok


def test_unbalanced_end_raises():
    with pytest.raises(InstrumentError):
        instrument_matlab("x = 1;\nend\n")


def test_unterminated_function_raises():
    with pytest.raises(InstrumentError):
        instrument_matlab("y = f(1);\nfunction o = f(x)\n  o = x;\n")


def test_unterminated_block_raises():
    with pytest.raises(InstrumentError):
        instrument_matlab("for i = 1:3\n  x = i;\n")


from pathlib import Path  # noqa: E402

from migrator.compare import compare_workspaces  # noqa: E402

BENCH = sorted(Path(__file__).parent.parent.joinpath("benchmark/scripts").glob("*.m"))


@octave
@pytest.mark.parametrize("path", BENCH, ids=lambda p: p.stem)
def test_instrumentation_preserves_benchmark_behaviour(path):
    src = path.read_text()
    plain = run_octave(src)
    code, sites = instrument_matlab(src)
    inst = run_octave(code, checkpoints=True)
    assert inst.ok, inst.error
    assert compare_workspaces(plain.variables, inst.variables).ok
    assert set(plain.variables) == set(inst.variables)
    assert len(inst.checkpoints) >= len(sites) // 2 and not inst.truncated
