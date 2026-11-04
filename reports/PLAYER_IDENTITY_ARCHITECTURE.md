# Persistent player identity: architecture

Status: **implemented, integrated, EXPERIMENTAL quality.** Not production-ready (see
PLAYER_IDENTITY_BENCHMARK.md and PLAYER_IDENTITY_FAILURE_ANALYSIS.md).

## Three ids, never confused

| id | meaning | produced by |
|---|---|---|
| detection | one box on one frame | `PersonComponent.detect_chunk` |
| `local_track_id` | a temporary ByteTrack/Kalman trajectory | `ByteTrackCourt._new_track` |
| `player_id` (`P1`...) | a physical participant within ONE video | `src/identity/player_identity.py` |

A player is a set of **tracklet segments**: the mapping is
`(track_id, start_frame, end_frame) -> player_id`, because raw tracks are measurably impure
(they switch people at undetected dissolves and in teammate crossings).

## Where it sits

```
Person detection -> ByteTrack -> raw tracklets -> online StableIdentityManager (unchanged)
   -> frame records (.jsonl)
   -> PERSISTENT PLAYER IDENTITY  (post-pass over the stored records + one video decode)
        ingest -> purity split -> candidate filtering -> association -> stitching
        -> participants / player count -> resolution (player_identity/1)
   -> persistent analytics (PlayerPerformanceAnalytics with identity_resolver)
   -> dashboards / contacts / strokes / rallies read player_id through the resolution
```

The layer runs after perception because a tracklet can only be judged once it has ended and
because analytics are aggregated at finalize anyway. It is the same code path for a new
analysis (`scripts/analyse_video.py`), for re-resolving an old one
(`scripts/resolve_player_identity.py`) and for the benchmark. Re-resolving never repeats
the perception pass (2,654 s for the 120 s reproduction clip; the post-pass takes ~11 s).

## Modules

| file | role |
|---|---|
| `src/identity/player_identity.py` | schema, `PlayerIdentityManager` (initialize / update / associate / stitch / finalize), scoring, decisions, `Resolution` read side |
| `src/identity/player_identity_io.py` | record adapters (unified jsonl, frozen tracker segments), `PlayerAppearanceEncoder`, the video pass (crops + pixel scene cuts) |
| `src/components/player_identity.py` | analysis integration: resolve + persistent analytics + analysis document update |
| `src/identity/player_identity_overlay.py`, `scripts/render_player_identity_overlay.py` | debug overlay (`P1 \| T13 \| 0.93 \| CONFIRMED`) |
| `streamlit_app/services/player_identity_service.py` | the dashboards' only track -> player resolver; persistent shot ownership (`owner_key`, `player_shot_counts`) |
| `streamlit_app/services/contact_identity_service.py` | re-keys the Contact & Stroke result (contacts, strokes, unified events, rally sequences) by persistent player, AFTER the pinned contact service |
| `config/player_identity.yaml`, `src/config_validation.py::resolve_player_identity_config` | configuration in the existing system |

**Pinned files are untouched.** `config/unified_pipeline.yaml`, `streamlit_app/services/contact_stroke_service.py` and `streamlit_app/services/shot_event_service.py` are hash-pinned (regression tests of the contact-detector study and/or the frozen stroke model's pipeline fingerprint). The identity layer therefore has its own config file and wraps those services' outputs instead of editing them; `src/tests/test_player_identity_layer.py::test_30` asserts the pins and that the frozen model manifest still verifies.

Reused, not duplicated: the record's foot point and court homography (no second
calibration), `is_player` from `PlayerFilter`, ViTPose keypoints and quality, the existing
HSV appearance embedder (`src/identity/appearance.py`), the tracker's own provenance.

## Stages

1. **Ingest.** Foot point = midpoint of the ankles when both are reliable (pose), else bbox
   bottom-centre; projected through the record's own `homography_image_to_court` when the court
   validated (`position_source` COURT), otherwise image space only. Pose geometry (limb lengths
   / torso) when the pose layer graded the player. A shoulder-hip "torso rectangle" for the
   appearance crop.
2. **Purity split.** A raw track is cut at: a shot change; a flagged dissolve; a scene cut
   found in the pixels (an isolated spike in thumbnail change, collapsed per transition - this
   catches rally edits the shot detector does not flag); a physically impossible jump
   (> 1 box height in one frame AND > 3 m on court); a sustained appearance change point
   (windowed shirt-colour similarity < 0.60); and occluded edges (the first/last frames where
   the box is > 50 % covered by another box are split off and never used as evidence).
3. **Candidate filtering.** Every tracklet is TRACK_CANDIDATE / PLAYER_CANDIDATE /
   CONFIRMED_PLAYER / OFF_COURT_PERSON / UNCERTAIN from duration, valid observations, court
   containment (+1 m margin), `is_player` votes, pose availability and quality, speed
   plausibility and stability. Short tracks are kept and may still be stitched.
4. **Association.** Chronological. Per new tracklet, every compatible identity (not alive at
   the same time, gap within the window, physically reachable) is scored on:
   - court: distance between end and start, physical feasibility gate (8 m/s + 1.5 m slack);
   - motion: Kalman-style constant-velocity prediction on the court plane (image plane when
     the court is unavailable), normalised by gap;
   - temporal: a feasibility window with a flat interior (gap is anti-predictive of identity);
   - pose: limb-proportion similarity weighted by pose quality;
   - appearance: shirt-only HSV similarity against the identity's gallery (up to 8 embeddings,
     updated only from confident, consistent observations);
   - history: court-side consistency (soft; a side change is allowed after a change of ends);
   - OCR: slot reserved, always null (no jersey OCR is wired; badminton kit is unnumbered).
   Weights are configurable and renormalised over AVAILABLE components; every association
   keeps its component scores.
5. **Evidence hierarchy.** With positional continuity (same scene, gap <= 10 s) the decision is
   GEOMETRIC and appearance only vetoes (conflict / drift). Without it (across a scene change,
   or 10-60 s gaps) it is a RE-IDENTIFICATION on appearance (+ pose) at a higher bar. The two
   scales are never compared.
6. **Decisions.** CONFIRMED join only with score >= threshold (+0.10 beyond 3 s), a 0.20 margin
   over every competitor (other identities AND other tracklets born together for the same
   identity) and no contradicting component. Otherwise IDENTITY_UNCERTAIN (unassigned, with
   `possible_players`), IDENTITY_CONFLICT, IDENTITY_REVIEW_REQUIRED (appearance drift on a
   geometric join) or NEW_TRACK_CANDIDATE.
7. **Anchors and provisional identities.** A tracklet that fits nobody founds an ANCHOR; an
   unsafe join founds a PROVISIONAL identity that keeps its scene's chain together but is never
   re-identified into and never becomes a participant (otherwise ambiguity breeds duplicates
   that make every later decision ambiguous). Provisional identities still count as
   competitors in the margin.
8. **Participants and player count.** Participants = anchors with >= 45 real observations over
   >= 2 s and a confirmed-player tracklet. Match mode is declared or inferred from concurrent
   on-court player tracklets (independent of resolution). Singles 2 / doubles 4 is a checked
   constraint: PLAYER_COUNT_CONSISTENT, PLAYER_COUNT_UNCERTAIN or PLAYER_IDENTITY_ANOMALY.
   Nothing is deleted or merged to fit the count.

## Schema (player_identity/1, `PLAYER_IDENTITY_SCHEMA_VERSION = 1`)

Persistent player: `player_id, match_id, identity_kind, identity_state, participant,
first_seen_frame, last_seen_frame, duration_seconds, observed_seconds, track_ids, segments,
identity_confidence, court_history, court_side_frames, pose_quality, appearance_quality,
reassociation_count, uncertainty_count, possibly_same_as, review_reasons, display_index`.

Track mapping: `track_id, segment_id, player_id, start_frame, end_frame,
association_confidence, association_method, association_reason, identity_state,
tracklet_class, split_reason, components, candidates, possible_players, features`.

## Downstream contract

Every event gets `track_id, player_id, player_identity_confidence, identity_state`
(`Resolution.event_identity`). Contacts carry `persistent_player_id`; rally sequences carry
`hitter_player_id`; analytics records are keyed `<video>:player_P1` with
`identity_scope: PERSISTENT_PLAYER` and the member `track_ids`. A null `player_id` is
unassigned, never "player 0", and an event on a non-participant tracklet is excluded from
per-player counts with the reason `NOT_A_CONFIRMED_PARTICIPANT`.

## Safety properties (tested)

- `track_id` is never a `player_id`; analytics never aggregate by raw track under a resolution.
- Background people and officials never become participants (off-court, `is_player` False,
  insufficient evidence).
- When two identities, or two tracklets, fit about equally: uncertainty, not a merge.
- No cross-scene link without appearance evidence; no link beyond 60 s.
- Missing evidence is null, never zero, and carries no weight.
- `global_player_id` stays null: identity is within one video.

---

# HARDENING (v3) architecture

Unchanged pipeline: Person Detection -> ByteTrack -> raw tracklets -> candidate filtering ->
PlayerIdentityManager -> persistent ids -> stroke / rally association -> analytics ->
dashboard. No second tracker, Kalman filter or court calibration was added; v3 lives inside
`PlayerIdentityManager` (post-pass), plus one analytics-safety module.

## Modes (`player_identity.mode`)

| mode | what runs | status |
|---|---|---|
| `legacy` (**default**) | BASELINE v1 exactly - `LEGACY_FORCED` switches every v3 key off (verified: identical track_map on the original clip; test_h01) | shipped |
| `candidate` | v3: kinematic split, teammate-swap hypotheses, lower-body evidence, temporal history, drift refusal, gallery protection | opt-in; published as `NOT_PRODUCTION_VALIDATED` |
| `production` | v3 as a validated system | refused by `resolve_player_identity_config` unless `outputs/player_identity_benchmark/PRODUCTION_READINESS.json` says PRODUCTION_READY with every gate PASS |
| `enabled: false` | no identity layer: raw-track analytics (the pre-identity behaviour) | rollback |

## v3 stages (candidate mode)

1. **Kinematic split** (purity): a raw track whose real box moves > 0.9 box heights within
   2 frames is cut (`KINEMATIC_JUMP`); pieces on either side carry different
   `kinematic_epoch`s and positional continuity never crosses them (`_components`:
   `kin_break` -> not same scene -> appearance re-identification only). Image space because
   the court plane is the dominant noise source (FAILURE_ANALYSIS section 8).
2. **Encounters** (`_encounter_groups`): intervals where two real boxes overlap
   (coverage > 0.25) while both tracks existed before in the same scene, unioned into groups.
   Every member track is cut into before / during / after pieces. During-pieces are not
   evidence. While a group is open its before-identities are reserved (`_busy`).
3. **Teammate-swap hypotheses** (`_resolve_encounter`): per member pair, court side decides
   when all windows are clearly on opposite halves (players cannot cross the net); otherwise
   Delta = continue - swap over shirt, lower body (shorts / shins / shoes) and pose
   (`swap.*_weight`; image motion measured but weight 0). CONTINUE if Delta >= -0.203, SWAP
   if Delta <= -0.232 with 15 frames of sustained evidence, else RECOVERY over a 10 s window
   against each identity's trusted history (margin 0.30), else UNRESOLVED: the after-pieces
   found provisional identities (`player_id` null publicly) carrying the players they could
   be. A group in which every survivor's shirt changed is a SCENE_TRANSITION (undetected
   dissolve), not a swap.
4. **Longest-chain naming** (`_reanchor`, temporal history on): within a lineage of
   unresolved encounters, the persistent ids go to the interval with the most observations.
5. **Gallery protection** (`_absorb`): only trusted samples (confidence >= 0.70, not an
   overlap frame, not closer to another live identity than to its own by > 0.02) enter the
   shirt / lower-body / pose / ReID galleries and the decay-weighted temporal history;
   rejections are counted per identity.
6. **Drift refusal**: a geometric join the shirt contradicts (raw similarity < 0.70) is not
   made (`IDENTITY_CONFLICT`); legacy makes it and flags `IDENTITY_REVIEW_REQUIRED`.

Every v3 number came from the development clip by rules written before the search
(`scripts/player_identity_hardening_calibrate.py`, `hardening_dev_selection.json`).

## Evidence components

`court, motion, temporal, pose, appearance, history, ocr, lower_body, tracklet, reid` with
configured weights (`association.*_weight`), renormalised over AVAILABLE components; a
component that could not be measured is null (UNAVAILABLE), never zero. `lower_body_weight`
0 (dev grid: no effect), `tracklet_weight` 0 (recorded only), `reid` null (no provider).

## Pluggable providers

`PlayerAppearanceEncoder` (HSV shirt crop; `encode_lower` for the lower body) and
`ReIDProvider` / `NullReIDProvider` / `make_reid_provider` in `player_identity_io.py`. A
provider must declare `is_a_trained_person_reid_model`; the shipped one is always
UNAVAILABLE and nothing depends on it.

## Schema additions (player_identity/1, additive)

track_map entries: `public_player_id` (null unless a confirmed participant), `canonical_state`
(the production vocabulary `CANONICAL_STATES`), `encounter`, `recovery`, `kinematic_epoch`,
`gallery_trusted`. Player records: `schema_version`, `public_player_id`, `canonical_state`,
`identity_evidence` (per component, null where never measured), `lower_body_quality`,
`gallery`, `confidence_history`. Document: `mode`, `validation_status`, `encounters`,
`kinematic_jumps`. `Resolution.canonical_state(track, frame)` serves the vocabulary;
`Resolution.event_identity` keeps its original four keys (a pinned downstream contract).
Identity confidence (`association_confidence`) and analytics validity
(`kinematic_validity`) are separate fields in separate records.

## Kinematic validity (all modes)

`src/components/kinematic_validity.py`: `classify_step(prev, cur)` -> VALID / INVALID /
UNCERTAIN with `raw_speed_mps`, `raw_distance_m`, `speed_mps` / `distance_m` (null unless
VALID), `invalid_reason` in {TIMESTAMP_INCONSISTENT, CAMERA_CUT, IDENTITY_TRANSITION
(uncertain), TRACK_JUMP, HOMOGRAPHY_JUMP, OFF_COURT_POSITION, SPEED_ABOVE_HUMAN_LIMIT}.
`KinematicValidator` streams one player and never takes an invalid position as the next
reference (one bad court fit costs one sample; re-anchors after 3 consecutive invalid steps).
The only speed limit is the published human sprint record (12.42 m/s); nothing is clamped.
Consumers: published persistent-player analytics
(`AnalyticsPolicy.kinematic_validation = True` in `persistent_player_records`; record block
`kinematic_validity`, cells `court_steps_valid/invalid/uncertain`), the dashboard
`movement_timeline` (samples `status = INVALID`, speeds `speed_mps = null` + raw), heatmap
points, the position scatter, the Video Analysis research movement block, data-quality flags
and the AI Coach context. The per-track debug records stay raw (default `False`, the
analytics layer's existing count-never-filter tests).
