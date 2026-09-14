# Keypoint Dataset + Pose Feature Integration Audit

Phase 13. Generated 2026-09-11T09:58:58.533927+00:00.

```
EXISTING_KEYPOINT_DATASET          YES
EXISTING_KEYPOINT_MODEL            YES  (third-party pretrained, NOT project-trained)
POSE_MODEL_READY                   True
STROKE_CLASSIFIER_TRAINING_READY   False
FIT_CALLS                          0
ACTIVE_LABELS                      ('SHOT_CANDIDATE',)
```

The headline: **the pose layer works and is already in production; the stroke classifier
is blocked on labels, and pose cannot supply one.** Those are two different questions, and
the rest of this document keeps them apart.

---

## 1. The dataset

```
name        Badminton-Pose-Estimation-Keypoints
version     1
source      https://universe.roboflow.com/badminton-movement-and-pose-estimation/badminton-pose-estimation-keypoints
license     CC BY 4.0
exported    2026-04-28T09:26:19+00:00
format      COCO keypoints (person keypoints, one category per class)
images      4157      annotations 4784
keypoints   81328   per person  17
```

Two copies exist. `dataset/` is the export as downloaded; `dataset_clean/` is a remediated
copy, and it is the one the code reads.

**The annotations are image-level, and that is the single most consequential fact here.**
Each row is one person in one still frame. The corpus carries no frame ordering, no
timestamps and no clip-internal index — the frames came from video, but the export did not
preserve time. So this corpus cannot supply a temporal feature of any kind.

### Its own seven classes

BackHand, ForeHand, Lift, NetShot, ReadyPosition, Service, Smash

These describe **its** annotation task. Section 8 explains why they are not stroke labels.

### Two defects in the export, and their state now

**Every class permutes the keypoint order differently.** All 7 classes
share the same seventeen names, but there are 7
distinct orderings, and the classes disagree at **17
of 17 indices** — every one. Index 0 is a shoulder for one class and an eye for another.

A loader assuming one fixed COCO order would scramble joints silently. Worse: the
permutation is a *function of the class*, so a model could learn to read the class off the
joint order rather than off the posture, and would score well doing it.

State in the copy the code reads: **REPAIRED**
(1 ordering, matching canonical COCO-17).

**The published split leaks.** The frames are consecutive video frames, so two frames of
one rally are nearly the same picture.

```
                           source clips   clips spanning >1 split
as downloaded                       518                       165  (31.9%)
remediated copy                     518                         0  (0.0%)
```

### The verdict the existing audit reaches

```
usable_for_evaluation   False
blocking                ['23 pixel-level near-duplicates span splits']
```

Still blocked, and I left it blocked. Twenty-three pixel-level near-duplicates still span
splits.

### Every visibility flag is v=2

All 81,328 of them. The annotators placed all seventeen
points whether or not the joint was actually visible, so v=1 (occluded) and v=0
(unlabelled) never occur.

The consequence is a limit, not a detail: **occlusion and visibility correctness cannot be
measured from this corpus at all.** A missing-joint rate derived from it would be 0% — and
that zero would mean "never recorded", not "never happened". Localisation accuracy is
measurable; visibility is not.

---

## 2. The model

```
EXISTING_KEYPOINT_MODEL   YES
MODEL_ARCHITECTURE        ViTPose (VitPoseForPoseEstimation), base-simple variant
MODEL_REPO                usyd-community/vitpose-base-simple
REVISION                  a93ac0c67e0b7e2c55287d21d4c460c8f3c54d45
CHECKPOINT_DIGEST         85375373893ddd3641f3912821073e53f5435f9e966e1dca59d004454bfe4fdf
DIGEST_MATCHES_PIN        True
TRAINING_DATASET          MS COCO keypoints, upstream. NOT this badminton corpus.
KEYPOINT_SCHEMA           COCO17, 17 joints
ENABLED_IN_PRODUCTION     True   quality gate True
```

**A model exists, but it is not yours.** This distinction is the one worth stating plainly:
the belief that "a keypoint model may already have been trained" is half right. Pose runs in
production, pinned and digest-verified. But no training run in this repository targeted the
keypoint corpus. The five runs under `runs/` are single-class object detectors:

- `person_medium_768` — ['person']
- `racket_medium_1152` — ['racket']
- `shuttle_medium_1024` — ['shuttle']
- `shuttle_medium_1024_control` — ['shuttle']
- `shuttle_medium_1024_targeted` — ['shuttle']

The pose weights are third-party, trained upstream on MS COCO. The badminton keypoint
corpus is used here as an **evaluation** corpus — to measure that model — not to train one.

The digest was recomputed from the file on disk and compared against the pin in
`config/unified_pipeline.yaml`; it matches exactly.

---

## 3. Inference

Fresh run, 40 persons, one per source clip, from the validation split.

```
persons inferred        40
inference failures      0
keypoints per person    17 on every person
confidence              mean 0.8955   min 0.0120
quality gate verdicts   {'MEDIUM': 9, 'HIGH': 28, 'LOW': 3}
deterministic           True  (max abs deviation 0.0)
left_right_reliable     true on 0 of 40
```

**Missing joints, stated precisely.** The model emits a coordinate *and* a confidence for
all seventeen joints on every person. There is no "absent joint" output. So a weak joint is
a **weak measurement, not a missing one**, and the corpus cannot correct the record because
every ground-truth visibility flag in it is v=2. Reporting a missing-joint rate of 0 here
would be true and useless.

Multiple players: handled by construction. Pose is top-down over externally supplied boxes,
so N boxes give N skeletons; the badminton corpus itself has up to 8 annotated persons in
one image.

---

## 4. Player association

**There is nothing to associate.** A pose is published *inside* the player record it was
measured from — `players[].pose` — so it inherits that record's track identity by
construction. No matching, no nearest-box heuristic, no second resolver.

```
mechanism            STRUCTURAL_CONTAINMENT
track field          local_track_id
central resolver     player_display_service/1
tracks               55
posed player records 6,882
identity scope       WITHIN_ONE_VIDEO
```

Display names come from `player_display_service` — the project's central resolver. This
module deliberately defines no naming function of its own.

One caution worth recording: an earlier draft of this audit read the field as `track_id`
instead of `local_track_id` and measured **zero** pose alignment across 6,882 posed
records. It looked like a real and serious finding. It was a typo. The field name is now a
module constant with that history attached to it.

---

## 5. Contact-event alignment

Canonical contact events were read and not modified.

```
canonical contact events            48
  CANDIDATE / AMBIGUOUS / REJECTED  18 / 20 / 10
events with an attributed player    7
events with usable pose at contact  7
events with a full +/-5 window      7
pose quality at contact             {'HIGH': 6, 'MEDIUM': 1}
```

**Pose is not the bottleneck.** Every single attributed event has a usable pose at the
contact frame *and* a complete eleven-frame window around it. The limit is attribution:
7 of 48 events get an attributed
player at all.

The ±5 half-width is a **candidate**, reported and not endorsed. No measurement in this
repository establishes the correct pre/post-contact span for a stroke.

---

## 6. Candidate pose features

13 computable, 6 restricted,
19 in the catalogue. Each carries all seven required fields in
`POSE_FEATURE_SCHEMA.json`.

### Computable

| feature | gate family | window |
|---|---|---|
| `pose.torso_inclination_contact` | torso_posture | contact frame only |
| `pose.trunk_rotation_magnitude_contact` | torso_posture | contact frame only |
| `pose.torso_inclination_delta_pre` | torso_posture | pre-contact window |
| `pose.torso_inclination_delta_post` | torso_posture | post-contact window |
| `pose.body_centre_speed_pre` | player_movement | pre-contact window |
| `pose.body_centre_speed_post` | player_movement | post-contact window |
| `pose.body_centre_acceleration` | player_movement | both windows |
| `pose.body_centre_vertical_delta` | player_movement | full window |
| `pose.stance_width_contact` | lower_body_geometry | contact frame only |
| `pose.knee_flexion_min_contact` | lower_body_geometry | contact frame only |
| `pose.vertical_extension_contact` | lower_body_geometry | contact frame only |
| `pose.footwork_envelope_area` | footwork_envelope | full window |
| `pose.ankle_path_length` | fine_footwork | full window |

### Restricted — and these are the ones you would most want

| feature | gate family |
|---|---|
| `pose.racket_arm_elbow_angle_contact` | racket_hand_identity |
| `pose.wrist_speed_pre` | wrist_trajectory |
| `pose.wrist_path_curvature` | wrist_trajectory |
| `pose.arm_extension_ratio_contact` | wrist_trajectory |
| `pose.stroke_side` | forehand_backhand_classification |
| `pose.contact_frame_refinement` | shuttle_contact_determination |

The pose quality gate restricts six families at **every** quality level, and three of them
are exactly what a stroke classifier would reach for first: wrist trajectory, racket-hand
identity, and forehand/backhand.

The reason is measured, not cautious. **11.4% of validated poses have the whole person's
left and right sides exchanged, and confidence cannot see it happening** — mean confidence
of mirrored persons 0.8834 against 0.8951 for the rest. A "racket arm" feature built on
that is wrong one time in nine, in a way that correlates with nothing observable.

So `pose.racket_arm_elbow_angle_contact` — probably the single most informative pose
feature for stroke type — is declared and left uncomputed. It is not silently dropped, and
no arm is picked by convention: choosing the right arm by default would be wrong for every
left-handed player, and silently so.

Two design consequences worth naming:

- **Trunk rotation is published as a magnitude, not a signed angle.** The sign would say
  which way the player turned, and which way requires left/right identity.
- **Knee flexion takes the minimum over both knees.** Side-agnostic by construction, so a
  left/right exchange cannot change the value.

**Computability is not discriminative power.** Nothing in this catalogue has been measured
against a labelled stroke, because no labelled project stroke exists. Whether any of these
separates a clear from a drop is unmeasured, and this phase is not where it gets measured.

---

## 7. The production schema is unchanged

```
BASE   stroke_feature_schema/1                    19 features
POSE   pose_feature_schema/1                      13 computable
                                                          (19 catalogued incl. refusals)
BOTH   experimental_stroke_pose_representation/1  EXPERIMENTAL
```

Nothing was appended to `stroke_feature_schema/1`. That version is cited by name in the
freeze manifest, the split manifest and every dataset artefact, and a schema that gains
members without gaining a version makes all of those citations ambiguous after the fact.

A coincidence worth flagging so nobody trips on it: the production schema has 19 features
and the pose catalogue happens to have 19 entries. They are unrelated numbers. The pose
*schema* proper is the 13 computable features;
the other 6 entries are recorded refusals.

Note also that production already carries three pose-derived features
(`player_geometry.pose_body_extent_x`, `_y`, `pose_coverage`). Pose is not new to the
pipeline — only these temporal features would be.

---

## 8. The seven-class label warning

```
MAPPING_STATE   NO_AUTHORITATIVE_MAPPING
```

The corpus classes are **not** mapped to the target strokes, and specifically none of the
tempting equivalences was applied.

**Four of the seven targets have no counterpart in the corpus at all:**
CLEAR, DROP, DRIVE, DEFENCE.

That gap matters more than the three that share a spelling. A mapping covering three of
seven would leave a classifier unable to express the other four — and the failure would
surface as confident wrong answers, not as missing ones.

**Four corpus classes have no target counterpart:**
BackHand, ForeHand, ReadyPosition, Service.

Two of those name the *side* a shot was played on, which is orthogonal to stroke type — a
shot on either side can be any of the seven. Two more name a stance and a serve, which the
target taxonomy does not contain.

And the deepest reason: **a still frame cannot show where the shuttle went**, which is what
the target labels are about. The corpus labels a posture; a stroke label describes an
outcome.

A mapping would have to be proposed, defined and approved by a registered badminton domain
reviewer through the existing governance path.

---

## 9. Coverage

| TARGET_STROKE | POSE_FEATURES | TEMPORAL | CONTACT_ALIGN | PLAYER_ALIGN | LABEL_SOURCE | GROUND_TRUTH |
|---|---|---|---|---|---|---|
| SMASH    | AVAILABLE | AVAILABLE | AVAILABLE | AVAILABLE | NONE | UNAVAILABLE |
| CLEAR    | AVAILABLE | AVAILABLE | AVAILABLE | AVAILABLE | NONE | UNAVAILABLE |
| DROP     | AVAILABLE | AVAILABLE | AVAILABLE | AVAILABLE | NONE | UNAVAILABLE |
| DRIVE    | AVAILABLE | AVAILABLE | AVAILABLE | AVAILABLE | NONE | UNAVAILABLE |
| LIFT     | AVAILABLE | AVAILABLE | AVAILABLE | AVAILABLE | NONE | UNAVAILABLE |
| NET_SHOT | AVAILABLE | AVAILABLE | AVAILABLE | AVAILABLE | NONE | UNAVAILABLE |
| DEFENCE  | AVAILABLE | AVAILABLE | AVAILABLE | AVAILABLE | NONE | UNAVAILABLE |

**Every row is identical, and that is the finding.** Pose availability is a property of the
footage and of the contact event, not of the stroke. No event carries a stroke label, so
nothing can be reported per stroke yet — and a varied-looking table would imply a
per-stroke measurement nobody made.

No cell is a zero. `UNAVAILABLE` and `NOT_VALIDATED` are states; 0 is a measurement.

---

## 10. Training readiness

```
POSE_MODEL_READY                   True
STROKE_CLASSIFIER_TRAINING_READY   False
```

| pose model | |
|---|---|
| A checkpoint exists on this machine | PASS |
| Its digest matches the pinned revision | PASS |
| It is enabled in the production pipeline | PASS |
| The quality gate is on | PASS |
| Pose reaches attributed contact events | PASS |

| stroke classifier | |
|---|---|
| An authoritative label mapping exists | BLOCKED |
| Human stroke annotations exist | BLOCKED |
| Stroke definitions are approved | BLOCKED |
| Ground truth is approved | BLOCKED |
| An evaluation policy is approved | BLOCKED |

**Can the keypoint dataset itself legitimately train a seven-class classifier? No.**

It annotates its own seven-class task on single frames, with no approved mapping to the
target taxonomy; four target strokes have no counterpart in it; and it carries no time, so
it cannot supply the temporal evidence a stroke label depends on. It is a pose-accuracy
corpus, and it is already correctly used as one.

The governance gates were read and not touched. `HUMAN_ANNOTATED`,
`DEFINITIONS_APPROVED`, `DOMAIN_QUESTIONS_RESOLVED`, `GROUND_TRUTH_APPROVED` and
`EVALUATION_POLICY_APPROVED` stand exactly where Phase 12 left them.

---

## What pose actually buys you

Once labels exist, pose adds 13 deterministic
temporal features to every attributed contact event, at full window coverage — the
alignment measured above is 7 of 7. That is a real and useful widening of the feature
vector.

What it does not do is move the project one step closer to having a label. The binding
constraint was a registered human reviewer before this phase, and it still is.

---

## 13. Regression

```
                        passed   failed
Phase 12 baseline        4743       18
Phase 13                 4791       18      (+48 passed, +0 failed)
```

The 48 are `src/tests/test_pose_feature_integration.py`, added this phase. The failing set
is byte-identical to the Phase 12 list: nothing broke, and nothing started passing without
a fix either.

```
http://localhost:8501   200
http://localhost:8502   200
rally label scan        candidate_count = 0   (run after the artefacts were written)
```

The 18 pre-existing failures are the same coach-narration and dashboard-story cases carried
since Phase 5, untouched here. `test_interactive_dashboard.test_28` remains open by prior
explicit decision.

### Two mistakes this phase made, and what they cost

Both are recorded because both produced a confident wrong number before being caught.

**The track field.** An early draft read `players[].track_id`. That key does not exist — it
is `local_track_id` — so `.get()` returned None and the audit measured **zero** pose
alignment across 6,882 posed records. It looked like a serious finding about the pipeline.
It was a typo. The field name is now a module constant with that history attached.

**The clip grouping.** The first leakage measurement grouped the raw export with
`clip_of`'s filename fallback, which keeps the frame number, so every frame became its own
clip and the leak measured 17.6%. A second attempt with an over-merging regex gave 85.1%.
Neither was right. Both copies are now grouped by the remediated copy's `groups.json` —
which maps all 4,157 filenames and defines 518 source clips — giving 31.9% against 0%. A
test pins the clip count on both sides, because two copies compared under two different
groupings compare nothing.
