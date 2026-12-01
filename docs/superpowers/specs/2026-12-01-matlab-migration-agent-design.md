# MATLAB → Python Migration Agent — Design

Date: 2026-12-01 · Author: Nicolas Giovanardi (with Claude) · Status: draft for approval

## 1. Intent and why

Nicolas is applying to Mistral's **Applied AI Hackathon** (Paris, 16 Jan 2027, run by the Proof of Value team; applications close 24 Dec, reviewed on a rolling basis — target: apply ~10 Dec). The application has no CV upload: GitHub, LinkedIn and an optional "project you've shipped" link carry it. His GitHub shows strong ML/compression work but no applied LLM/agent project. This project fills that gap and doubles as practice for the hackathon format (solo, one customer problem, live demo).

**The customer story:** engineering companies (automotive, aerospace, energy, research labs) hold large amounts of legacy MATLAB code. Licences are expensive and hiring prefers Python, but manual migration is slow and error-prone, and an LLM translation nobody has checked can't be trusted. The tool translates MATLAB to Python **and proves the result is numerically equivalent**, running both and locating exactly where they diverge when they don't.

What the Proof of Value team should see: a real customer problem, something that works end-to-end, evidence (a number on a test set), good scoping with honest limits, fluent use of the Mistral stack, and a clear demo.

## 2. Goals

1. Translate standalone MATLAB scripts (`.m`, including local functions in the same file) into Python using NumPy/SciPy.
2. **Verify** each translation by running the original in GNU Octave and the Python version, then comparing outputs and intermediate variables numerically.
3. **Checkpoint debugging:** when results differ, identify the *first* intermediate variable that diverges and send a targeted repair agent at that location.
4. A **web app (FastAPI backend + JavaScript frontend)** where a reviewer can pick an example or paste their own `.m` file and watch translate → run → compare → repair → verdict live.
5. A **test set of ~20 MATLAB scripts** and an evaluation script that produces a headline number (e.g. "verified on 17/20") plus an **ablation**: blind retry loop (approach A) vs checkpoint debugging (approach C).
6. **Deployed publicly** on Hugging Face Spaces, with a README that has a demo GIF, how it works, results and limitations.

## 3. Non-goals

- Simulink, App Designer/GUIDE GUIs, `classdef` OOP, MEX files.
- Toolbox functions Octave can't run (a script that fails in Octave is reported as "can't verify", not translated blindly).
- Visual fidelity of plots. Plot calls are translated to matplotlib but not compared; the data feeding them is.
- Performance optimisation of the generated Python.
- Multi-file projects in the core scope (stretch goal only, see §10).

## 4. Anti-goals (failure even if it "works")

- Showing **"Verified"** when only the syntax ran or a single final value matched. "Verified" must mean all checkpoints and outputs matched within tolerance.
- A demo that hangs, loops, or burns API budget. Every loop has hard limits.
- Results measured only on scripts written to pass. External scripts must be in the test set, and failures are shown in the README.
- Running arbitrary user code on the public Space without limits.
- Over-engineering that stops it shipping by about 9 Dec. A working approach A beats an unfinished approach C.

## 5. Constraints

- Solo, about one week (1–9 Dec 2026), with the application on about 10 Dec.
- Mistral API only for the LLM parts (La Plateforme, API key in an env var or Space secret). Keep cost low: cap rounds and tool calls, log tokens per run.
- Hugging Face Spaces free CPU tier, Docker Space (needed to `apt install octave`).
- Reference execution uses **GNU Octave**, since there's no MATLAB licence.

## 6. Approaches considered

| | Approach | Trade-off |
|---|---|---|
| A | **Fixed retry loop:** translate the whole file, run both, send errors or mismatches back, retry N times | Most reliable and fastest to build; the model only knows *that* outputs differ, not *where*; least distinctive |
| B | **Free-form agent with tools:** the agent decides its own steps with run/compare/inspect tools | Shows tool use best; unpredictable (wanders, loops, cost), risky live |
| **C** | **Checkpoint debugging (chosen):** fixed, predictable outer loop; both programs instrumented to record intermediate variables; find the first divergent variable; a tool-using repair agent targets that spot | More work than A, but fixes things far more often, mirrors how an engineer debugs, gives a strong visual (variable table turning green) and is the distinctive part of the project. A is the fallback, since C builds on it |

**Picked: C** (Nicolas, 2026-12-01).

## 7. Design

### 7.1 Pipeline

```
.m source
  │
  ├─ 1. Pre-check ── runs in Octave? uses rand/randn/time/input()/file I/O? size limit?
  │                  → if Octave fails: verdict "Can't verify (Octave error)", stop
  │                  → nondeterministic calls: flagged (see 7.5)
  ├─ 2. Translate ── Codestral → Python (NumPy/SciPy), with a rules prompt (indexing, column-major, …)
  ├─ 3. Instrument ─ both versions record top-level variables after each top-level statement
  ├─ 4. Run ──────── Octave (reference) and Python, sandboxed, each with a timeout
  ├─ 5. Compare ──── align checkpoints, compare with tolerance → first divergent checkpoint
  ├─ 6. Repair ───── if mismatch or Python error: repair agent (tools) gets the targeted diff → new Python
  │                  loop back to 3 (max 5 rounds)
  └─ 7. Verdict ──── Verified / Partially verified (k of n checkpoints) / Failed / Can't verify
```

### 7.2 Checkpoints (the core idea)

- **What is recorded:** after each *top-level* statement that assigns variables (outside loops and conditionals; for a loop or `if` block, after the block ends), snapshot every variable assigned in it. Inside local functions, record only the function's return values at each call. That's enough granularity for scripts in scope without line-by-line mapping.
- **Alignment key:** `(variable name, k-th top-level assignment of that name)`. The translation prompt requires Python to **keep MATLAB variable names** (renaming only when a name clashes with a Python keyword or built-in, with a fixed `_m` suffix so the mapping is mechanical).
- **MATLAB side:** a lightweight statement splitter (handles `...` continuations, `;`/`,` separators, comments, strings, and `for/while/if/switch/try/function … end` nesting) inserts `__ckpt('name', name)` calls. `__ckpt.m` appends snapshots to a struct, saved at the end with `save -v7` → loaded with `scipy.io.loadmat`.
- **Python side:** AST transform inserting the same calls after matching top-level statements; snapshots saved as a pickle/npz.
- Instrumentation is applied by the tool, never by the LLM, so the model can't fake checkpoints.

### 7.3 Comparison rules

- Numeric: `numpy.allclose(rtol=1e-6, atol=1e-9)` by default; NaN equals NaN; complex numbers supported.
- Shapes: MATLAB 1×N / N×1 vectors match a 1-D NumPy array of length N; otherwise shapes must match exactly (a transposed matrix is a mismatch, reported as "transposed").
- Logicals ↔ bool, char row ↔ `str`, cell array ↔ list (recursively), struct ↔ dict (recursively), scalars ↔ 0-d / Python numbers.
- An integer index variable that differs by exactly 1 everywhere is reported as a likely **off-by-one indexing** error. This specific hint is passed to the repair agent.
- Mismatch report per checkpoint: name, occurrence, expected vs got shape/dtype, max abs/rel error, first differing index, short previews.

### 7.4 Repair agent

- Mistral function calling. Tools: `get_divergence()` (the first-divergence report), `read_matlab(lines)`, `read_python(lines)`, `run_python_snippet(code)` (sandboxed, for testing a hypothesis), `submit_fix(full_python_source)`.
- Context per round: original MATLAB, current Python, first-divergence report (or the Python traceback), and the history of previous rounds' diagnoses so it doesn't repeat itself.
- Limits: at most **5 repair rounds**, at most **8 tool calls per round**, 10 s timeout per execution. Hitting a limit ends with the best result so far (most checkpoints matched).
- Models: Codestral for the initial translation; for repair, start with Codestral and compare with Mistral Large / Medium on the test set; keep whichever verifies more scripts per euro. *(Builder's call, decided by measurement.)*

### 7.5 Nondeterminism and things that can't be compared

- `rand`/`randn`/`randi`: MATLAB and NumPy random streams differ, so seeding doesn't help. **Decision:** the pre-check flags these. The tool then generates random values once in Octave and injects the same arrays into both runs (replacing the calls with lookups into a pre-generated sequence). If that isn't feasible for a particular script, its verdict is capped at "Partially verified (random parts not compared)". *(Builder may simplify to the cap-only version if injection runs over time.)*
- `tic/toc`, `clock`, `datetime('now')`: excluded from comparison.
- `input()`, file I/O outside the temp dir, `system()`: rejected by the pre-check for the web app.
- Figures: Octave runs headless (`graphics_toolkit('gnuplot')` or figures set invisible); plot calls aren't compared.

### 7.6 Web app (FastAPI + JavaScript frontend; Streamlit replaced by Nicolas, 2026-12-01)

```
┌──────────────────────────────────────────────────────────────────────┐
│ MATLAB → Python, verified                [Example ▾] [Upload .m]     │
├──────────────────────────────┬───────────────────────────────────────┤
│ MATLAB (input)               │ Python (current round)                │
│ ...code...                   │ ...code... (diff vs previous round)   │
├──────────────────────────────┴───────────────────────────────────────┤
│ Progress: ✓ Pre-check ✓ Translate ✓ Run ✗ Compare → Repair (round 2/5)│
├──────────────────────────────────────────────────────────────────────┤
│ Checkpoints   x ✓   N ✓   w ✓   Y ✗ off by one row   S –   out –     │
│ Agent: "Y is shifted by one row: MATLAB 1-based slice x(2:end)..."   │
├──────────────────────────────────────────────────────────────────────┤
│ Verdict: ✅ VERIFIED — 6/6 checkpoints · 2 repair rounds · 14 s · €0.01│
│ [Download .py] [Download report]                                     │
└──────────────────────────────────────────────────────────────────────┘
```

- Examples dropdown: a handful of test-set scripts chosen to demo well (one that verifies first try, one that needs the off-by-one repair, one that shows an honest failure).
- Live updates as each stage finishes. The checkpoint table is the hero visual.
- Header link to the GitHub repo and a short "how it works" panel.
- Input limit: 300 lines.

### 7.7 Sandbox (public Space)

- Each run in a fresh temp dir via `subprocess` with a wall-clock timeout, CPU/memory limits (`resource.setrlimit`: about 10 s CPU, 512 MB), no inherited secrets in the environment (the API key is never passed to child processes), output size capped.
- Pre-check rejects `system`, `unix`, `dos`, `!` shell escapes, `eval`/`evalin`, and file access outside the temp dir. Python output is checked for `os`, `subprocess`, `socket`, `open` outside the temp dir, `eval`/`exec`, and imports limited to an allowlist (numpy, scipy, math, matplotlib) before running.
- Per-session rate limit (e.g. 10 runs per hour) to protect the API budget.

### 7.8 Test set and evaluation

- **~15 written scripts** in tiers: (1) basics: arithmetic, vectors, matrix ops, `sum/mean/cumsum`, `linspace`; (2) indexing traps: 1-based indexing, `end`, logical indexing, `find`, `reshape` / column-major, `(:)`, growing arrays; (3) engineering/signal processing: `filter`, `conv`, `fft/ifft`, windowing, `polyfit/polyval`, `interp1`, `trapz`, simple ODE with a fixed-step loop; (4) structure: local functions, multiple return values, structs, cell arrays, `switch`, `while`.
- **~5 external scripts:** Nicolas's own `matlab-lpc`, plus permissively licensed (MIT/BSD) MATLAB scripts from GitHub that run in Octave, with licence and source recorded in `tests/external/SOURCES.md`.
- `eval.py` runs everything and writes `results.md`: per script the verdict, rounds, checkpoints matched, tokens, cost and time; overall verified rate; and the **ablation** of approach A (blind retry, same round budget, final-output comparison only) vs approach C on the same set.
- The README reports the headline number, the ablation, and the failure cases with reasons.

### 7.9 Code layout

```
matlab-migrator/
  app.py                 # Streamlit UI
  migrator/
    precheck.py          # Octave dry run, forbidden calls, nondeterminism flags
    translate.py         # Codestral translation + rules prompt
    instrument_m.py      # MATLAB statement splitter + checkpoint insertion
    instrument_py.py     # Python AST checkpoint insertion
    run.py               # sandboxed Octave / Python execution
    compare.py           # alignment + tolerance comparison + divergence report
    repair.py            # tool-using repair agent
    pipeline.py          # orchestrates rounds; emits progress events for the UI
  tests/                 # unit tests for splitter, AST transform, compare
  benchmark/scripts/     # the ~20 .m test scripts (+ external/SOURCES.md)
  eval.py
  Dockerfile             # python:3.11-slim + apt octave
  README.md
```

### 7.10 Schedule (fallback built in)

| Day | Deliverable |
|---|---|
| 1 (Tue 1 Dec) | Repo, Docker with Octave, approach A working end-to-end on 3 scripts, final-output comparison |
| 2 | Test set written (15 + external), `eval.py`, first A baseline number |
| 3 | Checkpoint instrumentation (MATLAB splitter + Python AST) + comparison rules |
| 4 | Repair agent with tools, first-divergence targeting; C vs A on the test set |
| 5 | Streamlit UI with live progress and checkpoint table |
| 6 | Sandbox hardening, random-number handling, deploy to HF Spaces |
| 7 | README, GIF, results/ablation, pin on GitHub; apply to the hackathon |

If day 4 slips: ship A with the UI, keep C on a branch, and say so in the README.

## 8. Decided by Nicolas

- Project: MATLAB → Python migration agent with numerical verification.
- Delivery: web app, built with FastAPI + a JavaScript frontend (not Streamlit), deployed on Hugging Face Spaces.
- External benchmark scripts: third-party MIT/BSD only (matlab-lpc skipped).
- Engine: approach C (checkpoint debugging), with A as the fallback.
- No existing MATLAB code available: the test set is written for the project, plus external scripts.
- Built by Nicolas locally with Claude Code. Nicolas must understand and be able to defend every core decision (checkpoints, comparison, repair loop): he'll explain it in interviews and builds solo at the hackathon. The coding assistant should explain its choices in those modules, not just write them.

## 8b. Before building

- A Mistral API key from La Plateforme (console.mistral.ai) on the **free Experiment plan**, stored as `MISTRAL_API_KEY` in a `.env` file that is git-ignored. Use plain chat-completions function calling (not the Agents API, which may be paid-only), and confirm Codestral/Devstral is available on the free plan. The free plan's rate limits are low: the API client must retry on HTTP 429 with backoff, and `eval.py` must run scripts one at a time and be resumable. If limits block progress, upgrade to pay-as-you-go with a monthly spending limit (e.g. €5).
- Docker installed locally (Octave runs inside the container), or Octave installed directly for development.
- A Hugging Face account for deployment on day 6.

## 9. Claude's calls (correct any of these)

- Octave for reference runs; Hugging Face Spaces (Docker); NumPy/SciPy target.
- Checkpoints at top-level statement granularity, aligned by variable name + occurrence; names kept identical.
- Tolerances rtol 1e-6 / atol 1e-9; 5 rounds / 8 tool calls / 10 s limits; 300-line input limit.
- Random numbers injected from Octave (falling back to a capped verdict).
- Repair model chosen by measurement; Codestral for translation.
- English UI and README.

## 10. Left to the builder

- Prompt wording, exact tool schemas, Streamlit layout details and styling.
- How far the MATLAB statement splitter goes beyond the in-scope syntax (fail clearly on unsupported syntax).
- Whether the progress UI uses polling or a generator/callback.
- **Stretch goals, only after day 7 is done:** multi-file folders (functions in separate `.m` files) via zip upload; command-line interface (`python -m migrator folder/`); a GitHub Action.
