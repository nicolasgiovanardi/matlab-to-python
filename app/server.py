"""FastAPI server: JSON API + Server-Sent Events for live progress, and the static frontend.

The server is thin on purpose: all logic (queueing, validation, rate limits, replay) lives in
``app.runs.RunManager``; the pipeline lives in ``migrator``. The API key stays server-side.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import uuid
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app.runs import InputError, RateLimited, RunManager

ROOT = Path(__file__).resolve().parent.parent
STATIC = Path(__file__).resolve().parent / "static"
COOKIE = "mm_client"

# Curated demo examples (shown in the example picker).
EXAMPLES = [
    ("t2_reshape_colmajor", "Lab: reshaping a matrix",
     "reshape, A(:) and linear indexing. NumPy orders elements row by row by default, MATLAB column by column."),
    ("t3_fft_spectrum", "Lab: FFT of a two-tone signal",
     "One-sided spectrum of a two-tone signal. In NumPy, a slice shares memory with the original array."),
    ("t4_structs_cells", "Lab: sensor data in structs and cells",
     "A sensor list built field by field. Struct arrays grow the way MATLAB's do."),
    ("t4_local_functions", "Lab: functions and recursion",
     "Several return values and recursion. The outputs of every call are checked."),
    ("external/ext_linear_regression", "Homework: linear regression",
     "Gradient descent on a fixed dataset, from TheAlgorithms/MATLAB-Octave (MIT)."),
    ("t2_logical_find", "Lab: find and logical masks",
     "find returns indices starting at 1, and A(mask) reads the matrix column by column."),
]


class RunRequest(BaseModel):
    source: str
    mode: str = "agent"


def create_app(manager: RunManager | None = None) -> FastAPI:
    app = FastAPI(title="MATLAB → Python, verified", docs_url=None, redoc_url=None)
    app.state.manager = manager or RunManager()
    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    def client_key(request: Request) -> tuple[str, str | None]:
        """Rate-limit key = the visitor's IP address, not the cookie, which a script can simply
        drop (review finding). Behind a proxy that sets X-Forwarded-For (Hugging Face, most
        hosts), set MM_TRUST_PROXY=1 to use the first address in that header; never trust the
        header otherwise, since any client can send it. The cookie is still set for the browser."""
        ip = request.client.host if request.client else "unknown"
        if os.environ.get("MM_TRUST_PROXY") == "1":
            forwarded = request.headers.get("x-forwarded-for", "")
            ip = forwarded.split(",")[0].strip() or ip
        new = None if request.cookies.get(COOKIE) else uuid.uuid4().hex
        return f"ip:{ip}", new

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(STATIC / "index.html")

    @app.get("/api/health")
    def health():
        return {"ok": True}

    @app.get("/api/examples")
    def examples():
        out = []
        for ex_id, title, description in EXAMPLES:
            path = ROOT / "benchmark" / "scripts" / f"{ex_id}.m"
            out.append({"id": ex_id, "title": title, "description": description, "source": path.read_text()})
        return out

    @app.post("/api/runs")
    def create_run(body: RunRequest, request: Request):
        key, new_cookie = client_key(request)
        try:
            run = app.state.manager.submit(body.source, body.mode, key)
        except InputError as e:
            raise HTTPException(400, str(e))
        except RateLimited as e:
            return JSONResponse({"detail": f"Rate limit reached (10 runs per hour). Try again in "
                                           f"{e.retry_after // 60 + 1} min."},
                                status_code=429, headers={"Retry-After": str(e.retry_after)})
        resp = JSONResponse({"run_id": run.id})
        if new_cookie:
            resp.set_cookie(COOKIE, new_cookie, max_age=30 * 24 * 3600, httponly=True, samesite="lax")
        return resp

    @app.get("/api/runs/{run_id}")
    def run_status(run_id: str):
        run = app.state.manager.get(run_id)
        if run is None:
            raise HTTPException(404, "Unknown run (runs are kept for one hour).")
        terminal = next((e for e in reversed(run.events) if e["stage"] in ("verdict", "error")), None)
        return {"id": run.id, "status": run.status, "mode": run.mode,
                "result": terminal if terminal and terminal["stage"] == "verdict" else None,
                "error": terminal["message"] if terminal and terminal["stage"] == "error" else None}

    @app.get("/api/runs/{run_id}/events")
    async def run_events(run_id: str, request: Request, start: int = 0):
        manager: RunManager = app.state.manager
        if manager.get(run_id) is None:
            raise HTTPException(404, "Unknown run (runs are kept for one hour).")
        last_id = (request.headers.get("last-event-id") or "").strip()
        if re.fullmatch(r"-?[0-9]+", last_id):      # ASCII digits only ("²".isdigit() is True)
            start = int(last_id) + 1

        async def gen():
            # Asynchronous, polling the manager: an open stream costs no thread (review minor).
            i, idle = max(0, start), 0.0
            while True:
                snap = manager.snapshot(run_id, i)
                if snap is None:
                    break
                events, finished = snap
                for event in events:
                    yield f"id: {event['seq']}\ndata: {json.dumps(event)}\n\n"
                i += len(events)
                if finished and not events:
                    break
                if events:
                    idle = 0.0
                    continue
                await asyncio.sleep(0.2)
                idle += 0.2
                if idle >= 15:
                    idle = 0.0
                    yield ": keep-alive\n\n"
            yield "event: end\ndata: {}\n\n"

        return StreamingResponse(gen(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    return app
