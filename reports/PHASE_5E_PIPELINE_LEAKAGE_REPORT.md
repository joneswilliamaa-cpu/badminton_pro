# PHASE 5E - Pipeline-source leakage

Generated 2026-09-30T17:43:56.662927+00:00. Every model here is DIAGNOSTIC: a logistic regression on window-mean features whose target is a generation path or a dataset, never a stroke. Out-of-fold predictions, folds grouped by video.

> **NOT_READY_FOR_SPLIT.**
> - BLOCKING: RALLY_EVENT_EQUIVALENCE_FAIL: {'FIRST_EVENT': '19/19 equivalent', 'MID_RALLY': '1/17 equivalent'}
> - BLOCKING: PIPELINE_SOURCE_LEAKAGE_SUBSTANTIAL: BFMD serves vs ShuttleSet Low Serves through the SAME pipeline separate at grouped-CV AUC 0.8024 (>= 0.714). Classes from one dataset only: {'smash': 'BFMD', 'drop': 'BFMD', 'clear': 'BFMD', 'drive': 'BFMD', 'lift': 'BFMD', 'net_shot': 'BFMD', 'high_serve': 'FineBadminton-20K x ShuttleSet', 'flick_serve': 'BFMD', 'low_serve': 'ShuttleSet'}
> - REVIEW: ENGINEERING_REVIEW_REQUIRED: substantial residual source separability
> - Limitations: High Serve: events < 30, absent from the unseen-video test; Flick Serve: events < 30; Low Serve: absent from the unseen-video test

## 1. Baseline - the Phase 5D corpus

Window-mean pose visibility by class (10/25/50/75/90th percentiles): {'clear': [0.644, 0.666, 0.691, 0.723, 0.757], 'drive': [0.648, 0.686, 0.725, 0.754, 0.78], 'flick_serve': [0.459, 0.506, 0.582, 0.689, 0.732], 'low_serve': [0.822, 0.84, 0.851, 0.915, 0.93], 'net_shot': [0.631, 0.659, 0.689, 0.72, 0.751], 'lift': [0.617, 0.648, 0.686, 0.72, 0.751], 'high_serve': [0.832, 0.856, 0.897, 0.907, 0.914], 'smash': [0.623, 0.65, 0.671, 0.696, 0.73], 'drop': [0.636, 0.658, 0.685, 0.715, 0.751]}

Serve class vs each other class, rank AUC: {'high_serve vs smash': 0.9983, 'high_serve vs drop': 0.9988, 'high_serve vs clear': 0.9982, 'high_serve vs drive': 0.9914, 'high_serve vs lift': 0.9993, 'high_serve vs net_shot': 0.9989, 'high_serve vs flick_serve': 1.0, 'low_serve vs smash': 0.9994, 'low_serve vs drop': 0.9993, 'low_serve vs clear': 0.9994, 'low_serve vs drive': 0.9958, 'low_serve vs lift': 0.9997, 'low_serve vs net_shot': 0.9995, 'low_serve vs flick_serve': 1.0}

| Diagnostic | n (a / b) | videos (a / b) | AUC | accuracy / balanced | confusion [[a->a, a->b], [b->a, b->b]] |
|---|---|---|---|---|---|
| OLD_BFMD_PATH vs PERCEPTION (5D corpus) | 7579 / 316 | 12 / 30 | 1.0 | 1.0 / 1.0 | [[7579, 0], [0, 316]] |

Evidence by path: {'OLD_BFMD_PATH': {'windows': 7579, 'pose_visibility_mean': 0.6885, 'pose_visibility_when_player_present': 0.6899, 'pose_x_rel_mean': 0.4931, 'pose_y_rel_mean': 0.368, 'player_present_rate': 0.998, 'opponent_present_rate': 0.9811, 'shuttle_present_rate': 0.9955, 'court_valid_rate': 0.9935, 'zero_value_fraction': 0.0161, 'player_bbox_h_norm_mean': 0.2191}, 'UNIFIED_PERCEPTION_PATH': {'windows': 316, 'pose_visibility_mean': 0.868, 'pose_visibility_when_player_present': 0.8684, 'pose_x_rel_mean': 0.4751, 'pose_y_rel_mean': 0.3479, 'player_present_rate': 0.9996, 'opponent_present_rate': 0.9434, 'shuttle_present_rate': 0.5775, 'court_valid_rate': 1.0, 'zero_value_fraction': 0.091, 'player_bbox_h_norm_mean': 0.2445}}

## 2. The rebuilt corpus - one code path

Generation paths in the unified corpus: {'unified perception (config/unified_pipeline.yaml via run_unified_pipeline.load_configs) -> perception_to_evidence -> contact-local court (court_frame_for) -> WindowBuilder(MODE_OFFLINE) -> phase5b_serve_seed.qc_one': 3186}. Perception span kinds: {'merged rally span, contact +-55 kept (Phase 5E)': 2870, 'per-event span [contact-55, contact+55] (Phase 5B/5C cache)': 316}. Old-path windows: 0. NOT_APPLICABLE: every window has the same generation path, so PIPELINE_SOURCE has one value

The same visibility statistic, recomputed: percentiles {'clear': [0.826, 0.84, 0.87, 0.891, 0.91], 'drive': [0.832, 0.842, 0.854, 0.87, 0.902], 'flick_serve': [0.856, 0.871, 0.927, 0.933, 0.94], 'low_serve': [0.822, 0.84, 0.851, 0.915, 0.93], 'net_shot': [0.817, 0.832, 0.847, 0.866, 0.91], 'lift': [0.814, 0.834, 0.854, 0.901, 0.921], 'high_serve': [0.832, 0.856, 0.897, 0.907, 0.914], 'smash': [0.805, 0.827, 0.861, 0.883, 0.899], 'drop': [0.811, 0.837, 0.867, 0.887, 0.899]}; serve vs other class AUC {'high_serve vs smash': 0.6823, 'high_serve vs drop': 0.6495, 'high_serve vs clear': 0.6104, 'high_serve vs drive': 0.6211, 'high_serve vs lift': 0.5701, 'high_serve vs net_shot': 0.6235, 'high_serve vs flick_serve': 0.7976, 'low_serve vs smash': 0.5594, 'low_serve vs drop': 0.5254, 'low_serve vs clear': 0.517, 'low_serve vs drive': 0.5095, 'low_serve vs lift': 0.5392, 'low_serve vs net_shot': 0.5876, 'low_serve vs flick_serve': 0.7954} (max 0.7976, median 0.599; baseline max 1.0, median 0.9993).

Serve and non-serve strokes differ physically (a server stands still, front-on; a smash is airborne and blurred), so this statistic mixes stroke and source. Section 4 separates them.

## 3. The same events through both paths

2870 BFMD events have both an old window and a unified window (bit-identical: 0). Paired effect by feature group (mean paired difference / pooled SD): {'pose.x_rel': {'max_abs_effect': 0.178, 'feature': 'pose.left_eye.x_rel', 'median_abs_effect': 0.046}, 'pose.y_rel': {'max_abs_effect': 0.602, 'feature': 'pose.right_eye.y_rel', 'median_abs_effect': 0.166}, 'pose.visibility': {'max_abs_effect': 1.761, 'feature': 'pose.left_shoulder.visibility', 'median_abs_effect': 1.648}, 'player': {'max_abs_effect': 0.173, 'feature': 'player.bbox_h_norm', 'median_abs_effect': 0.02}, 'joint': {'max_abs_effect': 0.06, 'feature': 'joint.left_wrist.speed', 'median_abs_effect': 0.027}, 'shuttle': {'max_abs_effect': 1.045, 'feature': 'shuttle.present', 'median_abs_effect': 0.047}, 'interaction': {'max_abs_effect': 0.3, 'feature': 'interaction.shuttle_above_player_head', 'median_abs_effect': 0.131}, 'opponent': {'max_abs_effect': 0.065, 'feature': 'opponent.present', 'median_abs_effect': 0.035}, 'context': {'max_abs_effect': 0.071, 'feature': 'context.court_valid', 'median_abs_effect': 0.0}}

| Diagnostic | n (a / b) | videos (a / b) | AUC | accuracy / balanced | confusion |
|---|---|---|---|---|---|
| OLD_BFMD_PATH vs UNIFIED, same events | 2870 / 2870 | 12 / 12 | 1.0 | 0.9997 / 0.9997 | [[2870, 0], [2, 2868]] |

This shows the rebuilt features are not the old ones: the old generation process is measurably different from the unified one on identical events, and the unified corpus contains none of it. Per-feature numbers: `reports/PHASE_5E_PIPELINE_COMPARISON.csv`.

## 4. Residual separation - same pipeline, same stroke family, different dataset

Low Serve (and High Serve) exist only in ShuttleSet video; every other class only in BFMD video. Classes from one dataset only: {'smash': 'BFMD', 'drop': 'BFMD', 'clear': 'BFMD', 'drive': 'BFMD', 'lift': 'BFMD', 'net_shot': 'BFMD', 'high_serve': 'FineBadminton-20K x ShuttleSet', 'flick_serve': 'BFMD', 'low_serve': 'ShuttleSet'}. Unifying the pipeline cannot change that, so the decisive question is whether the two DATASETS are separable through the same pipeline. The class-matched control: BFMD generic serves vs ShuttleSet Low Serves.

| Diagnostic | n (a / b) | videos (a / b) | AUC | accuracy / balanced | confusion |
|---|---|---|---|---|---|
| BFMD serve vs ShuttleSet Low Serve | 131 / 313 | 12 / 30 | 0.8024 | 0.8153 / 0.7603 | [[82, 49], [33, 280]] |
| ... ShuttleSet 30 fps only | 131 / 235 | 12 / 21 | 0.8721 | 0.7923 / 0.7741 | [[93, 38], [38, 197]] |
| ... BFMD serves with the reference context only | 129 / 313 | 12 / 30 | 0.8733 | 0.8281 / 0.8011 | [[95, 34], [42, 271]] |
| ... shared players only (anders antonsen, chen chou tien) | 36 / 82 | 7 / 9 | 0.7825 | 0.7373 / 0.7409 | [[27, 9], [22, 60]] |
| reference: BFMD serves, tournaments China+England vs the rest | 64 / 67 | 6 / 6 | 0.6206 | 0.542 / 0.5435 | [[39, 25], [35, 32]] |

Per-feature-group AUC (the same classifier restricted to one group): {'pose.x_rel': 0.5948, 'pose.y_rel': 0.7874, 'pose.visibility': 0.6523, 'player': 0.6814, 'joint': 0.7001, 'shuttle': 0.7014, 'interaction': 0.4121, 'opponent': 0.6412, 'context': 0.4133}

Coefficient ranking: [{'feature': 'player.accel', 'coef': -1.85}, {'feature': 'player.present', 'coef': 1.731}, {'feature': 'pose.left_knee.visibility', 'coef': -1.452}, {'feature': 'pose.left_ear.y_rel', 'coef': -1.375}, {'feature': 'pose.right_knee.y_rel', 'coef': -1.375}, {'feature': 'shuttle.present', 'coef': 1.332}, {'feature': 'joint.left_shoulder.court_y', 'coef': 1.322}, {'feature': 'joint.right_shoulder.court_y', 'coef': 1.288}, {'feature': 'pose.right_wrist.y_rel', 'coef': -1.222}, {'feature': 'shuttle.court_x', 'coef': -1.201}, {'feature': 'opponent.distance_to_player', 'coef': 1.196}, {'feature': 'player.vy', 'coef': -1.172}]

Univariate AUC ranking: [{'feature': 'joint.left_wrist.speed', 'auc': 0.8373}, {'feature': 'joint.left_wrist.accel', 'auc': 0.7887}, {'feature': 'player.accel', 'auc': 0.7208}, {'feature': 'interaction.player_signed_net_distance', 'auc': 0.7129}, {'feature': 'player.court_y', 'auc': 0.7116}, {'feature': 'joint.left_wrist.court_y', 'auc': 0.7063}, {'feature': 'pose.right_wrist.y_rel', 'auc': 0.7061}, {'feature': 'joint.right_elbow.court_y', 'auc': 0.7008}, {'feature': 'joint.right_wrist.court_y', 'auc': 0.6982}, {'feature': 'pose.right_knee.y_rel', 'auc': 0.6969}, {'feature': 'joint.left_elbow.court_y', 'auc': 0.6963}, {'feature': 'joint.right_shoulder.court_y', 'auc': 0.6956}]

Frame rates: {'BFMD_SERVE': {'30.0': 131}, 'SHUTTLESET_LOW_SERVE': {'30.0': 235, '25.0': 78}}

Evidence (section 15 measures): {'BFMD_SERVE': {'windows': 131, 'pose_visibility_mean': 0.8874, 'pose_visibility_when_player_present': 0.8907, 'pose_x_rel_mean': 0.471, 'pose_y_rel_mean': 0.3559, 'player_present_rate': 0.9963, 'opponent_present_rate': 0.9067, 'shuttle_present_rate': 0.5705, 'court_valid_rate': 0.9448, 'zero_value_fraction': 0.0917, 'player_bbox_h_norm_mean': 0.2565}, 'SHUTTLESET_LOW_SERVE': {'windows': 313, 'pose_visibility_mean': 0.868, 'pose_visibility_when_player_present': 0.8683, 'pose_x_rel_mean': 0.475, 'pose_y_rel_mean': 0.3478, 'player_present_rate': 0.9996, 'opponent_present_rate': 0.9429, 'shuttle_present_rate': 0.5763, 'court_valid_rate': 1.0, 'zero_value_fraction': 0.0912, 'player_bbox_h_norm_mean': 0.2447}}

Detector behaviour inside the windows (from the perception caches, not model inputs; a = BFMD serve, b = ShuttleSet Low Serve): {'person_conf': {'a': 0.8783, 'b': 0.8703, 'auc': 0.6982}, 'players_per_frame': {'a': 2.0172, 'b': 2.0201, 'auc': 0.5134}, 'shuttle_rate': {'a': 0.5705, 'b': 0.5763, 'auc': 0.5055}, 'shuttle_conf': {'a': 0.6186, 'b': 0.6158, 'auc': 0.5478}, 'court_conf': {'a': 0.8981, 'b': 0.9266, 'auc': 0.5171}, 'racket_rate': {'a': 0.9544, 'b': 0.9368, 'auc': 0.5422}}

## 5. Interpretation

- **The old BFMD path is gone.** Every window in the unified corpus comes from one CODE path; no old-path window remains, and on the same events old vs unified windows separate at AUC 1.0 - the rebuilt features are not the old ones. The pose-visibility shortcut 5D measured fell from max 1.0 / median 0.9993 to max 0.7976 / median 0.599.

- **One code path is not one effective state.** Rally/event equivalence is **FAIL**: windows of events that do not open their rally were generated with a longer tracker warm-up than the per-event reference, and their features differ (see PHASE_5E_RALLY_EVENT_EQUIVALENCE.md). Almost every serve opens its rally, almost no other stroke does, so this residual generation difference is aligned with the serve / non-serve split.

- **The dataset is still learnable.** Through the same pipeline, serves from BFMD and serves from ShuttleSet separate at grouped-CV AUC **0.8024** (rule: substantial at >= 0.7142; fixed before the result). For scale, two halves of BFMD split by tournament separate at 0.6206.

- **What does not explain it** - the separation survives every control: ShuttleSet at 30 fps only (frame rate) AUC 0.8721; BFMD serves with the exact reference context only (span warm-up) AUC 0.8733; matches of the players common to both datasets only (player composition) AUC 0.7825. Detector behaviour inside the windows is close to matched (AUCs {'person_conf': 0.6982, 'players_per_frame': 0.5134, 'shuttle_rate': 0.5055, 'shuttle_conf': 0.5478, 'court_conf': 0.5171, 'racket_rate': 0.5422}).

- **Where it lives** - strongest feature groups: pose.y_rel 0.7874, shuttle 0.7014, joint 0.7001; strongest single features: joint.left_wrist.speed 0.8373, joint.left_wrist.accel 0.7887, player.accel 0.7208. These are pose height in the frame, court-space position and wrist kinematics - consistent with camera placement and zoom (broadcasts ['2018', '2019', '2020', '2021'] vs ['2025']) and with who is serving (ShuttleSet includes other eras and women's singles; BFMD is 2025 men's singles) rather than with detector behaviour, which is close to matched. This is an inference, not a measured cause. A limit of the control: BFMD serves carry no subtype label, so any non-short serves among them add a stroke difference too.

- **Consequence.** Low/High Serve come ONLY from ShuttleSet and the other classes ONLY from BFMD, so a stroke model can learn the dataset instead of the stroke. This source confound survives pipeline unification. **Engineering review is required; the corpus is not ready for a split.** No split, normalisation or reweighting fixes it; it needs Low/High Serve windows from BFMD-like video (or other classes from ShuttleSet-like video) so that no class is identified by its dataset.
