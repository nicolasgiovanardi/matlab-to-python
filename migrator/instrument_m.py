"""Insert checkpoint calls into a MATLAB script (spec §7.2).

Why it is built this way:

* **Granularity = top-level statements.** After each statement at block depth 0 that assigns
  variables, we record those variables. A whole ``for/while/if/switch/try`` block counts as one
  statement: one recording after its ``end`` for everything assigned inside it. Recording
  inside loops would make the two programs' recordings depend on loop structure, which a
  correct translation is free to change (e.g. vectorising a loop).
* **Local functions: return values at each call.** Before every ``return`` and before the
  function's closing ``end``, the outputs the caller asked for (``nargout``) are recorded as
  ``fname#1``, ``fname#2``, ... That pins down a wrong helper function at the call that broke.
* **The tool instruments, never the LLM.** The model never sees these calls, so it can't fake
  them. The inserted code passes each value explicitly inside ``if exist(...)``. It never
  evaluates anything in the user's workspace, which would overwrite ``ans`` and change the
  reference results.
* **Function calls are sampled at user level.** Only calls made from the script's own code are
  recorded (not calls made inside ``fzero``/``ode45``), and only the first 200 per function, so
  long loops don't exhaust the recording.
* **Unsupported structure fails loudly.** Unbalanced blocks or functions without ``end`` raise
  ``InstrumentError``, and the pipeline then falls back to final-variable comparison instead of
  guessing.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from migrator.matlab_text import split_statements

MAX_CHECKPOINTS = 5000
MAX_CALLS_PER_FUNCTION = 200  # sample: outputs of the first N user-level calls of each local function


class InstrumentError(Exception):
    """The source has a structure the instrumenter does not support."""


@dataclass
class Site:
    id: int
    line: int
    end_line: int
    names: list[str] = field(default_factory=list)
    function: str | None = None


_HEADER = re.compile(r"function\s+(?:\[([^\]]*)\]\s*=\s*|([A-Za-z]\w*)\s*=\s*)?([A-Za-z]\w*)")


def _parse_header(code: str) -> tuple[str, list[str]]:
    m = _HEADER.match(code)
    if not m:
        raise InstrumentError(f"can't parse function header: {code!r}")
    if m.group(1) is not None:
        outs = re.findall(r"[A-Za-z]\w*", m.group(1))
    elif m.group(2):
        outs = [m.group(2)]
    else:
        outs = []
    return m.group(3), [o for o in outs if o != "varargout"]


def _record_vars(site: int, names: list[str]) -> list[str]:
    # The values are passed explicitly; `if exist(...)` doesn't touch `ans`, and the recorder
    # never evaluates anything in the caller's workspace (that would overwrite `ans`).
    return [f"if exist('{n}', 'var'), mmrec({site}, '{n}', {n}); end" for n in names]


def _record_outputs(site: int, fname: str, outs: list[str]) -> list[str]:
    lines = [f"if mmcall('{fname}')"]
    for i, o in enumerate(outs, 1):
        lines.append(f"  if max(1, nargout) >= {i} && exist('{o}', 'var'), mmrec({site}, '{fname}#{i}', {o}); end")
    lines.append("end")
    return lines


def instrument_matlab(src: str) -> tuple[str, list[Site]]:
    """Return (instrumented source, checkpoint sites). Raises InstrumentError on unsupported structure."""
    out: list[str] = []
    sites: list[Site] = []
    block: Site | None = None          # top-level block being accumulated
    func: tuple[str, list[str]] | None = None
    depth = 0

    def new_site(line, end_line, names, function=None) -> Site:
        site = Site(len(sites) + 1, line, end_line, list(names), function)
        sites.append(site)
        return site

    def fn_ckpt(line: int) -> None:
        name, outs = func
        if outs:
            site = new_site(line, line, outs, name)
            out.extend(_record_outputs(site.id, name, outs))

    for st in split_statements(src):
        stmt = st.text + st.sep
        word = st.stripped.split()[0] if st.stripped.split() else ""
        if st.kind == "close" and depth == 0:
            raise InstrumentError(f"line {st.line}: 'end' without an open block")

        if func is not None:                                  # ---- inside a local function
            if st.keyword == "function":
                raise InstrumentError(f"line {st.line}: nested or unterminated function")
            if st.kind == "close" and depth == 1:
                fn_ckpt(st.line)
                out.append(stmt)
                func, depth = None, 0
                continue
            if st.kind == "simple" and word.rstrip(";,") == "return":
                fn_ckpt(st.line)
            out.append(stmt)
            depth += {"open": 1, "close": -1}.get(st.kind, 0)
            continue

        if st.keyword == "function":                          # ---- function header
            if depth != 0:
                raise InstrumentError(f"line {st.line}: function inside a block")
            func = _parse_header(st.stripped)
            out.append(stmt)
            depth = 1
            continue

        out.append(stmt)                                      # ---- top-level script code
        if depth == 0 and st.kind == "simple":
            if st.assigns:
                site = new_site(st.line, st.line, st.assigns)
                out.extend(_record_vars(site.id, st.assigns))
        elif depth == 0 and st.kind == "open":
            block = Site(0, st.line, st.line, list(st.assigns))
        elif block is not None:
            for n in st.assigns:
                if n not in block.names:
                    block.names.append(n)
        depth += {"open": 1, "close": -1}.get(st.kind, 0)
        if depth == 0 and st.kind == "close" and block is not None:
            if block.names:
                site = new_site(block.line, st.line, block.names)
                out.extend(_record_vars(site.id, block.names))
            block = None

    if func is not None:
        raise InstrumentError(f"function '{func[0]}' has no closing 'end'")
    if depth != 0:
        raise InstrumentError("unterminated block (missing 'end')")
    return "\n".join(out) + "\n", sites


# Recorder files written next to the instrumented script.
# mmrec: record one value (skipping values a MAT file can't hold).
MMREC_M = """\
function mmrec(site, name, value)
  if mmok(value)
    mmckpt(site, name, value);
  end
end
"""

# mmok: true if the value can be saved to a MAT file (no function handles / objects anywhere inside).
MMOK_M = """\
function ok = mmok(v)
  ok = true;
  if is_function_handle(v) || isobject(v)
    ok = false;
  elseif iscell(v)
    for i = 1:numel(v)
      if ~mmok(v{i})
        ok = false; return;
      end
    end
  elseif isstruct(v)
    f = fieldnames(v);
    for k = 1:numel(v)
      for j = 1:numel(f)
        if ~mmok(v(k).(f{j}))
          ok = false; return;
        end
      end
    end
  end
end
"""

# mmcall: should this call of a local function be recorded? Only calls made by user code
# (prog.m: the script and its local functions), not calls made from inside library routines
# such as fzero or ode45, which evaluate the function at implementation-specific points.
# And only the first MAX_CALLS_PER_FUNCTION such calls of each function.
MMCALL_M = """\
function ok = mmcall(fname)
  persistent counts
  if isempty(counts)
    counts = struct();
  end
  ok = false;
  s = dbstack;
  for k = 3:numel(s)
    if isempty(regexp(s(k).file, '(prog|main)\\.m$', 'once'))
      return;
    end
  end
  if ~isfield(counts, fname)
    counts.(fname) = 0;
  end
  if counts.(fname) >= %CALLS%
    return;
  end
  counts.(fname) = counts.(fname) + 1;
  ok = true;
end
""".replace("%CALLS%", str(MAX_CALLS_PER_FUNCTION))

# mmckpt: persistent store. mmckpt(site, name, value) appends; mmckpt() returns everything.
MMCKPT_M = """\
function out = mmckpt(site, name, value)
  persistent rec_sites rec_names rec_values n truncated
  if isempty(n)
    n = 0; rec_sites = zeros(1, 0); rec_names = {}; rec_values = {}; truncated = false;
  end
  if nargin == 0
    out = struct();
    out.sites = rec_sites(1:n);
    out.names = rec_names(1:n);
    out.values = rec_values(1:n);
    out.truncated = truncated;
    return;
  end
  if n >= %MAX%
    truncated = true;
    return;
  end
  n = n + 1;
  rec_sites(n) = site;
  rec_names{n} = name;
  rec_values{n} = value;
end
""".replace("%MAX%", str(MAX_CHECKPOINTS))

# Script that writes the recordings to __ckpt.mat: one variable per checkpoint (c1..cN, so each
# value goes through the same loadmat path as workspace variables) plus a text index.
MMDUMP_M = """\
mmck__ = mmckpt();
mmS__ = struct();
mmidx__ = cell(1, numel(mmck__.names));
for mmi__ = 1:numel(mmck__.names)
  mmS__.(sprintf('c%d', mmi__)) = mmck__.values{mmi__};
  mmidx__{mmi__} = sprintf('%d\\t%s', mmck__.sites(mmi__), mmck__.names{mmi__});
end
mmS__.ckpt_index = strjoin(mmidx__, char(10));
mmS__.ckpt_truncated = double(mmck__.truncated);
save('-v7', '__ckpt.mat', '-struct', 'mmS__');
"""
