# Engineering Decision Request — Duplicate Contact Ownership

`action_id: ENG-001-DUPLICATE-CONTACT-OWNERSHIP` · Phase 24 · **UNRESOLVED**

> **No training-label export or classifier training may proceed until duplicate-contact
> ownership and collision handling have been formally approved.**

**This document requests a decision. It makes none.** No option below is applied,
recommended as adopted, or partially implemented. No annotation was chosen as a winner.

---

## 1. The problem

711 project contact events are each matched by more than one BFMD annotation. In **662**
of them the annotations carry **different** source labels.

Measured, from the existing Phase 23 matching output (nothing re-matched):

- In **all 662**, the colliding annotations are **consecutive strokes inside one rally** —
  652 pairs, 10 triples.
- All 662 sit inside a single rally and a single annotation file.
- The independent manual `shot_type` timeline carries **both** labels over the same frame
  span in all 662.
- Largest pair: **`block + smash`, 249 events.**
- Frame span between the colliding annotations: 1 to 29, median 14.

The project's contact detector emits **one** event where BFMD annotated **two or three
successive strokes**, and the 15-frame matching window is wide enough that both claim it.

**There is no rule anywhere in this repository stating which annotation owns a project
contact event, or what happens when more than one claims it.** That absent rule is the
decision being requested.

---

## 2. Why naive joining creates contradictory training rows

A join on nearest match gives 662 events whose single 19-feature vector carries two
different stroke labels. Every way of proceeding without a decision is unsound:

- **Keep whichever row lands last** — an ownership rule invented by write order, invisible
  in the output.
- **Keep both** — identical feature vectors with contradictory targets. A classifier
  trained on that is being taught that the same input has two answers, and every metric
  computed from it is meaningless.
- **Merge into `block + smash`** — a label that exists in no taxonomy, silently changing
  the task from "which stroke is this" to "which strokes are near this".

106 of the 662 already carry a complete 19-feature vector, so these are not marginal rows
that would be filtered out anyway — they are exactly the rows a training export would
want most.

---

## 3. Why no tie-break was applied

Frame proximity is the obvious tie-break, and it is not used:

- It is prohibited for this phase (safeguards 3 and 4).
- It would not be sound regardless. Only 17 of the 249 `block + smash` collisions contain
  an EXACT (delta 0) match alongside a within-window one. The other 232 have two non-zero
  deltas, and preferring the smaller asserts that the detector's peak frame is nearer the
  true contact of one stroke than the other — which nothing in the data supports.

`TIE_BREAKS_APPLIED = 0`, enforced by regression test.

---

## 4. Why `leakage_checks_passed` remains false

The Phase 23 check `no_feature_record_reused_across_conflicting_labels` fails with 662
events. It was **not** weakened, waived or deleted. It cannot be made to pass by editing —
only by a decision, after which the count legitimately changes.

The regression suite encodes this as a two-way invariant: the check may become `true` only
once this decision is no longer `UNRESOLVED`. It does not freeze the defect; it prevents
the defect being erased silently.

---

## 5. Options — evaluated, none chosen

### Option 1 — Reject all one-to-many matches

| | |
|---|---|
| **Effect on correspondence counts** | Removes 1,433 rows (805 of 4,158 matched, 19.4%). Eligible-for-review set **unchanged at 759** — these rows are already excluded. |
| **Changes matching behaviour?** | No. A post-hoc filter on existing output. |
| **Requires new validation?** | Minimal — the rule is already what the audit does today. |
| **Can create label leakage?** | No. It is the most conservative option. |
| **Can one feature vector represent the result?** | Yes — every surviving event has exactly one annotation. |
| **Implementation risk** | Low. |
| **Domain-review dependency** | None. Pure engineering. |
| **Regression tests required** | That no event with >1 annotation survives; that the 49 same-label groups are dropped too and that this is intended. |

Cost: also discards the 49 same-label groups, where the two annotations agree on the label
and no contradiction exists.

### Option 2 — Reject only contradictory-label collisions

| | |
|---|---|
| **Effect on correspondence counts** | Removes 1,334 rows (763 matched, 18.4%). Retains the 99 same-label rows (42 matched). |
| **Changes matching behaviour?** | No. |
| **Requires new validation?** | Yes — the retained same-label groups still need an ownership rule: two annotations, one event, one vector. The contradiction is gone but the duplication is not. |
| **Can create label leakage?** | Yes, if unresolved: the same feature vector could appear twice with the same label, inflating that class and duplicating a row across a train/test split. |
| **Can one feature vector represent the result?** | Only after the same-label duplication is also resolved. |
| **Implementation risk** | Medium — it looks complete but leaves a second, quieter problem. |
| **Domain-review dependency** | None for the rejection; the retention needs an ownership rule. |
| **Regression tests required** | That no contradictory group survives; **and** that a retained same-label group yields exactly one row, never two. |

### Option 3 — Narrow the matching window

Measured sweep (hypothetical, not applied — computed by truncating existing matches):

| window ±N | collisions remaining | matched retained | matched lost |
|---|---|---|---|
| 15 (current) | 711 | 4,158 | 0 |
| 10 | 123 | 3,748 | 410 |
| 8 | 30 | 3,657 | 501 |
| 5 | 3 | 3,554 | 604 |
| 3 | 1 | 3,425 | 733 |
| **1** | **0** | 2,183 | **1,975 (47.5%)** |

| | |
|---|---|
| **Effect on correspondence counts** | 410–1,975 matched rows lost depending on N. |
| **Changes matching behaviour?** | **Yes — directly.** Forbidden this phase; requires explicit authorisation. |
| **Requires new validation?** | Yes, extensive. The window is a declared, untuned constant; changing it to make an external corpus join cleanly is tuning it against that corpus. |
| **Can create label leakage?** | No new leakage, but it silently drops real correspondences. |
| **Can one feature vector represent the result?** | Only at ±1, which costs nearly half the matched data. |
| **Implementation risk** | High — a global change to fix a local problem. |
| **Domain-review dependency** | None, but a contact-layer owner must authorise it. |
| **Regression tests required** | Full re-validation of contact matching; the sweep re-run as measurement, not justification. |

**The sweep kills the easy answer:** no window both removes the collisions and keeps the
data. The collisions are not a tuning artefact.

### Option 4 — Formal temporal / event-sequencing matcher

Match the BFMD stroke *sequence* to the project event *sequence* within a rally, instead
of matching each annotation independently to its nearest event.

| | |
|---|---|
| **Effect on correspondence counts** | Unknown until built. Could raise correspondence above 4,158 by resolving order rather than proximity. |
| **Changes matching behaviour?** | **Yes — replaces it.** |
| **Requires new validation?** | Yes, the most of any option: a new matcher needs its own correctness evidence. |
| **Can create label leakage?** | Yes if the alignment is fitted to the labels it is meant to predict. |
| **Can one feature vector represent the result?** | Yes — a sequence alignment is one-to-one by construction. |
| **Implementation risk** | High effort, highest potential value. |
| **Domain-review dependency** | None to build; domain review still required before any label is approved. |
| **Regression tests required** | Determinism; one-to-one guarantee; behaviour when counts differ between the two sequences; no fitting to labels. |

This is the only option that addresses the *cause* — the detector and the annotation
disagree on how many strokes occurred — rather than discarding the symptom. It is also the
only one whose benefit is currently unmeasured, and that should not be presented as if it
were a benefit.

### Option 5 — Permit multi-label targets

| | |
|---|---|
| **Effect on correspondence counts** | Removes nothing; 662 events gain a 2–3 label target. |
| **Changes matching behaviour?** | No, but it changes the **task definition**. |
| **Requires new validation?** | Yes — a different task needs a different evaluation policy, and the existing twenty thresholds are unset. |
| **Can create label leakage?** | Yes. A multi-label target encodes *which strokes were nearby*, which is partly what the model should be inferring. |
| **Can one feature vector represent the result?** | Only under a task nobody has specified. |
| **Implementation risk** | High and partly invisible — the harm is conceptual, not a crash. |
| **Domain-review dependency** | **Yes, mandatory.** A combination like `block + smash` is not a stroke; declaring it a target is a taxonomy change. |
| **Regression tests required** | Taxonomy admits the combination; the active label set is explicitly unlocked; evaluation policy approved first. |

### Option 6 — Human adjudication

| | |
|---|---|
| **Effect on correspondence counts** | Removes nothing until adjudicated; potentially recovers up to 662 events. |
| **Changes matching behaviour?** | No. |
| **Requires new validation?** | Yes — an adjudication protocol and inter-rater policy. |
| **Can create label leakage?** | No, if adjudication is blind to model output. |
| **Can one feature vector represent the result?** | Yes, once a reviewer says which stroke the event is. |
| **Implementation risk** | Low technically; the cost is reviewer time — 662 events, 106 of them with complete vectors. |
| **Domain-review dependency** | **Yes, entirely.** No registered badminton domain reviewer exists. |
| **Regression tests required** | Adjudications are append-only with reviewer provenance; an unadjudicated collision stays excluded. |

### Option 7 — Explicit ownership model for project contact events

Declare, as a first-class rule, what it means for an annotation to *own* a contact event —
independently of how the match was found.

| | |
|---|---|
| **Effect on correspondence counts** | Depends on the rule chosen. |
| **Changes matching behaviour?** | Yes, in the sense that ownership becomes part of the output contract. |
| **Requires new validation?** | Yes — the rule needs its own tests. |
| **Can create label leakage?** | No, if ownership is decided on evidence independent of the label. |
| **Can one feature vector represent the result?** | Yes — that is precisely what an ownership rule guarantees. |
| **Implementation risk** | Medium. |
| **Domain-review dependency** | Only if the rule uses stroke semantics. |
| **Regression tests required** | Exactly one owner per event; determinism; an unowned event is excluded, never defaulted. |

This option is **compatible with several of the others** — it is the contract, and 1, 2, 4
or 6 are ways of satisfying it. It is listed separately because the missing contract is the
actual gap: the others are mechanisms, this is the rule they would implement.

---

## 6. The decision needed

**Choose a duplicate-contact policy and declare an ownership rule for project contact
events.** Specifically:

1. When more than one BFMD annotation matches one project contact event, **which one owns
   it** — or is the event excluded entirely?
2. What happens to the annotations that do not own it: rejected, retained as separate
   records, or referred for adjudication?
3. Do the 49 same-label collisions follow the same rule as the 662 contradictory ones?
4. Is the 15-frame matching window authorised to change, and if so on what evidence?

### Owner and approvers

| role | who |
|---|---|
| **Decision owner** | **UNASSIGNED.** No owner for contact-event ownership or collision handling is recorded anywhere in this repository. |
| Recommended owner | the owner of the contact-detection and matching layer |
| Required approver (engineering) | contact-detection / matching layer owner |
| Required approver (domain) | a registered badminton domain reviewer — **only** for options 5 and 6, which assign or adjudicate labels. Currently **zero** registered. |

**No person, team or reviewer was invented to fill these fields.** `UNASSIGNED` is the
correct value until a real owner exists.

### Acceptance criteria

1. A written policy names which annotation owns an event when more than one matches.
2. It states what happens to the others: rejected, retained separately, or adjudicated.
3. It is deterministic — same inputs, same result.
4. No contradictory-label row can reach a training export under it.
5. Regression tests cover the chosen behaviour, **including the case where a collision is
   correctly rejected**.
6. The effect on the 4,158 matched correspondences is measured and published **before**
   adoption, not after.
7. If the policy assigns any label, a registered badminton domain reviewer approved it.

---

## 7. Consequences of leaving this unresolved

- **No training-label export may be produced.** Any export built today would contain 662
  contradictory rows or would resolve them by an unapproved rule.
- `leakage_checks_passed` stays `false`, so the Phase 23 dataset cannot be declared clean.
- 662 events, including **106 with complete 19-feature vectors**, stay excluded — the
  largest single recoverable block of candidates in the corpus.
- `smash` is the worst-affected class: 133 complete vectors but only 68 eligible, almost
  entirely due to `block + smash`.
- The `DEFENCE` question gets harder, not easier: `block` is both the most-proposed
  `DEFENCE` source and the most collision-prone label.

**This blocker is independent of the governance blockers.** Resolving it does not unblock
training, and resolving governance does not resolve it. Both must clear.

---

```
ENGINEERING_DECISION_REQUIRED = true
DECISION_ID = ENG-001-DUPLICATE-CONTACT-OWNERSHIP
DECISION_STATUS = UNRESOLVED
OWNER = UNASSIGNED
TIE_BREAKS_APPLIED = 0
PRODUCTION_MATCHING_CHANGED = false
LEAKAGE_CHECKS_PASSED = false
STROKE_CLASSIFIER_TRAINING_APPROVED = false
GOVERNANCE_REVIEW_REQUIRED = true
```
