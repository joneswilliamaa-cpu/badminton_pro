# Owner decisions the annotation app cannot make

**Version:** 1 (2026-10-15).

**Status:** none of these decisions has been made. The app records no approval, label, consent or rights decision of its own, and none was created to write this document.

Every row below says three things:

- what the owner must decide;
- the record that would carry the decision (written through the project's existing code, never by this app);
- the current state, with the evidence for it.

## A. Needed before ANY real footage can be annotated

| # | decision | record that carries it | state today |
|---|---|---|---|
| A1 | Which pilot videos may be annotated and stored. Each needs a rights basis for its exact bytes. | `config/footage_rights_declaration.json` | 0 declarations |
| A2 | Participant consent for the recording session. All four players must be covered; the uploader is not a participant. | `config/first_party_recording_consent.json` | 0 declarations |
| A3 | A `RIGHTS_CLEARED` decision naming `annotation` (and `storage`), recorded by a person holding `DATASET_RIGHTS_REVIEW` | `config/footage_rights_review_ledger.jsonl` (written via `src/stroke_temporal/rights_review.py`) | file absent; no person holds `DATASET_RIGHTS_REVIEW` |
| A4 | Who annotates and who adjudicates. The project gate requires two annotators (one `STROKE_ANNOTATE_PASS_1`, one `STROKE_ANNOTATE_PASS_2`) and a **different** adjudicator (`STROKE_ADJUDICATE`). | `config/reviewer_registry.json` + `config/stroke_permission_ledger.jsonl` (via `src/stroke_temporal/governance.py`) | 1 registered reviewer, no permissions; ledger absent |
| A5 | **Which annotation contract applies to doubles.** The gate requires an approved contract. The only one is `nine_class_annotation_contract/1`, written for singles. Either approve it for this use, or commission a doubles contract (which needs a code change to the gate). | `config/stroke_annotation_contract.approvals.jsonl` | contract `PROPOSED_NOT_APPROVED`; no approver holds `STROKE_CONTRACT_APPROVE` |
| A6 | Per video: the consent session, the assigned people, the match group, and a near-duplicate check | `four_player_annotation/config/owner_candidates.json` (format in the app README, section 3) | absent |
| A7 | **The A–D slot convention:** which player is A, B, C and D in a match. For example: A and B are the team that serves first, and A is that team's first server. The app records slots, but it does not define what they mean. | the pilot protocol | not decided |

## B. Needed before any annotation can be TRAINING data

| # | decision | record that carries it | state today |
|---|---|---|---|
| B1 | **The authoritative doubles stroke taxonomy.** See the note after this table. | `config/doubles_stroke_taxonomy.json`, checked by `src/stroke_doubles/training_readiness.taxonomy_problems` | absent |
| B2 | **The doubles labelling policy:** one annotation pass plus review (what the app does), or two blind passes plus adjudication (the project's nine-class policy). The app writes `NO_APPROVED_DOUBLES_LABELLING_POLICY` on every record. Lifting it needs this decision **and** a code change. | a policy document, then a code change in `four_player_annotation/export.py` | not decided |
| B3 | Training rights: consent covering `commercial_ml_training`, and a rights decision whose permitted uses include `training` | as A1–A3 | none |
| B4 | **Whether labels made with AI suggestions visible may ever be training data.** The app marks them ineligible (`AI_SUGGESTIONS_WERE_VISIBLE_WHILE_LABELLING`). | the policy in B2 | not decided; ineligible by default |
| B5 | Acceptance criteria for any model trained on the labels: the per-class recall floor and the abstention-rate ceiling, then a held-out freeze | `config/stroke_acceptance_criteria.proposed.json` (both values deliberately null) → `config/stroke_heldout_freeze.approvals.jsonl` | `PROPOSED_NOT_APPROVED`; freeze log absent |
| B6 | Training requirements | `config/stroke_training_requirements.proposed.json` + approvals log | `PROPOSED_NOT_APPROVED`; no approver holds `STROKE_REQUIREMENTS_APPROVE` |

**About B1, the taxonomy.** The app's draft has seven labels: smash, clear, drop, drive, net_shot, lift and a single **serve**. The project's nine-class taxonomy (`stroke-9-class-v1`, unapproved) splits serves into high_serve, flick_serve and low_serve. **Serve labels made under the draft cannot be mapped onto the nine classes without re-annotation.** Decide the taxonomy before labelling strokes for anything but a workflow test.

## C. Annotation-quality and record policy

| # | decision | state today |
|---|---|---|
| C1 | **Pilot acceptance criteria:** what return rate, UNKNOWN rate and reviewer-disagreement rate is acceptable, and what happens when they are exceeded | none exist; the app reports counts only and sets no threshold |
| C2 | **What happens to a video's records and exports when its clearance is revoked.** Today the app refuses every new action on that video at once. Its existing records stay in the store and are still exported, marked `FOOTAGE_NOT_CLEARED_FOR_TRAINING`. Deletion or exclusion is a policy choice. | not decided |
| C3 | Whether to measure agreement with a second, blind pass on a subset. The app can run a second store through another configuration file. No comparison tool exists. | not decided |
| C4 | Who may export, and where exports may be kept. The app has no login; exports are local and git-ignored. | not decided |

## Unchanged by this document

- `TRAINING_BLOCKED` (0 of 8 gates).
- `INTEGRATED_DISABLED`.
- `LEGACY_ALL_OFF`.
