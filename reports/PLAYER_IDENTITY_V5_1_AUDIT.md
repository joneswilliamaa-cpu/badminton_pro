# Player identity V5.1 - audit

The F-V5-1 mechanism is in PLAYER_IDENTITY_V5_1_FAILURE_AUDIT.md. This document audits the code
and data V5.1 must be built on, and what must stay untouched.

## 1. Current state

| item | state |
|---|---|
| production mode | `legacy` (v1), `config/player_identity.yaml: mode: legacy` |
| V4 | `candidate`, frozen (V4_PREREGISTRATION.json), NOT_READY |
| V5 | `v5`, frozen (V5_PREREGISTRATION.json, 2026-10-06 19:46), NOT_READY (V5_READINESS.json: PASS 9, FAIL 1, BLOCKED 5, NOT_EVALUATED 11) |
| production guard | `config_validation.player_identity_production_allowed` reads PRODUCTION_READINESS.json (now V5's) and refuses `mode: production` |
| reviewer registry | 1 active reviewer, 0 with `player_identity_annotation` |
| human identity ground truth | none (FROZEN_HUMAN_VERIFIED_V2.json absent) |
| approved person-ReID model | none (`config/reid_models.json` lists 0) |
| final held-out test | `v4_test_compilation_900`: perception only; the identity layer has never run on it |

## 2. Where V5 makes the decisions F-V5-1 comes from

All in `src/identity/player_identity_v5.py` (816 lines, frozen sha 490f36a4a4b2):

| decision | code | F-V5-1 root cause |
|---|---|---|
| infeasibility (cross-team guard 0.80, occupancy, gap, no appearance) | `CrossCutResolver._score` early returns | RC2 |
| component score (8 components, weighted mean of MEASURED ones) | `_score` | RC3 (pose and history break teammate ties) |
| joint assignment with a 0.35 "new player" column per chain | `assign_scene` | RC1 |
| joint margin = best total - best total without the pair | `assign_scene` | RC1 |
| confirmation (score >= 0.65 and joint margin >= 0.13) | `run` | RC1, RC3 |
| gallery write (confidence >= 0.70; shirt-only contamination check) | `_commit` | RC4 |
| temporal recovery (same Hungarian, final galleries) | `run` | RC5 |
| per-window confirmation frame | `_confirm_frame` (windows doubling; decides only *when*, not *whether*) | - |
| tracker continuity across a cut | **not used**: chains are re-keyed per scene in `chains()` | RC6 |

## 3. Integration points for V5.1

| need | where | change |
|---|---|---|
| new mode `v5_1` | `player_identity.py` `MODES`, `version`, `_v4_logic`, finalize hook, stats, document, `_map_entry` | add `MODE_V51 = "v5_1"`, `version == "v5_1"`; within a shot V5.1 is V4 (as V5 is); the finalize hook calls `player_identity_v5_1.resolve_cross_cut` |
| configuration | `player_identity.py` DEFAULTS, `config/player_identity.yaml`, `config_validation.py` | a `v5_1:` section, two levels, validated key by key like `v5` |
| the resolver | **new** `src/identity/player_identity_v5_1.py` | subclass of the frozen `CrossCutResolver`. `player_identity_v5.py` itself is not edited, so V5 stays byte-identical |
| crop availability / adaptive crops | `player_identity_io.py` (`embed_video`, a new `best_visible_body_crop`) and `PlayerIdentityManager.appearance_requests` | partial-visibility crops are stored in **separate** observation fields. Observations are shared between forks (`fork()`), so writing `o.app` / `o.low` would leak into the legacy / V4 / V5 forks of the same load |
| CLI | `scripts/analyse_video.py`, `scripts/resolve_player_identity.py` (`--identity-mode`), `src/components/player_identity.py` (`IDENTITY_MODE_CHOICES`) | add `v5_1` |
| downstream | `src/components/player_identity.py` (`identity_certainty`), coach context | unchanged contract: V5.1 writes the same per-tracklet fields V5 writes (`cross_cut`, intervals, canonical states), plus IDENTITY_CONFLICT where V5 had none |

**Frozen-registration consequences.**

- V3, V4 and V5 registrations pin `player_identity.py`, `player_identity_io.py`,
  `config/player_identity.yaml`, `config_validation.py` (V4/V5) and
  `src/components/player_identity.py`.
- Each change needs a documented amendment with old and new sha256 and a reason, plus the proof
  that the earlier modes still reproduce exactly (as done for V5).
- `player_identity_v5.py`, `person_reid.py`, the V5 benchmark and the V5 selection records are
  not touched.

## 4. Data available for V5.1 development (the final test excluded)

| clip | role for V5.1 | labels | why |
|---|---|---|---|
| upload_85833c4c32 | DEVELOPMENT | v1.1, model-made | the original development clip (two matches, same-kit teams) |
| heldout_compilation_560 (full) | DEVELOPMENT | model-made, first 4,613 frames | **the only labelled clip where F-V5-1 occurs.** It was V3's held-out validation clip and was consumed by V3, V4 and V5. It is now used to develop V5.1, and **no V5.1 number on it is held-out evidence** |
| heldout_ashith_1000 | VALIDATION | model-made | consumed by V5 once. Same-kit YELLOW team; V5 re-identified 6/6 there. Not used to fit any V5.1 parameter |
| video5_s0, upload_acde4ff912, upload_0e46ae10d1 | REGRESSION | model-made | singles, clean doubles, Tokyo singles |
| v4_dev_compilation_120, v4_val_ashith_140 | label-free diagnostics | none | unconfirmed share (the brief's 85-93% figure) |
| v4_test_compilation_900 | FINAL TEST | none (packets prepared) | **untouched** |

**The labels are model-made.** One contested range was checked against the label protocol's own
cues (failure audit 2.2) and held.

## 5. What the data says the fix can and cannot achieve

From PLAYER_IDENTITY_V5_1_FAILURE_AUDIT.md section 3:

- No measured signal separates same-kit teammates across a cut on the compilation clip:
  - tracker continuity 55%;
  - nearest court position 51%;
  - the colour channels' teammate margin is reliable only above about 0.17.
- So V5.1 can remove the wrong same-kit links. It cannot make most same-kit links *confirmed*
  without a new discriminating signal: a learned person-ReID, jersey-name OCR, or a reliable
  knee-support / shoe cue.
- Expected: same-kit cross-cut decisions on that clip mostly become IDENTITY_UNCERTAIN.

## 6. Annotation app (brief section 27)

`streamlit_app/external_validation_annotation_app.py` (157 lines) and
`src/external_validation/annotation.py`:

| finding | effect |
|---|---|
| `@st.cache_resource def capture(path): return cv2.VideoCapture(path)` - ONE decoder object per video, shared by every session and script thread; `read()` does `set(POS_FRAMES)` + `read()` on it, 7 times per rerun | concurrent seeks / decodes on one FFmpeg context: the `fctx->async_lock` assertion in `libavcodec/pthread_frame.c` that aborted the process on 2026-10-06. A C-level abort cannot be caught in Python |
| no decoder error handling: a failed read returns None and the frame is silently not shown | no recovery to a readable frame |
| `annotation.record` appends one JSON line with a plain `open(..., "a")`, no flush / fsync | durable against a Python crash after `close`; not against a crash mid-write |
| `common.jl` parses every line strictly | one truncated trailing line (crash mid-write) makes the whole store unreadable: the app would fail to start and the labels would look lost although they are on disk |
| form values live only in the browser until Save; position (video, frame) only in session state | a crash loses the unsaved form and the reviewer's place |
| isolation: `st.navigation([one page], position="hidden")` | in place; only the main page is served after one load (memory: open http://127.0.0.1:8533/ first after a restart) |

**Contract boundary.**

- The annotation record schema, `annotation.record` / `withdraw` / `ground_truth` signatures, the
  LOCK flag and the reviewer-scope rule are contracts and stay unchanged.
- Hardening goes into the app layer and a new durability module:
  - decoder locking and recovery;
  - draft autosave;
  - position checkpoint and resume;
  - a write-ahead transaction journal around `record`;
  - a tolerant store reader with an explicit, backed-up repair;
  - a supervisor that restarts the app.

## 7. Files that must not change (brief section 32)

Hash-pinned, all checked by existing tests:

- `config/unified_pipeline.yaml`
- `contact_stroke_service.py`
- `shot_event_service.py`
- the frozen stroke model and manifest
- the frozen stroke dataset
- `models/frozen_external_validation/` and the external-validation artefacts
- the annotation service contracts
- the 31-frame contract and the 104-feature schema

None is on V5.1's path.
