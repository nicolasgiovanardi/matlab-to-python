# Evaluation: C_lite2

Settings: model=codestral-latest, feedback=checkpoint

**Verified: 10/15** (every checkpoint and every final variable matched)

| Tier | Verified |
|---|---|
| t1 | 2/3 |
| t2 | 2/4 |
| t3 | 4/5 |
| t4 | 2/3 |

Tokens: 56705 in / 13882 out · estimated cost: $0.0295 · total time: 88 s

| Script | Verdict | Rounds | Checkpoints | Final vars | Tokens in/out | Time (s) | Note |
|---|---|---|---|---|---|---|---|
| t1_matrix_ops.m | verified | 2 | 15/15 | 15/15 | 2229/436 | 3.0 | All 15 checkpoints and 15 final variables match (round 2). |
| t1_ranges.m | partial | 5 | 13/14 | 13/14 | 6548/1200 | 7.6 | 13/14 checkpoints, 13/14 final variables match. Gave up after 5 rounds. |
| t1_reductions.m | verified | 1 | 15/15 | 15/15 | 1013/367 | 2.2 | All 15 checkpoints and 15 final variables match (round 1). |
| t2_growing_arrays.m | verified | 2 | 17/17 | 11/11 | 2580/638 | 3.7 | All 17 checkpoints and 11 final variables match (round 2). |
| t2_indexing_end.m | verified | 1 | 17/17 | 15/15 | 953/313 | 2.0 | All 17 checkpoints and 15 final variables match (round 1). |
| t2_logical_find.m | partial | 5 | 13/17 | 12/16 | 7999/1530 | 9.4 | 13/17 checkpoints, 12/16 final variables match. Gave up after 5 rounds. |
| t2_reshape_colmajor.m | partial | 5 | 10/12 | 9/11 | 6970/1415 | 9.7 | 10/12 checkpoints, 9/11 final variables match. Gave up after 5 rounds. |
| t3_conv_window.m | verified | 4 | 18/18 | 16/16 | 7136/2441 | 14.3 | All 18 checkpoints and 16 final variables match (round 4). |
| t3_fft_spectrum.m | partial | 5 | 18/18 | 16/17 | 7023/1600 | 9.8 | 18/18 checkpoints, 16/17 final variables match. Gave up after 5 rounds. |
| t3_filters.m | verified | 1 | 16/16 | 16/16 | 1067/302 | 2.3 | All 16 checkpoints and 16 final variables match (round 1). |
| t3_ode_rk4.m | verified | 1 | 24/24 | 19/19 | 1118/436 | 2.8 | All 24 checkpoints and 19 final variables match (round 1). |
| t3_poly_interp.m | verified | 2 | 15/15 | 15/15 | 2807/754 | 5.2 | All 15 checkpoints and 15 final variables match (round 2). |
| t4_control_flow.m | verified | 1 | 16/16 | 11/11 | 1098/312 | 2.1 | All 16 checkpoints and 11 final variables match (round 1). |
| t4_local_functions.m | verified | 1 | 222/222 | 12/12 | 1096/333 | 2.2 | All 222 checkpoints and 12 final variables match (round 1). |
| t4_structs_cells.m | partial | 5 | 17/22 | 12/12 | 7068/1805 | 11.1 | 17/22 checkpoints, 12/12 final variables match. Gave up after 5 rounds. |
