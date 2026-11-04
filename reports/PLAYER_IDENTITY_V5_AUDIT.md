# Player identity V5 - audit of the current system (before any V5 change)

Code audited:

- `src/identity/player_identity.py` (sha cb7290453608, the V4 registration)
- `src/identity/player_identity_io.py` (4b0f53eb8144)
- `config/player_identity.yaml` (1e92af66813a)
- `src/components/player_identity.py` (55154875423f)
- the downstream services named below

Line numbers are of those versions.

## 1. Current architecture

```
frame records (.jsonl)                                       video (one decode)
   | update / ingest_frame (l.678-776)                          | IO.add_appearance (io l.481)
   v                                                            v
tracks: raw ByteTrack ids -> [Obs]                  shirt HSV crops every 0.2 s, lower-body
   boundaries = perception is_boundary              crops, pixel scene cuts (io l.385);
              + pixel scene cuts                     ReID provider = "none"
   |
finalize (l.2532)
   build_tracklets (l.1170)
     V4: _v4_evaluate_crossings (l.996): a crossing is cut ONLY on TRACKER_CONFLICT
     cuts: SHOT_CHANGE, DISSOLVE, TELEPORT, KINEMATIC_JUMP, conflicting crossings
     appearance purity split, occluded-edge trim
   stitch (l.1693)
     classify every tracklet (l.1338): OFF_COURT_PERSON / UNCERTAIN / TRACK_CANDIDATE /
       PLAYER_CANDIDATE / CONFIRMED_PLAYER
     birth batches (tracklets born together and alive together)
       associate (l.1427) -> _components (l.1481) -> _combine (l.1588)
         same scene:   GEOMETRIC regime (court + motion decide, appearance vetoes)
         across a cut: REID regime (appearance [+ pose]; court / motion are switched off)
       _assign_batch (l.2263): Hungarian one-to-one INSIDE the birth batch
       decision: join | AMBIGUOUS_MARGIN | LOST_ONE_TO_ONE | BELOW_THRESHOLD_NEAR_MISS |
                 RESEMBLES_PROVISIONAL | found ANCHOR | found PROVISIONAL | unassigned
   _participants (l.2437): ANCHOR + >= 45 real obs + >= 2 s + a CONFIRMED_PLAYER piece
   _match_mode / _player_count (l.2485-2529)
   track_map / Resolution (l.2793): (track_id, start, end) -> player_id, canonical_state,
     tracker_state, intervals
```

## 2. Where each V5 concern lives today

| concern | current implementation | gap for V5 |
|---|---|---|
| PlayerIdentityManager | `PlayerIdentityManager` (l.609). Modes legacy (v1) / candidate (V4) / v3_rejected / production; `version` property (l.625) | no v5 mode |
| tracklet lifecycle | `Tracklet` (l.534): pure segment of a raw track; `classify`; `stitch`; `track_map` | none: reused |
| identity gallery | `Identity` (l.576): `gallery` (shirt, last 8), `lower_gallery` (per channel), `reid_gallery`, `pose_vecs`, `history`. Filled by `_absorb` (l.2364): confidence >= 0.70, contamination margin 0.02, interval frames excluded (V4) | per IDENTITY, and identities are fragments: one person owns several identities (below). No persistent PLAYER gallery, no quality or temporal weighting, no "update only after cross-cut confirmation" |
| appearance provider | `IO.PlayerAppearanceEncoder` (io l.37): HSV histograms of the shirt core crop; not a learned model | measured weak on same-kit teammates (AUC 0.56) |
| lower-body provider | `encode_lower` (io l.80): shorts / shins / shoes HSV patches from pose keypoints, sharpness-gated | same weakness (AUC 0.56-0.63) |
| ReID | `IO.ReIDProvider` / `NullReIDProvider` (io l.106-163): `embed()` only, always UNAVAILABLE; config validation admits only `reid_provider: none` | no `extract_embedding / compare / batch_compare`, no approved-model registry, no checkpoint |
| camera-cut handling | a sorted list `boundaries` (perception `is_boundary` + pixel cuts) and `dissolves`. `_shot_of` (l.848) is the only query. Tracklets are cut at every boundary (SHOT_CHANGE); across a cut `_components` drops court / motion / history and requires shirt similarity >= 0.80 (`min_cross_scene_appearance`) | a cut is not an EVENT: no confidence, reason, shot ids or timestamp. The perception shot detector barely fires (0, 2 and 5 boundaries on the three clips checked); the pixel detector finds 8-13 per 180 s but its strength is discarded |
| identity state machine | tracklet states CONFIRMED / CANDIDATE / IDENTITY_UNCERTAIN / IDENTITY_CONFLICT / IDENTITY_REVIEW_REQUIRED / NEW_TRACK_CANDIDATE / OFF_COURT; canonical states + RECOVERY_PENDING (V3 only) | no post-cut recovery window: a post-cut tracklet is decided once, from its first 8 crops |
| reassociation | within a birth batch only (`_assign_batch`), plus encounter / V4 crossing logic within a shot | **no joint assignment across a cut**. Tracklets born after a cut in different batches compete independently; duplicate identities compete with the real one |
| scoring | `_combine`: weighted mean of measured components; REID regime uses appearance + pose (+ lower body at weight 0 in the shipped config) | no court-context (team half) or player-history term across a cut; no component record per persistent player |
| uncertainty | `_unsafe` (l.2308): an unsafe join founds a PROVISIONAL identity (never a participant) or leaves a short tracklet unassigned; V4 crossing intervals | uncertainty is never recovered later from more evidence |
| dashboard | `player_identity_service`, `player_performance_service.all_bundles`: participants only, keyed by persistent `player_id`; anomaly banner | none (reads the same document) |
| AI Coach | `coach_context._identity_status` (l.70): every persistent participant is "CONFIRMED_PERSISTENT_PLAYER" | does not know which part of a player's observations is uncertain (for example after a camera cut) |
| kinematic validation | `src/components/kinematic_validity.py`; validated records use the two-step sustained series | none: kept |

## 3. Contracts that must not change

| contract | where | why |
|---|---|---|
| `track_id` is never a `player_id`; mapping (track_id, start, end) -> player_id | `track_map`, `Resolution` | every downstream consumer |
| `Resolution.event_identity` returns exactly 4 keys | l.2840, layer test_21 | stroke / contact / rally services |
| legacy resolution byte-identical to BASELINE v1 | test_h01 | production |
| v3_rejected reproduces the stored V3 resolutions | V3_PREREGISTRATION amendments | reproducibility |
| V4 (candidate) reproduces its registered behaviour | V4_PREREGISTRATION.json | V4 stays a frozen candidate |
| `production` refused without a READY readiness record | `config_validation.player_identity_production_allowed` | gate |
| participants only: ANCHOR, >= 45 real obs, >= 2 s | `_participants` | dashboard counts |

## 4. Configuration in force

- `config/player_identity.yaml`: mode legacy; V4 in `v4:`.
- Cross-scene association: `decision.ambiguity_margin` 0.20; `min_identity_confidence` 0.55;
  `cross_scene_requires_appearance` true; `min_cross_scene_appearance` 0.80;
  `stitching.max_reid_gap_seconds` 60.
- Appearance: HSV, crop every 0.2 s, boxes >= 40 px, occlusion coverage <= 0.25.
- Gallery: 8 embeddings, trusted >= 0.70, contamination margin 0.02.

## 5. Measured failure points (camera cuts)

**New footage** (label-free, `v4_results_newfootage.json`):

- 85-93% of in-court player observations carry no confirmed participant id, under legacy and V4
  alike.
- Largest reason: `IDENTITY_UNCERTAIN: AMBIGUOUS_MARGIN`: 9,807 of 15,466 unassigned
  observations (development segment) and 4,653 of 11,857 (validation segment). Then
  RESEMBLES_PROVISIONAL_IDENTITY and BELOW_THRESHOLD_NEAR_MISS.
- 12-13 camera cuts per 180 s.

**Development clip** (upload_85833c4c32, labels v1.1, V4 resolution):

- **Identity fragmentation.** 6 real players become 23 identities; SHETTY alone owns 7 (P3, P6,
  P10, P15, P17, P20, P22). After each cut a returning player usually founds a new identity
  (ANCHOR when nothing scores above threshold, PROVISIONAL when unsafe), and no later step
  consolidates them.
- **Ambiguity is often between duplicates of the same person.** For example tracklet T25
  (SHETTY) scored P10 0.661 vs P3 0.619. Both are SHETTY, but the 0.20 margin calls it
  ambiguous. Once duplicates exist, every later decision against them is ambiguous too.
- **Teammate ambiguity cuts both ways.** Weighted by observations, among unresolved post-cut
  tracklets with a labelled rival:
  - the top candidate was right for 1,203;
  - the teammate rival was right for 766;
  - neither was right for 649.

  Single-tracklet scores are not reliable between teammates; only joint constraints (two people
  visible at once cannot be one player) and consolidation add information.
- **Wrong cross-cut joins exist.** P2 and P19 each contain two people (BEARD + NAVEEN, same
  kit) from REID-regime joins.

## 6. Missing capabilities (what V5 adds)

1. CAMERA_CUT as a first-class event: frame, timestamp, confidence, previous / new shot id,
   reason (detector agreement, pixel signal, dissolve).
2. A persistent PLAYER gallery: per persistent player, quality- and confidence-gated, temporally
   weighted, contamination-protected, updated only after a cross-cut identity is confirmed.
3. A pluggable `PersonReIDProvider` (`available / extract_embedding / compare / batch_compare`)
   with an approved-model registry; ReID unavailable is UNAVAILABLE, never a score.
4. Cross-shot consolidation by GLOBAL assignment per camera cut:
   - the within-shot chains V4 produced are assigned jointly to persistent players (Hungarian);
   - co-occurring chains can never share a player;
   - a joint assignment margin decides confirmed / uncertain / new.
5. A recovery window: a post-cut assignment is confirmed only when the evidence accumulated over
   the chain is decisive. The frames before confirmation are RECOVERY_PENDING.
6. Cross-cut metrics: cut count, tracks after cuts, successful / failed re-identifications,
   cross-cut IDF1, false merges / splits, uncertainty, and confirmed-identity coverage.

## 7. Files to modify

| file | change |
|---|---|
| `src/identity/player_identity.py` | add mode `v5` (version "v5"); a `v5:` DEFAULTS section with deep validation; V4 within-shot logic gated on "v4 or v5"; call the V5 cross-shot resolver between `stitch` and `_participants`; V5-only document fields. Requires a documented V4_PREREGISTRATION amendment with V4 reproduction evidence |
| `src/identity/player_identity_io.py` | ADDITIVE: keep the pixel cut signal (change, local median, ratio) for V5's cut confidence; a ReID provider registry hook. `scene_cuts()` unchanged. Amendment as above |
| `src/identity/player_identity_v5.py` (new) | CameraCut events, PersonReIDProvider, PlayerIdentityGallery, CrossCutResolver |
| `config/player_identity.yaml` | documented `v5:` section; mode stays legacy |
| `src/config_validation.py` | nested validation of `v5`; approved-ReID registry check |
| `src/components/player_identity.py`, `scripts/analyse_video.py`, `scripts/resolve_player_identity.py` | `--identity-mode v5`; identity-certainty summary per player |
| `streamlit_app/services/ai_coach/coach_context.py` | state per-player identity certainty (uncertain after camera cuts) |
| new scripts | `player_identity_v5_calibrate.py`, `player_identity_v5_benchmark.py`, `player_identity_v5_reid_benchmark.py`, `player_identity_v5_readiness.py` |
| new tests | `src/tests/test_player_identity_v5.py` |

## 8. Files that must remain untouched

- `config/unified_pipeline.yaml`, `contact_stroke_service.py`, `shot_event_service.py`
- the frozen stroke model and manifest, the frozen stroke dataset, the 31-frame / 104-feature
  contracts
- external-validation frozen artifacts, the annotation service
- every frozen ground truth (`FROZEN.json`, `FROZEN_V3_HELDOUT.json`)
- `src/components/kinematic_validity.py` (V4-registered; nothing in V5 needs it changed)
- the new final test clip `v4_test_compilation_900`: perception only; no identity layer runs on
  it before human labels are frozen

## 9. Ground-truth position (blocks the production gates, not development)

- `config/reviewer_registry.json`: ONE active reviewer (`joneswilliam1011@gmail.com`), scopes
  `serve_subtype_annotation`, `external_validation_annotation`. No reviewer has an
  identity-annotation scope.
- Two independent reviewers with that scope do not exist. No reviewer can be invented, so every
  human-ground-truth gate is BLOCKED until the project owner registers them.
- Labels available for development:
  - the development clip v1.1 (model-made, self-reviewed);
  - the frozen 56-episode continuity set (video1 / video2 dev split; video4 test split; labelled
    by the model in two passes, 18 double-reviewed).
  None is human ground truth.
