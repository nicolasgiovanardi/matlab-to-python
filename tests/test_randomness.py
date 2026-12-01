"""Random numbers injected into both runs (spec §7.5): MATLAB and NumPy random streams differ,
so both sides read the same pre-generated values in the same order."""
import numpy as np
import pytest

from migrator import randomness
from migrator.precheck import static_check
from migrator.run import run_octave, run_python
from migrator.translate import SYSTEM_PROMPT
from migrator.verify import prepare_reference, verify_python

pytestmark = pytest.mark.octave

MATLAB = """\
a = rand(2,3);
b = randn(3);
c = randi(10, 1, 4);
d = randi([5 9], 2);
p = randperm(6);
s = rand;
"""
PYTHON = """\
from mmrand import rand, randn, randi, randperm
a = rand(2, 3)
b = randn(3)
c = randi(10, 1, 4)
d = randi([5, 9], 2)
p = randperm(6)
s = rand()
"""


def test_same_values_both_sides():
    ref = prepare_reference(MATLAB)
    v = verify_python(ref, PYTHON)
    assert v.verified, v.summary(MATLAB)


def test_rand_n_is_square_and_column_major():
    u = randomness.uniform_stream()[:4]
    m = run_octave("x = rand(2);")
    p = run_python("from mmrand import rand\nx = rand(2)\n")
    assert m.ok and p.ok, (m.error, p.error)
    expected = u.reshape((2, 2), order="F")
    np.testing.assert_allclose(m.variables["x"], expected)
    np.testing.assert_allclose(p.variables["x"], expected)


def test_randi_and_randperm_values_are_integers_in_range():
    p = run_python("from mmrand import randi, randperm\nc = randi([5, 9], 50, 1)\nq = randperm(7)\n")
    assert p.ok, p.traceback
    c, q = np.asarray(p.variables["c"]), np.asarray(p.variables["q"])
    assert c.min() >= 5 and c.max() <= 9 and np.all(c == np.round(c))
    assert sorted(q.ravel().tolist()) == list(range(1, 8))


def test_rng_and_seed_calls_are_ignored():
    src = "rng(42);\nrand('seed', 3);\nx = rand(1,3);"
    ref = prepare_reference(src)
    v = verify_python(ref, "from mmrand import rand, rng\nrng(42)\nrand('seed', 3)\nx = rand(1, 3)\n")
    assert v.verified, v.summary(src)


def test_stream_continues_across_calls_like_one_generator():
    src = "x = rand(1,2);\ny = rand(1,2);"
    m = run_octave(src)
    u = randomness.uniform_stream()[:4]
    np.testing.assert_allclose(np.ravel(m.variables["y"]), u[2:4])


def test_precheck_still_flags_random():
    assert "random" in static_check("x = rand(3);").flags


def test_translator_rules_mention_mmrand():
    assert "from mmrand import" in SYSTEM_PROMPT and "np.random" in SYSTEM_PROMPT


def test_row_vectors_are_one_dimensional_like_linspace():
    # Translations treat MATLAB row vectors as 1-D NumPy arrays (np.linspace, np.arange); a 2-D
    # (1, n) result made the first live translation fail on x[k:] slicing.
    p = run_python("from mmrand import rand, randn, randi\na = randn(1, 5)\nb = rand(4, 1)\nc = randi(9, 1, 3)\n")
    assert p.ok, p.traceback
    assert np.shape(p.variables["a"]) == (5,) and np.shape(p.variables["b"]) == (4, 1)
    assert np.shape(p.variables["c"]) == (3,)
