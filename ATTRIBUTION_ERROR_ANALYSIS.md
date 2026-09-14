# ATTRIBUTION ERROR ANALYSIS

**Status: EMPTY_NO_FROZEN_EVALUATION**

the frozen evaluation was refused, so there are no frozen predictions to classify. The taxonomy and the classifier exist and are exercised by tests; they have no input.

## Taxonomy

`WRONG_PLAYER` · `WRONG_RACKET` · `FALSE_RACKET_DETECTION` · `RACKET_CONFOUNDER` · `MULTIPLE_PLAYERS` · `MULTIPLE_RACKETS` · `OCCLUSION` · `PREDICTED_TRACK` · `TRACK_FRAGMENTATION` · `STALE_OWNERSHIP` · `RECOVERED_PLAYER_POLICY` · `POSE_UNAVAILABLE` · `SHUTTLE_FALSE_POSITIVE` · `CONTACT_EVENT_ERROR` · `AMBIGUOUS_EVIDENCE` · `UNAVAILABLE_EVIDENCE` · `OTHER`

Every item links `event_id`, `clip_id`, `session_id`, `ground_truth`, `prediction`, `reason` and `failure_family`.


## Carried forward from the contaminated development corpus

These are real failures on real footage. They are **not** evidence about the independent corpus and are listed so the eventual frozen evaluation knows what to look for.

| family | finding |
|---|---|
| `FALSE_RACKET_DETECTION` | a racket detector false positive on a plastic drinks bottle was attributed to the player holding it |
| `WRONG_PLAYER` | one doubles partner's racket named for the other |
| `RECOVERED_PLAYER_POLICY` | 3 of 5 misses came from allow_recovered_players: false |
