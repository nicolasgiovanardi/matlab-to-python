# Phase 4: Sandbox, random numbers, Docker and deploy — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans (chosen: Native). Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the web app safe to expose publicly, handle `rand`/`randn`/`randi` by injecting the same random values into both runs, and package everything as a Docker image for a Hugging Face Space.

**Architecture:** Untrusted children (Octave, Python under test, agent snippets) get a seccomp filter (no network sockets, no ptrace, no signals to other processes; Python also no fork/exec), a CPU-time limit, and run under a non-dumpable parent so they cannot read its environment. LLM-written Python is also checked statically (import allowlist, forbidden names) before it runs. Random numbers come from one pre-generated stream that both sides read in the same order: shadow `rand.m`/`randn.m`/`randi.m` files on the Octave side, a `mmrand` module on the Python side.

**Tech Stack:** Python 3.11+ (container) / 3.14 (dev), libseccomp via ctypes (no new pip dependency), GNU Octave (apt in the container), FastAPI, Docker.

**Spec:** `docs/superpowers/specs/2026-12-01-matlab-migration-agent-design.md` (§7.5, §7.7, §5, §7.10 day 6–7)

## Global Constraints

- Limits from the spec: about 10 s CPU, 512 MB for Python (Octave keeps its 4 GB address-space cap: it does not start under 1 GB), output capped, the API key is never passed to children.
- Pre-check rejects `system`, `unix`, `dos`, `eval`/`evalin`, file access; Python allowlist: numpy, scipy, math, matplotlib (plus pure stdlib helpers listed in Task 2).
- Rate limit 10 runs per hour per session stays.
- Hugging Face Spaces free CPU tier, Docker Space, port 7860, runs as uid 1000 without root.
- No git commands by Claude (the user commits). Deploying is outward-facing: Claude asks before uploading anything.
- The sandbox fails closed in production: with `MM_REQUIRE_SANDBOX=1`, a run without seccomp is refused, not run unprotected.

## Review Focus

- A child process reading the parent's environment (`/proc/<ppid>/environ`) to steal `MISTRAL_API_KEY`: must fail.
- A prompt-injected MATLAB comment making the translator write Python that opens a socket, spawns a shell or writes files: blocked statically and again by seccomp.
- The seccomp filter breaking legitimate runs (NumPy/SciPy imports, Octave start-up, threads): the whole benchmark must still verify.
- Random-number scripts where MATLAB and Python consume the stream in different orders or shapes (`rand(3)` vs `rand(1,3)`, column-major fill): must produce identical arrays when the translation mirrors the MATLAB.
- The container differing from dev (Octave 7/8 from apt vs 10.3 here; Python 3.11 vs 3.14): the test suite must run inside the image.

---

### Task 1: Sandbox for child processes

**Files:**
- Create: `migrator/sandbox.py`
- Modify: `migrator/run.py` (`_limits`, Python runner template, docstring), `app/__main__.py` (non-dumpable parent)
- Test: `tests/test_sandbox.py`

**Interfaces:**
- Produces: `sandbox.available() -> bool`; `sandbox.apply(no_exec: bool) -> None` (installs the filter in the calling process; raises `SandboxError` if unavailable); `sandbox.make_parent_private() -> None` (prctl PR_SET_DUMPABLE 0); `run.SANDBOX_REQUIRED` read from `MM_REQUIRE_SANDBOX`.

- [ ] Step 1: failing tests (each runs real children through `run_python` / `run_octave`):
  - `test_python_child_cannot_open_network_socket` — `socket.socket()` raises; the run reports the error.
  - `test_python_child_cannot_spawn_processes` — `os.system("true")` / `subprocess.run(["true"])` fail.
  - `test_python_child_cannot_signal_other_processes` — `os.kill(os.getppid(), 0)` raises `PermissionError`.
  - `test_child_cannot_read_non_dumpable_parent_environ` — a helper parent process calls `make_parent_private()`, sets a fake secret, and runs a child that tries `/proc/<ppid>/environ`; the secret never appears.
  - `test_cpu_limit_kills_busy_loop` — a pure-CPU loop ends with a CPU-limit error within the wall-clock budget.
  - `test_numpy_scipy_still_work_under_sandbox` — imports numpy/scipy, runs `scipy.signal.lfilter`, threads allowed.
  - `test_octave_still_runs_under_sandbox` — a small script with `filter`/`fft` verifies.
  - `test_required_sandbox_fails_closed` — with `MM_REQUIRE_SANDBOX=1` and `available()` forced False, `run_python` returns a refused run, nothing executed.
- [ ] Step 2: run, expect failures (no `migrator.sandbox`).
- [ ] Step 3: implement `migrator/sandbox.py` with ctypes over `libseccomp.so.2`: default allow; deny with EPERM `socket` for AF_INET/AF_INET6/AF_PACKET/AF_NETLINK, `ptrace`, `process_vm_readv/writev`, `kill`/`tkill`/`tgkill` unless the target is the process itself (or 0); with `no_exec`: `execve`, `execveat`, `fork`, `vfork`, `clone` without `CLONE_THREAD`, `clone3` → ENOSYS (glibc falls back to `clone`). Set `PR_SET_NO_NEW_PRIVS` first. Add `RLIMIT_CPU` (10 s soft, 11 s hard) for both children. Python: the runner template applies the filter (`no_exec=True`) before importing user code; Octave: `preexec_fn` applies it with `no_exec=False` (the exec of Octave itself must work). Parent: `app/__main__.py` calls `make_parent_private()` at start-up.
- [ ] Step 4: run the new tests, then the full suite (the benchmark references must still verify).
- [ ] Step 5: ledger line.

### Task 2: Static check of Python before it runs

**Files:**
- Create: `migrator/pycheck.py`
- Modify: `migrator/verify.py` (`verify_python`), `migrator/repair.py` (`_snippet`)
- Test: `tests/test_pycheck.py`

**Interfaces:**
- Produces: `pycheck.check_python(src: str) -> str | None` (None = OK, else a one-line reason with the line number).

- [ ] Step 1: failing tests:
  - imports allowed: `numpy`, `scipy.*`, `math`, `cmath`, `matplotlib.*`, `functools`, `itertools`, `collections`, `copy`, `operator`, `fractions`, `statistics`, `dataclasses`, `typing`, `mmrand`; blocked: `os`, `sys`, `subprocess`, `socket`, `shutil`, `pathlib`, `importlib`, `ctypes`, `pickle`, `builtins`.
  - names blocked: `open`, `exec`, `eval`, `compile`, `__import__`, `globals`, `locals`, `vars`, `getattr`, `setattr`, `delattr`, `input`, `breakpoint`; any attribute starting with `__` (e.g. `().__class__`).
  - file I/O through NumPy/SciPy blocked: `np.load`, `np.save*`, `np.loadtxt`, `np.savetxt`, `np.genfromtxt`, `np.fromfile`, `.tofile`, `np.memmap`, `scipy.io`.
  - `test_all_saved_translations_pass_the_check` — every `benchmark/reference/*.py` and every program in `results/C_agent_large3/python/` passes (no false positives).
  - `verify_python` on a blocked program returns a non-verified result whose report names the reason; a blocked snippet returns the reason as tool text.
- [ ] Step 2: run, expect failures.
- [ ] Step 3: implement with `ast` (walk Import/ImportFrom/Name/Attribute/Call); wire into `verify_python` (blocked → failed verification with the reason as feedback, so the agent can correct it) and `_snippet`.
- [ ] Step 4: tests + full suite.
- [ ] Step 5: ledger line.

### Task 3: Random numbers injected into both runs

**Files:**
- Create: `migrator/randomness.py` (stream generation, Octave shadow `.m` sources, Python `mmrand` source)
- Modify: `migrator/run.py` (write the stream + shadows/module into every run dir), `migrator/translate.py` (`TRANSLATION_RULES`: use `mmrand`), `migrator/pipeline.py` (no "not handled" flag for random), `app/static/app.js` (flag text)
- Test: `tests/test_randomness.py`

**Interfaces:**
- Produces: `randomness.STREAM_SEED`, `randomness.write_run_files(tmp: Path) -> None`; Python module `mmrand` with `rand(*dims)`, `randn(*dims)`, `randi(imax, *dims)`, `randperm(n)`, `rng(*args)` (no-op), MATLAB argument conventions (`rand(n)` → n×n, `rand(m, n)`, `rand([m, n])`, no args → scalar float), values filled in column-major order.

- [ ] Step 1: failing tests:
  - `test_same_values_both_sides` — MATLAB `a = rand(2,3); b = randn(3); c = randi(10, 1, 4); d = randi([5 9], 2); p = randperm(6);` and its hand-written mmrand translation verify (all five variables match).
  - `test_rand_n_is_square_and_column_major` — `rand(2)` equals the first four stream values reshaped column-major on both sides.
  - `test_rng_and_seed_calls_are_ignored` — `rng(42); x = rand(1,3);` verifies.
  - `test_precheck_still_flags_random` but the verdict message no longer says "not handled".
  - `test_translator_rules_mention_mmrand`.
- [ ] Step 2: run, expect failures.
- [ ] Step 3: implement: one stream of uniforms (for `rand`, `randi` = `floor(u * (hi - lo + 1)) + lo`, `randperm` = indices of `sort(rand(1, n))`) and one of normals (`randn`), generated with NumPy from a fixed seed, written as two little-endian float64 files into each run dir; Octave shadows read with `fread` and keep a `persistent` position; `mmrand` reads with `np.fromfile` in its own module (the module is ours, not user code; Task 2 blocks `np.fromfile` only in user code). Octave's "shadows a built-in" warning is silenced in the shadow files.
- [ ] Step 4: tests + full suite.
- [ ] Step 5: ledger line.

### Task 4: Docker image and Space configuration

**Files:**
- Create: `Dockerfile`, `.dockerignore`, `space/README.md` (Space card with the YAML header: `sdk: docker`, `app_port: 7860`)
- Modify: `app/__main__.py` (`PORT` env, default host `0.0.0.0` inside the container via `MM_HOST`), `README.md` (deploy section, demo link placeholder)
- Test: `tests/test_container_files.py`

- [ ] Step 1: failing tests: the Dockerfile installs `octave`, `libseccomp2`, sets `MM_REQUIRE_SANDBOX=1`, `MM_HOST=0.0.0.0`, `MM_PORT=7860`, runs as uid 1000 (`USER`), copies `app/recordings`; `.dockerignore` excludes `.env`, `.venv`, `results`, `.octave-tracking`, `.superpowers`; `space/README.md` has `sdk: docker` and `app_port: 7860`.
- [ ] Step 2: run, expect failures.
- [ ] Step 3: write the files. Base `python:3.11-slim-bookworm`, `apt-get install --no-install-recommends octave libseccomp2`, `pip install -r requirements.txt`, `CMD python -m app --replay app/recordings` (recorded examples replay; other scripts run live).
- [ ] Step 4: tests + full suite. Building the image needs Docker (see the open question); if Docker is available, also `docker build` and run the test suite inside the image (`docker run ... pytest -q`).
- [ ] Step 5: ledger line.

### Task 5: Deploy and finish (needs the user)

- [ ] The user creates the Space and adds `MISTRAL_API_KEY` as a Space secret.
- [ ] Claude asks before uploading; upload with `huggingface_hub.upload_folder` (no git), using a token the user provides through the environment, never printed.
- [ ] Check the live Space: health, a replayed example, a forbidden script rejected, the sandbox active (`MM_REQUIRE_SANDBOX=1` without refusals).
- [ ] README: live demo link. Demo GIF: recorded by the user in a browser (Claude cannot record the screen here).

### Final review (Phases 3 and 4 together)

Fresh reviewer on the most capable model over the web app and the Phase 4 changes, then one fix pass; minors deferred to the ledger.
