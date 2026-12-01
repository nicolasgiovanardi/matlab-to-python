"""Escape attempts by untrusted code: blocked MATLAB functions, Python check bypasses, read-only app
files, and nothing executable in the shared run directory."""
from pathlib import Path

import pytest

from migrator.precheck import static_check
from migrator.pycheck import check_python

ROOT = Path(__file__).resolve().parent.parent


# MATLAB functions that start processes, touch files or call functions by name are rejected.
@pytest.mark.parametrize("src", [
    "[s, o] = builtin('system', 'id');",
    "f = str2func('disp');",
    "x = cellfun('isempty', {1});",
    "y = arrayfun(\"abs\", [1 -2]);",
    "p = popen('ls', 'r');",
    "exec('/bin/sh');",
    "pid = fork();",
    "urlwrite('http://x', 'f');",
    "diary('/tmp/x.js');",
    "t = fileread('/etc/passwd');",
    "dlmwrite('x.csv', 1);",
    "csvwrite('x.csv', 1);",
    "unlink('x');",
    "rename('a', 'b');",
    "copyfile('a', 'b');",
    "imwrite(1, 'x.png');",
    "print('-dpng', 'x.png');",
    "saveas(1, 'x.png');",
    "setenv('A', 'b');",
    "addpath('/tmp');",
    "run('x.m');",
    "source('x.m');",
    "pkg load signal;",
    "javaObject('java.lang.Runtime');",
    "pyrun('import os');",
])
def test_precheck_rejects_escape_functions(src):
    assert not static_check(src).ok


def test_precheck_still_accepts_function_handles_and_benchmark():
    assert static_check("x = cellfun(@length, {'ab', 'c'});\ny = arrayfun(@(v) v^2, 1:3);").ok
    for f in (ROOT / "benchmark" / "scripts").rglob("*.m"):
        assert static_check(f.read_text()).ok, f.name


# Known ways around the Python check.
@pytest.mark.parametrize("src", [
    "import typing\ntyping.get_type_hints(f)",
    "import operator\ng = operator.attrgetter('x')",
    "import numpy as np\nd = np.lib.npyio.DataSource(None)",
    "import mmrand\nmmrand._os.remove('x')",
    "import numpy as np\nm = np.sys.modules",
    "import math\nb = math._builtins",
    "x = (1).real.__self__",
])
def test_pycheck_rejects_known_bypasses(src):
    assert check_python(src) is not None


@pytest.mark.octave
def test_snippet_checks_the_prelude_too():
    from migrator.repair import RepairContext, run_tool
    from migrator.verify import prepare_reference, verify_python
    ref = prepare_reference("x = 1;")
    blocked = "import os\nx = 1\n"
    v = verify_python(ref, "x = 1\n")
    ctx = RepairContext("x = 1;", blocked, "", ref, v, [])   # tools follow the latest submission
    out = run_tool("run_python_snippet", {"code": "print(x)", "prelude_lines": 2}, ctx)
    assert "not allowed" in out


# The code under test must not be able to rewrite the app's files.
def test_dockerfile_app_files_are_root_owned():
    d = (ROOT / "Dockerfile").read_text()
    assert "--chown=user" not in d


# Run directories all belong to the same user, so code in one run could overwrite another run's
# runner or sandbox module before it starts. Nothing that
# runs before the filter may live in the (writable) run directory.
def test_runner_and_sandbox_are_not_files_in_the_run_dir():
    from migrator.run import run_python
    res = run_python("import os\nfiles = sorted(os.listdir('.'))\n")
    assert res.ok, res.traceback
    files = list(res.variables["files"])
    assert "__runner.py" not in files and "_mm_sandbox.py" not in files


@pytest.mark.octave
def test_octave_launcher_is_not_a_file_in_the_run_dir():
    from migrator.run import run_octave
    res = run_octave("n = numel(glob('_mm_sandbox.py'));")
    assert res.ok, res.error
    assert res.variables["n"] == 0


def test_pycheck_blocks_matplotlib_file_helpers():
    src = "import matplotlib.cbook as cb\nfh = cb.to_filehandle('x', 'w')"
    assert check_python(src) is not None
