# Feature enablement: what is on, what is blocked, and what each blocker needs (2026-11-03)

Written for the project owner. It answers the brief "Resolve all blockers … and enable the requested features wherever the requirements are satisfied".

## 1. Final status

| Feature | Evaluation | Production / coach-facing |
|---|---|---|
| Hitter attribution | **ENABLED_FOR_EVALUATION** (the evaluation scope, dashboard on 8538). It runs only on a video the records clear for `evaluation`; today that is none, so it has run on generated clips only. | **PRODUCTION_DISABLED** |
| Landing estimation | **ENABLED_FOR_EVALUATION**, same limits | **PRODUCTION_DISABLED** |
| Coach dashboard outputs (evidence panel) | **ENABLED_FOR_EVALUATION**, same limits | **PRODUCTION_DISABLED** |
| Coach overlay | **ENABLED_FOR_EVALUATION**, same limits | **PRODUCTION_DISABLED** |
| Court consensus (the contact detector's court) | **BLOCKED** | **PRODUCTION_DISABLED** |
| New video analysis | **BLOCKED**: 0 videos cleared for `evaluation` | **BLOCKED**: 0 videos cleared for `product`; also **PRODUCTION_DISABLED** for the layers above |

Nothing was enabled this round that was not already enabled. No requirement newly became true, because no record exists that could make one true. The production state is unchanged: `LEGACY_ALL_OFF`, `INTEGRATED_DISABLED` and `TRAINING_BLOCKED`.

**What this round changed:** three defects that would have kept the legitimate workflow shut or misled you even after you recorded every record (section 2). No rights, consent, reviewer, permission, authorisation, approval or evaluation record was created or edited. No flag, manifest, frozen dataset, model, threshold or taxonomy was touched. No real video was opened, hashed or analysed.

## 2. Changes

| File | Change |
|---|---|
| `streamlit_app/services/video_eligibility_service.py` | **Fix:** evaluation use could never clear (below). **The guide now follows the use:** five records for product and storage, eight for annotation, training and evaluation, each naming the exact permission flags the gate checks for that use. **New `record_check(sha256, use)`:** every gate check for one video's digest, read from the records only. The warning names the people steps for evaluation use. |
| `streamlit_app/dashboard/views/overview.py` | The guide's intro gives the number of records for the use, and the command that checks one video. |
| `scripts/video_clearance.py` (new) | `--sha256 HEX [--use U]`: every check, why it fails, which record settles it, and the declaration digest a review decision must name. `--steps`: the checklist with live counts. Read-only; it is never given a file. |
| `tests/test_video_eligibility.py` | Tests 17–21 (below); 16 → 21 tests. |

**The fix.** For annotation, training and evaluation, the project's gate (`data_readiness.validate_candidate`) requires the candidate to name:
- two annotators and an adjudicator;
- the approved annotation contract's version.

It checks each person against the permission ledger and the version against the contract approvals. The dashboard's rights check built the candidate from your candidate entry but copied only four fields (`session_id`, `near_duplicate_check`, `group`, `partition`), dropping those two. Reproduced on synthetic records: with every record present, the project's gate said PASS and the dashboard said REFUSED (`NEEDS_TWO_ANNOTATORS_AND_AN_ADJUDICATOR`, `CONTRACT_VERSION_MISMATCH`). So the evaluation dashboard could never have analysed a real video, whatever was recorded.

The rights check now copies those two fields too. This lowers no bar: naming a person grants nothing, and test 17 checks each refusal:
- one annotator;
- annotators without grants;
- an adjudicator without the permission;
- an adjudicator who is also an annotator;
- a wrong or missing contract version;
- an unapproved contract;
- no partition.

Product use needs no people, and its answer is unchanged.

**The guide was incomplete for evaluation.** It listed the same five product records on the evaluation dashboard. Evaluation also needs:
- different permission flags (`commercial_training_permitted`, `commercial_ml_training`, `temporal_annotation`);
- three people;
- an approved contract.

## 3. The gates, as read now

| Gate | Reads | Live value |
|---|---|---|
| Video rights (every video route) | `config/footage_rights_declaration.json`, `config/first_party_recording_consent.json`, `config/coach_video_candidates.json`, `config/stroke_permission_ledger.jsonl`, `config/footage_rights_review_ledger.jsonl`, contract approvals, rights registry, hash index | 0 declarations, 0 consent sessions, candidate file absent, 0 permission grants, 0 decisions. **0 videos cleared for any use.** |
| Rollout (production) | `outputs/contact_stroke/production_change_authorisations.json`, `outputs/contact_stroke/next_eval/evaluation_results.json` | No authorisation names a rollout feature. The two entries on file (10 Oct) name files, not features: the service edit `REVERTED_NOT_APPLIED`, the view wiring `APPLIED`. The evaluation results file is absent. Every feature BLOCK; state `LEGACY_ALL_OFF`. |
| Evaluation scope | the gates above, recomputed on every activation | Hitter, landing, outputs, overlay enabled for evaluation; court consensus BLOCKED |
| Contact evaluation readiness (court consensus) | the rights declarations, `config/reviewer_registry.json` scopes, the frozen dataset, `config/contact_evaluation_authorization.json` | NOT_READY: 2 of 8 met (plan, scoring) |
| Release / training | the regression record; the training gates | `INTEGRATED_DISABLED` / `TRAINING_BLOCKED` |

Your own answers on record (26 Sep, `footage_rights_declaration.json` → `human_responses`):
- written player consent: "no";
- commercial training and deployment: "Not sure", recorded as UNKNOWN.

Both keep every gate shut until new evidence exists.

**Never clearable**, whatever is recorded:
- the 2 BWF broadcasts (LICENSE_BLOCKED);
- the 53 research-dataset videos (BFMD, High Serve and the other research-only sources, for training, evaluation or product).

The realistic route is footage you record yourself, with every player's signed consent.

## 4. How to clear one video: the workflow, step by step

Only you, and the people who hold the evidence, may do these steps. I did none of them. Each record is hand-written by its owner or written by the governance tool after `--confirm`. The commands below are the project's own; `ID`, `REF`, `HEX` and the `<…>` values are placeholders, not values.

### 4.1 For new analyses on the coach dashboard (product use): five records

1. **Record a session with signed consent.**
   - Every identifiable player signs a consent form. A minor needs a parent or guardian, named in the record.
   - The form must cover commercial model deployment, plus commercial ML training and temporal annotation if the footage will also be evaluated.
   - Keep the forms where they can be produced on request.
2. **Hash the exact file you will upload**: `(Get-FileHash -Algorithm SHA256 "<file>").Hash.ToLower()`. A trimmed or re-encoded copy is a different video.
3. **Consent declaration.** Whoever ran the session and holds the forms adds one entry to `declarations` in `config/first_party_recording_consent.json`. The fields are those in that file's `required_fields`:
   ```json
   {"session_id": "<e.g. fp_2026_11_10_court_a>", "recording_owner": "<person or club>",
    "recording_location": "<venue, city, country>", "recording_date": "<YYYY-MM-DD>",
    "participants": [{"participant": "<name>", "consent_document_reference": "<form id>"}],
    "video_rights_owner": "<who holds copyright>", "commercial_ml_training": true,
    "commercial_model_deployment": true, "temporal_annotation": true,
    "third_party_processing": false, "participant_consent": true,
    "consent_document_reference": "<where the signed forms are held>",
    "restrictions": "<limits, withdrawal terms>", "declaration_status": "COMPLETE"}
   ```
4. **Rights declaration.** The person who obtained the footage adds one entry to `declarations` in `config/footage_rights_declaration.json`:
   ```json
   {"video_path": "<path on disk>", "video_sha256": "<HEX from step 2>",
    "declared_by": "<your name>", "declared_at": "<ISO-8601 time>",
    "rights_basis": "SELF_RECORDED_OWN_EQUIPMENT",
    "rights_evidence": "<e.g. recorded by me on my own camera on <date>>",
    "commercial_training_permitted": true, "deployment_permitted": true,
    "derived_clip_redistribution_permitted": false, "third_party_upload_permitted": false,
    "player_consent_obtained": true, "player_consent_evidence": "<form ids / session id>"}
   ```
   The `rights_basis` must be one of the file's `rights_basis_values`. "Downloaded from YouTube", "broadcast recording" and "publicly available" are refused by name.
5. **Candidate entry.** You create `config/coach_video_candidates.json`:
   ```json
   {"candidates": [{"content_sha256": "<HEX>", "session_id": "<session_id from step 3>",
     "near_duplicate_check": {"method": "<the check you actually made>", "result": "NONE_FOUND"}}]}
   ```
   The gate checks that a near-duplicate check is recorded, not how good it was. No project tool performs one, so write down the check you really made.
6. **Rights reviewer.** You, as PROJECT_OWNER, grant `DATASET_RIGHTS_REVIEW` to a registered, active reviewer, with a reference to where that authorisation is written down:
   `python -X utf8 scripts/stroke_annotation_governance.py grant --reviewer ID --permission DATASET_RIGHTS_REVIEW --authorised-by PROJECT_OWNER --reference REF --confirm`
   - Today the registry has one active reviewer: your own entry ("Jones William"). It is complete and active, so the grant is valid. Governance refuses only self-authorisation by the reviewer's id, and `PROJECT_OWNER` is a separate system identity.
   - The gate does not require the reviewer to be someone other than the declarant. A second person would make the review meaningful.
7. **Review decision.** The reviewer checks the evidence (the forms, the recording's provenance) and gets the declaration digest:
   - `python -X utf8 scripts/video_clearance.py --sha256 HEX` prints it as "current rights declaration (for --declaration-sha256)".
   - The reviewer then records: `python -X utf8 scripts/stroke_annotation_governance.py rights-decision --sha256 HEX --decision RIGHTS_CLEARED --reviewer ID --evidence REF --uses product --declaration-sha256 <digest> --confirm`.
   - Editing the declaration afterwards makes the decision STALE, and it stops counting.
8. **Check:** `python -X utf8 scripts/video_clearance.py --sha256 HEX --use product`.
   - Exit 0 means "the records clear it". The upload box opens by itself; no switch, no restart.
   - Upload exactly that file: the dashboard hashes it and refuses any other bytes.
9. **Then ask me to analyse it.** I will not run inference before you do.

### 4.2 For the evaluation dashboard (evaluation use): eight records and three or four people

As in 4.1, except:
- **Different permissions.** The rights declaration needs `commercial_training_permitted: true`. The consent needs `commercial_ml_training` and `temporal_annotation` true. The decision names `--uses evaluation`.
- **Annotators.** Two different registered reviewers. One is granted `STROKE_ANNOTATE_PASS_1` and the other `STROKE_ANNOTATE_PASS_2`, both by PROJECT_OWNER.
- **Adjudicator.** A third person, granted `STROKE_ADJUDICATE`.
- **Contract approval.** A registered reviewer with the role `APPROVING_AUTHORITY` who labels nothing is granted `STROKE_CONTRACT_APPROVE`, then runs `approve-contract`. Your entry's role is `BADMINTON_DOMAIN_REVIEWER`, so it cannot approve.
- **The candidate entry also names** `partition` (TRAIN, DEV or HELDOUT), `reviewers: {"annotators": [ID1, ID2], "adjudicator": ID3}` and `annotation_contract_version` (today `nine_class_annotation_contract/1`).
- **Registry.** New people are added to `config/reviewer_registry.json` by you, with `display_name`, `registered_at` and `status: ACTIVE`.

`python -X utf8 scripts/video_clearance.py --steps --use evaluation` prints this list with live counts.

## 5. Court consensus: why it stays BLOCKED, and the full workflow

Court consensus changes the court the contact detector uses (`court_policy` in `config/contact_production_flags.json`). That makes it a production switch, governed by the rollout gate. The evaluation scope never switches it. The layers' own per-shot consensus plan is already shown on the evaluation dashboard.

What its gate needs, in order:
1. **Footage for a held-out set**: rights declarations with player consent and an accepted basis (section 4).
2. **People**: two contact annotators and a distinct adjudicator, active in `config/reviewer_registry.json` with scopes `contact_annotation` / `contact_adjudication`. Today there is 1 active reviewer, with neither scope.
3. **A frozen annotation dataset**: `outputs/contact_stroke/next_eval/dataset/dataset.json` plus its `.sha256`.
   - Its units must appear nowhere in the data-usage registry.
   - Each source must sit in exactly one split.
   - It needs a frozen manifest, `config/contact_evaluation_manifest.json`. None exists.
4. **Your authorisation to consume the held-out set once**: `config/contact_evaluation_authorization.json`, with `approved_by`, `approved_at` and the dataset fingerprint. Absent; you write it.
5. **The independent run.** **New finding: it is not implemented.** `scripts/contact_evaluation_harness.py final` checks steps 1–4, then stops with "not implemented beyond the gate". No code yet writes the `evaluation_results.json` the rollout gate reads. It must be written, reviewed and frozen against the manifest format before the dataset is consumed. I did not build it this round: it cannot run on anything until steps 1–4 exist, and an evaluator that decides a production gate deserves its own reviewed round.
6. **Production authorisation**, separate from this brief: APPLIED entries naming `court_policy_shot_consensus` and its dependency `dashboard_route_flagged` in `outputs/contact_stroke/production_change_authorisations.json`.
7. **The switch itself**, changed through its own process. Changing the legacy court in `contact_stroke_service.court_frame_for` would also need the stroke fingerprint and the court-side validation freeze re-frozen (protected).

## 6. Evidence each feature still needs

| Feature | For real-footage evaluation | For production / coach-facing |
|---|---|---|
| Hitter attribution | One video cleared for `evaluation` (4.2). For a measured accuracy, independent hitter labels: the blind hitter-box page exists, and nobody is registered to label. | An APPLIED authorisation for `side_first_attribution`; a passing independent evaluation (`dataset_independent: true`); a human-review workflow for UNKNOWN hitters |
| Landing estimation | Same video clearance. For a measured error, landing ground truth: none exists, and there is no workflow yet. | Authorisation for `landing_estimate`; a passing independent evaluation |
| Dashboard outputs / overlay | Same video clearance | Authorisation for `dashboard_route_flagged`; the route changed in `config/contact_dashboard_integration.json` through its own process |
| Court consensus | Section 5, steps 1–5 | Section 5, steps 6–7 |
| New video analysis | 4.2 for one video | 4.1 for one video, then your explicit request to analyse it |

## 7. Dashboards (verified 2026-11-03)

- **Evaluation dashboard, 127.0.0.1:8538.** Restarted on the new code (it is the one I started, label `owner-review`; the label's record was reused, not rewritten).
  - Banner: the four features enabled for evaluation only; production `LEGACY_ALL_OFF`; court consensus BLOCKED with its reasons; "not evaluated on real footage".
  - Start an analysis: "no video is cleared for evaluation use", naming the annotators, adjudicator and contract.
  - The guide lists all 8 records, each "0 on record", with the evaluation commands.
  - Upload and path boxes disabled.
- **Coach dashboard, 127.0.0.1:8502** (running since 26 Oct, not restarted).
  - Product use blocked; upload and path boxes disabled.
  - No layer or evaluation output. The state is correct.
  - It still shows the old three-record warning and no guide, because a running Streamlit server keeps the code it loaded.
- **The same coach dashboard on today's code** (temporary server on 8539, stopped afterwards): the five-record product guide with the `video_clearance.py --use product` line, boxes disabled. 8502 will show this after a restart.

## 8. Tests

- `tests/test_video_eligibility.py`: 21 passed, 0 failed. New tests:
  - **17:** evaluation clears only with the people and contract on record, and with each refusal above.
  - **18:** the checklist follows the use; the flags match `_use_rights`; the people steps appear exactly when the gate asks for people; every command exists in the governance tool.
  - **19:** `record_check` reads no video, agrees with the upload box's count, and fails closed.
  - **20:** the command: every gate check has a record named; exit codes; the unclearable message; no file access in its source.
  - **21:** the evaluation dashboard's panel.
- **Mutation:** 25 of 25 hand-written mutants killed, through the harness's overlay runner, with git status unchanged. Harness artifact: test 14 fails under any overlay of the rights service, because the copy derives `CANDIDATES_PATH` from its own folder. Every service mutant was also killed by another test.
- **Affected and isolation suites, all passing:**
  - eligibility routes 20, footage rights gate 9 (93 checks), evaluation scope 20;
  - inference hardening 22, flagged dashboard 12, four-player court 25;
  - evidence panel 12, trajectory layers 16, contact/stroke increment 29;
  - phase 5C 411, BST 36, failure isolation 12, frame sync 7;
  - streamlit dashboard 110, unified coach dashboard 52, courtside_viz 21.
- **Two known failures, unchanged:**
  - coach dashboard 75 passed / 1 failed: test 16, the same known failure as every recent round;
  - four-player annotation 51 / 1: test 15, failing since 22 Oct on `src/stroke_doubles/court_side_validation.py`, a file this round did not touch.
- The full 90-minute regression was **not** re-run.

## 9. Rollback

`outputs/stroke_classification/rollback/feature_enablement_20261103/`:
- `before/` holds byte-exact copies;
- `before_sha256.txt`;
- `ROLLBACK.md` (hash table and the undo steps).

Nothing is staged or committed.
