# Duplicate Contact Collision Investigation

Phase 24 · `investigation_id: DUPLICATE_CONTACT_COLLISION/1`
**Read-only investigation. Nothing was re-matched, no tie-break applied, no winner
chosen, no label merged or approved, no model trained.**

---

## 1. What was found, in one paragraph

711 project contact events are each matched by more than one BFMD annotation. In **662**
of them the annotations carry **different** source labels. The investigation asked what
those collisions actually are, and the answer is unambiguous:

> **In all 662 contradictory collisions, the colliding annotations are consecutive
> strokes within a single rally** — 652 two-annotation groups (every one consecutive) and
> 10 three-annotation groups (every one three-in-a-row). All 662 lie inside one rally and
> one annotation file, and in all 662 the independent manual `shot_type` timeline also
> carries both labels across the same frame span.

This is not mislabelling and not an annotation defect. It is a **resolution mismatch**:
the project's contact detector emits one event where BFMD annotated two or three
successive strokes, and the 15-frame matching window is wide enough for both to claim it.

**No policy was applied.** All 1,433 involved rows remain `INELIGIBLE_DUPLICATE`, and
`leakage_checks_passed` remains `false`.

---

## 2. Inputs verified (Step 1)

The Phase 23 correspondence output is the **sole source of truth** for which annotation
matched which event. Nothing was re-matched.

| input | bytes | sha256 (first 16) |
|---|---|---|
| `BFMD_STROKE_CLASSIFICATION_CANDIDATES.jsonl` | 6,069,881 | `114520a7fb2061d7` |
| `BFMD_STROKE_LABEL_COUNTS.json` | 17,322 | `917f38acdaf4e2b4` |
| `BFMD_STROKE_LABEL_COUNTS.csv` | 1,971 | `28d8268546182c7b` |
| `BFMD_STROKE_CLASSIFICATION_READINESS.json` | 16,974 | `c2aa8697acb8b2d0` |
| `BFMD_STROKE_CLASSIFICATION_DATA_AUDIT.md` | 22,356 | `074496bc277a1bc1` |
| `PHASE_23_MANIFEST.json` | 4,825 | `2da3c4d1a113e415` |
| `SHOT_LABEL_TAXONOMY.json` | 14,336 | `a4b6484598e61189` |
| `STROKE_DEFINITION_APPROVAL.json` | 6,707 | `7806d7146601f3ba` |
| `BFMD_GOVERNANCE_HANDOFF.md` | 8,908 | `6e402918f4f1f499` |
| `BFMD_GOVERNANCE_NEXT_ACTIONS.md` | 10,218 | `687b7dc8f77c3bfe` |

Also read (read-only): BFMD `hit_inferred` annotations (11,301 hits, 12 files, 1,053
rallies), the `shot_type` manual timeline, and the live services reporting contact events,
feature vectors, governance gates and training state. Feature schema
`stroke_feature_schema/1`, width 19, unchanged.

Existing tests covering matching, provenance, leakage and training gates:
`test_bfmd_bridge.py` (47), `test_bfmd_dataset.py` (38), `test_bfmd_freeze_audit.py` (37),
`test_final_training_dataset.py` (77), `test_stroke_model_training.py` (71),
`test_rally_segmentation.py` (113). All were passing before this phase and after it.

---

## 3. Reconciliation — all counts hold

The investigation stops and reports if anything fails to reconcile. Nothing did.

| quantity | expected | observed | reconciles |
|---|---|---|---|
| correspondence rows | 7,468 | 7,468 | ✅ |
| distinct project events | — | 6,746 | — |
| collision groups | 711 | 711 | ✅ |
| contradictory groups | 662 | 662 | ✅ |
| same-label groups | 49 | 49 | ✅ |
| involved rows | 1,433 | 1,433 | ✅ |

`6,035 non-collision + 711 collision = 6,746 events.`
`1,334 contradictory rows + 99 same-label rows = 1,433.`

---

## 4. Collision groups (Step 2) and classification (Step 3)

| category | groups |
|---|---|
| `NOT_A_COLLISION` | 6,035 |
| `DUPLICATE_CONTRADICTORY_LABEL` | **662** |
| `DUPLICATE_SAME_LABEL` | 49 |
| `DUPLICATE_SAME_SOURCE_DIFFERENT_SOURCE_LABEL` | **0 — see below** |
| `DUPLICATE_UNRESOLVED` | 0 |

### Why `DUPLICATE_SAME_SOURCE_DIFFERENT_SOURCE_LABEL` is empty

It is **not** empty because nothing matched it — it is empty because it cannot be a
separate exclusive class in this corpus. A project contact event belongs to exactly one
match, and each match has exactly one `hit_inferred` annotation file. Every contradictory
collision is therefore *also* same-source. The property is recorded on every group as
`all_from_one_source_file`, which is **true for all 711**, rather than being dropped.

If a second annotation source were ever joined in, the category would become reachable and
the distinction would start to matter. It is kept in the vocabulary for that reason.

### `DUPLICATE_UNRESOLVED` is 0

Every group carried a source label, a source file, a frame and a match type. Nothing was
unclassifiable, so nothing was parked in the catch-all.

### Composition of the 662 contradictory groups

| property | value |
|---|---|
| annotations per group | 652 groups of 2, 10 groups of 3 |
| all annotations in one rally | 662 / 662 |
| all annotations from one source file | 662 / 662 |
| **consecutive strokes in the rally** | **662 / 662** (652 pairs + 10 triples) |
| manual timeline carries both labels over the span | 662 / 662 |
| BFMD frame span min / median / max | 1 / 14 / 29 |
| groups containing a complete 19-feature vector | 106 |
| event status: CANDIDATE / AMBIGUOUS / REJECTED | 379 / 206 / 77 |
| distinct label combinations | 47 |
| rows where a tie-break was applied | **0** |

The 49 same-label groups behave the same way: 48 of 49 are consecutive strokes carrying
the *same* label — two successive net shots, for example — collapsing onto one event.

---

## 5. The `block + smash` pattern and the other frequent pairs (Step 4)

Top 10 of 47 contradictory label combinations:

| labels | groups | rows | exact | within-window | consecutive strokes | max span | groups w/ complete-19 |
|---|---|---|---|---|---|---|---|
| `block + smash` | **249** | 498 | 17 | 309 | **249 / 249** | 23 | 47 |
| `drive + smash` | 69 | 138 | 7 | 75 | 69 / 69 | 17 | 12 |
| `net_shot + serve` | 33 | 66 | 0 | 24 | 33 / 33 | 23 | 1 |
| `block + drive` | 32 | 64 | 2 | 34 | 32 / 32 | 20 | 5 |
| `drive + press` | 26 | 52 | 3 | 25 | 26 / 26 | 19 | 2 |
| `drive + drop` | 23 | 46 | 2 | 26 | 23 / 23 | 18 | 3 |
| `drive + push` | 19 | 40 | 2 | 23 | 17 / 19 | 24 | 4 |
| `drop + net_shot` | 18 | 36 | 1 | 13 | 18 / 18 | 22 | 1 |
| `lift + smash` | 12 | 24 | 1 | 11 | 12 / 12 | 15 | 4 |
| `drive + net_shot` | 12 | 24 | 3 | 5 | 12 / 12 | 21 | 3 |

The 10 three-annotation groups are all `push`/`drive`/`press`/`block`-flavoured runs, e.g.
`drive → press → block` at rally ordinals 10, 11, 12, and `push → smash → drive` at
ordinals 1, 2, 3.

### What the data supports, and what it does not

**Supported by the data:**

- The two annotations in a `block + smash` collision are **always** adjacent strokes in
  the same rally (249 of 249), separated by at most 23 frames.
- The manual timeline independently carries both labels over that span in every case, so
  the pair is not an artefact of how `hit_inferred` was derived.
- The pattern is spread across matches and source files rather than concentrated in one
  file — it is a corpus-wide property, not a bad annotation batch.

**Stated cautiously, because the data does not establish it:** the *interpretation* that
a smash and the block returning it are physically two strokes a few frames apart is
consistent with every measurement above, and it is the natural reading of "consecutive
strokes in one rally". But nothing here independently verifies the physical event — no
video was inspected and no domain reviewer ruled on it. **It is offered as the most
plausible explanation, not as a validated conclusion.** The engineering decision in §6
does not depend on which interpretation is correct; it depends only on the measured fact
that two annotations claim one event.

---

## 6. Why naive joining would be wrong

Joining BFMD labels to project events by nearest-match would produce, for these 662
events, a single feature vector carrying two different stroke labels. Three ways that
could go, all bad:

1. **Silently keep one** — whichever row happens to be written last wins. Non-deterministic
   in effect, invisible in the output, and it invents an ownership rule nobody approved.
2. **Keep both rows** — the same feature vector appears twice with contradictory targets.
   A classifier trained on that learns that identical inputs have two different answers,
   and every accuracy figure computed on it is meaningless.
3. **Merge into a multi-label target** — changes the task from "which stroke is this" to
   "which strokes are near this", which nobody specified, and creates a label combination
   (`block + smash`) that exists in no taxonomy.

The largest single block of this is `block + smash` at 249 events. `block` is also the
label most often proposed as a `DEFENCE` source — so the worst-affected pair sits exactly
on top of the most contested open domain question.

---

## 7. Why no tie-break was applied

Frame proximity is the obvious tie-break and it is **not** used, for two reasons:

1. **It is forbidden this phase.** Safeguards 3 and 4 prohibit selecting a winning
   annotation and prohibit using frame proximity as an implicit tie-break.
2. **It would not be sound even if permitted.** 17 of the 249 `block + smash` collisions
   contain an EXACT match (delta 0) alongside a within-window one, so proximity would
   resolve those; but the remaining 232 have two non-zero deltas, and choosing the smaller
   would be asserting that the detector's peak frame is closer to the true contact of one
   stroke than the other — a claim nothing in the data supports.

`TIE_BREAKS_APPLIED = 0`, asserted in the artefacts and enforced by
`test_duplicate_contact_collisions.test_10`.

---

## 8. Why `leakage_checks_passed` remains false

The Phase 23 check `no_feature_record_reused_across_conflicting_labels` fails with 662
events. It remains failing and was **not** weakened, waived or deleted.

Making it pass requires a decision, not an edit. The regression test `test_16` encodes
exactly that: the check may only become `true` once the pending engineering decision is no
longer `UNRESOLVED`. That invariant is written to hold in **both** directions, so it does
not freeze the defect in place — it only prevents the defect being erased without a
decision.

---

## 9. Policy options evaluated, none implemented (Step 5)

See `DUPLICATE_CONTACT_ENGINEERING_DECISION.md` for the full evaluation and the decision
request. Summary of measured impact:

| # | option | matched rows affected | changes matching? | needs domain review? |
|---|---|---|---|---|
| 1 | Reject all one-to-many | 805 of 4,158 (19.4%) | no | no |
| 2 | Reject only contradictory | 763 of 4,158 (18.4%) | no | no |
| 3 | Narrow the matching window | 501–1,975 lost | **yes** | no |
| 4 | Temporal/event-sequencing matcher | unknown until built | **yes** | no |
| 5 | Permit multi-label targets | 0 removed | no | **yes** |
| 6 | Human adjudication | 0 removed | no | **yes** |
| 7 | Explicit ownership model | depends on rule | **yes** | maybe |

### The window-narrowing sweep — hypothetical, not applied

| window ±N | collision groups remaining | matched rows retained | matched rows lost |
|---|---|---|---|
| 15 (current) | 711 | 4,158 | 0 |
| 12 | 329 | 3,909 | 249 |
| 10 | 123 | 3,748 | 410 |
| 8 | 30 | 3,657 | 501 |
| 5 | 3 | 3,554 | 604 |
| 3 | 1 | 3,425 | 733 |
| 1 | **0** | 2,183 | **1,975** |
| 0 | 0 | 427 | 3,731 |

**Labelled hypothetical.** It is computed by truncating the existing matches, which is
exact for "would this row still match this event" (the matcher searches outward from
offset 0, so narrowing only truncates the search). It does **not** model re-grading, and
no window was changed.

The sweep's value is that it kills the easy answer: **the only window that removes every
collision is ±1, and it costs 1,975 of 4,158 matched correspondences — 47.5%.** Collisions
cannot be tuned away cheaply.

---

## 10. What was preserved

| value | state |
|---|---|
| `TIE_BREAKS_APPLIED` | 0 |
| `PRODUCTION_MATCHING_CHANGES` | 0 |
| `RERUN_RALLIES` | 0 |
| `FIT_CALLS` | 0 |
| `TRAINING_ELIGIBLE` | 0 |
| `STROKE_CLASSIFIER_TRAINING_APPROVED` | false |
| `leakage_checks_passed` | false |
| `GOVERNANCE_REVIEW_REQUIRED` | true |
| dataset fingerprint | `40e22e01…f497c` unchanged |
| immutable purge count | 491 |
| `DEFENCE` | `NOT_ESTABLISHED` |
| `LABEL_MAPPING_APPROVED` / `GOVERNANCE_PERMITS_TRAINING` | BLOCKED / BLOCKED |
| matching window | 15 frames, unchanged |
| Phase 23 artefacts | unchanged (sha256-verified in §2 and in `test_20`) |

25 new read-only regression tests in `src/tests/test_duplicate_contact_collisions.py`, all
passing. No existing test was weakened, waived or deleted.

---

```
PHASE_24_STATUS = COMPLETE
DUPLICATE_COLLISION_GROUPS = 711
CONTRADICTORY_COLLISION_GROUPS = 662
DUPLICATE_ROWS_INELIGIBLE = 1433
TIE_BREAKS_APPLIED = 0
PRODUCTION_MATCHING_CHANGED = false
TRAINING_ELIGIBLE = 0
FIT_CALLS = 0
STROKE_CLASSIFIER_TRAINING_APPROVED = false
LEAKAGE_CHECKS_PASSED = false
ENGINEERING_DECISION_REQUIRED = true
GOVERNANCE_REVIEW_REQUIRED = true
```
