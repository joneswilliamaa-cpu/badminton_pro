# Hybrid identity: multi-cue evidence design

**For:** engineers and reviewers of the identity layer.

**What it is:** jersey-number, printed-name and shoe evidence added to the existing hybrid identity layer. Its fusion and diagnostics:

- reuse the V6 provider, registry and keyframe machinery;
- reuse the hybrid crossing events, questions and readiness gates.

**What it is not:** a second identity system. Nothing here assigns a persistent player id on its own.

**State:** implemented and tested on synthetic data; evaluated on development clips against model-made labels (`HYBRID_IDENTITY_MULTI_CUE_EVALUATION.md`). **Off in production.**

## 1. Where it sits

```
frame records (pose keypoints, boxes) --> PlayerIdentityManager (tracks, Obs: torso, legs, facing)
                                              |
            base resolution (legacy / persistent) --> hybrid resolver (policy v4)
                                              |            |  crossing events (X<a>-<b>@f0-f1)
video --> cues/extract.py (one keyframe pass) |            |  identity segments, questions
          V6 provider + V6 shirt crop         |            v
          shoes.describe                       +--> cues/fusion.py  (per piece / event / cut / identity)
                                                        |
                                    resolver._resolutions  (a cue proposal changes an UNDECIDED
                                    crossing only when allowed; a user verdict always wins)
                                                        |
                                    hybrid["multi_cue"]: events, cut links, identity checks,
                                    one diagnostic record per decision -> dashboard page
```

**The hierarchy is unchanged:** `track_id → track_segment_id → identity_segment_id → player_id`.

**Untouched:**

- the four-key `event_identity` contract;
- legacy, V5.1, V6 and V6-P;
- `config/hybrid_identity.yaml`;
- the production configuration.

## 2. Components (`src/identity/hybrid/cues/`)

| module | does | never |
|---|---|---|
| `roster.py` | match roster: stable `roster_player_id`, team, display and printed name, jersey number (missing or duplicated allowed), optional visual reference, `source`, `verification_status` (VERIFIED needs `verified_by` and `verified_at`), `version` = sha256 of the content, append-only `history` via `amend()` | fills in a value that was not read; treats "one player left" as an answer |
| `text.py` | jersey-number and printed-name evidence; reads keep the raw text, provider, crop sha256 and coordinates, quality and preprocessing hash | counts adjacent frames as confirmations; uses a crop overlapped by another player or inside a crossing |
| `shoes.py` | left/right shoe regions at the ankle keypoints; frame grey-world white balance; court-floor pixels removed; 8×8 Lab chroma distribution, 3 dominant colours, median lightness; quality reasons | fabricates a colour for an unusable region; decides anything alone |
| `extract.py` | the keyframe pass: V6 selection (real, ≥ 150 px, ≤ 10 % occluded); text reads per track segment capped and spread over time, BACK-facing first; one provider call per crop, split into number and name; shoes every 10th frame; time budget | stores a raw crop; sends footage off the machine; raises into identity |
| `fusion.py` | per-piece evidence, crossing proposals, cut-link proposals, possible-false-merge checks, `may_apply` | sums scores; lets a missing cue vote; lets shoes decide |
| `diagnostics.py` | one structured record per identity decision | logs read text to telemetry |

## 3. Rules

**Views.** A view is a window of `view_gap_frames` (30) from its first read. One view casts one vote: its majority value, or nothing if it is split. Reads every 25 frames over a minute are many views, not one chained view.

**Text consensus** (each of number and name):

- **Excluded and counted:** reads inside `crossing_guard_frames` (15) of a crossing on the track; reads with another person's box over `max_overlap` (0.10) of the crop; names not facing BACK; numbers outside `valid_range` (0–99).
- **MEASURED:** the best value has ≥ `min_views` (2) views and ≥ `min_agreement` (0.66) of the decided views.
- **CONFLICT:** a second value also has ≥ `min_views`.
- **Otherwise:** AMBIGUOUS / NOT_DETECTED / NOT_VISIBLE / LOW_QUALITY / UNAVAILABLE, never a guess.

**Roster check** of a measured value: VERIFIED_UNIQUE, UNVERIFIED_UNIQUE, MULTIPLE (duplicate numbers), NOT_IN_ROSTER or NO_ROSTER.

**Text identity of a piece.** Number and name come from the same crops and the same call, so they are one cue:

- if they name the same roster player, that is consistency ("NUMBER_AND_NAME_AGREE"), not a second confirmation;
- if they name different roster players, the piece's text is CONFLICT.

**Pieces.** A track segment is cut at the crossing events on its track. A crossing's "before" evidence is the piece that ends at it; its "after" evidence is the piece that starts after it.

**Crossing proposal.** For players A and B, b = before and a = after:

| condition | result |
|---|---|
| any side lacks a measured text identity | NO_DECISION `TEXT_NOT_ON_ALL_SIDES` |
| any side's text is CONFLICT | NO_DECISION `CONFLICTING_TEXT_ON_A_SIDE` |
| A_b = B_b (teammates share the text: country, club) | NO_DECISION `NON_IDENTIFYING_TEXT` |
| A_b = A_a and B_b = B_a | proposal CONTINUE |
| A_b = B_a and B_b = A_a | proposal SWAP |
| anything else | NO_DECISION `TEXT_INCONSISTENT` |
| shoes on all four sides, teammates' shoes differ (intersection < 0.85), shoe statistic against the proposal by more than 0.25 | CONTRADICTED `SHOES_CONTRADICT_TEXT` |
| a side not VERIFIED_UNIQUE in the roster while `require_roster` | SUPPORTED_NOT_ROSTER_VERIFIED |

**Application.** A decidable proposal changes a crossing's outcome only when all of these hold:

1. `fusion.apply_to_crossings` is on;
2. there is a pinned calibration on human-labelled data, or the run is a benchmark run;
3. the model left the event undecided;
4. no user verdict exists, because user verdicts are applied after it and always win.

**Camera cuts.** Pieces ending before a cut and starting after it with the same distinct text produce a `LINK_PROPOSED_NOT_APPLIED`. Carrying an identity across a cut needs more than a cue match.

**Existing identities.** A player id whose pieces carry two different distinct texts produces `POSSIBLE_FALSE_MERGE`. It is reported and warrants a question.

**Not done, deliberately:**

- no score addition across cues;
- no elimination ("the last roster player");
- no cross-video matching from kit;
- no automatic use of a generic appearance embedding (`reid_benchmark` stays outside `PRODUCTION_CHANNELS`).

## 4. Configuration (`persistent_identity.multi_cue`)

Defaults are in `src/identity/hybrid/config.py` (`DEFAULTS["multi_cue"]`). Every flag is off, and `config/hybrid_identity.yaml` does not set the section.

| key | default | validation |
|---|---|---|
| `enabled` | false | bool |
| `roster_dir` | `config/rosters` | — |
| `text_provider` | `none` | a registry name or none; loaded by `V6E.make_jersey(name, purpose)`: identity purpose only if `approval.status: APPROVED`; must be local and healthy (blob digest = registry) |
| `text_region` | `box_upper` (byte-identical to V6) | `box_upper` or `pose_torso` (rectified by the hip-line angle) |
| `keyframes` | stride 10, min height 150 px, max occlusion 0.10, min sharpness 60, JPEG 92 | — |
| `jersey_number` | enabled false, min_views 2, min_agreement 0.66, view_gap 30, valid_range [0, 99], allow_unrostered false | min_views ≥ 2; agreement in (0.5, 1] |
| `player_name` | enabled false, require_back true, min_views 2, min_agreement 0.66, view_gap 30, cluster_similarity 0.70 | same |
| `shoes` | enabled false, min_patch 8 px, min_sharpness 20, max_overlap 0.05, floor_delta 10, min_shoe_fraction 0.3, min_views 3, view_gap 30 | min_views ≥ 2 |
| `association` | crossing_guard_frames 15, max_overlap 0.10 | — |
| `budget` | 12 reads per track segment, 600 s per video | positive |
| `fusion` | apply_to_crossings false, require_roster true, shoe margin 0.25, teammates-indistinct 0.85, cut-link window 300 frames, calibration_file / sha256 null | outside a benchmark: `require_roster` must be true, and `apply_to_crossings` needs a pinned calibration file with `meta.labels: HUMAN` and `release_eligible: true` |

Unknown keys are refused at load. Each cue is switched separately.

Benchmark runs build their section with `HC.multi_cue_config(override, "benchmark")`; a configuration file cannot choose that purpose.

## 5. Data schemas

**Roster** (`config/rosters/<match_id>.json`, written by people): `schema: hybrid_identity_roster/1`, `match_id`, `teams[]`, `players[]` (fields in §2), `history[]`.

**Cue index** (`extract.extract`):

- top level: `version`, `purpose`, `status`, `config_sha256`, `providers`, `segments`, `source_digest`, `counts`, `video` (basename and size), `timing`, `errors`;
- `reads[]`, as in `text.py`'s docstring;
- `shoes[]`: `{frame, track_id, shoe: describe()}`.

The resolver refuses an index whose `source_digest` does not match the current tracker segmentation (`STALE_INDEX`).

**Diagnostic record** (`hybrid.multi_cue.diagnostics[]`): `identity_segment_id`, `track_segment_id`, `track_id`, `frames`, `candidate_player_id`, `decision_status` (AUTOMATIC, HUMAN_CONFIRMED or UNRESOLVED), `decision_source`, `jersey_number`, `player_name`, `shoes`, `supporting_cues`, `contradicting_cues`, `evidence_frames`, `roster_version`, `calibration_status`, `resolver_version`, `config_sha256`, `reason_codes`.

**The multi-cue block** (`hybrid.multi_cue`): `status`, `purpose`, `providers`, `roster`, `applied_to_crossings`, `apply_why`, `applied[]`, `events{}`, `cut_links[]`, `identity_checks[]`, `diagnostics[]`, `timing`.

## 6. Failure behaviour

Each case is pinned by a test in `src/tests/test_hybrid_multi_cue.py`.

| case | behaviour | test |
|---|---|---|
| missing, unapproved or unknown provider | text UNAVAILABLE; shoes still measured | 10, 13 |
| provider timeout or error | that read UNAVAILABLE (`PROVIDER_ERROR`), never NOT_DETECTED | 10 |
| model version different from the registry | health check (blob digest) fails → UNAVAILABLE | V6 `health_check` |
| remote provider endpoint | refused: footage never leaves the machine | 13 |
| time budget exhausted | remaining reads UNAVAILABLE (`BUDGET`) | 10 |
| no or unreadable video | `NO_VIDEO` / `VIDEO_UNREADABLE`, no observations | 10 |
| crop outside the frame | read recorded NOT_VISIBLE (`CROP_OUTSIDE_FRAME`), no call | 10 |
| invalid crop, unusable foot | LOW_QUALITY / NOT_VISIBLE with the reason | 6 |
| missing roster or entry; duplicate numbers | NO_ROSTER / NOT_IN_ROSTER / MULTIPLE; a broken roster file raises (never silently "no roster") | 1 |
| conflicting names, or name versus number | CONFLICT, no proposal | 3, 5, 7 |
| crossing frames, overlapped crops | excluded and counted | 4 |
| camera cut | link proposed, never applied | 9 |
| stale index | ignored, `STALE_INDEX` | 11 |
| user answer changes | user verdicts apply after cue proposals and win | 11 |
| invalid flags or configuration | refused at load | 14 |
| any exception in fusion or report | `FAILED` / `REPORT_FAILED` status; the resolution itself is unaffected | `resolver._multi_cue` |

## 7. Isolation and rollback

- **Production:** `player_identity.mode: legacy`; hybrid `enabled: false`, `rollout: off`. The production hook (`shadow.after_identity`) returns at once, whatever the multi-cue section says (test 14).
- **No cues, no change:** with no cue argument the resolver's output is unchanged. With cues present but not allowed to act, the decisions are byte-identical (test 11, `decisions_sha256`). On every development clip, the production-rule arm equals tracking-only (`production_rules_change_nothing` in the evaluation).
- **Rollback:** switch the flags off. The cue index, diagnostics and V6 read cache are outputs, deletable at any time.
- **Data retention:** no raw crop is written by the new code; only hashes and coordinates are. The benchmark OCR cache keeps provider answers (text), not images. Diagnostics files hold read names, are for engineers only, and are never read back into identity.

## 8. Known limitations

- **No real roster exists.** With `require_roster`, text can never decide in production.
- **Text is sparse.** Names are on the back; nothing below about 200 px is read reliably (V6).
- **Shoe evidence** depends on reliable ankle keypoints; `video5_s0` has none.
- **Not calibrated.** No threshold here was fitted on human-labelled data.
- **The confirmation interface was reused, not extended.** The existing CONTINUITY/CROSSING questions are bound to `ref_digest` and offer "I can't tell", a change of answer and (in the trial) stopping. The review card does not yet show the jersey or shoe crops that led to a proposal.
