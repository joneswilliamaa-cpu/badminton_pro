# ATTRIBUTION EVENT-LEVEL LEAKAGE AUDIT

**LEAKAGE_STATUS: CLEAN** · 121 events · 37 packets · 0 blocking findings

## Split hierarchy

`source/video > clip > rally/session > physical event > packet > frame. Frozen evaluation never splits below the clip.`

SESSION (>= CLIP). No event from one session may appear in both development and frozen.

## Findings

| type | count |
|---|---|
| `OVERLAPPING_TEMPORAL_WINDOW` | 56 |

## Events per session

| session | events |
|---|---|
| `session_001` | 16 |
| `session_002` | 11 |
| `session_003` | 12 |
| `session_004` | 12 |
| `session_005` | 14 |
| `session_006` | 6 |
| `session_007` | 16 |
| `session_008` | 15 |
| `session_009` | 7 |
| `session_010` | 12 |

Two events from one session are not independent draws: they share court, camera, lighting and players. Confidence intervals resample **sessions**.
