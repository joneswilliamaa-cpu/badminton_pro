# First-party data: operational readiness

For the project owner and engineers. Date: 2026-11-15. Task
BADMINTON-PRODUCTION-READINESS-003, phases D2 to D5. Follows
`FIRST_PARTY_DATA_READINESS.md`.

## 1. Outcome

| Status | Value | Basis |
| --- | --- | --- |
| LEGAL_REVIEW_PACK_COMPLETE | **YES** | `FIRST_PARTY_DATA_LEGAL_REVIEW_PACK.md`. The review itself has not happened |
| RECORDING_WORKFLOW_READY | **YES**, as documents | guide plus two printable checklists. Never used |
| CONSENT_WORKFLOW_READY | **PARTIAL** | form, workflow and record template exist; not legally reviewed; nine inconsistencies and open decisions listed in the legal pack; no rights reviewer registered |
| TWO_ANNOTATOR_WORKFLOW_READY | **PARTIAL** | the record keeping is implemented and tested on generated labels. It has no labelling screen and is not connected to the annotation applications |
| DATASET_SPLIT_VALIDATED | **YES**, on generated records | split by session, deterministic; every listed kind of leakage is detected |

**Nothing was recorded, no person was asked for consent, no consent or rights record was
created, no footage was annotated and no dataset was approved.** A test checks that the
project's consent declaration is still empty and that every rights, consent, provenance and
registry file has the hash it had when the round began.

## 2. Recording (D2)

| Document | State |
| --- | --- |
| `docs/data_collection/FIRST_PARTY_RECORDING_GUIDE.md` | previous round; unchanged |
| `docs/data_collection/recording_checklist_singles.md` | **new** |
| `docs/data_collection/recording_checklist_doubles.md` | **new** |

The checklists are tick lists a person prints. They cover, between them: consent before
filming; full-court visibility; camera placement, height and stability; frame rate (60 fps
preferred, never below 30); resolution; shutter; lighting and flicker; exposure and white
balance lock; manual focus; audio (and that sound is part of what is consented to); camera
metadata to write down; singles and doubles play to capture; the doubles occlusion situations
to film on purpose (front-and-back, rotation, crossing, both at the net, leaving and
returning); file length and session duration; an independent paper score, which is the only
record of rally outcomes; unchanged originals; SHA-256 of each file; secure storage.

The doubles list adds what last round's findings make necessary: a higher camera, and
**partners in clearly different colours**, because nothing can tell two partners in the same
kit apart afterwards.

Nothing in the project records anything automatically.

## 3. Consent (D3)

| Item | State |
| --- | --- |
| Participant form | exists: `docs/FIRST_PARTY_BADMINTON_VIDEO_CONSENT_TEMPLATE.md` (13 separately initialled permissions). Not legally reviewed. A second form drafted this round was removed as a duplicate |
| Machine-readable record template | **new:** `docs/data_collection/templates/consent_record.template.json` |
| Dataset manifest template | **new:** `docs/data_collection/templates/dataset_manifest.template.json` |

The record template has: participant (pseudonymous id; minor and guardian fields), recording
(session, files, hashes), purpose (in the words shown to the participant), seven authorised
uses each with `granted`, conditions and expiry (recording, storage, annotation, evaluation,
training, commercial use, distribution), retention, withdrawal, reviewer, and approval
evidence (reference and hash of the signed document).

It is safe to ship because it cannot pass a gate: it says `is_template: true`, every `granted`
is `null`, and it carries no status. The annotation workflow refuses a template offered as a
rights decision (tested).

Recording permission does not include training, and evaluation permission does not include
commercial use: tested in `tests/test_annotation_workflow.py` test 17 and
`tests/test_data_readiness.py`.

## 4. Two independent annotators (D4)

`evaluation/data_readiness/annotation_workflow.py` (new).

| Requirement | Implemented | Test |
| --- | --- | --- |
| 1. Task assignment | `Task.assign`: recording (id, session, SHA-256), two annotators, a different adjudicator, the layers. Refused without a recorded rights decision for annotation | 01, 02, 03 |
| 2, 3. Annotator A and B annotate independently | `Task.save`, one file each | 04 |
| 4. Separate annotation records | `annotation_a.json`, `annotation_b.json` | 04 |
| 5. Peer labels hidden during annotation | `Task.peer_labels` refuses until **both** have submitted; refusals are logged | 05 |
| (sealing) | `Task.submit`: hash-sealed; no later change; an edit on disk is detected | 06, 07 |
| 6. Comparison report | `Task.compare`: agreement per layer and every disagreement | 10, 11 |
| 7. Disagreement classification | missing in one, label, timing, geometry, identity, annotator uncertain | 11, 12 |
| 8. Human adjudication | `Task.adjudicate`: only the adjudicator; a reason is required; accept A, accept B, replace, cannot be determined, remove | 13 |
| 9. Final ground-truth version | `Task.finalise`: refused while any disagreement is open; one version per task | 14, 15 |
| 10. Provenance | recording hash, both annotation hashes, comparison hash, agreement, taxonomy version, rights decision reference, hash-chained audit log | 15, 16 |

Layers supported: player boxes, player identities, racket boxes, shuttle points, court key
points, pose key points, contacts (time and hitter), strokes, rally boundaries, rally winners.

| Rule | How |
| --- | --- |
| The project's actual stroke taxonomy | labels are checked against `config/stroke_taxonomy.production.json` (9 classes). No class is added; a test fails if the list differs (08) |
| No forced labels | `UNKNOWN` and `UNCERTAIN` are accepted; an annotator's `UNCERTAIN` becomes a disagreement for the adjudicator |
| A winner only where independently known | a blank winner is refused; `NOT_INDEPENDENTLY_KNOWN` is the value to write (09) |
| No automatic merge | agreed items are kept as the first annotator wrote them; values are never averaged; `automatic_merges` is recorded as 0 (15) |
| Undetermined stays undetermined | `CANNOT_BE_DETERMINED` puts an item with no label in the ground truth |

**What is pending.** This is a library. It has no screen for drawing a box or marking a
contact. The existing annotation applications (`four_player_annotation/` on port 8535, the
stroke annotation app on 8530, the identity ground-truth app on 8534) each have their own
record formats and their own review rules, and the four-player application's test module has
had failures since October. Connecting them to this workflow means changing those
applications, which was not attempted. Until then the workflow can be driven from a script or
a notebook.

It has been run on generated labels only.

## 5. Agreement and splits (D5)

Agreement measures (`evaluation/data_readiness/agreement.py`, previous round, now called by
the workflow):

| Measure | For |
| --- | --- |
| Bounding box IoU | player and racket boxes |
| Key point error (normalised distance) | shuttle, court and pose points |
| Identity agreement (after the best label mapping) | player identities |
| Contact timing difference, within a tolerance | contacts |
| Stroke label agreement and Cohen's kappa | strokes |
| Rally boundary agreement (temporal IoU) | rally boundaries |

Splits (`readiness_gates.split`, `leakage`): whole sessions only; sessions that share a
participant, and now sessions that hold the same real match, stay together.

| Leakage | Detected as | Test |
| --- | --- | --- |
| Same match | `SAME_MATCH_IN_TWO_PARTITIONS` (**new**; needs `match_uid`) | 19 |
| Near-duplicate frames | `NEAR_DUPLICATE_CROSSES_PARTITIONS` | 19 |
| Augmented copies | `AUGMENTED_COPY_CROSSES_PARTITIONS` | 19 |
| Same session | a session is the unit; both of its videos land together | 19 |
| Evaluation labels reused in training | `EVALUATION_LABELS_REUSED_IN_TRAINING` (**new**; needs `label_set_id`) and `EVALUATION_VIDEO_USED_FOR_TRAINING` | 19 |
| Same participant | `SAME_PARTICIPANT_IN_TWO_PARTITIONS` | 19 |
| Test set used for tuning | `TEST_SET_USED_FOR_TUNING` | 19 |

The two new checks read optional fields. A manifest that leaves `match_uid` or `label_set_id`
empty is not checked for those two problems.

The workflow feeds the dataset gate: an unfinished task (open disagreements, no ground-truth
version) makes the dataset NOT_READY (test 17).

## 6. Tests

| Module | Tests | Result |
| --- | --- | --- |
| `tests/test_annotation_workflow.py` (new) | 21 | pass |
| `tests/test_data_readiness.py` (previous round) | 20 | pass |

An earlier version of the same-match check broke four of the previous round's tests, because
their fixture reuses `match_id` across sessions (there it is the match's number inside its
session). The check was changed to read a separate global field, `match_uid`; the tests were
not edited.

## 7. What must happen before any footage is used

1. Legal review of the participant form and answers to the questions in the legal pack.
2. Owner decisions: retention, minors, withdrawal after training, evaluation-only consent.
3. Register at least one real rights reviewer.
4. Record a session with the checklists, with signed forms.
5. The holder of the forms fills in consent records and the session declaration.
6. A reviewer records a rights decision per video, per use.
7. Connect an annotation screen to the workflow, or drive it from a script; two annotators and
   an adjudicator are named.
8. Annotate, compare, adjudicate, finalise.
9. Build the manifest, split by session, and run `readiness_gates.evaluate`.

Steps 1 to 6 are for people. None can be done by this software or by an assistant.
