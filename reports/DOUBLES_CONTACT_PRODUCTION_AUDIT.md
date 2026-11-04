# Doubles contact: production architecture audit

**For:** engineers and the project owner.

**Date:** 2026-10-10. This audit was read from the code and from stored artifacts, before any runtime change in this round.

**Verdict:** the production path **is established**. Runtime work may proceed under the owner's authorisation, which reads:

> "Flag-gated edit: authorise a minimal edit to contact_stroke_service.py: court_frame_for (and later analyse) dispatch on explicit flags in a new config file; every flag defaults to today's behaviour, and baseline output equivalence plus rollback are tested. No other protected file is touched."

**What this report is:** a description of the code as found, plus the baseline that later changes are compared against. It contains no performance claim.

## 1. Entry points

| entry point | what it runs | contacts? |
|---|---|---|
| `run_coach_dashboard.py` (127.0.0.1:8502) | `streamlit_app/dashboard/app.py`, section `"events"` → `views/contact_stroke.render` | **yes: the only live contact path** |
| `run_dashboard.py` (8501) | the technical dashboard | no served contact model |
| `scripts/analyse_video.py`, `scripts/run_unified_pipeline.py` | `src/unified_pipeline.UnifiedPerceptionPipeline.run` | writes the per-frame records the dashboard later reads. Its own contact layers are rule-based and observe-only, and the dashboard does not serve them (§3) |

**`config/unified_pipeline.yaml` does not control the dashboard's contact layer.** No key in it is read by `contact_stroke_service`.

## 2. The live dashboard path (display time)

```
run_coach_dashboard.py
 └ dashboard/app.py  VIEWS["events"] = views/contact_stroke.render
    └ views/contact_stroke._result(ctx)
       ├ _models()   @st.cache_resource            → CSS.load_models() → ModelBundle (once per process)
       │    ├ ContactDetector.load(contact_offline_h15_tcn_E_full.pt, expect_mode="offline")
       │    └ StrokeClassifier (BFMD_offline_tcn.pt)
       └ _analysis(_cache_key, session_id, _labels_key)   @st.cache_data(ttl=1800)
          │   NOTE: Streamlit does not hash parameters named with a leading "_",
          │   so the cache is keyed on session_id alone
          ├ pipeline_service.load_analysis(session)     outputs/analysis/<session>.json
          ├ pipeline_service.frame_records(session)     outputs/analysis/<session>.jsonl, limit=100000 lines
          ├ CSS.analyse(bundle, frames, analysis, labels)            contact_stroke_service.py:406
          │   ├ CDET.perception_to_evidence(frames)  → poses{frame:[rows]}, shuttle{frame:box}, court_valid
          │   ├ court_frame_for(video_id, frames)     :327  ONE court for the whole video:
          │   │     corner keypoints, else the FIRST valid-flagged record's homography, inverted.
          │   │     No geometric validation. No camera-shot awareness.
          │   ├ court is None → LAYER_NO_COURT, early return (no rally block, no events)
          │   ├ discipline(court, poses)              SINGLES / DOUBLES / DISCIPLINE_UNKNOWN
          │   ├ bundle.contact.detect_video(video_id, court, poses, shuttle, court_valid, fps, frame_range)
          │   │     31-frame TCN, frame threshold 0.70, event threshold 0.80 (sidecar),
          │   │     NMS 6, candidate reach 3, association margin 20 px + alternation
          │   ├ _contact_rows → timestamp_seconds = frame / fps   (fps from the analysis, default 30)
          │   ├ _one_player_per_side(court, poses)    reduces pose rows to one per side
          │   ├ bundle.stroke.classify_contact(...)   per contact, threshold 0.5 (dashboard constant)
          │   ├ _rally_block(frames, contacts, ...)   pipeline rally records, else src.rally.segmenter
          │   └ _unified(...)                         the one event feed every surface reads
          └ contact_identity_service.apply(result, frames, analysis)
                re-keys contacts to persistent players when a `player_identity` resolution exists.
                It calls court_frame_for AGAIN (line 73) for track_at_contact.
```

**Other callers of `court_frame_for`:**

- `src/stroke_multimodal/input_adapter.py:190-195`;
- research scripts (phase 5b/5c/5d, `benchmark_stroke_multimodal`).

None of them is on the dashboard path.

## 3. The batch path (perception time)

```
scripts/analyse_video.py | scripts/run_unified_pipeline.py
 └ UnifiedPerceptionPipeline(cfg, base).run(video, on_record)          src/unified_pipeline.py:315
    ├ VideoReader(video, start_sec, seconds)        src/components/video_reader.py (OpenCV)
    │     frame_index = int(start_sec*fps) + i after a POS_FRAMES seek; timestamp = index / fps
    ├ per chunk: RF-DETR person / racket / shuttle (shuttle threshold 0.55, tiled, keep_best_only)
    ├ per chunk: CourtComponent.detect_chunk          src/components/detectors.py:126
    │     24-keypoint court model; a homography is re-solved EVERY frame;
    │     `valid` = fit residual under the configured bound
    └ per frame: _process_one                        :667
       1 ShotBoundaryDetector.feed                  player_tracking/shot_boundary.py:43
           causal histogram distance; hard cut 0.45, min shot 8 frames, dissolve runs
           (configs/tracking.yaml). Gives the `shot` block: shot_id, is_boundary, is_dissolve
       2 PlayerTrackerComponent.update               ByteTrackCourt + RecoveryGate (wraps player_tracking)
           Kalman-predicted boxes are marked provenance="predicted"
       3 filter_players, observe_continuity (lifecycle)
       4 ViTPose-base on reported tracks             usyd-community/vitpose-base-simple, quality gate
       5 identity_for → identity.stable_player_id (track continuity; global id withheld)
       6 racket association / attribution            experimental namespace when enabled
       7 shuttle temporal filter                     DISABLED (shuttle_temporal_filter.enabled: false):
           argmax confidence, nothing interpolated
       8 shuttle validity (observe), then the rule-based experimental layers
           (contact_candidate, contact_event, contact_event_attribution, shot_*, rally, analytics)
           written under experimental_analytics. Observe-only: the dashboard does not read them.
    → outputs/analysis/<session>.jsonl (one record per frame) + <session>.json (meta)
 post-pass: scripts/resolve_player_identity.py → player_identity block (mode: legacy)
```

## 4. Each traced concern

| concern | where | what it does today | consequence for doubles contact |
|---|---|---|---|
| decoding / timestamps | `video_reader.py` (OpenCV) | `index / fps`; an inexact seek on VFR files | five FineBadminton files are VFR; `frame / fps` drifts by up to 0.70 s (`VIDEO_TIMESTAMP_VALIDATION.md`). The dashboard repeats `frame / fps` |
| camera cuts | `ShotBoundaryDetector` | `shot.shot_id` per record | **the dashboard ignores it**: one court and one detector pass span every cut |
| court | `CourtComponent` (per frame) → `court_frame_for` (per video) | first valid-flagged homography, unvalidated | measured flipped or degenerate on 23.7 % of held-out windows; a replay-shot court made 4 contacts become 1 (`CONTACT_MODEL_COMPATIBILITY_ANALYSIS.md`) |
| RF-DETR shuttle / person | `detectors.py` | best single shuttle per frame; people ≥ 0.10 | the detector is served raw RF-DETR points with no trajectory model; training used TrackNet tracks |
| tracking / Kalman | `player_tracker.py` → `ByteTrackCourt` | local_track_id, provenance detected/predicted, lifecycle fields | the stored records carry up to 5 tracks (incl. officials); the contact feature builder carries **two** player slots |
| ViTPose-base | `pose_estimator.py` | 17 keypoints + per-keypoint confidence + quality status | consumed through `perception_to_evidence` |
| contact | `src/contact/detect.py` via `CSS.analyse` | TCN over 96 features; no abstention between model and screen | `src/contact_events` (candidate layer, trial path) is **not imported** by any dashboard module |
| stroke | `src/stroke/model.py`, `stroke_inference.py` via `classify_contact` | 12 BFMD classes, threshold 0.5, display taxonomy maps to the 9 requested | High Serve / Flick Serve / Low Serve cannot be produced (`stroke_gate.json`) |
| identity / side | `player_identity_service`, `contact_identity_service` | `config/player_identity.yaml` `mode: legacy`; PLAYER_01 = far half | on doubles a half holds two people, so the positional reference is per half |
| caching | `views/contact_stroke.py` | `cache_resource` for models; `cache_data` keyed on session_id, 30-minute TTL, in memory only | a configuration change mid-process would be masked by a cached result. **Any new flag must be fixed per process** (§7) |
| configuration / flags | — | the contact page has **no flags**; thresholds are constants and checkpoint sidecars | there was no switch for a court policy |
| logging | streamlit stdout (`outputs/dashboard_8502*.log`) | no structured contact log | — |

**Modules inspected:**

- `src/contact_events/*`, the experimental candidate layer and the hardening round's trial path;
- `src/stroke/model.py`, `src/stroke/feature_builder.py`;
- `src/components/shot_features.py`, the batch-time rule-based geometry, observe-only.

Nothing in them is on the dashboard path.

**Reports reviewed:**

- `CONTACT_INFERENCE_HARDENING_DESIGN.md`;
- `CONTACT_MODEL_COMPATIBILITY_ANALYSIS.md`;
- `CONTACT_TRACKER_WARMUP_EVALUATION.md`;
- `CONTACT_NEXT_EVALUATION_READINESS.md`, which is NOT_READY;
- `CONTACT_RUNTIME_EVIDENCE_AUDIT.md`.

## 5. Baseline (recorded before any change in this round)

**Git:**

- HEAD `bb4363a`, branch `main`;
- 526 entries in `git status --porcelain`, all pre-existing uncommitted work;
- nothing in this round is committed.

**Models and configuration (sha256 prefixes):**

| artifact | sha256 prefix | version |
|---|---|---|
| `outputs/contact_models/contact_offline_h15_tcn_E_full.pt` | `568aca8c8398b281` | TCN, 167,810 params, offline, 31 frames |
| `outputs/stroke_models/BFMD_offline_tcn.pt` | `cb4b12b225660c1c` | `stroke_temporal_model/1` |
| `config/unified_pipeline.yaml` | `26c3bd09a88c1bf1` | — |
| `config/player_identity.yaml` | `6109858ecd2bd18d` | `mode: legacy` |
| `contact_stroke_service.py` | baseline file hash in `production_baseline.json` | `contact_stroke_service/1` |

**Deterministic outputs:** `scripts/contact_stroke_baseline.py verify` was run at 2026-10-10T15:04, before any edit. The snapshot is kept at `outputs/contact_stroke/production_verify.pre_doubles.json`.

- **26 protected files:** 0 changed against the baseline recorded 2026-10-10T00:07.
- **`analyse()` digests** (timestamps excluded): all three identical:

| analysis | digest prefix | contacts | contact frames |
|---|---|---|---|
| `upload_af9cbeec82` | `5bd77930a32cf8c2` | 8 | 20, 46, 98, 141, 196, 234, 268, 289 |
| `upload_84103b506e` | `50094454a8ec0916` | 7 | 90, 121, 137, 169, 184, 219, 238 |
| `upload_0e46ae10d1` | `50094454a8ec0916` | 7 | identical to the previous row: the same footage stored twice |

- **Candidate-layer production arm:** reproduces the production frames exactly, 3 of 3.

**These fixtures are single-camera-shot singles uploads** (one `shot_id` each). They prove the singles path is unchanged, but they cannot exercise anything per-shot. Multi-shot behaviour is tested on synthetic records and on the registered DEVELOPMENT doubles perception (§6).

**Test outcomes before the change.** The latest full regression (`outputs/contact_stroke/test_results.json`, 2026-10-10T07:01) ran 50 modules: **2,779 passed and 4 failed**. All 4 failures are pre-existing and were present in the 2026-10-09 baseline:

- `test_bfmd_contact_recall` test_24;
- `test_rally_segmentation` test_48;
- `test_stroke_inference`: online checkpoint `pre_frames`;
- `test_stroke_model_training` test_11.

No production file has changed since then: the hashes were verified above.

## 6. Data available to this round

| data | status | allowed use this round |
|---|---|---|
| 3 stored uploads (`outputs/analysis/upload_*`) | production fixtures | baseline equivalence |
| 21 BFMD doubles DEVELOPMENT rallies, perceived (`outputs/contact_stroke/diagnostics/perception/*.json.gz`) | registered DEVELOPMENT; read before | diagnostic dry runs of the new layers; **not evaluation** |
| 4 trial results (`outputs/contact_stroke/trial/results`) | DEVELOPMENT; no names, no paths | trial UI |
| consumed FINAL_TEST (211 units) | consumed | **none read** |
| new consented footage | none exists | — |

## 7. What this means for the integration

1. **One switch point.** The court is chosen in exactly one function on the live path, `court_frame_for`, called by `analyse` and again by `contact_identity_service.apply`. A court policy must be dispatched there or in `analyse`, behind a flag whose default is today's code.
2. **Cut-awareness needs `analyse`, not only `court_frame_for`.** `detect_video` takes one court. A per-shot court therefore means one detector pass per camera shot, each with its own court and frame range, and a typed unavailable state for a shot that has none.
3. **Flags must be fixed per process.** The view's `cache_data` is keyed on the session alone and the view file is protected. So a flag read per call could serve results computed under another policy for 30 minutes. Reading the flags once per process makes a policy change take effect only on restart, which clears the in-memory cache.
4. **Additive layers only.** The trajectory, temporal-contact, attribution and diagnostics layers must add keys and never change `contact`, `stroke`, `rally` or `events`. The digests in §5 are what that is checked against.
5. **Identity is not touched.** `contact_identity_service`, `player_identity_service` and `config/player_identity.yaml` stay as they are (`mode: legacy`).

## 8. Addendum: a constraint found after this audit (same day)

**`contact_stroke_service.py` is pinned byte for byte by a second frozen contract**, which this audit missed.

- It is listed in the stroke pipeline fingerprint (`src/stroke_multimodal/fingerprint.py`, `CODE["contact_local_court"]`).
- That fingerprint is verified, fail-closed, by the frozen external-validation model manifest (`models/frozen_external_validation/model_manifest.json`).
- `test_player_identity_layer` test_30 also pins its hash prefix.
- `contact_identity_service.py` states that the file "must stay byte-identical" for this reason.

**So the switch point named in §7 cannot be edited without breaking a frozen contract,** even when outputs stay identical.

- The authorised edit was made and tested.
- Then it was reverted, because `manifest.verify` failed: "frozen model check FAILED - STOP".
- See `COURT_AWARE_CONTACT_IMPLEMENTATION.md` §1.1 and `DOUBLES_CONTACT_PRODUCTION_READINESS.md` §6.

**Files on the live contact path, and what pins each:**

| file | contact baseline (`production_baseline.json`) | stroke fingerprint (`fingerprint.CODE`) |
|---|---|---|
| `streamlit_app/services/contact_stroke_service.py` | yes | **yes** |
| `streamlit_app/dashboard/views/contact_stroke.py` | yes | no |
| `streamlit_app/services/contact_identity_service.py` | no | no (identity code; out of scope) |
| `src/stroke/stroke_inference.py`, `src/stroke/court_frame.py`, `src/stroke/feature_builder.py` | partly | **yes** |

## 9. Update: the live path after the Option A wiring (2026-10-10)

The owner authorised wiring at the **view** boundary, which is not part of the stroke fingerprint. The live path is now:

```
views/contact_stroke._result(ctx)
 ├ contact_analysis_router.decide()          config/contact_dashboard_integration.json ("route": "legacy")
 ├ legacy (DEFAULT) → _analysis(...)  UNCHANGED → contact_identity_service.apply(contact_stroke_service.analyse(...))
 └ flagged_analysis (only when routed) → _flagged_analysis(config_key, ...)  separate cache
      → contact_analysis_router.run → flagged_analysis.analyse(..., decoded frame size)
      → contact_identity_service.apply (unchanged) → court_identity_consistency
```

**Unchanged:** `contact_stroke_service.py`, the stroke fingerprint, the external-validation manifest and identity.

**Details:** branch conditions, files and hashes in `DASHBOARD_FLAGGED_ANALYSIS_INTEGRATION.md`; cache keys, frame dimensions and the identity-court mismatch in `DASHBOARD_CACHE_AND_COURT_CONSISTENCY.md`.

**The "frame size is not stored" gap in §4 is closed for the flagged path:** the size comes from the decoded video.
