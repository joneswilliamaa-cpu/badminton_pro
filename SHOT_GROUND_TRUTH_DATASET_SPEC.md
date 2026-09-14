# Shot Ground-Truth Dataset Specification

**Status:** SPECIFICATION ONLY — no dataset conforming to this spec exists.
**Taxonomy:** `shot_taxonomy/1` · **Active label set:** `shot_active_labels/1` (candidate-only)

---

## 1. Why this document exists

A labelled shot corpus **was found** during the dataset audit: 872 clips organised into 12
directories whose names are shot types. It is not usable as ground truth for this
classifier, and the reasons are structural rather than a matter of volume. This spec
describes what a usable corpus would have to look like, so that the gap is a work item
rather than an opinion.

See `SHOT_DATASET_AUDIT.md` for what was found and why each blocker applies.

---

## 2. The annotation unit is a physical shot event

Not a frame. Not a packet. Not a clip.

```
session  ->  clip  ->  physical shot event  ->  annotation
```

A **physical shot event** is one player striking the shuttle once. It has a temporal
extent, not an instant: annotators mark a window, and the window is the unit that moves
between splits.

**One physical shot event appears in exactly one annotation, in exactly one split.** If two
camera angles of the same rally are in the corpus, both views of one strike are the same
physical event and must not be separated.

### Why the clip is not the unit

The existing corpus labels a 2.6-second clip as `Backhand_clear`. That is a legitimate
clip-level fact. It becomes an event-level label only by assuming the clip contains exactly
one strike **and** that the contact layer found it. The second assumption is the problem:
contact detection and temporal segmentation are both `DO_NOT_SHIP_ENABLED` with accuracy
`NOT_MEASURED`, so deriving an event label from a clip label would bake an unvalidated
layer's output into the ground truth that is supposed to judge it.

---

## 3. Required fields per annotation

| Field | Type | Notes |
|---|---|---|
| `event_id` | string | stable, scoped to the clip |
| `clip_id` | string | must exist in the footage registry |
| `session_id` | string | assigned by background grouping, not by filename |
| `window_start_frame` | int | inclusive |
| `window_end_frame` | int | inclusive |
| `contact_reference` | object | `{frame, confidence_of_the_reviewer, visible: bool}` |
| `shuttle_trajectory_visible` | enum | `FULLY` / `PARTIALLY` / `NOT_VISIBLE` |
| `racket_visible` | enum | `FULLY` / `PARTIALLY` / `NOT_VISIBLE` |
| `player_context` | object | which player struck, in clip-local terms only |
| `taxonomy_version` | string | the version the reviewer worked under |
| `label` | enum | from the taxonomy's level-3 set, or `UNOBSERVABLE` |
| `reviewer_id` | string | must resolve in the reviewer roster |
| `annotation_status` | enum | `COMPLETE` / `AMBIGUOUS` / `UNOBSERVABLE` / `SKIPPED` |
| `ambiguity_reason` | string | required when status is `AMBIGUOUS`, never empty |
| `annotated_at` | timestamp | local time, for ordering against registration |

### `player_context` must not use global identity

Global player identity is unavailable in this repository and `global_player_id` can never
be non-null in the current build. An annotation may say "the player at the near end of this
clip"; it may not say "player 7". Introducing a parallel identity system for annotation
would create a truth the production system cannot reference.

---

## 4. Reviewer independence

**At least two independent human reviewers per event.** Agreement cannot be measured with
one, and a single annotation pass is a single point of view recorded as a fact.

Reviewers must be **independent people**, tracked by `person_key` in the roster. The same
person under two reviewer IDs is one reviewer, and the roster refuses the duplicate.

### What a blind reviewer must not see

- classifier predictions of any kind
- classifier scores, model scores, or feature importances
- feature availability masks
- which split the clip belongs to
- whether the clip is development, validation or frozen
- any upstream layer's status, including contact candidates and attributions

The packet builder must scan rendered text for this vocabulary before a packet is released,
**with the reviewer's own answer vocabulary excised first**. The label names a reviewer must
choose between will otherwise trip a naive substring scan — that trap has fired twice in
this project already.

### The implementer may not be a reviewer

Whoever built the classifier cannot serve as one of the independent reviewers, and cannot
serve as two.

---

## 5. Label definitions must precede annotation

A reviewer choosing between `DROP` and `NET_SHOT` needs a written boundary, not intuition.
`SHOT_ANNOTATION_PROTOCOL.md` carries the definitions; this spec requires only that they
exist, are versioned, and are frozen before the first annotation is made.

An annotation made under `shot_taxonomy/1` is not evidence for a label set defined in
`shot_taxonomy/2`.

---

## 6. Ambiguity and unobservability are outcomes, not gaps

Three distinct non-answers, never collapsed:

| Status | Meaning |
|---|---|
| `AMBIGUOUS` | The reviewer saw it and could not decide between named labels. |
| `UNOBSERVABLE` | The evidence needed is not in the footage — occlusion, motion blur, frame drop, shuttle out of frame. |
| `SKIPPED` | The reviewer did not reach it. Never counted as either of the above. |

An unresolved event must not silently become a positive or a negative example. Events whose
reviewers disagree go to adjudication with **both original labels preserved**; the
adjudicated value is an additional record, never an overwrite.

---

## 7. Split construction

Splits are cut at the **session** level.

```
development  ->  model selection, threshold inspection, feature choices
validation   ->  policy derivation, sanity checks
frozen       ->  opened exactly once, ever
```

Requirements:

- No session in two splits.
- No clip in two splits.
- No physical event in two splits.
- The frozen split must be **selection-history independent**: no clip in it may have
  influenced any threshold, feature choice, or model comparison.
- Perceptual and byte duplicates audited across split boundaries, not only within.
- Temporal-overlap audit: two clips cut from the same source minutes are the same session.

**A frozen split may not be created by re-partitioning inspected clips.** Moving a clip to a
new split does not restore its independence.

### Registration before inspection

A clip intended for the frozen split must be registered — with its hash, its source and its
`registered_before_inspection` flag — **before** any model is run on it, any threshold is
inspected against it, or any candidate is manually selected from it. Registration after
analysis is recorded as `PRE_REGISTRATION_VIOLATION` and the clip is refused as frozen
evidence.

---

## 8. Minimum sample size

**NOT_APPROVED.** No authority has set one, and this document will not invent one, because
the minimum per class is precisely the number that decides whether a promotion passes.

What can be said without an authority: a class with a single example cannot be evaluated at
all, and a class confined to one session cannot appear in more than one split. The audit
reports both conditions per class.

---

## 9. Acceptance checklist

A corpus is ready for a frozen evaluation when every line is true:

- [ ] Every annotation is at physical-shot-event granularity
- [ ] At least two independent human reviewers per event, with distinct `person_key`s
- [ ] Inter-reviewer agreement measured and reported, with the statistic's validity checked
- [ ] Disagreements adjudicated without overwriting the originals
- [ ] Label definitions frozen and versioned before annotation began
- [ ] Blind packets verified free of model output, with reviewer vocabulary excised
- [ ] Session-, clip- and event-disjoint splits
- [ ] Leakage audit: byte, perceptual, temporal-overlap, shared-source
- [ ] Selection-provenance audit resolved transitively, not stopped at the first node
- [ ] Frozen clips registered before inspection
- [ ] Frozen access count exactly 0 before evaluation, exactly 1 after
- [ ] Per-class sample size meets an authority-declared minimum
- [ ] The side-collapse question answered by an owner, in writing

**Currently satisfied: none of the thirteen.**
