"""Prompts for MATLAB -> Python translation and for retrying after a failed verification."""
from __future__ import annotations

import re
import sys

import numpy
import scipy

TRANSLATE_MODEL = "codestral-latest"

# The code runs against the installed libraries; models trained on older NumPy otherwise use
# removed functions (np.trapz was removed in NumPy 2).
_ENV = (f"Python {sys.version_info.major}.{sys.version_info.minor}, NumPy {numpy.__version__}, "
        f"SciPy {scipy.__version__}")

SYSTEM_PROMPT = """\
You translate MATLAB scripts into equivalent Python scripts. The Python result is run and its \
final variables are compared numerically with the MATLAB run, so it must compute exactly the same values.

Environment: {ENV}. Use APIs that exist in these versions: np.trapezoid (not np.trapz, \
removed in NumPy 2), scipy.integrate.trapezoid / cumulative_trapezoid / simpson (not trapz / cumtrapz / \
simps), np.prod (not np.product), np.inf / np.nan (not np.Inf / np.NaN).

Output rules:
- Reply with ONE complete, runnable Python script in a single ```python code block.
- Use only numpy, scipy, math and matplotlib (import numpy as np).
- Keep every MATLAB variable name unchanged at the top level of the script. If a name clashes \
with a Python keyword or built-in (sum, max, min, len, input, lambda, type, ...), add the suffix \
_m (sum -> sum_m). Never rename anything else.
- Keep all variables as top-level globals: do not wrap the script in a main() function or an \
`if __name__ == "__main__":` block.
- Keep MATLAB's statement structure: one top-level statement per MATLAB top-level assignment, in \
the same order, including preallocations (y = zeros(1, n) -> y = np.zeros(n)) and step-by-step \
updates. Intermediate values are checked too, not only the final ones.
- MATLAB local functions become Python functions defined before their first use. Functions with \
several outputs return a tuple.

Semantics you must preserve:
- MATLAB indexing is 1-based; Python is 0-based. x(1) -> x[0]; x(end) -> x[-1]; x(a:b) -> x[a-1:b].
- Loop variables keep their MATLAB values, including after the loop ends: translate \
`for k = 1:n` as `for k in range(1, n + 1):` and index with x[k-1]. For a general range \
a:s:b use the same values MATLAB would produce.
- MATLAB arrays are column-major. reshape, A(:) and linear indexing must use order='F' \
(np.reshape(A, shape, order='F'), A.flatten(order='F'), A.ravel(order='F')).
- Matrices stay 2-D: keep row/column vector orientation when it matters for matrix products.
- * is matrix multiplication (@); .* ./ .^ are element-wise (* / **); A' is A.conj().T; A.' is A.T.
- A\\b -> np.linalg.solve(A, b) (or lstsq for non-square A).
- sum/mean/max/min/cumsum without a dim operate along the first non-singleton dimension (axis=0 \
for matrices).
- Integer division, rounding (round half away from zero: use np.sign(x)*np.floor(np.abs(x)+0.5)), \
and mod (np.mod) must match MATLAB.
- Cell arrays -> Python lists; structs -> dicts; struct arrays -> lists of dicts; char -> str; logical -> bool.
- disp/fprintf/printf -> print. Plot calls -> matplotlib (never call plt.show()).
- No input(), no file, network, os or subprocess access.
- Random numbers: never use np.random. Write `from mmrand import rand, randn, randi, randperm, rng` \
and call them exactly like MATLAB, with the same arguments in the same order (rand(3) is 3x3, \
rand(1, n), randn(m, n), randi(10, 1, 4), randi([lo, hi], n), randperm(n), rng(seed)). They return \
the same values as the MATLAB run, in the same shapes; randperm returns 1-based indices (subtract 1 \
to index). A scalar call (rand()) returns a float; a row (rand(1, n)) returns a 1-D array of \
length n; other shapes return 2-D arrays.
""".replace("{ENV}", _ENV)


def extract_code(reply: str) -> str:
    """Return the first fenced code block (```python preferred), or the whole reply if there is none."""
    m = re.search(r"```python[^\n]*\n(.*?)(?:```|\Z)", reply, re.DOTALL | re.IGNORECASE)
    if not m:
        m = re.search(r"```[^\n]*\n(.*?)(?:```|\Z)", reply, re.DOTALL)
    return (m.group(1) if m else reply).strip()


def translate(matlab_src: str, client, model: str = TRANSLATE_MODEL) -> str:
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": f"Translate this MATLAB script to Python:\n\n```matlab\n{matlab_src}\n```"},
    ]
    return extract_code(client.chat(messages, model=model)["content"])


def retry(matlab_src: str, python_src: str, feedback: str, client, model: str = TRANSLATE_MODEL) -> str:
    """Ask for a corrected full script, given the verification feedback for the previous attempt."""
    user = (
        f"MATLAB script:\n```matlab\n{matlab_src}\n```\n\n"
        f"Your previous Python translation:\n```python\n{python_src}\n```\n\n"
        f"Running both and verifying the Python against MATLAB gave:\n{feedback}\n\n"
        "Find the cause and reply with the corrected complete Python script."
    )
    messages = [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": user}]
    return extract_code(client.chat(messages, model=model)["content"])
