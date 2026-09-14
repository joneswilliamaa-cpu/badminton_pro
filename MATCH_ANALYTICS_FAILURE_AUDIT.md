# Match analytics — failure and lifecycle audit

MATCH_ANALYTICS_ACCURACY: **NOT_MEASURED**. This audit covers structural safety only.

## Closed-rally lifecycle (11 scenarios)

| scenario | result |
|---|---|
| 1. rally candidate closes normally | PASS |
| 2. reused rally id after close is refused | PASS |
| 3. late frame cannot extend a closed rally | PASS |
| 4. duplicate frame id refused, not accumulated | PASS |
| 5. out-of-order frame refused | PASS |
| 6. finalize twice is byte-identical | PASS |
| 7. finalize closes an active candidate | PASS |
| 8. two matches share no mutable state | PASS |
| 9. stale id cannot merge separated intervals | PASS |
| 10. closed candidate accepts no new observation | PASS |
| 11. integration: reuse refused through the record path | PASS |

| metric | value | required |
|---|---|---|
| closed rally reuse attempts | 5 | — |
| rejected reuse attempts | 5 | all |
| **accidental merges** | **0** | **0** |
| **id reuse violations** | **0** | **0** |
| duplicate ids | COUNTED_NEVER_ABSORBED | counted |

Regression test present: `test_40_a_reused_rally_id_is_refused_not_merged` —
**True**

**Verdict: PASS**

### Two bugs of the same family, both found by measurement

**First** (fixed before this validation): closing a rally candidate marked it closed but left
it addressable in the active map, so a later frame with the same id appended to it.

**Second** (found by scenario 9 of this audit): an open candidate was closed only when a
*different* id arrived. An id returning after a silence therefore extended the original
interval — a fixture with two 20-frame intervals separated by 40 silent frames produced a
single **2.63 s** candidate instead of two of **0.63 s**, and nothing counted it. Two fixes:
a rally node carrying no id now closes the open candidate (the rally layer explicitly saying
none is open), and an id re-observed after a break in its own reporting is refused as a
duplicate.

Both are tested at the unit level and through the full record path, because the first bug
lived in the lookup rather than in the state machine and a state-machine-only test would have
missed it.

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

## Fail-closed behaviour

When the layer cannot make a safe decision it: does not mutate an upstream field, does not
fabricate a zero, does not publish a validated conclusion, preserves the original pipeline
record, and emits only a diagnostic status. The one exception that is deliberately **not**
degraded is `MatchScopeError` — a record or player aggregate from another video — because
absorbing it would build one match record out of two videos.

## Evidence audit

61 fields audited across the shipped and evidence-complete
configurations. Numeric values under a non-`MEASURED` status:
**0**.
All forbidden semantic upgrades refused: **True**.
