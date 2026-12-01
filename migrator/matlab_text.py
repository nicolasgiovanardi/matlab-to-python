"""Lexical helpers for MATLAB source shared by the pre-check, the runner and the instrumenter."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Literal


def strip_comments_and_strings(src: str) -> str:
    """Blank out comments and string literals, keeping line structure.

    A quote ' opens a string unless it directly follows an identifier, a closing bracket, a dot,
    or another transpose quote. In those positions it is the transpose operator.
    """
    out_lines, in_block = [], False
    for line in src.splitlines():
        s = line.strip()
        if in_block:
            if s == "%}":
                in_block = False
            out_lines.append("")
            continue
        if s == "%{":
            in_block = True
            out_lines.append("")
            continue
        res, i, n = [], 0, len(line)
        while i < n:
            c = line[i]
            if c == "%" or line.startswith("...", i):  # comment, or continuation (rest is a comment)
                break
            if c in "'\"":
                prev = res[-1] if res else ""
                if c == "'" and (prev.isalnum() or prev in "_)]}.'"):
                    res.append(c)  # transpose
                    i += 1
                    continue
                j = i + 1
                while j < n:
                    if line[j] == c:
                        if j + 1 < n and line[j + 1] == c:  # doubled quote = escaped quote
                            j += 2
                            continue
                        break
                    j += 1
                res.append(c + " " * max(0, j - i - 1) + c)
                i = j + 1
                continue
            res.append(c)
            i += 1
        out_lines.append("".join(res))
    return "\n".join(out_lines)


# --------------------------------------------------------------------------- statement splitter
#
# Just enough MATLAB structure for checkpoint instrumentation: split the source into
# statements, know each statement's block depth, and know which variables it assigns.
# It works on the stripped text (comments and strings blanked, same character positions),
# so separators inside strings or comments are never mistaken for structure, and it cuts the
# original text at the same positions.


OPEN_KEYWORDS = {"if", "for", "parfor", "while", "switch", "try", "function"}
MID_KEYWORDS = {"else", "elseif", "case", "otherwise", "catch"}
CLOSE_KEYWORDS = {"end", "endif", "endfor", "endwhile", "endswitch", "end_try_catch",
                  "endfunction", "endparfor"}
_KEYWORDS = OPEN_KEYWORDS | MID_KEYWORDS | CLOSE_KEYWORDS | {"return", "break", "continue",
                                                             "global", "persistent"}
_FIRST_WORD = re.compile(r"\s*([A-Za-z_]\w*)")
_FOR_VAR = re.compile(r"\s*(?:par)?for\s*\(?\s*([A-Za-z]\w*)\s*=")
_IDENT_START = re.compile(r"(?:^|[,\s])([A-Za-z]\w*)")


@dataclass
class Statement:
    text: str
    sep: str
    line: int
    depth_before: int
    kind: Literal["open", "mid", "close", "simple"]
    keyword: str | None
    assigns: list[str] = field(default_factory=list)
    stripped: str = ""


def _assignment_eq(code: str) -> int:
    """Index of the assignment '=' at bracket depth 0, or -1 (comparisons don't count)."""
    depth = 0
    for i, c in enumerate(code):
        if c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
        elif c == "=" and depth == 0:
            prev = code[i - 1] if i else ""
            nxt = code[i + 1] if i + 1 < len(code) else ""
            if prev not in "<>~=!" and nxt != "=":
                return i
    return -1


def assigned_names(stmt_stripped: str) -> list[str]:
    """Base names of the variables a single (stripped) statement assigns."""
    m = _FOR_VAR.match(stmt_stripped)
    if m:
        return [m.group(1)]
    eq = _assignment_eq(stmt_stripped)
    if eq < 0:
        return []
    lhs = stmt_stripped[:eq].strip()
    if lhs.startswith("["):
        inner = lhs[1:lhs.rfind("]")] if "]" in lhs else lhs[1:]
        names = _IDENT_START.findall(inner)
    else:
        m = re.match(r"([A-Za-z]\w*)\s*(?:\(.*\)|\{.*\}|\.[\w.()]*)*\s*$", lhs)
        names = [m.group(1)] if m else []
    out: list[str] = []
    for n in names:
        if n not in _KEYWORDS and n not in out:
            out.append(n)
    return out


def _logical_lines(src: str):
    """Yield (orig, stripped, start_line) for each logical line.

    A line continues onto the next after '...' (joined with a space) or while a [ ] or { }
    bracket is still open (joined with a newline, which MATLAB reads as a row separator).
    """
    orig_lines = src.splitlines()
    stripped_lines = strip_comments_and_strings(src).splitlines()
    stripped_lines += [""] * (len(orig_lines) - len(stripped_lines))
    buf_o, buf_s, start, depth = "", "", None, 0
    for i, (o, s) in enumerate(zip(orig_lines, stripped_lines), 1):
        if start is None:
            start = i
        buf_o += o[: len(s)]  # original text up to where the comment/continuation starts
        buf_s += s
        for c in s:
            if c in "([{":
                depth += 1
            elif c in ")]}":
                depth = max(0, depth - 1)
        if o.startswith("...", len(s)):
            buf_o += " "
            buf_s += " "
            continue
        if depth > 0:
            buf_o += "\n"
            buf_s += "\n"
            continue
        yield buf_o, buf_s, start
        buf_o, buf_s, start = "", "", None
    if start is not None:
        yield buf_o, buf_s, start


def split_statements(src: str) -> list[Statement]:
    out: list[Statement] = []
    depth = 0
    for orig, stripped, line in _logical_lines(src):
        pieces, begin, bdepth = [], 0, 0
        for i, c in enumerate(stripped):
            if c in "([{":
                bdepth += 1
            elif c in ")]}":
                bdepth = max(0, bdepth - 1)
            elif c in ";," and bdepth == 0:
                pieces.append((begin, i, c))
                begin = i + 1
        pieces.append((begin, len(stripped), ""))
        for b, e, sep in pieces:
            text, code = orig[b:e].strip(), stripped[b:e].strip()
            if not code:
                continue
            m = _FIRST_WORD.match(code)
            word = m.group(1) if m else None
            if word in OPEN_KEYWORDS:
                kind, keyword = "open", word
            elif word in MID_KEYWORDS:
                kind, keyword = "mid", word
            elif word in CLOSE_KEYWORDS and code == word:
                kind, keyword = "close", word
            else:
                kind, keyword = "simple", None
            if kind == "simple" or keyword in ("for", "parfor"):
                assigns = assigned_names(code)
            else:
                assigns = []
            out.append(Statement(text, sep, line, depth, kind, keyword, assigns, code))
            if kind == "open":
                depth += 1
            elif kind == "close":
                depth -= 1
    return out
