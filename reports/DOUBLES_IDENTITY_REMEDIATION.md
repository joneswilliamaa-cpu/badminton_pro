# Doubles identity after occlusion (O2)

For engineers and the project owner. Date: 2026-11-13. Phase B3. Evidence label:
**SYNTHETIC_ONLY**.

## 1. Outcome

| Question | Answer |
| --- | --- |
| Are doubles identities stable under occlusion? | **No.** Partners still swap when one hides the other. Nothing in this round can tell them apart afterwards |
| What changed? | A swap is no longer silent. A new layer marks both partners' slots `UNCERTAIN` from the moment they could have been confused. In the overlap scenario, wrongly identified slot-frames shown as certain fell from 1,304 to 9 |
| Is it in the product? | **No.** It is a separate module, opt-in, not wired into the dashboard |
| Status: DOUBLES_IDENTITY_REMEDIATED | **PARTIAL** |

## 2. How identity works today

| Layer | What it does | Identity evidence |
| --- | --- | --- |
| Person detector | boxes per frame | none |
| ByteTrack | links boxes into tracks by overlap and motion | position, motion |
| Player filter | drops tracks outside the court | position |
| Slot assigner (`src/doubles_slots/assign.py`) | keeps four canonical slots, two per half; re-assigns a new track to a lost slot by predicted position and velocity | position, motion |
| Appearance re-identification | not in this chain | **none approved** (`config/reid_models.json`; earlier rounds: V4-V6 not ready) |

Raw track ids and canonical slots are already separate. The slots are named `near`, `near2`,
`far`, `far2` (shown as D1-D4), and they are not tied to an image position.

**Why partners swap.** When one partner is hidden behind the other, a track ends. When two
boxes appear again, position and motion are the only evidence, and for two people who were at
the same place they do not discriminate. No available cue is independent of the thing that
failed.

## 3. What was built

`src/doubles_slots/certainty.py`. It does not choose identities and does not change the
assigner (that file holds owner changes and was not edited). It watches the assigner's output:

| Trigger | Meaning |
| --- | --- |
| `PARTNER_OVERLAP` | the partners' boxes overlap (IoU at or above 0.30) or their court positions are within 0.6 m |
| `HIDDEN_BEHIND_PARTNER` | one partner is not observed while its last position is within 1.5 m of the other |
| `REACQUIRED_NEAR_PARTNER` | a slot is given a new track while the partner is within 2.0 m |

Any trigger marks **both** slots of that half `UNCERTAIN`. The other half is unaffected. A
slot re-acquired far from its partner stays `CERTAIN`: position does separate them there.

**There is no automatic recovery.** Position and motion are what failed, so they are not
accepted as proof that the pair is resolved. The pair stays `UNCERTAIN` until independent
evidence is supplied through `confirm(slot, evidence)`: a person's confirmation today, an
approved appearance model in future. `confirm` refuses "position", "motion", "velocity" and
"trajectory" as evidence.

No re-identification model was downloaded, introduced or trained. The thresholds are declared
geometry, not tuned on the benchmark.

## 4. Evaluation

`evaluation/doubles/slot_certainty_benchmark.py`: the real tracker and slot assigner on six
generated doubles scenarios, 10 seeds each, 240 frames per run. A slot's original player is
whoever it held over its first 15 frames; a later slot-frame is wrong when the slot holds a
different player. Record: `evaluation/results/doubles_slot_certainty.json`.

| Scenario | Wrong slot-frames | Shown as certain while wrong: before → with the layer | Accuracy on frames marked certain | Slot-frames flagged uncertain | Runs with a swap / flagged |
| --- | --- | --- | --- | --- | --- |
| Partner overlap | 1,304 of 9,083 | **1,304 → 9** | 0.9984 | 37.0% | 7 / 10 |
| Crossing | 0 | 0 → 0 | 1.000 | **32.6%** | 0 / 10 |
| Clean | 0 | 0 → 0 | 1.000 | 3.6% | 0 / 2 |
| Passer-by | 0 | 0 → 0 | 1.000 | 5.0% | 0 / 2 |
| Occlusion (by an opponent) | 0 | 0 → 0 | 1.000 | 0% | 0 / 0 |
| Spectators | 0 | 0 → 0 | 1.000 | 0% | 0 / 0 |

- In the overlap scenario every run that had a swap was flagged; none was missed.
- **The cost is false alarms.** In the crossing scenario no swap happened, and a third of
  slot-frames are flagged anyway. Once flagged, a pair stays flagged for the rest of the clip
  (about 5 s on average here), because nothing can clear it.
- All-frame slot accuracy in the overlap scenario is 0.856 and is unchanged by the layer: it
  flags, it does not fix.

**Measures the brief asks for:**

| Measure | Value |
| --- | --- |
| IDF1, HOTA, ID switches, slot IDF1 | unchanged from the last round (slot IDF1 0.741 in the overlap scenario): the layer changes no assignment. `PLAYER_TRACKING_EVALUATION.md` |
| Duplicate slot assignments | 0, unchanged |
| Unknown identity duration | mean 5.2 s per flagged run in the overlap and crossing scenarios (to the end of the clip) |
| Identity recovery time | **NOT_IMPLEMENTED**: no evidence source exists that could recover an identity |

**Scenarios from the brief:**

| Scenario | Covered |
| --- | --- |
| One partner hides another; both overlap | overlap scenario |
| Players cross | crossing scenario |
| Temporary missed detection | occlusion scenario |
| Spectator enters the court boundary | spectators, passer-by |
| Player exits and re-enters | singles only in the existing generator; doubles NOT_EVALUATED |
| Camera movement | singles only; doubles NOT_EVALUATED |
| Player partially visible; doubles positions change (rotation) | NOT_EVALUATED |

## 5. Tests

`tests/test_doubles_slot_certainty.py`, 13 tests, passing: each trigger, that the other half
stays certain, that doubt does not clear when the partners separate, that only independent
evidence confirms, that the layer never alters the assignment, the recorded benchmark's facts
including the false-alarm cost, and that no model is loaded.

## 6. What remains

1. **Wire it** so the Players page can show "identity uncertain" for a pair. Needs the slot
   view to carry `identity_state`; that code holds owner changes (`OWNER_PATCH_REQUIRED.md`
   2.4).
2. **A way to resolve doubt.** Either a confirmation control on the page (a person says which
   is which; the existing identity review page is the natural place), or an appearance model
   whose licence and training data are verified. Neither exists.
3. **Decide the trade-off.** Flagging a third of crossing frames may be too cautious for a
   coach. The thresholds can be tightened, at the price of missed swaps. That choice needs
   real doubles footage with identity ground truth: NOT_EVALUATED_NO_ELIGIBLE_DATA.
4. Statistics for an uncertain pair (distance, speed, stroke counts per player) should be
   shown per pair, or marked as possibly belonging to the partner. Not implemented.
