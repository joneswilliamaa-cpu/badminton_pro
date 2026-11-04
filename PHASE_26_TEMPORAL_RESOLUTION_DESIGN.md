# Phase 26 — Temporal-Resolution Design and Offline Evaluation

`experiment_id: TEMPORAL_RESOLUTION/1` · **EXPERIMENTAL_ONLY**

Four strategies designed, implemented in isolation, and evaluated offline against the
unchanged baseline. No production matcher, detector, taxonomy or gate was changed. No
model was trained. No tie-break was applied. No winning annotation was selected.

---

## 1. The finding, before anything else

> **All four strategies resolve ZERO of the 711 contested events.**
>
> Each reaches a valid one-event/one-label dataset purely by **excluding** them, and not
> one yields a single eligible row more than the simplest strategy. The
> temporal-resolution mismatch itself is **not resolved** by any of them.

Strategy A passes every technical gate in Step 5 — deterministically, with auditable
exclusions and no production change — so a technically viable strategy exists. But it
satisfies the invariant **by exclusion, not by resolution**, and it is behaviourally
identical to what Phase 23 already does. It formalises the status quo; it does not fix the
detector.

---

## 2. Baseline verified (Step 1)

Every one of the eleven required values matched. **No discrepancy — nothing to report.**

| quantity | expected | observed |
|---|---|---|
| BFMD annotations | 11,301 | 11,301 |
| matched correspondences | 4,158 | 4,158 |
| duplicate-contact groups | 711 | 711 |
| contradictory collision groups | 662 | 662 |
| same-label collision groups | 49 | 49 |
| involved annotations | 1,433 | 1,433 |
| collision rows eligible | 0 | 0 |
| complete vectors before exclusion | 1,139 | 1,139 |
| previously review-eligible rows | 759 | 759 |
| production window (frames) | ±15 | ±15 |
| ±1 sweep loss | 1,975 | 1,975 |

Inputs read and hashed: the Phase 23 audit outputs, Phase 24 collision outputs, the Phase
25 resolution-mismatch record, BFMD `hit_inferred` and timeline annotations, project
contact events (8,476), existing feature vectors, the matching implementation, the taxonomy
and the governance files.

---

## 3. The invariant being enforced (Step 2)

> One project event must map to at most one approved annotation and one approved stroke
> label.

Per final candidate: exactly one project event · at most one BFMD annotation · exactly one
approved training label (**none exist — all are `null`**) · exactly one complete 19-feature
vector · one source video · no cross-video joins · no duplicate vector across splits · no
contradictory labels · complete provenance · an explicit rejection reason for every
excluded row.

**A collision is never silently resolved.** Every exclusion carries a reason code, and
`test_10` asserts that no strategy resolved a contested event.

---

## 4. Strategy A — strict one-to-one rejection

Reject every project event matched by more than one BFMD annotation.

| measure | value |
|---|---|
| retained matched correspondences | 3,353 of 4,158 (−805) |
| retained complete 19-feature vectors | 915 of 1,139 (−224) |
| **eligible rows** | **759** (unchanged) |
| rejected contradictory collisions | 662 |
| rejected same-label collisions | 49 |
| collision groups remaining | **0** |
| duplicate feature vectors / cross-split | 0 / 0 |
| deterministic on re-run | yes |

Class distribution of the 759: `net_shot` 349, `lift` 161, `drop` 73, `smash` 68,
`clear` 63, `drive` 45.

**Eligible rows are unchanged at 759** because the contested events were already excluded
in Phase 23. Strategy A is not an improvement; it is the current behaviour stated as a
rule.

---

## 5. Strategy B — temporal sequencing · REJECTED

Can a consecutive stroke be re-associated with a *different* project event?

| evidence | value |
|---|---|
| contradictory groups with a **free** neighbouring project event | **117 of 662** |
| contradictory groups with **no** free neighbour | **545 of 662 (82%)** |
| project event duration (frames) min / median / max | 1 / **3** / 14 |
| BFMD annotation separation (frames) min / median / max | 1 / **14** / 29 |

Two independent reasons this cannot work on existing data:

1. **There is nothing to sequence onto.** For 545 of 662 groups the detector emitted *no
   second event at all*. The second stroke was not detected — you cannot assign an
   annotation to an event that does not exist.
2. **The event cannot be split.** Its median duration is **3 frames** while the two
   annotations are a median of **14 frames** apart. A 3-frame event does not span both
   contacts, so there is no internal boundary to cut.

Even for the 117 groups with a free neighbour, deciding *which* annotation moves requires a
boundary rule that existing evidence cannot supply. Inventing one is forbidden, so those
123 events (117 contradictory + 6 same-label) are recorded as **unresolved and excluded**
rather than guessed.

---

## 6. Strategy C — explicit event ownership · REJECTED

**Rule, declared before evaluation:** an event is owned by the annotation whose hitter
matches the event's attributed player. Deterministic, label-independent, no proximity
preference, no class-frequency preference.

| evidence | value |
|---|---|
| contradictory groups whose annotations differ by **side** | **661 of 662** |
| contradictory groups whose annotations differ by **player** | **661 of 662** |
| project events carrying a `track_id` | **120 of 662 (18%)** |
| project events carrying a **player identity** | **0** |
| `player_alignment()` mapping state | **`UNAVAILABLE`** |

The rule would discriminate — in 661 of 662 groups the colliding strokes are by *opposing*
players, exactly as a smash and the block returning it would be. It still fails, on its
input rather than its logic:

- Project events carry a **local `track_id` only**, and the `player` field is empty on
  every event. A track is not a player.
- `bfmd_audit_service.player_alignment()` reports `mapping_state = UNAVAILABLE`: no
  project-track → BFMD-player mapping has ever been built. Its own note is explicit —
  *"every step is possible and none has been done."*
- Even with the mapping, only 120 of 662 events are attributed at all, capping the strategy
  at **18%** of contested events.

**Rejected as not evaluable today — not refuted.** This is the strategy most worth
revisiting, and Section 9 records what it would need.

---

## 7. Strategy D — human adjudication · DEFINED, CANNOT START

A blind review workflow, defined in full in
`TEMPORAL_RESOLUTION_STRATEGY_COMPARISON.json`.

**Evidence packet:** the video segment spanning the event, the event frame, start/end and
duration, the 2–3 BFMD annotation frames, rally context and stroke ordinals, and the frame
deltas.

**Withheld from the reviewer:** any model prediction, any proposed training label, which
annotation the matcher would have chosen, any proximity ranking or default, and the other
reviewer's decision until both are recorded. *Showing a default converts adjudication into
confirmation.*

**Permitted outcomes:** stroke is X · stroke is Y · neither · **UNUSABLE**. The last is
first-class: a protocol with no refusal option produces a forced answer.

**Recorded per decision:** reviewer role and id, evidence packet id, decision, confidence,
disagreement, adjudication result, unresolved status, qualification basis, rationale,
timestamp, protocol and taxonomy versions.

**Disagreement handling** is governed by the inter-rater policy — which is **not approved**
and declares no agreement statistic or threshold. That policy must be approved *before*
adjudication begins, never after the disagreement rate is known.

| current state | |
|---|---|
| registered badminton domain reviewers | **0** |
| adjudication records | **0** |
| contested events needing review | 711 (112 with a complete vector) |

**No reviewer was invented and no row was marked approved.** The workflow resolves nothing
today.

---

## 8. Offline comparison (Step 4)

| | A | B | C | D |
|---|---|---|---|---|
| eligible rows | 759 | 759 | 759 | 759 |
| retained matched | 3,353 | 3,353 | 3,353 | 3,353 |
| retained complete-19 | 915 | 915 | 915 | 915 |
| collision groups remaining | 0 | 0 | 0 | 0 |
| contradictory remaining | 0 | 0 | 0 | 0 |
| same-label remaining | 0 | 0 | 0 | 0 |
| duplicate vectors / cross-split | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| unresolved events | 0 | 123 | 126 | 0 |
| **contested events resolved** | **0** | **0** | **0** | **0** |
| rows gained over A | +0 | +0 | +0 | +0 |
| satisfies invariant by | EXCLUSION | EXCLUSION | EXCLUSION | EXCLUSION |
| deterministic | yes | yes | yes | yes |
| technical gates | **PASS** | PASS | PASS | PASS |

**B, C and D pass only because they degenerate into A.** Each identifies contested events
it might address (123 and 126 respectively), refuses to assign them, and excludes them —
which is what A does directly. Reading "all four pass" as "all four work" would be wrong,
which is why `contested_events_resolved` and `additional_eligible_rows_vs_strategy_A` are
reported beside the gates and asserted in `test_10` and `test_11`.

This is also why the comparison was **not** optimised for retained rows: no strategy
retains more, and one that did would have had to select a winner.

---

## 9. Acceptance gates (Step 5) — Strategy A

| gate | result |
|---|---|
| every retained event has at most one annotation | PASS |
| every retained row has one label | PASS |
| no contradictory duplicate remains | PASS |
| no same-label duplicate remains | PASS |
| no feature vector in multiple splits | PASS |
| all provenance complete | PASS |
| all source labels remain separate | PASS |
| no label-dependent selection rule | PASS |
| results are deterministic | PASS |
| all exclusions are auditable | PASS |
| does not alter production behaviour | PASS |

**11 / 11 pass.** What that does *not* mean is recorded in
`TEMPORAL_RESOLUTION_APPROVAL_GATES.json` and asserted by `test_20`: it does not mean the
mismatch is resolved (0 of 711), that training is authorised, that any mapping is approved,
or that the dataset grew — it is identical to before.

---

## 10. Tests

```
.venv313/Scripts/python.exe -u scripts/run_tests.py test_temporal_resolution \
  test_duplicate_contact_collisions test_bfmd_bridge test_rally_segmentation \
  test_stroke_model_training
```

409 s — **277 passed, 0 failed**, of which **21 are new** in
`src/tests/test_temporal_resolution.py`: one-event/one-annotation, one-event/one-label,
same-label rejection, contradictory rejection, no implicit tie-break, no label-dependent
selection, determinism, duplicate-vector detection, cross-split leakage, provenance
completeness, source-label separation, unchanged production matcher, unchanged training
gate, and `FIT_CALLS = 0`.

*Skipped is 0 by construction* — the runner has no skip state. No test was skipped, and
none is described as passed without having run.

---

## 11. Preservation — 18 / 18

`TRAINING_ELIGIBLE = 0` · `FIT_CALLS = 0` · test reads 0 · window still ±15 · tie-breaks 0
· fingerprint `40e22e01…f497c` · purge count 491 · schema 19 unchanged · `DEFENCE`
`NOT_ESTABLISHED` · `LABEL_MAPPING_APPROVED` and `GOVERNANCE_PERMITS_TRAINING` both
`BLOCKED` · Phase 25's 17 gates unchanged at 2 PASS / 15 BLOCKED.

---

```
PHASE_26_STATUS = COMPLETE
TEMPORAL_RESOLUTION_SOLUTION_FOUND = true
TEMPORAL_RESOLUTION_STATUS = EXPERIMENTAL_ONLY
PRODUCTION_MATCHING_CHANGED = false
TIE_BREAKS_APPLIED = 0
TRAINING_ELIGIBLE = 0
FIT_CALLS = 0
STROKE_CLASSIFIER_TRAINING_APPROVED = false
LEAKAGE_CHECKS_PASSED = false
ENGINEERING_DECISION_REQUIRED = true
GOVERNANCE_REVIEW_REQUIRED = true
```
