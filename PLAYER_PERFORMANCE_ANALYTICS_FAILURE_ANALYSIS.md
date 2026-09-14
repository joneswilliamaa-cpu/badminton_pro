# Player performance analytics — failure analysis

METRIC_CORRECTNESS: **NOT_MEASURED**. Everything below is about how the layer *degrades*,
not about whether any number it produces is right.

## How this layer is allowed to fail

It is a downstream, read-only analytics layer. It cannot delete a detection, cannot change
a track, cannot alter a threshold and cannot enable anything upstream. The worst a bug in
it can do is produce a wrong analytics record or no analytics record — which bounds the
blast radius to the block it owns, and is why `observe` converts its own exceptions into a
structured node instead of propagating.

**One exception is deliberately not degraded.** `AnalyticsScopeError` — a record from
another video reaching a clip-scoped instance — propagates past the pipeline's `_guard`.
Absorbing it would pool two people under one analytics id, which is the exact failure the
identity contract exists to prevent. A bug must not be filed as a diagnostic.

## Injected failures (28 probes)

| probe | degraded safely | status | leading reason codes |
|---|---|---|---|
| `missing player detections` | yes | - | - |
| `duplicate detections in one frame` | yes | OBSERVED | DUPLICATE_LOCAL_TRACK_ID_WITHIN_ONE_FRAME_WAS_REFUSED |
| `invalid bounding box` | yes | OBSERVED | A_DEGENERATE_OR_INVALID_BOUNDING_BOX_WAS_DISCARDED |
| `bbox of the wrong shape` | yes | OBSERVED | A_DEGENERATE_OR_INVALID_BOUNDING_BOX_WAS_DISCARDED |
| `NaN coordinates` | yes | - | - |
| `Infinity coordinates` | yes | - | - |
| `NaN timestamp` | yes | OBSERVED | NO_USABLE_TIMESTAMP_ON_THIS_FRAME |
| `Infinity timestamp` | yes | OBSERVED | NO_USABLE_TIMESTAMP_ON_THIS_FRAME |
| `missing timestamp` | yes | OBSERVED | NO_USABLE_TIMESTAMP_ON_THIS_FRAME |
| `negative frame index` | yes | OBSERVED | A_NON_FINITE_INPUT_WAS_DISCARDED |
| `invalid fps` | yes | - | - |
| `zero fps` | yes | - | - |
| `out-of-order frames` | yes | OBSERVED | FRAME_ARRIVED_OUT_OF_ORDER_AND_WAS_REFUSED |
| `duplicate frame index` | yes | OBSERVED | DUPLICATE_FRAME_INDEX_REPLACED_THE_PREVIOUS_OBSERVATION |
| `court invalid throughout` | yes | - | - |
| `court key missing` | yes | OBSERVED | COURT_GEOMETRY_WAS_NOT_VALID_ON_ANY_OBSERVED_FRAME |
| `player track disappears` | yes | - | - |
| `player track reappears after a long gap` | yes | - | - |
| `predicted-only player` | yes | - | - |
| `pose missing` | yes | - | - |
| `shuttle and racket absent` | yes | - | - |
| `experimental layers unavailable` | yes | - | - |
| `conflicting identity scopes` | yes | refused: AnalyticsScopeError | - |
| `cross-video player merge attempt` | yes | refused: AnalyticsScopeError | - |
| `non-badminton input` | yes | - | - |
| `empty record` | yes | OBSERVED | A_NON_FINITE_INPUT_WAS_DISCARDED |
| `component raises` | yes | UNAVAILABLE | PLAYER_PERFORMANCE_ANALYTICS_COMPONENT_FAILED |
| `disabled layer` | yes | UNAVAILABLE | PLAYER_PERFORMANCE_ANALYTICS_DISABLED |

Verdict: **PASS**, unsafe probes: `[]`

## Configuration escapes (16 attempts)

| attempt | outcome |
|---|---|
| `mode: production` | REFUSED |
| `action: emit` | REFUSED |
| `emit + production` | REFUSED |
| `NaN threshold` | REFUSED |
| `Infinity threshold` | REFUSED |
| `bool as number` | REFUSED |
| `negative threshold` | REFUSED |
| `invalid schema version` | REFUSED |
| `unknown evidence status` | REFUSED |
| `global identity aggregation` | REFUSED |
| `cross-video merge` | REFUSED |
| `override flag` | REFUSED |
| `assume badminton` | REFUSED |
| `partial intensity thresholds` | REFUSED |
| `zero player cap` | REFUSED |
| `unknown key` | REFUSED |

All refused: **True**

## The failure modes that matter most

**1. An unavailable metric carrying a zero.** This is the failure that would do the most
damage, because a zero reads as a measurement. It is prevented at construction: `metric()`
raises if asked to build a cell with a value under `MISSING`, `UNAVAILABLE`, `AMBIGUOUS` or
`NOT_VALIDATED`, and the schema re-checks it at the serialisation boundary. Both layers are
tested with a deliberately forged record.

**2. A candidate count read as a player statistic.** `contact_event_candidates` is
`UNAVAILABLE` — not `0` — because the contact layer is disabled, and "we did not look" is
not "there was nothing". `confirmed_player_contact_count` carries a hard invariant: it can
never hold a number while contact attribution is unvalidated, and a forged one is refused.

**3. Court metrics on non-badminton input.** The domain is declared, never inferred, so a
football clip whose court model happens to fit on a few frames cannot publish a coverage
map. The schema independently refuses court values when badminton semantics are not
permitted, so a caller who bypasses the layer still cannot emit them.

**4. A single-sample peak read as athletic performance.** Measured on real footage: the
peak court speed reached **46.3 m/s**, roughly 3.7× the fastest speed any human has been
recorded running. The sample is kept — discarding it would mean inventing a plausibility
threshold fitted to this dataset — and counted, so the artifact is visible next to the
number it corrupts.

**5. A truncated analytics set claiming to be complete.** The player map is capped. Under
the soak's churn workload 10616 tracks were evicted from
54000 frames, leaving 64 in the final set. That is
the cap working, and it is reported in `evicted_players` rather than left to be inferred
from a suspiciously short record list.
