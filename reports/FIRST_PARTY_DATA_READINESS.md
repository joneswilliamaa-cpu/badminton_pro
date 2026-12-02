# First-party data readiness

For the project owner. Date: 2026-11-13. Workstream D.

## 1. Outcome

| Question | Answer |
| --- | --- |
| Is the consented data collection process ready? | **On paper, yes; in practice, no.** The guide, workflow, annotation specification, adjudication workflow and split policy are written, and the checks that enforce them are coded and tested. No session has been recorded, no consent collected, no reviewer registered |
| Can two annotators independently create ground truth? | The procedure and the agreement measures exist. No annotator is registered and no first-party video exists, so it has not been done |
| Was any consent, rights or reviewer record created? | **No.** The registers are unchanged and still empty (a test asserts it) |
| Does any eligible real footage exist now? | No. Nothing changed: the only eligible real data is still the licensed pose keypoint set |

| Status | Value |
| --- | --- |
| FIRST_PARTY_RECORDING_GUIDE_COMPLETE | YES |
| CONSENT_WORKFLOW_COMPLETE | YES (as a document; **legal review outstanding**) |
| ANNOTATION_GUIDELINES_COMPLETE | YES (untested on real footage) |
| TWO_ANNOTATOR_WORKFLOW_COMPLETE | YES (procedure and code; never executed) |
| DATASET_SPLIT_POLICY_COMPLETE | YES |

"Complete" here means the deliverable exists and is internally checked. None of it has met
real footage, real annotators or a lawyer.

## 2. What was delivered

| Deliverable | Where |
| --- | --- |
| Recording guide: camera placement and settings, singles and doubles scenarios, per-video metadata | `docs/data_collection/FIRST_PARTY_RECORDING_GUIDE.md` |
| Collection policy, separate permissions, statuses, roles, templates, withdrawal, deletion | `docs/data_collection/CONSENT_AND_RIGHTS_WORKFLOW.md` |
| Annotation specification for players, tracking, shuttle, racket, court, pose, contact, stroke, rally | `docs/data_collection/ANNOTATION_GUIDELINES.md` |
| Two-annotator procedure, agreement measures, adjudication, versions, audit history | `docs/data_collection/ANNOTATION_ADJUDICATION_WORKFLOW.md` |
| Session-level split, leakage kinds, group counts | `docs/data_collection/DATASET_SPLIT_POLICY.md` |
| Agreement measures (box IoU, keypoint distance, identity, event timing, label agreement with Cohen's kappa, rally boundaries) | `evaluation/data_readiness/agreement.py` |
| Readiness gates, deterministic session split, leakage check | `evaluation/data_readiness/readiness_gates.py` |
| Tests | `tests/test_data_readiness.py`, 20 tests, passing |

These build on what already existed and do not duplicate it: the participant consent template,
the session declaration file, the rights registry, the reviewer registry, the provenance
registry, the clearance tool, the ground-truth schema and the blind two-annotator tool.

## 3. The readiness gates

A dataset does not become eligible because annotations exist. `readiness_gates.evaluate`
returns NOT_READY with the list of failed gates unless all of these hold:

| Gate from the brief | Check | Test |
| --- | --- | --- |
| Source rights | `RECORDING_AUTHORIZED` on every video | 02, 05 |
| Participant permissions | a consent document reference for **every** listed participant | 03 |
| Recording ownership | a recorded owner | 07 |
| Allowed uses | the status for this specific use **and** the use listed in the video's allowed uses. No status implies another | 05, 06 |
| Withdrawn, restricted, pending | each blocks every use | 04 |
| Annotation quality | two different annotators, independent, a separate adjudicator, no open disagreement, agreement measured and above the floor | 08, 09 |
| Provenance | a provenance record | 02 |
| Dataset version | present | 07 |
| Hashes | a SHA-256 per video, no duplicates | 07 |
| Split integrity | the leakage check is clean | 17, 18 |
| Independent group count | fewer than 5 sessions marks the benchmark LIMITED | 18 |
| Reviewer decision | present on every video | 02 |

The gate reads records; it decides nothing about rights itself. A status is whatever an
authorised reviewer recorded.

The agreement floors and the 5-session threshold are declared starting values, not validated
ones.

## 4. What the tests used

Records built in memory and marked as fixtures. No record was written to a consent, rights,
reviewer or provenance register, and none describes real footage or a real person.

## 5. What the owner must do, in order

| # | Action | Blocks |
| --- | --- | --- |
| 1 | **Legal review** of the consent template and the workflow for each country of recording, including minors and what a withdrawal means for trained models | everything |
| 2 | Decide retention, the access list, and the responsible owner | recording |
| 3 | Register a rights reviewer, two annotators and an adjudicator in `config/reviewer_registry.json` | review and annotation |
| 4 | Run a **pilot session** with the recording guide: one singles and one doubles session, consent from everyone visible | |
| 5 | Record the session declaration; the reviewer records the rights verdict and provenance | any use of the footage |
| 6 | Annotate the pilot twice, measure agreement, adjudicate, revise the guidelines and floors from what was learnt | ground truth |
| 7 | Record at least 5 independent sessions before reporting any result as more than LIMITED | generalisation claims |
| 8 | Approve accuracy targets (`evaluation/config/acceptance_thresholds.yaml`) | any PASS |

Until steps 1 to 6 are done, every model except pose stays NOT_EVALUATED or SYNTHETIC_ONLY,
and synthetic evaluation continues as the regression check it is.

## 6. What this unlocks, and what it does not

First-party evaluation footage would let the open items of this round be closed with evidence:
side attribution on real contacts (O1), the trade-off of the doubles uncertainty layer (O2),
real position noise for the movement estimator (O4), rally accuracy, and the shuttle recall
needed before any shuttle-stage optimisation.

It does not change the commercial status of any model. The trained checkpoints depend on data
whose rights are unresolved; evaluating them on clean footage measures them, it does not
clear them.
