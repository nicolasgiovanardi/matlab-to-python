"""Decide whether a MATLAB script can be translated *and verified* before spending any LLM tokens.

Two gates:

1. **Static check** (cheap, no execution): size limit, shell escapes and forbidden calls
   (system, eval, file I/O, input). Forbidden calls are unsafe to run on a public demo, or
   can't be compared deterministically. It also flags nondeterminism (random numbers, clocks),
   which are injected (random numbers) or not compared (clocks). Comments and string literals are blanked first, so ``% system(...)``
   or ``'input'`` don't trigger false rejections.
2. **Octave dry run:** if the original doesn't run in Octave, nothing can be verified, so the
   verdict is "can't verify" rather than a blind translation (spec non-goal). The run's
   workspace is returned as the reference, so the pipeline doesn't run Octave twice.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Literal

from migrator.matlab_text import strip_comments_and_strings
from migrator.run import RunResult, run_octave

MAX_LINES = 300
FORBIDDEN = ["system", "unix", "dos", "eval", "evalin", "evalc", "feval", "input", "keyboard",
             "fopen", "load", "save", "delete", "mkdir", "rmdir", "cd", "web", "urlread", "webread",
             # Processes, indirection, files, network, foreign code, environment.
             # The sandbox already blocks processes and network; this layer rejects the script with
             # a clear reason before anything runs, and covers file access, which seccomp can't.
             "builtin", "str2func", "popen", "popen2", "fork", "exec", "spawn", "waitpid",
             "urlwrite", "websave", "webwrite", "ftp", "sftp", "java", "javaObject", "javaMethod",
             "javaArray", "javaaddpath", "py", "pyrun", "pyeval", "pyexec", "pkg", "mex",
             "mkoctfile", "autoload", "run", "source", "addpath", "rmpath", "path", "diary",
             "fileread", "textread", "textscan", "dlmread", "dlmwrite", "csvread", "csvwrite",
             "importdata", "imwrite", "imread", "audiowrite", "audioread", "print", "saveas",
             "hgsave", "savefig", "unlink", "rename", "copyfile", "movefile", "symlink", "link",
             "mkfifo", "setenv", "putenv", "unsetenv", "dir", "ls", "readdir", "glob"]
# cellfun('name', ...) calls a function by name, which would get around the list above.
_NAMED_CALL_RE = re.compile(r"\b(cellfun|arrayfun|structfun)\s*\(\s*['\"]")
RANDOM = ["rand", "randn", "randi", "randperm", "rng"]
TIME = ["tic", "toc", "clock", "now", "datetime", "cputime", "date"]


@dataclass
class PrecheckResult:
    ok: bool
    kind: Literal["ok", "rejected", "cant_verify"]
    reason: str | None = None
    flags: list[str] = field(default_factory=list)
    reference: RunResult | None = None


def _words(names: list[str]) -> re.Pattern:
    # (?<![\w.]) so that struct fields (s.load) and longer identifiers (evaluation) don't match.
    return re.compile(r"(?<![\w.])(" + "|".join(names) + r")\b")


_FORBIDDEN_RE, _RANDOM_RE, _TIME_RE = _words(FORBIDDEN), _words(RANDOM), _words(TIME)


_ASSIGN_RE = re.compile(r"(?<![\w.])([A-Za-z]\w*)\s*=(?!=)")
_MULTI_ASSIGN_RE = re.compile(r"\[([^\]]*)\]\s*=(?!=)")


def _assigned_names(code: str) -> set[str]:
    """Names the script assigns as variables (x = ..., [a, b] = ...).

    In MATLAB a name that is assigned is a variable from then on, so `cd = 0.47` (drag
    coefficient) or `load = 500` are not calls. A bare name that is never assigned is a call,
    even without parentheses (`x = input;` calls input).
    """
    names = set(_ASSIGN_RE.findall(code))
    for group in _MULTI_ASSIGN_RE.findall(code):
        names.update(re.findall(r"[A-Za-z]\w*", group))
    return names


def static_check(matlab_src: str) -> PrecheckResult:
    n_lines = len(matlab_src.splitlines())
    if n_lines > MAX_LINES:
        return PrecheckResult(False, "rejected", f"Too long: {n_lines} lines (max {MAX_LINES})")
    code = strip_comments_and_strings(matlab_src)
    variables = _assigned_names(code)
    for lineno, line in enumerate(code.splitlines(), 1):
        if line.lstrip().startswith("!"):
            return PrecheckResult(False, "rejected", f"Shell escape '!' on line {lineno} is not allowed")
        named = _NAMED_CALL_RE.search(line)
        if named:
            return PrecheckResult(False, "rejected", f"'{named.group(1)}' with a function name in quotes on "
                                                     f"line {lineno}: use a function handle (@name) instead")
        m = next((m for m in _FORBIDDEN_RE.finditer(line) if m.group(1) not in variables), None)
        if m:
            return PrecheckResult(False, "rejected",
                                  f"Forbidden call '{m.group(1)}' on line {lineno} (unsafe or not verifiable)")
    flags = []
    if _RANDOM_RE.search(code):
        flags.append("random")
    if _TIME_RE.search(code):
        flags.append("time")
    return PrecheckResult(True, "ok", flags=flags)


def precheck(matlab_src: str, timeout: float = 10.0) -> PrecheckResult:
    result = static_check(matlab_src)
    if not result.ok:
        return result
    ref = run_octave(matlab_src, timeout=timeout)
    if not ref.ok:
        label = "Octave timeout" if ref.status == "timeout" else "Octave error"
        return PrecheckResult(False, "cant_verify", f"Can't verify ({label}): {ref.error}", result.flags, ref)
    result.reference = ref
    return result
