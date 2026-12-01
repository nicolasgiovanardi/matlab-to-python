"""Record real runs and replay them with their original timing.

Two uses: developing the UI without spending API credits, and a demo that can't be broken by
a flaky network (recorded examples replay instantly-and-faithfully; anything else can fall
back to a real run). Recordings are keyed by the normalised MATLAB source and the mode.

    python -m app.replay record benchmark/scripts/t2_reshape_colmajor.m app/recordings [--mode agent]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import time
from pathlib import Path
from typing import Callable


def _normalise(source: str) -> str:
    return source.replace("\r\n", "\n").replace("\r", "\n").strip() + "\n"


def recording_key(source: str, mode: str) -> str:
    return hashlib.sha256(f"{mode}\n{_normalise(source)}".encode()).hexdigest()[:16]


def save_recording(directory: Path, source: str, mode: str, events: list[dict], times: list[float]) -> Path:
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{recording_key(source, mode)}.json"
    path.write_text(json.dumps({"mode": mode, "source": _normalise(source),
                                "events": [{**e, "t": round(t, 3)} for e, t in zip(events, times)]}, indent=1))
    return path


class ReplayMigrate:
    """Drop-in for ``migrate``: replays a recording when one exists for (source, mode)."""

    def __init__(self, directory: Path, speed: float = 1.0, fallback: Callable | None = None,
                 sleep: Callable[[float], None] = time.sleep):
        self.directory, self.speed, self.fallback, self.sleep = Path(directory), speed, fallback, sleep

    def __call__(self, source: str, client, on_event=None, feedback: str = "agent", **kwargs):
        path = self.directory / f"{recording_key(source, feedback)}.json"
        if not path.exists():
            if self.fallback is None:
                raise RuntimeError("No recording for this script in replay mode; pick one of the examples.")
            return self.fallback(source, client, on_event=on_event, feedback=feedback, **kwargs)
        last = 0.0
        for event in json.loads(path.read_text())["events"]:
            t = event.pop("t", last)
            self.sleep(max(0.0, t - last) / self.speed)
            last = t
            if on_event:
                on_event(event)


def record(script: Path, out_dir: Path, mode: str = "agent") -> Path:
    from migrator.llm import MistralClient
    from migrator.pipeline import migrate

    source = script.read_text()
    events, times, start = [], [], time.monotonic()

    def on_event(e: dict) -> None:
        events.append(e)
        times.append(time.monotonic() - start)
        print(e["stage"], e.get("round", ""), flush=True)

    migrate(source, MistralClient(), on_event=on_event, feedback=mode)
    return save_recording(out_dir, source, mode, events, times)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(prog="python -m app.replay")
    sub = ap.add_subparsers(dest="cmd", required=True)
    rec = sub.add_parser("record", help="run a script for real and save its events")
    rec.add_argument("script", type=Path)
    rec.add_argument("out_dir", type=Path)
    rec.add_argument("--mode", default="agent", choices=["final", "checkpoint", "agent"])
    args = ap.parse_args()
    print(record(args.script, args.out_dir, args.mode))
