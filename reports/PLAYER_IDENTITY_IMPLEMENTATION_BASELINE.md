# Persistent player identity: implementation baseline (Phase 1 audit)

Read-only audit of the identity system **before** the persistent-identity-manager work. Nothing
in `src/` was changed to produce it.

**Disclosed:** on the same day, before this audit, records in
`outputs/player_identity_benchmark/` that a stale session had overwritten were restored:
`PRODUCTION_READINESS.json` (the V6-P record), `V6_READINESS.json`, and one misattributed
V5.1-protocol amendment. They were regenerated with each version's own script; the gate
outcomes match the published reports (V6: 10 / 3 / 9 / 12; V6-P: 23 / 4 / 5 / 1).

## 1. Production mode and rollback today

- **Production identity = `player_identity.mode: legacy` (BASELINE v1).**
  - Source: `config/player_identity.yaml`, and `DEFAULTS["mode"] = MODE_LEGACY` in
    `src/identity/player_identity.py`.
  - `mode: production` is refused by `src/config_validation.py` unless
    `PRODUCTION_READINESS.json` says `PRODUCTION_READY` with every gate PASS. It says
    `NOT_READY_FOR_PRODUCTION` (V6-P record).
- **Rollback is already one configuration value**, because persistent identity is a
  **post-pass**:
  - `components/player_identity.resolve_analysis` re-resolves a stored analysis from its
    perception `.jsonl` (and the video, for appearance crops) without re-running perception;
  - raw `local_track_id` stays untouched in the `.jsonl`;
  - per-track records are preserved as `track_players`.

## 2. Two identity layers (do not confuse them)

| layer | where | output | status |
|---|---|---|---|
| **in-pipeline stable identity** | `src/identity/manager.py` `StableIdentityManager`, called per frame from `src/unified_pipeline.py` (`self.identity.update`, ~l.1346) | `players[].identity` in every frame record: `stable_player_id` (within video), `global_player_id` (**always null**: `GlobalIdentityPolicy` refuses) | shipped; schema-validated in `src/schemas/perception_schema.py` (l.1433–1469) |
| **persistent player identity (post-pass)** | `src/identity/player_identity.py` `PlayerIdentityManager` (+ V5 / V5.1 / V6 / V6-P resolvers) | `analysis["player_identity"]` (`schema player_identity/1`): `players`, `track_map`, `match_mode`, `player_count`, `stats` | `legacy` in production; everything else opt-in |

The new work concerns the **second** layer. The first is upstream input; the new work never
modifies it.

## 3. A. The identifiers, exactly

| brief term | current name | where | notes |
|---|---|---|---|
| `detection_id` | *(not materialised)* | one entry of `players[]` in a frame record | no id survives its frame; addressable as (frame, `local_track_id`) |
| `track_id` | `local_track_id` | ByteTrack, frame records | `Obs` keys and `track_map.track_id`; never a player id ("track_id is never a player_id", `finalize()` contract string) |
| `track_segment_id` | `Tracklet.id` = `"T{track_id}.{seg}"` | `build_tracklets()` splits a raw track at kinematic jumps, scene cuts, occlusion edges and appearance splits | published per row as `track_map.segment_id`, and downstream via `Resolution.event_contract` (V6-P, additive) |
| `player_id` | `"P{n}"` (V4 identity; V5+ renamed from internal `V{n}`) | `track_map.player_id`, `players[].player_id` | **internal** chain id; the **public** id is `public_player_id`, non-null only for confirmed match participants; display label "Player N" from `display_index` |

The in-pipeline `stable_player_id` (e.g. `S3`) is a third, separate namespace. No code uses a
`track_id` as a `player_id`; the repo-wide audit of 2026-10-08 found no case.

## 4. B. Where identity is assigned

```
analyse_video.py (perception -> .jsonl + analysis JSON)
  -> components/player_identity.resolve_analysis(analysis, cfg)
       -> config_validation.resolve_player_identity_config      (mode gate, model approval)
       -> player_identity_io.resolve(records, cfg, video_id, fps, video_path)
            -> PlayerIdentityManager.ingest_frame (Obs per real / coasted observation)
            -> add_appearance (one video pass: HSV shirt, lower body, V5.1 partial crops, V6 keyframes)
            -> finalize():
                 build_tracklets()          track segments (purity cuts)
                 stitch()                   within-shot association (v1 / V4 encounters)
                 _reanchor()
                 [v5 | v5_1 | v6 | v6_production] resolve_cross_cut   (cross-cut chains, Hungarian)
                 _participants(), _match_mode(), _player_count()
       -> persistent_player_records()     (analytics by player_id, kinematic validation)
       -> apply_to_analysis()             (analysis["player_identity"], ["players"], summary)
```

The assignment proper is `stitch()` (v1/V4, within a shot) and the cross-cut resolvers (V5+).
Global assignment is `scipy.optimize.linear_sum_assignment` over chains × players plus
"new player" reservations (`V5.CrossCutResolver._solve`).

## 5. C. Downstream consumers of `player_id`

| consumer | how |
|---|---|
| `src/components/player_identity.py` | `persistent_player_records` aggregates analytics by participant `player_id`; `identity_certainty` feeds the coach |
| `src/components/player_performance.py`, `src/components/match_analytics.py` | `identity_resolver=(frame, track) -> player_id` |
| `streamlit_app/services/player_identity_service.py` | `owner_key` for stroke / rally ownership (an uncertain event is excluded and counted) |
| `streamlit_app/services/contact_identity_service.py`, `analytics_service.py`, `identity_service.py` | display and attribution |
| `streamlit_app/dashboard/*` (coach dashboard, port 8502), `player_performance_service.py`, `ai_coach/coach_context.py` | "Player N" cards, certainty text; `player_id` is a **forbidden key** in the coach context |
| `src/identity/player_identity_overlay.py`, `scripts/render_player_identity_overlay.py` | debug overlay `P2 \| T17 \| S17.1 \| 0.61 \| UNCERTAIN` |
| `src/eval/player_identity_evaluation.py`, benchmark scripts | metrics |

Contact, stroke and rally modules **do not infer identity**: they carry `track_id` and ask the
resolution (`event_identity`: four keys, frozen by several suites; `event_contract`: plus
`track_segment_id` and purity).

## 6. D/E. Versions

| mode | version | file | status |
|---|---|---|---|
| `legacy` | v1 | `player_identity.py` | **production** |
| `v3_rejected` | v3 | same | rejected (final IDF1 0.264 vs 0.810); reproduction only |
| `candidate` | V4 | same | frozen; NOT_READY (no human GT) |
| `v5` | V5 | `player_identity_v5.py` | frozen; NOT_READY (8 wrong teammate links on the compilation) |
| `v5_1` | V5.1 | `player_identity_v5_1.py` | not frozen; protects teammates by recovering nothing after cuts |
| `v6` | V6 | `player_identity_v6.py`, `_v6_evidence.py`, `_v6_crops.py` | NO_ADMISSIBLE_ARM; F-V6-1 |
| `v6_production` | **V6-P** | `player_identity_production.py`, `track_purity.py` | NO_ADMISSIBLE_ARM; readiness 23 PASS / 4 FAIL / 5 BLOCKED / 1 NOT_EVALUATED |
| `production` | — | — | refused unless every gate PASSes |

## 7. Current metrics (model-made labels; `production_selection.json`, V6-P benchmark)

| clip (role) | Legacy IDF1 | V5.1 IDF1 | V6 (jersey) IDF1 | V6-P P0 (no new model) | V6-P P1 (jersey) | notes |
|---|---|---|---|---|---|---|
| `upload_85833c4c32` (dev, doubles) | 0.312 | 0.409 | 0.409 | 0.409 | 0.409 | false merges 6 → 4 |
| `heldout_compilation_560` (dev, F-V5-1 clip) | 0.118 | 0.121 (cov 0.064) | 0.571 (2 WRONG links) | 0.121 | 0.454 (P 0.989, 0 WRONG, 14/68 re-identified) | the hard case |
| `heldout_ashith_1000` (val) | 0.810 | 0.997 | 0.997 | 0.997 | 0.997 | |
| `video5_s0` (reg, singles) | 0.805 | 0.862 | 0.862 | 0.862 | 0.862 | |
| `upload_acde4ff912` (reg, doubles) | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | |
| `upload_0e46ae10d1` (reg, singles) | 0.995 | 0.995 | 0.995 | 0.995 | 0.995 | |

**With only approved evidence (P0 = V5.1 + purity), automatic identity recovers nothing after
the compilation's 19 cuts.** Every gain on that clip came from an unapproved model (the jersey
VLM). The brief's user-assisted fallback is the remaining route to coverage without false
merges.

Performance: legacy 2.1–3.7 ms/frame identity (CPU, no torch); V5.1 / V6-shipped / V6-P within
1.1–1.5× V4. The V6 full-source configuration costs 24–74 ms/frame and about 1.2 GB RSS (the
OCR VLM).

## 8. Identity lifecycle and states (current vocabulary)

- `CANONICAL_STATES` (`player_identity.py`): `NEW_TRACK_CANDIDATE`, `TRACK_CANDIDATE`,
  `PLAYER_CANDIDATE`, `CONFIRMED_PLAYER`, `IDENTITY_UNCERTAIN`, `IDENTITY_CONFLICT`,
  `RECOVERY_PENDING`, `OFF_COURT_PERSON`, `UNASSIGNED`.
- Cross-cut decisions (V5+): `FOUNDING_FIRST_APPEARANCE`, `CROSS_CUT_CONFIRMED`,
  `CROSS_CUT_RECOVERED_LATER`, `NEW_PLAYER_NO_EXISTING_MATCH`, `CROSS_CUT_AMBIGUOUS`,
  `LOST_JOINT_ASSIGNMENT`, `RECOVERY_PENDING_INSUFFICIENT_EVIDENCE`,
  `UNMATCHED_NOT_A_PLAYER_CHAIN`, plus V5.1 (`SAME_KIT_CONFLICT_UNRESOLVED`,
  `CROSS_CUT_CONFIRMED_BY_EXCLUSION`, …) and V6/V6-P (`IDENTITY_CONFLICT_JERSEY_NAMES_A_TEAMMATE`,
  `JERSEY_WITHHELD_IMPURE_CHAIN`, `OCR_CONFLICT`).
- Track purity (V6-P): `TRACK_PURE`, `TRACK_SUSPECT`, `TRACK_IMPURE`, `TRACK_SEGMENTED`,
  `TRACK_UNCERTAIN`.

**There is no user-confirmed state, source or anchor anywhere.** Every identity is
`AUTOMATIC`, and there is no "ask the user" path.

## 9. Known failures

| id | failure | status |
|---|---|---|
| F-V5-1 | same-kit teammates swapped across a cut (colour leaning the wrong way) | prevented by V5.1 protection (at the cost of recovery) |
| F-V6-1 | impure chain (within-shot tracker swap) + correct partial jersey read + exclusion cascade → 2 wrong links | contained by V6-P purity gates (`TRACK_SUSPECT` → no naming, no exclusion anchor) |
| bootstrap | names learned only from founding chains; unreadable founding chains → jersey never binds | V6 `founding_max_reads` |
| F-ANN-1 | the external-validation annotation store is single-reviewer (latest record per event across reviewers; any reviewer can withdraw; "Your labels" shows everyone's) | **unfixed**: frozen contract; blocks independent second review in that tool |
| GT | all identity labels are model-made; two places where the printed name contradicts the label | human GT does not exist (1 reviewer, 0 with `player_identity_annotation` scope) |
| legacy | no roster protection, so long broadcasts fragment (8 participants on two doubles clips) | production behaviour today |

## 10. F. What must stay byte-compatible

- **Every earlier mode's resolutions**: `production_reproduction.json` (119 comparisons:
  legacy, V3, V4, V5, every V5.1 arm, every V6 arm — ALL IDENTICAL). The new work reruns this.
- **`Resolution.event_identity`'s four keys** (asserted by the V4, V5, V5.1 and V6 suites).
  Additions go through `event_contract` or new accessors.
- **The `player_identity/1` document** of every existing mode (fields are additive only, per
  mode).
- **Pinned stroke files** (layer test_30), the annotation contract (`annotation.py`,
  `common.py`), `unified_pipeline.yaml`, `contact_stroke_service.py`, `shot_event_service.py`,
  the frozen stroke model / manifest / dataset, the 31-frame contract and the 104-feature
  schema.
- **Test modules that must keep passing unmodified**: `test_player_identity_layer.py` (31),
  `_hardening.py` (24), `_v4.py` (29), `_v5.py` (24), `_v5_1.py` (24), `_v6.py` (25),
  `_production.py`, `test_annotation_app_reliability.py` (9), `test_identity.py`,
  `test_cross_shot_identity.py`, `test_player_identity_appearance.py`,
  `test_appearance_identity.py`.

## 11. What the new work will change (plan)

**Added**

- `src/identity/persistent_identity_manager.py`: the brief's API.
  - It is a facade over the existing, tested stages (segments, evidence, global assignment,
    states, purity), not a second scorer.
  - It adds user-confirmation **anchors** inside the cross-cut resolver (a confirmed segment is
    committed before its batch is assigned and anchors V5.1's existing propagation).
  - It also adds decomposable `identity_score`, HIGH / MEDIUM / LOW / UNCERTAIN categories,
    per-decision provenance, a review queue with representative frames, and the overlay
    fields.
- `src/identity/identity_confirmations.py`: append-only confirmation store and the cross-video
  registry (`video_identity_id`; `persistent_user_player_id` only on explicit confirmation).
- `src/identity/reid_provider.py`: the pluggable ReID interface (OFF, registry-governed).
- The identity-review view in the coach dashboard, tests, a benchmark harness (arms A–H), and
  readiness and reports.

**Changed (additively)**

- `player_identity.py`: the new mode, its config section and checks; a dispatch in `finalize()`.
- `config/player_identity.yaml`: the new section, default mode `legacy`.
- `config_validation.py`, `components/player_identity.py`, `scripts/analyse_video.py`,
  `scripts/resolve_player_identity.py`: the mode is accepted.
- The overlay: confidence category, source, reason.

**Untouched**: the detector, ByteTrack, Kalman / recovery, the in-pipeline
`StableIdentityManager`, pose, racket, shuttle, contact, stroke, rally, the AI Coach, the
annotation contract, and the frozen stroke artefacts.
