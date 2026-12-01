"""Compare a MATLAB workspace (from Octave) with a Python workspace, within numerical tolerance.

Why it is built this way:

* **MATLAB is the reference.** Only names that exist on the MATLAB side are checked. Extra
  Python helper variables are ignored, and a MATLAB variable missing in Python is a mismatch.
  A name that clashes with Python (``sum``, ``lambda``) is looked up with the ``_m`` suffix the
  translation prompt requires.
* **Normalise first, then compare.** ``loadmat`` and Python represent the same value in
  different ways: a 1x1 matrix becomes a scalar, a cell becomes a numpy object array, a
  logical becomes uint8 or int. ``normalize`` maps both sides onto one small vocabulary:
  ``str``, ``dict`` (struct), ``list`` (cell / struct array) and numeric ``ndarray``.
* **Shapes: forgiving about vectors, strict about matrices.** MATLAB has no 1-D arrays, so a
  1xN or Nx1 vector may match a 1-D numpy array (we compare after ``squeeze``). A 2-D matrix
  must keep its shape, and a transposed one gets its own label because it is a classic
  translation bug (row-major vs column-major).
* **Tolerance:** ``allclose(rtol=1e-6, atol=1e-9)`` with NaN == NaN. Different BLAS
  libraries and operation orders produce tiny float differences, so exact equality would
  report false failures.
* **Diagnoses, not just booleans.** Each mismatch says *what kind* it is (missing, type,
  shape, transposed, off_by_one, value), where the first bad element is, and how big the error
  is. That report is what the retry prompt (and, in Phase 2, the repair agent) acts on. An
  integer array that is off by exactly 1 everywhere is almost always 0- vs 1-based indexing.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from numbers import Number
from typing import Any, Literal

import numpy as np

RTOL, ATOL = 1e-6, 1e-9
MismatchKind = Literal["missing", "type", "shape", "transposed", "value", "off_by_one"]


@dataclass
class Mismatch:
    name: str
    kind: MismatchKind
    expected_desc: str
    got_desc: str
    max_abs_err: float | None = None
    max_rel_err: float | None = None
    first_bad_index: tuple | None = None
    preview: str = ""

    def describe(self) -> str:
        parts = [f"{self.name}: {self.kind} (expected {self.expected_desc}, got {self.got_desc})"]
        if self.first_bad_index is not None:
            parts.append(f"first differing index {self.first_bad_index} (0-based)")
        if self.max_abs_err is not None:
            parts.append(f"max abs err {self.max_abs_err:.3g}, max rel err {self.max_rel_err:.3g}")
        if self.preview:
            parts.append(self.preview)
        return "; ".join(parts)


@dataclass
class CompareReport:
    matched: list[str] = field(default_factory=list)
    mismatches: list[Mismatch] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.mismatches

    def summary(self, limit: int = 2000) -> str:
        total = len(self.matched) + len(self.mismatches)
        lines = [f"Matched {len(self.matched)}/{total} MATLAB variables."]
        if self.matched:
            lines.append("Matching: " + ", ".join(self.matched))
        if self.mismatches:
            lines.append("Mismatches:")
            lines += ["- " + m.describe() for m in self.mismatches]
        text = "\n".join(lines)
        return text if len(text) <= limit else text[: limit - 15] + "\n...(truncated)"


# --------------------------------------------------------------------------- normalisation

def _is_numeric_array(v: Any) -> bool:
    return isinstance(v, np.ndarray) and v.dtype.kind in "biufc"


def normalize(v: Any) -> Any:
    """Map a MATLAB-side or Python-side value onto str / dict / list / numeric ndarray."""
    if isinstance(v, (str, np.str_)):
        return str(v)
    if isinstance(v, dict):
        return {str(k): normalize(x) for k, x in v.items()}
    if isinstance(v, np.ndarray) and v.dtype.kind in "US":
        # A MATLAB char matrix: loadmat gives one (space-padded) string per row.
        # Rows become a list of strings without the padding MATLAB adds to equalise lengths.
        if v.ndim == 0:
            return str(v)
        return [str(x).rstrip(" ") for x in v.ravel()]
    if isinstance(v, np.ndarray) and v.dtype == object:
        return normalize(list(v.ravel(order="F")) if v.ndim > 1 else list(v))
    if isinstance(v, (list, tuple)):
        items = [normalize(x) for x in v]
        # A list of same-shaped numbers is a numeric array (Python list <-> MATLAB vector/cell of numbers).
        if all(_is_numeric_array(x) for x in items):
            if not items:
                return np.zeros((0,))
            if len({x.shape for x in items}) == 1:
                return np.array(items)
        return items
    if isinstance(v, (Number, np.generic, np.ndarray)):
        a = np.asarray(v)
        if a.dtype.kind in "biufc":
            return a
    return v  # unknown type: compared by type name only


def _desc(v: Any) -> str:
    if hasattr(v, "unsupported_type"):
        return f"unsupported Python value ({v.unsupported_type})"
    if isinstance(v, str):
        return f"str(len={len(v)})"
    if isinstance(v, dict):
        keys = ", ".join(list(v)[:6])
        return f"struct/dict{{{keys}}}"
    if isinstance(v, list):
        return f"cell/list(len={len(v)})"
    if isinstance(v, np.ndarray):
        return f"{v.dtype} {v.shape}"
    return type(v).__name__


def _short(v: Any, n: int = 80) -> str:
    if isinstance(v, np.generic):
        v = np.asarray(v)
    if isinstance(v, np.ndarray):
        s = np.array2string(v, threshold=8, edgeitems=3, precision=6, separator=",").replace("\n", "")
    else:
        s = repr(v)
    return s if len(s) <= n else s[: n - 3] + "..."


# --------------------------------------------------------------------------- comparison

def _compare_arrays(name: str, e: np.ndarray, g: np.ndarray, rtol: float, atol: float) -> Mismatch | None:
    es, gs = np.squeeze(e), np.squeeze(g)
    if es.size == 0 and gs.size == 0:
        return None
    if es.shape != gs.shape:
        kind = "transposed" if es.ndim == 2 and gs.shape == es.shape[::-1] else "shape"
        return Mismatch(name, kind, _desc(e), _desc(g), preview=f"expected {_short(e)} got {_short(g)}")
    dtype = complex if np.iscomplexobj(es) or np.iscomplexobj(gs) else float
    ef, gf = es.astype(dtype), gs.astype(dtype)
    close = np.isclose(ef, gf, rtol=rtol, atol=atol, equal_nan=True)
    if close.all():
        return None
    if ef.ndim == 2 and ef.shape[0] == ef.shape[1] and \
            np.allclose(ef, gf.T, rtol=rtol, atol=atol, equal_nan=True):
        return Mismatch(name, "transposed", _desc(e), _desc(g), preview=f"expected {_short(e)} got {_short(g)}")
    diff = ef - gf
    integral = np.isrealobj(diff) and np.all(np.isfinite(ef)) and np.all(np.isfinite(gf)) \
        and np.all(ef == np.round(ef)) and np.all(gf == np.round(gf))
    if integral and ef.size > 0 and (np.all(diff == 1) or np.all(diff == -1)):
        kind: MismatchKind = "off_by_one"
    else:
        kind = "value"
    abs_err = np.where(close, 0.0, np.abs(diff))
    abs_err = np.where(np.isnan(abs_err), np.inf, abs_err)
    with np.errstate(divide="ignore", invalid="ignore"):
        rel_err = np.where(close, 0.0, abs_err / np.abs(ef))
    rel_err = np.where(np.isnan(rel_err), np.inf, rel_err)
    first = tuple(int(i) for i in np.argwhere(~close)[0])
    where = f"at {first}: " if first else ""
    preview = f"{where}expected {_short(ef[first])} got {_short(gf[first])}"
    return Mismatch(name, kind, _desc(e), _desc(g), float(abs_err.max()), float(rel_err.max()), first,
                    preview[:200])


def _compare(name: str, e: Any, g: Any, rtol: float, atol: float) -> Mismatch | None:
    # A MATLAB 1x1 struct array or cell is the element itself (loadmat squeezes it), so a
    # one-element Python list matches that element.
    if isinstance(g, list) and len(g) == 1 and not isinstance(e, list) and not _is_numeric_array(e):
        g = g[0]
    if isinstance(e, str):
        if not isinstance(g, str):
            return Mismatch(name, "type", _desc(e), _desc(g))
        return None if e == g else Mismatch(name, "value", _desc(e), _desc(g),
                                            preview=f"expected {_short(e)} got {_short(g)}"[:200])
    if isinstance(e, dict):
        if not isinstance(g, dict):
            return Mismatch(name, "type", _desc(e), _desc(g))
        for k, ev in e.items():
            if k not in g:
                return Mismatch(f"{name}.{k}", "missing", _desc(ev), "absent")
            m = _compare(f"{name}.{k}", ev, g[k], rtol, atol)
            if m:
                return m
        return None
    if isinstance(e, list):
        if not isinstance(g, list):
            return Mismatch(name, "type", _desc(e), _desc(g))
        if len(e) != len(g):
            return Mismatch(name, "shape", _desc(e), _desc(g))
        for i, (ev, gv) in enumerate(zip(e, g)):
            m = _compare(f"{name}{{{i + 1}}}", ev, gv, rtol, atol)  # MATLAB-style 1-based cell index
            if m:
                return m
        return None
    if _is_numeric_array(e):
        if not _is_numeric_array(g):
            return Mismatch(name, "type", _desc(e), _desc(g))
        return _compare_arrays(name, e, g, rtol, atol)
    # Unknown type: never treat "same Python type" as a match, compare the values themselves.
    try:
        equal = type(e) is type(g) and bool(e == g)
    except Exception:
        equal = False
    return None if equal else Mismatch(name, "type", _desc(e), _desc(g))


def compare_values(name: str, expected: Any, got: Any, rtol: float = RTOL, atol: float = ATOL) -> Mismatch | None:
    """Compare one MATLAB value with one Python value. None means they match."""
    return _compare(name, normalize(expected), normalize(got), rtol, atol)


def compare_workspaces(expected: dict, got: dict, rtol: float = RTOL, atol: float = ATOL) -> CompareReport:
    """Compare every MATLAB variable with its Python counterpart (same name, or name + '_m')."""
    report = CompareReport()
    for name, ev in expected.items():
        key = name if name in got else f"{name}_m" if f"{name}_m" in got else None
        if key is None:
            report.mismatches.append(Mismatch(name, "missing", _desc(normalize(ev)), "absent in Python"))
            continue
        m = compare_values(name, ev, got[key], rtol, atol)
        if m:
            report.mismatches.append(m)
        else:
            report.matched.append(name)
    return report
