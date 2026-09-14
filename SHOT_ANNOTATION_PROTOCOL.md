# Shot Annotation Protocol

**Protocol version:** `shot_annotation/1`
**Taxonomy version it annotates under:** `shot_taxonomy/1`
**Status:** NOT YET EXECUTED — zero annotations exist under this protocol.

---

## 1. What a reviewer is asked

> For this marked window, what shot did the player play?

Not "does the model look right". Not "is this a contact". The reviewer never sees a model
output, so there is nothing to agree or disagree with.

---

## 2. Label definitions

These definitions are **binding**. A reviewer who cannot fit an event into one of them must
use `AMBIGUOUS` with a reason, never the closest label.

| Label | Definition | Distinguishing test |
|---|---|---|
| `CLEAR` | Struck upward and deep, landing near the opponent's rear court. | Height at the net is well above reach **and** intended depth is the rear third. |
| `DROP` | Struck downward from above, landing softly in the opponent's forecourt. | Descends steeply from an overhead contact, lands in the front third, no flat power. |
| `SMASH` | Struck steeply downward with power from above. | Overhead contact, steep downward angle, visibly the fastest shot in the rally. |
| `DRIVE` | Struck flat, travelling roughly parallel to the floor. | Crosses the net at approximately net height and does not rise. |
| `LIFT` | Struck upward from the forecourt to the opponent's rear court. | Contact below net height in the front third, trajectory rises steeply. |
| `NET_SHOT` | Struck from near the net to fall just over it. | Contact and landing both in the front third, minimal height gain. |
| `SERVE` | The shot that begins a rally. | Determined by rally position, not by geometry. |
| `DEFENCE` | A return played under pressure from a low or reaching posture. | See §3 — this label is definitionally contested. |

### The side axis is not annotated

Reviewers do **not** record forehand or backhand. The axis is BLOCKED in the taxonomy: the
feature layer withholds every left/right-dependent quantity, the pose corpus carries roughly
13% whole-person mirroring, and racket hand is not inferable from a bounding box. Collecting
a side label would produce truth the system is forbidden to predict.

---

## 3. Known definitional problem: `DEFENCE`

The source corpus treats `Defence` as a sibling of the stroke names. It is not one.
`SMASH` describes a trajectory; `DEFENCE` describes a posture and a tactical situation. A
lifted return of a smash is both a `LIFT` and a defensive shot, so the two axes overlap and
a reviewer forced onto one axis will split inconsistently.

**This must be resolved by an authority before annotation begins.** Two acceptable
resolutions:

1. Drop `DEFENCE` from the label set; annotate the trajectory only.
2. Make defence a **second, independent axis** annotated alongside the trajectory label.

Not acceptable: leaving it as a sibling and letting reviewers decide case by case. That
manufactures disagreement that looks like reviewer noise but is actually a specification
defect.

---

## 4. Ambiguous cases — mandatory rulings

These are the cases reviewers reliably split on. Each has a ruling so the split is a real
disagreement rather than an unstated convention.

| Case | Ruling |
|---|---|
| A drop that lands mid-court, not front | `AMBIGUOUS`, reason `DEPTH_BETWEEN_DROP_AND_CLEAR`. Do not round to the nearer. |
| A slow smash / fast drop | `AMBIGUOUS`, reason `SPEED_BETWEEN_SMASH_AND_DROP`. |
| A drive that rises slightly | `DRIVE` if it stays within reach height; `AMBIGUOUS` otherwise. |
| A net shot that pops up | Label the **intent as executed**, not the intent as guessed: if it crossed high, it is not a `NET_SHOT`. |
| A mishit | `AMBIGUOUS`, reason `MISHIT`. Never labelled by where it happened to land. |
| Shuttle leaves frame before landing | `UNOBSERVABLE` unless the trajectory is already unambiguous at the frame edge. |
| Contact not visible (occluded by body) | `UNOBSERVABLE` if the trajectory before **and** after are also unclear; otherwise label from the trajectory and set `contact_reference.visible = false`. |
| Two players both move to the shuttle | Label the shot; record which player in clip-local terms. If genuinely unclear, `AMBIGUOUS`. |
| Rally start | `SERVE` overrides trajectory. A serve that looks like a lift is a `SERVE`. |

---

## 5. Temporal context and replay rules

- The reviewer is shown the window **plus 1.5 seconds either side**, so trajectory and
  landing are visible. The extra context is for judgement; the annotation applies to the
  marked window.
- **Unlimited replay is permitted.** Restricting replay measures reviewer reaction time, not
  shot identity.
- Frame stepping and pausing are permitted.
- Playback speed may be reduced. Slow motion does not change what a shot is.

## 6. Annotation precision

- The **label** is the primary annotation.
- The **contact frame** is secondary and marked to ±3 frames. A reviewer who cannot place it
  sets `contact_reference.visible = false` and still supplies the label.
- Window boundaries are supplied by the packet, not by the reviewer. Letting reviewers pick
  windows would make the annotation unit vary by reviewer.

---

## 7. Reviewer independence

1. Reviewers work **alone**. No shared session, no discussion during annotation.
2. Reviewers do not see each other's annotations at any point before adjudication.
3. Packet order is **randomised per reviewer**, so a run of similar clips cannot create the
   same drift in both.
4. Every reviewer is registered in the roster with a `person_key`. Two reviewer IDs sharing
   a `person_key` are one reviewer, and the second registration is refused.
5. `INDEPENDENT_HUMAN` and `MODEL_ASSISTED` are separate reviewer types. A model-assisted
   annotation **never** counts toward independent agreement, and is stored so it cannot be
   silently promoted.
6. The person who implemented the classifier is not eligible as an independent reviewer.

---

## 8. Agreement

Measured only over events annotated by **two or more `INDEPENDENT_HUMAN` reviewers**.

- Report raw agreement and per-class agreement always.
- Report Cohen's kappa **only when it is valid**. With a heavily skewed class prevalence —
  which the found corpus has, `LIFT` and `NET_SHOT` dominating — expected chance agreement
  can exceed 0.9, and kappa becomes unstable and misleading. When expected agreement exceeds
  0.9, kappa is withheld with the reason recorded, not forced.
- Fewer than two independent reviewers means agreement is `NOT_MEASURABLE`. It is never
  reported as 1.0, and never fabricated.

## 9. Adjudication

- Triggered by any disagreement between independent reviewers.
- Performed by a **third** independent person, who sees both labels and the footage.
- The adjudicated label is written as an **additional record**. Both original annotations
  are preserved unchanged.
- An adjudicator may return `AMBIGUOUS`. That is a valid outcome and the event is then
  excluded from accuracy metrics while remaining in the ambiguity rate.
- Unresolved events do **not** become positive or negative examples by default.

---

## 10. Packet contents

Each blind packet contains exactly:

- the clip window plus context, rendered without overlays
- a clip-local player reference (e.g. "near side" / "far side" as drawn boxes only)
- the label menu and the ambiguity reasons
- the taxonomy version

And explicitly **not**: predictions, scores, feature values, availability masks, split
membership, upstream layer statuses, or any file path that encodes the source label.

> **The path leaks the label.** The found corpus stores clips as
> `.../Backhand_clear/backhand_clear (1).mp4`, and its registered clip ids are of the form
> `nf_backhand_clear_0001`. A packet that shows either would hand the reviewer the answer.
> Packet ids must be opaque, and the leak scan must cover ids and paths, not only rendered
> text.

---

## 11. What this protocol cannot fix

The found corpus is single-player drill footage. Even perfectly annotated, it does not
contain rallies, so `SERVE` is unannotatable and `DEFENCE` is barely represented. A
classifier selected on drills has not been shown to work on match play, and this protocol
does not claim otherwise.
