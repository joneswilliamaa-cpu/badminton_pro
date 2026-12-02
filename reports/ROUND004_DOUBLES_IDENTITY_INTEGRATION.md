# Round 004: doubles identity warnings on every page that names players

For the project owner and the engineers who maintain identity. Date: 2026-11-18.
Task BADMINTON-PRODUCTION-READINESS-004, workstream D. Follows
`DOUBLES_IDENTITY_PIPELINE_INTEGRATION.md` (round 003, detection replayed from real output).

## 1. Outcome

| Question | Answer |
| --- | --- |
| Status | **PARTIAL**: warnings wired to every listed surface; identity **not resolved** (no approved method exists) |
| Are identities swapped, corrected or invented? | Never. Every warning carries `identity_changed: false` |
| Exactly four slots in doubles, two in singles? | Checked by `identity_warning_service.canonical_slots`; any other count or a duplicate is reported as `SLOT_COUNT_MISMATCH` and the pages say the player list is incomplete |
| Tracker ids as identities? | No: listed per slot as evidence only (`raw_track_ids_are_evidence_only`) |
| ReID, jersey or face recognition? | None used or added |

## 2. Slot names

The doubles slots keep the assigner's keys **D1 to D4**. The brief names them `PLAYER_01` to
`PLAYER_04`, but in this project `PLAYER_01` already means a court half (the far half) and
singles use S1 and S2. Renaming would create the ambiguity the Coach resolver exists to
prevent. Wording stays an owner decision (`PLAYER_IDENTITY_NAMING.md`; decision register,
item 3).

## 3. What a warning says

`streamlit_app/services/identity_warning_service.py` turns each doubt the certainty layer
flags into one warning:

| Field | Meaning |
| --- | --- |
| `status` | `SUSPECTED_SWAP_UNRESOLVED`, or `SUSPECTED_SWAP_CONFIRMED_BY_PERSON` after a person's confirmation |
| `affected` | the two canonical players and their labels |
| `frame`, `time_seconds` | where the doubt began |
| `evidence` | the detector's reason (for example `PARTNER_OVERLAP`, `REACQUIRED_NEAR_PARTNER`) |
| `identity_unresolved` | true while either player is uncertain |
| `identity_changed` | always false |

The sentence used everywhere is "Suspected identity swap between A and B from T (frame N;
evidence: E). Unresolved: identities were not changed, and figures for these players after
this point may belong to either of them." It never says "corrected" or "swapped to".

## 4. Where it appears (D2)

| Surface | How |
| --- | --- |
| Players page (`views/players.py`, your file: proposal N2) | banner + expandable list of every suspected swap; the slot-count check |
| Match overview (`views/overview.py`, your file) | banner |
| Rally timeline (`views/rallies.py`) | every unresolved swap in force during the selected rally |
| Player tracking diagnostics (`views/identity_review.py`) | banner + full list, beside round 003's certainty table |
| AI Coach context (`ai_coach/canonical_context.py`) | `suspected_swaps`, `unresolved_swaps`, `identity_changed: false`, slot-count state |

All five draw the same component (`dashboard/components/identity_warnings.py`), plain text
only. Your two files received one call each; nothing else in them changed (N3, the
refused-rename message, was applied in the same edit to `players.py`).

## 5. Tests (D4)

`tests/test_identity_warnings.py`, 15 tests, synthetic scenes through the real certainty layer:

| Scene | Test | Expected and observed |
| --- | --- | --- |
| four distinct players | 01 | four slots, no warning |
| two partners crossing | 02 | unresolved warning on D1/D2, nothing changed |
| same-side overlap | 03 | warning at frame 40, evidence PARTNER_OVERLAP |
| opponent overlap | 04 | no warning |
| temporary tracker id change | 05 | warning on D4; ids 4 and 9 listed as evidence; still four slots |
| missing detections | 06 | no warning |
| player re-entry far from partner | 07 | no warning |
| doubles to singles | 08 | two slots; no doubles warning; three singles players is a mismatch |
| duplicate ids / missing slot | 09 | `SLOT_COUNT_MISMATCH` |
| unresolved swap stays marked until a person confirms | 10 | banner, then `CONFIRMED_BY_PERSON` |
| wording | 11 | "suspected", "were not changed"; no correction words |
| page component, page wiring, Coach context, rally window | 12 to 15 | as specified |

Round 003's 17 doubles tests (`tests/test_doubles_identity_integration.py`) still apply to the
certainty layer itself.

## 6. Limits

- Validated on synthetic scenes only.
- No resolution: an unresolved swap stays unresolved until a person confirms; no confirmation
  user interface was added this round.
- The Players page's per-player cards are unchanged; the warning sits above them.
- The Coach's answer engine does not read the canonical context yet, so a Coach answer about a
  doubles player does not itself mention a suspected swap (the Coach benchmark records this as
  NOT_EVALUATED_AT_ANSWER_LEVEL).
