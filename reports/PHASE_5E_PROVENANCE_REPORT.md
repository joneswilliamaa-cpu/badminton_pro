# PHASE 5E - Provenance

Generated 2026-09-30T17:43:56.662927+00:00.

## Artifacts

| Artifact | SHA-256 |
|---|---|
| outputs/phase5e/unified_features.npz | 2ca3e73d6383b214334d79db34bd432b5f34983819ddf0420423bcd5e598811a |
| outputs/phase5e/unified_metadata.jsonl | 761555c35ea4c294d4116cae78ca75bcff45fac8200080e512114013ab7cbf19 |
| outputs/phase5e/unified_provenance.jsonl | 22ddf6e53ec26701c13a2bbe88d15c1ef5c34b592b1540d875ed266c27e427e0 |
| outputs/phase5e/unified_qc.csv | 825b9afb253e91e8adc9bf3d895c300d2709c987bf9095ffe6432494da95afa0 |
| outputs/phase5e/bfmd_rebuild_qc.jsonl | c56c8e9259d6367db47fe4f9d041f2398f2cfe94faee69d2222f69d835491565 |
| outputs/phase5e/bfmd_rebuild_features.npz | 411e02085bac4af9464e6167401b812ac6219bebf1be7523bf7a1a4e4f909f1c |
| outputs/phase5c/low_serve_features.npz | 374559eb2724896dc7cf751244f4339936b08eafb818bbe59a69be0a9ebbf3a2 |
| outputs/phase5b/serve_seed_features.npz | 2e675fdca867c48e77719fe7c09872520c0f9e2fd58b47d6a078481e91ef92e2 |
| outputs/phase5c/high_serve_features.npz | 4a440beab42350f32fc6f7a93596c6b73e3f9b522cdc9d4c81bbb41e2335c7c7 |
| outputs/phase5e/source_events.jsonl | 60e92361d390b619412eda894adb32bb662f3fda7c3123885a24813082dad9e2 |
| outputs/phase5e/span_plan.json | f17ed11d8f6b062380d4800244943dc4be8537b42b5958a22409fd8d1deb737b |
| outputs/phase5e/pipeline_fingerprint.json | ec8ef4a3a84168dd03bade74422402412a69c01d90df5694b6170eb4ad949f8a |
| outputs/phase5e/pipeline_fingerprint_at_perception.json | 5956a34c59d0b88041862d34c4efd1fcfda379f7c8721a81dac704f82c8ab930 |
| outputs/phase5e/video_identity.json | c74d3b2646edf3b3197403934ac91f4acac6dc3bddb05868ed8bc0264a5f0357 |
| outputs/phase5e/span_equivalence.json | 17d65ee98295896121350dea6082420170973f7dd03810da33166c16cd03d5d3 |
| outputs/phase5e/hash_reproducibility.json | caca5a60e121a239ec5cb48a3d97ab630636489641b33529582afe16080f914f |
| outputs/phase5e/unified_manifest.json | 3e9a101ca5882f2df8bbcfb74ea2b690d3eea46ec985f30628584d4679634460 |

Every row of `unified_metadata.jsonl` answers: video, sha256, canonical video, match, players, hitter, side, contact frame and its source/status, window, fps, label, generation path, perception span and cache, QC status, pipeline fingerprint sha. `unified_provenance.jsonl` carries the source file/row, rights status, label basis, contact evidence and - for BFMD - the old artifact, row and identity proof.

## Pipeline fingerprint

```json
{
 "git_head": "bb4363a1748332b85c190694ee6cf3f865ceaac8",
 "src_has_uncommitted_changes": true,
 "python": "3.13.14",
 "torch": "2.13.0+cu126",
 "cuda": "12.6",
 "pose_model": {
  "id": "usyd-community/vitpose-base-simple",
  "revision": "a93ac0c67e0b7e2c55287d21d4c460c8f3c54d45"
 },
 "files_sha256": {
  "config/unified_pipeline.yaml": "26c3bd09a88c1bf1b43b13a2ac6148b93859cf4cbc72f22de6006bce58ce4c9c",
  "configs/tracking.yaml": "5248c1a9bb886aa7e670f2bb1edae7c1ad9bc132f202a10bb1c78a30d67b52e5",
  "person_detector": "3da646f94f979b8d10a4881f8c55fec6b0030c0ebce530cf6c9ddf43433740b4",
  "racket_detector": "94ce5838f36a5d5a5cef4e7332ff3f10eadec97671ca9616776b8a088bb52811",
  "shuttle_detector": "f26ba4eb87d5a1f44728396a0f324e3c351c8f7f06b58b0287ed7ce5484f92f2",
  "court_model": "13b1db3f245423f20001b1f2ab55e4ac26fc3a8e8979c91ddee19203e3718309",
  "feature_builder": "40d74cc7dcc88ea7b9f7fe0bdae4e786d79ec32ca8fd42411e84b6597d4d0491",
  "court_frame": "832bc83b542142a7d67fbe805a2897553bc2cc9b1638c21ce6e988628951d146",
  "stroke_inference_adapters": "2ae233b7d6f59e3601cd8c97618af403a1dda2ce37cf276589b12028219c129c",
  "unified_pipeline": "a1c03f4ebc21de884ea53efa6ce85f4d7337fb358a6c36c6318c093fc7ea34d1",
  "contact_local_court": "6aa2a68c0745b745e0a37bb43c6aa18f8335fe5647f17c466185c9a11da90575",
  "qc_5b": "8dde6660257155bd93e50ed9a2be6c0f55175f79ea4931ddc754c342cd73832f",
  "qc_5c": "dbebc50498e9e81d7589498f81d548229a4780650c2d6192bdf84517eb2aa509",
  "rebuild_5e": "7030fcf20566a93550b5f704ce4f7cde8adcfb7395cd98810b645fd4d528252f",
  "qc_5e": "36456f8c8c64839c2530a39f4f6061edee838ed4d150cd969df8bdf784b70fb2",
  "audit_5e": "ff0f6c3bd190b9927a6adb54102163fd6f7a016f9265dcc837efc27d9a9f7649",
  "bfmd_contacts": "40e620d5e2b3873bc16fc6672e3599a582be4535b503f00d7daf1bee21751877"
 },
 "resolved_thresholds": {
  "shuttle": {
   "threshold": 0.55,
   "source": "config",
   "documented_default": 0.55
  },
  "racket": {
   "threshold": 0.45,
   "source": "config",
   "documented_default": 0.45
  },
  "person": {
   "threshold": 0.1,
   "source": "config:detector_overrides.person_min_confidence",
   "documented_default": 0.1
  },
  "shuttle_temporal_filter": {
   "enabled": false,
   "history_size": 8,
   "max_gap_frames": 2,
   "reset_gap_frames": 30,
   "max_px_per_frame": 498.63,
   "reject_below_confidence": 0.6,
   "direction_cos_min": -1.0,
   "reset_on_shot_boundary": true
  },
  "shuttle_validity": {
   "enabled": false,
   "mode": "experimental",
   "policy_version": "shuttle_validity/1",
   "action": "observe",
   "overlap_threshold": null,
   "attached_threshold": null,
   "ambiguity_margin": null,
   "use_relative_motion": true,
   "use_appearance": false,
   "appearance_threshold": null,
   "no_evidence_status": "AMBIGUOUS",
   "history_frames": 4
  },
  "contact_detection": {
   "enabled": false,
   "mode": "experimental",
   "policy_version": "contact_detection/1",
   "action": "observe",
   "debug_visualisation": false,
   "pre_frames": null,
   "post_frames": null,
   "max_gap_frames": null,
   "reset_gap_frames": 30,
   "proximity_window_frames": 1,
   "direction_change_threshold": null,
   "speed_change_threshold": null,
   "proximity_threshold": null,
   "dedup_window_frames": null,
   "max_group_frames": 64,
   "use_confounder_guard": true,
   "confounder_containment_min": null,
   "confounder_max_relative_motion_norm": null,
   "use_proximity": true,
   "use_direction_change": true,
   "use_speed_change": true,
   "use_association_evidence": false
  },
  "contact_event_segmentation": {
   "enabled": false,
   "mode": "experimental",
   "policy_version": "contact_event_segmentation/1",
   "action": "observe",
   "max_gap_frames": null,
   "max_gap_seconds": null,
   "max_event_duration_frames": null,
   "separate_on_racket_change": true,
   "min_support_count": null,
   "reset_gap_frames": 30,
   "max_retained_observations": 64,
   "max_active_events": 1,
   "parameter_evidence_class": {
    "grouping.max_gap_frames": "MEASURED_STRUCTURAL",
    "grouping.max_gap_seconds": "MEASURED_STRUCTURAL",
    "grouping.max_event_duration_frames": "MEASURED_STRUCTURAL",
    "grouping.separate_on_racket_change": "MEASURED_STRUCTURAL",
    "support.min_support_count": "NOT_CALIBRATED",
    "state.reset_gap_frames": "MEASURED_STRUCTURAL",
    "state.max_retained_observations": "MEASURED_STRUCTURAL",
    "state.max_active_events": "MEASURED_STRUCTURAL"
   }
  },
  "player_racket_attribution": {
   "enabled": false,
   "mode": "experimental",
   "action": "observe",
   "policy_version": "player_racket_attribution/1",
   "attribution_threshold": null,
   "ambiguity_margin": null,
   "max_gap_player_heights": null,
   "min_consecutive_support": null,
   "tau_player_heights": 0.6,
   "containment_weight": 0.0,
   "allow_recovered_players": false,
   "require_confirmed_track": true,
   "use_pose_evidence": false,
   "pose_weight": 0.0,
   "pose_tau_player_heights": 0.25,
   "pose_min_keypoint_confidence": 0.3,
   "use_temporal_evidence": false,
   "temporal_weight": 0.0,
   "temporal_expiry_frames": 5,
   "max_retained_profiles": 16,
   "max_retained_intervals": 64,
   "use_existing_association_evidence": false,
   "no_evidence_status": "UNAVAILABLE"
  },
  "contact_event_attribution": {
   "enabled": false,
   "mode": "experimental",
   "action": "observe",
   "policy_version": "contact_event_attribution/1",
   "min_interval_overlap_frames": null,
   "primary_join_frame": "EVENT_PEAK_FRAME",
   "require_attribution_at_primary_join_frame": true,
   "on_conflicting_span": "AMBIGUOUS",
   "allow_peak_gap_fill": false,
   "no_evidence_status": "UNAVAILABLE"
  }
 },
 "qc_thresholds": {
  "SHUTTLESET_LOW": 30,
  "BFMD_GENERIC": 10,
  "VB_SHORT": 10,
  "FLICK_CONTROL": 20,
  "XHIGH_MATCH_FRAMES": 30,
  "PRE": 15,
  "POST": 15,
  "WINDOW": 31,
  "SPAN_MARGIN": 40,
  "ANNOT_SEARCH": 15,
  "CONTACT_TOL": 3,
  "EST_MIN_AGREE": 0.75,
  "EST_MIN_COVER": 0.6,
  "ONSET_NEXT": 4,
  "ONSET_MIN_SEEN": 3,
  "ONSET_REACH_
```

Fingerprint at perception start sha256 `5956a34c59d0b88041862d34c4efd1fcfda379f7c8721a81dac704f82c8ab930`; perception inputs are verified unchanged before QC reads a cache.

## Video identity and broadcast twins

| Test | Found |
|---|---|
| identical sha (BFMD vs serve video) | none |
| identical geometry checked by frame hashes | 0 |
| same broadcast by frames | none |
| same match by name (same year, both players) | none |
| BFMD years / serve years | ['2025'] / ['2018', '2019', '2020', '2021'] |

## Flick Serve, event by event

Every 5D Flick Serve window came from the BFMD annotation path, not the unified pipeline, so none was retained; each was rebuilt:

| Event | Video | Contact | Side | 5D | 5D reason | 5E | 5E reason |
|---|---|---|---|---|---|---|---|
| bfmd_d33b247614_42066 | KAPAL-API-Indonesia-Open-2025-Anders-Antonsen-DE | 42066 | top | PASS | None | PASS | None |
| bfmd_d33b247614_64067 | KAPAL-API-Indonesia-Open-2025-Anders-Antonsen-DE | 64067 | bottom | REJECTED | CAMERA_CUT | REJECTED | CONTACT_UNCERTAIN |
| bfmd_d33b247614_67452 | KAPAL-API-Indonesia-Open-2025-Anders-Antonsen-DE | 67452 | bottom | REJECTED | CAMERA_CUT | REJECTED | CONTACT_UNCERTAIN |
| bfmd_d33b247614_90779 | KAPAL-API-Indonesia-Open-2025-Anders-Antonsen-DE | 90779 | top | REJECTED | CAMERA_CUT | REJECTED | CONTACT_UNCERTAIN |
| bfmd_d33b247614_104573 | KAPAL-API-Indonesia-Open-2025-Anders-Antonsen-DE | 104573 | bottom | PASS | None | PASS | None |
| bfmd_d69633b640_24069 | KAPAL-API-Indonesia-Open-2025-Chou-Tien-Chen-TPE | 24069 | bottom | REJECTED | CAMERA_CUT | REJECTED | CONTACT_UNCERTAIN |
| bfmd_d69633b640_40844 | KAPAL-API-Indonesia-Open-2025-Chou-Tien-Chen-TPE | 40844 | bottom | REJECTED | CAMERA_CUT | REJECTED | CONTACT_UNCERTAIN |
| bfmd_d69633b640_80824 | KAPAL-API-Indonesia-Open-2025-Chou-Tien-Chen-TPE | 80824 | top | PASS | None | REJECTED | CONTACT_UNCERTAIN |
| bfmd_d69633b640_90753 | KAPAL-API-Indonesia-Open-2025-Chou-Tien-Chen-TPE | 90753 | bottom | REJECTED | CAMERA_CUT | REJECTED | CONTACT_UNCERTAIN |
| bfmd_d69633b640_99363 | KAPAL-API-Indonesia-Open-2025-Chou-Tien-Chen-TPE | 99363 | top | REJECTED | CAMERA_CUT | REJECTED | CAMERA_CUT |
| bfmd_d69633b640_117501 | KAPAL-API-Indonesia-Open-2025-Chou-Tien-Chen-TPE | 117501 | bottom | PASS | None | REJECTED | CONTACT_UNCERTAIN |
| bfmd_c011980d3f_10931 | PETRONAS-Malaysia-Open-2025-Kodai-Naraok-JPN-8-v | 10931 | bottom | PASS | None | PASS | None |
| bfmd_c011980d3f_14916 | PETRONAS-Malaysia-Open-2025-Kodai-Naraok-JPN-8-v | 14916 | bottom | PASS | None | PASS | None |
| bfmd_c011980d3f_20537 | PETRONAS-Malaysia-Open-2025-Kodai-Naraok-JPN-8-v | 20537 | top | PASS | None | PASS | None |
| bfmd_c011980d3f_26918 | PETRONAS-Malaysia-Open-2025-Kodai-Naraok-JPN-8-v | 26918 | top | PASS | None | REJECTED | CONTACT_UNCERTAIN |
| bfmd_c011980d3f_30606 | PETRONAS-Malaysia-Open-2025-Kodai-Naraok-JPN-8-v | 30606 | top | PASS | None | REJECTED | PLAYER_SELECTION_UNCERTAIN |
| bfmd_c011980d3f_36101 | PETRONAS-Malaysia-Open-2025-Kodai-Naraok-JPN-8-v | 36101 | bottom | PASS | None | PASS | None |
| bfmd_c011980d3f_41040 | PETRONAS-Malaysia-Open-2025-Kodai-Naraok-JPN-8-v | 41040 | top | PASS | None | PASS | None |
| bfmd_c011980d3f_41802 | PETRONAS-Malaysia-Open-2025-Kodai-Naraok-JPN-8-v | 41802 | top | PASS | None | PASS | None |
| bfmd_c011980d3f_46591 | PETRONAS-Malaysia-Open-2025-Kodai-Naraok-JPN-8-v | 46591 | top | PASS | None | PASS | None |
| bfmd_c011980d3f_54375 | PETRONAS-Malaysia-Open-2025-Kodai-Naraok-JPN-8-v | 54375 | bottom | PASS | None | PASS | None |
| bfmd_c011980d3f_55606 | PETRONAS-Malaysia-Open-2025-Kodai-Naraok-JPN-8-v | 55606 | bottom | PASS | None | REJECTED | PLAYER_SELECTION_UNCERTAIN |
| bfmd_c011980d3f_62921 | PETRONAS-Malaysia-Open-2025-Kodai-Naraok-JPN-8-v | 62921 | top | PASS | None | PASS | None |
| bfmd_c011980d3f_68565 | PETRONAS-Malaysia-Open-2025-Kodai-Naraok-JPN-8-v | 68565 | bottom | PASS | None | PASS | None |
| bfmd_c011980d3f_75818 | PETRONAS-Malaysia-Open-2025-Kodai-Naraok-JPN-8-v | 75818 | top | PASS | None | PASS | None |
| bfmd_c011980d3f_78186 | PETRONAS-Malaysia-Open-2025-Kodai-Naraok-JPN-8-v | 78186 | top | PASS | None | PASS | None |
| bfmd_c011980d3f_82574 | PETRONAS-Malaysia-Open-2025-Kodai-Naraok-JPN-8-v | 82574 | top | PASS | None | PASS | None |
| bfmd_c011980d3f_83237 | PETRONAS-Malaysia-Open-2025-Kodai-Naraok-JPN-8-v | 83237 | top | PASS | None | PASS | None |
| bfmd_c011980d3f_111401 | PETRONAS-Malaysia-Open-2025-Kodai-Naraok-JPN-8-v | 111401 | bottom | PASS | None | REJECTED | CONTACT_UNCERTAIN |
| bfmd_41d655eaea_16563 | PETRONAS-Malaysia-Open-2025-Shi-Yu-Qi-CHN-1-vs.- | 16563 | bottom | PASS | None | REJECTED | CONTACT_UNCERTAIN |
| bfmd_54dd6d604f_27137 | PETRONAS-Malaysia-Open-2025-Shi-Yu-Qi-CHN-1-vs.- | 27137 | bottom | PASS | None | REJECTED | CONTACT_UNCERTAIN |
| bfmd_c9855cc67e_24978 | VICTOR-China-Open-2025-Chou-Tien-Chen-TPE-6-vs.- | 24978 | top | PASS | None | REJECTED | CONTACT_UNCERTAIN |
| bfmd_c9855cc67e_59490 | VICTOR-China-Open-2025-Chou-Tien-Chen-TPE-6-vs.- | 59490 | top | REJECTED | CAMERA_CUT | REJECTED | CAMERA_CUT |
| bfmd_cbebe0fbfd_14681 | YONEX-All-England-Open-2025-Lee-Chia-Hao-TPE-vs. | 14681 | bottom | PASS | None | REJECTED | CONTACT_UNCERTAIN |
| bfmd_cbebe0fbfd_32701 | YONEX-All-England-Open-2025-Lee-Chia-Hao-TPE-vs. | 32701 | top | PASS | None | PASS | None |
| bfmd_cbebe0fbfd_36414 | YONEX-All-England-Open-2025-Lee-Chia-Hao-TPE-vs. | 36414 | top | PASS | None | PASS | None |
| bfmd_cbebe0fbfd_45326 | YONEX-All-England-Open-2025-Lee-Chia-Hao-TPE-vs. | 45326 | top | PASS | None | PASS | None |
| bfmd_cbebe0fbfd_59069 | YONEX-All-England-Open-2025-Lee-Chia-Hao-TPE-vs. | 59069 | top | PASS | None | PASS | None |
| bfmd_cbebe0fbfd_66637 | YONEX-All-England-Open-2025-Lee-Chia-Hao-TPE-vs. | 66637 | top | PASS | None | PASS | None |
| bfmd_cbebe0fbfd_81643 | YONEX-All-England-Open-2025-Lee-Chia-Hao-TPE-vs. | 81643 | top | PASS | None | REJECTED | CONTACT_UNCERTAIN |
| bfmd_cbebe0fbfd_88477 | YONEX-All-England-Open-2025-Lee-Chia-Hao-TPE-vs. | 88477 | top | PASS | None | PASS | None |
| bfmd_cbebe0fbfd_89531 | YONEX-All-England-Open-2025-Lee-Chia-Hao-TPE-vs. | 89531 | bottom | PASS | None | REJECTED | CONTACT_UNCERTAIN |
| bfmd_cbebe0fbfd_111864 | YONEX-All-England-Open-2025-Lee-Chia-Hao-TPE-vs. | 111864 | top | REJECTED | MISSING_COURT | REJECTED | PLAYER_SELECTION_UNCERTAIN |
| bfmd_cbebe0fbfd_120716 | YONEX-All-England-Open-2025-Lee-Chia-Hao-TPE-vs. | 120716 | top | PASS | None | REJECTED | CONTACT_UNCERTAIN |
| bfmd_cbebe0fbfd_122492 | YONEX-All-England-Open-2025-Lee-Chia-Hao-TPE-vs. | 122492 | top | PASS | None | REJECTED | CONTACT_UNCERTAIN |
| bfmd_cbebe0fbfd_127884 | YONEX-All-England-Open-2025-Lee-Chia-Hao-TPE-vs. | 127884 | bottom | PASS | None | PASS | None |
| bfmd_cbebe0fbfd_130189 | YONEX-All-England-Open-2025-Lee-Chia-Hao-TPE-vs. | 130189 | top | PASS | None | PASS | None |
| bfmd_cbebe0fbfd_134078 | YONEX-All-England-Open-2025-Lee-Chia-Hao-TPE-vs. | 134078 | bottom | PASS | None | REJECTED | PLAYER_SELECTION_UNCERTAIN |
| bfmd_aca8b01f37_33162 | YONEX-All-England-Open-2025-Shi-Yu-Qi-CHN-1-vs.- | 33162 | bottom | PASS | None | REJECTED | CONTACT_UNCERTAIN |
| bfmd_aca8b01f37_36828 | YONEX-All-England-Open-2025-Shi-Yu-Qi-CHN-1-vs.- | 36828 | top | PASS | None | REJECTED | CONTACT_UNCERTAIN |
| bfmd_aca8b01f37_42568 | YONEX-All-England-Open-2025-Shi-Yu-Qi-CHN-1-vs.- | 42568 | top | PASS | None | PASS | None |
| bfmd_aca8b01f37_74557 | YONEX-All-England-Open-2025-Shi-Yu-Qi-CHN-1-vs.- | 74557 | top | PASS | None | REJECTED | CONTACT_UNCERTAIN |
| bfmd_aca8b01f37_81840 | YONEX-All-England-Open-2025-Shi-Yu-Qi-CHN-1-vs.- | 81840 | top | PASS | None | REJECTED | CONTACT_UNCERTAIN |
| bfmd_72c7fa420b_81261 | KAPAL-API-Indonesia-Open-2025-Shi-Yu-Qi-CHN-1-vs | 81261 | top | REJECTED | CAMERA_CUT | REJECTED | CAMERA_CUT |
| bfmd_6ed92ee1e6_50708 | VICTOR-China-Open-2025-Wang-Zheng-Xing-CHN-vs.-A | 50708 | bottom | PASS | None | REJECTED | CONTACT_UNCERTAIN |
| bfmd_fab58c70f9_135251 | YONEX-All-England-Open-2025-Shi-Yu-Qi-CHN-1-vs.- | 135251 | top | PASS | None | PASS | None |
| bfmd_fab58c70f9_136640 | YONEX-All-England-Open-2025-Shi-Yu-Qi-CHN-1-vs.- | 136640 | top | PASS | None | PASS | None |
| bfmd_fab58c70f9_144368 | YONEX-All-England-Open-2025-Shi-Yu-Qi-CHN-1-vs.- | 144368 | bottom | PASS | None | PASS | None |

## Rights

every source remains LICENSE_BLOCKED for production (reports/serve_dataset_audit.json; participant consent NO, rights-cleared 0). Technical readiness grants no licence.
