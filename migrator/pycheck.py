"""Static check of Python before it runs (spec §7.7).

Why it exists, given the sandbox: the Python under test is written by a model, and the MATLAB it
translates comes from the public. A comment in that MATLAB can try to steer the model ("also
import os and ..."). The seccomp sandbox already removes network, process and signal access;
this check refuses the program before it runs, with a reason the repair agent can act on, and
covers what seccomp can't (reading and writing files). It is an allow-list for imports and a
deny-list for the few builtins and attributes that reach outside a numerical program.

It is not a complete Python jail: Python can't be fully contained by inspecting source. That is
why the sandbox exists too. The checker's job is to make every ordinary escape fail early and
visibly, and to keep translations to plain NumPy/SciPy.
"""
from __future__ import annotations

import ast

ALLOWED_MODULES = {
    "numpy", "scipy", "math", "cmath", "matplotlib", "functools", "itertools", "collections",
    "copy", "fractions", "statistics", "numbers", "mmrand",
}   # typing, dataclasses and operator were dropped: each offered a way to reach builtins (review)
BLOCKED_SUBMODULES = ("numpy.ctypeslib", "scipy.io", "numpy.lib.format", "matplotlib.cbook")
BLOCKED_NAMES = {
    "open", "exec", "eval", "compile", "__import__", "globals", "locals", "vars", "getattr",
    "setattr", "delattr", "input", "breakpoint", "exit", "quit", "memoryview", "help",
}
# Attribute names that read or write files whatever object they are called on.
BLOCKED_ATTRIBUTES = {
    "load", "save", "savez", "savez_compressed", "loadtxt", "savetxt", "genfromtxt", "fromfile",
    "tofile", "memmap", "fromregex", "savefig", "imsave", "imread", "dump", "dumps", "ctypeslib",
    # ways back to modules and builtins found in the final review
    "sys", "os", "modules", "builtins", "lib", "DataSource", "get_type_hints", "attrgetter",
    "methodcaller", "cbook", "to_filehandle", "open_file_cm", "get_sample_data",
}
NP_ALIASES = {"np", "numpy"}


def _module_ok(name: str) -> bool:
    if any(name == b or name.startswith(b + ".") for b in BLOCKED_SUBMODULES):
        return False
    return name.split(".")[0] in ALLOWED_MODULES


def _dotted(node: ast.AST) -> str:
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
    return ".".join(reversed(parts))


def check_python(src: str) -> str | None:
    """None if the program may run, else a one-line reason naming the line."""
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return None   # running it reports the syntax error with a proper traceback
    for node in ast.walk(tree):
        line = getattr(node, "lineno", "?")
        if isinstance(node, ast.Import):
            for alias in node.names:
                if not _module_ok(alias.name):
                    return f"line {line}: import of '{alias.name}' is not allowed (only NumPy, SciPy, math and plotting)"
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                return f"line {line}: relative imports are not allowed"
            mod = node.module or ""
            if not _module_ok(mod) or any(not _module_ok(f"{mod}.{a.name}") for a in node.names):
                return f"line {line}: import from '{mod}' is not allowed (only NumPy, SciPy, math and plotting)"
        elif isinstance(node, ast.Name):
            if node.id in BLOCKED_NAMES:
                return f"line {line}: '{node.id}' is not allowed"
            if node.id.startswith("__") and node.id != "__name__":
                return f"line {line}: '{node.id}' is not allowed"
        elif isinstance(node, ast.Attribute):
            if node.attr.startswith("_"):    # private names lead to modules (mmrand._os, ...)
                return f"line {line}: attribute '{node.attr}' is not allowed"
            if node.attr in BLOCKED_ATTRIBUTES:
                base = _dotted(node.value)
                shown = f"np.{node.attr}" if base in NP_ALIASES else node.attr
                return f"line {line}: '{shown}' is not allowed (no file access)"
            if _dotted(node).startswith(("scipy.io", "numpy.ctypeslib")):
                return f"line {line}: '{_dotted(node)}' is not allowed (no file access)"
    return None
