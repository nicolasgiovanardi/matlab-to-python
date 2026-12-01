# Evaluation: C_agent_large2

Settings: model=codestral-latest, feedback=agent, repair_model=mistral-large-latest

**Verified: 19/20** (every checkpoint and every final variable matched)

| Tier | Verified |
|---|---|
| external | 4/5 |
| t1 | 3/3 |
| t2 | 4/4 |
| t3 | 5/5 |
| t4 | 3/3 |

Tokens: 155968 in / 49998 out · estimated cost: n/a · total time: 1248 s · repair tool calls: 35

| Script | Verdict | Rounds | Checkpoints | Final vars | Tokens in/out | Time (s) | Note |
|---|---|---|---|---|---|---|---|
| t1_matrix_ops.m | verified | 2 | 15/15 | 15/15 | 3026/588 | 5.6 | All 15 checkpoints and 15 final variables match (round 2). |
| t1_ranges.m | verified | 1 | 14/14 | 14/14 | 936/240 | 1.9 | All 14 checkpoints and 14 final variables match (round 1). |
| t1_reductions.m | verified | 1 | 15/15 | 15/15 | 1013/367 | 4.1 | All 15 checkpoints and 15 final variables match (round 1). |
| t2_growing_arrays.m | verified | 2 | 17/17 | 11/11 | 3413/959 | 9.7 | All 17 checkpoints and 11 final variables match (round 2). |
| t2_indexing_end.m | verified | 1 | 17/17 | 15/15 | 953/317 | 2.5 | All 17 checkpoints and 15 final variables match (round 1). |
| t2_logical_find.m | verified | 2 | 17/17 | 16/16 | 8946/3519 | 33.6 | All 17 checkpoints and 16 final variables match (round 2). |
| t2_reshape_colmajor.m | verified | 2 | 12/12 | 11/11 | 27111/8316 | 85.5 | All 12 checkpoints and 11 final variables match (round 2). |
| t3_conv_window.m | verified | 2 | 18/18 | 16/16 | 7398/1745 | 28.0 | All 18 checkpoints and 16 final variables match (round 2). |
| t3_fft_spectrum.m | verified | 2 | 18/18 | 17/17 | 3355/823 | 11.9 | All 18 checkpoints and 17 final variables match (round 2). |
| t3_filters.m | verified | 1 | 16/16 | 16/16 | 1067/302 | 3.0 | All 16 checkpoints and 16 final variables match (round 1). |
| t3_ode_rk4.m | verified | 1 | 24/24 | 19/19 | 1118/436 | 3.0 | All 24 checkpoints and 19 final variables match (round 1). |
| t3_poly_interp.m | verified | 1 | 15/15 | 15/15 | 1044/378 | 2.6 | All 15 checkpoints and 15 final variables match (round 1). |
| t4_control_flow.m | verified | 1 | 16/16 | 11/11 | 1098/312 | 2.1 | All 16 checkpoints and 11 final variables match (round 1). |
| t4_local_functions.m | verified | 1 | 222/222 | 12/12 | 1096/333 | 2.3 | All 222 checkpoints and 12 final variables match (round 1). |
| t4_structs_cells.m | verified | 3 | 22/22 | 12/12 | 47322/20058 | 915.3 | All 22 checkpoints and 12 final variables match (round 3). |
| external/ext_false_position.m | verified | 2 | 5/5 | 3/3 | 4066/1210 | 11.8 | All 5 checkpoints and 3 final variables match (round 2). |
| external/ext_heap_sort.m | cant_verify | 0 | n/a | 0/0 | 0/0 | 0.1 | Can't verify (Octave error): nested functions not implemented in this context near line 4, column 12 in file /tmp/mm_oct |
| external/ext_jaccard.m | verified | 2 | 8/8 | 5/5 | 3868/1047 | 9.4 | All 8 checkpoints and 5 final variables match (round 2). |
| external/ext_linear_regression.m | verified | 2 | 11/11 | 8/8 | 35097/7641 | 96.2 | All 11 checkpoints and 8 final variables match (round 2). |
| external/ext_merge_sort.m | verified | 2 | 31/31 | 3/3 | 4041/1407 | 18.9 | All 31 checkpoints and 3 final variables match (round 2). |
