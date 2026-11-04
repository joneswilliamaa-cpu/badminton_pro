# Player identity V5.1 - failure analysis

**Scope.**

- The root cause of F-V5-1 is in PLAYER_IDENTITY_V5_1_FAILURE_AUDIT.md, written before any code
  change.
- This document records:
  - what V5.1 fixed;
  - what it could not fix, and why;
  - the defects found while building it.
- Labels are model-made.

## 1. What V5.1 fixed

| F-V5-1 root cause | V5.1 mechanism | measured (development; model-made labels) |
|---|---|---|
| RC1 joint margin measured against the dummy column and the teammate's evidence | the teammate margin on the chain's OWN appearance-type evidence; the own-preference check | the scene-5 forced swap (P23 confirmed against its own 0.233 preference) is no longer possible: unresolved / against-own-evidence |
| RC2 the cross-team guard removed the true teammate | guard-removed teammates still compete | P24 (SHETTY at 0.795) is now a same-kit conflict, not a forced assignment |
| RC3 saturated / inverted colour decided between teammates | same-kit limit 0.3546 on appearance-type margins; pose, history and court cannot create the margin | scene 10 (0.167, 5/5 windows wrong) and scene 17: unresolved |
| RC4 a wrong commit contaminated both galleries | no gallery write from exclusion, from the first 15 post-cut frames, or from a chain closer to a teammate; only own-evidence confirmations write | no teammate crops written on the compilation (0 same-kit commits) |
| RC5 temporal recovery decided on contaminated galleries and "only feasible player" | recovery under the same rules; window checks against every player, occupancy ignored | the scene-15 recovery swap is gone |
| RC6 tracker continuity ignored | identity inertia (switch margin 0.0641, switch cost 0.05) | B / C raise correct links (C: 37 right vs 27) but keep swaps; a rejected weak switch is IDENTITY_CONFLICT |

**Result on the F-V5-1 clip (shipped V5.1):**

- 0 wrong cross-cut links (V5: 8);
- 0 cross-cut false merges (V5: 11);
- 0 same-team merges (V5: 4);
- cross-team merges 0, as before.

## 2. What V5.1 could not fix

### F-V51-1: on same-kit compilations, correct teammate links are lost with the wrong ones (critical, blocks selection)

**Finding.** At the development-calibrated limit (0.3546), no same-kit cross-cut link on the
compilation clip passes:

| metric | V5 | V5.1 | V4 |
|---|---|---|---|
| returning players re-identified | 22/68 | 0/68 | 0/68 |
| coverage | 0.563 | 0.064 | 0.128 |
| IDF1 | 0.550 | 0.121 | - |
| new compilation segment, unconfirmed | 84% | 97% | 92% |

**Why.** The calibration found a wrong link with an own appearance margin of 0.305 (and 0.297
with clean galleries): the colour evidence leaned the wrong way by that much.

- No threshold below that is error-free on development data.
- At 0.30 (error-free) 11 right links remain; at 0.3546, 3.
- The cause is the evidence, not the threshold. HSV histograms of shirt, shorts, shins and shoes
  cannot tell these teammates apart reliably. Even the knee-support channel inverted.

**Effect on the selection.** DG6 fails (cut recovery worse than V4 on the new compilation
segment), so the shipped arm (E) is not admissible, and V5.1 is not frozen.

### F-V51-2: inertia and the switch cost help overall but cannot stop teammate swaps

- The tracker hands teammates over at 20 of 53 crossings on the compilation.
- Inertia makes most decisions right (arm C: IDF1 0.697, the best of any arm) but leaves 5 wrong
  links.
- Arms B-D fail DG1 (F-V5-1 not fixed) and DG3 (same-team merges 4 > V4's 1).

### F-V51-3: within-shot impurity is inherited (as F-V5-5)

- V5.1 never re-cuts a V4 chain.
- An impure chain (C15.P63: NAVEEN 179 + VISHWANATHAN 175 observations) is now caught by the
  window check (TEMPORAL_CONFIRMATION_FAILED) instead of being confirmed. Its frames stay
  uncertain.

### F-V51-4: the player count is unchanged where the footage has more people

- Development: 7 participants for a declared doubles match (two matches in one compilation).
- video5: 3 participants for singles.
- PLAYER_IDENTITY_ANOMALY, reported honestly. The unmatched policy (pending instead of a new
  player while the roster is full and the chain resembles a known player) did not change these
  counts.

### F-V51-5: adaptive body crops (arm F) change nothing measurable

- 240 partial crops on the development clip, 9-13 on the regression clips.
- F = E on every labelled clip.
- The crops add evidence near encounters inside a shot. The same-kit problem is between shots.

## 3. Defects found and fixed during V5.1 development (synthetic tests only)

| defect | found by | fix |
|---|---|---|
| temporal recovery used the first pass's provisional player as the identity to keep, and for a rejected switch that player IS the switch target: recovery accepted the switch the first pass refused | test t07 | the tracker's continuity stays the current identity; the provisional player only without one |
| a chain whose window check failed was re-evaluated once an anchor existed; its rival was anchor-held, so the check had no rival and passed | test t09 | only anchor-dependent failures (own preference, same kit, switch) are re-evaluated |
| in temporal recovery the window check lost its rival to the occupancy rule ("on screen elsewhere"), so an impure chain passed | test t09 | the window check compares appearance-type evidence against every other player |
| concurrent checkpoint writes on Windows raised PermissionError in `os.replace` (two browser tabs could crash the annotation page) | test r05 (log, then a tightened assertion) | per-file write lock, bounded retry, the temp file always removed, the page never fails on a checkpoint |
| the annotation app shared ONE cv2.VideoCapture (st.cache_resource) across every session and thread: the 2026-10-06 FFmpeg `async_lock` abort | audit | SafeVideoReader (lock, frame-threading off, re-open, nearest safe frame) + supervisor |
| a truncated store line (crash mid-write) made the strict reader refuse the whole store | audit + test r04 | tolerant reader + explicit, backed-up repair |

All three V5.1 code fixes came before the final calibration and selection; both were re-run on
the fixed code. They are recorded as development amendments in `V5_1_PROTOCOL.json`.

## 4. What would move this forward

1. **A discriminating signal for same-kit teammates.** An approved person-ReID checkpoint, or a
   jersey-name OCR channel (the label protocol itself identified players by the printed names).
   - Licence- and provenance-checked, never silently downloaded.
   - Developed on new labelled development footage.
   - Without it, the honest outcome for same-kit compilations is IDENTITY_UNCERTAIN.
2. **Human ground truth** (two scoped reviewers, FROZEN_HUMAN_VERIFIED_V2.json). Every number here
   rests on model-made labels.
3. **A V5.2 cycle on new development / validation evidence.** The compilation clip and its
   failure cases have now been studied in detail and should not select V5.2's parameters.
