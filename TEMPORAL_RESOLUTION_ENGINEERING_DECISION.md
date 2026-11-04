# Engineering Decision — Temporal-Resolution Mismatch

Phase 26 · `experiment_id: TEMPORAL_RESOLUTION/1`

**This document requests decisions. It makes none.** No strategy was promoted to
production, no label was approved, no training was authorised.

Related: `ENG-001-DUPLICATE-CONTACT-OWNERSHIP` (UNRESOLVED, owner UNASSIGNED) in
`PENDING_ENGINEERING_DECISIONS.json`.

---

## 1. Status of the proposed approach

| classification | |
|---|---|
| audit-only | no |
| **experimental-only** | **YES — this is the correct classification** |
| ready for engineering implementation | **no** — see §4 |
| ready for governance review | **no** — it changes nothing a reviewer would rule on |
| ready for training approval | **no** |

Strategy A passes all eleven technical gates and could be implemented tomorrow. It is
*still* classified experimental-only, because implementing it would change nothing: the
dataset it produces is byte-for-byte the dataset that already exists.

---

## 2. Selected strategy

**A — strict one-to-one rejection.** Reject every project event matched by more than one
BFMD annotation.

Selected on the gates, not on yield: it is the only strategy that satisfies the invariant
without depending on evidence that does not exist. It is also the most honest description
of what the corpus already does.

**What it does:** guarantees one project event ↔ at most one annotation ↔ one complete
19-feature vector, deterministically, with every exclusion carrying a reason.

**What it does not do — stated plainly because the counts hide it:**

- It resolves **0 of 711** contested events.
- It discards **1,433 annotations**, including **112 events holding a complete 19-feature
  vector**.
- It produces **759 eligible rows — exactly the number that already existed.** It adds
  nothing.
- The detector still emits one event where two strokes occurred. **The mismatch is
  untouched.**

Anyone reading "a solution was found" should read this section first.

---

## 3. Rejected strategies

### B — temporal sequencing · REJECTED

545 of 662 contradictory groups (82%) have **no free neighbouring project event** — the
detector emitted no second event at all, so there is nothing to sequence onto. Splitting
the single event is unavailable too: median duration **3 frames** against a median
annotation separation of **14 frames**.

For the 117 groups that do have a free neighbour, deciding which annotation moves needs a
boundary rule existing evidence cannot supply. Inventing one is forbidden, so they are
excluded as unresolved rather than guessed.

### C — explicit event ownership · REJECTED (not refuted)

The rule is sound and was declared before evaluation: own the event by its attributed
player; label-independent, deterministic, no proximity preference. In **661 of 662** groups
the colliding strokes are by *opposing* players, so it would discriminate.

It fails on its input: project events carry a **local `track_id` only** (120 of 662, 18%),
the `player` field is empty on every event, and `player_alignment()` reports
`mapping_state = UNAVAILABLE` — no project-track → BFMD-player mapping has ever been built.

**This is the strategy most worth revisiting**, and the only one whose blocker is a missing
component rather than missing information.

### D — human adjudication · DEFINED, CANNOT START

Workflow fully specified, including blind-review requirements and a first-class `UNUSABLE`
outcome. **0 registered reviewers, 0 adjudication records.** No reviewer was invented.

---

## 4. Measured coverage trade-offs

| | before | after Strategy A | delta |
|---|---|---|---|
| matched correspondences | 4,158 | 3,353 | **−805 (−19.4%)** |
| complete 19-feature vectors | 1,139 | 915 | **−224** |
| eligible rows | 759 | **759** | **0** |
| contested events | 711 | 0 retained | −711 |

The third row is the one that matters: **eligible rows do not move.** Strategy A costs
nothing and gains nothing, because Phase 23 already excluded these events. Its only value
is turning an implicit behaviour into a stated rule with tests behind it.

For comparison, the rejected window-narrowing option from Phase 25 costs **1,975 of 4,158
matched correspondences (47.5%)** at ±1 — the only window that removes all collisions.

---

## 5. Remaining unresolved cases

| | count |
|---|---|
| contested events unresolved | **711** |
| …contradictory | 662 |
| …same-label | 49 |
| annotations discarded | 1,433 |
| contested events holding a complete 19-feature vector | 112 |
| resolvable by B if a boundary rule existed | 117 |
| resolvable by C if a track→player mapping existed | ≤120 |
| resolvable by D once reviewers are registered | up to 711 |

No path currently resolves the remaining ~545 events under any strategy. They would need a
detector that emits one event per stroke.

---

## 6. The decisions needed

### ENG-001 — duplicate-contact ownership *(existing, still unresolved)*

Which annotation owns a contested event, and what happens to the others? Strategy A answers
"none, and all are discarded". That is *a* policy, and it needs approving as one rather
than being inherited by default.

### ENG-002 — temporal-resolution detector *(new, raised by this phase)*

**Problem:** the contact detector emits one event where two or three consecutive strokes
occurred. Measured: 711 events, 662 with contradictory labels, all consecutive strokes;
median event duration 3 frames against median stroke separation 14 frames.

**Decision required:** whether to build a detector that emits one event per stroke, or to
accept permanent loss of the contested population.

**Owner:** UNASSIGNED. No owner for the contact-detection layer is recorded anywhere.

**Is a new event detector required?** **Yes, to actually resolve the mismatch.** Every
strategy short of that either excludes the contested events (A, D-today) or refuses for
want of evidence (B, C). Sequencing, ownership and adjudication all operate *downstream* of
a detector that has already merged two strokes into one event.

**Scope if pursued:** separation criterion for consecutive contacts (shuttle direction
reversal is the obvious candidate and is not currently measured for this purpose); event
identity and ordering semantics; one-to-one association guarantees; deterministic tie
handling; a first-class missed-detection state; explicit modelling of the +5…+10 frame
emission lag; and independent validation that does **not** use the stroke labels it is
meant to enable.

**Risk:** high. It replaces a production component every downstream layer depends on, and
re-running the corpus invalidates the current fingerprint.

---

## 7. Required reviewer roles

| role | needed for | registered |
|---|---|---|
| contact-detection / matching layer owner | ENG-001, ENG-002 | **UNASSIGNED** |
| registered badminton domain reviewer | Strategy D; any label assignment | **0** |
| approving authority | `LABEL_MAPPING_APPROVED`, `GOVERNANCE_PERMITS_TRAINING` | **0** |

---

## 8. Required regression tests

Already added (21, all passing) in `src/tests/test_temporal_resolution.py`:
one-event/one-annotation, one-event/one-label, same-label rejection, contradictory
rejection, no implicit tie-break, no label-dependent selection, determinism,
duplicate-vector detection, cross-split leakage, provenance completeness, source-label
separation, unchanged matcher, unchanged training gate, `FIT_CALLS = 0`.

Additionally required **before** any promotion to production: that the chosen policy is
applied identically on re-run; that a collision presented to it is rejected rather than
silently reduced; and — for ENG-002 — that the new detector's association is proven
one-to-one and does not read labels.

---

## 9. Production-change risk

| change | risk |
|---|---|
| implement Strategy A as an explicit rule | **low** — codifies existing behaviour; dataset unchanged |
| narrow the matching window | **high** — global change, −47.5% at ±1, tunes a declared constant against one corpus |
| build a sequencing matcher (B) | **high** — new component, unmeasured benefit |
| build track→player alignment (C) | **medium** — new component, 18% ceiling on its own |
| build a per-stroke detector (ENG-002) | **highest, and the only one that resolves the mismatch** |

---

## 10. Is BFMD suitable for training under the proposed representation?

**Partially, and not yet.**

- **Suitable:** 759 correspondences with one event, one annotation, one complete 19-feature
  vector and clean provenance. Feature extraction loses nothing once a BFMD shot reaches a
  project event.
- **Not suitable as-is:** 711 contested events are unusable under every available strategy,
  and the classes are hit unevenly — `smash` keeps 68 of 133 complete vectors, the worst
  loss, precisely because `block + smash` is the commonest collision.
- **Blocking regardless:** no label mapping is approved, `DEFENCE` is `NOT_ESTABLISHED`,
  `SERVE` has no counterpart, the two BFMD label sources disagree on 10 of 12 labels, and
  no domain reviewer is registered.

So BFMD is suitable as a **source of review candidates**, and not as training data — which
is what the candidate file says on its own header.

---

```
TEMPORAL_RESOLUTION_SOLUTION_FOUND = true
TEMPORAL_RESOLUTION_STATUS = EXPERIMENTAL_ONLY
MISMATCH_ACTUALLY_RESOLVED = false
CONTESTED_EVENTS_RESOLVED = 0
NEW_EVENT_DETECTOR_REQUIRED = true
PRODUCTION_MATCHING_CHANGED = false
TIE_BREAKS_APPLIED = 0
TRAINING_ELIGIBLE = 0
FIT_CALLS = 0
STROKE_CLASSIFIER_TRAINING_APPROVED = false
LEAKAGE_CHECKS_PASSED = false
ENGINEERING_DECISION_REQUIRED = true
GOVERNANCE_REVIEW_REQUIRED = true
```
