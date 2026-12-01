from pathlib import Path

import pytest

from migrator.precheck import precheck

SCRIPTS = sorted(Path(__file__).parent.parent.joinpath("benchmark/scripts").glob("*.m"))


def test_count():
    assert len(SCRIPTS) >= 15


def test_every_tier_present():
    tiers = {p.name[:2] for p in SCRIPTS}
    assert {"t1", "t2", "t3", "t4"} <= tiers


@pytest.mark.octave
@pytest.mark.parametrize("path", SCRIPTS, ids=lambda p: p.stem)
def test_script_is_valid_benchmark(path):
    r = precheck(path.read_text())
    assert r.ok, r.reason
    assert not r.flags, f"nondeterministic calls: {r.flags}"
    assert len(r.reference.variables) >= 2


EXTERNAL = Path(__file__).parent.parent.joinpath("benchmark/scripts/external")


@pytest.mark.octave
@pytest.mark.parametrize("path", sorted(EXTERNAL.glob("*.m")), ids=lambda p: p.stem)
def test_external_script_status(path):
    r = precheck(path.read_text())
    if path.stem == "ext_heap_sort":   # Octave doesn't support nested functions in scripts
        assert r.kind == "cant_verify" and "nested functions" in r.reason
    else:
        assert r.ok, r.reason
        assert len(r.reference.variables) >= 2


def test_external_sources_documented():
    text = (EXTERNAL / "SOURCES.md").read_text()
    assert (EXTERNAL / "LICENSE-TheAlgorithms").exists()
    for p in EXTERNAL.glob("*.m"):
        assert p.name in text
