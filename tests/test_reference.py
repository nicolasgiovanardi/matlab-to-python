"""End-to-end proof of the checkpoint chain: hand-written faithful translations verify fully."""
from pathlib import Path

import pytest

from migrator.verify import prepare_reference, verify_python

ROOT = Path(__file__).parent.parent
SCRIPTS = sorted((ROOT / "benchmark/scripts").glob("*.m"))
pytestmark = pytest.mark.octave


def test_every_script_has_a_reference():
    missing = [p.stem for p in SCRIPTS if not (ROOT / "benchmark/reference" / f"{p.stem}.py").exists()]
    assert not missing


@pytest.mark.parametrize("path", SCRIPTS, ids=lambda p: p.stem)
def test_reference_translation_verifies(path):
    ref = prepare_reference(path.read_text())
    assert ref.sites is not None, ref.note
    v = verify_python(ref, (ROOT / "benchmark/reference" / f"{path.stem}.py").read_text())
    assert v.python_run.ok, v.traceback
    assert v.final.ok, v.final.summary()
    assert v.checkpoints.ok, v.checkpoints.summary(path.read_text())
    assert v.verified


MUTATIONS = [
    ("t2_reshape_colmajor", "a_col = A.flatten(order='F')", "a_col = A.flatten()", "a_col", None),
    ("t1_reductions", "sd = T.std(axis=0, ddof=1)", "sd = T.std(axis=0)", "sd", "value"),
    ("t2_growing_arrays", "peak_idx = peak_idx + [k]", "peak_idx = peak_idx + [k - 1]", "peak_idx", "off_by_one"),
]


@pytest.mark.parametrize("stem,old,new,expected_name,expected_kind", MUTATIONS, ids=[m[0] for m in MUTATIONS])
def test_planted_bug_located(stem, old, new, expected_name, expected_kind):
    src = (ROOT / "benchmark/reference" / f"{stem}.py").read_text()
    assert old in src
    matlab = (ROOT / "benchmark/scripts" / f"{stem}.m").read_text()
    v = verify_python(prepare_reference(matlab), src.replace(old, new))
    d = v.checkpoints.first_divergence
    assert not v.verified and d.name == expected_name
    if expected_kind:
        assert d.mismatch.kind == expected_kind
