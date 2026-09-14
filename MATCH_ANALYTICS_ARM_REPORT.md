# Match analytics — ARM A/B/C report

MATCH_ANALYTICS_ACCURACY: **NOT_MEASURED**. This experiment measures disabled-mode
compatibility and observe-mode field isolation. It measures nothing about whether any
aggregate is correct.

## Arms

| arm | configuration |
|---|---|
| A | `match_analytics` block **absent** |
| B | block present, `enabled: false` |
| C | `enabled: true`, `mode: experimental`, `action: observe` |

ARM C enables **no** downstream production action: `action` accepts only `observe`, and
`emit` / `promote` / `score_match` / `declare_winner` are refused by name at config
resolution.

## Per-clip state

Every clip carries exactly one explicit state — PASS, FAILED, INCOMPLETE or NOT_RUN. None is
silently absent.

| clip | state | frames | A ≡ B | A/B differences | C fields changed | C new keys |
|---|---|---|---|---|---|---|
| `video2_edwin` | PASS | 480 | True | 0 | 0 | ['match_analytics'] |
| `video1_kff` | PASS | 240 | True | 0 | 0 | ['match_analytics'] |
| `video4_allindia` | PASS | 240 | True | 0 | 0 | ['match_analytics'] |
| `video21_amateur` | PASS | 240 | True | 0 | 0 | ['match_analytics'] |

- Failed arms: `[]`
- Clips run: 4 of 4
- **Verdict: PASS**

## A ≡ B comparison method

Raw serialized frame records, compared **without** `sort_keys`, without normalization and
without removing any field. Ordering, nested values, ids, provenance, statuses and metadata
all participate.

## ARM C isolation

Three things are compared **separately** from the byte diff, because this layer sits
downstream of tracking and detection and the strongest statement it can make is that neither
moved:

| check | required | result |
|---|---|---|
| existing production fields changed | 0 | [0, 0, 0, 0] |
| player / tracking id sequences changed | 0 | [0, 0, 0, 0] |
| detector outputs changed (shuttle, rackets, court) | 0 | [0, 0, 0, 0] |
| new system keys | `match_analytics` only | [['match_analytics'], ['match_analytics'], ['match_analytics'], ['match_analytics']] |

## Upstream isolation during ARM C

Verified against the **resolved runtime configuration**, not the YAML — a YAML inspection
would miss a layer enabled in code, which is the failure mode this check exists for.

| | before | after |
|---|---|---|
| resolved config digest | `821061ddb5a2897cc746240538896d66` | `821061ddb5a2897cc746240538896d66` |
| full config digest | `9af77b44cc4a77e60fb4195c75568a71` | `9af77b44cc4a77e60fb4195c75568a71` |

- Resolved config unchanged: **True**
- All checkpoints unchanged: **True**
- Shuttle threshold: **0.55** (unchanged: True)
- Upstream layers enabled: **`[]`**

Checkpoint hashes (SHA-256, first 32 hex):

- `court.checkpoint` — `13b1db3f245423f20001b1f2ab55e4ac` (56948651 bytes)
- `detector.weights` — `3da646f94f979b8d10a4881f8c55fec6` (131611795 bytes)
- `racket.weights` — `94ce5838f36a5d5a5cef4e7332ff3f10` (135866643 bytes)
- `shuttle.weights` — `f26ba4eb87d5a1f44728396a0f324e3c` (134093907 bytes)

## What the ARM does NOT show

Rally segmentation and player performance analytics are **disabled** in every arm, so ARM C
produces a record whose rally, movement, contact, attribution and shot sections are all
`UNAVAILABLE`. That is the shipped pipeline's honest state. A separate
`--evidence-complete` diagnostic exercises those aggregation paths and is excluded from this
verdict: `True`.
