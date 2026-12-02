# Scoreboard OCR and match understanding evaluation

For engineers and the project owner. Date: 2026-11-12.

**Result labels:**

- scoreboard OCR: **SYNTHETIC_ONLY**;
- real broadcast scoreboards: **NOT_EVALUATED_NO_ELIGIBLE_DATA**;
- automatic scoreboard localisation: **NOT_IMPLEMENTED**.

## 1. What exists

`src/scoreboard` (schema `scoreboard_ocr/1`) is a template-matching digit reader. No OCR library
or model is involved; EasyOCR is a separate, RESEARCH_ONLY identity component.

| Element | Detail |
| --- | --- |
| Calibration | **manual, per video**: the owner marks the scoreboard rows on the AI Lab page. There is no automatic localisation; an uncalibrated video has no OCR |
| Templates | font templates by default; templates harvested from frames the owner labels |
| Reading states | READ / UNCERTAIN / UNREADABLE per frame. An impossible number (over 30) is uncertainty, not a score |
| Confirmation | two agreeing readings confirm a board state |
| Rules | BWF game and match rules; change of ends at 11 in the deciding game |
| Events | POINT, GAME_END, and flags for jumps and corrections |

**Rally winners from score changes** are the board's attribution only. No layer observes the point
outcome, so a score change is not treated as proof of who won a rally. The rally layers report
`winner_predicted: None`.

**A missing scoreboard does not affect analysis.** OCR runs separately, from the AI Lab page, and
writes to `outputs/scoreboard/`, not into the analysis.

## 2. Results

**Setup:**

- 8 conditions, each a generated best-of-three match from `src/scoreboard/synthetic.py`.
- 8 board frames per rally at 0.1 s; replays hide the board; single corrupted frames occur.
- The final board is held for 10 frames, as a broadcast would hold it.
- Every frame is read with font templates and with templates harvested from 5 labelled frames.

**Records:**

- before the D2 fix: `scoreboard_ocr-20261112T042024Z-536e24`;
- after: `scoreboard_ocr-20261112T053216Z-38592a`.

| Condition | Frames read (READ share) | Confidently wrong reads (before → after) | Rally winners recovered | Wrong winners | Games and match result |
| --- | --- | --- | --- | --- | --- |
| clear board | 0.95 | 0 → 0 | 73 / 73 (1.00) | 0 | correct |
| low resolution (640×360) | 0.84 | 0 → 0 | 59 / 72 (0.82) | 0 | correct |
| small glyphs | 0.91 | 0 → 0 | 59 / 65 (0.91) | 0 | correct |
| other layout and font | 0.88 | 0 → 0 | 98 / 112 (0.88) | 0 | correct |
| noise + blur + JPEG 45 | 0.40 (326 UNCERTAIN) | 0 → 0 | 29 / 71 (0.41) | 0 | not determined (abstains) |
| last cell partly hidden | 0.64 | 0 → 0 | 69 / 69 (1.00) | 0 | correct |
| **graphic shifted ±6 / ±4 px (camera movement)** | 0.73 → 0.60 | **49 → 0** | 102 / 111 (0.92) → 109 / 111 (0.98) | 0 | **wrong (phantom games `[1, 1]`) → correct** |
| board absent | 0.00 (800 UNREADABLE) | 0 → 0 | none reported | 0 | none reported (correct) |

Harvested templates gave the same results as font templates on these boards.

## 3. Findings

**1. D2, fixed: a shifted board was read confidently wrong.**

- A sliver of the name plate at the crop edge was read as a leading "1" ("3" became "1 3"). That
  created three phantom games and a wrong match result.
- A glyph touching the crop edge is now noted `GLYPH_AT_CROP_EDGE`, and the frame is UNCERTAIN.
- Under camera shift the reader now abstains more (READ 0.73 → 0.60) and gets the match right.

**2. With the fix, the correctness invariant holds in every condition:**

- 0 confidently wrong reads (acceptance `confidently_wrong_reads`: MET);
- 0 reads of an absent board;
- 0 wrong rally winners.

When the source is not clear enough, the reader abstains instead of guessing.

**3. Degradation is in recall, never in correctness.** Heavy noise and blur leave 41% of rally
winners recoverable; low resolution, 82%.

**4. Localisation is manual.** The brief's "scoreboard localisation" does not exist as a feature.

## 4. Not evaluated

| Item | Why |
| --- | --- |
| Real broadcast scoreboards (fonts, transparency, animated transitions, sponsor overlays) | the only footage with scoreboards is RESTRICTED_BROADCAST and was not opened |
| Match-end detection on real matches | the same reason |
| Score-transition accuracy against real point outcomes | the same reason |
