# Stroke Label Taxonomy and Annotation Guidelines

For a registered badminton domain reviewer. **Nothing in this document approves anything.**

---

## 1. Three vocabularies, never merged

```
BFMD_SOURCE_LABEL       what the BFMD authors wrote, verbatim        (12 labels)
PROJECT_TAXONOMY_LABEL  a name in SHOT_LABEL_TAXONOMY.json           (18 labels)
APPROVED_TRAINING_LABEL a label a reviewer approved for training      (0 labels)
```

A BFMD annotation answers *"what did the BFMD authors call this?"* It does not answer
*"what does a qualified reviewer of this project call this?"* Only the second opens the
gate.

**Lexical identity is not approval.** Six BFMD labels spell the same word as a project
class. That is a fact about orthography and carries no information about what either
annotator meant.

---

## 2. The project taxonomy — `shot_taxonomy/1`

| status | count | labels |
|---|---|---|
| `ACTIVE` | 1 | `SHOT_CANDIDATE` |
| `ACTIVE_INTERNAL` | 1 | `NO_SHOT_DECISION` |
| `INACTIVE` | 14 | `CLEAR`, `DROP`, `SMASH`, `DRIVE`, `LIFT`, `NET_SHOT`, `SERVE`, `DEFENCE`, `DEFENSIVE`, `OFFENSIVE`, `OVERHEAD`, `UNDERHAND`, `NET_AREA`, `UNKNOWN_TRAJECTORY_CLASS` |
| `BLOCKED` | 2 | `FOREHAND`, `BACKHAND` |

- **`INACTIVE`** needs ground truth.
- **`BLOCKED`** needs ground truth **and** the removal of a standing prohibition. Supplying
  labelled data does not unblock it — the side axis is withheld because every input that
  could carry the signal is restricted by policy and ~13% of the pose corpus has mirrored
  sides.

The active set is **locked** to `SHOT_CANDIDATE`, which means "an event record satisfied the
feature contract" — not that a shot occurred.

---

## 3. The twelve source labels, and their status

| BFMD source label | count | proposed project label | decision needed |
|---|---|---|---|
| `net_shot` | 2,875 | `NET_SHOT` | approve or reject the mapping |
| `lift` | 2,098 | `LIFT` | approve or reject |
| `smash` | 1,354 | `SMASH` | approve or reject |
| `block` | 919 | **none** | is it `DEFENCE`? see §5 |
| `drop` | 905 | `DROP` | approve or reject |
| `drive` | 868 | `DRIVE` | approve or reject |
| `serve` | 833 | **none** | see §6 |
| `clear` | 606 | `CLEAR` | approve or reject |
| `push` | 510 | **none** | see §5 |
| `press` | 155 | **none** | see §5 |
| `net_kill` | 93 | **none** | see §5 |
| `flick_serve` | 85 | **none** | see §6 |

**The six proposed mappings are six separate decisions, not one.** Approving them as a batch
would assert that all six taxonomies align, which no evidence supports.

---

## 4. The two sources disagree — know this before ruling

`hit_inferred` (authoritative) carries **11,301** annotations; the manual `shot_type`
timeline carries **11,749** typed intervals. **Ten of the twelve labels disagree**:

`net_shot` +204 · `push` +66 · `smash` +49 · `serve` +33 · `press` +27 · `lift` +26 ·
`drop` +20 · `drive` +13 · `net_kill` +9 · `clear` +1. Only `block` and `flick_serve` agree
exactly.

A reviewer ruling on any label should know the two sources disagree about **how many of that
label exist**.

---

## 5. `DEFENCE` — the decision that must not be taken by default

```
DEFENCE = NOT_ESTABLISHED
```

`DEFENCE` is a project taxonomy label with **no approved definition** and **no approved
source**. `block`, `push`, `press` and `net_kill` are each explicitly **refused** as
`DEFENCE` sources.

**Do not map `block` → `DEFENCE`.** A block is a specific reply: a short, soft return of a
smash, usually played in front of the body toward the net. `DEFENCE` has no approved
definition, so there is nothing for `block` to be equal to. Mapping them would not be a
translation — it would be an act of definition, for the one class in the taxonomy with no
evidence behind it.

Both halves are required: **define** `DEFENCE` for this project, **then** rule whether any
source label satisfies it. The second is meaningless without the first.

---

## 6. `SERVE` — a taxonomy gap

`SERVE` is a level-3 taxonomy label with **833** BFMD annotations, but it is **not** among
the seven pending definitions and has **no** proposed mapping. `flick_serve` (85) has no
counterpart at all.

Using either as a project class requires the taxonomy to be **formally expanded and
approved** first. That is a separate decision from approving the six proposed mappings.

---

## 7. Review outcomes

| outcome | meaning |
|---|---|
| `approved` | this sample is this stroke; requires an approved mapping and a confidence |
| `rejected` | this sample is not usable as a labelled example |
| `ambiguous` | the evidence genuinely supports more than one reading |
| `needs-review` | insufficient evidence shown; escalate or gather more |

**`ambiguous` and `needs-review` are first-class outcomes.** A protocol with no refusal
option produces a forced answer.

---

## 8. What a reviewer sees, and what is withheld

Per sample (`label_review.py --packet <id>`): match and rally identifiers, the temporal
window (source annotation frame, production event frame, frame delta), player and racket
movement, shuttle trajectory, player–shuttle and racket–shuttle relationships, court
position, the feature record and its schema version, the event status and match type, and
the verbatim source label.

**Deliberately withheld:** any model prediction, any proposed answer, and which annotation
the matcher would have chosen. *A reviewer shown a default tends to ratify it, and the
record would then look like independent evidence while carrying none.*

**Known limitation:** `player_identifier` is `UNAVAILABLE`. Project events carry a local
`track_id` only, and no project-track → player mapping exists.

---

## 9. What is recorded per approval

`sample_id` · match/rally identifier · player identifier · temporal window ·
`approved_stroke_class` · `reviewer_id` and role · `qualification_basis` · approval
timestamp · evidence references · confidence · `label_version`.

An approval without reviewer provenance does not count. The store is append-only in effect:
a changed mind is recorded as a second decision rather than replacing the first.

---

## 10. What must never be treated as ground truth

- An unreviewed prediction.
- A BFMD source label, used directly as a project label.
- A label produced by any model, assistant or automated process.
- A mapping inferred from a shared spelling.
- A sample with an incomplete feature vector, zero-filled to look complete.
