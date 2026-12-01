"""Verify one Python translation against a MATLAB reference: instrument, run, compare.

The MATLAB side is prepared once per migration (``prepare_reference``) and reused for every
round. If instrumentation isn't possible on either side, the comparison falls back to final
variables only and says so in ``note``. A fallback can never produce ``verified``.
"""
from __future__ import annotations

from dataclasses import dataclass

from migrator.checkpoints import CheckpointReport, compare_checkpoints
from migrator.compare import CompareReport, compare_workspaces
from migrator.instrument_m import InstrumentError, Site, instrument_matlab
from migrator.instrument_py import instrument_python, remap_traceback
from migrator.run import RunResult, run_octave, run_python
from migrator.pycheck import check_python


@dataclass
class MatlabReference:
    run: RunResult              # instrumented run (or the plain run after a fallback)
    sites: list[Site] | None    # None = no checkpoints available
    note: str | None = None


@dataclass
class Verification:
    python_run: RunResult
    final: CompareReport | None          # None when the Python run failed
    checkpoints: CheckpointReport | None  # None when checkpoints weren't available
    traceback: str | None = None         # Python traceback with original line numbers
    note: str | None = None

    @property
    def verified(self) -> bool:
        return bool(self.final and self.final.ok and self.checkpoints and self.checkpoints.ok)

    @property
    def final_ok(self) -> bool:
        return bool(self.final and self.final.ok)

    def aliasing_suspects(self) -> list[str]:
        """Variables that matched at every recorded assignment but differ at the end.

        Nothing assigned them a wrong value, so they were changed *without* an assignment. In
        NumPy that almost always means shared memory: the variable is a view of another array
        (B = A, B = A.reshape(...), B = A[1:]) that was later modified in place.
        """
        if not (self.final and self.checkpoints):
            return []
        recorded_ok = {}
        for s in self.checkpoints.statuses:
            recorded_ok[s.name] = recorded_ok.get(s.name, True) and s.status == "match"
        return [m.name for m in self.final.mismatches
                if m.kind != "missing" and recorded_ok.get(m.name.split(".")[0].split("{")[0])]

    def summary(self, matlab_src: str | None = None, limit: int = 2500) -> str:
        """The feedback text shared by the retry prompt and the repair agent."""
        run = self.python_run
        if not run.ok:
            if run.status == "blocked":
                text = (f"The Python program was not run. {run.error}. Use only NumPy, SciPy and math, "
                        "with no file access.")
            elif run.status == "timeout":
                text = f"The Python script timed out ({run.error}). Look for an infinite loop."
            else:
                text = "The Python script crashed:\n" + (self.traceback or run.error or "unknown error")[-3000:]
            if self.checkpoints:
                text += "\n\n" + self.checkpoints.summary(matlab_src, limit=1200)
            return text[:limit]
        parts = []
        if self.checkpoints:
            parts.append(self.checkpoints.summary(matlab_src, limit=1500))
        if self.final and not self.final.ok:
            parts.append("Final variables: " + self.final.summary(limit=800))
            for name in self.aliasing_suspects():
                parts.append(f"Note: '{name}' matched MATLAB at every assignment but differs at the end, so it "
                             "was modified without being assigned. In NumPy this means it shares memory with "
                             "another array (a view such as B = A, A.reshape(...), A[1:], later changed in "
                             "place). Make an independent array with .copy().")
        text = "\n\n".join(parts) or "No comparison was possible."
        return text if len(text) <= limit else text[: limit - 15] + "\n...(truncated)"


def prepare_reference(matlab_src: str, plain: RunResult | None = None, timeout: float = 10.0) -> MatlabReference:
    """Run the instrumented MATLAB once. ``plain`` is the pre-check's (uninstrumented) run.

    Safety net: the instrumented run must leave exactly the same final workspace as the plain
    run. If instrumentation changed the program's behaviour in any way, checkpoints are not
    trusted and verification falls back to final variables, with the reason in ``note``.
    """
    plain = plain or run_octave(matlab_src, timeout)

    def fallback(reason: str) -> MatlabReference:
        return MatlabReference(plain, None, f"{reason}; comparing final variables only")

    try:
        code, sites = instrument_matlab(matlab_src)
    except InstrumentError as e:
        return fallback(f"MATLAB instrumentation not supported here ({e})")
    run = run_octave(code, timeout, checkpoints=True)
    if not run.ok:
        return fallback(f"instrumented MATLAB run failed ({run.error})")
    if run.checkpoints is None:
        return fallback("checkpoint recording could not be saved")
    if run.truncated:
        return fallback("too many checkpoints to record")
    if plain.ok and (set(plain.variables) != set(run.variables)
                     or not compare_workspaces(plain.variables, run.variables).ok):
        return fallback("instrumented and plain MATLAB runs differ")
    return MatlabReference(run, sites)


def verify_python(ref: MatlabReference, python_src: str, timeout: float = 10.0) -> Verification:
    note = ref.note
    blocked = check_python(python_src)
    if blocked:   # never run it; the reason goes back to the model as feedback
        run = RunResult(False, "blocked", error=f"Not allowed: {blocked}")
        return Verification(run, None, None, None, note)
    line_map = None
    if ref.sites is not None:
        try:
            nouts = {s.function: len(s.names) for s in ref.sites if s.function}
            code, _, line_map = instrument_python(python_src, with_line_map=True, nouts=nouts)
        except InstrumentError as e:
            code, note = python_src, f"Python instrumentation failed ({e})"
    else:
        code = python_src

    instrumented = line_map is not None
    run = run_python(code, timeout, checkpoints=instrumented)
    traceback = remap_traceback(run.traceback, line_map) if instrumented else run.traceback
    # Never compare against a MATLAB run that failed: an empty reference would "match" anything.
    final = compare_workspaces(ref.run.variables, run.variables) if run.ok and ref.run.ok else None
    checkpoints = None
    if instrumented:
        checkpoints = compare_checkpoints(ref.run.checkpoints or [], run.checkpoints or [], ref.sites,
                                          python_crashed=not run.ok,
                                          truncated=ref.run.truncated or run.truncated)
    return Verification(run, final, checkpoints, traceback, note)
