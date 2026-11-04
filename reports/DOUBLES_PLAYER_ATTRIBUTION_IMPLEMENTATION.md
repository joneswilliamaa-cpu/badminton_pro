# Doubles player attribution: implementation

**For:** engineers and the project owner.

**Date:** 2026-10-10.

**Status:** a separate attribution layer, built behind the flag `doubles_attribution`, **off by default**. It is reachable through `src/contact_events/flagged_analysis.py`, which is **not wired into the dashboard**.

**It works as software.** It names a track only when the evidence is unambiguous, and says UNKNOWN otherwise.

**On development doubles it names a track for only about 7 % of contacts.** Its accuracy cannot be measured: no label set in the repository records who hit a doubles contact.

**Module:** `src/contact_events/doubles_attribution.py` (`doubles_contact_attribution/1`, `doubles_attribution_layer/1`).

## 1. Implemented behaviour

**Position in the chain:** after contact generation. The layer reads:

- a contact candidate (its frame, and the served detector's side);
- the live-RF-DETR shuttle trajectory;
- the four-player evidence window;
- the shot's validated court;
- the tracker state.

It writes its own record. It **never** edits the contact, `player_id`, the persistent identity or any team identity (`identity_untouched: true`).

**The rule.** It was declared before any data was scored, and it is untuned and uncalibrated:

1. **Evidence at the contact:**
   - an **observed** shuttle (never interpolated) within ±2 frames;
   - for each plausible player, a visible wrist in the **same frame** as one of those observations.
2. **Reach** = wrist-to-shuttle distance ÷ that player's box height, which is scale-free across zoom. A player is eligible within **0.6**: a racket-to-height ratio of about 0.39, with a 1.5× allowance.
3. **Side.** With a validated court, only players on the contact's half are eligible. A nearer wrist on the other half gives `SIDE_CONFLICT`, not a silent override.
4. **Margin.** The nearest eligible player must beat the runner-up by **0.15** box heights; otherwise `AMBIGUOUS_NEAREST_PLAYERS`.
5. **No overlap.** The chosen player must not overlap another plausible player within ±2 frames; otherwise `OCCLUSION_OR_OVERLAP_AT_CONTACT`.
6. **Not cold.** The tracker must not be COLD at the contact.

**Racket evidence is excluded** (`RACKET_EVIDENCE_EXCLUDED_NOT_VALIDATED`). The racket layer is not validated, and a racket-head false positive scores a perfect 1.0 (`shuttle-association` memory).

**The output record:**

- **Candidate:** event id (hashed; no video name), frame and timestamp.
- **Attribution:** `TRACK` + `track_id`, or `UNKNOWN`.
- **Confidence:** `{value, kind: UNCALIBRATED_RULE_SCORE, calibrated: false}`.
- **Uncertainty:** status `MARGIN_CLEAR` / `MARGIN_NARROW` / `UNRESOLVED`, and the margin.
- **Why:** every UNKNOWN reason that applied, and the missing evidence.
- **Evidence references:** the observed shuttle frames used; for each player considered, reach, distance, wrist, half, continuity, flags and why not eligible.
- **Context:** court validity and shot, and the tracker state.
- **Versions:** service, contact model, trajectory, player evidence, court plan, feature contract and layers, plus the attribution config fingerprint.

**Scored only.** On trial records, contacts on warm-up or context frames are listed in `excluded_not_scored` and are not attributed.

**Metrics** (`metrics`) are three results that are never blended:

1. **Contact precision, recall and F1:** timing only, using the project's one-to-one matcher.
2. **Attribution accuracy on matched reference contacts with a known hitter**, reported two ways: over attributed contacts, and with UNKNOWN counted as wrong.
3. **Known-player coverage:** the share of those contacts given a track.

Test 14 proves that an all-UNKNOWN predictor leaves contact P/R unchanged, has coverage 0, has `accuracy_on_attributed` `None` and has 0 accuracy with UNKNOWN counted wrong. **It cannot look accurate.**

**Through the entry point:** with `doubles_attribution: true` the result gains `doubles_attribution`:

- records;
- a summary of contacts, attributed, unknown, coverage and reasons;
- `metrics: NOT_MEASURED (PREDICTIVE_EVALUATION_BLOCKED)`;
- `label: UNVERIFIED`.

## 2. Verified integration correctness

| test | what it proves |
|---|---|
| 11 | overlapping candidates → UNKNOWN |
| 12 | no visible wrist → UNKNOWN (`NO_WRIST_AT_SHUTTLE_FRAMES`) |
| 13 | two wrists at similar reach → UNKNOWN (`AMBIGUOUS_NEAREST_PLAYERS`); one clear wrist → `TRACK` with an uncalibrated score; a nearer wrist across the net → UNKNOWN (`SIDE_CONFLICT`) |
| 14 | the metrics are separate, and an all-UNKNOWN predictor cannot look accurate |
| 15 | warm-up and context contacts are never attributed |
| 17, 19 | production keys are unchanged with the flag on; no raw name and no `stable_player_id` in any attribution output |

## 3. Diagnostic observations (development data, read before; no hitter labels)

| data | contacts attributed | known-player coverage | UNKNOWN reasons (a contact can have several) |
|---|---|---|---|
| 21 DEVELOPMENT doubles rallies, per-shot court | 10 / 139 | **0.072** | overlap at contact 76, no player within reach 34, side conflict 32, no observed shuttle 16, ambiguous nearest 10, tracker cold 4 |
| same, production court | 8 / 119 | 0.067 | overlap 60, no reach 32, side conflict 28, no observed shuttle 16, ambiguous 8, cold 3 |
| 3 trial rallies (exact timestamps, warm-up) | 0 / 14 | 0.0 | overlap, side conflict, no reach |
| 3 singles production uploads | 2/8, 2/7, 2/7 | 0.25–0.29 | mostly no player within reach |

**What dominates:**

- **The overlap rule.** In broadcast doubles, partners' boxes and the far pair's boxes overlap in the image near most contacts.
- **Then reach and side conflicts.** In the trial records, the nearest wrist (reach 0.03) sometimes stands on the half opposite the served detector's side. Either the served side or the court half is wrong there, and **nothing available can say which**.

**The declared rule was not adjusted after seeing this.**

- With no hitter labels, a looser rule could only be judged on coverage. Raising coverage without measuring correctness would trade visible UNKNOWNs for invisible errors.
- So the layer stays as declared, and its low coverage is reported as the finding.

## 4. Fresh predictive evaluation results

**None.**

- **Contact P/R:** blocked (`CONTACT_EVALUATION_READINESS.md`).
- **Attribution accuracy:** not measurable on any existing label set. BFMD doubles hits have no hitter field (`side: null`, no player), and no other doubles source has one.

## 5. Untested hypotheses (each needs reference contacts with known hitters)

- **Overlap scope.** Restricting the overlap rule to players on the contact's own half would raise coverage. It might also raise wrong attributions.
- **The margin and reach values** (0.6 and 0.15) may be too strict for broadcast zoom.
- **The served detector's side** may disagree with the validated court's halves more often on doubles than the 0.853 side accuracy measured on singles would suggest.
- **Racket evidence** could separate partners once the racket layer is validated.
