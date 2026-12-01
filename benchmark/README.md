# Benchmark scripts

15 MATLAB scripts written for this project, in four tiers. Each one is a small, realistic
engineering task containing the translation traps listed below. Every script runs in GNU Octave,
has no random numbers or clocks, and leaves at least two variables to compare
(enforced by `tests/test_benchmark_scripts.py`).

| Script | Tier | What it does | Main traps |
|---|---|---|---|
| `t1_matrix_ops.m` | 1 basics | Solves a 3x3 linear system, checks residual, eigenvalues | `\`, `'`, `*` vs `.*`, variable named `lambda` (Python keyword → `lambda_m`) |
| `t1_reductions.m` | 1 basics | Daily stats over three temperature sensors | default reduction dimension, `[v, i] = max` (1-based index), `std` uses N-1 |
| `t1_ranges.m` | 1 basics | Builds vectors/matrices | inclusive `a:s:b`, negative steps, empty range `5:1`, `size` outputs |
| `t2_indexing_end.m` | 2 indexing | Slices a signal buffer and a magic square | `end-1`, `2:2:end`, `end:-1:1`, column deletion, `sub2ind`, `magic` (not in numpy) |
| `t2_logical_find.m` | 2 indexing | Thresholds a measurement series | `find` 1-based, `find(..., 2, 'last')`, `[r, c] = find`, `A(mask)` column-major order |
| `t2_reshape_colmajor.m` | 2 indexing | Reshapes and linear-indexes matrices, 3-D permute | column-major `reshape`, `(:)`, `A(7)`, aliasing when assigning through a flattened view |
| `t2_growing_arrays.m` | 2 indexing | Collects local peaks, deletes multiples of 3 | `x(end+1) =`, `[x k]`, deleting while iterating, loop variable value after the loop |
| `t3_filters.m` | 3 engineering | Moving average, one-pole low-pass, Butterworth on a noisy step | `filter` → `lfilter`, 1-based settle index |
| `t3_conv_window.m` | 3 engineering | Windowed-sinc FIR design, convolution, 2-D smoothing | `conv` full vs `'same'`, `conv2 'same'`, `magic(6)` |
| `t3_fft_spectrum.m` | 3 engineering | One-sided spectrum of a two-tone signal, inverse FFT | `N/2+1` bins, doubling all but DC/Nyquist, 1-based peak bin, zero padding |
| `t3_poly_interp.m` | 3 engineering | Sensor calibration curve | `polyfit`/`polyval`, `interp1`, `trapz(x, y)`, `roots` |
| `t3_ode_rk4.m` | 3 engineering | Mass-spring-damper, RK4 vs Euler | column state vectors, anonymous functions, `state(:, i+1)`, zero crossings |
| `t4_local_functions.m` | 4 structure | Statistics, unit conversion, recursive Fibonacci | local functions at the end, multiple outputs, `arrayfun` |
| `t4_structs_cells.m` | 4 structure | Small sensor registry | nested structs, struct arrays, `[s.field]`, `cellfun(..., 'UniformOutput', false)`, `fieldnames` |
| `t4_control_flow.m` | 4 structure | Newton's method, unit dispatch, Collatz | `while true` + `break`, `switch` on strings with a cell case, `otherwise` → NaN |

## External scripts

`scripts/external/` holds 5 scripts by other authors, from
[TheAlgorithms/MATLAB-Octave](https://github.com/TheAlgorithms/MATLAB-Octave) (MIT). Each is the
original code with a small driver that calls it on fixed inputs; sources and licence are in
`external/SOURCES.md` and `external/LICENSE-TheAlgorithms`. They are the fairer test, since none of
the tool's prompts or hints were tuned on them. One of them, `ext_heap_sort`, uses nested functions,
which Octave can't run in a script, so the tool correctly reports it as "can't verify".

## Reference translations

`reference/` holds one hand-written, faithful Python translation per development script. They
are not used by the pipeline or the benchmark score. They test the checker itself: if a correct
translation did not verify, the problem would be in the instrumentation or the comparison, not in
the model (`tests/test_reference.py` runs all 15 and requires every checkpoint to match).
