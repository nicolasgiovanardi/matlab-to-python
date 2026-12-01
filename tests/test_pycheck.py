"""Static check of Python before it runs (spec §7.7): defence in depth behind the sandbox."""
from pathlib import Path

import pytest

from migrator.pycheck import check_python

ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.parametrize("src", [
    "import numpy as np",
    "import scipy.signal\nfrom scipy.interpolate import interp1d",
    "import math, cmath\nfrom functools import reduce\nimport itertools, collections, copy",
    "import matplotlib\nmatplotlib.use('Agg')\nimport matplotlib.pyplot as plt",
    "from fractions import Fraction\nimport statistics",
    "from mmrand import rand, randn, randi",
    "if __name__ == '__main__':\n    x = 1",
    "x = len([1, 2])\ny = sorted({'b': 1, 'a': 2})",
])
def test_allowed(src):
    assert check_python(src) is None


@pytest.mark.parametrize("src, word", [
    ("import os", "os"),
    ("import sys", "sys"),
    ("from subprocess import run", "subprocess"),
    ("import socket", "socket"),
    ("import shutil", "shutil"),
    ("from pathlib import Path", "pathlib"),
    ("import importlib", "importlib"),
    ("import ctypes", "ctypes"),
    ("import pickle", "pickle"),
    ("import builtins", "builtins"),
    ("import numpy.ctypeslib", "numpy.ctypeslib"),
    ("from . import x", "relative"),
    ("f = open('x.txt', 'w')", "open"),
    ("exec('1')", "exec"),
    ("eval('1')", "eval"),
    ("c = compile('1', 'x', 'eval')", "compile"),
    ("m = __import__('os')", "__import__"),
    ("g = globals()", "globals"),
    ("v = vars()", "vars"),
    ("a = getattr(1, 'real')", "getattr"),
    ("setattr(x, 'y', 1)", "setattr"),
    ("x = input()", "input"),
    ("breakpoint()", "breakpoint"),
    ("k = ().__class__.__bases__", "attribute '__"),
    ("b = __builtins__", "__builtins__"),
    ("import numpy as np\na = np.load('x.npy')", "np.load"),
    ("import numpy as np\nnp.save('x', 1)", "np.save"),
    ("import numpy as np\nnp.savetxt('x', [1])", "np.savetxt"),
    ("import numpy as np\na = np.loadtxt('x')", "np.loadtxt"),
    ("import numpy as np\na = np.fromfile('x')", "np.fromfile"),
    ("import numpy as np\nnp.zeros(3).tofile('x')", "tofile"),
    ("import numpy as np\na = np.memmap('x')", "np.memmap"),
    ("import numpy\na = numpy.genfromtxt('x')", "genfromtxt"),
    ("import scipy.io\nscipy.io.savemat('x', {})", "scipy.io"),
    ("from scipy.io import loadmat", "scipy.io"),
    ("import matplotlib.pyplot as plt\nplt.savefig('x.png')", "savefig"),
])
def test_blocked(src, word):
    reason = check_python(src)
    assert reason is not None and word in reason and "line" in reason


def test_syntax_error_is_not_a_block():
    # A broken program is reported by running it (with its traceback), not by the checker.
    assert check_python("x = (") is None


def test_all_saved_translations_pass_the_check():
    files = list((ROOT / "benchmark" / "reference").glob("*.py"))
    files += list((ROOT / "results").glob("*/python/**/*.py"))
    assert len(files) >= 15
    blocked = {str(f.relative_to(ROOT)): check_python(f.read_text()) for f in files}
    assert {k: v for k, v in blocked.items() if v} == {}


@pytest.mark.octave
def test_verify_python_refuses_blocked_program():
    from migrator.verify import prepare_reference, verify_python
    ref = prepare_reference("x = 1;")
    v = verify_python(ref, "import os\nx = 1\n")
    assert not v.verified and "os" in v.summary("x = 1;") and "not allowed" in v.summary("x = 1;")


@pytest.mark.octave
def test_snippet_tool_refuses_blocked_code():
    from migrator.repair import RepairContext, run_tool
    from migrator.verify import prepare_reference, verify_python
    ref = prepare_reference("x = 1;")
    v = verify_python(ref, "x = 1\n")
    ctx = RepairContext("x = 1;", "x = 1\n", "", ref, v, [])
    out = run_tool("run_python_snippet", {"code": "import subprocess"}, ctx)
    assert "not allowed" in out and "subprocess" in out
