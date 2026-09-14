# BFMD → Project Bridge: Alignment Report

Phase 16. Generated 2026-09-11T15:09:44.189926+00:00.

```
BFMD_TYPED_SHOTS                  8,706 in the six spelled classes
OVERALL BRIDGE STATE              PARTIAL
FEATURES BFMD CAN SUPPLY          9 of 19
FEATURES IT CANNOT                10 of 19
CANDIDATES                        0
TRAINING_ELIGIBLE                 0
FIT_CALLS                         0
```

The result in one line: **the project's own feature extractor, run over BFMD
observations, produces nine of the nineteen production features and withholds the other
ten — and separately refuses BFMD's records outright, because a BFMD hit is not a project
contact event.**

---

## 1. What a BFMD shot needs to become a project event

| context layer | state | what BFMD supplies |
|---|---|---|
| `match_identity` | COMPATIBLE | BFMD publishes a stable match name on every file and record. |
| `hit_frame` | COMPATIBLE | 0-based decode order over the same broadcast file the pose and shuttle layers use, so a frame number means one thing across every layer. |
| `temporal_context` | COMPATIBLE | Frames either side of a hit exist within the rally interval, and the project's own window (0.2667 s each side, read from its analysis records) fits inside it. |
| `shuttle_observations` | COMPATIBLE | TrackNet boxes in percent coordinates convert to pixels losslessly and enter as observations, exactly as the project's own shuttle detector output does. |
| `pose_observations` | PARTIAL | Seventeen joints per person exist, but the joint ORDER is declared nowhere in the data and the persons carry no identity, so pose can be used as a body box and not as named joints. |
| `player_identity` | UNAVAILABLE | BFMD names a human and a court side; the project attributes a TRACK inside one video. No local video corresponds to any BFMD match, so there is no track to map onto. |
| `racket_observations` | UNAVAILABLE | BFMD HAS NO RACKET LAYER. Not a sparse one - none at all. |
| `court_homography` | REQUIRES_PROJECT_MEASUREMENT | BFMD publishes court CORNERS in pixels; the project's metric features need a validated homography, which its calibration produces from the video. |
| `contact_event_status` | REQUIRES_PROJECT_MEASUREMENT | A project contact event carries a status its detector assigned. BFMD publishes hit moments as fact, with no grading and no racket geometry for a grading to read. |
| `provenance` | COMPATIBLE | Dataset, commit, file, record index, match, set, rally and frame are all present, and a deterministic fingerprint is already built from them. |

```
{'COMPATIBLE': 5, 'PARTIAL': 1, 'UNAVAILABLE': 2, 'REQUIRES_PROJECT_MEASUREMENT': 2}
overall: PARTIAL
```

The overall state is the **weakest link, not an average**. A shot needs every layer.

And the four non-compatible layers resolve the same way: Player identity, rackets, homography and contact status all resolve the same way: decode the BFMD video through this pipeline. That is one task, not four, and it is the whole of the engineering gap.

## 2. The feature extraction experiment

Two runs over 18 rallies and 4,535 frames from
3 matches, 167 shots attempted.
BFMD's shuttle and pose boxes entered as **observations** — the slot a detector's output
belongs in — and the project's own `ShotFeatureExtractor` computed every number.

### Run A — what actually happens

```
status   {'UNAVAILABLE': 167}
```

Every shot is refused with CONTACT_EVENT_STATUS_IS_NOT_A_CANDIDATE. The project's feature layer will not read a BFMD annotation, and that is the correct behaviour rather than a defect to work around.

### Run B — a capability probe

```
status                    {'PARTIAL': 167}
measured-feature counts   {2: 3, 4: 1, 5: 13, 9: 150}
```

A CAPABILITY PROBE. The project's CONTACT_EVENT_CANDIDATE status was stamped onto the event so the feature layer would proceed. This measures the FEATURE LAYER against BFMD inputs. Nothing it produced is a training candidate and nothing it produced was kept.

**The nine BFMD can supply** — every one of them a `motion.*` feature computed from the
shuttle trajectory:

- `motion.curvature_post`
- `motion.curvature_pre`
- `motion.direction_change`
- `motion.post_contact_direction`
- `motion.post_contact_speed`
- `motion.post_observation_count`
- `motion.pre_contact_direction`
- `motion.pre_contact_speed`
- `motion.pre_observation_count`

**The ten it cannot**, with the layer's own reason for each:

| features | why withheld |
|---|---|
| `court_geometry.*` (5) | 5 features. 'no validated homography at the event frame, so no metric court feature may be produced. Near/far court position is deliberately not guessed.' BFMD ships corners in pixels, not a homography. |
| `player_geometry.*` (3) | 3 features. POSE_UNAVAILABLE - not because BFMD lacks pose, but because the project binds pose to the ATTRIBUTED player and no attribution exists. |
| `shuttle_geometry.approach/departure_direction` (2) | 2 features. 'no frame in the window carries both a shuttle and a racket detection.' BFMD has no racket layer at all. |

BFMD's shuttle and pose boxes entered as OBSERVATIONS. Every feature value counted above was computed by the project's own ShotFeatureExtractor from those observations. No BFMD number was written into a feature field.

### The configuration this ran under

```
BASE_CONFIG                config/unified_pipeline.yaml. A BASE only - it is expanded by build_production_config before anything runs, and its values are not what the pipeline uses.
PRODUCTION_RUNTIME_CONFIG  experimental_full_stack.build_production_config(), which is what scripts/analyse_video.py executes
authoritative              PRODUCTION_RUNTIME_CONFIG
```

The production runtime config is authoritative for every analyse_video.py execution. The shot feature layer is ENABLED there, with declared windows of 0.25 s either side and real observation minimums, which is why the project's own analyses carry features.

A 0.2667 s span read out of an analysis record is an OBSERVED, frame-derived value - 8 frames at the source frame rate - and must not be described as the configured window. The configured window is 0.25 s.

The probe runs under the AUTHORITATIVE production runtime config, read from experimental_full_stack.build_production_config() rather than retyped, so it cannot drift from the pipeline it is measuring. Its observation minimums are therefore the real ones, and the withholding reasons below include genuine policy refusals rather than only data shortfalls.

## 3. Pose schema

```
POSE_SCHEMA_STATUS      UNVERIFIED
declares names          False
declares order          False
counts agree            True
explicit mapping        False   mapping_version None
```

An explicit mapping needs two declared orders to map BETWEEN. BFMD declares none, so any mapping written now would encode this author's guess and would look identical to a verified one once written down.

**Consequence:** Pose values must not be used in any way that depends on JOINT IDENTITY - no elbow angle, no wrist path, no shoulder-hip rotation. The person's bounding box and the overall keypoint extent do not depend on which joint is which, and those remain usable.

## 4. Trajectory schema

```
TRAJECTORY_COMPATIBILITY   UNVERIFIED
coordinate system          percent 0-100 of frame width/height
court reference            NONE - shuttle coordinates are image-relative, never metric
player relationship        NONE - the shuttle layer names no player
producer                   TrackNet predictions, not human annotation
```

Provable: the unit conversion, exactly; the frame correspondence, because the numbering is shared.

Not provable: that a TrackNet box and this project's shuttle detection mean the same thing; a miss rate, because absent frames are absent rather than marked missing; any confidence, because the layer publishes none.

In the experiment these boxes entered the OBSERVATION slot, which is where a detector's output belongs, and the project computed its own features from them. That is different from copying a BFMD value into a feature field, which nothing here does. UNVERIFIED governs whether the resulting numbers may be TRUSTED, and the answer is not yet.

## 5. Player alignment

```
PLAYER_ALIGNMENT   UNAVAILABLE
central resolver   player_display_service/1
```

- blocked by: no local video corresponds to any BFMD match, so there is no track to map a BFMD name onto
- blocked by: BFMD pose persons carry no identity, so even within BFMD the hitter is not keyed to a pose entry

Decode a BFMD video through this pipeline to produce tracks, then use `side` together with metadata.gameN_top_player to bind a track to a BFMD name. Both halves are available; neither has been done.

## 6. Temporal alignment

```
shots checked   11,301
EXACT           10,871   96.19%
WITHIN_WINDOW   87
UNALIGNED       343
```

The 96.2% figure is **recomputed here from the status counts**, not carried forward from
the Phase 15 report — a number quoted between phases is a number nobody is checking any
more. An UNALIGNED shot has no pose frame, so the field is null. Writing the hit frame there would silently claim an alignment that does not exist.

## 7. Grouping

```
SPLIT_STATUS             NOT_PROVIDED
proposed grouping key    match_id
no split was created     True
```

match_id is the correct UNIT of grouping, and grouping by it alone does not give player-disjoint partitions. A split built on match_id must additionally be checked for player overlap, or a classifier can learn a person and have it scored as stroke recognition.

Shi Yu Qi appears in 7 of 12 matches. A player-disjoint split would put all seven on one side, so the partition would be badly unbalanced or would discard most of the corpus. That trade-off is a decision for a later phase, and it is stated here rather than made.

## 8. Label coverage

| target | BFMD label | count | mapping_status | approved_target_label |
|---|---|---|---|---|
| SMASH | smash | 1354 | NOT_AUTHORISED | null |
| CLEAR | clear | 606 | NOT_AUTHORISED | null |
| DROP | drop | 905 | NOT_AUTHORISED | null |
| DRIVE | drive | 868 | NOT_AUTHORISED | null |
| LIFT | lift | 2098 | NOT_AUTHORISED | null |
| NET_SHOT | net_shot | 2875 | NOT_AUTHORISED | null |
| DEFENCE | — | NOT_ESTABLISHED | NO_AUTHORITATIVE_MAPPING | null |

```
BLOCK    919   — NOT mapped to DEFENCE
DEFENCE  NO_AUTHORITATIVE_MAPPING
refused as DEFENCE sources: block, push, press, net_kill, hit
```

## 9. Candidate states

```
records            11,301
BLOCKED            8,706
REQUIRES_REVIEW    2,595
TRAINING_ELIGIBLE  0
```

Blockers:

- `NO_APPROVED_LABEL_MAPPING` — 11,301 records
- `NO_PROJECT_CONTACT_EVENT_ON_BFMD_FOOTAGE` — 11,301 records
- `PROJECT_GOVERNANCE_GATES_BLOCKED` — 11,301 records
- `SOURCE_LABEL_HAS_NO_TARGET_COUNTERPART` — 2,595 records

The record has a real label that no target class spells. It is not rejected and not eligible - a domain reviewer has to decide whether a correspondence exists.

TRAINING_ELIGIBLE is not a state any record can reach today. It requires every authoritative gate to permit it, and four of them refuse.

## 10. Ground truth stays separate

```
project ground truth records   0
BFMD contributed               0
```

```
Four states, three arrows, and each arrow is a decision a person makes:
  SOURCE ANNOTATION   what BFMD's annotators wrote about BFMD's footage
  DOMAIN MAPPING      a reviewer's ruling that a BFMD word means a project class
  APPROVED TARGET     the project class that ruling assigns
  PROJECT GROUND TRUTH  what a registered reviewer recorded about PROJECT footage
The last is not downstream of the first three. It is about different footage, and no quantity of external annotation produces one row of it.
```

Project ground truth is a statement about footage this project analysed, made by a reviewer this project registered. BFMD is neither. Importing it would not be a shortcut to ground truth; it would be a different claim wearing the same field name.

## 11. Rally provenance

```
BFMD_RALLY_PROVENANCE_STATUS   EXTERNAL_CORPUS_RALLY_ANNOTATION
scanner still finds them       True (13)
promoted to project GT         False
project rally layer            unchanged: True
```

BFMD was not added to SELF_REFERENCE_PATHS, not excluded from the scan, and no rally file was deleted. The scanner still reports every one of them.

Full reasoning in `BFMD_RALLY_PROVENANCE.md`.

---

## What would actually unblock this

In dependency order — and the first item alone resolves four of the layers:

1. **Decode the BFMD videos through this pipeline.** That produces project contact
   events, racket detections, a validated homography and tracks. It turns 4 of the 19
   withheld/blocked layers compatible in one step, and it is ordinary engineering.
2. **An approved label mapping** for the six spelled classes. Blocked on this project's
   own definitions, which remain PENDING.
3. **A declared BFMD keypoint order**, so pose can be used as joints rather than as a box.
4. **A split**, checked for player overlap rather than match overlap alone.

Item 2 needs a domain reviewer. It has been the binding constraint since Phase 9 and it
still is — 8,706 external labels did not change it.
