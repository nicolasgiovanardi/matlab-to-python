"""Translate, run both, verify (checkpoints + final variables), retry with feedback, give a verdict.

Why it is built this way:

* **A fixed, bounded loop, not a free-form agent.** Every run does at most ``max_rounds``
  translate/retry calls and each execution has a timeout, so a demo can't hang or burn budget
  (spec anti-goal). The checkpoint and agent modes replace only the *feedback* step; the loop
  shape stays the same.
* **The reference comes from the pre-check's Octave run**, so MATLAB runs once per migration.
* **Feedback is concrete.** On a Python crash the model gets the traceback. On a mismatch it
  gets the comparison report (which variable, what kind of mismatch, first bad index, error
  size). That is all approach A can tell it: *what* is wrong at the end, not *where* it went wrong.
* **Best round wins.** Retries can make things worse, so we keep the round with the most
  matched variables (the latest one on ties) instead of the last round.
* **Honest verdicts.** ``verified`` means every checkpoint *and* every final variable matched.
  ``verified_final_only`` is only possible when checkpoints couldn't be instrumented (the reason
  is in ``instrument_note``). Final variables matching while an intermediate value differs is
  ``partial``. A script with no variables can't be verified at all.
* **Three feedback modes** for the ablation: ``final`` (approach A: what is wrong at the end),
  ``checkpoint`` (where the computation first went wrong, with the MATLAB line, then a
  whole-file rewrite) and ``agent`` (approach C: the tool-using repair agent of
  ``migrator.repair`` investigates the first divergence and submits a fix). Verification is
  identical in all three, so the comparison is fair.
* **API failures are not verdicts.** If an LLM call fails (rate limit exhausted, network down),
  the result carries ``api_error`` so the evaluation can retry that script later instead of
  counting it as a translation failure.
* **Progress events** (``on_event``) let the CLI now, and the Streamlit UI later, show each
  stage live without the pipeline knowing about either.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Callable, Literal

from migrator.checkpoints import CheckpointReport
from migrator.compare import CompareReport
from migrator.llm import Usage
from migrator.precheck import precheck
from migrator.repair import REPAIR_MODEL, RepairContext, repair
from migrator.run import RunResult
from migrator.translate import TRANSLATE_MODEL, retry, translate
from migrator.verify import Verification, prepare_reference, verify_python

Verdict = Literal["verified", "verified_final_only", "partial", "failed", "cant_verify", "rejected"]
Feedback = Literal["final", "checkpoint", "agent"]
Event = dict
MAX_TRACEBACK_CHARS = 3000


@dataclass
class Round:
    index: int
    python_src: str
    verification: Verification
    diagnosis: str = ""      # agent mode: the repair diagnosis that produced this round's program
    tool_calls: int = 0      # agent mode: tool calls spent producing this round's program

    @property
    def run(self) -> RunResult:
        return self.verification.python_run

    @property
    def report(self) -> CompareReport | None:
        return self.verification.final

    @property
    def checkpoints(self) -> CheckpointReport | None:
        return self.verification.checkpoints

    @property
    def matched(self) -> int:
        return len(self.report.matched) if self.report else 0

    @property
    def checkpoints_matched(self) -> int:
        return self.checkpoints.matched if self.checkpoints else 0


@dataclass
class MigrationResult:
    verdict: Verdict
    rounds: list[Round] = field(default_factory=list)
    best_python: str | None = None
    matched: int = 0                 # final variables matched (best round)
    total: int = 0                   # final MATLAB variables
    usage: Usage = field(default_factory=Usage)
    elapsed: float = 0.0
    message: str = ""
    flags: list[str] = field(default_factory=list)
    api_error: str | None = None     # an LLM call failed: the result is incomplete, not a real verdict
    checkpoints_matched: int = 0
    checkpoints_total: int = 0       # 0 when checkpoints weren't available
    instrument_note: str | None = None
    tool_calls: int = 0              # agent mode: total repair tool calls


def _feedback(rnd: Round, mode: Feedback, matlab_src: str) -> str:
    v, ck = rnd.verification, rnd.checkpoints
    if mode == "checkpoint" and ck is not None:
        return v.summary(matlab_src)
    if not v.python_run.ok:
        if v.python_run.status == "timeout":
            return f"The Python script timed out ({v.python_run.error}). Look for an infinite loop."
        tb = v.traceback or v.python_run.error or "unknown error"
        return "The Python script crashed:\n" + tb[-MAX_TRACEBACK_CHARS:]
    if v.final.ok:
        return ("All final variables match, but some intermediate values computed along the way "
                "differ from MATLAB's, so the translation is not equivalent yet.")
    return v.final.summary()


def _checkpoint_rows(ck: CheckpointReport | None) -> list[dict]:
    if ck is None:
        return []
    return [{"name": s.name, "occurrence": s.occurrence, "line": s.site.line if s.site else None,
             "status": s.status} for s in ck.statuses]


def migrate(matlab_src: str, client, max_rounds: int = 5,
            on_event: Callable[[Event], None] | None = None,
            model: str = TRANSLATE_MODEL, timeout: float = 10.0,
            feedback: Feedback = "final", repair_model: str = REPAIR_MODEL,
            max_tool_calls: int = 8) -> MigrationResult:
    start = time.monotonic()
    usage_before = client.usage.copy()

    def emit(stage: str, rnd: int = 0, **info) -> None:
        if on_event:
            on_event({"stage": stage, "round": rnd, **info})

    def finish(result: MigrationResult) -> MigrationResult:
        result.usage = client.usage.minus(usage_before)
        result.elapsed = time.monotonic() - start
        emit("verdict", verdict=result.verdict, matched=result.matched, total=result.total,
             checkpoints_matched=result.checkpoints_matched,
             checkpoints_total=result.checkpoints_total, message=result.message,
             best_python=result.best_python, rounds=len(result.rounds),
             usage={"prompt_tokens": result.usage.prompt_tokens,
                    "completion_tokens": result.usage.completion_tokens, "calls": result.usage.calls},
             elapsed=round(result.elapsed, 2), flags=result.flags, instrument_note=result.instrument_note,
             api_error=result.api_error, tool_calls=result.tool_calls)
        return result

    emit("precheck")
    pre = precheck(matlab_src, timeout=timeout)
    if not pre.ok:
        return finish(MigrationResult(pre.kind, message=pre.reason or "", flags=pre.flags))
    total = len(pre.reference.variables)
    if total == 0:
        return finish(MigrationResult("cant_verify", flags=pre.flags,
                                      message="The script leaves no variables to compare."))
    ref = prepare_reference(matlab_src, plain=pre.reference, timeout=timeout)
    ck_total = len(ref.run.checkpoints or []) if ref.sites is not None else 0

    def result(verdict, **kw) -> MigrationResult:
        return MigrationResult(verdict, total=total, flags=pre.flags, checkpoints_total=ck_total,
                               instrument_note=ref.note, **kw)

    rounds: list[Round] = []
    message = ""
    api_error = None
    history: list[str] = []          # agent mode: diagnoses of earlier rounds
    pending = ("", 0)                # (diagnosis, tool_calls) that produced the next round's program
    emit("translate", 1)
    try:
        python_src = translate(matlab_src, client, model=model)
    except Exception as e:  # API exhausted retries, bad model name, ...
        return finish(result("failed", message=f"Translation call failed: {e}", api_error=str(e)))

    for i in range(1, max_rounds + 1):
        emit("run", i, python_src=python_src)
        rnd = Round(i, python_src, verify_python(ref, python_src, timeout=timeout), *pending)
        rounds.append(rnd)
        done = rnd.verification.verified or (ref.sites is None and rnd.verification.final_ok)
        if rnd.report is not None or rnd.checkpoints is not None:
            emit("compare", i, matched=rnd.matched, total=total, ok=done,
                 checkpoints_matched=rnd.checkpoints_matched, checkpoints_total=ck_total,
                 checkpoints=_checkpoint_rows(rnd.checkpoints),
                 final_mismatches=[m.name for m in rnd.report.mismatches] if rnd.report else [],
                 divergence=None if done else rnd.verification.summary(matlab_src, limit=1200))
        if done:
            break
        if i == max_rounds:
            message = f"Gave up after {max_rounds} rounds."
            break
        fb = _feedback(rnd, "checkpoint" if feedback == "agent" else feedback, matlab_src)
        emit("retry", i + 1, feedback=fb)
        try:
            if feedback == "agent":
                ctx = RepairContext(matlab_src, python_src, fb, ref, rnd.verification, list(history))
                out = repair(ctx, client, model=repair_model, max_tool_calls=max_tool_calls, timeout=timeout,
                             on_tool=lambda t, n=i + 1: emit("repair", n, tool=t["tool"],
                                                            args=str(t["args"])[:200]))
                emit("diagnosis", i + 1, diagnosis=out.diagnosis, submitted=out.python_src is not None)
                if out.python_src is not None:
                    python_src = out.python_src
                    history.append(f"round {i + 1}: {out.diagnosis or '(no diagnosis given)'}")
                elif out.attempted:
                    history.append(f"round {i + 1}: no improvement; tried: " + "; ".join(out.attempted[-3:]))
                else:
                    history.append(f"round {i + 1}: no fix submitted")
                pending = (out.diagnosis if out.python_src is not None else "", out.tool_calls)
                if out.api_error:   # keep the round's best submission: verify it, then stop
                    if out.python_src is not None:
                        rounds.append(Round(i + 1, python_src, verify_python(ref, python_src, timeout=timeout),
                                            *pending))
                    message, api_error = f"Repair call failed: {out.api_error}", out.api_error
                    break
            else:
                python_src = retry(matlab_src, python_src, fb, client, model=model)
        except Exception as e:
            if feedback == "agent":   # repair() handles API errors itself; anything here is a bug
                message = f"Repair failed with an internal error: {e!r}"
            else:
                message, api_error = f"Retry call failed: {e}", str(e)
            break

    best = max(rounds, key=lambda r: (r.checkpoints_matched, r.matched, r.index))
    bv = best.verification
    if bv.verified:
        verdict: Verdict = "verified"
        message = (f"All {ck_total} checkpoints and {total} final variables match "
                   f"(round {best.index}).")
    elif ref.sites is None and bv.final_ok:
        verdict = "verified_final_only"
        message = f"All {total} final variables match (round {best.index}); checkpoints unavailable: {ref.note}"
    elif best.matched > 0 or best.checkpoints_matched > 0:
        verdict = "partial"
        ck_part = f"{best.checkpoints_matched}/{ck_total} checkpoints, " if ck_total else ""
        message = f"{ck_part}{best.matched}/{total} final variables match. {message}".strip()
    else:
        verdict = "failed"
        message = message or "No round matched any variable."
    return finish(result(verdict, rounds=rounds, best_python=best.python_src, matched=best.matched,
                         checkpoints_matched=best.checkpoints_matched, message=message,
                         api_error=api_error, tool_calls=sum(r.tool_calls for r in rounds)))
