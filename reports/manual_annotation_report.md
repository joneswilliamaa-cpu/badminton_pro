# Manual annotation report

Taxonomy version `production_9_class_v1` — nine frozen classes.

## Progress

| metric | value |
|---|---|
| Candidates in queue | **0** |
| Annotated | **0** |
| Remaining | **0** |
| Annotation records on disk | 0 |
| Completion rate | **Unavailable** |

> undefined rather than 0.0 or 1.0: there is nothing in the queue to complete

## Review states

| state | count | enters production |
|---|---|---|
| APPROVED | 0 | yes, if all four export conditions hold |
| UNCERTAIN | 0 | **no** |
| NOT_A_STROKE | 0 | **no** |
| INSUFFICIENT_EVIDENCE | 0 | **no** |

## Per class (APPROVED only)

| class | display | count | share of approved |
|---|---|---|---|
| `smash` | Smash | 0 | — |
| `drop` | Drop | 0 | — |
| `clear` | Clear | 0 | — |
| `drive` | Drive | 0 | — |
| `lift` | Lift | 0 | — |
| `net_shot` | Net Shot | 0 | — |
| `high_serve` | High Serve | 0 | — |
| `flick_serve` | Flick Serve | 0 | — |
| `low_serve` | Low Serve | 0 | — |

## Integrity

| check | result |
|---|---|
| annotation records total | 0 |
| current revisions | 0 |
| superseded revisions retained | 0 |
| invalid records | **0** |
| taxonomy violations | **0** |
| duplicate (sample_id, revision) | **0** |

> A sample_id appearing more than once across revisions is expected - a correction appends. Only a repeated (sample_id, revision) pair is a defect.

## Candidate intake

Source read: `E:\badmitnton\data\production\manifest\production_manifest.jsonl`

- rows read: **75,799**
- with a constructible 31-frame window: **16,751**
- **admitted to the queue: 0**
- refused: 75,799

| refusal reason | candidates |
|---|---|
| `temporal_window_not_constructible` | 59,048 |
| `no video_sha256` | 59,048 |
| `license_status=REVIEW_REQUIRED` | 57,141 |
| `license_status=LICENSE_BLOCKED` | 16,751 |
| `no contact_frame` | 4,785 |
| `license_status=LICENSE_UNKNOWN` | 1,907 |

> 75799 candidate row(s) were read and 16751 have a constructible 31-frame window, but none was admitted. The refusal counts above say why. An empty queue here means 'nothing is eligible to annotate', not 'no candidates exist'.

## Export preview

- would export: **0** rows to `data/production/manifest/annotated_production_manifest.jsonl`
- manifest written: False
- reason: nothing qualified, so no manifest file was written. An empty annotated_production_manifest.jsonl would read as a shipped dataset.

Review states never exported: UNCERTAIN, NOT_A_STROKE, INSUFFICIENT_EVIDENCE.

## Taxonomy version

> The brief's example showed 'production_9class_v1'. The value in use across config/stroke_taxonomy.dataset.json and all 75,799 manifest rows is 'production_9_class_v1'. The existing string is authoritative; a second spelling would be a second taxonomy version for one taxonomy.

