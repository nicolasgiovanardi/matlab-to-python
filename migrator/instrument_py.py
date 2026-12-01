"""Insert checkpoint calls into a Python translation, mirroring instrument_m (spec §7.2).

Why it is built this way:

* **Same granularity as the MATLAB side.** After each top-level statement that assigns names,
  record them. A compound statement (for/while/if/try/with/match) records, once and after it
  ends, the union of everything assigned inside it. Each top-level ``def`` is wrapped so its
  return values are recorded at every call (``f#1``, ``f#2``, ...).
* **"Assigns" includes in-place mutation.** MATLAB ``x(end+1) = v`` is an assignment, but its
  idiomatic translation ``x.append(v)`` is a method call. Any call used as a statement records
  its receiver and its variable arguments (``x.append(v)``, ``np.fill_diagonal(A, 0)``), so
  the k-th recording of ``x`` lines up on both sides. The recorder deep-copies values, so later
  in-place changes can't rewrite what was recorded.
* **Textual insertion, AST for structure.** The AST gives exact statement boundaries. The
  calls are inserted as new lines, so comments and formatting survive, and a line map turns
  traceback line numbers back into the model's original lines for feedback.
* **Anti-forgery.** Source that already mentions the recorder names is refused: the model must
  not be able to emit its own checkpoints.
"""
from __future__ import annotations

import ast
import re

from migrator.instrument_m import InstrumentError, Site

_FORGERY = re.compile(r"_mm_ckpt|mmckpt")


def _base_name(node: ast.AST) -> str | None:
    # x[0], x.a, *x, and also x.flatten()[0] (a write through a method call: usually into a copy,
    # recorded so that the comparison can show that x did not change)
    while isinstance(node, (ast.Subscript, ast.Attribute, ast.Starred, ast.Call)):
        node = node.func if isinstance(node, ast.Call) else node.value
    return node.id if isinstance(node, ast.Name) else None


class _Assigned(ast.NodeVisitor):
    def __init__(self):
        self.names: list[str] = []

    def add(self, name: str | None) -> None:
        if name and not name.startswith("_") and name not in self.names:
            self.names.append(name)

    # don't descend into nested scopes
    def visit_FunctionDef(self, node):
        pass

    visit_AsyncFunctionDef = visit_ClassDef = visit_Lambda = visit_FunctionDef

    def visit_Name(self, node):
        if isinstance(node.ctx, ast.Store):
            self.add(node.id)

    def visit_Subscript(self, node):
        if isinstance(node.ctx, ast.Store):
            self.add(_base_name(node))
        self.generic_visit(node)

    visit_Attribute = visit_Subscript

    def visit_Expr(self, node):
        # A call used as a statement may mutate its receiver or its arguments in place
        # (x.append(v), np.fill_diagonal(A, 0), np.copyto(x, y), rng.shuffle(v)). Recording
        # them is cheap and harmless: extra Python recordings are skipped by the alignment.
        call = node.value
        if isinstance(call, ast.Call):
            if isinstance(call.func, ast.Attribute):
                self.add(_base_name(call.func.value))
            for arg in call.args:
                if isinstance(arg, (ast.Name, ast.Subscript, ast.Attribute)):
                    self.add(_base_name(arg))
        self.generic_visit(node)


def assigned_names(stmt: ast.stmt) -> list[str]:
    v = _Assigned()
    v.visit(stmt)
    return v.names


def instrument_python(src: str, with_line_map: bool = False, nouts: dict[str, int] | None = None):
    """Return (instrumented source, sites) or, with with_line_map, (source, sites, line_map).

    line_map[i] is the original line number of instrumented line i+1. ``nouts`` maps MATLAB
    function names to their number of outputs: a one-output MATLAB function whose Python
    version returns a tuple (``return A.shape``) is recorded as a single value.
    """
    nouts = nouts or {}
    if _FORGERY.search(src):
        raise InstrumentError("the Python source must not reference the checkpoint recorder")
    try:
        tree = ast.parse(src)
    except SyntaxError as e:
        raise InstrumentError(f"Python syntax error at line {e.lineno}: {e.msg}") from e

    sites: list[Site] = []
    before: dict[int, list[str]] = {}   # original line -> lines inserted before it
    after: dict[int, list[str]] = {}    # original line -> lines inserted after it
    for stmt in tree.body:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            site = Site(len(sites) + 1, stmt.lineno, stmt.end_lineno, [], stmt.name)
            sites.append(site)
            first = min([d.lineno for d in stmt.decorator_list] + [stmt.lineno])
            indent = re.match(r"\s*", src.splitlines()[first - 1]).group(0)
            nout = nouts.get(stmt.name, nouts.get(stmt.name[:-2]) if stmt.name.endswith("_m") else None)
            before.setdefault(first, []).append(f"{indent}@_mm_ckpt_fn({site.id}, {stmt.name!r}, {nout!r})")
            continue
        if isinstance(stmt, (ast.ClassDef, ast.Import, ast.ImportFrom)):
            continue
        names = assigned_names(stmt)
        if names:
            site = Site(len(sites) + 1, stmt.lineno, stmt.end_lineno, names)
            sites.append(site)
            after.setdefault(stmt.end_lineno, []).append(f"_mm_ckpt({site.id}, {names!r})")

    out, line_map = [], []
    for i, line in enumerate(src.splitlines(), 1):
        for extra in before.get(i, []):
            out.append(extra)
            line_map.append(i)
        out.append(line)
        line_map.append(i)
        for extra in after.get(i, []):
            out.append(extra)
            line_map.append(i)
    code = "\n".join(out) + "\n"
    return (code, sites, line_map) if with_line_map else (code, sites)


def remap_traceback(tb: str | None, line_map: list[int]) -> str | None:
    """Rewrite 'File "prog.py", line N' references from instrumented to original line numbers."""
    if tb is None:
        return None

    def fix(m: re.Match) -> str:
        n = int(m.group(2))
        orig = line_map[n - 1] if 0 < n <= len(line_map) else n
        return f'{m.group(1)}{orig}'

    return re.sub(r'(File "prog\.py", line )(\d+)', fix, tb)
