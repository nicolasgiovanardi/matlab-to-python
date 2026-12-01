import subprocess


def test_imports_and_octave_runs():
    import migrator  # noqa: F401
    import numpy  # noqa: F401
    import scipy.io  # noqa: F401
    from migrator.config import octave_bin

    r = subprocess.run([octave_bin(), "--version"], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0 and "GNU Octave" in r.stdout
