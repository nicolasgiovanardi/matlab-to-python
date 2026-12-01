# Phase 2a — Checkpoint Verification Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans (the user chose native execution). Steps use checkbox (`- [ ]`) syntax. No git operations: the user commits at the end, so the commit steps are replaced by ledger lines in `.superpowers/progress.md`.

**Goal:** Instrument both programs so they record intermediate variables, align the two recordings, find the **first divergent checkpoint**, and turn that into the spec's real "Verified" verdict, all without the LLM. The repair agent (Phase 2b, needs the API) builds on top.

**Architecture:** `matlab_text.py` gains a small MATLAB statement splitter. `instrument_m.py` uses it to insert `mmckpt(...)` calls. `instrument_py.py` does the same through the Python AST. The runners collect the recordings, even when the program crashes halfway. `checkpoints.py` aligns them and reports per-checkpoint status and the first divergence. The pipeline switches its verdict to checkpoint level. Hand-written reference translations of the 15 benchmark scripts prove the whole chain end to end.

**Tech Stack:** as Phase 1 (Python ≥3.11, numpy, scipy, Octave 10 via `OCTAVE_BIN`); `ast` from the standard library.

**Spec:** `docs/superpowers/specs/2026-12-01-matlab-migration-agent-design.md` (§7.2 checkpoints, §7.3 comparison, §4 anti-goals). Builds on the Phase 1 plan and code.

## Global Constraints

- Checkpoint granularity (spec §7.2): after each top-level statement that assigns variables. For a `for/while/if/switch/try` block, one checkpoint after the block ends, covering every variable assigned inside it. In local functions, only the return values at each call.
- Alignment key: (variable name, k-th recording of that name). A MATLAB name `n` maps to the Python `n`, else to `n_m`.
- Instrumentation is done by the tool only. Python source that already mentions `_mm_ckpt` or `mmckpt` is refused, so the model can't fake checkpoints.
- "Verified" = every MATLAB checkpoint matched **and** the final workspace matched (spec §4).
- At most 5,000 recordings per run on each side; beyond that, recording stops and the run is marked `truncated`.
- Tolerances as Phase 1 (`rtol=1e-6`, `atol=1e-9`).
- No git commands. Never read `.env` or dump the environment.

## Review Focus

1. **A Python translation that splits one MATLAB assignment into several** (`x = ...; x = x.reshape(...)`). Expected: no false mismatch. MATLAB's k-th value of `x` may match any later Python recording of `x`, in order (monotonic subsequence). Pinned in Task 4.
2. **A crash halfway through.** Expected: the checkpoints recorded before the crash are still compared, so the first divergence (or "matched up to line N, then crashed") is reported. Pinned in Tasks 2, 3 and 4.
3. **MATLAB syntax the splitter can't handle** (an unterminated function, unbalanced `end`). Expected: `InstrumentError`, and the pipeline falls back to final-only comparison with verdict `verified_final_only` at best. It never crashes and never claims "verified". Pinned in Tasks 2 and 6.
4. **Python mutating in place** (`x.append(v)` for MATLAB `x(end+1) = v`, `a[2] = 0`). Expected: counted as a recording of `x`/`a`, so the occurrences stay aligned. Recorded values are deep-copied, so later mutation can't rewrite history. Pinned in Task 3.
5. **Single-line blocks and commas** (`if a, b = 1; end`, `x = [1, 2]; y = 3`). Expected: split correctly, with checkpoints only at depth 0. Pinned in Task 1.

---

### Task 1: MATLAB statement splitter (`migrator/matlab_text.py`)

**Interfaces — Produces:**
```python
@dataclass
class Statement:
    text: str            # original text of the statement (continuations joined, no trailing comment)
    sep: str             # ';', ',' or ''
    line: int            # 1-based line of its first character in the original source
    depth_before: int    # block depth before this statement
    kind: Literal["open", "mid", "close", "simple"]   # open: if/for/while/switch/try/function, mid: else/elseif/case/otherwise/catch
    keyword: str | None  # 'for', 'function', 'end', ...
    assigns: list[str]   # base variable names this statement assigns (for-loop variable included)

def split_statements(src: str) -> list[Statement]
def assigned_names(stmt_stripped: str) -> list[str]
```
- Tests (`tests/test_matlab_text.py`): `a = 1; b = 2` gives 2 statements; `x = [1, 2]; y = 3` gives 2; `if a, b = 1; end` gives open, simple, close; `x(end) = 3` is not a close; `endpoint = 4` is simple; continuation `y = 1 + ...\n 2;` is one statement with line 1; `[m, ~, s] = f(x)` assigns `['m', 's']`; `x(x == 3) = 0` assigns `['x']`; `s.a.b = 1` assigns `['s']`; `c{2} = 'a'` assigns `['c']`; `if x == 1` assigns `[]`; `for k = 1:n` assigns `['k']`; `y <= 3` assigns `[]`; a statement inside a string (`s = 'a; b = 2'`) is not split; a block comment is ignored; `function [a, b] = f(x)` is open with keyword `function`.

### Task 2: MATLAB instrumentation + Octave collection (`migrator/instrument_m.py`, `migrator/run.py`)

**Interfaces — Produces:**
```python
@dataclass
class Site:
    id: int
    line: int                    # original MATLAB line (block: line of the opening statement)
    end_line: int
    names: list[str]             # variables recorded (or function output names)
    function: str | None         # set for function-return sites

class InstrumentError(Exception): ...

def instrument_matlab(src: str) -> tuple[str, list[Site]]
MMCKPT_M: str                     # source of mmckpt.m

@dataclass
class Checkpoint:
    name: str        # variable name, or 'fname#i' for the i-th output of local function fname
    site: int
    value: Any

# run.py: RunResult gains
    checkpoints: list[Checkpoint] | None = None
    truncated: bool = False
def run_octave(matlab_src, timeout=10.0, checkpoints: bool = False) -> RunResult
def run_python(python_src, timeout=10.0, checkpoints: bool = False) -> RunResult
```
- Top-level: after each depth-0 statement that assigns, and after each block that closes back to depth 0 (with the union of the block's assignments, in first-seen order), emit `mmckpt(<site>, {'a','b'});`. Inside a function: before every `return` and before the function's closing `end`, emit `mmckpt(<site>, {'o1','o2'}, '<fname>', nargout);`. Outputs beyond `max(1, nargout)`, or not defined, are skipped. Unbalanced blocks or an unterminated function raise `InstrumentError`.
- `mmckpt.m` reads the variables with `evalin('caller', ...)` after an `exist(..., 'var')` check. It skips function handles and objects, keeps up to 5,000 recordings in a persistent store, and `mmckpt()` with no arguments returns them. The Octave wrapper dumps them to `__ckpt.mat` (variables `c1..cN` plus `ckpt_index` = newline-joined `"site\tname"`) on success **and** in the `catch`.
- Tests: instrumented `x = 1; y = x + 1;` records `[('x',1),('y',2)]`; a loop records once after the block; an `if/else` records the union; a function `[m, s] = f(x)` called twice with nargout 2 records `f#1, f#2` twice; `nargout` 1 records only `f#1`; a crash after `x = 1;` still returns the `x` checkpoint with `ok=False`; unbalanced `end` raises `InstrumentError`; a 6,000-iteration recursion gives `truncated=True`.

### Task 3: Python instrumentation + collection (`migrator/instrument_py.py`, `migrator/run.py`)

**Interfaces — Produces:**
```python
def instrument_python(src: str) -> tuple[str, list[Site]]   # Site.line = python line
```
- An AST transform of the module body. After each top-level statement that assigns names, add `_mm_ckpt(<site>, ['a','b'])`. Assignments count: `Assign/AugAssign/AnnAssign` targets (base name of a subscript or attribute), `for` targets, `with ... as`, walrus, and mutator method calls used as statements (`append, extend, insert, pop, remove, sort, reverse, fill, update, clear, setdefault, resize, put`) and `np.copyto(x, ...)`. Compound statements record the union of everything assigned inside them, not including nested `def`/`class`. Each top-level `def f` gets `@_mm_ckpt_fn(<site>, 'f')` as the outermost decorator. A tuple return records `f#1..f#k`, otherwise `f#1`.
- Source that mentions `_mm_ckpt` or `mmckpt` raises `InstrumentError` (anti-forgery). A syntax error raises `InstrumentError` with the message.
- The runner defines `_mm_ckpt`/`_mm_ckpt_fn`. They read from the module globals, `copy.deepcopy` the values (skipping those that fail), and cap at 5,000 recordings. Recordings are written to `__ckpt.json`/`__ckpt.npz` (same encoder) on success and on exception.
- Tests: the transform keeps behaviour (the final variables are unchanged); `x.append(3)` records `x`; `a[1] = 0` records `a`; in-place mutation after a recording doesn't change the recorded value; a tuple return records `#1`/`#2`; a crash keeps earlier checkpoints; forged `_mm_ckpt` is refused.

### Task 4: Checkpoint alignment and first divergence (`migrator/checkpoints.py`)

**Interfaces — Produces:**
```python
@dataclass
class CheckpointStatus:
    index: int                 # position in MATLAB order (0-based)
    name: str
    occurrence: int            # 1-based k-th recording of that name on the MATLAB side
    site: Site | None          # MATLAB site (line numbers)
    status: Literal["match", "mismatch", "missing", "not_reached"]
    mismatch: Mismatch | None

@dataclass
class CheckpointReport:
    statuses: list[CheckpointStatus]
    python_crashed: bool
    truncated: bool
    @property
    def total(self) -> int: ...
    @property
    def matched(self) -> int: ...
    @property
    def ok(self) -> bool: ...             # all match and not truncated
    @property
    def first_divergence(self) -> CheckpointStatus | None: ...
    def summary(self, matlab_src: str | None = None, limit: int = 2000) -> str: ...   # cites the MATLAB line text

def compare_checkpoints(matlab: list[Checkpoint], python: list[Checkpoint], matlab_sites: list[Site],
                        python_crashed: bool, truncated: bool = False) -> CheckpointReport
```
- Per name, a monotonic subsequence: MATLAB occurrence k matches the first Python recording of that name (or `name_m`, or `fname_m#i` for functions) **after** the previous match whose value is equal. If none matches, the status is `mismatch` against the next unmatched Python recording; with no Python recordings left, it is `not_reached` if Python crashed, else `missing`.
- Tests: identical recordings are all matched; one wrong value gives `first_divergence` with the right name and line; an extra Python intermediate recording of `x` is skipped (Review Focus 1); an `_m` suffix aligns; crash → `not_reached`; the summary contains the MATLAB line text; truncated → not ok.

### Task 5: Reference translations (`benchmark/reference/*.py`)

- For each of the 15 scripts, write a faithful, idiomatic Python translation by hand: the same names, column-major where MATLAB is, loop variables keeping MATLAB values.
- Test `tests/test_reference.py` (`octave`): for each script, both sides instrumented → `compare_checkpoints(...).ok` and `compare_workspaces(...).ok`. This is the end-to-end proof for Tasks 1–4. A failure is fixed in the translation or in the tool, never by loosening the test.
- Mutation tests: three planted bugs (row-major `flatten` in `t2_reshape_colmajor`, `std` with ddof=0 in `t1_reductions`, `range(n)` loop in `t2_growing_arrays`). Each gives a first divergence at the expected variable.

### Task 6: Pipeline uses checkpoints (`migrator/pipeline.py`, `eval.py`, CLI)

**Interfaces — Changes:**
```python
Verdict = Literal["verified", "verified_final_only", "partial", "failed", "cant_verify", "rejected"]
# Round gains: checkpoints: CheckpointReport | None
# MigrationResult gains: checkpoints_matched: int, checkpoints_total: int, instrument_note: str | None
def migrate(..., feedback: Literal["final", "checkpoint"] = "final")
```
- The reference is the *instrumented* Octave run (the pre-check still runs it uninstrumented first). If MATLAB or Python instrumentation fails, or the instrumented MATLAB run fails where the plain one worked, fall back to Phase 1 behaviour with `instrument_note` set; the verdict can be at most `verified_final_only`.
- Verdict: checkpoint report ok + final ok → `verified`. Final ok but some checkpoints don't match → `partial`. Otherwise as Phase 1. The best round is the one with the most checkpoints matched (then final variables matched, then the latest).
- `feedback="checkpoint"` sends `CheckpointReport.summary(matlab_src)` (first divergence with the MATLAB line) instead of the final report. This is the "C-lite" arm before the Phase 2b repair agent. `eval.py --feedback` records it, and results show checkpoints matched/total.
- The `compare` event carries `checkpoints: [{"name", "occurrence", "line", "status"}]` (the future UI table).
- Tests: a FakeClient correct translation gives `verified`; a wrong intermediate fixed at the end gives `partial`; an instrumentation failure (an unterminated function) falls back to `verified_final_only`; checkpoint feedback includes the MATLAB line; the compare event carries statuses.

### Task 7: Deferred minors from the Phase 1 review

M1 an output flood reports "output limit exceeded"; M2 unsupported Python values are reported as type mismatches; M3 a transposed square matrix is labelled `transposed`; M5 Retry-After is capped at 120 s; M6 fence matching is case-insensitive; M7 flags are shown in the CLI and in results.md; M8 eval refuses to mix a different model/rounds/feedback under the same `--name`; M9 the CLI won't overwrite an existing output unless `--force`. M4 stays deferred: changing vector orientation rules would ripple through the reference translations. One test per fix.
