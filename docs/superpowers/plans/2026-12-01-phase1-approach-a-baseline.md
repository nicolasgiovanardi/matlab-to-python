# Phase 1 — Approach A Baseline Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A working MATLAB → Python translator with a fixed retry loop (approach A). It compares the **final workspace** of an Octave run against the Python run, ships with a 15-script test set, and `eval.py` produces the first baseline number.

**Architecture:** Small single-purpose modules in `migrator/`. `run.py` executes the code (Octave and Python in subprocesses, temp dirs, timeouts) and returns the final variables. `compare.py` normalises both workspaces and compares them within tolerance. `llm.py` is a thin Mistral HTTP client with 429 backoff and token accounting. `translate.py` holds the prompts. `pipeline.py` runs the A loop and emits progress events (the Phase 3 UI will use them). Approach C (Phase 2) reuses `run`, `compare` and `llm` unchanged, adding instrumentation and a repair agent on top.

**Tech Stack:** Python ≥3.11 (local 3.14, Docker 3.11), numpy, scipy (`scipy.io.loadmat`), httpx, python-dotenv, pytest, GNU Octave.

**Spec:** `docs/superpowers/specs/2026-12-01-matlab-migration-agent-design.md`

**Later plans (not in scope here):** Phase 2 = checkpoint instrumentation + repair agent + C-vs-A ablation (spec days 3–4). Phase 3 = Streamlit UI (day 5). Phase 4 = sandbox hardening, random-number injection, Docker/HF deploy, README (days 6–7).

## Global Constraints

- LLM: Mistral API only, plain chat-completions over HTTPS (no Agents API). Key comes from `MISTRAL_API_KEY` in a git-ignored `.env`.
- Translation model: `codestral-latest`.
- Retry on HTTP 429 with exponential backoff. Log tokens per run.
- Tolerances: `rtol=1e-6`, `atol=1e-9`. NaN equals NaN. Complex numbers supported.
- Limits: at most 5 rounds per script, a 10 s timeout per execution, 300-line input limit.
- Python output keeps the MATLAB variable names. A name that clashes with a Python keyword or built-in gets the `_m` suffix (e.g. `sum` → `sum_m`, `lambda` → `lambda_m`).
- Target libraries: numpy, scipy, math, matplotlib only.
- The API key is never passed to child processes.
- "Verified" in Phase 1 means every MATLAB final variable matched. Report it as `verified_final_only`, never as plain "Verified", because the spec reserves "Verified" for checkpoint matching (anti-goal §4).
- `eval.py` runs scripts one at a time and is resumable.
- Core modules (`run`, `compare`, `pipeline`) open with a docstring that explains *why* the design is what it is. Nicolas must be able to defend it (spec §8).

## Review Focus

1. **MATLAB local functions at the end of a script.** Octave defines script functions only when execution reaches them, so a call before the definition fails. Expected: the runner moves the functions to the top (prefixed with `1;`) and the script runs. Pinned in Task 2.
2. **A translated Python program that loops forever or prints megabytes.** Expected: killed at 10 s, reported as `timeout`, output truncated. The pipeline continues to the next round. Pinned in Task 2.
3. **LLM reply wrapped in prose or several fenced blocks.** Expected: the first ```` ```python ```` block is extracted. With no fence, the whole reply is used. Pinned in Task 4.
4. **Shape and type noise from `loadmat`.** A 1×1 value comes back as a scalar, a 1×N or N×1 as 1-D, char as `str`, a logical as bool/uint8, a cell as a list, a struct as a dict. Expected: each matches the natural Python equivalent, while a transposed 2-D matrix is still reported as `transposed`. Pinned in Task 3.
5. **Free-plan 429s mid-eval.** Expected: backoff and retry up to 6 times. If `eval.py` is interrupted, rerunning it skips finished scripts. Pinned in Tasks 4 and 8.

---

### Task 1: Project scaffold and environment

**Files:**
- Create: `pyproject.toml`, `requirements.txt`, `.gitignore`, `.env.example`, `migrator/__init__.py`, `tests/test_smoke.py`

**Interfaces:**
- Produces: importable package `migrator`. A venv at `.venv`. `pytest` runs from the repo root.

- [ ] **Step 1: Initialise git and the venv**

```bash
cd ~/Documents/matlab-migrator && git init -b main
python3 -m venv .venv && . .venv/bin/activate
```

- [ ] **Step 2: Write the config files**

- `requirements.txt`: `numpy`, `scipy`, `httpx`, `python-dotenv`, `pytest`.
- `pyproject.toml`: project name `matlab-migrator`, `requires-python = ">=3.11"`, `[tool.pytest.ini_options] testpaths = ["tests"]`, and a marker `octave: needs GNU Octave installed`.
- `.gitignore`: `.venv/`, `.env`, `__pycache__/`, `results/`, `*.mat`, `*.pkl`.
- `.env.example`: `MISTRAL_API_KEY=`.

- [ ] **Step 3: Install the dependencies (Octave is already installed)**

Octave 10.3 is installed via micromamba in `~/.local/opt/octave-mm` (no sudo; see `.octave-tracking/MANIFEST.md`). The launcher is `~/.local/opt/octave-mm/bin/octave`, which sets `OCTAVE_HOME` and runs `octave-cli`. Add `OCTAVE_BIN=<that path>` to `.env` and `.env.example` (the latter with a comment). Add `.octave-tracking/` to `.gitignore`.

```bash
pip install -r requirements.txt
```

Also add `migrator/config.py` with `octave_bin() -> str`: load `.env`, return `$OCTAVE_BIN` if it is set, else `shutil.which("octave")`, else raise `RuntimeError("Octave not found: set OCTAVE_BIN")`.

- [ ] **Step 4: Smoke test**

`tests/test_smoke.py::test_imports` imports `migrator`, `numpy` and `scipy.io`, and asserts that `subprocess.run([octave_bin(), "--version"])` exits 0.
Run: `pytest -v` → Expected: 1 passed.

- [ ] **Step 5: Commit** — `git add -A && git commit -m "chore: project scaffold"` (no `.env`).

---

### Task 2: Execution runners (`migrator/run.py`)

**Files:**
- Create: `migrator/run.py`
- Test: `tests/test_run.py`

**Interfaces:**
- Produces:
  ```python
  @dataclass
  class RunResult:
      ok: bool
      status: Literal["ok", "error", "timeout"]
      variables: dict[str, Any]   # final workspace, raw (normalised later by compare)
      stdout: str                 # truncated to 20_000 chars
      stderr: str                 # truncated to 20_000 chars
      error: str | None           # short message (Octave err.message / last Python traceback line)
      traceback: str | None       # full Python traceback, None for Octave
      elapsed: float

  def run_octave(matlab_src: str, timeout: float = 10.0) -> RunResult
  def run_python(python_src: str, timeout: float = 10.0) -> RunResult
  def hoist_local_functions(matlab_src: str) -> str
  ```

- [ ] **Step 1: Write the failing tests** (mark the Octave ones `@pytest.mark.octave`)

```python
def test_octave_final_vars():
    r = run_octave("x = [1 2 3];\ny = sum(x);\ns = 'hi';")
    assert r.ok and r.variables["y"] == 6 and r.variables["s"] == "hi"
    assert "ans" not in r.variables

def test_octave_local_function_at_end():
    r = run_octave("y = sq(3);\nfunction out = sq(a)\n  out = a^2;\nend\n")
    assert r.ok and r.variables["y"] == 9

def test_octave_error():
    r = run_octave("x = undefined_fn(1);")
    assert r.status == "error" and "undefined" in r.error

def test_python_final_vars_filters_modules_and_privates():
    r = run_python("import numpy as np\nx = np.arange(3)\n_tmp = 1\ndef f(): pass\n")
    assert r.ok and set(r.variables) == {"x"}

def test_python_timeout():
    r = run_python("while True: pass", timeout=1.0)
    assert r.status == "timeout" and not r.ok

def test_python_output_truncated():
    r = run_python("print('a' * 100_000)")
    assert len(r.stdout) <= 20_000

def test_python_env_has_no_api_key(monkeypatch):
    monkeypatch.setenv("MISTRAL_API_KEY", "secret")
    r = run_python("import os\nk = os.environ.get('MISTRAL_API_KEY', '')")
    assert r.variables["k"] == ""

def test_hoist():
    out = hoist_local_functions("a = f(1);\nfunction y = f(x)\ny = x;\nend")
    assert out.startswith("1;\nfunction y = f(x)") and out.rstrip().endswith("a = f(1);")
```

- [ ] **Step 2: Run** `pytest tests/test_run.py -v` → Expected: FAIL (module missing).

- [ ] **Step 3: Implement `migrator/run.py`**

- Every run uses its own `tempfile.TemporaryDirectory()` and `subprocess.run(..., timeout=timeout, cwd=tmp, env=_clean_env())`. `_clean_env()` keeps only `PATH`, `HOME`, `LANG`; `HOME` is set to the temp dir. On Linux, a `preexec_fn` sets `RLIMIT_AS` to 1 GB (Octave needs more than 512 MB of address space; Phase 4 tunes this). Catch `TimeoutExpired` → `status="timeout"`.
- `hoist_local_functions`: split at the first line matching `^\s*function\b`. MATLAB requires script-local functions to come after all script code, so everything from that line on is functions. Return `"1;\n" + functions + "\n" + script_body`. Return the source unchanged if there is no `function`.
- Octave: write the hoisted source to `prog.m` and the wrapper below to `main.m`, then run `[octave_bin(), "--norc", "--quiet", "--no-history", "main.m"]` (`octave_bin` comes from `migrator/config.py`, Task 1; the launcher already uses `octave-cli`, so no GUI flags are needed). `_clean_env` must keep `OCTAVE_HOME` if it is set. Status is `ok` only if `__out.mat` exists. Load it with `scipy.io.loadmat(path, squeeze_me=True, simplify_cells=True)` and drop keys starting with `__`. Read `__err.txt` for the error.

```matlab
set(0, 'defaultfigurevisible', 'off');
try
  prog;
catch __e
  __f = fopen('__err.txt', 'w'); fprintf(__f, '%s', __e.message); fclose(__f); exit(1);
end
clear ans;
save('-v7', '__out.mat');
```

- Python: write the source to `prog.py` and a runner `__runner.py`. The runner `exec`s `prog.py` in a fresh `{"__name__": "__main__"}` dict, with matplotlib forced to the `Agg` backend via the `MPLBACKEND=Agg` env var. It then pickles to `__out.pkl` every global that does not start with `_` and is not a module, function, class or type. On an exception it writes the traceback to `__err.txt` and exits 1. Any global that fails to pickle is skipped.
- `error` for Python = the last non-empty traceback line.

- [ ] **Step 4: Run** `pytest tests/test_run.py -v` → Expected: 8 passed.

- [ ] **Step 5: Commit** — `git commit -m "feat: sandboxed Octave and Python runners"`

---

### Task 3: Workspace comparison (`migrator/compare.py`)

**Files:**
- Create: `migrator/compare.py`
- Test: `tests/test_compare.py`

**Interfaces:**
- Consumes: `RunResult.variables` from Task 2, both sides.
- Produces:
  ```python
  @dataclass
  class Mismatch:
      name: str
      kind: Literal["missing", "type", "shape", "transposed", "value", "off_by_one"]
      expected_desc: str            # e.g. "float64 (3, 4)"
      got_desc: str
      max_abs_err: float | None
      max_rel_err: float | None
      first_bad_index: tuple | None
      preview: str                  # one-line expected-vs-got preview, ≤ 200 chars

  @dataclass
  class CompareReport:
      matched: list[str]
      mismatches: list[Mismatch]
      @property
      def ok(self) -> bool: ...     # no mismatches
      def summary(self) -> str: ... # human/LLM-readable, ≤ 2_000 chars

  def normalize(v: Any) -> Any
  def compare_values(name: str, expected: Any, got: Any, rtol=1e-6, atol=1e-9) -> Mismatch | None
  def compare_workspaces(expected: dict, got: dict, rtol=1e-6, atol=1e-9) -> CompareReport
  ```
  Only names in `expected` (the MATLAB side) are compared. Extra Python variables are ignored. A name `n` is looked up in `got` as `n`, then as `n + "_m"`.

- [ ] **Step 1: Write the failing tests**

```python
import numpy as np
def ok(e, g): return compare_values("v", e, g) is None

def test_scalars():          assert ok(6.0, 6) and ok(np.float64(2.0), np.array(2.0))
def test_vector_orientation(): assert ok(np.array([1., 2, 3]), np.array([[1.], [2], [3]]))
def test_transposed():       assert compare_values("v", np.ones((2, 3)), np.ones((3, 2))).kind == "transposed"
def test_shape():            assert compare_values("v", np.ones((2, 3)), np.ones((2, 2))).kind == "shape"
def test_tolerance():        assert ok(1.0, 1.0 + 1e-8) and not ok(1.0, 1.001)
def test_nan_equal():        assert ok(np.array([np.nan, 1]), np.array([np.nan, 1]))
def test_complex():          assert ok(np.array([1+2j]), np.array([1+2j])) and not ok(1+2j, 1-2j)
def test_char_str():         assert ok("hello", "hello") and not ok("hello", "hellO")
def test_logical():          assert ok(np.array([1, 0], dtype=np.uint8), np.array([True, False]))
def test_cell_list():        assert ok([1.0, "a", np.array([1., 2])], [1, "a", [1, 2]])
def test_struct_dict():      assert ok({"a": 1.0, "b": {"c": "x"}}, {"a": 1, "b": {"c": "x"}})
def test_off_by_one():
    m = compare_values("idx", np.array([2., 3, 4]), np.array([1, 2, 3]))
    assert m.kind == "off_by_one"
def test_value_report_has_index():
    m = compare_values("v", np.array([1., 2, 3]), np.array([1., 2, 9]))
    assert m.kind == "value" and m.first_bad_index == (2,) and m.max_abs_err == 6
def test_workspace_missing_and_suffix():
    r = compare_workspaces({"x": 1.0, "sum": 3.0, "y": 2.0}, {"x": 1, "sum_m": 3})
    assert r.matched == ["x", "sum"] and [m.name for m in r.mismatches] == ["y"]
    assert r.mismatches[0].kind == "missing" and not r.ok
```

- [ ] **Step 2: Run** `pytest tests/test_compare.py -v` → Expected: FAIL.

- [ ] **Step 3: Implement `migrator/compare.py`**

- `normalize`: Python numbers, numpy scalars and 0-d arrays → a 0-d `np.ndarray`. Lists and tuples of numbers only → an ndarray. Mixed lists stay lists (normalised recursively). Dicts are normalised recursively. `str` stays `str`. Bool and uint8 logicals are compared by value (cast both sides to float when one side is bool).
- Shape rule: after `np.squeeze` on both sides, a 1-D array matches any shape with one non-singleton dimension. A 2-D array whose shape is the reverse of the other is `transposed` (checked before `shape`).
- Values: `np.allclose(e, g, rtol, atol, equal_nan=True)` on complex-safe arrays. Off-by-one: integer-valued arrays where `e - g` is all `+1` or all `-1`, checked before `value`.
- Lists: length must match, then compare element-wise with `name[i]`. The first inner mismatch is returned with its path as `name`. Dicts work the same with `name.key`. A missing key is `missing`.

- [ ] **Step 4: Run** `pytest tests/test_compare.py -v` → Expected: 14 passed.

- [ ] **Step 5: Integration check** (`@pytest.mark.octave`, add to `tests/test_compare.py`)

```python
def test_octave_vs_python_roundtrip():
    m = run_octave("A = [1 2; 3 4];\nv = A(:)';\nc = {1, 'a'};\ns.k = 2;\nb = A > 2;")
    p = run_python("import numpy as np\nA = np.array([[1,2],[3,4]])\nv = A.flatten(order='F')\nc = [1, 'a']\ns = {'k': 2}\nb = A > 2")
    assert compare_workspaces(m.variables, p.variables).ok
```

Run: `pytest tests/test_compare.py -v` → Expected: 15 passed.

- [ ] **Step 6: Commit** — `git commit -m "feat: tolerance-based workspace comparison"`

---

### Task 4: Mistral client and translation prompts (`migrator/llm.py`, `migrator/translate.py`)

**Files:**
- Create: `migrator/llm.py`, `migrator/translate.py`
- Test: `tests/test_llm.py`, `tests/test_translate.py`

**Interfaces:**
- Produces:
  ```python
  # llm.py
  @dataclass
  class Usage:
      prompt_tokens: int = 0
      completion_tokens: int = 0
      calls: int = 0
      def add(self, other: "Usage") -> None: ...

  class MistralClient:
      def __init__(self, api_key: str | None = None, base_url="https://api.mistral.ai/v1",
                   transport: httpx.BaseTransport | None = None, max_retries: int = 6,
                   sleep: Callable[[float], None] = time.sleep): ...
      usage: Usage                                   # cumulative
      def chat(self, messages: list[dict], model: str, tools: list[dict] | None = None,
               temperature: float = 0.0) -> dict    # returns choices[0]["message"]

  # translate.py
  TRANSLATE_MODEL = "codestral-latest"
  SYSTEM_PROMPT: str
  def extract_code(reply: str) -> str
  def translate(matlab_src: str, client: MistralClient, model: str = TRANSLATE_MODEL) -> str
  def retry(matlab_src: str, python_src: str, feedback: str, client: MistralClient,
            model: str = TRANSLATE_MODEL) -> str
  ```
  `api_key=None` → load `.env` via `dotenv`, then read `MISTRAL_API_KEY`. Raise `RuntimeError("MISTRAL_API_KEY not set")` if it is still missing.

- [ ] **Step 1: Write the failing tests** (use `httpx.MockTransport`, no network)

```python
def test_chat_returns_message_and_counts_usage(): ...
    # mock returns {"choices":[{"message":{"role":"assistant","content":"hi"}}],"usage":{"prompt_tokens":5,"completion_tokens":2}}
    # assert msg["content"] == "hi" and client.usage.prompt_tokens == 5 and client.usage.calls == 1
def test_chat_retries_429_then_succeeds():
    # mock returns 429 twice then 200; sleep recorder shows 2 increasing delays; assert success
def test_chat_gives_up_after_max_retries():
    # mock always 429, max_retries=2 → raises httpx.HTTPStatusError
def test_missing_key(monkeypatch, tmp_path):
    # monkeypatch.chdir(tmp_path); delenv MISTRAL_API_KEY → RuntimeError

def test_extract_first_python_block():
    assert extract_code("Here:\n```python\nx = 1\n```\nand\n```python\ny=2\n```") == "x = 1"
def test_extract_plain_fence(): assert extract_code("```\nx = 1\n```") == "x = 1"
def test_extract_no_fence():    assert extract_code("x = 1\n") == "x = 1"
def test_translate_sends_matlab_and_rules():
    # fake client records messages; assert the MATLAB source is in the user message
    # and SYSTEM_PROMPT mentions "0-based", "column-major", "_m", "numpy"
```

- [ ] **Step 2: Run** `pytest tests/test_llm.py tests/test_translate.py -v` → Expected: FAIL.

- [ ] **Step 3: Implement**

- `chat`: POST `/chat/completions` with the bearer key and a 60 s timeout. On 429 or 5xx, sleep `min(2 ** attempt, 30)` seconds (honouring a `Retry-After` header when present) and retry up to `max_retries`. Accumulate `usage`.
- `SYSTEM_PROMPT` must state these rules: output a single runnable Python script in one ```` ```python ```` block; numpy, scipy, math and matplotlib only; keep every MATLAB variable name at top level (clashes with Python keywords or built-ins get the `_m` suffix); convert 1-based indexing to 0-based and `end` to `-1`/`len`; `reshape`, `(:)` and `flatten` use `order='F'`; MATLAB `*` → `@`, `.*` → `*`, `'` → `.conj().T`, `.'` → `.T`; `disp`/`fprintf` → `print`; local functions become `def`s defined before use; cell arrays → lists, structs → dicts; no input/file/network/os access.
- `retry` sends the MATLAB source, the previous Python and the `feedback` text, asking for a corrected full script.

- [ ] **Step 4: Run** `pytest tests/test_llm.py tests/test_translate.py -v` → Expected: 8 passed.

- [ ] **Step 5: Live check (needs the key; skip if absent)** `python -c "from migrator.translate import *; from migrator.llm import *; print(translate('x = (1:3).^2;', MistralClient()))"` → Expected: Python that builds `x` with numpy. If `codestral-latest` is rejected on the free plan, record that and fall back to `devstral-small-latest`.

- [ ] **Step 6: Commit** — `git commit -m "feat: Mistral client with backoff and translation prompts"`

---

### Task 5: Pre-check (`migrator/precheck.py`, Phase 1 subset)

**Files:**
- Create: `migrator/precheck.py`
- Test: `tests/test_precheck.py`

**Interfaces:**
- Consumes: `run_octave` (Task 2).
- Produces:
  ```python
  @dataclass
  class PrecheckResult:
      ok: bool
      reason: str | None                 # why it was rejected
      flags: list[str]                   # e.g. ["random", "time"]
      reference: RunResult | None        # the Octave run, reused as the reference by the pipeline

  MAX_LINES = 300
  FORBIDDEN = ["system", "unix", "dos", "eval", "evalin", "input", "fopen", "load", "save"]
  def static_check(matlab_src: str) -> PrecheckResult      # no Octave
  def precheck(matlab_src: str) -> PrecheckResult          # static + Octave dry run
  ```

- [ ] **Step 1: Write the failing tests**

```python
def test_too_long():      assert not static_check("x=1;\n" * 301).ok
def test_forbidden_call(): assert "system" in static_check("system('ls');").reason
def test_shell_escape():  assert not static_check("!ls").ok
def test_word_boundary(): assert static_check("evaluation = 3;").ok         # 'eval' inside a name is fine
def test_ignores_comments_and_strings(): assert static_check("% system('x')\ns = 'input';").ok
def test_random_flag():   assert "random" in static_check("x = rand(3);").flags
def test_time_flag():     assert "time" in static_check("tic; x=1; t=toc;").flags
@pytest.mark.octave
def test_octave_failure_is_cant_verify():
    r = precheck("x = nonexistent_toolbox_fn(1);")
    assert not r.ok and r.reason.startswith("Can't verify (Octave error)")
@pytest.mark.octave
def test_ok_returns_reference():
    r = precheck("x = 1;"); assert r.ok and r.reference.variables["x"] == 1
```

- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** Strip `%` comments and single-quoted strings before matching `\bname\s*\(` (or `\bname\b` at a statement start for command syntax). A line starting with `!` is a shell escape. Random = `rand|randn|randi|randperm`. Time = `tic|toc|clock|now|datetime`. Flags don't reject in Phase 1; Phase 4 handles them. **Step 4: Run** → 9 passed. **Step 5: Commit** `feat: static and Octave pre-check`.

---

### Task 6: Approach A pipeline and CLI (`migrator/pipeline.py`, `migrator/__main__.py`)

**Files:**
- Create: `migrator/pipeline.py`, `migrator/__main__.py`
- Test: `tests/test_pipeline.py`

**Interfaces:**
- Consumes: `precheck`, `run_python`, `compare_workspaces`, `translate`, `retry`, `MistralClient.usage`.
- Produces:
  ```python
  Verdict = Literal["verified_final_only", "partial", "failed", "cant_verify", "rejected"]

  @dataclass
  class Round:
      index: int                    # 1-based
      python_src: str
      run: RunResult
      report: CompareReport | None  # None when the Python run failed

  @dataclass
  class MigrationResult:
      verdict: Verdict
      rounds: list[Round]
      best_python: str | None       # round with the most matched variables
      matched: int
      total: int                    # number of MATLAB final variables
      usage: Usage                  # tokens for this migration only
      elapsed: float
      message: str                  # one-line human explanation

  Event = dict   # {"stage": "precheck"|"translate"|"run"|"compare"|"retry"|"verdict", "round": int, ...}

  def migrate(matlab_src: str, client: MistralClient, max_rounds: int = 5,
              on_event: Callable[[Event], None] | None = None) -> MigrationResult
  ```

- [ ] **Step 1: Write the failing tests** with a `FakeClient` that returns scripted replies and a real Octave (`@pytest.mark.octave`):

```python
def test_verified_first_round():
    r = migrate("x = [1 2 3];\ny = sum(x);", FakeClient(["```python\nimport numpy as np\nx=np.array([1,2,3])\ny=x.sum()\n```"]))
    assert r.verdict == "verified_final_only" and len(r.rounds) == 1 and r.matched == r.total == 2

def test_retry_fixes_mismatch_and_feedback_contains_report():
    fc = FakeClient(["```python\nx=[1,2,3]\ny=5\n```", "```python\nx=[1,2,3]\ny=6\n```"])
    r = migrate("x = [1 2 3];\ny = sum(x);", fc)
    assert r.verdict == "verified_final_only" and len(r.rounds) == 2
    assert "y" in fc.messages[1][-1]["content"]          # compare summary was fed back

def test_python_error_traceback_fed_back(): ...      # round 1 raises NameError; the round-2 prompt contains "NameError"

def test_gives_up_after_max_rounds():
    r = migrate("y = 6;", FakeClient(["```python\ny=5\n```"] * 5), max_rounds=3)
    assert r.verdict == "failed" and len(r.rounds) == 3 and r.best_python is not None

def test_partial():  # 1 of 2 variables matches on every round → verdict "partial", matched == 1
def test_cant_verify(): assert migrate("x = nope_fn(1);", FakeClient([])).verdict == "cant_verify"
def test_rejected():    assert migrate("system('ls');", FakeClient([])).verdict == "rejected"
def test_events_order():
    # events' stages for a 1-round success == ["precheck","translate","run","compare","verdict"]
```

- [ ] **Step 2: Run** → FAIL.

- [ ] **Step 3: Implement `migrate`.** Precheck (`rejected` / `cant_verify` exit early) → translate → loop up to `max_rounds`: `run_python` → compare against `precheck.reference.variables` → stop when it matches → otherwise `retry` with feedback = the traceback (truncated to 3 000 chars) or `report.summary()`. Final verdict: all matched → `verified_final_only`; best round matched ≥ 1 → `partial`; else `failed`. Usage = the client's usage delta over this call. A translate/retry exception (e.g. the API gives up) ends the loop with the best result so far and puts the error in `message`.

- [ ] **Step 4: Implement the CLI.** `python -m migrator path/to/file.m [--rounds N] [-o out.py]` prints one line per event, then the verdict, matched/total, tokens and seconds, and writes `best_python` to `-o` (default `<file>.py`). Exit code 0 for `verified_final_only`, 1 otherwise.

- [ ] **Step 5: Run** `pytest tests/test_pipeline.py -v` → 8 passed. With the key set, a live run: write `x = linspace(0,1,5); y = cumsum(x.^2);` to `/tmp/t.m` and run `python -m migrator /tmp/t.m` → Expected: verdict `verified_final_only`.

- [ ] **Step 6: Commit** — `git commit -m "feat: approach A retry pipeline and CLI"`

---

### Task 7: Test set — 15 written scripts

**Files:**
- Create: `benchmark/scripts/t{1..4}_*.m` (15 files), `benchmark/README.md`
- Test: `tests/test_benchmark_scripts.py`

**Interfaces:**
- Produces: `benchmark/scripts/*.m`. Each script runs in Octave, is ≤ 300 lines, has no forbidden calls and ends with at least 2 meaningful final variables. File names start with a tier prefix (`t1_`…`t4_`), which `eval.py` reports by.

- [ ] **Step 1: Write the guard test**

```python
@pytest.mark.octave
@pytest.mark.parametrize("path", sorted(Path("benchmark/scripts").glob("*.m")))
def test_script_is_valid_benchmark(path):
    r = precheck(path.read_text())
    assert r.ok, r.reason
    assert len(r.reference.variables) >= 2
def test_count(): assert len(list(Path("benchmark/scripts").glob("*.m"))) >= 15
```

- [ ] **Step 2: Write the scripts.** Every script exercises a realistic engineering use, not a toy one-liner (20–80 lines), and avoids `rand*`/`tic` (Phase 4 handles those). Coverage required by spec §7.8:
  - **t1 basics (3):** arithmetic and matrix ops (`*`, `.*`, `\`, `inv`, `'`); `sum/mean/cumsum/prod/max` with dims; `linspace`, `colon`, `repmat`, `zeros/ones/eye`.
  - **t2 indexing traps (4):** 1-based + `end` + ranges; logical indexing + `find` (incl. `find(...,1)`, `[r,c]=find`); `reshape`, `(:)`, column-major; growing arrays in a loop + deleting elements `x(i)=[]`.
  - **t3 engineering (5):** `filter` (IIR moving average + 1-pole low-pass); `conv` + windowing (`hanning` and `hamming` in Octave need the signal package, so build windows by formula); `fft/ifft`, magnitude spectrum, peak bin; `polyfit/polyval` + `interp1` (linear) + `trapz`; fixed-step RK4 ODE (mass-spring-damper).
  - **t4 structure (3):** local functions with multiple return values `[a,b]=f(x)`; struct arrays/nested structs + cell arrays + `cellfun` with `'UniformOutput', false`; `switch` on strings + `while` with `break` (e.g. Newton's method).

- [ ] **Step 3: Run** `pytest tests/test_benchmark_scripts.py -v` → Expected: all pass. Fix any script that fails in Octave rather than loosening the test.

- [ ] **Step 4:** `benchmark/README.md` gets a table: file, tier, what it tests, the main trap. **Commit** `feat: 15-script benchmark`.

(External scripts — `matlab-lpc` plus about 4 MIT/BSD-licensed GitHub scripts, with `benchmark/scripts/external/SOURCES.md` — are added at the start of Phase 2, once Nicolas has picked them. `eval.py` already globs recursively.)

---

### Task 8: Evaluation runner and baseline (`eval.py`)

**Files:**
- Create: `eval.py`
- Test: `tests/test_eval.py`

**Interfaces:**
- Consumes: `migrate`, `MistralClient`, `MigrationResult`.
- Produces: `results/<run_name>/results.jsonl` (one JSON object per script: `script, tier, verdict, rounds, matched, total, prompt_tokens, completion_tokens, elapsed, message`) and `results/<run_name>/results.md` (a per-script table, then totals: verified rate, per-tier rate, total tokens, estimated cost). CLI: `python eval.py --name baseline_A [--rounds 5] [--only t2_*] [--model codestral-latest]`. `PRICES = {model: (eur_per_M_in, eur_per_M_out)}` lives at the top of `eval.py`; fill it in from the Mistral pricing page at implementation time.

- [ ] **Step 1: Write the failing tests** (monkeypatch `eval.migrate` with a fake)

```python
def test_resumes_skipping_done_scripts(tmp_path): # pre-seed results.jsonl with one script; assert migrate is called only for the others
def test_markdown_totals(tmp_path):              # 3 fake results (2 verified_final_only, 1 failed) → results.md contains "2/3"
def test_one_script_crash_does_not_stop_run(tmp_path): # fake raises for one script → recorded as verdict "failed", message has the error, others still run
```

- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** Scripts run sequentially from `sorted(Path("benchmark/scripts").rglob("*.m"))`. Each result is appended to the jsonl and flushed right away. `results.md` is regenerated from the jsonl at the end and on Ctrl-C. **Step 4: Run** → 3 passed.

- [ ] **Step 5: Baseline (needs the key)** — `python eval.py --name baseline_A`. Expected: `results/baseline_A/results.md` exists and covers 15 scripts. Copy the headline line (e.g. "verified_final_only: 11/15") and the token total into the commit message. Results are git-ignored. Copy `results.md` to `docs/results/baseline_A.md` so it gets committed.

- [ ] **Step 6: Commit** — `git commit -m "feat: resumable eval runner; baseline A = <k>/15"`

---

## Done when

`pytest -v` passes (Octave installed). `python -m migrator benchmark/scripts/t1_*.m` gives a verdict. `docs/results/baseline_A.md` holds the first number. That's the end of spec days 1–2 and the A fallback ships from here.
