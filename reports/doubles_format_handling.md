# Doubles footage — format-aware presentation

Written for the engineer who asked for doubles handling, and for whoever reviews what the
dashboard is now allowed to claim.

**No model was retrained and no singles behaviour changed. Only the presentation and
aggregation layer is format-aware.** The counts are the same counts in both formats; what
changes is what they are called and what they claim to be a total over.

---

## 1. What already existed

`contact_stroke_service.discipline()` already measured singles versus doubles from in-court
pose geometry per frame, and already declared that `PLAYER_01` means a half rather than a
person. It surfaced on **one** page — Contact & Stroke. Overview, Players, Performance,
Rallies, Reports and the AI Coach knew nothing about it, and all of them printed
`PLAYER_01` / `PLAYER_02` as people.

## 2. The detector was guessing, and now does not

The old rule was `DOUBLES if doubles_share >= 0.25 else SINGLES`. Singles was not measured;
it was what came back when doubles was not proven. Measured across the 12 stored analyses:

| Analysis | doubles-shaped | singles-shaped | neither | Old verdict | New verdict |
| --- | --- | --- | --- | --- | --- |
| `upload_acde4ff912` | 0.993 | 0.000 | 0.007 | DOUBLES | DOUBLES |
| `upload_5fc664c081` | 0.654 | 0.060 | 0.285 | DOUBLES | DOUBLES |
| `upload_5f3b8c2ce1` | 0.442 | 0.124 | 0.434 | DOUBLES | DOUBLES |
| `upload_84103b506e` | 0.000 | 1.000 | 0.000 | SINGLES | SINGLES |
| `upload_1855839a44` | 0.000 | 0.876 | 0.124 | SINGLES | SINGLES |
| `upload_996d06fb8b` | 0.000 | **0.055** | 0.945 | SINGLES | **UNKNOWN** |
| `upload_d77844af3d` | 0.000 | **0.000** | 1.000 | SINGLES | **UNKNOWN** |
| `upload_7e2d2e46f0` | 0.000 | 0.000 | 1.000 | SINGLES | **UNKNOWN** |

`upload_d77844af3d` resolved 85 frames and **not one of them** held a one-per-half or a
two-per-half shape, and it was reported SINGLES — which licensed every per-person label on
every page. Singles now requires its own evidence (`SINGLES_FRAME_SHARE = 0.50`), set
higher than the doubles bar on purpose: calling doubles "singles" presents two people's
combined activity as one person's, while calling singles "unknown" only withholds a
breakdown that can be recovered by saying so.

**UNKNOWN is presented exactly like doubles.** Fail closed.

## 3. What each format now permits

| | SINGLES | DOUBLES / UNKNOWN |
| --- | --- | --- |
| `aggregation_level` | `PERSON` | `COURT_HALF` |
| Row label | `PLAYER_01` (unchanged) | `FAR HALF (top)` / `NEAR HALF (bottom)` |
| Performance heading | Player performance | Doubles court-half performance |
| Warning | none | the brief's wording, once per page |
| Coach, person question | answered | **refused** |
| Coach, side question | answered | answered from half totals |
| Export keys | `player_01`, `player_02` | `far_half`, `near_half` |

## 4. Why the halves are FAR and NEAR, not LEFT and RIGHT

**This is a deliberate deviation from the brief's examples, and the one decision here worth
your review.**

The brief's examples say LEFT HALF and RIGHT HALF. This pipeline does not measure left and
right. `contact_stroke_service._player_ref` assigns a side by comparing the player's court
`y` against `court.net_y` — that is the **top** and **bottom** of the frame, the far and
near halves as the camera sees them. Printing "LEFT HALF" over a number derived from the
top half would assert a spatial fact nothing here measured, which is the same class of
error as printing "Player 1" over a half total.

So the halves are named `FAR HALF (top)` and `NEAR HALF (bottom)`, each carrying the raw
side token, and the export keys are `far_half` / `near_half`. If a reader asks the coach
about the "left side", it answers with both halves and states plainly that left versus
right is not measured here.

If you want literal LEFT/RIGHT, that needs a court-orientation layer that does not exist
yet — not a rename.

## 5. Pages changed

- **Overview, Players, Performance, Contact & Stroke, Reports** — the warning, once each.
- **Players** — additionally states *"Individual tracks detected — person-level statistics
  not validated."* This page lists tracks, not halves, so that is the limitation that
  applies to it.
- **Performance** — heading and row labels come from the format; the numbers are untouched.
- **Contact & Stroke** — all four event tables changed their `Player` column to
  `Player / half`, filled from the format service.
- **Rallies** — stroke sequences use the same labels.
- **Reports** — `match_format`, `aggregation_level`, `person_level_validated` and a
  `per_half` block in JSON; two new CSV columns; no `player_1_strokes` on doubles.
- **AI Coach** — refuses person-level questions on doubles with the brief's sentence,
  answers side questions from half totals, and compares halves rather than people.

## 6. A false sentence found on the way

`player_performance()`'s `identity_note` read *"PLAYER_01 is **the player** on the far
(top) half"* — singular — and was shown on doubles footage, inside the very block that
exists to stop a half being read as a person. It is now phrased for the measured format:
singular on singles, "covers BOTH players on that half" on doubles, and "it is not
established that one person occupies each half" on an undetermined format.

## 7. Verification

- **20 tests** (`src/tests/test_match_format.py`), run against **real footage of both
  formats** — `upload_acde4ff912` (doubles) and `upload_84103b506e` (singles). Nothing was
  synthesised; a fabricated doubles result would prove only that the presentation layer can
  be fooled.
- **Mutation: 9 / 9 killed** — the six the brief names (doubles shown as singles, half
  labelled Player 1, half labelled Player 2, warning removed, coach answering a person
  question from a half total, report labelling a half total as a player total) plus three
  guarding the singles path and the evidence requirement.
- **27 page renders** — 9 production pages × 3 formats (doubles, singles, undetermined) —
  no exception on any of them.
- Every doubles assertion has a singles counterpart requiring the person-level vocabulary
  to survive, because a format switch that hedges everything fails in the direction that
  merely looks careful.

Three mutants survived the first round and each exposed a real gap: the warning test
checked that views *called* the banner rather than that it *rendered* (emptying the banner
left every assertion green), the evidence test checked the two constants' order rather than
the behaviour, and one mutant pointed at the wrong file and reported "anchor missing",
which is a dud rather than a pass.

## 8. Correction to an earlier deliverable

`reports/final_end_to_end_validation.md` and `reports/end_to_end_validation.md` were
written against `upload_5f3b8c2ce1`, which **measures as DOUBLES** (share 0.442). Their
"2 players / PLAYER_01 / PLAYER_02" tables were per-half totals covering two people each.
Both reports now carry that correction inline. The numbers in them were always correct;
the noun was wrong.
