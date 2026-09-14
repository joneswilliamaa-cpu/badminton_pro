# Match analytics — non-badminton negative control

| | |
|---|---|
| clip | `video21_amateur` |
| content | NEGATIVE CONTROL - football, not badminton |
| domain declared | `football` |
| domain status observed | `['NON_BADMINTON']` |
| frame nodes | 240 |
| **verdict** | **PASS** |

## What the perception stack actually did

The detectors are not silent on football. They fire, and the layer has to be safe anyway.

| signal | value |
|---|---|
| frames observed | 240 |
| court valid fraction | 0.0125 |
| shuttle detection fraction | 0.0875 |
| player visibility fraction | 0.9917 |

The shuttle detector produced boxes on a real fraction of football frames and the court model
validated on a few. **The layer is not safe because it disbelieved these detections — it
never inspects them for domain evidence at all.**

## Why court validity is not used to detect badminton

Measured, not assumed: the football control validated its court on
0.0125 of frames, and real 1080p broadcast badminton
(`video1_kff`) validated on **2%** in the rally work. A signal that ranks real badminton
barely above football cannot decide the question. The domain is therefore **declared** in
configuration and never inferred from court validity, racket detections, shuttle detections,
player movement or the filename. There is no `assume_badminton` escape — the key is refused
by name.

## What was withheld

| claim | status |
|---|---|
| badminton court distances / speeds | `UNAVAILABLE` |
| rally truth | `UNAVAILABLE` (rally layer disabled) |
| score, winner | `UNAVAILABLE` (no validated rally outcome) |
| tactical conclusions | `UNAVAILABLE` (no validated shot semantics) |
| player performance interpretation | `NOT_COMPARABLE` |

**Badminton metrics carrying a value: `[]`**
**Validated match claims: 0**
**Forbidden keys found: `[]`**

## Evidence preservation

The layer was **not** forced to emit zeros. Generic observation statistics — frame counts,
track counts, visibility, detection fractions — are permitted on non-badminton input and are
reported above with their real values. Everything badminton-specific is `UNAVAILABLE` with a
named cause, which is a different and more honest state than `0`.

Measurement status distribution on this clip:
`{'measured_count': 38, 'missing_count': 0, 'unavailable_count': 22, 'ambiguous_count': 0, 'not_validated_count': 0, 'not_comparable_count': 1, 'total_metrics': 61}`
