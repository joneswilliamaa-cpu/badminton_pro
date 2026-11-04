# Stroke Taxonomy Proposal

`proposed_taxonomy/1` · 2026-09-15 · **PROPOSED ONLY — approved by nobody.**

This document is a proposal put to a registered badminton domain reviewer. Every class
below is `AWAITING_REVIEW`. None may be used for training.

**A class is not admitted because a label name appears in metadata.** It needs sufficient
evidence *and* domain approval, and the two are separate tests.

---

## Part A — the six candidate classes

Each has a BFMD source label of the same spelling. **Lexical identity is not evidence of
shared meaning** and is recorded as such.

---

### 1. `NET_SHOT`

| | |
|---|---|
| **Definition** | A shot played from near the net that is intended to fall close to the net on the opponent's side. |
| **Inclusion** | Contact in the forecourt; shuttle crosses low over the net; short post-contact travel. |
| **Exclusion** | A downward attacking kill from the net (that is `net_kill`, a separate BFMD label). An upward shot to the rear court (that is `LIFT`). |
| **Required evidence** | Contact position in the forecourt (`court_geometry.player_court_*`), low post-contact speed (`motion.post_contact_speed`), shallow departure (`shuttle_geometry.departure_direction`). |
| **Ambiguous cases** | Net shot vs net kill at moderate downward angle; net shot vs a soft drop landing in the same area but played from midcourt. |
| **Dataset support** | **349 candidates (46.0%)** — the largest class by far. |
| **Status** | `AWAITING_REVIEW` |

### 2. `LIFT`

| | |
|---|---|
| **Definition** | An upward shot from the forecourt or midcourt to the opponent's rear court. |
| **Inclusion** | Contact below net height; steep upward departure; long travel to the rear court. |
| **Exclusion** | An upward shot played from the rear court (that is `CLEAR`). |
| **Required evidence** | Upward `shuttle_geometry.departure_direction`, contact court position forward of midcourt, high `motion.post_contact_speed`. |
| **Ambiguous cases** | Lift vs clear when contact is near midcourt — the two differ mainly by *where the player stood*, and court position is exactly the feature family most often unavailable. |
| **Dataset support** | **161 candidates (21.2%)** |
| **Status** | `AWAITING_REVIEW` |

### 3. `DROP`

| | |
|---|---|
| **Definition** | A shot hit softly from the rear court to fall just over the net. |
| **Inclusion** | Overhead or high contact in the rear court; low post-contact speed; steep descent near the net. |
| **Exclusion** | A fast steep downward shot (that is `SMASH`). A soft shot played *from* the net (that is `NET_SHOT`). |
| **Required evidence** | Rear-court contact position, low `motion.post_contact_speed` relative to a smash, downward departure. |
| **Ambiguous cases** | Drop vs slow smash on the speed continuum — there is no declared speed boundary between them, and inventing one would be a definition rather than a measurement. |
| **Dataset support** | **73 candidates (9.6%)** |
| **Status** | `AWAITING_REVIEW` |

### 4. `SMASH`

| | |
|---|---|
| **Definition** | A steeply downward power shot, usually played overhead from the mid or rear court. |
| **Inclusion** | High contact; steep downward departure; high post-contact speed. |
| **Exclusion** | A downward shot played at the net (that is `net_kill`). A slow downward shot (that is `DROP`). |
| **Required evidence** | High `motion.post_contact_speed`, steeply downward `departure_direction`, contact above head height. |
| **Ambiguous cases** | Smash vs drop at intermediate speed; smash vs net kill near the net. |
| **Dataset support** | **68 candidates (9.0%)** — but see the caveat below. |
| **Status** | `AWAITING_REVIEW` |

> **Caveat a reviewer must know before ruling on `SMASH`.** Smash is the stroke the
> project's detector misses most in contested pairs (Phase 27), and `block + smash` is the
> largest contradictory collision pair at 249 events. 133 smash candidates carry complete
> feature vectors but only 68 survive to candidacy — the largest proportional loss of any
> class. The surviving smashes are **not a random sample of smashes**; they are the ones
> that happened not to collide.

### 5. `CLEAR`

| | |
|---|---|
| **Definition** | A shot hit deep to the opponent's rear court, usually high and from the rear court. |
| **Inclusion** | Rear-court contact; high, long trajectory to the opponent's rear court. |
| **Exclusion** | An upward shot from the forecourt (that is `LIFT`). |
| **Required evidence** | Rear-court contact position, high upward departure, long travel. |
| **Ambiguous cases** | Clear vs lift at midcourt (see `LIFT`); attacking clear vs a flat drive when the trajectory is low. |
| **Dataset support** | **63 candidates (8.3%)** |
| **Status** | `AWAITING_REVIEW` |

### 6. `DRIVE`

| | |
|---|---|
| **Definition** | A flat shot travelling roughly parallel to the ground, crossing the net at or just above net height. |
| **Inclusion** | Contact around net height; flat departure; fast, low trajectory. |
| **Exclusion** | A downward steep shot (`SMASH`); an upward shot (`LIFT`, `CLEAR`). |
| **Required evidence** | Near-horizontal `departure_direction`, moderate-to-high speed, contact near net height. |
| **Ambiguous cases** | Drive vs `push` and vs `press` — both are separate BFMD labels with no project counterpart, and both are physically adjacent to a drive. Phase 24 found `drive + press`, `drive + push` and `drive + drop` among the commonest contradictory pairs. |
| **Dataset support** | **45 candidates (5.9%)** — smallest class. |
| **Status** | `AWAITING_REVIEW` |

---

## Part B — the four classes requiring separate review

### 7. `SERVE` — **NOT SUPPORTED as proposed**

| | |
|---|---|
| **Definition** | The shot that starts a rally. |
| **Inclusion** | First contact of a rally; contact below waist height under service law. |
| **Exclusion** | Any shot after the first of a rally. |
| **Required evidence** | Rally-relative ordinal (available: `hit` ordinal within a rally), contact height. |
| **Ambiguous cases** | `serve` vs `flick_serve` — BFMD separates them; the project taxonomy has no `FLICK_SERVE` at all. |
| **Dataset support** | **833 BFMD annotations, but 0 candidates** — `serve` has no proposed mapping, so no serve sample survives to candidacy. |
| **Blocker** | `SERVE` exists in `shot_taxonomy/1` as `INACTIVE` but is **absent from the seven pending stroke definitions**. Using it requires the taxonomy to be **formally expanded and approved** — a separate decision from approving the six mappings above. |
| **Status** | `NOT_SUPPORTED_PENDING_TAXONOMY_EXPANSION` |

### 8. `DEFENCE` — **NOT ESTABLISHED. Do not approve by default.**

| | |
|---|---|
| **Definition** | **None exists.** `DEFENCE` has no approved project definition. |
| **Inclusion / Exclusion** | Cannot be stated without a definition. |
| **Required evidence** | Undefined until the class is defined. |
| **Dataset support** | **0 candidates.** |
| **Status** | **`NOT_ESTABLISHED`** |

> `block` (919), `push` (510), `press` (155) and `net_kill` (93) are each **explicitly
> refused** as `DEFENCE` sources. Mapping `block` → `DEFENCE` is the most inviting
> equation in the corpus and the only one that would manufacture the class with no
> evidence behind it. A block is a specific reply — a short, soft return of a smash — not a
> synonym for defending.
>
> Two separate acts are required, in order: **define** `DEFENCE` for this project, **then**
> rule whether any source label satisfies it. The second is meaningless without the first.

### 9. `UNKNOWN` — **supported as a decision value, not as a target class**

| | |
|---|---|
| **Definition** | The classifier declined to decide. |
| **Inclusion** | Any event where no class exceeds the declared decision threshold. |
| **Exclusion** | Never a *training target* — no sample is labelled `UNKNOWN` by a reviewer. |
| **Required evidence** | None; it is an output state. |
| **Dataset support** | N/A — it is emitted, never annotated. |
| **Status** | `SUPPORTED_AS_OUTPUT_STATE_ONLY` — the taxonomy already carries `NO_SHOT_DECISION` for exactly this, with status `ACTIVE_INTERNAL`. |

> Recommend reusing the existing `NO_SHOT_DECISION` rather than adding `UNKNOWN`. Two names
> for one state is how a vocabulary starts drifting.

### 10. `UNCLASSIFIABLE` — **supported as a review outcome, not as a class**

| | |
|---|---|
| **Definition** | The evidence cannot support any class — occluded, ambiguous, or genuinely two contacts. |
| **Inclusion** | A reviewer's judgement that the sample is unusable. |
| **Exclusion** | Never a training target; such samples are **excluded**, not labelled. |
| **Required evidence** | The reviewer's rationale. |
| **Dataset support** | N/A. |
| **Status** | `SUPPORTED_AS_REVIEW_OUTCOME_ONLY` — already implemented as the `ambiguous` and `needs-review` outcomes in `label_review.py`. |

> A protocol with no refusal option produces a forced answer. This is why the outcome
> exists — but an unusable sample must leave the dataset, not enter it under a label.

---

## Part C — summary

| class | dataset support | admissible as a training class? |
|---|---|---|
| `NET_SHOT` | 349 | pending review |
| `LIFT` | 161 | pending review |
| `DROP` | 73 | pending review |
| `SMASH` | 68 | pending review — read the sampling caveat |
| `CLEAR` | 63 | pending review |
| `DRIVE` | 45 | pending review |
| `SERVE` | 0 candidates | **no** — taxonomy not expanded |
| `DEFENCE` | 0 candidates | **no** — `NOT_ESTABLISHED` |
| `UNKNOWN` | N/A | **no** — output state; use `NO_SHOT_DECISION` |
| `UNCLASSIFIABLE` | N/A | **no** — review outcome; excluded from the dataset |

**Proposed taxonomy: six classes, all pending review.** Four requested classes are
recommended *against* admission, each for a different and stated reason.

### Cross-cutting warnings for the reviewer

1. **The two BFMD label sources disagree on 10 of 12 labels** (11,749 timeline vs 11,301
   `hit_inferred`). They disagree about how many of each label exist.
2. **Class imbalance is 7.8 : 1** (`net_shot` 349 vs `drive` 45). No per-class minimum
   exists in this repository, so no class is declared sufficient or insufficient.
3. **The surviving candidates are not a random sample.** Classes that collide more often
   lose more samples, and `smash` loses the most.
4. **Evaluation cannot generalise to unseen players** — see
   `PLAYER_DISJOINT_SPLIT_PROPOSAL.md`.

---

```
TAXONOMY_VERSION = proposed_taxonomy/1
TAXONOMY_APPROVED = false
APPROVED_BY = none
CLASSES_PROPOSED = 6
CLASSES_RECOMMENDED_AGAINST = 4
```
