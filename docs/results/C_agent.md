# Evaluation: C_agent

Settings: model=codestral-latest, feedback=agent, repair_model=codestral-latest

**Verified: 13/15** (every checkpoint and every final variable matched)

| Tier | Verified |
|---|---|
| t1 | 3/3 |
| t2 | 3/4 |
| t3 | 5/5 |
| t4 | 2/3 |

Tokens: 319830 in / 31103 out · estimated cost: $0.1239 · total time: 232 s · repair tool calls: 103

| Script | Verdict | Rounds | Checkpoints | Final vars | Tokens in/out | Time (s) | Note |
|---|---|---|---|---|---|---|---|
| t1_matrix_ops.m | verified | 2 | 15/15 | 15/15 | 3046/545 | 4.0 | All 15 checkpoints and 15 final variables match (round 2). |
| t1_ranges.m | verified | 1 | 14/14 | 14/14 | 936/237 | 1.8 | All 14 checkpoints and 14 final variables match (round 1). |
| t1_reductions.m | verified | 1 | 15/15 | 15/15 | 1013/367 | 2.8 | All 15 checkpoints and 15 final variables match (round 1). |
| t2_growing_arrays.m | verified | 1 | 17/17 | 11/11 | 1010/324 | 2.8 | All 17 checkpoints and 11 final variables match (round 1). |
| t2_indexing_end.m | verified | 1 | 17/17 | 15/15 | 953/313 | 2.1 | All 17 checkpoints and 15 final variables match (round 1). |
| t2_logical_find.m | partial | 5 | 13/17 | 12/16 | 121580/8896 | 60.9 | 13/17 checkpoints, 12/16 final variables match. Gave up after 5 rounds. |
| t2_reshape_colmajor.m | verified | 4 | 12/12 | 11/11 | 67599/6090 | 44.0 | All 12 checkpoints and 11 final variables match (round 4). |
| t3_conv_window.m | verified | 2 | 18/18 | 16/16 | 17052/1940 | 13.4 | All 18 checkpoints and 16 final variables match (round 2). |
| t3_fft_spectrum.m | verified | 2 | 18/18 | 17/17 | 13938/1693 | 11.7 | All 18 checkpoints and 17 final variables match (round 2). |
| t3_filters.m | verified | 1 | 16/16 | 16/16 | 1067/302 | 3.1 | All 16 checkpoints and 16 final variables match (round 1). |
| t3_ode_rk4.m | verified | 1 | 24/24 | 19/19 | 1118/436 | 3.6 | All 24 checkpoints and 19 final variables match (round 1). |
| t3_poly_interp.m | verified | 2 | 15/15 | 15/15 | 3625/887 | 6.6 | All 15 checkpoints and 15 final variables match (round 2). |
| t4_control_flow.m | verified | 1 | 16/16 | 11/11 | 1098/312 | 2.6 | All 16 checkpoints and 11 final variables match (round 1). |
| t4_local_functions.m | verified | 1 | 222/222 | 12/12 | 1096/333 | 3.1 | All 222 checkpoints and 12 final variables match (round 1). |
| t4_structs_cells.m | partial | 5 | 17/22 | 12/12 | 84699/8428 | 69.5 | 17/22 checkpoints, 12/12 final variables match. Gave up after 5 rounds. |
