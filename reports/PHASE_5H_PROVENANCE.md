# PHASE 5H - Provenance

| Source | Description | Feature-ready |
|---|---|---|
| source_a | Phase 5F feature-ready corpus without the ShuttleSet stroke acquisition: BFMD (per-event + rally-start + 27 extra flick) and reference serves (ShuttleSet Low Serve, cross-annotated High Serve). Imported, not reprocessed. | 436 |
| source_b | ShuttleSet stroke acquisition approved in Phase 5F (350/class target, 36 alignment-PASS matches), perceived per event through the unified pipeline. | 0 |
| source_c | No admitted source (see outputs/phase5h/source_c_audit.json). | 0 |
| finebadminton20k | REFERENCE_ONLY: LICENSE_BLOCKED, automatic contact failed, 0 human contacts - 0 events can enter the production corpus. | 0 |

Every unified row keeps source_dataset, source_video, source_match, source_player, source_annotation and production_class (outputs/phase5h/unified/). Provenance gaps: none.

## Pipeline fingerprint

the fingerprint FILES carry a generation timestamp, so their sha256 differs per stage; the CONTENT fingerprint (every perception input, the feature builder, the QC code, pose model and thresholds) is what must match. Reference serves predate the fingerprint and are covered by the Phase 5E bit-identical recomputation under today's code.

| Field | Value |
|---|---|
| Phase 5E content fingerprint | 80a977e7e81aee0d1b2852de285381a7564a85e2ede708076faf6c5ce33d585d |
| Phase 5F content fingerprint | 80a977e7e81aee0d1b2852de285381a7564a85e2ede708076faf6c5ce33d585d |
| identical | True |
| reference serves | {'low_serve': '313/313 identical', 'high_serve_seed': '3/3 identical', 'bfmd_rebuild_sample': '80/80 identical'} |
| torch / cuda / python | 2.13.0+cu126 / 12.6 / 3.13.14 |
| git head | bb4363a1748332b85c190694ee6cf3f865ceaac8 |
| pose model | {'id': 'usyd-community/vitpose-base-simple', 'revision': 'a93ac0c67e0b7e2c55287d21d4c460c8f3c54d45'} |
| config/unified_pipeline.yaml | 26c3bd09a88c1bf1b43b13a2ac6148b93859cf4cbc72f22de6006bce58ce4c9c |
| configs/tracking.yaml | 5248c1a9bb886aa7e670f2bb1edae7c1ad9bc132f202a10bb1c78a30d67b52e5 |
| person_detector | 3da646f94f979b8d10a4881f8c55fec6b0030c0ebce530cf6c9ddf43433740b4 |
| racket_detector | 94ce5838f36a5d5a5cef4e7332ff3f10eadec97671ca9616776b8a088bb52811 |
| shuttle_detector | f26ba4eb87d5a1f44728396a0f324e3c351c8f7f06b58b0287ed7ce5484f92f2 |
| court_model | 13b1db3f245423f20001b1f2ab55e4ac26fc3a8e8979c91ddee19203e3718309 |
| feature_builder | 40d74cc7dcc88ea7b9f7fe0bdae4e786d79ec32ca8fd42411e84b6597d4d0491 |
| court_frame | 832bc83b542142a7d67fbe805a2897553bc2cc9b1638c21ce6e988628951d146 |
| stroke_inference_adapters | 2ae233b7d6f59e3601cd8c97618af403a1dda2ce37cf276589b12028219c129c |
| unified_pipeline | a1c03f4ebc21de884ea53efa6ce85f4d7337fb358a6c36c6318c093fc7ea34d1 |
| contact_local_court | 6aa2a68c0745b745e0a37bb43c6aa18f8335fe5647f17c466185c9a11da90575 |
| qc_5b | 8dde6660257155bd93e50ed9a2be6c0f55175f79ea4931ddc754c342cd73832f |
| qc_5c | dbebc50498e9e81d7589498f81d548229a4780650c2d6192bdf84517eb2aa509 |

## Source C audit

| Candidate | Verdict | Why |
|---|---|---|
| BadmintonDB | NOT_ADMITTED | licence_rights_permit_production; contact_frame_available_or_validated; annotation_to_video_alignment_verified; player_diversity |
| FineBadminton-20K | REFERENCE_ONLY | LICENSE_BLOCKED (no rights decision); automatic contact rule FAIL its frozen gate (28.5% within +-3); 0 human contact marks |
| Fine-Badminton (Zenodo) | NOT_ADMITTED | interval-only annotations, no contact frame; 21 High Serve only (< 30); CC BY-NC vs cc-by-4.0 conflict; LICENSE_BLOCKED |
| VideoBadminton | NOT_ADMITTED | hit-to-hit clips: 0 pre-contact frames, a 31-frame window is impossible |
| ShuttleSet22 / S2 | NOT_ADMITTED | no published video |

## Integrity incidents

| File | Incident | Resolved |
|---|---|---|
| outputs/phase5f/INCIDENT_phase5e_fingerprint_overwrite.json | Phase 5F code overwrote a Phase 5E artifact | False |
