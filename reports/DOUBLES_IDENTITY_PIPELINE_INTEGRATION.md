# Doubles identity certainty on the real slot assignment

For engineers and the project owner. Date: 2026-11-15. Task BADMINTON-PRODUCTION-READINESS-003,
phase B3 (defect O2). Follows `DOUBLES_IDENTITY_REMEDIATION.md`. Evidence label:
**SYNTHETIC_ONLY**. Doubles identity accuracy on real play is NOT_EVALUATED_NO_ELIGIBLE_DATA.

## 1. Outcome

| Question | Answer |
| --- | --- |
| Is swap detection connected to the real tracking output? | **Yes, after the fact.** A new service replays the slot assignment the tracker and assigner actually produced for an analysis, and marks where identities are in doubt |
| Is it inside the tracker's own loop? | **No.** The assigner, its runner and the slot service hold your uncommitted changes and were not edited. The replay reaches the same states as a watcher sitting beside the assigner (proved by a test on the real tracker and assigner) |
| Are identities swapped, corrected or invented? | Never |
| Is doubles identity solved? | **No.** Doubt is flagged; nothing is recovered without a person |
| Who sees it? | The Identity review page, the hitter evidence layer and the Coach context. **The Players page does not** (your file) |
| Status: DOUBLES_IDENTITY_DETECTION_WIRED | **PARTIAL** |
| `OWNER_REFREEZE_REQUIRED.md` | not created: no hash-pinned file needed changing. The files that would complete this are owner-held, not pinned; the proposal is in `OWNER_PATCH_REQUIRED.md` |

## 2. How it is connected

The slot assigner's output for an analysis is already in the analysis view as
`doubles_slots.segments`: for each of the four slots, which raw tracker id held it over which
frames. `streamlit_app/services/doubles_identity_evidence_service.py` walks the stored frames,
rebuilds each frame's assignment from those segments, and feeds it with that frame's player
records (box, court position, detector confidence) to `src/doubles_slots/certainty.py`, the
layer built and benchmarked last round. Nothing is re-tracked and no model runs.

## 3. What is reported, per player

| Field | Meaning |
| --- | --- |
| `canonical_player_id` | `D1` to `D4`, the assigner's key. Never reassigned here |
| `raw_track_ids` | every tracker id that held the slot, in order. Never rewritten |
| `slot`, `team_id`, `court_side` | `near`, `near2`, `far`, `far2`; `NEAR_TEAM` or `FAR_TEAM` |
| `identity_state` | `CERTAIN`, or `UNCERTAIN` from the first frame the partners could have been confused |
| `identity_confidence` | `None`. No calibrated identity confidence exists and none is invented |
| `occlusion_status` | why: `PARTNER_OVERLAP`, `HIDDEN_BEHIND_PARTNER`, `REACQUIRED_NEAR_PARTNER` |
| `confirmed_history` | the frame span before the doubt. It stays attributed |
| `uncertain_spans` | from which frame to which |

Slots are not taken to be fixed by image position: a slot is whatever the assigner assigned,
and the layer only judges whether that assignment could have confused two partners.

## 4. Behaviour

| Situation | Result |
| --- | --- |
| Likely swap (partners overlap, one hides the other, or one returns on a new track beside the other) | both partners `UNCERTAIN` from that frame |
| Earlier history | kept as confirmed |
| Canonical ids | not swapped |
| New player | never created: always the same four |
| Recovery | only through a `confirmation` naming independent evidence (a person's review). `position`, `motion`, `velocity`, `trajectory` and an empty string are refused as evidence |
| Re-identification model | none used, downloaded or trained |

There is no screen for entering a confirmation yet. The function accepts confirmations; where
they are stored and who may enter them is an owner decision.

## 5. Who consumes it

| Consumer | State |
| --- | --- |
| Identity review page (`views/identity_review.py`) | **wired**: a "Doubles identity certainty" section with a warning, a row per player and the recovery rule. Shown for doubles analyses only |
| Hitter evidence | **wired**: a contact attributed to a specific player whose identity is in doubt at that frame becomes `UNCERTAIN` |
| Coach canonical context | **wired**: `doubles_identity.uncertain_players` |
| Players page, Overview, per-player performance cards | **not wired**: `views/players.py`, `views/overview.py`, `doubles_slot_service.py` and `player_performance_service.py` are yours. They still show all four players with the same confidence as before |

Proposed, not applied (`OWNER_PATCH_REQUIRED.md`): `doubles_slot_service.slot_rows` adds
`identity_state` from this service, and the Players page shows "identity uncertain from frame
N" on the affected cards.

## 6. Tests

`tests/test_doubles_identity_integration.py`, 17 tests, passing.

| Required case | Test |
| --- | --- |
| Partner overlap | 03 |
| One partner hides another | 04 |
| Both partners overlap (both pairs) | 05 |
| Player exits and returns | 06 (far from the partner: stays certain, raw ids kept), 07 (beside the partner: uncertain) |
| Player crossing | 09 (partners: flagged, not swapped) |
| Missing detection | 10 |
| Temporary identity ambiguity | 11: not forgotten when the partners separate |
| False swap rejection | 08: opponents crossing at the net and partners passing apart are not flagged |
| Identity recovery | 12: only by independent evidence; position and motion refused |
| Contract fields; no invented confidence | 13 |
| Hitter layer integration | 14 |
| The real page | 15 |
| **Real tracker and real assigner** | 16 |
| Assigner files not edited | 17 |
| Not doubles / no data | 01, 02 |

**Test 16** runs the project's tracker and `SlotAssigner` on generated doubles scenes, stores
their output with the runner's own `_segments` function, and compares the replay with a
certainty layer that watched the assigner frame by frame. States, first uncertain frames and
event frames are identical for every slot compared (at least 8).

## 7. Limits

- **A flag is a statement of doubt, not a detected swap.** Last round's benchmark: about a
  third of clean partner crossings are flagged (32.6%), 3.6% of clean play, and in the overlap
  scenario silently wrong slot-frames fall from 1,304 to 9. Those figures are unchanged
  (`evaluation/results/doubles_slot_certainty.json`).
- Once flagged, a pair stays flagged to the end of the video unless a person confirms. On a
  long doubles match that will usually be most of the match.
- The replay runs on each render of the Identity review and Contact & Stroke pages for doubles
  analyses. It is a single pass over the stored frames; it was not profiled on a long video.
- The geometry thresholds (box overlap 0.30, 0.6 m, 1.5 m, 2.0 m) are declared, not tuned.
- Checked on generated scenes and hand-built frames only. No doubles identity ground truth
  exists for real footage.
