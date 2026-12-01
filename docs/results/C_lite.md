# Evaluation: C_lite

Settings: model=codestral-latest, feedback=checkpoint

**Verified: 10/15** (every checkpoint and every final variable matched)

| Tier | Verified |
|---|---|
| t1 | 3/3 |
| t2 | 2/4 |
| t3 | 3/5 |
| t4 | 2/3 |

Tokens: 51771 in / 14037 out · estimated cost: $0.0282 · total time: 93 s

| Script | Verdict | Rounds | Checkpoints | Final vars | Tokens in/out | Time (s) | Note |
|---|---|---|---|---|---|---|---|
| t1_matrix_ops.m | verified | 2 | 15/15 | 15/15 | 2010/438 | 3.4 | All 15 checkpoints and 15 final variables match (round 2). |
| t1_ranges.m | verified | 1 | 14/14 | 14/14 | 826/236 | 2.0 | All 14 checkpoints and 14 final variables match (round 1). |
| t1_reductions.m | verified | 1 | 15/15 | 15/15 | 903/367 | 2.2 | All 15 checkpoints and 15 final variables match (round 1). |
| t2_growing_arrays.m | verified | 2 | 17/17 | 11/11 | 2360/638 | 3.7 | All 17 checkpoints and 11 final variables match (round 2). |
| t2_indexing_end.m | verified | 1 | 17/17 | 15/15 | 843/317 | 2.6 | All 17 checkpoints and 15 final variables match (round 1). |
| t2_logical_find.m | partial | 5 | 14/17 | 13/16 | 7323/1666 | 9.7 | 14/17 checkpoints, 13/16 final variables match. Gave up after 5 rounds. |
| t2_reshape_colmajor.m | partial | 5 | 10/12 | 9/11 | 6440/1440 | 11.5 | 10/12 checkpoints, 9/11 final variables match. Gave up after 5 rounds. |
| t3_conv_window.m | verified | 4 | 18/18 | 16/16 | 6673/2374 | 15.6 | All 18 checkpoints and 16 final variables match (round 4). |
| t3_fft_spectrum.m | partial | 5 | 18/18 | 16/17 | 6433/1550 | 11.3 | 18/18 checkpoints, 16/17 final variables match. Gave up after 5 rounds. |
| t3_filters.m | verified | 1 | 16/16 | 16/16 | 957/302 | 2.4 | All 16 checkpoints and 16 final variables match (round 1). |
| t3_ode_rk4.m | verified | 1 | 24/24 | 19/19 | 1008/418 | 2.6 | All 24 checkpoints and 19 final variables match (round 1). |
| t3_poly_interp.m | partial | 5 | 10/15 | 0/15 | 7503/1834 | 10.4 | 10/15 checkpoints, 0/15 final variables match. Gave up after 5 rounds. |
| t4_control_flow.m | verified | 1 | 16/16 | 11/11 | 988/320 | 2.2 | All 16 checkpoints and 11 final variables match (round 1). |
| t4_local_functions.m | verified | 1 | 222/222 | 12/12 | 986/332 | 2.2 | All 222 checkpoints and 12 final variables match (round 1). |
| t4_structs_cells.m | partial | 5 | 17/22 | 12/12 | 6518/1805 | 11.0 | 17/22 checkpoints, 12/12 final variables match. Gave up after 5 rounds. |
