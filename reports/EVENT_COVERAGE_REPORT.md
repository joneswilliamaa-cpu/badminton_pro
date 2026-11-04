# Event coverage

Layer A of the canonical representation. Computed from the manifest.

| event | records | datasets | technically ready | stroke class carried |
|---|---|---|---|---|
| `CONTACT` | 102259 | ShuttleSet22 41798, ShuttleSet 34059, BFMD 15833, BadmintonDB 8869, S2 1700 | 28384 | 72395 |
| `SERVE` | 8062 | ShuttleSet22 3657, ShuttleSet 2424, BFMD 918, BadmintonDB 856, S2 207 | 1205 | 4415 |
| `BOUNCE` | 1556 | BFMD 1556 | 0 | 0 |
| `NET_CONTACT` | 419 | BFMD 419 | 0 | 0 |
| `RALLY_START` | 1688 | BFMD 1688 | 0 | 0 |
| `RALLY_END` | 1688 | BFMD 1688 | 0 | 0 |
| `PLAYER_ACTION` | **0** | *no source provides it* | - | - |
| `PLAYER_STATE` | **0** | *no source provides it* | - | - |

## Per event: attributes measured vs missing

### CONTACT

- measured: `rally_phase` 82.4%, `player_position` 26.7%
- most often missing/unavailable: `shuttle_speed` 100.0%, `serve_court` 100.0%, `racket` 100.0%, `attack_defence_state` 98.3%
- validation: NO_VIDEO 46358, FRAME_ALIGNMENT_PASS 38632, FRAME_ALIGNMENT_REVIEW 16138, FRAME_ALIGNMENT_FAIL 1131

### SERVE

- measured: `rally_phase` 88.6%, `player_position` 24.5%
- most often missing/unavailable: `around_head` 100.0%, `shuttle_speed` 100.0%, `shuttle_direction` 100.0%, `court_position` 100.0%
- validation: NO_VIDEO 4052, FRAME_ALIGNMENT_PASS 2905, FRAME_ALIGNMENT_REVIEW 1015, FRAME_ALIGNMENT_FAIL 90

### BOUNCE

- measured: none
- most often missing/unavailable: `hand` 100.0%, `around_head` 100.0%, `contact_height` 100.0%, `contact_position` 100.0%
- validation: FRAME_ALIGNMENT_PASS 973, FRAME_ALIGNMENT_REVIEW 583

### NET_CONTACT

- measured: none
- most often missing/unavailable: `hand` 100.0%, `around_head` 100.0%, `contact_height` 100.0%, `contact_position` 100.0%
- validation: FRAME_ALIGNMENT_PASS 210, FRAME_ALIGNMENT_REVIEW 209

### RALLY_START

- measured: none
- most often missing/unavailable: `hand` 100.0%, `around_head` 100.0%, `contact_height` 100.0%, `contact_position` 100.0%
- validation: FRAME_ALIGNMENT_PASS 1054, FRAME_ALIGNMENT_REVIEW 634

### RALLY_END

- measured: none
- most often missing/unavailable: `hand` 100.0%, `around_head` 100.0%, `contact_height` 100.0%, `contact_position` 100.0%
- validation: FRAME_ALIGNMENT_PASS 1054, FRAME_ALIGNMENT_REVIEW 634

## Notes

- **`PLAYER_ACTION` and `PLAYER_STATE` are 0.** No source in the project annotates *React* or *Inaction*. They are reported as zero, not omitted.
- **`RALLY_START` / `RALLY_END` come only from BFMD**, whose `Rally` timeline spans give both ends. ShuttleSet's rally structure is carried as `rally_id` on each stroke instead: it records the last *contact*, not the rally's end, and a RALLY_END placed on the last contact would be a fabricated frame.
- **BFMD `replay`, `hawk_eye_challenge`, `court_cleaning` and point intervals** are broadcast segments, not player events, and produce no record.
- **BFMD singles `hit` markers are not double-counted.** All of them coincide with a stroke annotation at the same frame, which is recorded per video in the fusion summary; only the doubles hits, which have no stroke annotation, become CONTACT records.
