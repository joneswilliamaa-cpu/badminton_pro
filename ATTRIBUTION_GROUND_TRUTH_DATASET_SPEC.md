# ATTRIBUTION GROUND-TRUTH DATASET SPEC

`attribution_ground_truth/1` · lineage `attribution_v1`

## 1. The unit of evaluation

One **physical ownership incident**: a moment at which one player track is a candidate owner of one racket, together with the frames immediately around it.

A first attempt used *maximal runs* - every frame in which a track had a racket within reach. That is physically true and useless: a player holds their racket for the whole clip, so it produced a single 1,417-frame unit covering an entire match, and any run containing one `ATTRIBUTED` frame swallowed every ambiguous and rejected frame around it. The reviewable physical thing is a MOMENT.

```
rows of (clip, track, frame)
   -> bucket by frame_index // spacing        uniform IN TIME, not where evidence is best
   -> representative = smallest measured gap  geometry, never model status
   -> window = representative +- context      clipped to frames the bucket holds
```

**One bucket yields one incident and one stratum.** There is no per-stratum thinning anywhere in the builder, so the previous contact corpus's defect - 66 packets over 45 physical events with 15 incidents in more than one stratum - is not merely audited here, it is unrepresentable.

## 2. Corpus constants, declared before any label existed

| constant | value | origin | why |
|---|---|---|---|
| `max_gap_frames` | 5 | MANUALLY_CONFIGURED | the attribution layer's own temporal_expiry_frames. A gap the layer itself treats as continuous cannot be a boundary between two physical incidents without the corpus disagreeing with the thing it measures. |
| `min_incident_spacing_frames` | 30 | MANUALLY_CONFIGURED | one second at 30 fps. Two candidate runs of the same track inside one second are one person holding one racket through a detector dropout, not two incidents. Applied GLOBALLY across every stratum at once. |
| `context_frames` | 6 | MANUALLY_CONFIGURED | 0.2 s either side of the peak: enough to see a swing begin and end without turning a still into a video. |
| `candidate_gap_max_player_heights` | 1.0 | MANUALLY_CONFIGURED | a racket further than a whole body-height from a person is not a candidate for that person under any reading, and including those frames merges every rally into one clip-length run. Deliberately FOUR TIMES looser than the layer's own 0.25 gate so the rackets the layer rejects stay in the corpus: a corpus built at the model's own gate could only ever contain cases the model already accepted. |

None of these touches an attribution decision; they shape only how frames are grouped for review. `candidate_gap_max_player_heights` is deliberately **four times looser** than the layer's own 0.25 gate, so the rackets the layer rejects stay in the corpus - a corpus built at the model's own gate could only contain cases the model already accepted.

## 3. Annotation schema

| field | vocabulary |
|---|---|
| `contact_truth` | CONTACT · NO_CONTACT · AMBIGUOUS · UNAVAILABLE |
| `racket_truth` | RACKET_ID · NO_RACKET · AMBIGUOUS · UNAVAILABLE |
| `player_truth` | PLAYER_TRACK_OR_LOCAL_ID · NO_ATTRIBUTABLE_PLAYER · AMBIGUOUS · UNAVAILABLE |
| `player_racket_truth` | ASSOCIATED · NOT_ASSOCIATED · AMBIGUOUS · UNAVAILABLE |
| `contact_attribution_truth` **(DERIVED)** | CORRECT_PLAYER · WRONG_PLAYER · NO_ATTRIBUTABLE_PLAYER · AMBIGUOUS · UNAVAILABLE |

`RACKET_ID` and `PLAYER_TRACK_OR_LOCAL_ID` are classes whose instance travels beside them (`racket_number`, `player_letter`), because *which player* is the entire question and a bare class name loses it.

### The one derived field

`contact_attribution_truth` is **never entered by a reviewer** and `validate_annotation` rejects any submission that contains it. `CORRECT_PLAYER` and `WRONG_PLAYER` are only meaningful relative to a prediction, so a reviewer who could enter them would have to have been shown what the model said. It is computed at scoring time from blind answers plus the prediction, and the derivation is recorded per event.

### Out of scope, and named so a future form cannot quietly acquire them

`global_player_id` · `left_right_identity` · `forehand_backhand` · `racket_hand` · `stroke_type` · `shot_type` · `handedness`

`GLOBAL_PLAYER_ID` remains unavailable in this repository and is **not** introduced as annotation truth. Left/right identity, forehand/backhand, racket hand and stroke type are outside this task.

## 4. What a reviewer sees

The peak frame with every player box lettered **A, B, C…** by horizontal position, every racket box numbered **#1, #2…** by the same rule, the shuttle box if one exists, and a crop scaled to **player height** rather than to the racket box - a racket box can be twenty pixels across, and a crop scaled only to it shows a hand and a floorboard.

Letters and numbers are assigned **geometrically**, never by detector confidence or by any model decision, so the subject of the question is not distinguishable from the alternatives.

### Never in a packet

`attribution_status` · `attributed_player_track_id` · `attributed_racket_id` · `racket_association` · `player_racket_attribution` · `contact_event_attribution` · `prediction` · `predicted_player` · `predicted_racket` · `model_decision` · `decision` · `status` · `case` · `verdict` · `label` · `reason_codes` · `reason_code` · `association_score` …

`assert_blind` walks the whole packet tree - keys, values, nested lists - and **raises**. A warning here would be a label that entered the corpus with a note nobody read.

### The self-reference trap this hit

A packet must PRINT the answer vocabulary; a form that cannot say `UNAVAILABLE` cannot offer it. Four reviewer labels are also model statuses, so the first guard rejected the very form it protects. The ban is now limited to tokens that are model output and **nothing else** (`ATTRIBUTED` `REJECTED` `NOT_EVALUATED` `MODEL_` `CONTACT_EVENT_CANDIDATE`), and the reviewer's own vocabulary is excised before the scan, longest first so `NO_ATTRIBUTABLE_PLAYER` cannot leave a fragment behind.

## 5. Corpus as built

- candidate rows: **11,984**
- physical incidents: **605** across **7** clips
- packets sampled and rendered: **48**
- reviewers: **1** (independent HUMAN reviewers: **0**)
- annotations: **48**

| stratum | incidents | packets |
|---|---|---|
| `MODEL_ATTRIBUTED` | 341 | 20 |
| `MODEL_AMBIGUOUS` | 48 | 8 |
| `MODEL_REJECTED` | 61 | 8 |
| `MODEL_UNAVAILABLE` | 155 | 12 |

### Sampling rule

Quotas were declared on the command line before any packet was opened: `{"MODEL_ATTRIBUTED": 20, "MODEL_UNAVAILABLE": 12, "MODEL_REJECTED": 8, "MODEL_AMBIGUOUS": 8}`. Order inside a stratum is the **SHA-256 of the event id**, which no property of the footage, no score and no decision can influence, so a prefix cannot select for easy cases.

## 6. Known limitations of this corpus

1. **One reviewer, of kind MODEL_ASSISTED.** Agreement is NOT_MEASURED and label error cannot be separated from model error.
2. **Every clip is selection-contaminated** for this lineage (§ ATTRIBUTION_SELECTION_PROVENANCE_AUDIT.md), so the corpus supports development measurement only.
3. **27 of 48 packets were unresolvable at source resolution** - dark kit against dark kit, far-court detections a few pixels across, and two overlapping player boxes on one person. That abstention rate is a property of the footage, not of the reviewer, and it is preserved rather than forced into a class.
4. **No settled CONTACT incident.** Contact-event attribution accuracy is therefore NOT_MEASURED with a zero denominator, which is not zero and not one.
