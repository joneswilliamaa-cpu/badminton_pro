# Annotation and adjudication workflow

For the annotation lead, annotators and the adjudicator. It describes how two people label the
same video independently, how their work is compared, and how the final ground truth is
produced and versioned.

**Status:** a specification, with the comparison code and its tests in place
(`evaluation/data_readiness/agreement.py`, `tests/test_data_readiness.py`). No first-party
video has been through it. The blind two-annotator tool already in the repository
(`four_player_annotation/`, port 8535) is the intended front end; it is not changed by this
document.

## 1. Roles

| Role | Does | Must not |
| --- | --- | --- |
| Annotation lead | assigns videos, runs the comparison, publishes versions | annotate a video they will adjudicate |
| Annotator A, Annotator B | label the whole video, independently | see each other's labels or any model output |
| Adjudicator | decides every flagged disagreement, from the video | be A or B for that video |

All three are named people registered in `config/reviewer_registry.json` with an annotation
scope. That register is currently empty, so the workflow cannot start until the owner
registers them.

## 2. Steps

| Step | What happens | Output |
| --- | --- | --- |
| 1. Assignment | the lead assigns each cleared video to two annotators and one adjudicator, and records it | assignment record: video SHA-256, annotator ids, adjudicator id, guideline version, date |
| 2. Independent annotation | A and B label the video to `ANNOTATION_GUIDELINES.md`. Each works in their own store | two annotation files, each naming its annotator, tool version and guideline version |
| 3. Freeze | when both say they are done, both files are frozen (hashed). Neither may change after this | two SHA-256 values in the audit history |
| 4. Comparison | the lead runs the agreement functions on the two frozen files | an agreement report per annotation type |
| 5. Disagreement report | every item the two disagree on is listed, with both answers | the adjudication queue |
| 6. Adjudication | the adjudicator opens each item, watches the video, and decides | one decision per item, with a reason |
| 7. Final ground truth | agreed items plus adjudicated items become version N | a ground-truth file with a version and a hash |
| 8. Audit history | every step above is appended to the history | an append-only log |

Storage: A's file, B's file and the adjudicated file are three separate files. A's and B's are
never edited to match each other and are never deleted; they are the evidence for the
agreement numbers.

## 3. Independence

The two annotators label **independently**. In practice:

- separate accounts, separate annotation stores, no shared screen;
- neither can open the other's file until step 3 is complete for both;
- no model predictions, overlays or pre-labels are shown to either;
- they do not discuss a video until it is frozen.

If independence is broken for a video (one saw the other's labels), that video's agreement
numbers are void. Record it, and re-annotate with a third person.

## 4. Agreement measures

One measure per annotation type. The functions return the measure **and** the list of
disagreements; they never return a merged label.

| Annotation | Measure | Function | A disagreement is |
| --- | --- | --- | --- |
| Player and racket boxes | mean IoU; share of boxes with IoU at or above 0.7 | `box_agreement` | IoU below 0.7, or a box only one annotator drew |
| Pose keypoints | distance divided by the person's box height | `keypoint_agreement` | more than 0.1 of box height apart |
| Identity | share of boxes given the same identity, after matching the two annotators' names for the players | `identity_agreement` | a different identity on the same box |
| Contact timing | share of events matched within a tolerance; mean frame difference | `event_timing_agreement` | an event only one annotator marked |
| Stroke labels | raw agreement and Cohen's kappa | `label_agreement` | different labels. `UNKNOWN` against a class is a disagreement; two `UNKNOWN`s agree |
| Rally boundaries | temporal IoU of matched rallies; start and end differences | `rally_boundary_agreement` | a rally only one annotator marked, or temporal IoU below 0.5 |

**Floors.** A video's annotations are not usable for evaluation until agreement is at or above
the floors in `evaluation/data_readiness/readiness_gates.py` (`MIN_AGREEMENT`). Those floors
are declared starting values, not validated ones: after the pilot session, set them from what
two careful annotators actually achieve, record the change, and do not lower a floor to pass a
particular video.

Low agreement on a type across several videos means the guideline is unclear, not that the
annotators are careless. Fix the guideline, give it a new version, and re-annotate.

## 5. Adjudication

1. The adjudicator sees both answers and the video. They do not see which annotator gave
   which answer.
2. For each item they choose A's answer, B's answer, a third answer, or `UNKNOWN`.
3. `UNKNOWN` is a legitimate outcome. If two careful people and an adjudicator cannot agree
   what a stroke was, the ground truth is that it is unknown.
4. Every decision carries a short reason.
5. **Nothing is merged automatically.** Averaging two boxes or taking the earlier of two
   contact frames without a person looking is not adjudication.

What must go to the adjudicator:

| Always | May be accepted without adjudication |
| --- | --- |
| every identity disagreement | box pairs with IoU at or above 0.7 (keep A's box; record that rule) |
| every stroke-label disagreement | contact frames within 1 frame of each other (keep the earlier; record that rule) |
| every contact only one annotator marked | |
| every rally only one annotator marked, and every winner disagreement | |

The right-hand column is a recorded convention, applied the same way to every video, and it
is part of the ground-truth version's description.

## 6. Versions

- A ground-truth file has a version (`gt-<dataset>-<n>`), the guideline version it was made
  under, the hashes of A's and B's files, the agreement report, and the adjudication log.
- A correction after publication makes a new version. Old versions are kept.
- A benchmark result records the ground-truth version it was measured on. A result on version
  3 is not comparable with one on version 4 until both are re-run.
- A withdrawal (`CONSENT_AND_RIGHTS_WORKFLOW.md`) removes a video and makes a new version.

## 7. Audit history

Append-only, one line per event: who, when, which video hash, which step, which file hashes.
It records that A and B froze before the comparison ran, which is what makes the agreement
numbers believable later.

## 8. Before a ground-truth version is used

`readiness_gates.evaluate` refuses a dataset unless: there are two different annotators, they
were independent, the adjudicator is neither of them, no disagreement is open, agreement was
measured and is above the floor, and the version is recorded. It also checks rights and the
split. A dataset is not eligible merely because annotations exist.

## 9. The record-keeping tool

Added 2026-11-15. `evaluation/data_readiness/annotation_workflow.py` keeps the records this
document describes. It is a library with no screen of its own; the annotation applications are
not yet connected to it (see `reports/FIRST_PARTY_DATA_OPERATIONAL_READINESS.md`).

| Step in section 2 | What the tool does | What it refuses |
| --- | --- | --- |
| Assign | `Task.assign`: one folder per recording, naming two annotators and an adjudicator | fewer than three different people; a recording with no hash or session; **no recorded rights decision authorising annotation**; a template offered as a decision |
| Annotate | `Task.save`: each annotator's labels go into their own file | a stroke label outside the approved taxonomy (use `UNKNOWN` or `UNCERTAIN`); a rally winner left blank (write `NOT_INDEPENDENTLY_KNOWN`) |
| Stay independent | `Task.peer_labels` | reading the other annotator's labels before **both** have submitted; each refused attempt is logged |
| Submit | `Task.submit`: seals the record with its hash | any change after submission; a layer left unannotated |
| Compare | `Task.compare`: agreement per layer and a classified list of disagreements | comparing before both are sealed; a sealed file that was edited on disk |
| Adjudicate | `Task.adjudicate`: `ACCEPT_A`, `ACCEPT_B`, `REPLACE`, `CANNOT_BE_DETERMINED`, `REMOVE`, each with a reason | a decision by anyone but the adjudicator; a decision without a reason |
| Finalise | `Task.finalise`: one ground-truth version with the hashes of what it was made from | any open disagreement; a second version of the same task |

Disagreement classes: `MISSING_IN_ONE`, `LABEL_CONFLICT`, `TIMING_CONFLICT`,
`GEOMETRY_CONFLICT`, `IDENTITY_CONFLICT`, `UNCERTAIN_BY_ANNOTATOR`.

Nothing is merged automatically. Where both annotators recorded an item within tolerance, the
first annotator's record is kept as written and marked `AGREED`; values are never averaged.
`CANNOT_BE_DETERMINED` puts an `UNDETERMINED` item in the ground truth with no label.

Tolerances (declared, not tuned): box IoU 0.5, key point 10 px, contact time 0.10 s, rally
boundary 0.50 s.

Every action is written to a hash-chained `audit.jsonl` in the task folder.

`Task.annotation_block()` produces the `annotation` block that the dataset gates
(`readiness_gates.evaluate`) read, so an unfinished task blocks the dataset.

The tool has been run on generated labels only (`tests/test_annotation_workflow.py`).
