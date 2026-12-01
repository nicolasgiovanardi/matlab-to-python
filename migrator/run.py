"""Run MATLAB (in GNU Octave) and Python programs and collect their final variables.

Why it is built this way:

* **Final workspace as the observable.** The pipeline compares *variables*, not printed
  output: printing formats differ between MATLAB and Python, values don't. Octave dumps its
  workspace with ``save -v7`` (a MAT file, read by ``scipy.io.loadmat``). The file is compressed,
  so its uncompressed size is counted before loading (``_mat_too_big``): a few KB of zeros could
  otherwise make the server allocate gigabytes. Python dumps its
  globals to JSON + ``.npz``.
* **No pickle across the process boundary.** The Python program under test is untrusted
  (LLM-written, or user-supplied on the public demo). Unpickling a file it could tamper with
  would run its code in *this* process, which holds the API key. JSON + ``np.load(allow_pickle=False)``
  are data-only formats.
* **Isolation per run (Phase 1 level).** Every run gets a fresh temp dir as its working dir *and*
  as ``HOME`` (so Octave doesn't write history/config into the user's home), a minimal
  environment (the API key is not inherited through ``env``), a wall-clock timeout that kills
  the process group, and resource limits (address space, output file size).
  On top of that, children run under a seccomp filter (``migrator.sandbox``: no network, no
  signals or tracing of other processes, and for Python no new programs or processes) and a
  CPU-time limit. With ``MM_REQUIRE_SANDBOX=1`` (the public Space) a run is refused when the
  filter can't be installed, instead of running unprotected. What remains possible is reading
  files the user account can read; the deployed container holds only the app's code.
* **Local functions are hoisted for Octave.** MATLAB requires script-local functions at the
  end of the file. Octave defines a script's functions only when execution reaches them, so a
  call that comes before the definition fails. We move the function block to the top and
  prefix ``1;``, which tells Octave the file is a script, not a function file.
"""
from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import numpy as np
import scipy.io

from migrator import randomness, sandbox
from migrator.config import octave_bin
from migrator.instrument_m import (MAX_CALLS_PER_FUNCTION, MAX_CHECKPOINTS, MMCALL_M, MMCKPT_M,
                                   MMDUMP_M, MMOK_M, MMREC_M)
from migrator.matlab_text import split_statements, strip_comments_and_strings

MAX_OUTPUT_CHARS = 20_000
_MEM_LIMIT_PYTHON = 512 << 20  # 512 MB address space (spec §7.7)
_MEM_LIMIT_OCTAVE = 4 << 30  # Octave maps many shared libraries; 1 GB is not enough to start
_FILE_SIZE_LIMIT = 50 << 20  # 50 MB per written file (caps runaway prints)
_CPU_LIMIT = 10              # seconds of CPU time per child (spec §7.7)
_SANDBOX_SRC = Path(sandbox.__file__).read_text()


@dataclass
class RunResult:
    ok: bool
    status: Literal["ok", "error", "timeout", "blocked"]
    variables: dict[str, Any] = field(default_factory=dict)
    stdout: str = ""
    stderr: str = ""
    error: str | None = None
    traceback: str | None = None
    elapsed: float = 0.0
    checkpoints: list["Checkpoint"] | None = None   # only when run with checkpoints=True
    truncated: bool = False                         # recording stopped at MAX_CHECKPOINTS


@dataclass(frozen=True)
class Unsupported:
    """A Python value the runner can't send back (None, a set, an object...); compared as a type mismatch."""
    unsupported_type: str


@dataclass
class Checkpoint:
    name: str    # variable name, or 'fname#i' for the i-th output of local function fname
    site: int    # Site.id from the instrumenter
    value: Any


# --------------------------------------------------------------------------- helpers

_FUNCTION_LINE = re.compile(r"^[ \t]*function\b", re.MULTILINE)


def hoist_local_functions(matlab_src: str) -> str:
    """Move the trailing block of local functions to the top of the script (see module docstring).

    The search runs on the source with comments and strings blanked (same line structure), so a
    'function' word inside a %{ ... %} header or a string doesn't count.
    """
    m = _FUNCTION_LINE.search(strip_comments_and_strings(matlab_src))
    if not m:
        return matlab_src
    lines = matlab_src.splitlines(keepends=True)
    split = strip_comments_and_strings(matlab_src)[: m.start()].count("\n")
    body, functions = "".join(lines[:split]), "".join(lines[split:])
    return "1;\n" + functions.rstrip() + "\n\n" + body


def _clean_env(tmp: str) -> dict[str, str]:
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "LANG": os.environ.get("LANG", "C.UTF-8"),
        "HOME": tmp,
        "MPLBACKEND": "Agg",
        "OPENBLAS_NUM_THREADS": "1",
        "OMP_NUM_THREADS": "1",
    }
    if "OCTAVE_HOME" in os.environ:
        env["OCTAVE_HOME"] = os.environ["OCTAVE_HOME"]
    return env


def _limits(mem_bytes: int):
    def apply():
        if sys.platform.startswith("linux"):
            import resource

            resource.setrlimit(resource.RLIMIT_AS, (mem_bytes, mem_bytes))
            resource.setrlimit(resource.RLIMIT_FSIZE, (_FILE_SIZE_LIMIT, _FILE_SIZE_LIMIT))
            resource.setrlimit(resource.RLIMIT_CPU, (_CPU_LIMIT, _CPU_LIMIT + 1))

    return apply


def _sandbox_required() -> bool:
    return os.environ.get("MM_REQUIRE_SANDBOX") == "1"


def _refused(lang: str) -> "RunResult":
    return RunResult(False, "error", error=f"Sandbox unavailable: refusing to run {lang} code "
                                           "without it (MM_REQUIRE_SANDBOX=1).")


def _limit_result(status: str, lang: str, timeout: float, stdout: str, stderr: str,
                  elapsed: float) -> "RunResult | None":
    if status == "timeout":
        msg = f"{lang} timed out after {timeout:g} s"
    elif status == "cpu":
        msg = f"{lang} exceeded the {_CPU_LIMIT} s CPU time limit"
    elif status == "fsize":
        msg = f"{lang} output exceeded the {_FILE_SIZE_LIMIT >> 20} MB limit"
    elif status == "nosandbox":
        return _refused(lang)
    else:
        return None
    return RunResult(False, "timeout", stdout=stdout, stderr=stderr, error=msg, elapsed=elapsed)


def _mat_too_big(path: Path, limit: int = _FILE_SIZE_LIMIT) -> bool:
    """True if the MAT v7 file would take more than ``limit`` bytes once decompressed.

    Walks the top-level data elements; compressed ones (miCOMPRESSED, type 15) are inflated in
    1 MB steps and only counted, so the check itself never holds more than a step in memory."""
    import struct
    import zlib
    data = path.read_bytes()
    endian = "<" if data[126:128] == b"IM" else ">"
    total, off = 0, 128
    while off + 8 <= len(data):
        mtype, nbytes = struct.unpack(endian + "II", data[off:off + 8])
        off += 8
        if mtype == 15:
            d, chunk = zlib.decompressobj(), data[off:off + nbytes]
            while chunk:
                total += len(d.decompress(chunk, 1 << 20))
                if total > limit:
                    return True
                chunk = d.unconsumed_tail
        else:
            total += nbytes
        if total > limit:
            return True
        off += nbytes if mtype == 15 else (nbytes + 7) // 8 * 8
    return False


def _read_capped(path: Path) -> str:
    if not path.exists():
        return ""
    with open(path, "r", errors="replace") as f:
        return f.read(MAX_OUTPUT_CHARS)


def _execute(cmd: list[str], tmp: str, timeout: float, mem_bytes: int) -> tuple[str, str, str, float]:
    """Run cmd in tmp. Returns (status, stdout, stderr, elapsed); status is 'done' or 'timeout'."""
    out_path, err_path = Path(tmp, "__stdout.txt"), Path(tmp, "__stderr.txt")
    start = time.monotonic()
    with open(out_path, "wb") as out, open(err_path, "wb") as err:
        proc = subprocess.Popen(
            cmd, cwd=tmp, env=_clean_env(tmp), stdin=subprocess.DEVNULL, stdout=out, stderr=err,
            preexec_fn=_limits(mem_bytes), start_new_session=True,
        )
        try:
            proc.wait(timeout=timeout)
            status = "cpu" if proc.returncode in (-signal.SIGXCPU, -signal.SIGKILL) else "done"
            if proc.returncode == -signal.SIGXFSZ:   # Octave is killed at the file-size limit
                status = "fsize"
            if proc.returncode == 97 and b"Sandbox unavailable" in Path(err_path).read_bytes():
                status = "nosandbox"
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)  # kill the whole group (e.g. gnuplot children)
            proc.wait()
            status = "timeout"
    return status, _read_capped(out_path), _read_capped(err_path), time.monotonic() - start


def _last_line(text: str) -> str:
    lines = [ln for ln in text.strip().splitlines() if ln.strip()]
    return lines[-1].strip() if lines else ""


# --------------------------------------------------------------------------- Octave

# Function handles and objects can't be written to a MAT file (save fails on them), and the
# Python side skips functions too, so they are dropped before saving. The save is inside the
# try so that any failure is reported with its real message.
_OCTAVE_MAIN = """\
set(0, 'defaultfigurevisible', 'off');
try
  prog;
  clear ans;
  __names = who;
  for __k = 1:numel(__names)
    __val = eval(__names{__k});
    if ~mmok(__val)
      clear(__names{__k});
    end
  end
  clear __names __k __val;
  %CLEARCATCH%
  save('-v7', '__out.mat');
  %DUMP%
catch __e
  %DUMP%
  __f = fopen('__err.txt', 'w'); fprintf(__f, '%s', __e.message); fclose(__f); exit(1);
end
"""


def _catch_variables(matlab_src: str) -> list[str]:
    """Identifiers bound by `catch err`. Python deletes them after the except clause, so they
    are left out of the final workspace (they also hold run-specific stack paths)."""
    names = []
    for st in split_statements(matlab_src):
        if st.keyword == "catch":
            m = re.match(r"catch\s+([A-Za-z]\w*)", st.stripped)
            if m and m.group(1) not in names:
                names.append(m.group(1))
    return names


def _load_octave_checkpoints(path: Path) -> tuple[list[Checkpoint], bool]:
    raw = scipy.io.loadmat(path, squeeze_me=True, simplify_cells=True)
    index = raw.get("ckpt_index", "")
    index = index if isinstance(index, str) else ""
    out = []
    for i, line in enumerate(index.split("\n") if index else [], 1):
        site, name = line.split("\t", 1)
        out.append(Checkpoint(name, int(site), raw[f"c{i}"]))
    return out, bool(raw.get("ckpt_truncated", 0))


def run_octave(matlab_src: str, timeout: float = 10.0, checkpoints: bool = False) -> RunResult:
    """Run a MATLAB script in Octave and return its final workspace (raw loadmat values).

    With checkpoints=True the source must already be instrumented (instrument_matlab). The
    recordings are returned even if the script fails halfway.
    """
    use_sandbox = sandbox.available()
    if _sandbox_required() and not use_sandbox:
        return _refused("Octave")
    with tempfile.TemporaryDirectory(prefix="mm_oct_") as tmp:
        Path(tmp, "prog.m").write_text(hoist_local_functions(matlab_src))
        randomness.prepare_octave_dir(tmp, matlab_src)
        catch_vars = _catch_variables(matlab_src)
        main = _OCTAVE_MAIN.replace("%DUMP%", "mmdump;" if checkpoints else "")
        main = main.replace("%CLEARCATCH%", f"clear {' '.join(catch_vars)};" if catch_vars else "")
        Path(tmp, "main.m").write_text(main)
        Path(tmp, "mmok.m").write_text(MMOK_M)
        if checkpoints:
            for fname, text in (("mmckpt.m", MMCKPT_M), ("mmdump.m", MMDUMP_M),
                                ("mmrec.m", MMREC_M), ("mmcall.m", MMCALL_M)):
                Path(tmp, fname).write_text(text)
        cmd = [octave_bin(), "--norc", "--quiet", "--no-history", "--no-gui", "main.m"]
        if use_sandbox:   # a launcher installs the filter, then execs Octave
            # Passed with -c, not written to the run dir: run dirs share one user, so another
            # run's code could overwrite a file there before it executes (review follow-up).
            cmd = [sys.executable, "-I", "-c", _SANDBOX_SRC, "exec", os.path.abspath(cmd[0])] + cmd[1:]
        status, stdout, stderr, elapsed = _execute(cmd, tmp, timeout, _MEM_LIMIT_OCTAVE)
        limited = _limit_result(status, "Octave", timeout, stdout, stderr, elapsed)
        if limited:
            return limited
        too_big = f"Octave output exceeded the {_FILE_SIZE_LIMIT >> 20} MB limit"
        ckpts, truncated = None, False
        if checkpoints:
            ck_path = Path(tmp, "__ckpt.mat")
            try:   # a save cut off at the size limit leaves a damaged file
                if ck_path.exists() and not _mat_too_big(ck_path):
                    ckpts, truncated = _load_octave_checkpoints(ck_path)
            except (OSError, ValueError, TypeError):
                ckpts, truncated = None, False
        out, err_file = Path(tmp, "__out.mat"), Path(tmp, "__err.txt")
        if not out.exists() or err_file.exists():
            msg = err_file.read_text(errors="replace") if err_file.exists() else _last_line(stderr)
            if out.exists() and out.stat().st_size >= _FILE_SIZE_LIMIT:
                msg = too_big
            return RunResult(False, "error", stdout=stdout, stderr=stderr,
                             error=msg or "Octave failed without an error message", elapsed=elapsed,
                             checkpoints=ckpts, truncated=truncated)
        try:
            if _mat_too_big(out):
                return RunResult(False, "error", stdout=stdout, stderr=stderr, error=too_big,
                                 elapsed=elapsed, checkpoints=ckpts, truncated=truncated)
            raw = scipy.io.loadmat(out, squeeze_me=True, simplify_cells=True)
        except (OSError, ValueError, TypeError) as e:
            msg = too_big if out.stat().st_size >= _FILE_SIZE_LIMIT else f"Octave output could not be read ({e})"
            return RunResult(False, "error", stdout=stdout, stderr=stderr, error=msg, elapsed=elapsed,
                             checkpoints=ckpts, truncated=truncated)
        variables = {k: v for k, v in raw.items() if not k.startswith("__")}
        return RunResult(True, "ok", variables, stdout, stderr, elapsed=elapsed,
                         checkpoints=ckpts, truncated=truncated)


# --------------------------------------------------------------------------- Python

# Runs inside the child process. Encodes globals as a tagged JSON tree; arrays go to an .npz.
_PY_RUNNER = r'''
import copy, functools, json, sys, traceback, types
import numpy as np

MAX_CHECKPOINTS = %MAX%
MAX_CALLS = %CALLS%
RUNNER = "<string>"   # this runner is passed with -c, never as a file
call_counts = {}
g = {"__name__": "__main__", "__file__": "prog.py"}
records, truncated = [], [False]
skip = (types.ModuleType, types.FunctionType, types.BuiltinFunctionType, type)


def _rec(site, name, value):
    if callable(value) or isinstance(value, skip):
        return
    if len(records) >= MAX_CHECKPOINTS:
        truncated[0] = True
        return
    try:
        records.append((name, site, copy.deepcopy(value)))
    except Exception:
        pass


def _mm_ckpt(site, names):
    for n in names:
        if n in g:
            _rec(site, n, g[n])


def _called_by_user_code(frame):
    # Walk up the stack: only prog.py frames (and our own wrappers) may sit between this call
    # and the top-level script. A library frame (scipy.optimize, ...) means "not a user call".
    while frame is not None:
        code = frame.f_code
        if code.co_filename == "prog.py" or code.co_name == "_mm_wrapper":
            frame = frame.f_back
            continue
        return code.co_filename == RUNNER
    return False


def _mm_ckpt_fn(site, fname, nout=None):
    def deco(f):
        @functools.wraps(f)
        def _mm_wrapper(*args, **kwargs):
            r = f(*args, **kwargs)
            if call_counts.get(fname, 0) < MAX_CALLS and _called_by_user_code(sys._getframe(1)):
                call_counts[fname] = call_counts.get(fname, 0) + 1
                if isinstance(r, tuple) and nout != 1:
                    for i, x in enumerate(r, 1):
                        _rec(site, "%s#%d" % (fname, i), x)
                else:
                    _rec(site, fname + "#1", r)
            return r
        return _mm_wrapper
    return deco


g["_mm_ckpt"], g["_mm_ckpt_fn"] = _mm_ckpt, _mm_ckpt_fn


def make_encoder(arrays):
    def enc(v):
        if isinstance(v, str):
            return {"t": "str", "v": v}
        if isinstance(v, dict):
            return {"t": "dict", "v": {str(k): enc(x) for k, x in v.items()}}
        if isinstance(v, (list, tuple)):
            return {"t": "list", "v": [enc(x) for x in v]}
        a = np.asarray(v)
        if a.dtype == object:
            return enc(a.tolist())
        if a.dtype.kind not in "biufc":
            raise TypeError("unsupported")
        key = "a%d" % len(arrays)
        arrays[key] = a
        return {"t": "nd", "k": key}
    return enc


def safe_encode(enc, arrays, v):
    n = len(arrays)
    try:
        return enc(v)
    except Exception:
        for extra in list(arrays)[n:]:
            del arrays[extra]
        return {"t": "unsupported", "type": type(v).__name__}


def dump_checkpoints():
    if not records and not truncated[0]:
        return
    arrays = {}
    enc = make_encoder(arrays)
    out = []
    for name, site, value in records:
        out.append([name, site, safe_encode(enc, arrays, value)])
    with open("__ckpt.json", "w") as f:
        json.dump({"truncated": truncated[0], "records": out}, f)
    np.savez("__ckpt.npz", **arrays)


# Sandbox: installed here, after our own imports and before any user code runs.
import os
sys.path.append(os.getcwd())   # -I leaves the run dir off sys.path; appended, so it can't shadow modules
_mode = sys.argv[1] if len(sys.argv) > 1 else "off"
if _mode != "off":
    import types as _types
    _mm_sandbox = _types.ModuleType("_mm_sandbox")
    exec(compile(%SANDBOX%, "_mm_sandbox", "exec"), _mm_sandbox.__dict__)
    try:
        _mm_sandbox.apply(no_exec=True)
    except _mm_sandbox.SandboxError as e:
        if _mode == "required":
            sys.stderr.write(f"Sandbox unavailable: {e}\n")
            sys.exit(97)

error = None
try:
    with open("prog.py") as f:
        exec(compile(f.read(), "prog.py", "exec"), g)
except SystemExit as e:
    if e.code not in (None, 0):
        error = traceback.format_exc()
except BaseException:
    error = traceback.format_exc()

dump_checkpoints()
if error is not None:
    with open("__err.txt", "w") as f:
        f.write(error)
    sys.exit(1)

arrays = {}
enc = make_encoder(arrays)
out = {}
for k, v in list(g.items()):
    if k.startswith("_") or isinstance(v, skip):
        continue
    out[k] = safe_encode(enc, arrays, v)
with open("__out.json", "w") as f:
    json.dump(out, f)
np.savez("__out.npz", **arrays)
'''.replace("%SANDBOX%", repr(_SANDBOX_SRC)).replace("%MAX%", str(4 * MAX_CHECKPOINTS)).replace("%CALLS%", str(MAX_CALLS_PER_FUNCTION))


def _load_python_checkpoints(tmp: str) -> tuple[list[Checkpoint], bool]:
    jpath, npath = Path(tmp, "__ckpt.json"), Path(tmp, "__ckpt.npz")
    if not (jpath.exists() and npath.exists()):
        return [], False
    data = json.loads(jpath.read_text())
    with np.load(npath, allow_pickle=False) as npz:
        arrays = {k: npz[k] for k in npz.files}
    return [Checkpoint(n, int(site), _decode(node, arrays)) for n, site, node in data["records"]], \
        bool(data["truncated"])


def _decode(node: dict, arrays) -> Any:
    t = node["t"]
    if t == "str":
        return node["v"]
    if t == "dict":
        return {k: _decode(x, arrays) for k, x in node["v"].items()}
    if t == "list":
        return [_decode(x, arrays) for x in node["v"]]
    if t == "nd":
        return arrays[node["k"]]
    if t == "unsupported":
        return Unsupported(node["type"])
    raise ValueError(f"unknown node type {t!r}")


def run_python(python_src: str, timeout: float = 10.0, checkpoints: bool = False) -> RunResult:
    """Run a Python script and return its final globals (no modules/functions/_private names).

    With checkpoints=True the source is expected to be instrumented (instrument_python); the
    recordings are returned even if the script crashes halfway.
    """
    use_sandbox = sandbox.available()
    if _sandbox_required() and not use_sandbox:
        return _refused("Python")
    with tempfile.TemporaryDirectory(prefix="mm_py_") as tmp:
        Path(tmp, "prog.py").write_text(python_src)
        randomness.prepare_python_dir(tmp, python_src)
        mode = "required" if _sandbox_required() else ("on" if use_sandbox else "off")
        cmd = [sys.executable, "-I", "-c", _PY_RUNNER, mode]   # the runner never touches the run dir
        status, stdout, stderr, elapsed = _execute(cmd, tmp, timeout, _MEM_LIMIT_PYTHON)
        limited = _limit_result(status, "Python", timeout, stdout, stderr, elapsed)
        if limited:
            return limited
        ckpts, truncated = _load_python_checkpoints(tmp) if checkpoints else (None, False)
        json_path, npz_path = Path(tmp, "__out.json"), Path(tmp, "__out.npz")
        if not (json_path.exists() and npz_path.exists()):
            err_file = Path(tmp, "__err.txt")
            tb = err_file.read_text(errors="replace")[:MAX_OUTPUT_CHARS] if err_file.exists() else stderr
            error = _last_line(tb) or "Python failed without an error message"
            if "File too large" in tb:
                error = f"Output limit exceeded: the program printed more than {_FILE_SIZE_LIMIT >> 20} MB"
            return RunResult(False, "error", stdout=stdout, stderr=stderr,
                             error=error,
                             traceback=tb, elapsed=elapsed, checkpoints=ckpts, truncated=truncated)
        tree = json.loads(json_path.read_text())
        with np.load(npz_path, allow_pickle=False) as npz:
            arrays = {k: npz[k] for k in npz.files}
        variables = {k: _decode(v, arrays) for k, v in tree.items()}
        return RunResult(True, "ok", variables, stdout, stderr, elapsed=elapsed,
                         checkpoints=ckpts, truncated=truncated)
