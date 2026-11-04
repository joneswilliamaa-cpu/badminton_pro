# Production readiness of the six requested features (2026-11-03)

Written for the project owner. It answers the brief "Prepare the badminton AI project for production use".

## 1. Result

**No feature was enabled in production.** None has its requirements satisfied, and no production authorisation exists for any of them. The production state is unchanged:
- rollout `LEGACY_ALL_OFF` (10 features, none on);
- release `INTEGRATED_DISABLED`;
- training `TRAINING_BLOCKED`.

Every production switch file is byte-identical to before.

| Feature | Production status | Blocked by (live) |
|---|---|---|
| Hitter attribution (`side_first_attribution`) | **BLOCKED** | no owner authorisation; no passing independent evaluation; no human-review workflow for UNKNOWN hitters; also no acceptance criteria, evaluator or ground truth exist for it |
| Landing estimation (`landing_estimate`) | **BLOCKED** | no owner authorisation; no passing independent evaluation; also no acceptance criteria, evaluator, or landing ground-truth workflow exist |
| Coach dashboard outputs (evidence panel, `dashboard_route_flagged`) | **BLOCKED** | no owner authorisation for the flagged route; it shows something only when a layer above is on, and those are blocked |
| Coach overlay (same route) | **BLOCKED** | as above; it draws the hitter layer, which is blocked |
| Court consensus (`court_policy_shot_consensus`) | **BLOCKED** | no owner authorisation; no passing independent evaluation; depends on the flagged route; the held-out evaluation run is not implemented |
| New video analysis | **BLOCKED** | 0 videos cleared for product use (no rights, consent, candidate, reviewer or decision record) |

Evaluation-only status is unchanged: hitter attribution, landing, outputs and overlay are ENABLED_FOR_EVALUATION, in the evaluation scope on 8538, and have run only on generated clips.

## 2. The gates every production feature must pass

| Gate | Where | What it requires | Live |
|---|---|---|---|
| Rollout | `src/contact_events/rollout.py` | per feature: an APPLIED entry `{"feature": "<name>", "status": "APPLIED"}` in `outputs/contact_stroke/production_change_authorisations.json`; a passing arm in `outputs/contact_stroke/next_eval/evaluation_results.json` with `dataset_independent: true`; its dependencies on | No feature authorised. The two entries on file (10 Oct) name files, not features. The results file is absent. |
| Release | `src/contact_events/release_gates.py` | the owner's approval of the acceptance bar; a rights-cleared, frozen independent dataset; a passing independent evaluation covering singles and doubles; no unresolved CRITICAL defect; a passing regression; runtime isolation; the owner's activation approval | `INTEGRATED_DISABLED`. Five gates fail or have not run; see 2.1. |
| Video rights | `streamlit_app/services/video_eligibility_service.py` → `data_readiness.validate_candidate` | per video and use: rights declaration, consent declaration, candidate entry, a DATASET_RIGHTS_REVIEW holder, a RIGHTS_CLEARED decision naming the use | 0 of every record; 0 videos cleared for product or evaluation |
| Contact evaluation readiness | `scripts/contact_evaluation_readiness.py` | footage; two contact annotators and an adjudicator; a frozen dataset; exclusion; separation; scoring; the owner's authorisation to consume the held-out set | 2 of 8 met (plan, scoring) |

### 2.1 Release gates, live

| Gate | Status |
|---|---|
| acceptance_criteria_authorised | FAIL: `config/contact_acceptance_criteria_authorisation.json` absent |
| rights_cleared_independent_dataset | FAIL: no frozen manifest; footage, people, dataset unmet |
| independent_evaluation_passed | NOT_RUN |
| singles_and_doubles_documented | NOT_RUN |
| no_unresolved_critical_defects | **FAIL: D1, D2, D4** (section 4) |
| regression_tests | PASS (record of section 7) |
| no_prediction_only_contacts, safe_unknown_abstention_path, rollback_tested | PASS |
| configuration_and_cache_isolation | PASS (runtime verification of 2026-10-11; not re-run, section 6) |
| human_approval_before_activation | FAIL: `config/contact_activation_approval.json` absent |

## 3. Per feature: evaluation, acceptance criteria, authorisation, switch

| Feature | Real-video evaluation required | Acceptance criteria | Owner authorisation records | Production switch |
|---|---|---|---|---|
| Court consensus | The frozen contact plan (`contact_evaluation_plan.v1`), arm B (`B_court`) against the served detector, on a sealed FINAL_TEST of rights-cleared footage. The footage is labelled under the contact protocol by two annotators plus an adjudicator, singles and doubles. | **Exist, PROPOSED, not approved:** precision ≥ 0.80 and recall ≥ 0.70 at the lower 95% bound, ≤ 2 false contacts/min, missed ≤ 0.30, median timing error ≤ 2 frames (p90 ≤ 5) | `contact_acceptance_criteria_authorisation.json`; `contact_evaluation_authorization.json` (consume the held-out set once, naming the dataset fingerprint); APPLIED `court_policy_shot_consensus` and `dashboard_route_flagged`; `contact_activation_approval.json` | `court_policy: shot_consensus` in `config/contact_production_flags.json` |
| Hitter attribution | Blind hitter labels (PERSON_BOX per contact, `contact_hitter_label/1`) on cleared footage. The blind hitter-box page exists, but nobody is registered to label. | **None exist for `side_first_attribution`.** The court-side validation protocol of 23 Oct covers a different rule (`src/stroke_doubles`), with its owner values still null. | APPLIED `side_first_attribution`, plus a human-review workflow for UNKNOWN hitters | `side_first_attribution: true` in `config/contact_trajectory_layers.json` (absent today) |
| Landing estimation | Landing ground truth on cleared footage; **no workflow exists to collect it** | **None exist** | APPLIED `landing_estimate` | `landing_estimate: true` in the same file |
| Dashboard outputs and overlay | The route itself needs no evaluation, but it shows only the layers above. Open defect D6: the evaluated arm is not what the dashboard would display. | n/a (route); the layers' criteria above | APPLIED `dashboard_route_flagged` | `route: flagged_analysis` in `config/contact_dashboard_integration.json` |
| New video analysis | none (the existing coach pipeline) | n/a | per video: the five rights records (`reports/VIDEO_CLEARANCE_OWNER_PACK_20261103.md`) | none; the upload box opens by itself for a cleared video |

**Gaps in the evaluation chain itself.** These are code and protocol, not data:
1. **`scripts/contact_evaluation_harness.py final` is not implemented.** It checks its prerequisites, then stops ("not implemented beyond the gate"). Nothing writes `evaluation_results.json`, the file both production gates read.
2. **Arm names differ.** The harness's arms are A–G (court consensus is `B_court`), but the rollout gate looks for `court_policy_shot_consensus`, `side_first_attribution` and `landing_estimate`. Whatever writes the results must map them, and that mapping should be fixed before the held-out read.
3. **No evaluator, protocol or criteria exist** for hitter attribution or landing.
4. **No human-review workflow for UNKNOWN hitters exists.** The rollout gate reads it only as a flag (`human_review_workflow: true`) inside the evaluation results file.
5. **The legacy court cannot be replaced in code** without re-freezing two pins on `streamlit_app/services/contact_stroke_service.py`: the stroke fingerprint and the court-side validation freeze. The route is the production flag instead.

## 4. What the evidence says about accuracy

The release gate lists three unresolved CRITICAL defects in `outputs/contact_stroke/production_readiness/known_defects.json`. They describe the path coaches use today:
- **D1:** the legacy path uses the first valid-flagged court homography without validation. It is flipped or degenerate on 23.7% of held-out singles windows, and can bind the wrong player. The fix is court consensus (off).
- **D2:** the legacy path reports timestamps as frame/fps, which drift by up to 0.70 s on variable-frame-rate files. The fix exists on the flagged path (off).
- **D4:** **false contacts.** On development data every arm emits 4.7–11.6 false contacts per scored minute against the proposed maximum of 2. The record says the fix needs new rights-cleared training data.

| Development diagnostic (395 research units; not an evaluation) | Precision | Recall | False contacts/min |
|---|---|---|---|
| A, legacy (what coaches see) | 0.76 | 0.59 | 11.5 |
| B, court consensus | 0.88 | 0.87 | 7.7 |
| G, full | 0.91 | 0.81 | 4.8 |

Court consensus is a large gain over legacy, but no arm meets the false-contact bar. The labels are research-only BFMD hits from one annotator, so these numbers can satisfy no gate. Expect the first independent evaluation to fail that criterion unless the detector improves, and hitter attribution and landing sit on top of those contacts.

## 5. Owner actions, in order

Each needs a person and real evidence; none can be done by the coding agent.

1. **Footage.** Record a session yourself and collect a signed consent form from every identifiable player, on `docs/FIRST_PARTY_BADMINTON_VIDEO_CONSENT_TEMPLATE.md`. For coach analysis they initial item (i); for evaluation and training also (f), (g) and (h). Then follow `reports/VIDEO_CLEARANCE_OWNER_PACK_20261103.md`. That alone opens **new video analysis** on the existing coach pipeline.
2. **People.**
   - Register two contact annotators and a distinct adjudicator in `config/reviewer_registry.json`, with scopes `contact_annotation` and `contact_adjudication`.
   - Grant the stroke labelling permissions with the governance tool, if evaluation use is wanted.
   - Today you are the only registered reviewer.
3. **The acceptance bars.**
   - Approve, or replace, the contact bar in plan v1: write `config/contact_acceptance_criteria_authorisation.json` with `approved_by`.
   - Decide the bars for hitter attribution and landing. They do not exist yet, and must be fixed before any labels are read.
4. **Ground truth.**
   - Contact labels under the contact protocol.
   - Blind hitter boxes on the existing page.
   - A landing ground-truth method, which needs designing.
   - Freeze the dataset and manifest (`config/contact_evaluation_manifest.json`).
5. **Engineering, once 1–4 exist:**
   - implement the held-out run;
   - implement the hitter and landing evaluators, and the arm-name mapping;
   - implement the unknown-hitter review workflow and the display switch for D6.

   Freeze them before the held-out read.
6. **Authorise and run.**
   - Write `config/contact_evaluation_authorization.json`, naming the dataset fingerprint; the held-out set is read once.
   - If an arm passes, record an APPLIED owner authorisation per feature, then `config/contact_activation_approval.json`.
   - Then change one switch at a time, each with its rollback drill.
7. **Restart 8502 cleanly.** Defect D5 records that 8502 has run the hybrid identity TRIAL configuration. It also still holds code from 26 Oct. Production use should start from an owner-approved restart without `HYBRID_IDENTITY_CONFIG`.

## 6. What was completed this round, and what was not

**Completed:** validation only. No prerequisite that could change a gate's answer was within reach, because every one needs a record, a person or footage.
- the full guarded regression on today's code (section 7);
- a fresh check of the coach dashboard's production state (section 7);
- this report.

**Deliberately not built now:**
- **The held-out evaluation run and the hitter/landing evaluators.** There is nothing to run them on, the arm mapping and the hitter and landing bars are owner decisions not yet made, and the development numbers predict a failed false-contact criterion. An evaluator that decides a production gate should be built, reviewed and frozen in its own round, once the dataset format is fixed by real annotations.
- **Enabling the flagged route alone.** The rollout gate would allow it with only your recorded authorisation. But it shows nothing new while every layer is off, so it would be a production change with no feature, against "do not enable flags indiscriminately". I did not ask you for that authorisation.
- **Re-running `scripts/runtime_verification.py`.** Its fixture is the stored analysis of an uncleared WhatsApp clip, and its probes switch experimental flags on for it. It would also rewrite a release-gate record. The dashboard was checked on a temporary server instead.

## 7. Tests and verification

- **Full guarded regression `prodprep_RUN_20261103T193915`** (now the current record):
  - VALID_PASS, 86/86 modules, 3,525 passed, 4 failed (the same four known failures), 0 new;
  - 0 restricted-video attempts in 130 guarded processes.
  - The later fixes of `reports/ANALYSIS_WORKFLOW_ROOT_CAUSE_20261103.md` were made while it ran; see that report.
- **Coach dashboard on today's code** (temporary server, stopped afterwards):
  - production use blocked, both input boxes disabled, no evaluation banner;
  - legacy route, layer switch absent;
  - rollout `LEGACY_ALL_OFF`, release `INTEGRATED_DISABLED`.
- **Outside the runner:** the two known failures only (coach dashboard 16, annotation app 15).

## 8. Risks

- **Production today is the legacy path,** with the critical defects D1, D2 and D4 above. It is "off" for the new features, not validated.
- **The first independent evaluation is likely to fail** the false-contact bar (section 4). Plan for detector improvement, which needs rights-cleared training data.
- **8502** runs code from 26 Oct and, per D5, possibly the hybrid trial configuration. Do not use it as the production reference until it has been restarted cleanly.
- **The live players' names store can be wiped by a test.** `src/tests/test_coach_dashboard_unified.py` test 48 clears every name of one real stored analysis in `outputs/player_names.json`, before and after it runs.
  - The store was `{}` on 9 Oct and is `{}` now, so nothing appears lost.
  - Names you assign to that analysis would be erased by the next run of that suite.
  - The test was not changed (an unrelated test).
- **Regression suites read stored analysis records** of the uploaded clips, as every earlier run did. No video file is opened: the regression guard refuses and logs any attempt.
