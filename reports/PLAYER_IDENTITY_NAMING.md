# Player naming (O15)

For engineers and the project owner. Date: 2026-11-13. Phase B5.

## 1. Outcome

| Question | Answer |
| --- | --- |
| Is player naming consistent? | **Not yet on screen.** The pages still show "Player 1" and "PLAYER_01", which are different players |
| What was done? | A central naming module now defines one way to write a reference and one rule for when two references are the same player. It is tested. The pages were not switched to it |
| Status: PLAYER_IDENTITY_NORMALIZED | **PARTIAL** |

## 2. The finding: this is not a formatting problem

The brief describes "Player 1" and "PLAYER_01" as one player written two ways. In this code
base they are two identifier spaces:

| Written as | Space | What it denotes | Produced by |
| --- | --- | --- | --- |
| `Player 1`, `S1`, `near` | SLOT | a canonical player slot (singles: near and far; doubles: four) | the identity and slot layer |
| `PLAYER_01`, `PLAYER_02` | COURT_HALF | the court half a contact was attributed to. `PLAYER_01` is the **far** half | the contact and stroke layer |
| `T7` | TRACK | a raw tracker id | the tracker |
| `P003` | PERSISTENT | a persistent identity | the identity layer |

In singles, slot 1 is the **near** player and `PLAYER_01` is the **far** half. So on the
default layout "Player 1" and "PLAYER_01" are different people, and "Player 1" corresponds to
`PLAYER_02`. In doubles a court half holds two people and does not name a person at all.

Making the two strings resolve to one identity, as the brief asks, would therefore be wrong
on every singles analysis. The existing code already refuses to equate them
(`ai_coach/event_facts.py` explains why). What was missing is that nothing on screen tells
the reader.

## 3. What was built

`streamlit_app/services/player_naming.py`.

| Field of the canonical record | Meaning |
| --- | --- |
| `player_id` | stable and space-qualified: `slot:1`, `court_half:1`, `track:7`, `persistent:3` |
| `canonical_label` | how the module writes it: `Player 1`, `PLAYER_01`, `Track 7`, `P003` |
| `display_name` | what a user typed; carried as given and marked untrusted |
| `team_id` | the court half, where the space has one |
| `slot_id` | `S1` to `S4` for a slot |
| `identity_confidence` | passed through when supplied |

| Rule of the brief | How it is met | Test |
| --- | --- | --- |
| Internal identity uses stable ids | `player_id` | 01, 02 |
| Display labels are presentation metadata | `canonical_label` and `display_name` are separate from the id | 07 |
| Display names never determine identity | a display name that looks like another player's reference changes nothing | 07 |
| Formatting changes do not create a new player | `Player 1`, `player 1`, `PLAYER 1`, `Player  1`, `player 01`, `Player 001`, `player1`, `S1`, `s01`, `near`, `P1` are one identity | 01 |
| Casing, spacing, leading zeros | covered for slots, court halves, tracks and persistent ids | 01, 02 |
| Historical analyses keep their identity mapping | stored ids are parsed, never rewritten | 10 |
| Display names are untrusted input | marked `display_name_trusted: false`; encoded at output by `output_safety` | 07 |

And the rule that follows from section 2:

| | |
| --- | --- |
| Two references in different spaces are never the same player | `same_player("Player 1", "PLAYER_01")` is False; `looks_alike_but_differs` flags the pair (test 03) |
| A court half is linked to a slot only in singles, with the stored slot layout | `link_half_to_slot("PLAYER_01", "singles", layout)` returns **Player 2** (test 06). In doubles, or without the layout, it returns nothing |
| A label that cannot be mistaken | `qualified_label("PLAYER_01")` is "Far side of the court (PLAYER_01)" (test 05) |

`tests/test_player_naming.py`, 10 tests, passing.

## 4. Why the pages were not changed

1. The label for a court-half row is produced by `match_format_service.label_for`, which in
   singles returns the stored reference unchanged, deliberately, and several pinned tests
   assert those strings.
2. Showing the linked slot name ("Player 2") instead of `PLAYER_01` in singles is a claim
   that the half and the slot are the same person. That holds only while the slot layout says
   so, and what happens when players change ends needs checking against real footage.
3. The wording is a product decision recorded as open in earlier rounds.

## 5. Decision needed from the owner

Choose one for singles analyses:

| Option | Effect | Risk |
| --- | --- | --- |
| A. Show the qualified label: "Far side of the court (PLAYER_01)" | no claim about identity; the confusion disappears because the label no longer looks like "Player 1" | longer labels |
| B. Show the linked slot name: "Player 2" | one numbering everywhere | wrong if the half-to-slot link is wrong; must be re-derived when players change ends |
| C. Rename the stored court-half ids | cleanest | changes stored analyses and every pinned test; not recommended |

Option A needs one change in `match_format_service.label_for` and the tests that pin its
strings. The module supplies the function for either A or B.

For doubles, a court half must keep being shown as a court half.
