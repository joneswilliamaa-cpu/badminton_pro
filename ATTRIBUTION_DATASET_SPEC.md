# ATTRIBUTION DATASET SPEC — independent evaluation corpus

`attribution_ground_truth/1` · corpus `attribution_footage_registry/1`

## 1. Why this corpus exists

Every badminton clip previously available to this pipeline is selection-contaminated for the attribution lineage: `tau_player_heights = 0.6` resolves back through the racket-association grid search to all seven of them. **Repartitioning contaminated clips does not create evidence.** This corpus is footage the pipeline had never decoded, registered before it was decoded.

## 2. Provenance order

```
register  ->  audit  ->  select  ->  capture  ->  mine  ->  annotate
```

848 videos were registered **before** any detector, tracker, pose model or attribution layer touched a frame. The registry is append-only and digest-chained; the chain is intact (`e5f183c045791add`) and 0 rows carry `PRE_REGISTRATION_VIOLATION`.

## 3. The independent unit is the SESSION, not the file

848 files group into **50 recording sessions** by background signature. Clips inside one session share court, camera and lighting — every nuisance variable a held-out set exists to vary — so the split unit is the session.

The largest session holds 593 clips (0.6993 of the corpus). **A file count is not a diversity count**, and reporting 848 independent clips here would be the single most misleading number this workflow could produce.

## 4. Declared sample

- rule: every session contributes up to `per_session` clips, taken in CLIP-ID order
- order: clip ids are built from the shot folder and the file's own numeric suffix, both fixed by the dataset publisher before this repository existed. The order depends on nothing this pipeline computes - not a score, not a candidate count, not a status - so a prefix of it cannot select for easy cases.
- breadth: three clips from many sessions beats many clips from one. The session is the independent unit - clips inside one share court, camera and lighting - so a fourth clip from a session already represented adds almost no independent evidence, while a first clip from a new session adds a great deal.
- selected: **48** clips over 50 sessions
- by resolution: `{"1080x1920": 6, "1280x720": 3, "1920x1080": 30, "2160x3840": 3, "854x480": 6}`

## 5. Evaluation unit

One **physical ownership incident**: a moment at which one player track is a candidate owner of one racket, plus the frames immediately around it. Frames of one incident share an `event_id`.

| constant | value | why |
|---|---|---|
| `max_gap_frames` | 5 | the attribution layer's own temporal_expiry_frames |
| `min_incident_spacing_frames` | 30 | one second at 30 fps, applied GLOBALLY across every stratum at once |
| `context_frames` | 6 | 0.2 s either side of the peak |
| `candidate_gap_max_player_heights` | 1.0 | four times looser than the layer's own 0.25 gate, so rackets the layer rejects stay in the corpus |

strata are assigned to INCIDENTS, never to frames, and spacing is applied globally across all strata at once. A model positive and a model negative one frame apart cannot become two evaluation samples.

## 6. Label schema

### Player–racket

- `SAME_PLAYER`
- `DIFFERENT_PLAYER`
- `NO_ASSOCIATION`
- `AMBIGUOUS`
- `UNAVAILABLE`

### Contact event

- `PLAYER_A`
- `PLAYER_B`
- `OTHER_PLAYER`
- `NO_PLAYER_ATTRIBUTABLE`
- `AMBIGUOUS`
- `NO_CONTACT`

`NO_ASSOCIATION` and `UNAVAILABLE` are deliberately distinct: the first says the reviewer looked and there is no pair, the second says the reviewer could not look. Collapsing them would make the unavailable rate unmeasurable. `AMBIGUOUS` is neither — it says the evidence was seen and did not settle.

### Every label carries

`event_id` · `reviewer_id` · `reviewer_type` · `timestamp` · `annotation_version` · `packet_digest` · `player_racket_label` · `player_letter` · `contact_event_label` · `contact_player_letter` · `abstention_reason`

### Reviewer types

`INDEPENDENT_HUMAN` · `MODEL_ASSISTED` · `ADJUDICATOR` — **only the first counts toward independent agreement**, and `person_key` is unique across reviewer ids so one person cannot appear twice under two names.

## 7. Metric definitions

| dimension | numerator | denominator | ambiguous | unavailable |
|---|---|---|---|---|
| `PLAYER_RACKET_PRECISION` | events where the named player equals the adjudicated player | events with an ATTRIBUTED prediction and a settled label | excluded from BOTH numerator and denominator - not an error and not a success | excluded from BOTH numerator and denominator - not an error and not a success |
| `PLAYER_RACKET_RECALL` | correctly named events | events labelled SAME_PLAYER | excluded from BOTH numerator and denominator - not an error and not a success | counted as a miss: the layer made no claim |
| `PLAYER_RACKET_F1` | - | - | excluded from BOTH numerator and denominator - not an error and not a success | excluded from BOTH numerator and denominator - not an error and not a success |
| `CONTACT_EVENT_ATTRIBUTION_ACCURACY` | correctly attributed contacts | events whose contact label names a player | excluded from BOTH numerator and denominator - not an error and not a success | counted as a miss: the layer made no claim |
| `WRONG_PLAYER_RATE` | wrong-player events | events with an ATTRIBUTED prediction and a settled label | excluded from BOTH numerator and denominator - not an error and not a success | excluded from BOTH numerator and denominator - not an error and not a success |
| `FALSE_ATTRIBUTION_RATE` | events labelled NO_ASSOCIATION with an ATTRIBUTED prediction | events with an ATTRIBUTED prediction and a settled label | excluded from BOTH numerator and denominator - not an error and not a success | excluded from BOTH numerator and denominator - not an error and not a success |
| `DECISION_COVERAGE` | events with an ATTRIBUTED or REJECTED prediction | settled events | excluded from BOTH numerator and denominator - not an error and not a success | counted in the denominator |
| `AMBIGUITY_RATE` | AMBIGUOUS predictions | settled events | excluded from BOTH numerator and denominator - not an error and not a success | excluded from BOTH numerator and denominator - not an error and not a success |
| `CROSS_CLIP_GENERALIZATION` | independent sessions with >= 1 settled event | 1 | excluded from BOTH numerator and denominator - not an error and not a success | excluded from BOTH numerator and denominator - not an error and not a success |
| `SAMPLE_ADEQUACY` | - | - | excluded from BOTH numerator and denominator - not an error and not a success | excluded from BOTH numerator and denominator - not an error and not a success |
| `FROZEN_INTEGRITY` | - | - | n/a | n/a |

Every threshold is `null` with authority `NOT_APPROVED`. The definitions are the work; the numbers require an authority this repository does not have.
