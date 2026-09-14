# MULTI-FRAME SHUTTLE–RACKET CONTACT CANDIDATE DETECTION — ARCHITECTURE

**Status:** design + interface audit (STEP 1). Written **before** any production file was
modified.
**Component:** `MULTI_FRAME_CONTACT_CANDIDATE_DETECTION`
**Ships:** `enabled: false`, `mode: experimental`, `action: observe`, every calibrated
parameter `null`.

---

## 0. What this layer claims, and what it must never claim

It answers exactly one question, per **event frame**, and it answers it from a temporal
window rather than a single frame:

> At this timestamp, does the observed multi-frame evidence form a **contact candidate**?

It does **not** claim:

- that a hit occurred,
- that a named player hit the shuttle,
- that the strings touched the shuttle,
- a stroke, a rally boundary, or a score.

The word "candidate" is load-bearing. There is **no contact/hit ground truth anywhere in
this repository** (audited in §7), so no precision, recall, F1 or AP can be produced for
the classification question. Anything this layer publishes is *evidence with named
limitations*, and the schema actively refuses fields that would imply otherwise
(`hit`, `contact`, `probability`, `confidence`, `is_contact` are all rejected by
`validate()`).

### The design principle, stated as a prohibition

Single-frame `distance(shuttle, racket) < threshold ⇒ HIT` is **explicitly not
implemented**. It is not merely insufficient, it is actively wrong on this footage: the
shuttle-validity work measured that **169 of 2,384 shuttle detections (7.1%)** have their
centre inside a racket box and **135 (5.7%)** are almost wholly inside one, and that a
racket-head false positive produces containment `1.0` and gap `0.0` — *the identical
geometry a genuine contact produces*. Proximity is therefore a **necessary trigger and
never a sufficient verdict**, and the policy in §5 is structured so that proximity alone
can only ever open the question.

---

## 1. Interface audit — what already exists

### 1.1 Integration point

`src/unified_pipeline.py :: UnifiedPerceptionPipeline._process_one` is the single
per-frame assembly point. The existing stage order inside it is:

```
1  shot boundary            tracker.feed_shot_boundary
2  tracker update           tracker.update                 (STATEFUL, one frame at a time)
3  player filter
4  continuity capture
5  assemble
     court record
     court positions
     pose            _pose_for
     identity        _identity_for
     racket recs     S.make_object per racket detection
     racket assoc    _association_for                      DISABLED
     player records
     shuttle         _shuttle_record  (temporal filter)     FILTER DISABLED
     validity gate   _shuttle_validity_for                  DISABLED
     make_frame_record
     shuttle assoc   _shuttle_association_for               DISABLED
     S.validate(rec)
```

**Contact detection is inserted as a new final stage, after `_shuttle_association_for`
and before `S.validate(rec)`.** That position is chosen for three reasons:

1. It must consume the **post-validity-gate** shuttle, i.e. exactly the detection the
   association layers are allowed to see. Reading the pre-gate candidate would let the
   contact layer act on a detection another layer had already judged a confounder.
2. It may *optionally* read `system.player_racket_shuttle_association` and
   `players[].racket_association` when those layers are on — as **provenance-marked
   optional evidence only** (§4.4). Running after them is what makes that possible without
   creating a dependency.
3. Nothing downstream of it exists, so it cannot feed back into any measured component.
   This is a structural guarantee, not a convention: no existing component takes a
   contact record as input, and a test asserts the call-site ordering by reading the
   source of `_process_one`.

### 1.2 Frame record schema (`src/schemas/perception_schema.py`, `SCHEMA_VERSION = "1.0"`)

Top-level keys, **frozen by existing tests and every existing consumer**:

```
schema_version  video_id  frame_index  timestamp_seconds  court  players
rackets  shuttle  shot  system  diagnostics
```

Because that key set is frozen, the contact record goes under **`system`**, which is
already the home of `shuttle_temporal`, `shuttle_validity` and
`player_racket_shuttle_association` for precisely this reason.

### 1.3 Input representations, verified by reading the code and one real record

| Input | Shape | Coordinate space |
|---|---|---|
| `shuttle` | `{bbox: [x1,y1,x2,y2], confidence, provenance: "DETECTOR", temporal_status, temporal_support, temporal_reason}` or `null` | **source video pixels** |
| `rackets` | list of `{bbox: [x1,y1,x2,y2], confidence}` | **source video pixels** |
| `players[]` | `{local_track_id, global_player_id: null, bbox, confidence, provenance, confirmed, court_position, foot_image_xy, …}` | `bbox`/`foot_image_xy` **source video pixels**; `court_position` **court metres** |
| `players[].pose.keypoints` | 17 × `{x, y, confidence}` | **source video pixels** |
| `court.homography_image_to_court` | 3×3, `null` unless the court validated **this** frame | image → court metres |
| `frame_index` | source video frame number (`start_sec*fps + offset`), **not** a counter | — |
| `timestamp_seconds` | `frame_index / fps` | — |
| `diagnostics.shuttle_status` | `ok` / `failed` / `skipped` / `invalid` | — |

**Coordinate-space conclusion.** Every geometric input this layer needs — shuttle box,
racket boxes, player boxes, pose keypoints — is already in **one** space: source video
pixels. `court_position` is the only exception and this layer **does not use it**. So
**no conversion is required, and none is implemented.**

Two things follow, and they are different claims:

- *No conversion bug is possible inside this layer*, because there is no conversion. That is
  structural.
- *A conversion bug UPSTREAM* — a tiling or scaling error producing plausible boxes in the
  wrong place — would still reach it. `assert_image_space(box, frame_wh)` is provided as the
  boundary check for that class of error and is exercised by
  `test_the_layer_asserts_its_boxes_are_in_source_pixels`. It is **not** called per frame in
  production: a real detection legitimately extends slightly outside the frame, and turning an
  unusual-but-valid box into a component failure would cost a diagnostic for no gain. It is a
  helper for tests and tooling, and that is the whole of its role.

Resolution independence *is* checked in the terms the policy actually reads, by
`test_normalised_quantities_are_resolution_free`: the same physical configuration at 1280×720
and 1920×1080 must yield the same direction change, the same symmetric speed change, and the
same frame-diagonal-normalised speed.

Because pixels are resolution-dependent (this corpus spans 720×1280 portrait, 1280×720
and 1920×1080), **every published magnitude is accompanied by a scale-free
normalisation**: distances by the racket box diagonal *and* by the frame diagonal, angles
in degrees (already scale-free), speeds by frame diagonal per frame. The **policy reads
only the scale-free forms.** A policy reading raw pixels would mean a different thing on
each clip.

### 1.4 Reusable temporal utilities — what exists and what is missing

| Existing | Verdict |
|---|---|
| `ShuttleTemporalFilter` (`shuttle_temporal_filter.py`) | Bounded `deque` of accepted observations. **Not reusable**: it stores only observations it *accepted for emission*, it stores no racket geometry, and it is a *causal* filter with no forward window. Also production-disabled. |
| `ShuttleValidityGate._history` (`shuttle_validity.py`) | Bounded `deque` of `{frame_index, shuttle_bbox, racket_bboxes}`. **Closest existing thing**, and the right shape — but backward-only, capacity 4, and per-frame verdict semantics. |
| `shuttle_validity` pure geometry helpers: `valid_box`, `centre`, `diag`, `iou`, `containment`, `gap_to_box`, `match_racket` | **REUSED BY IMPORT, not copied.** Copying them would let the two layers drift into measuring containment differently, and the racket-head confounder guard in §4.2 is only meaningful if it measures containment exactly as the layer that characterised the confounder does. |
| `player_tracking` Kalman machinery | **Not used.** This layer never predicts, never interpolates and never smooths a shuttle position. |

**Missing, and therefore built here:** a bounded buffer that (a) keeps **both** shuttle
and racket geometry per frame, (b) spans a window *centred* on an event frame rather than
ending at it, and (c) distinguishes the reasons a shuttle observation is absent.

---

## 2. Output schema (additive)

`system.contact_candidate`, present **only when the layer is enabled**. `SCHEMA_VERSION`
stays `"1.0"`: no existing key changes meaning, none is removed, and with the layer
disabled the key is **absent entirely**, so a disabled run is field-for-field a run made
before this layer existed.

```
system.contact_candidate:
  enabled                bool
  mode                   experimental | production
  action                 observe                       (the only implemented action)
  policy_version         "contact_detection/1"
  status                 NONE | CANDIDATE | HIGH_EVIDENCE | AMBIGUOUS | REJECTED
  event_id               deterministic string, or null
  event_key              "<video_id>|<event_frame_index>", or null   (audit aid)
  frame_index            THE EVENT FRAME, or null
  timestamp_s            the event frame's timestamp, or null
  emitted_on_frame_index the frame whose record carries this, or null
  latency_frames         emitted_on_frame_index - frame_index, or null
  member_frames          [int]   neighbouring candidate frames grouped into this event
  member_status_counts   {status: count}
  shuttle_track_window:
    frames: [ {frame_index, offset, state, bbox|null, confidence|null,
               racket_count, used_for_trajectory} ]
    pre_observations, post_observations           int
    max_gap_pre_frames, max_gap_post_frames       int|null
  candidate_racket:
    detection_index      index into the EVENT FRAME's rackets array, or null
    index_scope_frame    the frame that index belongs to, or null
    bbox                 [x1,y1,x2,y2] or null
  candidate_player:
    track_id             local_track_id, or null
    provenance           detected | recovered, or null   (PREDICTED is never named)
    evidence_source      DISABLED | EXPERIMENTAL_ASSOCIATION | null
  evidence:
    proximity            [0,1] or null
    trajectory_change    [0,1] or null
    direction_change     [0,1] or null
    speed_change         [0,1] or null
    temporal_support     [0,1] or null
    pose_support         ALWAYS null  (see §4.5)
    association_support  [0,1] or null
  evidence_raw:          the measured, unsquashed quantities, all nullable
    direction_change_deg, speed_pre_norm, speed_post_norm, speed_change_ratio,
    gap_px, gap_over_racket_diag, gap_over_frame_diag, containment,
    relative_motion_over_window_norm
  evidence_provenance:   {term: PRESENT | ABSENT_NOT_MEASURABLE | NOT_PERMITTED | LAYER_DISABLED}
  score                  [0,1] or null      NOT a probability, NOT calibrated
  reasons                [reason_code]
```

### 2.1 The rules the schema enforces rather than trusts

1. **No fabricated values, no NaN, no Infinity.** `validate()` walks the record and
   rejects any non-finite number; `assert_no_nan` is additionally run by the writer.
2. **Missing evidence is `null`, never `0`.** Every key in `evidence` is *present and
   null* when unmeasurable. "We could not measure the direction change" and "the direction
   change was zero" are opposite facts about a contact, and collapsing them would destroy
   the only signal this layer has. `evidence_provenance` names *why* each null is null.
3. **`event_id` is deterministic**: `"ct_" + sha1(f"{video_id}|{event_frame_index}")[:16]`.
   Same video, same event frame ⇒ same id, across runs, machines and chunk boundaries.
   A test asserts it.
4. **No stale evidence.** Every observation in `shuttle_track_window.frames` carries its
   own `frame_index`, and the buffer resets on a shot boundary, on a non-monotonic frame
   index or timestamp, and between videos. A window may never span a cut.
5. **A candidate never references a future frame before it exists.** Enforced structurally
   by the emission model in §3.2: an event frame is only evaluated once every frame in its
   window has been *observed*. There is no code path that reads ahead.
6. **The event frame stays correct under delayed confirmation.** `frame_index` is the
   event; `emitted_on_frame_index` is where the record physically landed; `latency_frames`
   is the difference and is bounded (§3.3).
7. **`candidate_racket.detection_index` is scoped.** Because the record is emitted on a
   *later* frame than the event, an unscoped within-frame index would resolve against the
   wrong frame's `rackets` array. The record therefore publishes `index_scope_frame`
   alongside it *and* the `bbox` itself, and `validate()` explicitly does **not**
   range-check the index against the emitting frame.
8. **A PREDICTED player is never named.** A Kalman prediction is not an observation;
   `validate()` rejects a `candidate_player.provenance` of `predicted`.
9. **No calibration language.** `hit`, `contact`, `is_contact`, `probability`,
   `confidence`, `contact_probability`, `calibrated_probability` are rejected keys.
10. **`pose_support` must be null.** Not a convention — a hard schema check. See §4.5.

---

## 3. Temporal buffering lifecycle

### 3.1 Observation states — four kept distinct, plus one for a gated upstream

The buffer stores one `Observation` per processed frame. The reason a shuttle is absent is
**not** collapsed:

| State | Meaning | How it is decided |
|---|---|---|
| `DETECTED` | a real detector box, usable geometry | `shuttle` present and `valid_box(bbox)` |
| `NO_DETECTION` | the detector ran and found nothing | `shuttle is None`, `shuttle_status == ok` |
| `COMPONENT_FAILED` | absent **because the pipeline failed** | `shuttle_status == failed` |
| `INVALID` | present but unusable, or the frame itself is out of sequence | degenerate/non-finite bbox, or non-monotonic `frame_index`/`timestamp` |
| `WITHHELD_UPSTREAM` | the shuttle-validity gate suppressed it | validity record carries `suppressed_candidate` |

`COMPONENT_FAILED` and `WITHHELD_UPSTREAM` must never be read as "the shuttle was not
there". A trajectory computed across a component failure would be a fabricated
observation of absence. **Only `DETECTED` observations are ever used for trajectory or
proximity**; the other four states are recorded, counted, and treated as *gaps* — and a
gap wider than `max_gap_frames` makes the affected evidence term `null` rather than zero.

`WITHHELD_UPSTREAM` is unreachable in the shipped configuration (the validity gate is
disabled) and is implemented anyway, because it becomes reachable the moment that gate is
ever promoted and silently mapping it to `NO_DETECTION` then would be a hidden change of
meaning.

### 3.2 Emission model — how future frames are used without reading ahead

```
frame t arrives  ->  push Observation(t)
                     e := t - post_frames                     (the evaluable event frame)
                     if the window [e-pre_frames, e+post_frames] is fully OBSERVED:
                         evaluate event frame e   ->  per-frame status
                         feed that status to the deduplicating grouper
                     if the grouper's pending group has closed:
                         emit ONE event record for the group's peak frame
                     else:
                         emit status NONE
```

At the moment `e` is evaluated, every frame in its window is already in the past. Nothing
is predicted and nothing is read ahead: the *record* is delayed, the *evidence* is not.

### 3.3 Bounded latency — declared

```
typical_latency_frames = post_frames                  waiting for the forward window
                       + dedup_window_frames          waiting for the group to close
                       + 1                            the frame that proves it closed

latency_bound_frames   = typical_latency_frames
                       + (max_group_frames - 1)       the peak may be the FIRST member of a
                                                      long candidate run
```

Both are published in the run manifest (`contact_detection.typical_latency_frames`,
`contact_detection.latency_bound_frames`) and both are **independent of video length**.

At the measured operating point: **typical 10 frames**, **bound 38**. Worst observed:
**23** in the 54,000-frame soak and **11** on the frozen test — both inside the bound, which
`test_latency_is_bounded_and_declared` asserts on every emitted record rather than on the
summary.

### 3.4 Two honest consequences of delayed confirmation

1. **Tail frames cannot be evaluated.** The final `post_frames` frames of a video never
   acquire a forward window. They are counted as
   `frames_unevaluable_at_tail` rather than silently reported as `NONE`.
2. **A group still open at end-of-video has no later frame to be emitted on.** The
   JSONL is written once per frame and is never rewritten. Such events are therefore
   published in the **run manifest** as `contact_detection.flushed_events`, with a count,
   so the loss is measurable instead of invisible. They are *not* injected into the last
   frame's record, because that would attribute an event to a frame it did not occur on.

### 3.5 Memory bounds

```
buffer capacity = pre_frames + 1 + post_frames + dedup_window_frames + 1   (frames)
per frame       = frame_index, timestamp, state, one shuttle bbox, N racket bboxes,
                  optional (track_id, provenance, assoc status) per player
pending group   = at most dedup_window_frames + 1 member summaries
```

`O(window_size)` and **independent of video length**. This is asserted by a soak test, not
assumed: the identity layer once claimed bounded memory from a 630-frame run and was wrong
by **10.4 MB over 54,000 frames**, because a per-track profile was retained forever. Every
container here is a `deque(maxlen=…)` or a fixed-size dict, and the soak measures RSS
drift and container occupancy over 54,000 frames.

### 3.6 Reset semantics — no cross-video and no cross-shot contamination

The component instance is constructed **per video**, inside `run()`, for exactly the reason
`ShuttleValidityGate`, `RacketAssociator` and `StableIdentityManager` are: the racket
correspondence and the trajectory it carries are properties of **one** video's frame
timeline.

`reset()` is additionally triggered by:

| Trigger | Why |
|---|---|
| shot boundary / `shot_id` change | across a cut the camera changed; a pre-cut trajectory is a statement about different footage |
| `frame_index` ≤ last | the sequence this state describes no longer exists |
| `timestamp` ≤ last | same |
| frame gap > `reset_gap_frames` | no prior observation constrains anything that far back |
| explicit `reset()` | video change, tests |

A reset **discards the pending group without emitting it** and counts it
(`groups_dropped_on_reset`). Emitting a group whose window straddles a cut would publish an
event assembled from two different shots.

---

## 4. Evidence components

Feature extraction (`extract_window_features`) is **deliberately separate** from the
decision policy (`ContactPolicy`). Extraction is measurable on its own, every term can be
ablated, and a term that turns out not to discriminate can be removed from the policy
without touching the extractor that measured it. Both share **one** `decide_verbose`
implementation with production, so an ablation can never silently run a reimplementation
of the rule.

### 4.1 Trajectory evidence

From **`DETECTED` observations only**:

- `pre_vector` = last pre-window detection → the event detection, **divided by the frame
  delta**, so a gap is not read as slow motion.
- `post_vector` = the event detection → last post-window detection, likewise.
- `direction_change_deg` = angle between them, `[0, 180]`.
- `speed_pre_norm`, `speed_post_norm` = |vector| per frame ÷ frame diagonal.
- `speed_change_ratio` = `speed_post_norm / speed_pre_norm`, guarded against a zero
  denominator (→ `null`, never `inf`).

**A missing frame is never treated as zero motion.** If either side has fewer than two
usable detections, or an internal gap exceeds `max_gap_frames`, the corresponding term is
`null` with provenance `ABSENT_NOT_MEASURABLE`.

### 4.2 Racket proximity evidence

Across the observations in `[e - proximity_window_frames, e + proximity_window_frames]`,
against **every** racket detection:

- `gap_px` — shuttle centre to nearest point of the racket box (`gap_to_box`), minimised
  over the window.
- `gap_over_racket_diag`, `gap_over_frame_diag` — the two scale-free forms.
- `containment` — fraction of the shuttle box inside the racket box, maximised over the
  window. Used **because IoU is the wrong tool here**: the boxes differ ~10× in area
  (measured medians 161 px² vs 1,688 px²), so a shuttle can be *wholly* inside a racket at
  IoU < 0.1.

**The confounder guard.** `containment = 1.0` and `gap = 0.0` are explicitly **not**
treated as contact. The measured racket-head false positive produces exactly those values.
The layer additionally measures `relative_motion_over_window_norm` — how far the shuttle
moved **relative to the same racket**, using `match_racket` for frame-to-frame racket
correspondence (racket detections are not tracked, so there is no racket id). A detection
that stays glued to a racket across the whole window is not behaving like a shuttle, and
the policy routes that to `REJECTED / R_CONFOUNDER_GEOMETRY` rather than to a candidate.
Where the correspondence cannot be established the term is `null` and the guard **does not
fire** — an absence of evidence must not manufacture a rejection.

### 4.3 Temporal support

`pre_observations`, `post_observations`, `max_gap_pre_frames`, `max_gap_post_frames`, and a
scalar `temporal_support ∈ [0,1]`. Insufficient **post**-event support resolves to
`AMBIGUOUS`, never to `REJECTED` and never to a contact — required by the brief and
correct: at the end of a rally there is genuinely no post-event shuttle to observe.

### 4.4 Optional player / association evidence

`racket_association` and `player_racket_shuttle_association` are **DISABLED in production**
and this layer **does not depend on either and never enables either**.

- Neither is required for any status. With both off, `association_support` is `null` with
  provenance `LAYER_DISABLED` and `candidate_player.track_id` is `null`.
- If association evidence *is* present because an operator explicitly enabled those layers,
  it is recorded with `candidate_player.evidence_source = EXPERIMENTAL_ASSOCIATION`, and
  `association_support` is published — but the shipped policy gives it **zero weight** and
  it cannot change a status. Promotion of that term would require its own measurement.
- A `PREDICTED` player is never named, at any setting.

### 4.5 Pose evidence — structurally NOT PERMITTED, and this is the audit's key finding

`src/components/pose_quality.py` defines a feature vocabulary and a permanently restricted
set:

```python
F_SHUTTLE_CONTACT = "shuttle_contact_determination"
F_WRIST           = "wrist_trajectory"
ALWAYS_RESTRICTED = (F_WRIST, F_LEFT_RIGHT, F_RACKET_HAND, F_FOREHAND_BACKHAND,
                     F_SHUTTLE_CONTACT, F_OCCLUSION)
```

with the recorded reasons: wrists measure PCK@0.10 **0.736 / 0.783** with p90 error
**64–71 px**; ~**13.5%** of persons are whole-person left/right mirrored and pose
confidence does **not** flag it; `shuttle_contact` depends on wrist position at a specific
instant. `capabilities()` never returns `F_SHUTTLE_CONTACT` as reliable — **not even at
HIGH**. The gate also hard-codes `left_right_reliable: False` and the frame schema
*rejects* any other value.

**Therefore: the existing, already-shipped pose quality policy forbids exactly the pose
feature this layer would want.** So:

- `evidence.pose_support` is **always `null`**, with provenance `NOT_PERMITTED`.
- No wrist keypoint, no left/right label, no racket-hand inference and no predicted-player
  pose is read. The component does not import the pose keypoints at all.
- This is enforced by a test that imports `pose_quality.ALWAYS_RESTRICTED` and asserts
  `F_SHUTTLE_CONTACT` is in it, so if the restriction is ever lifted the test fails and the
  decision is revisited **deliberately** rather than inherited by accident.

---

## 5. Decision policy

Versioned `contact_detection/1`. Three states, and **no fallback threshold anywhere**:

| State | Meaning |
|---|---|
| `DISABLED` | nothing evaluated; the schema key is absent |
| `NOT_MEASURED` | enabled with a required parameter `null` ⇒ every frame resolves to `NONE / R_POLICY_NOT_MEASURED`, loudly |
| `CONFIGURED` | enabled and fully specified |

**Fail closed** means something specific here. This layer's `action` is `observe`: it adds
a record and removes nothing. So the failure mode to guard is not deletion but
**assertion** — a broken configuration must not be able to assert a contact. An unusable
policy therefore evaluates nothing and publishes `NONE` with the reason, and `ConfigError`
fires at **config load time** so it cannot be missed.

Ordered decision path (one rule, one place, shared with the ablation harness):

```
policy not usable                        -> NONE          R_POLICY_NOT_MEASURED
event frame has no DETECTED shuttle      -> NONE          R_NO_SHUTTLE_AT_EVENT_FRAME
no racket detection in the window        -> NONE          R_NO_RACKET_IN_WINDOW
gap_over_racket_diag > proximity_thr     -> NONE          R_NOT_NEAR_ANY_RACKET
# --- proximity satisfied: the question is now LIVE, and still undecided ---
confounder guard measurable AND fires    -> REJECTED      R_CONFOUNDER_GEOMETRY
trajectory terms unavailable             -> AMBIGUOUS     R_INSUFFICIENT_TEMPORAL_SUPPORT
direction change AND speed change AND full support
                                         -> HIGH_EVIDENCE R_DIRECTION_AND_SPEED_CHANGE
direction change OR speed change         -> CANDIDATE     R_DIRECTION_CHANGE / R_SPEED_CHANGE
otherwise                                -> NONE          R_NO_TRAJECTORY_CHANGE
```

`score` is the equally-weighted mean of the evidence terms **that were actually present**,
in `[0,1]`, with the contributing terms named in the record. It is **not** a calibrated
probability of contact and the schema forbids naming it one.

Ordering is deliberate and is a lesson already paid for: in the shuttle-validity ablation an
appearance term evaluated *before* motion short-circuited it, so an arm named after motion
never consumed motion. `decide_verbose` therefore reports `terms_reached`, distinguishing
**switched off**, **switched on but starved**, and **switched on and used**.

### 5.1 Configuration surface

```yaml
contact_detection:
  enabled: false
  mode: experimental
  policy_version: contact_detection/1
  action: observe
  temporal:
    pre_frames: null
    post_frames: null
    max_gap_frames: null
    reset_gap_frames: 30
    proximity_window_frames: 1
  trajectory:
    direction_change_threshold: null
    speed_change_threshold: null
  proximity:
    threshold: null
  dedup:
    window_frames: null
  confounder_guard:
    enabled: true
    containment_min: null
    max_relative_motion_norm: null
  association_evidence: false
  debug_visualisation: false
```

Validation refuses: `bool` as a numeric, `NaN`, `±Infinity`, negative or zero window
sizes, out-of-range values, unknown keys, unsupported `policy_version`, `mode: production`
or `enabled: true` with any required parameter `null`, and `action` values other than
`observe` (nothing else is implemented, so accepting one would be a promise the code does
not keep).

---

## 6. Failure isolation

The stage is wrapped in the pipeline's existing `_guard`. A raise inside the layer:

- degrades **this one field** to `status: NONE`, `reason: R_COMPONENT_FAILED`,
- **never skips, drops, duplicates or reorders a frame**,
- never touches `shuttle`, `rackets`, `players`, `pose`, `court`, the tracker, or any
  association record,
- records the count and the first traceback in `component_failures` in the manifest, so
  the degradation is observable rather than swallowed.

Because `action` is `observe`, the layer has no power to remove anything from the record,
which bounds the damage a bug in it can do to "a missing diagnostic".

---

## 7. Ground truth — audited, and absent

Searched the repository for hit/contact annotations (`hit_frame`, `contact_frame`,
`is_hit`, `HIT`, `CONTACT`, `stroke`, and every `outputs/**/labels/*.json`). Findings:

- **No hit or contact ground truth exists.** Every existing label set answers a different
  question: `shuttle_association/labels` label *association* correctness,
  `shuttle_validity/labels` label `REAL_SHUTTLE` / `RACKET_CONFOUNDER`,
  `identity_*` label player identity, `pose_*` label keypoints.
- Three existing documents state that hit detection is out of scope and unimplemented
  (`UNIFIED_PIPELINE_ARCHITECTURE.md`, `SYSTEM_STATUS_AUDIT.md`,
  `shuttle_association.py`), and `shuttle_association.py` says in terms that contact
  detection "is a separate component that does not exist yet, and nothing here should be
  treated as a down payment on it."

**Consequence, declared up front:** `CONTACT_ACCURACY = NOT_MEASURED`. Candidate
*generation* can be measured on real footage (frequency, coverage, spacing, cost,
determinism, boundedness). Candidate *correctness* cannot be, until a blind contact review
corpus exists. No precision, recall, F1 or AP for contact will be reported.

---

## 8. Disabled-mode compatibility

| Property | Mechanism |
|---|---|
| `system.contact_candidate` **absent** when disabled | the key is added only when the layer is constructed, which happens only when `enabled` |
| no new top-level record key, ever | the record lives under `system` |
| no diagnostics key added | contact status is not a component status |
| `SCHEMA_VERSION` unchanged at `1.0` | purely additive, no existing key changes meaning |
| no existing production field replaced or renamed | the layer writes exactly one new key and reads everything else read-only |
| `validate()` unchanged for a disabled run | the contact check runs only `if "contact_candidate" in system` |
| component never constructed when disabled | so its cost is zero, not small |
| existing tests untouched | every new test is in a new module |

Proven, not asserted: a frame-by-frame comparison of a run with the config block **absent**
against a run with `enabled: false` must be **byte-identical**, and both must be identical
to the frozen association regression fixture.

---

## 9. Deliberate non-goals

- No hit detection, no stroke classification, no rally segmentation, no scoring.
- No shuttle tracking, prediction, interpolation or smoothing. The layer stores only boxes
  the detector actually produced.
- No change to the shuttle threshold (`0.55`), the racket threshold (`0.45`), or any
  detector checkpoint.
- No enabling of the shuttle temporal filter, the shuttle validity gate,
  `racket_association`, or `player_racket_shuttle_association`.
- No use of `court_position`; the layer is image-space only, for the same reason the
  temporal filter is: the shuttle is frequently above or outside the court polygon and the
  court is invalid on a large fraction of frames.
- No `action` other than `observe`. A gating action would need its own measurement.
