# Round 005: consent workflow specification

For the project owner, the lawyer reviewing consent, and the engineers who maintain the consent
records. Date: 2026-11-18. Task BADMINTON-PRODUCTION-READINESS-005, G2.

**No consent exists** (0 declarations in `config/first_party_recording_consent.json`). This
specification describes how consent must be collected and recorded once the form is approved.
A template is not approved consent, and nothing here creates a consent record.

## 1. Principles (from the existing records, kept)

- **Per person.** Consent is given by each identifiable person, not counted per session.
- **Per use.** Uses are separate permissions; one never implies another:
  - recording;
  - storage;
  - analysis in the product;
  - temporal annotation (frame extraction, 31-frame windows);
  - model training;
  - model evaluation;
  - commercial deployment of a trained model;
  - third-party processing (for example an annotation service);
  - redistribution of clips.
- **Written by people.** The declaration is written by the person who ran the session and holds
  the signed forms. The software and assistants never write one
  (`no_declaration_was_invented`, `who_may_write_an_entry`).
- **Revocable.** Withdrawal is honoured from the date received; the effect on already-trained
  models follows legal advice.

## 2. States

```
NOT_REQUESTED -> REQUESTED -> SIGNED (form held) -> DECLARED (record written by the session lead)
     -> UNDER_RIGHTS_REVIEW -> CLEARED_FOR <uses> | REFUSED | NEEDS_MORE_EVIDENCE
SIGNED/DECLARED/CLEARED -> WITHDRAWN (on request; all uses stop)
```

Only `CLEARED_FOR` a use lets the clearance gate pass that use (`ROUND005_REAL_FOOTAGE_GATE.md`).

## 3. Records and who writes them

| Record | Written by | Holds | File |
| --- | --- | --- | --- |
| Signed form | the participant (or guardian) | signature, date, uses ticked | kept outside the repository; only a reference is recorded |
| Consent declaration | the session lead | session, participants with form references, uses, status COMPLETE | `config/first_party_recording_consent.json` |
| Rights declaration | the rights holder | file sha256, rights basis and evidence, `player_consent_obtained`, permitted uses | `config/footage_rights_declaration.json` |
| Rights review decision | a reviewer holding `DATASET_RIGHTS_REVIEW` | RIGHTS_CLEARED for named uses, on the current declaration digest | `config/footage_rights_review_ledger.jsonl` via `scripts/stroke_annotation_governance.py rights-decision` |
| Withdrawal | the session lead, on the participant's request | date, scope, files affected | template in `docs/data_collection/CONSENT_AND_RIGHTS_WORKFLOW.md` §5 |

## 4. Minimum content of the approved form (for the lawyer to confirm)

- Identity of the controller and contact.
- Each use listed separately, with its own yes/no.
- Retention period, or the rule for setting it.
- How to withdraw, and what withdrawal does and does not undo.
- Minors: guardian signature and the minor's assent where required.
- Whether derived data (pose, movement, statistics) is covered, and whether it may be shared
  with the club or coach.

## 5. Checks the software already makes

- **Ineligible videos are refused.** The clearance gate (`video_eligibility_service`,
  `scripts/video_clearance.py`) refuses annotation, training and evaluation for any video
  without:
  - a rights declaration;
  - a consent declaration;
  - a reviewer decision naming that use.

  Today it reports 0 videos cleared for evaluation.
- **No consent is invented.** Consent cannot be derived from a dataset licence, a platform's
  terms or a count of people (`participant_consent_cannot_be_derived_from`).

## 6. What is missing (owner and legal actions)

- The approved form.
- A named session lead per session.
- A rights reviewer.
- Storage for the signed forms.
- Retention values.
- The withdrawal effect on models.

These are decisions 9, 10, 11 and 15b.
