"""Align MATLAB and Python checkpoint recordings and locate the first divergence.

Why it is built this way:

* **MATLAB order is the timeline.** Statuses are listed in the order the MATLAB program recorded
  them, so "first divergence" means the earliest point in the *original* program where the
  translation went wrong. That point has a MATLAB line number, which is what an engineer (or
  the repair agent) needs to look at.
* **Per-variable alignment by occurrence, as a monotonic subsequence.** The k-th MATLAB value of
  ``x`` is compared with Python's recordings of ``x`` in order. A faithful translation sometimes
  takes two statements for one MATLAB assignment (``x = ...; x = x.reshape(...)``), which leaves
  an extra intermediate recording in Python. So the k-th MATLAB value may match *any later*
  Python recording, but never an earlier one. Python must still go through the same values in
  the same order, and the final value is checked again by the workspace comparison.
* **Crash vs missing.** If Python crashed, checkpoints it never produced are ``not_reached``
  (the useful message is "matched up to here, then crashed"). If it finished without producing
  them, they are ``missing`` (it computed the value under another name, or not at all).
* **Verification is all-or-nothing.** ``ok`` needs every MATLAB checkpoint matched, no truncated
  recording, and at least one checkpoint. Nothing compared means nothing verified.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Literal

from migrator.compare import ATOL, RTOL, Mismatch, compare_values
from migrator.instrument_m import Site
from migrator.run import Checkpoint

Status = Literal["match", "mismatch", "missing", "not_reached"]


@dataclass
class CheckpointStatus:
    index: int
    name: str
    occurrence: int
    site: Site | None
    status: Status
    mismatch: Mismatch | None = None


@dataclass
class CheckpointReport:
    statuses: list[CheckpointStatus] = field(default_factory=list)
    python_crashed: bool = False
    truncated: bool = False

    @property
    def total(self) -> int:
        return len(self.statuses)

    @property
    def matched(self) -> int:
        return sum(s.status == "match" for s in self.statuses)

    @property
    def ok(self) -> bool:
        return self.total > 0 and self.matched == self.total and not self.truncated

    @property
    def first_divergence(self) -> CheckpointStatus | None:
        return next((s for s in self.statuses if s.status != "match"), None)

    def summary(self, matlab_src: str | None = None, limit: int = 2000) -> str:
        lines = [f"Checkpoints matched: {self.matched}/{self.total} (in MATLAB execution order)."]
        if self.truncated:
            lines.append("Recording was truncated (too many checkpoints); verification is incomplete.")
        d = self.first_divergence
        if d is not None:
            lines.append(f"First divergence: {_describe_location(d, matlab_src)}")
            if d.status == "mismatch" and d.mismatch is not None:
                lines.append("  " + d.mismatch.describe())
            elif d.status == "not_reached":
                lines.append("  The Python program crashed before producing this value.")
            elif d.mismatch is not None:
                lines.append(f"  Python never produced this value: its '{d.name}' still differs "
                             "(did the assignment have no effect, e.g. writing into a copy?)")
                lines.append("  " + d.mismatch.describe())
            else:
                lines.append("  Python never produced this value (no matching variable name, or not computed).")
            before = [s.name for s in self.statuses[: d.index] if s.status == "match"]
            if before:
                uniq = list(dict.fromkeys(before))
                lines.append("Everything before it matched: " + ", ".join(uniq[:20])
                             + (" ..." if len(uniq) > 20 else ""))
            later = sum(s.status != "match" for s in self.statuses[d.index + 1:])
            if later:
                lines.append(f"{later} later checkpoint(s) also don't match (often a consequence of this one).")
        text = "\n".join(lines)
        return text if len(text) <= limit else text[: limit - 15] + "\n...(truncated)"


def _ordinal(n: int) -> str:
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def _describe_location(s: CheckpointStatus, matlab_src: str | None) -> str:
    if "#" in s.name:
        fname, out = s.name.split("#", 1)
        what = f"output {out} of local function '{fname}' ({_ordinal(s.occurrence)} call)"
    else:
        what = f"variable '{s.name}' ({_ordinal(s.occurrence)} assignment)"
    if s.site is None:
        return what
    if s.site.end_line > s.site.line:
        where = f"after MATLAB lines {s.site.line}-{s.site.end_line}"
    else:
        where = f"after MATLAB line {s.site.line}"
    text = ""
    if matlab_src:
        src_lines = matlab_src.splitlines()
        if 0 < s.site.line <= len(src_lines):
            text = src_lines[s.site.line - 1].strip()
            if s.site.end_line > s.site.line:
                text += "  ...  end"
            text = f": `{text}`"
    return f"{what}, {where}{text}"


def _candidates(name: str) -> list[str]:
    if "#" in name:
        fname, out = name.split("#", 1)
        return [name, f"{fname}_m#{out}"]
    return [name, f"{name}_m"]


_KIND_RANK = {"value": 0, "off_by_one": 0, "transposed": 0, "shape": 1, "type": 2, "missing": 2}


def _closest_mismatch(mc: Checkpoint, candidates: list[Checkpoint], rtol: float, atol: float) -> Mismatch | None:
    """Report against the Python recording closest to the expected value (same shape first, then
    the smallest error), not simply the next one. Example: an intermediate 0-based index array
    followed by its +1 version. The +1 version shows the real problem (wrong order), while the
    first would suggest an off-by-one that was already fixed."""
    mismatches = [m for c in candidates if (m := compare_values(mc.name, mc.value, c.value, rtol, atol))]
    if not mismatches:
        return None
    return min(mismatches, key=lambda m: (_KIND_RANK.get(m.kind, 3),
                                          m.max_abs_err if m.max_abs_err is not None else float("inf")))


def compare_checkpoints(matlab: list[Checkpoint], python: list[Checkpoint], matlab_sites: list[Site],
                        python_crashed: bool, truncated: bool = False,
                        rtol: float = RTOL, atol: float = ATOL) -> CheckpointReport:
    sites = {s.id: s for s in matlab_sites}
    py_by_name: dict[str, list[Checkpoint]] = defaultdict(list)
    for c in python:
        py_by_name[c.name].append(c)

    report = CheckpointReport(python_crashed=python_crashed, truncated=truncated)
    occurrence: dict[str, int] = defaultdict(int)
    last_match: dict[str, int] = {}   # index of the Python recording matched last, per name
    for i, mc in enumerate(matlab):
        occurrence[mc.name] += 1
        seq = next((py_by_name[c] for c in _candidates(mc.name) if c in py_by_name), [])
        start = last_match.get(mc.name, 0)
        # The last matched recording may match again (MATLAB re-assigned an unchanged value);
        # only equal values match, so this can't hide a difference.
        found = next((j for j in range(start, len(seq))
                      if compare_values(mc.name, mc.value, seq[j].value, rtol, atol) is None), None)
        site = sites.get(mc.site)
        fresh = seq[last_match[mc.name] + 1:] if mc.name in last_match else seq
        if found is not None:
            last_match[mc.name] = found
            st = CheckpointStatus(i, mc.name, occurrence[mc.name], site, "match")
        elif fresh:
            st = CheckpointStatus(i, mc.name, occurrence[mc.name], site, "mismatch",
                                  _closest_mismatch(mc, fresh, rtol, atol))
        else:
            # Nothing new to compare with. If Python recorded this name before, say how its last
            # value differs: typically an assignment that had no effect (written into a copy).
            mm = _closest_mismatch(mc, seq, rtol, atol) if seq else None
            st = CheckpointStatus(i, mc.name, occurrence[mc.name], site,
                                  "not_reached" if python_crashed else "missing", mm)
        report.statuses.append(st)
    return report
