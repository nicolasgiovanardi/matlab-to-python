# MATLAB to Python, with proof

Engineering teams have years of MATLAB code they would like to move to Python. An LLM can
translate it, but nobody can ship a translation they can't trust. This tool translates a MATLAB
script to NumPy/SciPy **and proves the result is numerically equivalent**. It runs both
programs, compares every intermediate value against GNU Octave, and when they differ, a repair
agent finds the first divergence and fixes it.

**Built on Mistral models,** through the Mistral API: **Codestral** writes the translation and
**Mistral Large** drives the repair agent with function calling. The checking itself is done by
the tool, never by a model.

The tool is built for migrating codebases. The demo shows it on course lab scripts, because that's
where most engineers first meet MATLAB and where a student who'd rather work in Python needs a
translation they can trust.

**Demo:** [huggingface.co/spaces/nicolasgiovanardi/matlab-to-python](https://huggingface.co/spaces/nicolasgiovanardi/matlab-to-python)
(recorded runs replayed in the browser; run it locally to check your own scripts).

![The reshape example: the first translation differs at line 8, the repair agent fixes it, and all 12 checkpoints match](docs/demo.gif)

## How it works

1. **Pre-check.** The MATLAB script runs in GNU Octave. If Octave can't run it, nothing can be
   verified, so it is not translated ("can't verify").
2. **Translate.** Codestral (Mistral) writes a Python version that keeps MATLAB's variable names.
3. **Instrument both programs.** The tool (never the model) records every variable after each
   top-level statement, plus the return values of local functions at each call.
4. **Compare.** Recordings are aligned by variable and assignment number and compared within
   `rtol=1e-6, atol=1e-9`. MATLAB/NumPy differences are normalised: 1×N vs 1-D, cells vs
   lists, structs vs dicts. The report names the **first divergence** with its MATLAB line,
   and its kind (value, shape, transposed, off-by-one, missing).
5. **Repair.** A tool-using agent (Mistral Large, with Mistral function calling) reads both programs, asks for
   MATLAB's expected values, runs Python snippets to test a hypothesis, and submits a fix. The
   fix is verified on the spot. Limits: 5 rounds, 8 tool calls per round.

**Verified** means every checkpoint *and* every final variable matched. Anything less is
reported as partial, with the details.

## Results

Same code, same day, single runs. Translation by `codestral-latest` in every mode. Each mode
gets 5 rounds per script.

| Mode | 15 development scripts | 5 external scripts | Total |
|---|---|---|---|
| Retry, told only the final mismatches | 9 | 1 | **10/20** |
| Retry, told the first divergence | 10 | 2 | **12/20** |
| Repair agent (Mistral Large) | 15 | 4 | **19/20** |

- The development scripts are mine (`benchmark/scripts/`): basics, indexing traps
  (column-major, `find`, `end`), signal processing (`filter`, `conv`, FFT, RK4) and structure
  (local functions, structs, cells).
- The external scripts come from
  [TheAlgorithms/MATLAB-Octave](https://github.com/TheAlgorithms/MATLAB-Octave) (MIT), wrapped
  in small drivers (`benchmark/scripts/external/SOURCES.md`).
- The one miss in every mode is `ext_heap_sort`: Octave can't run nested functions in a script,
  so it is honestly reported as "can't verify".
- After the agent was changed to keep its last call for submitting a fix, and to be nudged
  toward testing instead of only reading values, a re-run scored the same 19/20 with fewer
  resources: 22 tool calls instead of 35, 6 minutes instead of 21, and 114k tokens instead of
  206k. The hardest script, `t4_structs_cells`, went from 3 attempts and 15 minutes to 2
  attempts and 2 minutes ([`docs/results/C_agent_large3.md`](docs/results/C_agent_large3.md)).
- Full per-script tables are in [`docs/results/`](docs/results/). The programs behind each
  "verified" are saved by `eval.py` and were checked for hardcoded answers.

**Caveats.** These are single runs, and model output varies between runs by about ±2 scripts on
the retry modes. Some feedback hints (aliasing, writes into copies) were developed while looking
at one development script. The external scripts are the fairer test.

## Related work

- **Rule-based converters** such as [SMOP](https://github.com/victorlei/smop) and
  [matlab2python](https://github.com/ebranlard/matlab2python) rewrite syntax, but don't check
  that the result computes the same numbers.
- **[arbablatif/matlab-to-python-agent](https://github.com/arbablatif/matlab-to-python-agent)**
  is the closest LLM project: it compares the *final* variables with values saved from a MATLAB
  run and retries with the failing checks. That corresponds to the first row of the results table
  above.

What this project adds:
- **Intermediate checkpoints and first-divergence localisation.** Every variable is compared
  after each statement, so a mismatch is reported at the line where it starts, not only at the end.
- **A tool-using repair agent.** It inspects expected values and tests fixes in Python before
  submitting them.
- **A measured comparison of the three feedback strategies** on the same 20 scripts, 5 of them by
  other authors.
- **No MATLAB licence needed, and safe to expose:** a live Octave reference, a sandbox, and
  injected random numbers.

## Run it

Requirements: Python ≥ 3.11, GNU Octave, and a Mistral API key in `.env` (`MISTRAL_API_KEY=...`).
If `octave` isn't on your PATH, also set `OCTAVE_BIN=...`.

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt

python -m migrator path/to/script.m            # command line: translate, verify, repair
python -m app                                  # web app on http://127.0.0.1:8000
python -m app --replay app/recordings          # replays recorded examples, no API cost
python eval.py --name my_run --feedback agent  # benchmark
pytest                                         # tests (need Octave)
```

## Deploy

**Online demo.** The public demo is a free Hugging Face *static* Space that replays real recorded
runs in the browser (no server, no code execution). Build it with
`python -m app.static_site dist/ --repo-url <GitHub URL>` and upload the `dist/` folder; the Space
card is `space/README.md`.

**Live server.** The `Dockerfile` builds an image with GNU Octave from Debian and the app on port
7860, running as uid 1000 with the sandbox required and the app's files read-only. Pass the key as
an environment variable (`MISTRAL_API_KEY`):

```bash
docker build -t matlab-migrator .
docker run --rm -p 7860:7860 -e MISTRAL_API_KEY=... matlab-migrator
docker run --rm matlab-migrator pytest -q      # the test suite inside the image
```

Behind a reverse proxy, also set `MM_TRUST_PROXY=1` so the per-visitor limit (10 runs per hour)
uses the visitor's address from `X-Forwarded-For`; a global cap of 100 live runs per hour
protects the API budget either way.

## Limits

- **Not supported:** Simulink, `classdef`, GUIs, MEX files, toolbox functions Octave lacks, and
  multi-file projects.
- **Partial support:** plots are translated but not compared. Clocks (`tic`, `toc`, `now`) are
  flagged and not compared.
- **Random numbers:** `rand`, `randn`, `randi`, `randperm` and `rng` work. MATLAB's and NumPy's
  generators differ, so both runs read the same pre-generated values in the same order: the
  Octave run uses replacement `rand.m`… files, the Python uses a small `mmrand` module.
- **Checkpoint coverage:** recordings happen after top-level statements and blocks, not inside
  loops. Local function calls are sampled: the first 200 user-level calls per function.
- **Sandbox:** the code under test runs under a seccomp filter (no network, no new processes,
  no signals to other processes), with CPU, memory and output limits. The server's environment,
  which holds the API key, is unreadable to it. Python is also checked before it runs: imports are
  limited to NumPy, SciPy, math and plotting, with no file access. The filter can't restrict
  which files are *read*, so a live server should run from the Docker image, which holds only the
  app (with its files read-only). The public demo is static and runs no code at all.

## License

MIT (see `LICENSE`). The external benchmark scripts in `benchmark/scripts/external/` come from
TheAlgorithms/MATLAB-Octave and keep their own MIT licence (`LICENSE-TheAlgorithms`).
