# Match analytics — failure analysis

MATCH_ANALYTICS_ACCURACY: **NOT_MEASURED**. Everything below is about how the layer
*degrades*, not about whether any aggregate it produces is right.

## How this layer is allowed to fail

It is the top of the stack and strictly read-only. It cannot delete a detection, cannot
change a track, cannot alter a threshold and cannot enable anything upstream. The worst a
bug in it can do is produce a wrong match record or no match record, which is why `observe`
converts its own exceptions into a structured node rather than propagating.

**One exception is deliberately not degraded.** `MatchScopeError` — a record or a player
aggregate from another video — propagates past the pipeline's `_guard`. Absorbing it would
build one match record out of two videos under a single `analysis_id`, and player identity
is local to a video so the tracks could not be reconciled even in principle.

## Injected failures (30 probes)

| probe | degraded safely | status | leading reason codes |
|---|---|---|---|
| `missing player tracks` | yes | - | A_WINNER_REQUIRES_A_SCORE_AND_NO_SCORE_EXISTS, CONTACT_ATTRIBUTION_IS_NOT_VALIDATED_SO_NO_PER_PLAYER_CONTACT_COUNT_EXISTS |
| `duplicate player IDs in one frame` | yes | OBSERVING | DUPLICATE_LOCAL_TRACK_ID_WITHIN_ONE_FRAME_WAS_REFUSED |
| `foreign video ID` | yes | refused: MatchScopeError | - |
| `cross-video player aggregation attempt` | yes | refused: MatchScopeError | - |
| `invalid FPS` | yes | - | A_WINNER_REQUIRES_A_SCORE_AND_NO_SCORE_EXISTS, CONTACT_ATTRIBUTION_IS_NOT_VALIDATED_SO_NO_PER_PLAYER_CONTACT_COUNT_EXISTS |
| `zero FPS` | yes | - | A_WINNER_REQUIRES_A_SCORE_AND_NO_SCORE_EXISTS, CONTACT_ATTRIBUTION_IS_NOT_VALIDATED_SO_NO_PER_PLAYER_CONTACT_COUNT_EXISTS |
| `timestamp regression` | yes | OBSERVING | TIMESTAMP_WENT_BACKWARDS_AND_THE_FRAME_WAS_REFUSED |
| `frame gaps` | yes | - | A_WINNER_REQUIRES_A_SCORE_AND_NO_SCORE_EXISTS, CONTACT_ATTRIBUTION_IS_NOT_VALIDATED_SO_NO_PER_PLAYER_CONTACT_COUNT_EXISTS |
| `invalid court` | yes | - | A_WINNER_REQUIRES_A_SCORE_AND_NO_SCORE_EXISTS, CONTACT_ATTRIBUTION_IS_NOT_VALIDATED_SO_NO_PER_PLAYER_CONTACT_COUNT_EXISTS |
| `invalid homography with a valid court` | yes | - | A_WINNER_REQUIRES_A_SCORE_AND_NO_SCORE_EXISTS, CONTACT_ATTRIBUTION_IS_NOT_VALIDATED_SO_NO_PER_PLAYER_CONTACT_COUNT_EXISTS |
| `NaN coordinates` | yes | OBSERVING | A_DEGENERATE_OR_INVALID_BOUNDING_BOX_WAS_DISCARDED |
| `Infinity timestamp` | yes | OBSERVING | NO_USABLE_TIMESTAMP_ON_THIS_FRAME |
| `NaN timestamp` | yes | OBSERVING | NO_USABLE_TIMESTAMP_ON_THIS_FRAME |
| `missing timestamp` | yes | OBSERVING | NO_USABLE_TIMESTAMP_ON_THIS_FRAME |
| `missing rally records` | yes | - | A_WINNER_REQUIRES_A_SCORE_AND_NO_SCORE_EXISTS, CONTACT_ATTRIBUTION_IS_NOT_VALIDATED_SO_NO_PER_PLAYER_CONTACT_COUNT_EXISTS |
| `duplicate rally IDs` | yes | OBSERVING | A_RALLY_ID_REAPPEARED_AFTER_ITS_CANDIDATE_CLOSED |
| `overlapping rally candidates` | yes | - | A_WINNER_REQUIRES_A_SCORE_AND_NO_SCORE_EXISTS, CONTACT_ATTRIBUTION_IS_NOT_VALIDATED_SO_NO_PER_PLAYER_CONTACT_COUNT_EXISTS |
| `disabled upstream layer` | yes | - | A_WINNER_REQUIRES_A_SCORE_AND_NO_SCORE_EXISTS, CONTACT_ATTRIBUTION_IS_NOT_VALIDATED_SO_NO_PER_PLAYER_CONTACT_COUNT_EXISTS |
| `malformed upstream status` | yes | OBSERVING | AN_UPSTREAM_STATUS_VALUE_WAS_NOT_RECOGNISED_AND_WAS_NOT_COERCED |
| `stale track` | yes | - | A_WINNER_REQUIRES_A_SCORE_AND_NO_SCORE_EXISTS, CONTACT_ATTRIBUTION_IS_NOT_VALIDATED_SO_NO_PER_PLAYER_CONTACT_COUNT_EXISTS |
| `non-badminton declaration` | yes | - | A_WINNER_REQUIRES_A_SCORE_AND_NO_SCORE_EXISTS, CONTACT_ATTRIBUTION_IS_NOT_VALIDATED_SO_NO_PER_PLAYER_CONTACT_COUNT_EXISTS |
| `undeclared domain` | yes | - | A_WINNER_REQUIRES_A_SCORE_AND_NO_SCORE_EXISTS, BADMINTON_DOMAIN_WAS_NOT_DECLARED_SO_BADMINTON_METRICS_ARE_WITHHELD |
| `missing provenance inputs` | yes | - | A_WINNER_REQUIRES_A_SCORE_AND_NO_SCORE_EXISTS, CONTACT_ATTRIBUTION_IS_NOT_VALIDATED_SO_NO_PER_PLAYER_CONTACT_COUNT_EXISTS |
| `duplicate frame index` | yes | OBSERVING | DUPLICATE_FRAME_INDEX_WAS_REFUSED |
| `out-of-order frame` | yes | OBSERVING | FRAME_ARRIVED_OUT_OF_ORDER_AND_WAS_REFUSED |
| `empty record` | yes | OBSERVING | A_NON_FINITE_INPUT_WAS_DISCARDED |
| `component raises` | yes | UNAVAILABLE | MATCH_ANALYTICS_COMPONENT_FAILED |
| `disabled layer` | yes | UNAVAILABLE | MATCH_ANALYTICS_DISABLED |
| `numeric value under UNAVAILABLE` | yes | refused: SchemaError | - |
| `track map overflow` | yes | - | A_WINNER_REQUIRES_A_SCORE_AND_NO_SCORE_EXISTS, CONTACT_ATTRIBUTION_IS_NOT_VALIDATED_SO_NO_PER_PLAYER_CONTACT_COUNT_EXISTS |

Verdict: **PASS** · unsafe: `[]`

## Configuration escapes (21 attempts)

| attempt | outcome |
|---|---|
| `mode: production` | REFUSED |
| `action: emit` | REFUSED |
| `action: promote` | REFUSED |
| `action: score_match` | REFUSED |
| `action: declare_winner` | REFUSED |
| `assume_badminton` | REFUSED |
| `infer_domain` | REFUSED |
| `override flag` | REFUSED |
| `cross_video_merge` | REFUSED |
| `sport without declared` | REFUSED |
| `declared without sport` | REFUSED |
| `NaN cap` | REFUSED |
| `Infinity cap` | REFUSED |
| `bool as number` | REFUSED |
| `negative cap` | REFUSED |
| `zero cap` | REFUSED |
| `invalid schema version` | REFUSED |
| `invalid policy version` | REFUSED |
| `unknown key` | REFUSED |
| `mismatched config digest` | REFUSED |
| `checkpoint mismatch` | REFUSED |

All refused: **True**

## The failure modes that matter most

**1. A numeric value coexisting with a non-MEASURED status.** This is the failure that would
do the most damage, because a zero reads as a measurement and this layer's numbers look like
match statistics. It is prevented at construction — `metric()` raises — and re-checked in the
schema at the serialisation boundary. Both are tested with a deliberately forged record.

**2. `UNAVAILABLE` silently becoming zero.** "The rally layer did not run" and "there were no
rallies" are different facts. Under the shipped configuration every rally, movement, contact,
attribution and shot cell is `UNAVAILABLE` with a named cause — never `0`.

**3. A rally candidate becoming a rally.** The count is published as
`rally_candidate_count`, carries a note saying boundary accuracy is NOT_MEASURED, and the
rally layer's own status vocabulary is passed through unchanged. There is no field called
`rally_count`.

**4. A closed rally candidate being reopened by id.** Found by test, not by review: closing a
candidate marked it closed but left it in the map, so a later frame carrying the same id was
appended to it — merging two separated intervals into one. The lookup now refuses a closed
id and counts it as a duplicate rather than absorbing it.

**5. Aggregation laundering uncertainty.** "17 rally candidates, mean duration 4.2 s" reads
like a match summary. Every aggregate therefore carries its upstream component's own status
in its provenance, and `upstream_status_propagation` states the chain explicitly rather than
leaving a reader to infer it from an absence.

**6. A truncated summary claiming to cover the whole match.** Both maps are capped. In the
soak, 7746 tracks and 7 rally candidates
were evicted from 54000 frames; the duration sample records
`samples_dropped` and sets `sample_is_truncated`, so a distribution over a partial sample
cannot be mistaken for one over the video.
