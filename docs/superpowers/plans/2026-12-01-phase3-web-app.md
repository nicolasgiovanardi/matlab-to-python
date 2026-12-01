# Phase 3 — Web App (FastAPI + JS) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans (native). No git: progress goes in `.superpowers/phase3/progress.md`. Load `frontend-design:frontend-design` before Task 4.

**Goal:** A web app where a reviewer picks an example or pastes a `.m` file and watches translate → run → compare → repair → verdict live, with the checkpoint table as the main visual (spec §7.6). Deployable later as a Docker Space (Phase 4).

**Architecture:** `app/runs.py` is a framework-free run manager: a bounded worker pool, a per-run event log with condition-variable streaming, input validation and a per-client rate limit. `app/server.py` is FastAPI: a JSON API plus Server-Sent Events, and it serves the static frontend. `app/static/` is plain HTML/CSS/JS ES modules, with no build step and no framework. One Mistral client per run, so token accounting doesn't mix across concurrent runs.

**Tech:** FastAPI, uvicorn (`fastapi[standard]` not needed: `fastapi`, `uvicorn`), stdlib threading. The frontend uses highlight.js from cdnjs for read-only code views only.

**Spec:** §7.6 (now FastAPI + JS), §7.7 (rate limit: 10 runs/hour per session; input ≤ 300 lines), §4 (no hangs, no budget burn).

## Global Constraints
- Input: ≤ 300 lines and ≤ 20,000 characters; the static pre-check runs before anything is queued (a rejected script never reaches the LLM).
- At most `MAX_CONCURRENT_RUNS = 2` migrations at a time; others wait in the queue (the position is shown). The queue holds ≤ 20.
- Rate limit: 10 runs per hour per client (cookie id, falling back to IP).
- Runs are kept in memory for 1 hour, then dropped.
- The API key is never sent to the browser; no endpoint echoes the environment.
- Default mode `agent` (repair model Mistral Large); the UI can choose `final` / `checkpoint` / `agent`.

## Review Focus
1. **A browser that disconnects mid-run or connects late.** Expected: the run continues; reconnecting replays every event from the start, then streams live.
2. **Many clicks / several tabs.** Expected: rate limit (429 with a retry-after message), concurrency cap with a queue position; never more than 2 migrations in flight.
3. **Hostile or broken input** (empty, 10 MB, binary, `system('rm')`, 301 lines). Expected: a 4xx with a clear message before any LLM call.
4. **A pipeline exception inside a worker.** Expected: the run ends with an `error` event and the UI shows it; the worker survives.
5. **HTML injection via MATLAB source, variable names or model output.** Expected: every dynamic string is inserted as text (no `innerHTML` with untrusted data).

### Task 1: Richer pipeline events (`migrator/pipeline.py`)
- The `run` event gains `python_src` (the program verified this round). The `verdict` event gains `best_python`, `checkpoints_matched/total`, `usage` (`prompt_tokens`, `completion_tokens`, `calls`), `elapsed`, `flags`, `instrument_note`, `api_error`, `tool_calls`. The `compare` event keeps the `checkpoints` rows and adds the `final_mismatches` names.
- Tests: the event payloads in a FakeClient run contain these fields; JSON-serialisable (`json.dumps` of every event).

### Task 2: Run manager (`app/runs.py`)
```python
class InputError(ValueError): ...           # message shown to the user
class RateLimited(Exception): retry_after: int
@dataclass
class Run: id: str; status: Literal["queued","running","done","error"]; events: list[dict]; created: float; mode: str
class RunManager:
    def __init__(self, migrate_fn=migrate, client_factory=MistralClient, max_concurrent=2, max_queue=20,
                 per_hour=10, ttl=3600, clock=time.time): ...
    def submit(self, source: str, mode: str, client_key: str) -> Run      # validates, rate-limits, queues
    def stream(self, run_id: str, start: int = 0, timeout: float = 15.0) -> Iterator[dict | None]  # None = keep-alive
    def get(self, run_id: str) -> Run | None
def validate_source(source: str) -> str     # raises InputError
```
- Every event is appended with a monotonically increasing `seq`. `stream` yields stored events from `start`, then waits on a Condition, and ends after a terminal event (`verdict` or `error`). The queue position is emitted as `{"stage": "queued", "position": n}` while waiting.
- Tests (fake migrate, no Octave): validation cases (empty, too long, binary/NUL, forbidden call → InputError mentioning the reason); the rate limit (11th submission → RateLimited); the concurrency cap (3 slow fake runs → at most 2 running at once, the third queued with position 1); replay from 0 after completion returns all events; an exception in migrate → `error` event, worker continues; TTL cleanup.

### Task 3: FastAPI server (`app/server.py`, `app/__main__.py`)
- `GET /` → index.html; `/static/*`.
- `GET /api/examples` → `[{id, title, description, source}]` from a curated list (t2_reshape_colmajor, t3_fft_spectrum, t4_local_functions, ext_linear_regression, t4_structs_cells).
- `POST /api/runs {source, mode}` → `{run_id}`; 400 InputError, 429 RateLimited (`Retry-After`), 503 queue full.
- `GET /api/runs/{id}/events?from=N` → `text/event-stream` (`id: seq`, `data: json`; keep-alive comments).
- `GET /api/runs/{id}` → status + final result (verdict event) when done.
- `GET /api/health` → `{"ok": true}` (no secrets).
- `python -m app [--port 8000]` runs uvicorn.
- Tests with `fastapi.testclient.TestClient` and an injected RunManager (fake migrate): each endpoint, SSE framing and replay, status codes, the cookie is set, the health endpoint has no env.

### Task 4: Frontend (`app/static/index.html`, `app.js`, `style.css`)
- Layout per spec §7.6: header (title, example picker, upload, mode selector, GitHub link); two code panes (MATLAB editable with line numbers; Python read-only with a highlighted diff vs the previous round); a stage strip (pre-check, translate, run, compare, repair n/5, verdict); a **checkpoint table** (one row per MATLAB checkpoint: variable, occurrence, MATLAB line, status chip; rows animate as they change; click a row to highlight its MATLAB line); an agent log (tool calls and diagnosis per round); a verdict banner (verdict, checkpoints, rounds, tokens, time) with downloads (.py, report .md); an "How it works" panel.
- All untrusted text goes through `textContent`. EventSource with auto-reconnect using `Last-Event-ID`/`from`.
- Verified by running the server locally against a fake migrate (`MM_FAKE=1` env flag that swaps in a scripted pipeline for UI development) and with one real run.

### Task 5: Docs + run command
- `README` section "Run the web app locally"; `requirements.txt` gains fastapi, uvicorn.
