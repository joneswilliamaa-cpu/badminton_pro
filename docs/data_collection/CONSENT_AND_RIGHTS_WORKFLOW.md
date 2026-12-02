# Consent and rights workflow

For the project owner, the person running a recording session, and the rights reviewer. It says
which permissions exist, who grants each, where each is recorded, and what the software checks.

**This is not legal advice and reaches no legal conclusion.** Consent, privacy, image-rights
and data-protection law differ by country and by the age of the participant. Every item marked
**LEGAL REVIEW** below needs a qualified lawyer for the country you record in before you rely
on it.

**Nothing in this round created a consent, rights, permission or approval record.** The
registers named here are still empty or unchanged, and no status was changed.

## 1. Purpose and scope of collection

| Item | Policy |
| --- | --- |
| Purpose | to obtain badminton footage that may lawfully be used to evaluate, and later train, the models in this project |
| Participants | adults who have signed the consent form. Minors only after **LEGAL REVIEW** and with guardian consent |
| Location | venues that have agreed in writing to filming |
| Equipment | cameras the project controls; see `FIRST_PARTY_RECORDING_GUIDE.md` |
| Retention | originals kept only as long as a permitted use needs them; the period is an owner decision recorded per session. **LEGAL REVIEW** |
| Access | named people only; the list is kept by the responsible owner |
| Security | originals on access-controlled storage, never in the repository, never in a Docker image (the packaging gate already denies video by default) |
| Responsible owner | one named person per session, who holds the signed forms |

## 2. Permissions are separate

Agreeing to be filmed is not agreeing to anything else. Each row is asked, granted, recorded
and withdrawn on its own. One tick box never covers two rows.

| Permission | What it allows | Who grants it |
| --- | --- | --- |
| Record | filming the person | each participant; the venue |
| Store | keeping the footage after the session | each participant |
| Annotate | a person marking up the footage | each participant |
| Evaluate | measuring model accuracy on it | each participant |
| Train | using it to fit model weights | each participant |
| Distribute | giving the footage or frames to anyone outside the named access list | each participant |
| Commercial use | using models trained or evaluated on it in a paid product | each participant |

The consent template (`docs/FIRST_PARTY_BADMINTON_VIDEO_CONSENT_TEMPLATE.md`) already asks
these as separate items. **LEGAL REVIEW** of that template is still outstanding.

A licence on a video is not consent from the people in it. `config/video_source_licenses.json`
records what a licence permits; `config/first_party_recording_consent.json` records what people
agreed to, and explains why the first cannot fill in the second.

## 3. The statuses

A video carries a set of independent statuses. Holding one never implies another.

| Status | Meaning |
| --- | --- |
| `PENDING_REVIEW` | recorded, not yet reviewed. The default. Nothing may read it |
| `RECORDING_AUTHORIZED` | every visible person and the venue agreed to the filming |
| `ANNOTATION_AUTHORIZED` | every visible person agreed to annotation |
| `EVALUATION_AUTHORIZED` | every visible person agreed to evaluation |
| `TRAINING_AUTHORIZED` | every visible person agreed to training |
| `COMMERCIAL_USE_AUTHORIZED` | every visible person agreed to commercial use |
| `WITHDRAWN` | someone withdrew. Overrides every authorisation for the uses withdrawn |
| `RESTRICTED` | something is unresolved (an unconsented person in shot, a missing form). Nothing may read it |

Rules:

- A status is granted only when **every** visible person granted that permission. One missing
  form makes the video `RESTRICTED` for that use.
- `EVALUATION_AUTHORIZED` does not allow training. `TRAINING_AUTHORIZED` does not allow
  commercial use. A video used for evaluation must never also be used for training
  (`DATASET_SPLIT_POLICY.md`), whatever it is authorised for.
- These map onto the uses the existing clearance tool already distinguishes
  (`scripts/video_clearance.py`: annotation, training, evaluation). This document adds no
  second register.

## 4. Who does what

| Step | Who | Where it is recorded |
| --- | --- | --- |
| 1. Explain and collect signed forms | session organiser | paper or signed PDF, kept by the responsible owner |
| 2. Record the session and its metadata | session organiser | the session record (recording guide, section 5) |
| 3. Declare the session | the person who ran it and holds the forms | one entry in `config/first_party_recording_consent.json` |
| 4. Review the declaration against the forms | an ACTIVE rights reviewer in `config/reviewer_registry.json` | a verdict in `config/stroke_video_rights_registry.json` |
| 5. Record provenance | the same reviewer | an entry in `config/dataset_provenance.json` with the file's SHA-256 |
| 6. Use | anyone on the access list | the software checks 3 to 5 before opening the file |

A coding agent does not do steps 1 to 5 and must not write those files. The reviewer registry
currently has no active reviewer, so step 4 cannot happen yet: registering a reviewer is the
owner's first action.

## 5. Templates

Each is a form for a person to complete. None is filled in, and none is a record.

| Template | Use | Where |
| --- | --- | --- |
| Participant consent (record, store, annotate, evaluate, train, distribute, commercial use as separate items) | every visible person | `docs/FIRST_PARTY_BADMINTON_VIDEO_CONSENT_TEMPLATE.md` |
| Venue filming permission | the venue | `docs/VIDEO_RIGHTS_PERMISSION_REQUEST.md` (adapt the request) |
| Session declaration | the organiser | field list in `config/first_party_recording_consent.json` (`required_fields`) |
| Withdrawal request | a participant | section 6 below |
| Retention and deletion decision | the responsible owner | section 7 below |

### Withdrawal request (template)

```
Withdrawal request
Participant id: ____________      Date: ____________
I withdraw my agreement to (tick each that applies):
  [ ] storing footage of me        [ ] annotation       [ ] evaluation
  [ ] training                     [ ] distribution     [ ] commercial use
  [ ] everything
Sessions this applies to (or "all"): ______________________________
Signature: ____________________
Received by: __________________   Date received: ____________
```

### Retention and deletion decision (template)

```
Retention and deletion decision
Session id: ____________          Decided by (responsible owner): ____________
Keep originals until: ____________   Reason: ______________________________
On that date:  [ ] delete originals and derived frames   [ ] review again
Derived data (annotations, features, model weights) decision: ______________
Date: ____________    Signature: ____________________
```

## 6. Withdrawal

1. A participant may withdraw any permission at any time, with no reason.
2. On receipt, the responsible owner marks every affected video `WITHDRAWN` for the uses named,
   the same day. From then on the software refuses those uses.
3. Footage is removed from annotation queues, evaluation sets and training sets. An evaluation
   set that loses a video gets a new version number; results on the old version are kept but
   marked as measured on a superseded set.
4. Whether a model already trained on withdrawn footage must be retrained is a **LEGAL REVIEW**
   question. Until answered, record which model versions used which sessions so the question
   can be answered at all.
5. The withdrawal form is kept. The record of a withdrawal is not itself deleted.

## 7. Deletion

Deleting footage means the originals, every copy, extracted frames and crops. It is done by
the responsible owner, logged (what, when, by whom, which SHA-256), and it is the only step in
this workflow that cannot be undone. Nothing in the software deletes first-party footage
automatically.

## 8. What the software checks today

| Check | Where |
| --- | --- |
| A video must be cleared for the specific use before a harness reads it | `streamlit_app/services/video_eligibility_service.py`, `scripts/video_clearance.py` |
| Evaluation data must be `LICENSED_DATASET` or first-party with records | `config/dataset_provenance.json`, `evaluation/datasets/evaluation_manifest.json` |
| No video, dataset or checkpoint enters a Docker image | `config/docker_packaging_allowlist.json`, `scripts/validate_docker_context.py` |
| A dataset is not eligible merely because annotations exist | `evaluation/data_readiness/readiness_gates.py` |

The owner's analysis policy (`config/video_analysis_policy.json`) lets the dashboard analyse a
video. It is not an evaluation, annotation or training permission, and no gate treats it as
one.

## 9. Open items for the owner

1. **LEGAL REVIEW** of the consent template for each country of recording.
2. Register at least one ACTIVE rights reviewer.
3. Decide the retention period.
4. Decide the policy for minors, or exclude them.
5. Decide what happens to trained models when a participant withdraws.
