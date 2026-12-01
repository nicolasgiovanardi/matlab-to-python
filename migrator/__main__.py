"""Command line: python -m migrator path/to/script.m [--rounds N] [-o out.py]"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from migrator.pipeline import migrate


def _print_event(e: dict) -> None:
    stage, rnd = e["stage"], e["round"]
    tag = f"[round {rnd}] " if rnd else ""
    if stage == "compare":
        ck = f", {e['checkpoints_matched']}/{e['checkpoints_total']} checkpoints" if e.get("checkpoints_total") else ""
        print(f"{tag}compare: {e['matched']}/{e['total']} final variables{ck}")
    elif stage == "verdict":
        print(f"verdict: {e['verdict']} - {e['message']}")
    elif stage == "repair":
        print(f"{tag}  tool {e['tool']}({e['args'][:80]})")
    elif stage == "diagnosis":
        print(f"{tag}  diagnosis: {e['diagnosis'] or '(no fix submitted)'}")
    else:
        print(f"{tag}{stage}...")


def main(argv: list[str] | None = None, client=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m migrator", description=__doc__)
    ap.add_argument("script", type=Path, help="MATLAB .m script")
    ap.add_argument("--rounds", type=int, default=5, help="max translate/retry rounds (default 5)")
    ap.add_argument("--feedback", choices=["final", "checkpoint", "agent"], default="agent",
                    help="final: retry with final mismatches; checkpoint: retry with the first divergence; "
                         "agent: tool-using repair agent (default)")
    ap.add_argument("--repair-model", default=None, help="model for the repair agent (default: mistral-large-latest)")
    ap.add_argument("--force", action="store_true", help="overwrite the output file if it exists")
    ap.add_argument("-o", "--output", type=Path, help="where to write the Python (default: <script>.py)")
    args = ap.parse_args(argv)

    if client is None:
        from migrator.llm import MistralClient
        client = MistralClient()

    extra = {"repair_model": args.repair_model} if args.repair_model else {}
    result = migrate(args.script.read_text(), client, max_rounds=args.rounds, on_event=_print_event,
                     feedback=args.feedback, **extra)
    print(f"tokens: {result.usage.prompt_tokens} in / {result.usage.completion_tokens} out, "
          f"{result.usage.calls} calls, {result.elapsed:.1f} s")
    if result.best_python is not None:
        out = args.output or args.script.with_suffix(".py")
        if out.exists() and not args.force:
            print(f"not writing {out}: it already exists (use --force or -o)")
        else:
            out.write_text(result.best_python + "\n")
            print(f"wrote {out}")
    if result.flags:
        print(f"flags: {', '.join(result.flags)} (random numbers are injected; clocks are not compared)")
    if result.instrument_note:
        print(f"note: {result.instrument_note}")
    return 0 if result.verdict == "verified" else 1


if __name__ == "__main__":
    sys.exit(main())
