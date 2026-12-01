"""Run the web app.

    python -m app [--host 127.0.0.1] [--port 8000]
    python -m app --replay app/recordings [--speed 4] [--replay-only]

With --replay, recorded examples are replayed with their original timing (no API cost) and
other scripts run for real; --replay-only refuses unrecorded scripts (no API key needed).
"""
import argparse
import os

import uvicorn

from app.runs import RunManager
from app.server import create_app


def main() -> None:
    ap = argparse.ArgumentParser(prog="python -m app")
    ap.add_argument("--host", default=os.environ.get("MM_HOST", "127.0.0.1"))
    ap.add_argument("--port", type=int, default=int(os.environ.get("MM_PORT", "8000")))
    ap.add_argument("--replay", default=os.environ.get("MM_REPLAY_DIR"), help="directory of recorded runs")
    ap.add_argument("--speed", type=float, default=float(os.environ.get("MM_REPLAY_SPEED", "1")))
    ap.add_argument("--replay-only", action="store_true", default=os.environ.get("MM_REPLAY_ONLY") == "1")
    args = ap.parse_args()

    # The API key lives in this process's environment: make it unreadable to child processes
    # (and anything else running as the same user) through /proc/<pid>/environ.
    from migrator.sandbox import make_parent_private
    make_parent_private()

    manager = None
    if args.replay:
        from app.replay import ReplayMigrate
        from migrator.pipeline import migrate

        def client_factory():
            if args.replay_only:
                return None
            from migrator.llm import MistralClient
            return MistralClient()

        manager = RunManager(migrate_fn=ReplayMigrate(args.replay, args.speed,
                                                      fallback=None if args.replay_only else migrate),
                             client_factory=client_factory)
    uvicorn.run(create_app(manager), host=args.host, port=args.port)


if __name__ == "__main__":
    main()
