# PHASE 5F - Per-event rebuild (Blocker 1)

Generated 2026-10-01T05:12:42.462234+00:00 by `scripts/phase5f_audit.py audit`. No model trained, no split written.

> **NOT_READY_FOR_SPLIT.**
> - BLOCKER 1 (rally/event equivalence): **FAIL** - rebuild incomplete: 7597 pending, 0 failed of 7739
> - BLOCKER 2 (source independence, pre-registered G1+G2): **FAIL** - G1 coverage: ['smash', 'drop', 'clear', 'drive', 'lift', 'net_shot', 'high_serve', 'flick_serve', 'low_serve'] lack >= 2 domains with >= 30 windows from >= 3 matches; G2 association: Cramer's V 1.0000 >= 0.5

## What changed, and only that

Every BFMD event whose Phase 5E rally-level span did NOT start at max(0, contact-55) was perceived again on its own, over [contact-55, contact+55], from fresh perception state - the initial conditions of the per-event reference that produced the Low Serves. Same config, checkpoints, pose model, tracker configuration, thresholds, contact rule, feature builder and QC (the run refuses to start if any perception input differs from Phase 5E). No old rally-level output was cropped, edited, rounded or reused for these events.

## Population (derived from the Phase 5E provenance artifacts)

| Measure | Value |
|---|---|
| target events (mid-rally) | 7739 |
| processed | 142 |
| valid (QC PASS) | 49 |
| rejected | 93 |
| failed (unreadable cache / wrong span) | 0 |
| pending | 7597 |
| rejection reasons | {'CONTACT_UNCERTAIN': 90, 'PLAYER_SELECTION_UNCERTAIN': 2, 'MISSING_SHUTTLE': 1} |
| rally-level windows of mid-rally events left in the corpus | 0 |

Per class (QC status of the rebuilt events): {'clear': {'PASS': 2, 'REJECTED': 7, 'PENDING_PERCEPTION': 558}, 'drive': {'REJECTED': 6, 'PASS': 7, 'PENDING_PERCEPTION': 737}, 'drop': {'REJECTED': 12, 'PASS': 2, 'PENDING_PERCEPTION': 826}, 'generic_serve_control': {'PENDING_PERCEPTION': 3}, 'lift': {'PASS': 11, 'REJECTED': 25, 'PENDING_PERCEPTION': 1850}, 'net_shot': {'REJECTED': 32, 'PASS': 20, 'PENDING_PERCEPTION': 2409}, 'smash': {'REJECTED': 11, 'PASS': 7, 'PENDING_PERCEPTION': 1214}}

## Tracker reset and determinism

A run alone in a fresh process, and first / third / fifth in one process after B and C (different videos); every A run must be byte-identical (all frame records, all fields) Verdict **PASS**; runs: {'A': {'ABACA_pos0_A.json.gz': '67ebd4bb06e14635869bb612f5504d214c3dd9d7c6ae1fa83d96bb856add7ccb', 'ABACA_pos2_A.json.gz': '67ebd4bb06e14635869bb612f5504d214c3dd9d7c6ae1fa83d96bb856add7ccb', 'ABACA_pos4_A.json.gz': '67ebd4bb06e14635869bb612f5504d214c3dd9d7c6ae1fa83d96bb856add7ccb', 'A_pos0_A.json.gz': '67ebd4bb06e14635869bb612f5504d214c3dd9d7c6ae1fa83d96bb856add7ccb'}, 'B': {'ABACA_pos1_B.json.gz': '95f3abd267d25b1dbc27db00df7fc02b074eb2db209716965cbd527d2e1a184a'}, 'C': {'ABACA_pos3_C.json.gz': '48e5269dd13378728ccccc16a307295b492a8988796da68eb8b35dcc3f11d2a4'}}.

Code evidence: `UnifiedPerceptionPipeline.run()` constructs the tracker (which owns the shot-boundary detector), identity, association, contact, rally and filter state anew on every call; the components built once in `__init__` (court mapper, person/racket/shuttle detectors, pose estimator, pose quality gate) hold no cross-frame state.

## INCIDENT: Phase 5F code overwrote a Phase 5E artifact

| Field | Value |
|---|---|
| file | outputs/phase5e/pipeline_fingerprint.json |
| cause | phase5f_per_event.guard_fingerprint() called phase5e_unified_rebuild.fingerprint(), which writes to the Phase 5E path. It ran at the start of the Phase 5F reset test, the per-event rebuild and the equivalence runs (last write 2026-10-01 09:38 local). |
| recorded_sha256 | ec8ef4a3a84168dd03bade74422402412a69c01d90df5694b6170eb4ad949f8a |
| recorded_in | ['outputs/phase5e/artifact_hashes.json', 'every record of outputs/phase5e/bfmd_rebuild_qc.jsonl (pipeline_fingerprint_sha256)'] |
| current_sha256 | dbd09c24c4cc7e89a3f3b1ff4b3819950ec13a1e11040bd878b3d6aaf85a9c14 |
| content_difference | generated_at only (now 2026-10-01T04:08:04.766637+00:00). Every field the Phase 5E readiness JSON recorded - git_head, src_has_uncommitted_changes, python, torch, cuda, pose_model, files_sha256 (all checkpoints, configs and code), resolved_thresholds, qc_thresholds, span_margin - is identical (read-only comparison, 2026-10-01). |
| fix | phase5f_per_event.fingerprint() now writes the Phase 5F fingerprint to outputs/phase5f/pipeline_fingerprint.json; no Phase 5F code writes under outputs/phase5e. |
| not_done | The original bytes were NOT reconstructed: a timestamp search to reproduce the recorded hash was blocked as tampering and was not pursued by any other route. |
| consequence | Phase 5E checks that compare this file's sha256 with its recorded value (5E tests X and section 26; the Phase 5F check that every 5E artifact keeps its hash) report the mismatch. They are left failing, not edited. |
| owner_decision_needed | accept and keep this record, OR re-run Phase 5E qc -> audit to regenerate consistent 5E artifacts (same content, new timestamps) |

## Corpus generations

| Generation | Windows |
|---|---|
| PER_EVENT | 49 |
| RALLY_START_RALLY_LEVEL | 71 |
| PER_EVENT_REFERENCE | 316 |

## Status

```
PHASE_5F_STATUS
---------------
PER_EVENT_REBUILD: 142 of 7739 per-event caches; 0 rally-level windows of mid-rally events in the corpus
TOTAL_TARGET_EVENTS: 7739
PROCESSED: 142
VALID: 49
REJECTED: 93
FAILED: 0
RALLY_EVENT_EQUIVALENCE: FAIL
EQUIVALENT_EVENTS: 65
NON_EQUIVALENT_EVENTS: 0
SOURCE_CLASS_COVERAGE: G1 FAIL (classes without 2 qualifying domains: smash, drop, clear, drive, lift, net_shot, high_serve, flick_serve, low_serve); G2 Cramer's V 1.0 (limit 0.5)
BFMD: smash 17, drop 7, clear 2, drive 9, lift 19, net_shot 38, flick_serve 28
SHUTTLESET: high_serve 3, low_serve 313
BADMINTONDB: none
OTHER: none
HIGH_SERVE_CROSS_SOURCE: NO (present: ShuttleSet 3)
FLICK_SERVE_CROSS_SOURCE: NO (present: BFMD 28)
LOW_SERVE_CROSS_SOURCE: NO (present: ShuttleSet 313)
SOURCE_LEAKAGE_AUC: INSUFFICIENT (BFMD vs ShuttleSet over the classes both hold, grouped by video; reported - the pre-registered gate is G1+G2)
SOURCE_LEAKAGE_THRESHOLD: 0.7142 (Phase 5E large-effect rule; reported, not gating)
PLAYER_MATCHED_SOURCE_AUC: INSUFFICIENT
FRAME_RATE_MATCHED_SOURCE_AUC: INSUFFICIENT
VIDEO_LEAKAGE: 0
MATCH_LEAKAGE: 0
UNSEEN_VIDEO_LEAKAGE: 0
HIGH_SERVE_CONFIRMED: 0
HIGH_SERVE_DEFERRED: 249
FEATURE_SHAPE: [31,104]
PROVENANCE_COMPLETE: YES
TRAINING: NOT_PERFORMED
SPLIT_MANIFESTS: NOT_CREATED
FINAL_STATUS: NOT_READY_FOR_SPLIT
```
