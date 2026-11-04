# Player identity V5.1 - architecture

**V5.1 is V5's evidence with V5.1's acceptance.**

- It scores every chain against every persistent player exactly as V5 does: the same components,
  weights, cross-team guard, gallery and joint assignment (`player_identity_v5.py`, frozen and
  unedited).
- It changes HOW a cross-cut decision is accepted, because F-V5-1 was a failure of acceptance:
  - margins borrowed from a dummy column and from a teammate;
  - a teammate removed by the cross-team guard;
  - colour channels that saturate or invert for one kit;
  - galleries that one wrong commit contaminated.

  (PLAYER_IDENTITY_V5_1_FAILURE_AUDIT.md.)

**Code.**

- `src/identity/player_identity_v5_1.py`: `CrossCutResolverV51`, a subclass of V5's
  `CrossCutResolver`.
- `player_identity.mode: v5_1`; `v5_1.enabled: false` runs V5 exactly (test t02).
- Inside a shot V5.1 is V4, as V5 is.

## 1. The flow (brief section 24)

```
SAME SHOT        V4 temporal resolver (unchanged)
CAMERA CUT       V5 camera-cut events (+ CAMERA_CUT_DETECTION_UNCERTAIN on weak boundaries)
                 persistent players and their galleries are kept
NEW TRACKLETS    V4 chains per scene, batched (chains born together after a cut)
CANDIDATES       every chain x every player: V5 component scores (MEASURED / MISSING /
                 UNAVAILABLE), infeasibility (guard, occupancy, gap, no appearance)
CURRENT ID       tracker continuity: the player the same raw track carried before the cut
ASSIGNMENT       joint (Hungarian) per batch; a switch away from the current id pays switch_cost
ACCEPTANCE       V5: score >= 0.65 and joint margin >= 0.13, then the V5.1 checks:
  B inertia        switching from the current id needs own margin >= switch_margin
                   -> else IDENTITY_SWITCH_REJECTED (canonical IDENTITY_CONFLICT)
  D confirmation   the chain's own scores must not rank another free player first
                   -> else ASSIGNMENT_AGAINST_OWN_EVIDENCE
                   most 30-frame windows (appearance-type, vs every other player) must favour it
                   -> else TEMPORAL_CONFIRMATION_FAILED
  E same kit       vs every competing teammate: own appearance-type margin >= the limit
                   (anchor), or the other teammate of an anchor of the same batch (exclusion)
                   -> else SAME_KIT_CONFLICT_UNRESOLVED (IDENTITY_UNCERTAIN)
GALLERY          only founders and own-evidence confirmations, never the first frames after a
                 cut, never a chain closer to a teammate, never an exclusion
RECOVERY         after the last scene, the open chains once more under the same rules (no
                 exclusion; the tracker id, or else the first-pass provisional player, is the
                 identity a switch is measured against)
```

## 2. Mechanisms

| arm | mechanism | parameter | value | source |
|---|---|---|---|---|
| B | identity inertia: tracker continuity across a cut is the current identity; a switch needs own margin | `identity_inertia.switch_margin` | 0.0641 | dev rule: largest wrong-switch margin 0.0141 + 0.05 |
| B | continuity horizon | `identity_inertia.max_gap_frames` | 450 (15 s) | declared |
| C | switch cost in the joint assignment | `identity_inertia.switch_cost` | 0.05 | dev rule: grid value with fewest wrong links |
| D | own-preference check | - | - | rule (no parameter) |
| D | window confirmation | `temporal_confirmation.window_frames / min_window_frames / min_windows / min_support` | 30 / 10 / 2 / 0.75 | declared (window = V5's recovery window) |
| E | kit relation | `same_kit.kit_similarity` | 0.80 | inherited: the cross-team guard |
| E | teammate margin on own appearance-type evidence | `same_kit.appearance_dominance_limit` | 0.3546 | dev rule: largest decisive margin of a wrong link 0.3046 + 0.05, iterated |
| E | exclusion | `same_kit.exclusion` | on | rule: same post-cut batch, simultaneous, anchor decisive |
| E | guard-removed teammate competes | `same_kit.guard_competitor` | on | rule |
| E | gallery protection | `gallery.no_update_from_exclusion / post_cut_update_delay` | on / 15 frames | declared (= confirmation_frames) |
| E | unmatched policy | `assignment.unmatched_policy` | PENDING_IF_RESEMBLES_KNOWN | rule (floor = encoder similarity_low 0.60) |
| F | adaptive body crops | `body_crops.adaptive_selection, min_visibility` | off / 0.80 | declared |
| G | person-ReID | `reid.enabled` | off: no approved model | refused by config validation while none is approved |

**Assignment vs switching (brief section 7).** A new post-cut chain WITHOUT a current identity is
accepted with V5's bars. A chain WITH one (the tracker carried it across) must beat that identity
by `switch_margin`, and pays `switch_cost` inside the assignment. Retention is never lowered
below V5's bar: the tracker is only 55% right for teammates on the compilation clip.

**ReID is evidence, not ground truth (brief section 11).**

- ReID would be one appearance-type component, inside the same teammate margin and window
  checks.
- No model is approved, so the component is UNAVAILABLE and `v5_1.reid.enabled: true` is refused.

## 3. States written

| V5.1 decision | tracklet canonical state | player id | gallery |
|---|---|---|---|
| CROSS_CUT_CONFIRMED (own evidence) | CONFIRMED_PLAYER after the confirmation window; RECOVERY_PENDING before | persistent | written (from frames after the post-cut delay) |
| CROSS_CUT_CONFIRMED_BY_EXCLUSION | as above, certainty following the anchor | persistent | never |
| CROSS_CUT_RECOVERED_LATER | CONFIRMED_PLAYER | persistent | never |
| SAME_KIT_CONFLICT_UNRESOLVED | IDENTITY_UNCERTAIN | none (provisional, never a participant); possible players = the teammates | never |
| IDENTITY_SWITCH_REJECTED | IDENTITY_CONFLICT | none; possible players = current + proposed | never |
| TEMPORAL_CONFIRMATION_FAILED, ASSIGNMENT_AGAINST_OWN_EVIDENCE | IDENTITY_UNCERTAIN | none | never |
| RECOVERY_PENDING_POSSIBLE_KNOWN_PLAYER | RECOVERY_PENDING | none (no new player) | never |

Each chain record (`doc["v5"]["batches"][*].chains[*].v51`) keeps:

- the current identity and its source;
- the switch check;
- the windows;
- the teammate margins;
- the resolution (OWN_EVIDENCE / EXCLUSION / UNRESOLVED);
- the anchor chain;
- the per-region body-part availability (upper body, lower body, shoes, pose, ReID: MEASURED or
  UNAVAILABLE, with the ReID reason).

## 4. Adaptive body crops (arm F, brief sections 19-20)

**`best_visible_body_crop()`** (`player_identity_io.py`) scores each region of a partly occluded
box:

| check | rule |
|---|---|
| upper body | the shirt rectangle |
| lower body | shorts, shins, shoes |
| visibility | share not covered by another box: a union, on a 24x24 grid |
| resolution | minimum patch px |
| blur | Laplacian variance |
| box quality | box height for the lower body |

- It embeds only the regions that pass, with the same encoder as V5's crops.
- A region that fails is UNAVAILABLE: missing evidence, not evidence against.

**Where the crops go.**

- They are stored on `obs.partial` only. Observations are shared between forks, so writing V5's
  `app` / `low` would leak into the legacy / V4 / V5 forks of a load (test t17).
- `add_appearance` computes them in the same decode pass only for a `v5_1` resolution with
  `adaptive_selection`.
- The benchmark adds them with a separate pass.

## 5. Cross-cut identity flow is unchanged for other modes

- `player_identity.py` gained the mode, the configuration section, the hook and the partial-crop
  slot.
- `player_identity_io.py` gained `best_visible_body_crop` and an opt-in partial pass.
- Legacy, V3, V4 and V5 reproduce every stored benchmark resolution exactly: 23 of 23 clip x mode
  comparisons (`v5_1_reproduction.json`). The V3 compilation comparison is not comparable: a
  different perception run.

## 6. Annotation app reliability (brief section 27)

`src/external_validation/annotation_safety.py`, the app and
`scripts/run_annotation_app_supervised.py`:

- **Decoder.** One decoder per video behind a lock (the crash was concurrent seeks on one shared
  FFmpeg context), FFmpeg frame-threading off, a re-open on a failed read, and nearest-safe-frame
  recovery, shown as such.
- **Labels.**
  - A write-ahead journal (BEGIN fsynced before `annotation.record`, COMMIT after an fsync of the
    store).
  - On start, an uncommitted save is RECOVERED if the store has it, else shown to the reviewer to
    re-submit. Nothing is written on their behalf.
- **Store.** A tolerant reader (a crash mid-line no longer hides every label) and an explicit,
  backed-up repair.
- **Resume.** Position and the unsaved form are checkpointed atomically on every change and
  restored on start.
- **Process.** A supervisor restarts the app after a crash, logs every exit with the log tail,
  and stops on a crash loop.
- **Contract unchanged.** Labels are written only by `annotation.record` / `withdraw`. The app is
  still one blind page.
