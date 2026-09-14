# BFMD ↔ Project Contact-Event Recall Audit

Phase 18B. Generated 2026-09-12T01:39:33.508776+00:00.

```
SHOTS AUDITED                22   (SAMPLE — rallies processed at audit time)
MATCHED                      10
PROJECT_EVENT_AMBIGUOUS      5
TEMPORAL_MISMATCH            5
NO_NEARBY_PROJECT_EVENT      2
DOMINANT BOTTLENECK          CONTACT_EVENT
FIT_CALLS                    0
```

---

## The number that prompted this phase was wrong

Phase 18 reported **4 of 104** BFMD shots matching a project contact event. That figure
was an artefact of the harness, not a property of either layer.

`analyse_video.py` derives its session id from the **video's content**, so every rally of
a match wrote the same `upload_<digest>.jsonl`. Moving them under their original names let
each rally overwrite the previous one. Only the last rally's records survived, every
checkpoint pointed at that one file, and the corpus read as N copies of a single rally —
44 "events" sitting on one frame.

```
OBSERVED    events per match before the fix   44 events across 1 distinct peak frame
OBSERVED    events per match after the fix    14 events across 14 distinct peak frames
```

Every pre-fix rally result was discarded rather than salvaged: with the records
overwritten there was nothing to salvage. `duplicate_event_audit` now reports
**0 frames carrying more than one
event**, and a test fails if that changes.

## OBSERVED FACT — the correspondence

```
BFMD shots in processed windows      22
reached a project contact candidate  10
nearest event was AMBIGUOUS          5
no project event within the window   7
```

```
CONTACT retention                 0.4545
FEATURE retention given contact   1.0
```

### The bottleneck is the contact event, and it is measured rather than argued

```
loss at the contact stage    0.5455
loss at the feature stage    0.0
```

**Every BFMD shot that reaches a project contact event gets a feature vector.** The
feature layer is not losing anything. What limits the corpus is whether the project's
detector graded a contact at that moment at all.

## OBSERVED FACT — temporal distance

```
{
 "2": 2,
 "11-15": 2,
 "4": 3,
 "0": 3,
 "1": 3,
 "16-30": 3,
 "6-10": 1,
 "3": 1,
 ">30": 2,
 "none": 2
}

median |Δ|   4.0 frames
mean |Δ|     13.5
p90 |Δ|      29
max |Δ|      87

signed median -1.0   signed mean -4.7
side counts   {'BOTH': 14, 'BEFORE': 5, 'AFTER': 1, 'NONE': 2}
```

### No systematic offset

```
verdict   NO_SYSTEMATIC_OFFSET_DETECTED
rule      abs(mean) > 3 and abs(median) > 3 frames
```

The signed median is -1.0 frames — the misses are **jitter around
zero, not a constant shift**. Had there been a consistent offset it would have suggested
a synchronisation or definitional difference, and the audit still would not have corrected
it:

> No frame is shifted on this evidence. A consistent offset may be a synchronisation difference or a definitional one - where a corpus marks the moment of contact versus where a detector's support peaks - and telling those apart needs independent validation this audit does not have.

## OBSERVED FACT — per class

| CLASS | SHOTS | CAND NEARBY | MATCHED | AMBIGUOUS | REJECTED | UNMATCHED |
|---|---|---|---|---|---|---|
| clear    |     3 |        3 |       1 |         0 |        0 |         2 |
| drop     |     2 |        2 |       0 |         0 |        0 |         2 |
| smash    |     1 |        0 |       0 |         0 |        0 |         1 |
| drive    |     0 |        0 |       0 |         0 |        0 |         0 |
| lift     |     4 |        3 |       3 |         1 |        0 |         0 |
| net_shot |     6 |        3 |       3 |         3 |        0 |         0 |

`block` is reported separately at 1 shots and is not mapped
to DEFENCE. `DEFENCE = NOT_ESTABLISHED`.

## OBSERVED FACT — per match

| MATCH | SHOTS | EVENTS | MATCHED | AMBIGUOUS | UNMATCHED | RATE |
|---|---|---|---|---|---|---|
| VICTOR-China-Open-2025-Chou-Tien-Chen-TPE-6-vs |    22 |     14 |      10 |         5 |         7 | 0.4545 |

These rates describe the rallies actually processed in these matches. They are not projected onto unprocessed rallies or unprocessed matches.

MATCH_RATE is how often a BFMD annotation and a project contact candidate refer to the same moment. It says nothing about whether either is correct, and it is not a classifier score.

## The matched shots, in full

| LABEL | BFMD | PROJECT | Δ | STATUS | PLAYER | FEATURES |
|---|---|---|---|---|---|---|
| serve     |  11955 |  11953 |   -2 | CONTACT_EVENT_CANDIDAT | UNAVAILABLE  | 14 |
| net_shot  |  12393 |  12392 |   -1 | CONTACT_EVENT_CANDIDAT | ATTRIBUTED   | 19 |
| lift      |  12472 |  12472 |   +0 | CONTACT_EVENT_CANDIDAT | ATTRIBUTED   | 19 |
| clear     |  12514 |  12514 |   +0 | CONTACT_EVENT_CANDIDAT | AMBIGUOUS    | 14 |
| press     |  12532 |  12536 |   +4 | CONTACT_EVENT_CANDIDAT | ATTRIBUTED   | 19 |
| lift      |  12542 |  12536 |   -6 | CONTACT_EVENT_CANDIDAT | ATTRIBUTED   | 19 |
| net_shot  |  12615 |  12614 |   -1 | CONTACT_EVENT_CANDIDAT | AMBIGUOUS    | 14 |
| lift      |  12646 |  12644 |   -2 | CONTACT_EVENT_CANDIDAT | ATTRIBUTED   | 19 |
| serve     |  13078 |  13092 |  +14 | CONTACT_EVENT_CANDIDAT | UNAVAILABLE  | 14 |
| net_shot  |  13095 |  13092 |   -3 | CONTACT_EVENT_CANDIDAT | UNAVAILABLE  | 14 |

```
representativeness   SMALL_SAMPLE
matched n            10
```

At this sample size the matched set cannot be shown to be representative, and the verdict
says so rather than implying it is.

## HYPOTHESIS — what explains the rest

These are categories supported by evidence, not verdicts about which layer is right.
Nothing here concludes that BFMD is wrong, and nothing concludes the detector is wrong.

- **`PROJECT_EVENT_AMBIGUOUS` (5)** —
  a project event sits at the right moment but the project graded it AMBIGUOUS. It is not
  promoted, because the contact layer is the only thing entitled to grade a contact.
- **`TEMPORAL_MISMATCH` (5)** —
  a CANDIDATE exists but further away than the production window allows. The distance is
  reported; the window is not widened.
- **`NO_NEARBY_PROJECT_EVENT` (2)** —
  nothing within 90 frames.

`SEMANTIC_DIFFERENCE_POSSIBLE` is available as a category and is not claimed here: telling
a missed detection from a deliberate non-definition needs contact ground truth on shared
footage, which does not exist.

## Two windows, kept apart

```
production matching window   15 frames   (unchanged)
diagnostic window            90 frames   (report only)
```

The diagnostic span only decides what gets REPORTED as nearby. What counts as a match is still the production window, and this module cannot change it.

## FUTURE_INVESTIGATION — proposed, not implemented

- **FI-1** — Do AMBIGUOUS contact events near BFMD hits become CANDIDATE when a second player track is available? Attribution is UNAVAILABLE on most of them.  
  *Would require:* an attribution-layer investigation, independent of BFMD
- **FI-2** — Does the project's contact detector miss contacts that BFMD annotates, or does it decline to grade them? The two have different remedies and this audit cannot separate them without contact ground truth.  
  *Would require:* human contact annotation on a shared clip
- **FI-3** — Is a BFMD hit frame the moment of racket contact or the first frame of the shot? A definitional difference would show as a small consistent offset.  
  *Would require:* the BFMD authors' annotation protocol, or frame-level review

None of these was implemented in this phase, and none may be implemented to raise a BFMD
number: each would have to be justified on the project's own terms first.

## What was not changed

```
contact detector            unchanged
contact thresholds          unchanged
production matching window  unchanged
19-feature schema           stroke_feature_schema/1, 19 features, unchanged
contact events created      0
BFMD hits promoted          0
FIT_CALLS                   0
```
