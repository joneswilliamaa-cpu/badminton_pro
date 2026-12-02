# First-party footage: legal review pack

Written for: a qualified lawyer reviewing the project's plan to record its own badminton
footage, and the project owner who will brief them. Date: 2026-11-15. Task
BADMINTON-PRODUCTION-READINESS-003, phase D1.

**This document gives no legal conclusion and approves nothing.** It was prepared by an
engineering assistant. It describes what the project intends to do, what its documents and
software currently say, where they disagree with each other, and the questions that need a
lawyer's answer. No legal status, rights record or consent record was changed in preparing it.

## 1. What is asked of the reviewer

1. Review the participant consent form and say whether it can be used, in each country where
   recording is planned.
2. Answer the questions in section 6.
3. Say which of the inconsistencies in section 5 must be resolved before any recording.

Until that is done, the project's own rule is: **no recording.**

## 2. What the project intends

| | |
| --- | --- |
| Activity | film amateur badminton play (singles and doubles) with one fixed camera, with the players' agreement |
| Who is filmed | adult club players; whether minors may take part is undecided (section 6) |
| What is derived | player positions, body key points, racket and shuttle positions, stroke labels, rally boundaries; measurements such as distance and speed |
| Why | to measure how accurate the project's analysis software is, and possibly to train its models and to sell a product built with them |
| Where the footage is kept | project storage; access limited to named people (to be specified) |
| Current state | **nothing has been recorded. There are no participants, no signed forms and no consent records** |

## 3. The documents to review

| Document | What it is | Review state |
| --- | --- | --- |
| `docs/FIRST_PARTY_BADMINTON_VIDEO_CONSENT_TEMPLATE.md` | the form a participant signs: 13 separately initialled permissions (a to m), a withdrawal section, a section for under-18s | **not reviewed** |
| `docs/data_collection/CONSENT_AND_RIGHTS_WORKFLOW.md` | how permissions are asked, recorded, reviewed and withdrawn inside the project | not reviewed |
| `docs/data_collection/templates/consent_record.template.json` | new this round: an empty machine-readable record, one per participant per session, filled in from the signed form | not reviewed |
| `config/first_party_recording_consent.json` | the session-level declaration the software reads. Currently **empty** (`declarations: []`) | existing project record; unchanged |
| `docs/legal/CONTRIBUTOR_CONSENT_TEMPLATE.md`, `CONTRIBUTOR_IP_ASSIGNMENT_TEMPLATE.md` | for people who contribute work, not footage | out of scope here |
| `docs/data_collection/FIRST_PARTY_RECORDING_GUIDE.md`, `recording_checklist_singles.md`, `recording_checklist_doubles.md` | how a session is run | practical; includes "do not record unless every form is signed" |
| `docs/data_collection/DATASET_SPLIT_POLICY.md`, `ANNOTATION_GUIDELINES.md`, `ANNOTATION_ADJUDICATION_WORKFLOW.md` | technical | for information |

## 4. The permissions, kept separate

The project's rule, in its own words: agreeing to be filmed is not agreeing to anything else.

| Permission | Participant form item | Consent record template field | Status the software checks | What it allows |
| --- | --- | --- | --- | --- |
| Recording | a | `recording` | `RECORDING_AUTHORIZED` | filming the session |
| Storage | b | `storage` | none of its own | keeping the footage |
| Annotation | c (frames), f (stroke labelling); d, e (software measurement) | `annotation` | `ANNOTATION_AUTHORIZED` | people marking up the footage |
| Evaluation | h | `evaluation` | `EVALUATION_AUTHORIZED` | measuring accuracy on it |
| Training | g | `training` | `TRAINING_AUTHORIZED` | fitting model weights |
| Commercial use | i | `commercial_use` | `COMMERCIAL_USE_AUTHORIZED` | a paid product built or tested with it |
| Distribution | k, l (publication), m (third-party processing) | `distribution` | none of its own | giving footage or frames to anyone else |
| Withdrawal | section 5 of the form | `withdrawal` | `WITHDRAWN` (overrides every authorisation) | ending any of the above |

What the software enforces today, on records only (there are none):

- a use is allowed only if **every** visible person granted exactly that use;
- no status implies another: evaluation does not allow training, training does not allow
  commercial use;
- a video used for evaluation is never used for training;
- an annotation task is refused without a recorded decision authorising annotation
  (`evaluation/data_readiness/annotation_workflow.py`), and a template offered as a decision
  is refused;
- a dataset is not eligible because annotations exist
  (`evaluation/data_readiness/readiness_gates.py`).

## 5. Inconsistencies found between the project's own documents

These were found by reading the documents against each other. None was changed: each needs a
decision.

| # | Inconsistency | Where | Why it matters |
| --- | --- | --- | --- |
| 1 | **An evaluation-only consent has no path through the session declaration.** Its gate rule makes a session eligible only when commercial training, commercial deployment, temporal annotation and participant consent are **all** true | `config/first_party_recording_consent.json` `gate_rule`, against the workflow document's separate `EVALUATION_AUTHORIZED` status | a participant who agrees to evaluation but not to training or commercial use would make the whole session ineligible, although the workflow says evaluation can be authorised alone. Either the gate or the workflow must change |
| 2 | **The form marks five items "required"** (recording, storage, frame extraction, stroke annotation, training). A participant who declines training cannot take part, so evaluation-only participation is not offered | the participant form, section 3 | whether bundling training into "required" is acceptable is a legal question (section 6, question 3) |
| 3 | **Three granularities.** The form has 13 items, the record template 7 uses, the session declaration 4 true/false fields | the three documents | the mapping in section 4 is this document's reading, not an agreed one. Items d, e, j (pose, detection, derived features) have no field of their own in the record or the declaration |
| 4 | **Storage and distribution have no status the software checks** | the workflow document, section 3 | they are recorded but not enforced by a gate |
| 5 | **Retention is undecided.** The form says footage is kept "for as long as it is in use"; the workflow lists the retention period as an open owner decision; the record template has `delete_raw_footage_by` empty | all three | a fixed period, or a rule for setting one, is needed before a form can be signed |
| 6 | **Effect of withdrawal on trained models is undecided** | the workflow, open item 5; the form, section 5 | the form must say truthfully what can and cannot be undone |
| 7 | **Minors.** The declaration requires a guardian's signature; whether minors are admitted at all is an open owner decision | the declaration `minors`; the workflow, open item 4 | |
| 8 | **Audio.** The recording checklists say audio may be recorded and that it is part of what is consented to; the participant form does not mention sound | checklists, form | voices of participants and bystanders may be captured |
| 9 | **No rights reviewer is registered.** Every clearance needs a reviewer holding `DATASET_RIGHTS_REVIEW`; the registry lists none available | `config/stroke_video_rights_registry.json` | no footage can be cleared until a real person takes the role |

## 6. Questions for the reviewer

1. In each country of recording: is the form sufficient as consent for filming identifiable
   adults playing sport, and for each later use listed? What must be added?
2. Does data-protection law there treat body key points, movement measurements or recognisable
   images as a special category, and does that change the lawful basis or the form?
3. May participation be made conditional on agreeing to training (form items marked
   "required")? If not, how should evaluation-only participation be offered?
4. Minors: may they take part, with what additional consent, and with what limits on use?
5. Retention: what period, or what rule, is defensible? What must be deleted on withdrawal,
   and how fast?
6. Withdrawal after training: what must the form promise, and what must the project be able
   to do, about a model already trained with the footage?
7. Commercial use: is a separate agreement or consideration needed for a participant's footage
   to be used in a product that is sold?
8. Third-party processing (form item m): what terms are needed with an annotation or cloud
   provider, and may footage leave the country?
9. Bystanders, coaches, officials and venue staff in frame or on audio: what is required?
10. The venue: what permission is needed, in what form?
11. Who is the controller of this data, and what record-keeping (register of processing,
    impact assessment) does the project need before it starts?
12. Copyright in the recording: who owns it, and is the participant granting a licence or
    only consenting?

## 7. What exists to support a decision

| Evidence | Where |
| --- | --- |
| The gates and their tests (20 + 21 tests on generated records) | `tests/test_data_readiness.py`, `tests/test_annotation_workflow.py` |
| Proof that no consent or rights record was created or changed in this round | `tests/test_annotation_workflow.py` test 21; the hash snapshot `outputs/stroke_classification/rollback/production_readiness_003_20261115/config_hashes_at_start.txt` |
| The state of existing footage (none usable) | `reports/FIRST_PARTY_DATA_READINESS.md`, `config/stroke_video_rights_registry.json` |
| Why a licence is not consent | `config/first_party_recording_consent.json`, opening section |

## 8. What this pack does not do

- It does not approve the form, the workflow or any recording.
- It does not say the project complies with any law.
- It does not change any rights, consent, provenance or licensing record.
- It does not cover the project's existing third-party footage or model licences, which have
  their own records and remain NOT_CLEARED.
