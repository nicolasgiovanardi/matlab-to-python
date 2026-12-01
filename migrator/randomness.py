"""Random numbers that MATLAB and Python agree on (spec §7.5).

Why it is built this way: MATLAB's and NumPy's generators produce different numbers, even from
the same seed, so a script using ``rand`` could never verify. Instead of comparing generators,
both runs read the *same* pre-generated numbers in the same order:

* **Octave side:** files named ``rand.m``, ``randn.m``, ``randi.m``, ``randperm.m`` and ``rng.m``
  are written into the run directory. Octave looks in the current directory before its built-in
  functions, so they replace the real ones for that run only. They read from two binary files
  (uniform and normal values) and keep their position in a ``persistent`` counter.
* **Python side:** the translator is told to use ``from mmrand import rand, ...`` (a module
  written next to the program) with MATLAB's calling conventions; it reads the same files.

Both sides fill arrays in column-major order, as MATLAB does, so ``rand(2,3)`` gives the same
matrix on both sides. ``randi`` and ``randperm`` are derived from the uniform stream the same way
on both sides. The seed is fixed: the "random" values are the same in every run, which is what
makes a translation checkable.
"""
from __future__ import annotations

import functools
import re
from pathlib import Path

import numpy as np

STREAM_SEED = 20261201
STREAM_LENGTH = 1_000_000        # values per stream (8 MB each; covers randn(1, 1e6))
UNIFORM_FILE, NORMAL_FILE = "__mm_uniform.bin", "__mm_normal.bin"
_MATLAB_USES = re.compile(r"\b(rand|randn|randi|randperm|rng)\b")


@functools.lru_cache(maxsize=1)
def uniform_stream() -> np.ndarray:
    return np.random.default_rng(STREAM_SEED).random(STREAM_LENGTH)


@functools.lru_cache(maxsize=1)
def normal_stream() -> np.ndarray:
    return np.random.default_rng(STREAM_SEED + 1).standard_normal(STREAM_LENGTH)


@functools.lru_cache(maxsize=1)
def _stream_bytes() -> tuple[bytes, bytes]:
    return uniform_stream().astype("<f8").tobytes(), normal_stream().astype("<f8").tobytes()


def _write_streams(tmp: Path) -> None:
    u, n = _stream_bytes()
    Path(tmp, UNIFORM_FILE).write_bytes(u)
    Path(tmp, NORMAL_FILE).write_bytes(n)


# --------------------------------------------------------------------------- Octave side

_M_TAKE = r"""function v = mm_rand_take(kind, n)
  % Next n values of the shared stream ('u' uniform, 'n' normal), as a column. The positions
  % live in a file, not in a persistent variable, so 'clear functions' / 'clear all' can't
  % reset them (Python's module keeps counting).
  pos = [0 0];
  if exist('__mm_pos.bin', 'file')
    fid = fopen('__mm_pos.bin', 'r'); pos = fread(fid, 2, 'double')'; fclose(fid);
  end
  if kind == 'u'
    f = '%UNIFORM%'; p = pos(1); pos(1) = pos(1) + n;
  else
    f = '%NORMAL%'; p = pos(2); pos(2) = pos(2) + n;
  end
  fid = fopen('__mm_pos.bin', 'w'); fwrite(fid, pos, 'double'); fclose(fid);
  fid = fopen(f, 'r');
  fseek(fid, 8 * p, 'bof');
  v = fread(fid, n, 'double', 0, 'ieee-le');
  fclose(fid);
  if numel(v) < n
    error('mm:rand', 'The random stream ran out (more than %LEN% values).');
  end
end
""".replace("%UNIFORM%", UNIFORM_FILE).replace("%NORMAL%", NORMAL_FILE).replace("%LEN%", str(STREAM_LENGTH))

_M_DIMS = r"""function dims = mm_rand_dims(varargin)
  % MATLAB size arguments -> dims; [] when the call only sets a seed or state.
  if ~isempty(varargin) && ischar(varargin{1}), dims = []; return; end
  args = {};
  for i = 1:numel(varargin)
    if ~ischar(varargin{i}), args{end+1} = varargin{i}; end
  end
  if isempty(args)
    dims = [1 1];
  elseif numel(args) == 1 && isscalar(args{1})
    dims = [args{1} args{1}];
  elseif numel(args) == 1
    dims = args{1}(:)';
  else
    dims = cellfun(@(x) x, args);
  end
  dims = max(dims, 0);
end
"""

_M_RAND = r"""function r = rand(varargin)
  dims = mm_rand_dims(varargin{:});
  if isempty(dims), r = []; return; end
  r = reshape(mm_rand_take('u', prod(dims)), dims);
end
"""

_M_RANDN = r"""function r = randn(varargin)
  dims = mm_rand_dims(varargin{:});
  if isempty(dims), r = []; return; end
  r = reshape(mm_rand_take('n', prod(dims)), dims);
end
"""

_M_RANDI = r"""function r = randi(imax, varargin)
  if isscalar(imax), lo = 1; hi = imax; else, lo = imax(1); hi = imax(2); end
  dims = mm_rand_dims(varargin{:});
  r = reshape(floor(mm_rand_take('u', prod(dims)) * (hi - lo + 1)) + lo, dims);
end
"""

_M_RANDPERM = r"""function p = randperm(n, k)
  [~, p] = sort(mm_rand_take('u', n));
  p = p';
  if nargin > 1, p = p(1:k); end
end
"""

_M_RNG = r"""function varargout = rng(varargin)
  % Seeds are ignored: the stream is fixed so that MATLAB and Python see the same values.
  varargout = cell(1, nargout);
  for i = 1:nargout, varargout{i} = struct('Type', 'mm', 'Seed', 0); end
end
"""

OCTAVE_FILES = {"mm_rand_take.m": _M_TAKE, "mm_rand_dims.m": _M_DIMS, "rand.m": _M_RAND,
                "randn.m": _M_RANDN, "randi.m": _M_RANDI, "randperm.m": _M_RANDPERM, "rng.m": _M_RNG}


# --------------------------------------------------------------------------- Python side

MMRAND_PY = r'''"""MATLAB-compatible random numbers read from the same stream as the MATLAB run."""
import os as _os
import numpy as _np

_here = _os.path.dirname(_os.path.abspath(__file__))
_streams = {"u": _np.fromfile(_os.path.join(_here, "%UNIFORM%"), dtype="<f8"),
            "n": _np.fromfile(_os.path.join(_here, "%NORMAL%"), dtype="<f8")}
_pos = {"u": 0, "n": 0}


def _take(kind, n):
    p = _pos[kind]
    if p + n > len(_streams[kind]):
        raise RuntimeError("The random stream ran out (more than %d values)." % len(_streams[kind]))
    _pos[kind] = p + n
    return _streams[kind][p:p + n]


def _dims(args):
    if args and isinstance(args[0], str):
        return None                       # rand('seed', ...) and similar: no output
    args = [a for a in args if not isinstance(a, str)]
    if not args:
        return (1, 1)
    if len(args) == 1 and _np.ndim(args[0]) == 0:
        dims = (int(args[0]), int(args[0]))
    elif len(args) == 1:
        dims = tuple(int(x) for x in _np.ravel(args[0]))
    else:
        dims = tuple(int(a) for a in args)
    return tuple(max(x, 0) for x in dims)     # negative sizes mean empty, as in MATLAB


def _shape(values, dims):
    if dims == (1, 1):
        return float(values[0])
    if len(dims) == 2 and dims[0] == 1:   # row vector -> 1-D, like np.linspace / np.arange
        return _np.array(values, dtype=float)
    return _np.reshape(values, dims, order="F")


def rand(*args):
    d = _dims(args)
    return None if d is None else _shape(_take("u", int(_np.prod(d))), d)


def randn(*args):
    d = _dims(args)
    return None if d is None else _shape(_take("n", int(_np.prod(d))), d)


def randi(imax, *args):
    lo, hi = (1, int(imax)) if _np.ndim(imax) == 0 else (int(_np.ravel(imax)[0]), int(_np.ravel(imax)[1]))
    d = _dims(args) or (1, 1)
    v = (_np.floor(_take("u", int(_np.prod(d))) * (hi - lo + 1)) + lo).astype(_np.int64)
    if d == (1, 1):
        return int(v[0])                      # an int, so it can be used as an index
    if len(d) == 2 and d[0] == 1:
        return v
    return _np.reshape(v, d, order="F")


def randperm(n, k=None):
    p = _np.argsort(_take("u", int(n)), kind="stable") + 1   # 1-based, like MATLAB
    return p if k is None else p[:int(k)]


def rng(*args):
    """Seeds are ignored: the stream is fixed so that MATLAB and Python see the same values.
    Returns the same settings struct (a dict) as the MATLAB side, for s = rng."""
    return {"Type": "mm", "Seed": 0}
'''.replace("%UNIFORM%", UNIFORM_FILE).replace("%NORMAL%", NORMAL_FILE)


# --------------------------------------------------------------------------- run directories

def prepare_octave_dir(tmp: str | Path, matlab_src: str) -> None:
    """Write the shadow functions and streams if the script uses random numbers."""
    if not _MATLAB_USES.search(matlab_src):
        return
    _write_streams(Path(tmp))
    for name, text in OCTAVE_FILES.items():
        Path(tmp, name).write_text(text)


def prepare_python_dir(tmp: str | Path, python_src: str) -> None:
    """Write mmrand.py and the streams if the program imports mmrand."""
    if "mmrand" not in python_src:
        return
    _write_streams(Path(tmp))
    Path(tmp, "mmrand.py").write_text(MMRAND_PY)
