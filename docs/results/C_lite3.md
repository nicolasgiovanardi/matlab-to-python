# Evaluation: C_lite3

Settings: model=codestral-latest, feedback=checkpoint

**Verified: 12/20** (every checkpoint and every final variable matched)

| Tier | Verified |
|---|---|
| external | 2/5 |
| t1 | 2/3 |
| t2 | 2/4 |
| t3 | 4/5 |
| t4 | 2/3 |

Tokens: 89207 in / 22841 out · estimated cost: $0.0473 · total time: 160 s

| Script | Verdict | Rounds | Checkpoints | Final vars | Tokens in/out | Time (s) | Note |
|---|---|---|---|---|---|---|---|
| t1_matrix_ops.m | verified | 2 | 15/15 | 15/15 | 2229/436 | 3.7 | All 15 checkpoints and 15 final variables match (round 2). |
| t1_ranges.m | partial | 5 | 13/14 | 13/14 | 6548/1200 | 8.6 | 13/14 checkpoints, 13/14 final variables match. Gave up after 5 rounds. |
| t1_reductions.m | verified | 2 | 15/15 | 15/15 | 2664/730 | 5.0 | All 15 checkpoints and 15 final variables match (round 2). |
| t2_growing_arrays.m | verified | 2 | 17/17 | 11/11 | 2580/638 | 4.4 | All 17 checkpoints and 11 final variables match (round 2). |
| t2_indexing_end.m | verified | 1 | 17/17 | 15/15 | 953/313 | 2.1 | All 17 checkpoints and 15 final variables match (round 1). |
| t2_logical_find.m | partial | 5 | 13/17 | 12/16 | 8041/1586 | 11.5 | 13/17 checkpoints, 12/16 final variables match. Gave up after 5 rounds. |
| t2_reshape_colmajor.m | partial | 5 | 10/12 | 9/11 | 7166/1415 | 11.6 | 10/12 checkpoints, 9/11 final variables match. Gave up after 5 rounds. |
| t3_conv_window.m | verified | 4 | 18/18 | 16/16 | 7073/2430 | 17.5 | All 18 checkpoints and 16 final variables match (round 4). |
| t3_fft_spectrum.m | partial | 5 | 18/18 | 16/17 | 7309/1626 | 13.6 | 18/18 checkpoints, 16/17 final variables match. Gave up after 5 rounds. |
| t3_filters.m | verified | 1 | 16/16 | 16/16 | 1067/302 | 2.6 | All 16 checkpoints and 16 final variables match (round 1). |
| t3_ode_rk4.m | verified | 1 | 24/24 | 19/19 | 1118/432 | 3.0 | All 24 checkpoints and 19 final variables match (round 1). |
| t3_poly_interp.m | verified | 2 | 15/15 | 15/15 | 2804/754 | 5.6 | All 15 checkpoints and 15 final variables match (round 2). |
| t4_control_flow.m | verified | 1 | 16/16 | 11/11 | 1098/312 | 2.3 | All 16 checkpoints and 11 final variables match (round 1). |
| t4_local_functions.m | verified | 1 | 222/222 | 12/12 | 1096/333 | 2.5 | All 222 checkpoints and 12 final variables match (round 1). |
| t4_structs_cells.m | partial | 5 | 17/22 | 12/12 | 7068/1805 | 13.0 | 17/22 checkpoints, 12/12 final variables match. Gave up after 5 rounds. |
| external/ext_false_position.m | failed | 5 | 0/5 | 0/3 | 8978/2390 | 15.5 | Gave up after 5 rounds. |
| external/ext_heap_sort.m | cant_verify | 0 | n/a | 0/0 | 0/0 | 0.1 | Can't verify (Octave error): nested functions not implemented in this context near line 4, column 12 in file /tmp/mm_oct |
| external/ext_jaccard.m | verified | 2 | 8/8 | 5/5 | 2994/914 | 5.0 | All 8 checkpoints and 5 final variables match (round 2). |
| external/ext_linear_regression.m | partial | 5 | 4/11 | 0/8 | 9433/2695 | 13.6 | 4/11 checkpoints, 0/8 final variables match. Gave up after 5 rounds. |
| external/ext_merge_sort.m | verified | 5 | 31/31 | 3/3 | 8988/2530 | 18.4 | All 31 checkpoints and 3 final variables match (round 5). |
