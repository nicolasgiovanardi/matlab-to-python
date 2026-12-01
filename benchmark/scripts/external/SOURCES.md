# External benchmark scripts

All five come from [TheAlgorithms/MATLAB-Octave](https://github.com/TheAlgorithms/MATLAB-Octave),
MIT License (Copyright (c) 2020 The Algorithms), commit `e150b77ad256de46c1ce3815c3d7945ac4fc28dc`.

Each file = a short driver written for this project (fixed, deterministic inputs; no file I/O) +
the original function code, copied verbatim. The only modification is in `ext_merge_sort.m`:
a closing `end` added to each of its two functions, because MATLAB requires `end` for
functions defined in a script.

| File | Original | Why it is interesting |
|---|---|---|
| `ext_false_position.m` | algorithms/arithmetic_analysis/false_position.m | Octave dialect (`endif`, `endwhile`, `endfunction`, double-quoted strings), function handles, printing in a loop |
| `ext_linear_regression.m` | algorithms/machine_learning/Linear-Regression/gradientdescent.m + computecost.m | matrix products, column vectors, 1-based `Theta(1)`/`Theta(2)`, 1500-iteration loop |
| `ext_heap_sort.m` | algorithms/sorting/heap_sort.m | nested function: GNU Octave can't run nested functions in a script, so the verdict is "can't verify" (the spec's rule: never translate what can't be checked). Kept as an honest limit case. |
| `ext_merge_sort.m` | algorithms/sorting/merge_sort.m | recursion, statements without semicolons (printing), 1-based merge indices |
| `ext_jaccard.m` | algorithms/maths/jaccard_similarity.m | `unique`, nested loops, integer sets |

Full MIT License text: `LICENSE-TheAlgorithms` in this folder.

Note: `ext_heap_sort.m` comes out as "can't verify" because the reference interpreter (Octave) rejects it, not because of the translation.
