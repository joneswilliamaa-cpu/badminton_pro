# Shot Dataset Audit

**Audit version:** `shot_corpus_audit/1`
**Question:** does an independently labelled shot corpus exist that this classifier could
be measured against?

**Answer: labelled shot data EXISTS and is NOT usable as ground truth for this classifier.**
Those are two different findings and this document keeps them apart.

---

## 1. What the repository scan found

87 file(s) carry shot vocabulary.
11 file(s) were excluded as
self-references.

> **The scan cannot be naive.** This repository now *contains* the shot vocabulary — in the
> taxonomy that declares which labels are inactive, in the layer that refuses to emit them,
> and in the schema that rejects them. A plain grep for `SMASH` finds the machinery built to
> refuse `SMASH`. Counting those hits would report the guard as a corpus.

Of the remaining candidates, none is a shot-label dataset: they are the contact, attribution
and pose artefacts of earlier work, which mention the vocabulary in prose.

## 2. The real find: a published, directory-labelled corpus

The attribution footage registry points at a published research dataset whose **directory
names are shot types**.

| Field | Value |
|---|---|
| Source id | `video_based_frame_level_badminton_dataset` |
| Source type | `PUBLISHED_RESEARCH_DATASET` |
| Files on disk | **872** |
| Registered in this repository | **848** |
| Malformed filenames (never ingested) | **24** |
| Label directories | 12 |

### 2.1 Per-class counts, and a corpus defect

| Class directory | On disk | Malformed ext. | Registered |
|---|---|---|---|
| `Backhand_clear` | 5 | 0 | 5 |
| `Backhand_drive` | 112 | 0 | 112 |
| `Backhand_drop` | 1 | 0 | 1 |
| `Backhand_lift` | 17 | 0 | 17 |
| `Backhand_net_shot` | 164 | 0 | 164 |
| `Defence` | 6 | 0 | 6 |
| `Forehand_Smash` | 16 | 15 | 1 |
| `Forehand_clear` | 113 | 0 | 113 |
| `Forehand_drive` | 148 | 0 | 148 |
| `Forehand_drop` | 9 | 9 | 0 |  **entire class unregistered**
| `Forehand_lift` | 184 | 0 | 184 |
| `Forehand_net_shot` | 97 | 0 | 97 |

**Finding — an entire class is missing from the registry.** 24 files are
named `... (1). mp4`, with a space before the extension. The registration glob matched
`*.mp4` and silently skipped every one of them. The consequence is not uniform: it removed
**15 of 16 `Forehand_Smash` clips**; **all 9 `Forehand_drop` clips**.

Smash and drop are the two most visually distinct shot classes. Their apparent absence made
the registered corpus look far less usable than the corpus on disk actually is. The defect is
in the ingestion glob, not in the source data.

*No file was renamed and no clip was registered as part of this audit.* Registering them now
would be registering after their labels had been read.

## 3. The nine questions

| # | Question | Answer |
|---|---|---|
| 1 | Source | Published research dataset, `video_based_frame_level_badminton_dataset` |
| 2 | Annotation authority | `PUBLISHED_DATASET_AUTHOR` — the dataset's authors, via directory placement |
| 3 | Label definitions | **None supplied.** No written boundary between e.g. drop and net shot accompanies the corpus |
| 4 | Clip / session identity | 848 clips resolve to **50 sessions** by background hashing |
| 5 | Independent physical events | ~1 per clip (single-shot drills). **Not verified** — verifying it needs the unvalidated contact layer |
| 6 | Leakage risk | 0 findings against the 7 existing pipeline clips. Internally, session concentration is severe (§5) |
| 7 | Relation to existing splits | Registered for the *attribution* lineage; never used in any frozen evaluation |
| 8 | Human or heuristic | **Human**, but single-source and by folder placement, not per-event annotation |
| 9 | Seen during prior selection | Labels were visible in filenames and clip ids throughout. 30 clips have been processed by a model; 37 review packets were rendered |

> **The label was never hidden.** Clip ids are of the form `nf_backhand_clear_0001`. Nobody
> had to open a video to learn its class, so these clips cannot later be called label-blind.

## 4. Why the labels are not usable — 3 blockers

- **AUTHORITY** — annotation authority is PUBLISHED_DATASET_AUTHOR with 0 independent human reviewer(s); at least 2 are required before agreement can be measured
- **GRANULARITY** — labels are at clip granularity but the classifier operates on contact_event. Attaching a clip label to an event requires trusting an unvalidated contact layer to have found the right event
- **SIDE_AXIS** — 11 of 12 classes carry a side prefix, and the FOREHAND/BACKHAND axis is BLOCKED - not merely inactive

### 4.1 The granularity blocker is the deep one

The label says *this 2.6-second clip is a backhand clear*. The classifier operates on a
**contact event**. Converting one to the other requires assuming the clip holds exactly one
strike **and** that the contact layer found it — and contact detection and segmentation are
both `DO_NOT_SHIP_ENABLED` with accuracy `NOT_MEASURED`.

Deriving event labels that way would bake an unvalidated layer's output into the ground
truth meant to judge it. **A contact is not a shot type, and a clip is not an event.**

### 4.2 The side axis

11 of 12 classes carry a `Forehand_`/`Backhand_` prefix. That axis is
**BLOCKED**, not merely inactive: the feature layer withholds every left/right-dependent
quantity, the pose corpus carries ~13% whole-person mirroring, and racket hand is not
inferable from a bounding box.

Collapsing the sides would give:

| Collapsed class | Clips |
|---|---|
| `NET_SHOT` | 261 |
| `DRIVE` | 260 |
| `LIFT` | 201 |
| `CLEAR` | 118 |
| `SMASH` | 16 |
| `DROP` | 10 |
| `DEFENCE` | 6 |

**This collapse was NOT performed.** `approval_status: NOT_APPROVED`. The
source authority labelled the two sides as different classes; merging them asserts they are
the same class, which the authority did not say. It may well be the right call — but it is a
re-definition, and it needs an owner.

## 5. Session structure makes a split infeasible

| Metric | Value |
|---|---|
| Sessions | 50 |
| Clips | 848 |
| Largest session | **593 clips (69.9%)** |
| Classes confined to one session | ['Backhand_drop', 'Forehand_Smash'] |
| Feasible | **False** |

848 files are not 848 independent recordings. One session holds
69.9% of them, and it can sit
in exactly one split — so every other split is drawn from the remaining
255 clips.

## 6. Outcome

`REFUSED_INSUFFICIENT_INDEPENDENT_EVIDENCE` with 5 blockers.

**No split manifest was written.** A manifest is a promise that the frozen set is independent
and adequate; writing one over this evidence would make the promise false, and the first
frozen evaluation would spend the only access this lineage gets on a measurement that could
not support a promotion either way.

Re-partitioning does not help: the blockers are properties of the corpus, not of its
partition.
