# Evaluation: C_agent_devstral

Settings: model=codestral-latest, feedback=agent, repair_model=devstral-medium-latest

**Verified: 14/15** (every checkpoint and every final variable matched)

| Tier | Verified |
|---|---|
| t1 | 3/3 |
| t2 | 3/4 |
| t3 | 5/5 |
| t4 | 3/3 |

Tokens: 267245 in / 32993 out · estimated cost: n/a · total time: 271 s · repair tool calls: 77

| Script | Verdict | Rounds | Checkpoints | Final vars | Tokens in/out | Time (s) | Note |
|---|---|---|---|---|---|---|---|
| t1_matrix_ops.m | verified | 2 | 15/15 | 15/15 | 13741/1193 | 36.9 | All 15 checkpoints and 15 final variables match (round 2). |
| t1_ranges.m | verified | 2 | 14/14 | 14/14 | 19753/1221 | 13.0 | All 14 checkpoints and 14 final variables match (round 2). |
| t1_reductions.m | verified | 1 | 15/15 | 15/15 | 1013/367 | 2.3 | All 15 checkpoints and 15 final variables match (round 1). |
| t2_growing_arrays.m | verified | 1 | 17/17 | 11/11 | 1010/324 | 1.9 | All 17 checkpoints and 11 final variables match (round 1). |
| t2_indexing_end.m | verified | 1 | 17/17 | 15/15 | 953/310 | 2.0 | All 17 checkpoints and 15 final variables match (round 1). |
| t2_logical_find.m | partial | 5 | 13/17 | 12/16 | 85180/4727 | 45.7 | 13/17 checkpoints, 12/16 final variables match. Gave up after 5 rounds. |
| t2_reshape_colmajor.m | verified | 2 | 12/12 | 11/11 | 30898/2689 | 20.5 | All 12 checkpoints and 11 final variables match (round 2). |
| t3_conv_window.m | verified | 2 | 18/18 | 16/16 | 15859/1326 | 17.7 | All 18 checkpoints and 16 final variables match (round 2). |
| t3_fft_spectrum.m | verified | 2 | 18/18 | 17/17 | 12808/1200 | 9.8 | All 18 checkpoints and 17 final variables match (round 2). |
| t3_filters.m | verified | 1 | 16/16 | 16/16 | 1067/302 | 2.2 | All 16 checkpoints and 16 final variables match (round 1). |
| t3_ode_rk4.m | verified | 1 | 24/24 | 19/19 | 1118/436 | 2.5 | All 24 checkpoints and 19 final variables match (round 1). |
| t3_poly_interp.m | verified | 2 | 15/15 | 15/15 | 3641/998 | 7.2 | All 15 checkpoints and 15 final variables match (round 2). |
| t4_control_flow.m | verified | 1 | 16/16 | 11/11 | 1098/312 | 1.9 | All 16 checkpoints and 11 final variables match (round 1). |
| t4_local_functions.m | verified | 1 | 222/222 | 12/12 | 1096/332 | 2.1 | All 222 checkpoints and 12 final variables match (round 1). |
| t4_structs_cells.m | verified | 3 | 22/22 | 12/12 | 78010/17256 | 105.2 | All 22 checkpoints and 12 final variables match (round 3). |
