# Evaluation: C_agent_large

Settings: model=codestral-latest, feedback=agent, repair_model=mistral-large-latest

**Verified: 15/15** (every checkpoint and every final variable matched)

| Tier | Verified |
|---|---|
| t1 | 3/3 |
| t2 | 4/4 |
| t3 | 5/5 |
| t4 | 3/3 |

Tokens: 118954 in / 38878 out · estimated cost: n/a · total time: 620 s · repair tool calls: 48

| Script | Verdict | Rounds | Checkpoints | Final vars | Tokens in/out | Time (s) | Note |
|---|---|---|---|---|---|---|---|
| t1_matrix_ops.m | verified | 2 | 15/15 | 15/15 | 2996/1053 | 42.1 | All 15 checkpoints and 15 final variables match (round 2). |
| t1_ranges.m | verified | 2 | 14/14 | 14/14 | 6743/2084 | 44.0 | All 14 checkpoints and 14 final variables match (round 2). |
| t1_reductions.m | verified | 1 | 15/15 | 15/15 | 1013/367 | 2.1 | All 15 checkpoints and 15 final variables match (round 1). |
| t2_growing_arrays.m | verified | 1 | 17/17 | 11/11 | 1010/324 | 1.8 | All 17 checkpoints and 11 final variables match (round 1). |
| t2_indexing_end.m | verified | 1 | 17/17 | 15/15 | 953/310 | 1.8 | All 17 checkpoints and 15 final variables match (round 1). |
| t2_logical_find.m | verified | 2 | 17/17 | 16/16 | 10746/5449 | 63.8 | All 17 checkpoints and 16 final variables match (round 2). |
| t2_reshape_colmajor.m | verified | 3 | 12/12 | 11/11 | 49790/15227 | 265.7 | All 12 checkpoints and 11 final variables match (round 3). |
| t3_conv_window.m | verified | 2 | 18/18 | 16/16 | 3682/1354 | 10.0 | All 18 checkpoints and 16 final variables match (round 2). |
| t3_fft_spectrum.m | verified | 2 | 18/18 | 17/17 | 6417/1037 | 35.8 | All 18 checkpoints and 17 final variables match (round 2). |
| t3_filters.m | verified | 1 | 16/16 | 16/16 | 1067/302 | 2.5 | All 16 checkpoints and 16 final variables match (round 1). |
| t3_ode_rk4.m | verified | 1 | 24/24 | 19/19 | 1118/436 | 3.0 | All 24 checkpoints and 19 final variables match (round 1). |
| t3_poly_interp.m | verified | 2 | 15/15 | 15/15 | 3537/890 | 7.3 | All 15 checkpoints and 15 final variables match (round 2). |
| t4_control_flow.m | verified | 1 | 16/16 | 11/11 | 1098/312 | 2.1 | All 16 checkpoints and 11 final variables match (round 1). |
| t4_local_functions.m | verified | 1 | 222/222 | 12/12 | 1096/333 | 2.4 | All 222 checkpoints and 12 final variables match (round 1). |
| t4_structs_cells.m | verified | 3 | 22/22 | 12/12 | 27688/9400 | 135.8 | All 22 checkpoints and 12 final variables match (round 3). |
