# FineBadminton-20K - provenance

| Field | Value |
|---|---|
| hf_repo | iLearn-Lab/Finebadminton-20K |
| hf_commit | 72cae601e08c83ee8ec7e19f8fd7850e9158af7d |
| hf_last_modified | 2026-04-02T02:03:43.000Z |
| hf_created | 2026-03-31T11:34:32.000Z |
| hf_card_license | apache-2.0 |
| hf_card_annotations_creators | ['expert-generated', 'machine-generated'] |
| hf_files | 143 |
| hf_bytes | 43430872895 |
| hf_videos | 70 |
| hf_annotation_files | 70 |
| hf_has_license_file | False |
| gh_repo | iLearn-Lab/MM25-FineBadminton |
| gh_commit | d3fd88b61ebadd8773774b4fa95ab27da4811cc1 |
| gh_license | Apache-2.0 |
| gh_pushed_at | 2026-04-07T03:15:52Z |
| local_annotations_identical_to_release | 70 |
| local_videos | 29 |
| earlier_download_tree_videos_identical_lfs_sha256 | 70 |
| earlier_download_source | huggingface.co/datasets/Moujuruo/Finebadminton-20K (no longer resolves; same LFS objects) |
| audited_at | 2026-10-02T19:55:12.214469+00:00 |

Local copy verification: 70/70 annotation files byte-identical to the release (git blob sha1); 70/70 video LFS sha256 identical between the earlier download tree and the current release; README and benchmark_source_videos.txt identical. Release snapshots saved under outputs/phase5f/finebadminton20k/release/.

Every event row (outputs/phase5f/finebadminton20k/events.jsonl) carries its source file, row (file#rally#hit), release commit, video LFS sha256 and mapping proposal.

## Perception path used by the pilot

The unchanged Phase 5E/5F path: config/unified_pipeline.yaml -> perception_to_evidence -> contact-local court -> WindowBuilder -> phase5b_serve_seed.qc_one, per-event span = source span +- 40 frames, fresh state. Fingerprint:

```json
{
 "git_head": "bb4363a1748332b85c190694ee6cf3f865ceaac8",
 "python": "3.13.14",
 "torch": "2.13.0+cu126",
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
  "bfmd_contacts": "40e620d5e2b3873bc16fc6672e3599a582be4535b503f00d7daf1bee21751877",
  "per_event_5f": "8fb057f85717021fe916072d9ba9e6dc4365fe7428bcc9f642b2e0e6b0936146",
  "sources_5f": "867c057b95f45b5a89dd23fd8927868092b572b260e01459713a8972dbe33a32",
  "qc_5f": "a0261c147efa64b7f77ced919070c00db8b7fdbb64269c5c5349cada251597f8",
  "audit_5f": "84bafcc2365f34262b7b1b2e4e5f632eba69d7bf940ea0dc2c57ca3cd27cd292"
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
```

Side effect recorded: the pilot ran through phase5f_per_event.guard_fingerprint, which refreshes outputs/phase5f/pipeline_fingerprint.json (Phase 5F's working fingerprint, regenerated by every Phase 5F stage; same inputs, new timestamp). It refuses to run if any perception input differs from Phase 5E. No Phase 5E or Phase 5F corpus artifact was written.
