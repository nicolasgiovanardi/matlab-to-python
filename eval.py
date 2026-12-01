"""Run the migration pipeline over the benchmark and write per-script results plus totals.

    python eval.py --name baseline_A [--feedback final|checkpoint] [--rounds 5] [--only 't2_*'] [--model codestral-latest]

Scripts run one at a time (the Mistral free tier has low rate limits). Each result is appended
to results/<name>/results.jsonl as soon as it is known, so an interrupted run resumes where it
stopped when started again with the same --name. results.md is regenerated from the jsonl.
"""
from __future__ import annotations

import argparse
import fnmatch
import json
import sys
from collections import defaultdict
from pathlib import Path

from migrator.pipeline import migrate
from migrator.repair import REPAIR_MODEL
from migrator.translate import TRANSLATE_MODEL

ROOT = Path(__file__).parent
SCRIPTS_DIR = ROOT / "benchmark" / "scripts"
RESULTS_DIR = ROOT / "results"

# USD per 1M tokens (input, output). Source: docs.mistral.ai/inference/pricing, checked 2026-12-01.
# Models not listed show cost "n/a"; add them from the pricing page before comparing models.
PRICES = {
    "codestral-latest": (0.30, 0.90),
    "codestral-2508": (0.30, 0.90),
}


def _tier(rel: str) -> str:
    return "external" if "/" in rel else rel[:2]


def _load(jsonl: Path) -> list[dict]:
    """Latest record per script, in first-seen order. A truncated last line (killed mid-write) is skipped."""
    if not jsonl.exists():
        return []
    latest: dict[str, dict] = {}
    for line in jsonl.read_text().splitlines():
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        latest[rec["script"]] = rec
    return list(latest.values())


def _cost(rec: dict) -> float | None:
    price = PRICES.get(rec.get("model", ""))
    repair = rec.get("repair_model")
    # Tokens aren't split per model, so a run that mixes models is priced only if both prices match.
    if price is None or (repair and PRICES.get(repair) != price):
        return None
    return (rec.get("prompt_tokens", 0) * price[0] + rec.get("completion_tokens", 0) * price[1]) / 1e6


def write_markdown(records: list[dict], path: Path, name: str) -> Path:
    api_errors = [r for r in records if r["verdict"] == "api_error"]
    records = [r for r in records if r["verdict"] != "api_error"]
    n = len(records)
    verified = sum(r["verdict"] == "verified" for r in records)
    final_only = sum(r["verdict"] == "verified_final_only" for r in records)
    settings = sorted({f"model={r.get('model')}, feedback={r.get('feedback', 'final')}"
                       + (f", repair_model={r['repair_model']}" if r.get("repair_model") else "") for r in records})
    lines = [f"# Evaluation: {name}", "", "Settings: " + "; ".join(settings), "",
             f"**Verified: {verified}/{n}** (every checkpoint and every final variable matched)", ""]
    if final_only:
        lines += [f"Also {final_only} verified on final variables only (checkpoints unavailable).", ""]
    if api_errors:
        lines += [f"**API errors: {len(api_errors)}** (not counted; rerun with the same --name to retry): "
                  + ", ".join(r["script"] for r in api_errors), ""]

    by_tier: dict[str, list[dict]] = defaultdict(list)
    for r in records:
        by_tier[r["tier"]].append(r)
    lines += ["| Tier | Verified |", "|---|---|"]
    for tier in sorted(by_tier):
        rs = by_tier[tier]
        lines.append(f"| {tier} | {sum(r['verdict'] == 'verified' for r in rs)}/{len(rs)} |")

    tin = sum(r.get("prompt_tokens", 0) for r in records)
    tout = sum(r.get("completion_tokens", 0) for r in records)
    costs = [_cost(r) for r in records]
    cost = "n/a" if any(c is None for c in costs) else f"${sum(costs):.4f}"
    secs = sum(r.get("elapsed", 0.0) for r in records)
    tools = sum(r.get("tool_calls", 0) for r in records)
    lines += ["", f"Tokens: {tin} in / {tout} out · estimated cost: {cost} · total time: {secs:.0f} s"
              + (f" · repair tool calls: {tools}" if tools else ""), "",
              "| Script | Verdict | Rounds | Checkpoints | Final vars | Tokens in/out | Time (s) | Note |",
              "|---|---|---|---|---|---|---|---|"]
    for r in records:
        note = str(r.get("message", "")).replace("|", "\\|").replace("\n", " ")[:120]
        if r.get("flags"):
            note = f"[flags: {', '.join(r['flags'])}] {note}"
        ck = f"{r.get('checkpoints_matched', 0)}/{r['checkpoints_total']}" if r.get("checkpoints_total") else "n/a"
        lines.append(f"| {r['script']} | {r['verdict']} | {r.get('rounds', 0)} | {ck} | "
                     f"{r.get('matched', 0)}/{r.get('total', 0)} | "
                     f"{r.get('prompt_tokens', 0)}/{r.get('completion_tokens', 0)} | "
                     f"{r.get('elapsed', 0.0):.1f} | {note} |")
    path.write_text("\n".join(lines) + "\n")
    return path


def run_eval(name: str, client=None, rounds: int = 5, only: str | None = None,
             model: str = TRANSLATE_MODEL, scripts_dir: Path = SCRIPTS_DIR,
             results_dir: Path = RESULTS_DIR, feedback: str = "final",
             repair_model: str | None = None) -> Path:
    """Evaluate every benchmark script not already in results/<name>/results.jsonl. Returns results.md."""
    out_dir = results_dir / name
    out_dir.mkdir(parents=True, exist_ok=True)
    jsonl, md = out_dir / "results.jsonl", out_dir / "results.md"
    existing = _load(jsonl)
    for key, value in (("model", model), ("feedback", feedback), ("max_rounds", rounds)):
        other = {r.get(key) for r in existing if r.get(key) is not None} - {value}
        if other:
            raise SystemExit(f"results/{name} already holds runs with {key}={other.pop()}; "
                             f"use a new --name instead of mixing {key}={value} into it")
    done = {r["script"] for r in existing if r["verdict"] != "api_error"}

    scripts = sorted(scripts_dir.rglob("*.m"))
    rels = [p.relative_to(scripts_dir).as_posix() for p in scripts]
    todo = [(p, rel) for p, rel in zip(scripts, rels)
            if rel not in done and (only is None or fnmatch.fnmatch(rel, only))]

    if todo and client is None:
        from migrator.llm import MistralClient
        client = MistralClient()

    try:
        for i, (path, rel) in enumerate(todo, 1):
            print(f"[{i}/{len(todo)}] {rel} ...", flush=True)
            rec = {"script": rel, "tier": _tier(rel), "model": model, "feedback": feedback, "max_rounds": rounds}
            extra = {}
            if feedback == "agent":
                rec["repair_model"] = repair_model or REPAIR_MODEL
                extra["repair_model"] = repair_model or REPAIR_MODEL
            try:
                res = migrate(path.read_text(), client, max_rounds=rounds, model=model, feedback=feedback, **extra)
                rec.update(verdict="api_error" if res.api_error else res.verdict, rounds=len(res.rounds), matched=res.matched,
                           total=res.total, prompt_tokens=res.usage.prompt_tokens,
                           completion_tokens=res.usage.completion_tokens,
                           checkpoints_matched=res.checkpoints_matched,
                           checkpoints_total=res.checkpoints_total, flags=res.flags, tool_calls=res.tool_calls,
                           elapsed=round(res.elapsed, 2),
                           message=f"API error: {res.api_error}" if res.api_error else res.message)
                if res.best_python:   # kept for auditing what was verified (e.g. hardcoded values)
                    py_path = out_dir / "python" / Path(rel).with_suffix(".py")
                    py_path.parent.mkdir(parents=True, exist_ok=True)
                    py_path.write_text(res.best_python + "\n")
            except Exception as e:  # one broken script must not stop the run
                rec.update(verdict="failed", rounds=0, matched=0, total=0, message=f"crash: {e!r}")
            print(f"    -> {rec['verdict']} ({rec['matched']}/{rec['total']})", flush=True)
            with open(jsonl, "a") as f:
                f.write(json.dumps(rec) + "\n")
    finally:
        write_markdown(_load(jsonl), md, name)
    return md


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--name", required=True, help="run name; results go to results/<name>/")
    ap.add_argument("--rounds", type=int, default=5)
    ap.add_argument("--only", help="glob on the script path relative to benchmark/scripts, e.g. 't2_*'")
    ap.add_argument("--model", default=TRANSLATE_MODEL)
    ap.add_argument("--feedback", choices=["final", "checkpoint", "agent"], default="final",
                    help="'final' = approach A, 'checkpoint' = first divergence + rewrite (C-lite), "
                         "'agent' = tool-using repair agent (C)")
    ap.add_argument("--repair-model", help=f"model for the repair agent (default: {REPAIR_MODEL})")
    args = ap.parse_args(argv)
    md = run_eval(args.name, rounds=args.rounds, only=args.only, model=args.model, feedback=args.feedback,
                  repair_model=args.repair_model)
    print(md.read_text())
    return 0


if __name__ == "__main__":
    sys.exit(main())
