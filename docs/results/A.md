# Evaluation: A

Settings: model=codestral-latest, feedback=final

**Verified: 8/15** (every checkpoint and every final variable matched)

| Tier | Verified |
|---|---|
| t1 | 2/3 |
| t2 | 2/4 |
| t3 | 2/5 |
| t4 | 2/3 |

Tokens: 54975 in / 15989 out · estimated cost: $0.0309 · total time: 118 s

| Script | Verdict | Rounds | Checkpoints | Final vars | Tokens in/out | Time (s) | Note |
|---|---|---|---|---|---|---|---|
| t1_matrix_ops.m | partial | 5 | 14/15 | 14/15 | 5246/1090 | 9.7 | 14/15 checkpoints, 14/15 final variables match. Gave up after 5 rounds. |
| t1_ranges.m | verified | 1 | 14/14 | 14/14 | 826/233 | 1.9 | All 14 checkpoints and 14 final variables match (round 1). |
| t1_reductions.m | verified | 2 | 15/15 | 15/15 | 2304/730 | 4.9 | All 15 checkpoints and 15 final variables match (round 2). |
| t2_growing_arrays.m | verified | 1 | 17/17 | 11/11 | 900/313 | 1.9 | All 17 checkpoints and 11 final variables match (round 1). |
| t2_indexing_end.m | verified | 1 | 17/17 | 15/15 | 843/317 | 3.5 | All 17 checkpoints and 15 final variables match (round 1). |
| t2_logical_find.m | partial | 5 | 13/17 | 12/16 | 6779/1614 | 12.4 | 13/17 checkpoints, 12/16 final variables match. Gave up after 5 rounds. |
| t2_reshape_colmajor.m | partial | 5 | 10/12 | 9/11 | 6046/1439 | 10.4 | 10/12 checkpoints, 9/11 final variables match. Gave up after 5 rounds. |
| t3_conv_window.m | partial | 5 | 17/18 | 15/16 | 8234/3568 | 28.7 | 17/18 checkpoints, 15/16 final variables match. Gave up after 5 rounds. |
| t3_fft_spectrum.m | partial | 5 | 18/18 | 16/17 | 6381/1580 | 10.5 | 18/18 checkpoints, 16/17 final variables match. Gave up after 5 rounds. |
| t3_filters.m | verified | 1 | 16/16 | 16/16 | 957/302 | 3.0 | All 16 checkpoints and 16 final variables match (round 1). |
| t3_ode_rk4.m | verified | 1 | 24/24 | 19/19 | 1008/418 | 2.7 | All 24 checkpoints and 19 final variables match (round 1). |
| t3_poly_interp.m | partial | 5 | 10/15 | 0/15 | 7082/1834 | 11.2 | 10/15 checkpoints, 0/15 final variables match. Gave up after 5 rounds. |
| t4_control_flow.m | verified | 1 | 16/16 | 11/11 | 988/320 | 2.6 | All 16 checkpoints and 11 final variables match (round 1). |
| t4_local_functions.m | verified | 1 | 222/222 | 12/12 | 986/332 | 2.3 | All 222 checkpoints and 12 final variables match (round 1). |
| t4_structs_cells.m | partial | 5 | 17/22 | 12/12 | 6395/1899 | 12.2 | 17/22 checkpoints, 12/12 final variables match. Gave up after 5 rounds. |
