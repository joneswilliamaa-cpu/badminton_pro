# Hitter-side attribution after a missed contact (O1)

For engineers and the project owner. Date: 2026-11-13. Phase B2. Evidence label:
**SYNTHETIC_ONLY**. No real-contact accuracy is claimed anywhere in this report.

## 1. Outcome

| Question | Answer |
| --- | --- |
| Does attribution behave safely after a missed contact? | With the new policy, on synthetic rallies: yes. It attributes 71% of contacts that follow a miss, at 0.94 accuracy, and marks the rest `HITTER_UNKNOWN`. The decoder alone attributes all of them at 0.69 |
| Is it in the product? | **No.** It is a separate module, opt-in, not wired: the service that would call it is hash-pinned |
| Status: HITTER_ATTRIBUTION_REMEDIATED | **PARTIAL** |

## 2. How attribution works today

`src/contact/association.py` (hash-pinned) assigns each detected contact a court side with a
two-state decoder over the rally:

| Evidence it uses | Role |
| --- | --- |
| Per-contact cues: nearest wrist distance, shuttle direction before and after, shuttle position, rally oscillation | the "emission" |
| Alternation: consecutive contacts are on opposite sides, with a probability of a same-side pair that depends on the frame gap | the "transition" |

It also publishes the court-position cue on its own (`side_geometric`). It does not use track
identity or racket proximity, and it assumes the contacts it is given are nearly all of them.

**Why it fails.** The transition table was measured on a detector that missed few contacts.
On the synthetic rallies the served detector's recall is about 0.60. After one missed contact
the alternation phase is inverted, and the transition term outweighs the per-contact cues.

## 3. The new policy

`src/contact/side_evidence.py`. It does not re-decode and does not edit the decoder. It reads
what is already published for each detected contact and classifies it:

| Situation | Result |
| --- | --- |
| The decoder's side and the position cue agree | `HITTER_ATTRIBUTED` |
| They disagree | `HITTER_UNKNOWN`, reason `POSITION_CUE_AND_SEQUENCE_DISAGREE`, both candidates kept |
| Only the decoder's side exists, and a contact was probably missed earlier in the rally | `HITTER_UNKNOWN`, reason `ONLY_SEQUENCE_CUE_AFTER_PROBABLE_MISSED_CONTACT` |
| Only the decoder's side exists, no doubt upstream, confidence at or above the floor | `HITTER_ATTRIBUTED` |
| No side published | `HITTER_UNKNOWN` |

The brief's distinctions:

| Concept | In the output |
| --- | --- |
| Observed contact | every detected contact: `contact_state: OBSERVED` |
| Inferred contact | a gap long enough that a contact was probably missed: listed under `inferred_gaps` with `contact_state: INFERRED` and **no hitter** |
| Missed or unknown contact | not invented; only the gap is reported |
| Candidate hitter | `candidates`: the sides the two cues named |
| Confirmed hitter | `hitter_side`, only when `HITTER_ATTRIBUTED` |
| Confidence | the decoder's posterior, passed through and marked `confidence_calibrated: false` |

The previous hitter is never copied forward. Doubt carries downstream until two cues agree
again, which re-anchors the rally.

**Constants, and where they come from.** Neither was tuned on the benchmark.

| Constant | Value | Source |
| --- | --- | --- |
| Gap that signals a missed contact | 55 frames at 30 fps (1.83 s), scaled by frame rate | the decoder's own measured table: its last bucket, where same-side pairs become likely again, starts at 55 frames |
| Confidence floor for a sequence-only attribution | 0.60 | declared |

## 4. Evaluation

`evaluation/attribution/side_evidence_benchmark.py`: the served contact model on 90 generated
rallies (singles, doubles, and rallies with a shuttle occlusion), with a seed no other
benchmark uses. Record: `evaluation/results/side_evidence.json`.

| Contacts scored | Decoder today | Position cue alone | New policy: accuracy when attributed | New policy: share attributed | Wrong attributions: decoder → policy |
| --- | --- | --- | --- | --- | --- |
| All (249) | 0.803 | 0.917 | **0.949** | 0.779 | 49 → 10 |
| After a detected contact (109) | 0.954 | 0.853 | 0.958 | 0.881 | 5 → 4 |
| **After a missed contact (131)** | **0.695** | 0.967 | **0.936** | 0.710 | **40 → 6** |
| First detected contact of a rally (9) | 0.556 | 1.000 | 1.000 | 0.556 | 4 → 0 |

- Both numbers matter for the policy: it is more accurate **because** it declines 22% of
  contacts. The contacts it declined after a miss are ones the decoder got right only 10.5% of
  the time, so the declines are well aimed.
- It costs nothing where the decoder was already right (0.954 → 0.958 after a detected
  contact).
- Missed-contact inference: 18 gaps flagged, all 18 really contained a missed contact. It
  finds few of them (18 of 83 missed contacts): most misses do not leave a gap this long.
  It is a precise signal, not a complete one.
- All 55 `HITTER_UNKNOWN` verdicts in this run came from cue disagreement.

**Scenarios from the brief:**

| Scenario | Covered |
| --- | --- |
| Contact detected / contact missed | yes (the table) |
| Shuttle occluded | yes: every fifth rally has a shuttle gap around a contact |
| Doubles side transitions | yes: every third rally is doubles |
| Contact delayed | partly: matching allows 4 frames |
| Player overlap, player crossing, camera movement | **no**: the generator does not produce them. NOT_EVALUATED |

## 5. Tests

`tests/test_side_evidence.py`, 16 tests, passing: the rules on hand-built events (agreement,
disagreement, doubt after a probable miss, re-anchoring, no copying of the previous hitter,
inferred gaps with no hitter, rally breaks, frame-rate scaling, the confidence floor, input
not modified), the recorded benchmark's quoted facts, and that the pinned decoder still
matches its pinned hash.

## 6. What it does not do

- **Not wired.** `contact_stroke_service.py` is fingerprint-pinned, so the dashboard still
  shows the decoder's side for every contact. Wiring it is an owner patch
  (`OWNER_PATCH_REQUIRED.md` 2.3) and needs the pages to learn to show "hitter unknown".
- **Not validated on real contacts.** On this synthetic data the position cue is unusually
  good (0.92). On real footage, with real pose and court errors, it may not be, and the
  balance between attributing and declining will differ. NOT_EVALUATED_NO_ELIGIBLE_DATA.
- **An observation, not adopted:** when the two cues disagreed after a miss, the position cue
  was usually the right one. A policy that trusted it there would attribute everything at
  roughly 0.93 on this data. That rule was seen in the results, so adopting it would be
  fitting to the benchmark. It is recorded here as a hypothesis to test on real contacts.
- It attributes a **side**, not a person. In doubles a side is two people.
- The root cause, a detector recall of about 0.60 on this data, is untouched.
