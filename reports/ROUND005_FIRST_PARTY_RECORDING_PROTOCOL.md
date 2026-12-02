# Round 005: first-party recording protocol

For the project owner and whoever will run recording sessions (coach, club officer or
operator). Date: 2026-11-18. Task BADMINTON-PRODUCTION-READINESS-005, G2.

**Status: no recording may take place yet.** The project's rule is no recording before legal
review (decision 9) and an approved consent form. This protocol is the controlled process to
follow afterwards. It is a draft for the lawyer to review, not an approved procedure. Camera,
filming and note-taking detail is in `docs/data_collection/FIRST_PARTY_RECORDING_GUIDE.md` and
the singles and doubles checklists beside it. This document sets the controls around them.

## 1. Sessions covered

| Session type | Players | Extra controls |
| --- | --- | --- |
| Singles match | 2 | both sides' consent; umpire and line judges in shot also need consent or must be out of frame |
| Doubles match | 4 | four consents; partner identity recorded per side (D1 to D4 slots); identity swaps are expected, so record who started where |
| Training session | 1 to many | every person in frame, including coaches and feeders; drills recorded as training, never as a match |
| Club match / tournament | 2 or 4 per court | written venue permission; no other courts in frame; spectators out of frame or covered by venue signage **only if the lawyer says signage suffices** |

## 2. Before the session (all required; a missing item means no recording)

1. **Recording permission:** written permission from the venue, recorded with its reference.
2. **Participant information:** each participant receives the information sheet:
   - purpose;
   - uses (each listed separately);
   - retention;
   - withdrawal;
   - contact.
3. **Consent:** each identifiable person signs the approved consent form, ticking each use
   separately. A guardian signs for a minor. See `ROUND005_CONSENT_WORKFLOW_SPEC.md`.
4. **Session id:** assigned before filming, in the form `fp_<yyyy_mm_dd>_<venue>_<court>`.
5. **Participant identifiers:** pseudonymous ids (`P001`, ...) mapped to names in a separate
   access-restricted register, never in file names or annotations.
6. **Storage:** a location that only named people can open, chosen and written down.

## 3. During the session: the recording record

The person running the session fills in one record per file. Its fields mirror the
`required_fields` of `config/first_party_recording_consent.json` so it can be transcribed by
that person:

| Field | Example |
| --- | --- |
| session_id | fp_2026_12_05_clubhall_court2 |
| match_identifier | singles_01 (one per match within the session) |
| session_type | singles / doubles / training |
| recording_owner | the person or club who made the recording |
| video_rights_owner | if different |
| recording_location | venue, city, country |
| recording_date, start and end time | |
| camera and setup | model, position (behind baseline, height), resolution, frame rate |
| participants | pseudonymous ids, side and starting position, consent document reference each |
| consent_scope | the uses ticked, per participant (the narrowest one applies to the file) |
| incidents | anyone unconsented entering the frame, with the time |

## 4. After the session

1. Copy the files off the camera, compute SHA-256 and store the originals read-only. The digest
   identifies the file in every later record.
2. Any unconsented person in frame makes that file unusable until resolved. Cut, re-record or
   discard; never blur silently.
3. The person who ran the session writes the consent declaration
   (`config/first_party_recording_consent.json`). The rights holder writes the rights
   declaration (`config/footage_rights_declaration.json`). **Neither can be written by the
   software or an assistant.**
4. A rights reviewer (decision 10) records a decision per file. Until then the file is
   `PENDING_REVIEW` and blocked from annotation, training and evaluation.
5. **Withdrawal:** on request, the file and every derived record (analysis, annotations,
   features) are removed or excluded, per `docs/data_collection/CONSENT_AND_RIGHTS_WORKFLOW.md`
   §6. A model already trained on the file is handled as the lawyer advises (legal pack question
   10).
6. **Retention:** as decided by the owner on legal advice (decision 15b / legal pack question 4).
   No value is set here.

## 5. Access

Original files, the name register and the consent forms are restricted to named people,
recorded with the storage location. Analysis copies follow the platform's tenant rules.
