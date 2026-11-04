# Player Identity V6: same-kit teammates (brief section 34)

Doubles teammates wear the same kit. F-V5-1 is a same-kit swap across a camera cut. This
report tracks the same-kit metrics separately for each evidence source. Labels are model-made;
"teammate swaps" are WRONG same-team cross-cut links under the founder judge.

## 1. The F-V5-1 clip (`heldout_compilation_560`, development)

Every labelled player here has a same-kit teammate, so the same-kit metrics are the clip's.

| evidence | arm | same-kit IDF1 | same-kit coverage | precision | teammate swaps | same-team merges | cross-team merges | re-identified |
|---|---|---|---|---|---|---|---|---|
| colour only (V5) | V5 | 0.550 | 0.563 | 0.763 | **8** | 4 | 0 | 22/68 |
| V5.1 (inertia, same-kit protection) | A | 0.121 | 0.064 | 1.000 | 0 | 0 | 0 | 0/68 |
| + identity embedding | B | 0.121 | 0.064 | 1.000 | 0 | 0 | 0 | 0/68 |
| + jersey text | C | 0.558 | 0.418 | 0.946 | **2** | 1 | 0 | 20/68 |
| + embedding + jersey | D | **0.571** | 0.432 | **0.947** | **2** | 1 | 0 | 21/68 |
| + adaptive body crops ("final V6") | E | 0.571 | 0.432 | 0.947 | 2 | 1 | 0 | 21/68 |

**Reading.**

- The embedding adds nothing: its teammate AUC is 0.67 standalone (`PLAYER_IDENTITY_V6_REID.md`).
- The jersey is the only source that separates teammates. It recovers V5's IDF1 at much
  higher precision (0.947 vs 0.763) with a quarter of the teammate swaps (2 vs 8).
- The 2 remaining swaps come from one impure chain whose jersey read was correct for the half
  it read (`PLAYER_IDENTITY_V6_FAILURE_ANALYSIS.md`, F-V6-1).
- **Zero swaps (V5.1) and same-kit recovery (V6) still do not coexist.**

## 2. Where the jersey can work and where it cannot

| team on the compilation | founding name readable? | jersey effect |
|---|---|---|
| NAVY: NAVEEN + VISHWANATHAN (names on the back) | NAVEEN yes (12 reads); VISHWANATHAN no (the VLM invents names) | NAVEEN chains confirmed by name; VISHWANATHAN chains by exclusion of the teammate's name (correct whenever the chain is pure) |
| LIGHT BLUE: SHETTY + partner | no: front-facing / few back views at the founding shot | none; their chains stay uncertain |

The jersey can only bind names to players whose founding chain shows a readable back. A player
first seen from the front stays nameless for the whole video, by design: a name is never
learned from an uncertain chain.

## 3. Safety properties that held on every clip

- **Cross-team merges: 0** for every arm on every labelled clip.
- **No same-kit OCR without a same-kit conflict.** The validation clip, three regression clips
  and singles make 0 OCR reads (tests v09, v22).
- **A name belonging to a teammate never assigns.** It yields
  `IDENTITY_CONFLICT_JERSEY_NAMES_A_TEAMMATE` (test v06). None occurred on real clips.
- **A missing or ambiguous read is never evidence against a player** (tests v07, v12). Every
  AMBIGUOUS chain fell back to V5.1's rule.
- **The permanent F-V5-1 regression tests pass** (v03: no unsafe merge without readable names;
  v04: correct names recover both teammates; v05: a genuine tracker swap is corrected by
  independent evidence).

## 4. Other clips

- `upload_85833c4c32` (development, doubles, two same-kit teams): every arm equals V5.1
  (IDF1 0.409, 0 swaps). 125 OCR reads, 0 resolutions: no founding name became MEASURED.
- `heldout_ashith_1000` (validation, doubles): every arm equals V5.1 (0.997, 0 swaps,
  0 OCR reads).
- `upload_acde4ff912` (regression, doubles, no cuts): 1.000 everywhere.
