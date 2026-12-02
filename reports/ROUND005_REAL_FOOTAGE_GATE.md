# Round 005: real footage gate

For the project owner and anyone who wants to evaluate the platform on real video.
Date: 2026-11-18. Task BADMINTON-PRODUCTION-READINESS-005, G4.

**Status: every real video is blocked; 0 are cleared for evaluation.** Real-world accuracy of
hitter attribution, doubles identity, strokes and Coach answers therefore stays
**NOT_EVALUATED_NO_ELIGIBLE_DATA**. A synthetic video never satisfies this gate.

## 1. The gate already exists, and fails closed

It is implemented by:
- `streamlit_app/services/video_eligibility_service.py`, with checks in
  `src/stroke_temporal/data_readiness.validate_candidate`;
- `scripts/video_clearance.py`, its read-only command line;
- the release gate condition `real_footage_evaluation` (`scripts/production_release_gate.py`).

The gate:
- reads records only;
- never reads, hashes or decodes the video;
- identifies a file by the SHA-256 that its holder computes.

## 2. The brief's seven requirements, mapped to the gate's checks

| Requirement | Gate check(s) | Record that settles it | Present today |
| --- | --- | --- | --- |
| 1. Footage ownership evidence | `rights_declaration`, `source_identity`, `storage_permitted` | `config/footage_rights_declaration.json` (rights basis + evidence, written by the rights holder) | 0 |
| 2. Participant consent | `player_consent`, `collection_context` | `config/first_party_recording_consent.json` + the candidate's session id | 0 |
| 3. Authorised rights-review decision | `rights_review`, `documentary_finding` | `config/footage_rights_review_ledger.jsonl`, by a `DATASET_RIGHTS_REVIEW` holder, on the current declaration digest | 0 reviewers, 0 decisions |
| 4. Eligible intended-use scope | `license_scope` + the decision's `uses` (`evaluation` named explicitly) | the review decision | 0 |
| 5. Dataset registration | `match_grouping`, `partition`, `near_duplicate`, `prior_use` | `config/coach_video_candidates.json` (owner-written) | file absent |
| 6. Approved annotation taxonomy | `annotation_contract` | `config/stroke_annotation_contract.approvals.jsonl`; the contract is `PROPOSED_NOT_APPROVED` | 0 approvals |
| 7. Authorised data reviewer | `reviewer_authorization` | two annotators + one adjudicator granted in `config/stroke_permission_ledger.jsonl` | 0 |

Checks whose failure no record can lift:
- `license_scope`: research-only and broadcast sources;
- `documentary_finding`: a LICENSE_BLOCKED finding;
- `prior_use`: bytes already consumed as a final test.

## 3. Evidence that it blocks (run this round)

For an unknown digest (64 × `a`), `scripts/video_clearance.py --use evaluation` answered:
- **verdict BLOCKED, exit code 1**;
- `rights_review` NO_RIGHTS_REVIEW_DECISION;
- `rights_declaration` NO_RIGHTS_DECLARATION;
- `player_consent` and `collection_context` NO_SESSION_ID_FOR_CONSENT.

The same digest is refused for `training`, `annotation` and `product`.

The checklist for evaluation use, `scripts/video_clearance.py --steps --use evaluation --json`,
shows:
- `cleared: 0`;
- every required record present: 0.

The release gate reports `real_footage_evaluation: PENDING_OWNER_ACTION`, with
videos_cleared_for_evaluation 0. `tests/test_production_release_gate.py` 11 pins that.

## 4. To clear one real video (owner and people only)

Follow `scripts/video_clearance.py --steps --use evaluation`. In order:
1. The rights declaration, by the rights holder.
2. The consent declaration, by the session lead.
3. The candidate entry, by the owner.
4. A rights reviewer granted, then the reviewer's decision naming `evaluation`.
5. Two annotators and an adjudicator granted.
6. The annotation contract approved.

Then the gate passes for that file and that use only.

Restricted broadcast, BFMD and unknown-origin footage can never pass: `license_scope` refuses
them whatever records exist. This round opened none of it.
