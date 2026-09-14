# EXPERIMENTAL_FULL_STACK — enablement report

```
EXPERIMENTAL_FULL_STACK:
    IMPLEMENTED
    END_TO_END_EXECUTABLE
    READY_FOR_MEASUREMENT

PRODUCTION:
    DO_NOT_SHIP_ENABLED

PROMOTION_POLICY:
    REFUSED_NOT_LOCKED

ACCURACY:
    NOT_MEASURED
```

## 1. Production decision

The nine downstream layers now execute end to end on real badminton footage, in dependency
order, under one explicit non-default mode. **Not one of them became validated by running.**
`READY_FOR_MEASUREMENT`, `VALIDATED` and `PROMOTED` are three different things and the
distance between the first and the second is unchanged by this work.

## 2. Component status

| layer | experimental | production | output status | semantic status | validation |
|---|---|---|---|---|---|
| `contact_detection` | yes | no | `NOT_VALIDATED` | `NOT_VALIDATED` | READY_FOR_MEASUREMENT |
| `contact_event_segmentation` | yes | no | `NOT_VALIDATED` | `NOT_VALIDATED` | READY_FOR_MEASUREMENT |
| `player_racket_attribution` | yes | no | `NOT_VALIDATED` | `NOT_VALIDATED` | READY_FOR_MEASUREMENT |
| `contact_event_attribution` | yes | no | `NOT_VALIDATED` | `NOT_VALIDATED` | READY_FOR_MEASUREMENT |
| `shot_feature_extraction` | yes | no | `MEASURED` | `NOT_VALIDATED` | READY_FOR_MEASUREMENT |
| `shot_classification` | yes | no | `NOT_VALIDATED` | `NOT_VALIDATED` | READY_FOR_MEASUREMENT |
| `rally_segmentation` | yes | no | `NOT_VALIDATED` | `NOT_VALIDATED` | READY_FOR_MEASUREMENT |
| `player_performance_analytics` | yes | no | `MEASURED` | `NOT_VALIDATED` | READY_FOR_MEASUREMENT |
| `match_analytics` | yes | no | `NOT_VALIDATED` | `NOT_VALIDATED` | READY_FOR_MEASUREMENT |

`output status` says the arithmetic ran on real inputs. `semantic status` says whether the
result means anything about badminton. **Shot feature extraction is `MEASURED` and
`NOT_VALIDATED` at the same time**, and collapsing those two is precisely how a full-stack
run starts sounding validated.

## 3. Test results

`before: 1996` · `new: 62` ·
`after: 2058` · `failures: 0` ·
modules: 35

No existing test was modified or weakened.

## 4. ARM A / B / C

| clip | state | frames | A ≡ B | production fields changed | experimental keys | rallies / contacts / players |
|---|---|---|---|---|---|---|
| `video2_edwin` | PASS | 480 | True | 0 | 9 | 3 / 12 / 5 |
| `video1_kff` | PASS | 240 | True | 0 | 9 | 4 / 0 / 8 |
| `video4_allindia` | PASS | 240 | True | 0 | 9 | 1 / 2 / 6 |
| `video21_amateur` | PASS | 240 | True | 0 | 9 | 3 / 0 / 8 |

- Permitted namespaces: `['experimental_analytics', 'experimental_player_analytics', 'experimental_match_analytics']`
- **Verdict: PASS**

A ≡ B is a raw comparison of the serialized records: no normalisation, no sorting, no field
removal. ARM C is checked for changed production fields, changed player-id sequences and
changed detector outputs **separately**, because this stack sits downstream of tracking and
detection and the strongest statement it can make is that neither moved.

## 5. End-to-end coverage

| | |
|---|---|
| clip | `video2_edwin` |
| frames | 480 |
| pipeline mode | `experimental_full_stack` |
| layers executed | 9 / 9 |
| layers not executed | `[]` |
| schema errors | 0 |
| component failures | `{}` |
| config digest unchanged | True |
| checkpoints unchanged | True |

## 6. Experimental output counts

`{'contact_candidate': 480, 'contact_event': 480, 'contact_event_attribution': 480, 'match_analytics': 480, 'player_performance_analytics': 480, 'rally': 480, 'shot_classification': 480, 'shot_features': 480}`

distinct rally candidates: **3** ·
player records: **5** ·
match record sections: **24**

## 7. Evidence status distribution

`{'contact_candidate:AMBIGUOUS': 4, 'contact_candidate:CANDIDATE': 2, 'contact_candidate:NONE': 473, 'contact_candidate:REJECTED': 1, 'contact_event:CONTACT_EVENT_AMBIGUOUS': 7, 'contact_event:CONTACT_EVENT_CANDIDATE': 1, 'contact_event:CONTACT_EVENT_REJECTED': 4, 'contact_event:NONE': 468, 'contact_event_attribution:AMBIGUOUS': 1, 'contact_event_attribution:UNAVAILABLE': 479, 'match_analytics:OBSERVING': 480, 'player_performance_analytics:OBSERVED': 480, 'rally:NO_RALLY': 74, 'rally:RALLY_CANDIDATE': 150, 'rally:RALLY_OBSERVATION': 256, 'shot_classification:CANDIDATE': 1, 'shot_classification:UNAVAILABLE': 479, 'shot_features:PARTIAL': 1, 'shot_features:UNAVAILABLE': 479}`

## 8. Production field mutation

**True** config unchanged ·
**True** checkpoints unchanged ·
existing fields changed across all ARM C clips:
`[0, 0, 0, 0]`

## 9. Determinism

| check | result |
|---|---|
| full stack, 90 frames | identical |
| with dropouts | identical |
| court invalid | identical |
| single player | identical |
| with pose | identical |
| rally ids over the run | identical |
| contact event ids | identical |
| evidence envelope | identical |
| analytics evidence artefact | identical |
| dependency graph | identical |

Compared with `json.dumps` **without** `sort_keys`. **Verdict: PASS**

## 10. Memory / soak

54000 frames.

| | |
|---|---|
| rallies opened / closed | 271 / 271 |
| rally ids reused | 0 |
| duplicate rally ids | 0 |
| retained observations / cap | 300 / 300 |
| player analytics bounded | True |
| match rallies bounded | True |
| NaN / Infinity | True |
| RSS drift | 8.789 MB |

| frames | drift MB | rallies |
|---|---|---|
| 54000 | 7.496 | 271 |
| 108000 | 2.309 | 541 |
| 216000 | 1.684 | 1081 |

Drift **falls** as the run lengthens, which is the strongest available evidence of a bounded
working set rather than a leak. **Verdict: PASS**

## 11. Performance

| layer | cost |
|---|---|
| `contact_detection` | 0.04674 ms/frame |
| `contact_event_segmentation` | 0.05168 ms/frame |
| `rally_segmentation` | 0.02585 ms/frame |
| `player_performance_analytics` | 0.01144 ms/frame |
| `match_analytics` | 0.00479 ms/frame |
| `shot_feature_extraction` | 0.002 ms/event |
| `shot_classification` | 0.027 ms/event |

**Full stack: 0.12543 ms/frame** ·
finalize 0.3602 ms/match · VRAM 0 MB

The per-layer rows are each timed on their own clock over the same frames, so they do **not**
sum to the full-stack row — the segmentation row includes a contact pass to feed it. The
full-stack figure is the one to quote. No end-to-end FPS claim is made in either direction.

## 12. Negative control

| | |
|---|---|
| clip | `video21_amateur` |
| domain declared | `football` |
| frames | 240 |
| experimental candidates observed | `{'match_analytics:OBSERVING': 240, 'player_performance_analytics:OBSERVED': 240, 'rally:RALLY_CANDIDATE': 18, 'rally:RALLY_OBSERVATION': 139}` |
| distinct rally candidates | 3 |
| **validated claims emitted** | **0** |
| **badminton court metrics with a value** | `[]` |
| **match interpretation claims** | `[]` |
| verdict | **PASS** |

Experimental **candidates** on football footage are reported, not suppressed. The upstream
detectors do fire on this clip; the stack is safe because nothing turns a detection into a
validated claim, not because the detectors went quiet.

## 13. Failure injection

25 probes · unsafe: `[]` ·
**verdict: PASS**

One real gap was found and fixed by this stage: `build_analytics_evidence` accepted an empty
provenance block. An artefact nobody can trace back to a configuration and a set of
checkpoints is a claim, not evidence, so provenance completeness is now enforced.

## 14. Provenance

Every declared parameter is stamped `DECLARED_FOR_MEASUREMENT_NOT_CALIBRATED`. **No metric
this stack produces is independent of the footage it ran on**: the shuttle detector was
tuned on 5 of the 7 clips here and the cut detector on 2, and every layer consumes one or
both. A first-node audit reports zero contamination; resolved transitively it is total.

Full detail in `EXPERIMENTAL_FULL_STACK_PROVENANCE.json`. No previous provenance artefact
was rewritten.

## 15. Remaining validation blockers

1. No independent ground truth for contact, attribution, shot, rally or match.
2. No clip- or session-disjoint evaluation split — 2 of 7 clips are uncontaminated once
   parameter provenance is resolved transitively.
3. No predeclared acceptance criteria for any layer.
4. No locked promotion policy for any layer.
5. No frozen evaluation has been opened for any layer.
6. Every parameter that makes the stack run is uncalibrated.

**Exact next action:** annotate contact events and rally intervals on real match footage with
two independent reviewers, and have an authority declare the matching tolerances *before* any
evaluation. The stack now runs end to end, so what remains is annotation and authority — not
engineering.
