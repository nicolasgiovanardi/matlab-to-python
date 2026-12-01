"""Tool-using repair agent (spec §7.4): targets the first divergence instead of rewriting blindly.

Why it is built this way:

* **Investigate, then fix.** A plain retry only gets a report and must rewrite the whole file
  in one shot. The agent can look at the exact MATLAB and Python lines, ask for MATLAB's
  expected value at any checkpoint, and *run code*. With ``prelude_lines`` it executes the
  translation up to the divergence and inspects the state there, the way an engineer would
  in a debugger. Hypotheses get tested before a fix is submitted.
* **Submissions are checked immediately.** ``submit_fix`` verifies the program on the spot. If
  it isn't equivalent yet, the agent gets the new divergence report and keeps working within
  its budget, instead of finding out a whole round later. If the budget runs out, the best
  submission so far (most checkpoints matched) is returned.
* **Bounded and predictable.** One round = at most ``max_tool_calls`` model requests. On the
  last one the model is only offered ``submit_fix`` and must call a tool (``tool_choice="any"``).
  If it never submits, the round ends with no change. No loop can run away (spec §4).
* **Robust to model mistakes.** Malformed JSON, unknown tools and bad arguments come back to the
  model as error text inside the budget instead of crashing the run. A plain-text reply that
  contains a code block is accepted as the submission.
* **The agent can't touch verification.** It only submits Python source; checkpoints are added
  by the tool afterwards, and forged recorder calls are refused by ``instrument_python``.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field, replace
from typing import Any, Callable

import numpy as np

from migrator.compare import normalize
from migrator.pycheck import check_python
from migrator.run import run_python
from migrator.translate import SYSTEM_PROMPT as TRANSLATION_RULES
from migrator.translate import TRANSLATE_MODEL, extract_code
from migrator.verify import MatlabReference, Verification, verify_python

# Default chosen by the user after one benchmark run each (docs/results, single runs on the 15-script
# development set): Mistral Large 15/15, Devstral Medium 14/15, Codestral 13/15. The differences between
# these three are within run-to-run noise; repeats and external scripts are still to come.
REPAIR_MODEL = "mistral-large-latest"
MAX_RESULT_CHARS = 3000


@dataclass
class RepairContext:
    matlab_src: str
    python_src: str
    feedback: str
    reference: MatlabReference
    verification: Verification
    history: list[str] = field(default_factory=list)


@dataclass
class RepairOutcome:
    python_src: str | None
    diagnosis: str = ""
    tool_calls: int = 0
    trace: list[dict] = field(default_factory=list)
    verified: bool = False   # the submitted program passed verification inside the round
    attempted: list[str] = field(default_factory=list)   # diagnoses of submissions that didn't verify
    api_error: str | None = None   # the API failed mid-round; python_src is the round's best so far


def _fn(name: str, description: str, properties: dict, required: list[str]) -> dict:
    return {"type": "function", "function": {
        "name": name, "description": description,
        "parameters": {"type": "object", "properties": properties, "required": required}}}


SUBMIT_FIX = _fn("submit_fix", "Submit the complete corrected Python program. It is verified against MATLAB "
                 "immediately: if it is equivalent the round ends, otherwise you get the new verification "
                 "report and can keep working.",
                 {"diagnosis": {"type": "string", "description": "One or two sentences: what was wrong and why."},
                  "python_source": {"type": "string", "description": "The full corrected Python script."}},
                 ["diagnosis", "python_source"])

TOOLS = [
    _fn("get_divergence", "The verification report: the first checkpoint where Python differs from "
        "MATLAB (with the MATLAB line), or the Python traceback.", {}, []),
    _fn("get_expected_value", "MATLAB's value of a variable at a checkpoint (k-th recorded assignment). "
        "For local function outputs use 'fname#1', 'fname#2'.",
        {"name": {"type": "string"}, "occurrence": {"type": "integer", "description": "1-based, default 1"}},
        ["name"]),
    _fn("read_matlab", "Numbered lines of the original MATLAB script.",
        {"start": {"type": "integer"}, "end": {"type": "integer"}}, ["start", "end"]),
    _fn("read_python", "Numbered lines of the current Python translation.",
        {"start": {"type": "integer"}, "end": {"type": "integer"}}, ["start", "end"]),
    _fn("run_python_snippet", "Run Python code (numpy/scipy available, 10 s limit) and get its output and "
        "final numeric variables. With prelude_lines=N, lines 1..N of the current translation run first, "
        "so you can inspect the program's state at that point.",
        {"code": {"type": "string"}, "prelude_lines": {"type": "integer"}}, ["code"]),
    SUBMIT_FIX,
]

SYSTEM = """\
You are debugging a Python translation of a MATLAB script. Both programs were run and their \
intermediate variables compared; the Python version is not yet equivalent.

Work like an engineer with a debugger:
1. Look at the first divergence (it is in the user message; get_divergence repeats it).
2. Read the MATLAB and Python lines involved.
3. Use get_expected_value and run_python_snippet (with prelude_lines to run the translation up to a \
line) to confirm what is wrong before changing anything.
4. Call submit_fix with a short diagnosis and the COMPLETE corrected program. It is verified right \
away; if it is not equivalent yet you get the new report and can continue.
Fix the root cause at the first divergence; later mismatches are often consequences of it. You \
have a limited number of tool calls, so be efficient: make one or two calls per reply, and \
test a hypothesis with run_python_snippet instead of reading every value. Never hardcode values you saw with \
get_expected_value: the program must compute them the way the MATLAB script does (hardcoded \
copies are rejected).

The corrected program must follow the same translation rules as the original:

""" + TRANSLATION_RULES


def _numbered(src: str, start: int | None = None, end: int | None = None) -> str:
    lines = src.splitlines()
    start = max(1, start or 1)
    end = min(len(lines), end or len(lines))
    return "\n".join(f"{i}: {lines[i - 1]}" for i in range(start, end + 1)) or "(no lines in that range)"


def _show(v: Any, limit: int = 1500) -> str:
    v = normalize(v)
    if isinstance(v, np.ndarray):
        text = f"{v.dtype} shape {v.shape}:\n" + np.array2string(v, threshold=200, precision=8, max_line_width=120)
    else:
        text = repr(v)
    return text if len(text) <= limit else text[: limit - 15] + " ...(truncated)"


def _expected(ctx: RepairContext, name: str, occurrence: int = 1) -> str:
    if ctx.reference.sites is None or not ctx.reference.run.checkpoints:
        return "Checkpoints are not available for this script (final variables only)."
    hits = [c for c in ctx.reference.run.checkpoints if c.name == name]
    if not hits:
        known = sorted({c.name for c in ctx.reference.run.checkpoints})
        return f"No checkpoint named {name!r}. Recorded names: {', '.join(known[:40])}"
    if not 1 <= occurrence <= len(hits):
        return f"{name!r} was recorded {len(hits)} time(s); occurrence must be 1..{len(hits)}."
    site = next((s for s in ctx.reference.sites if s.id == hits[occurrence - 1].site), None)
    where = f" (after MATLAB line {site.line})" if site else ""
    return f"MATLAB value of {name} at its occurrence {occurrence}{where}:\n{_show(hits[occurrence - 1].value)}"


def _snippet(ctx: RepairContext, code: str, prelude_lines: int | None, timeout: float) -> str:
    prelude = "\n".join(ctx.python_src.splitlines()[: max(0, int(prelude_lines or 0))])
    blocked = check_python((prelude + "\n" + code) if prelude else code)   # the prelude too: it is the latest submission
    if blocked:
        return f"Not run. Not allowed: {blocked}. Use only NumPy, SciPy and math, with no file access."
    run = run_python((prelude + "\n" + code) if prelude else code, timeout=timeout)
    parts = []
    if run.stdout:
        parts.append("stdout:\n" + run.stdout[:1500])
    if run.status == "timeout":
        parts.append(f"The snippet timed out ({run.error}).")
    elif not run.ok:
        parts.append("error:\n" + (run.traceback or run.error or "")[-1200:])
    else:
        shown = [f"{k} = {_show(v, 200)}" for k, v in list(run.variables.items())[:15]]
        if shown:
            parts.append("final variables:\n" + "\n".join(shown))
    return "\n".join(parts) or "(no output)"


def run_tool(name: str, args: dict, ctx: RepairContext, timeout: float = 10.0) -> str:
    """Execute one read-only tool. Errors are returned as text for the model, never raised."""
    try:
        if name == "get_divergence":
            result = ctx.feedback
        elif name == "get_expected_value":
            result = _expected(ctx, str(args["name"]), int(args.get("occurrence") or 1))
        elif name == "read_matlab":
            result = _numbered(ctx.matlab_src, int(args["start"]), int(args["end"]))
        elif name == "read_python":
            result = _numbered(ctx.python_src, int(args["start"]), int(args["end"]))
        elif name == "run_python_snippet":
            result = _snippet(ctx, str(args["code"]), args.get("prelude_lines"), timeout)
        else:
            result = f"Unknown tool {name!r}. Available: {', '.join(t['function']['name'] for t in TOOLS)}"
    except (KeyError, TypeError, ValueError) as e:
        result = f"Error: bad arguments for {name} ({type(e).__name__}: {e}). Check the tool's parameters."
    return result if len(result) <= MAX_RESULT_CHARS else result[: MAX_RESULT_CHARS - 15] + " ...(truncated)"


def _first_message(ctx: RepairContext) -> str:
    parts = [f"MATLAB script:\n{_numbered(ctx.matlab_src)}",
             f"Current Python translation:\n{_numbered(ctx.python_src)}",
             f"Verification report:\n{ctx.feedback}"]
    if ctx.history:
        parts.append("Diagnoses from earlier repair rounds (they did not fully fix it):\n"
                     + "\n".join(f"- {h}" for h in ctx.history))
    return "\n\n".join(parts)


def _score(v: Verification) -> tuple:
    return (v.verified, v.checkpoints.matched if v.checkpoints else 0,
            len(v.final.matched) if v.final else 0)


def _numeric_literals(src: str) -> list[np.ndarray]:
    """Array-like literals in Python source: lists/tuples of 2+ numbers (nested lists flattened)."""
    import ast

    def numbers(node) -> list[float] | None:
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            return [float(node.value)]
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
            inner = numbers(node.operand)
            return [-x for x in inner] if inner and len(inner) == 1 else None
        if isinstance(node, (ast.List, ast.Tuple)):
            out = []
            for elt in node.elts:
                got = numbers(elt)
                if got is None:
                    return None
                out.extend(got)
            return out
        return None

    try:
        tree = ast.parse(src)
    except SyntaxError:
        return []
    found = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.List, ast.Tuple)):
            vals = numbers(node)
            if vals and len(vals) >= 2:
                found.append(np.array(vals))
    return found


def _hardcodes(src: str, revealed: list[np.ndarray]) -> bool:
    """Does the program contain a literal copy of a value revealed by get_expected_value?"""
    for lit in _numeric_literals(src):
        for val in revealed:
            if val.size == lit.size and np.allclose(val.ravel(order="F"), lit, rtol=1e-9, atol=1e-12) \
                    or val.size == lit.size and np.allclose(val.ravel(), lit, rtol=1e-9, atol=1e-12):
                return True
    return False


def repair(ctx: RepairContext, client, model: str = REPAIR_MODEL, max_tool_calls: int = 8,
           on_tool: Callable[[dict], None] | None = None, timeout: float = 10.0) -> RepairOutcome:
    ctx = replace(ctx, history=list(ctx.history))   # the tools follow the latest submission (a local copy)
    messages: list[dict] = [{"role": "system", "content": SYSTEM},
                            {"role": "user", "content": _first_message(ctx)}]
    outcome = RepairOutcome(None)
    # Baseline = the program the round started from: only a strictly better submission is returned.
    best: tuple = (_score(ctx.verification), None, "")
    tried: set[str] = {ctx.python_src.strip()}
    revealed: list[np.ndarray] = []   # numeric arrays shown by get_expected_value (anti-hardcoding)

    def check(src: str, diagnosis: str) -> str:
        """Verify a submission. Accept it if equivalent; otherwise report and keep the best candidate."""
        nonlocal best
        if src.strip() in tried:
            return ("You already submitted this exact program (or it is the program you started from) and it "
                    "is not equivalent. Investigate further and try something different.")
        tried.add(src.strip())
        if _hardcodes(src, revealed):
            outcome.attempted.append(diagnosis)
            return ("Rejected: the program hardcodes values copied from get_expected_value. It must compute "
                    "them the way the MATLAB script does.")
        v = verify_python(ctx.reference, src, timeout=timeout)
        if v.verified:
            outcome.python_src, outcome.diagnosis, outcome.verified = src, diagnosis, True
            return "Verified: the program is equivalent to the MATLAB script."
        outcome.attempted.append(diagnosis)
        if _score(v) > best[0]:
            best = (_score(v), src, diagnosis)
        # From now on the read/run tools describe this latest submission.
        ctx.python_src, ctx.verification = src, v
        ctx.feedback = v.summary(ctx.matlab_src, limit=2500)
        return "Not equivalent yet. New verification report:\n" + ctx.feedback

    def finish() -> RepairOutcome:
        if outcome.python_src is None and best[1] is not None:
            outcome.python_src, outcome.diagnosis = best[1], best[2]
        return outcome

    def log(tool: str, args: Any, result: str, executed: bool = True) -> None:
        entry = {"tool": tool, "args": args, "result_preview": result[:300]}
        outcome.trace.append(entry)
        if on_tool and executed:   # calls refused for budget are not shown to the user
            on_tool(entry)

    # The last call of the round is reserved for submit_fix: a reply full of parallel reads must not
    # use it up, or the round ends without the agent ever being asked to submit (seen live).
    investigate_budget = max_tool_calls - 1
    tested = nudged = False

    for request in range(max_tool_calls):
        if outcome.tool_calls >= max_tool_calls:
            break
        forced = request == max_tool_calls - 1 or outcome.tool_calls >= max_tool_calls - 1
        try:
            msg = client.chat(messages, model=model, tools=[SUBMIT_FIX] if forced else TOOLS,
                              tool_choice="any" if forced else None)
        except Exception as e:  # API exhausted its retries: keep this round's best submission
            outcome.api_error = str(e)
            return finish()
        tool_calls = msg.get("tool_calls") or []
        content = msg.get("content") or ""
        if not tool_calls:
            if content.strip():   # never send back an assistant message with no content and no tool calls
                messages.append({"role": "assistant", "content": content})
            if "```" in content:  # plain-text answer with a program: treat it as a submission
                outcome.tool_calls += 1
                result = check(extract_code(content), content.split("```", 1)[0].strip())
                log("submit_fix(text)", {}, result)
                if outcome.verified:
                    return finish()
                messages.append({"role": "user", "content": result + "\nUse the tools; submit with submit_fix."})
            else:
                messages.append({"role": "user", "content": "Use the tools, and finish by calling submit_fix."})
            if forced:
                break
            continue

        messages.append({"role": "assistant", "content": content, "tool_calls": tool_calls})
        for tc in tool_calls:
            fn = (tc.get("function") if isinstance(tc, dict) else None) or {}
            name = str(fn.get("name") or "") if isinstance(fn, dict) else ""
            executed = True
            limit = max_tool_calls if name == "submit_fix" else investigate_budget
            if outcome.tool_calls >= limit:   # every tool_call_id still gets an answer
                result, args, executed = ("Not executed: the budget for investigating is used up. "
                                          "Call submit_fix with your best corrected program."), None, False
            else:
                outcome.tool_calls += 1
                raw = fn.get("arguments") if isinstance(fn, dict) else None
                try:
                    args = raw if isinstance(raw, dict) else json.loads(raw if raw is not None else "{}")
                    if not isinstance(args, dict):
                        raise ValueError("arguments must be a JSON object")
                except (json.JSONDecodeError, ValueError, TypeError) as e:
                    result, args = f"Error: invalid JSON arguments ({e}). Send a JSON object.", None
                else:
                    if name in ("submit_fix", "run_python_snippet"):
                        tested = True
                    if name == "submit_fix":
                        src = str(args.get("python_source") or "")
                        if not src.strip():
                            result = "Error: python_source is empty. Submit the complete corrected program."
                        else:
                            result = check(extract_code(src) if "```" in src else src,
                                           str(args.get("diagnosis") or "").strip())
                    else:
                        result = run_tool(name, args, ctx, timeout)
                        if name == "get_expected_value":
                            revealed.extend(_revealed_arrays(ctx, args))
            messages.append({"role": "tool", "name": name or "unknown", "content": result,
                             "tool_call_id": tc.get("id") if isinstance(tc, dict) else None})
            log(name, args, result, executed)
            if outcome.verified:
                return finish()
        if forced:
            break
        if not tested and not nudged and max_tool_calls // 2 <= outcome.tool_calls < investigate_budget:
            nudged = True
            messages.append({"role": "user", "content": (
                f"You have used {outcome.tool_calls} of {max_tool_calls} tool calls only reading. Stop "
                "reading values: test a fix with run_python_snippet now, then call submit_fix with the "
                "complete corrected program.")})
    return finish()


def _revealed_arrays(ctx: RepairContext, args: dict) -> list[np.ndarray]:
    try:
        name, occ = str(args["name"]), int(args.get("occurrence") or 1)
    except (KeyError, TypeError, ValueError):
        return []
    hits = [c for c in (ctx.reference.run.checkpoints or []) if c.name == name]
    if not 1 <= occ <= len(hits):
        return []
    v = normalize(hits[occ - 1].value)
    if isinstance(v, np.ndarray) and v.dtype.kind in "biuf" and v.size >= 2:
        return [v.astype(float)]
    return []
