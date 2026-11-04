# Hybrid identity: real-user trial

**Status: BLOCKED. The trial is built, isolated and verified, but nobody has taken part.**

- 0 real participants have taken part.
- The owner has not confirmed that the footage may be shown.
- The consent text is a draft.

No real-user claim is made anywhere in this report.

Evidence classes used below:

- **[MEASURED]**: executed and observed, with a file to check.
- **[HUMAN-VALIDATED]**: checked by a person. Nothing in this report is.
- **[INFERRED]**: reasoned, not measured.
- **[BLOCKED]**: cannot be done without the person or approval named.

## 1. What exists

| part | file | status |
|---|---|---|
| Non-production instance | `config/hybrid_identity.trial.yaml` (sha256 `a0a3c5d4…`), selected per process by `HYBRID_IDENTITY_CONFIG` | [MEASURED] loads as `instance: trial`, store `outputs/hybrid_identity_trial/` |
| Instance guard | `src/identity/hybrid/config.py` (`validate`, `store_root`, `effective_rollout`) | [MEASURED] refusals in §4 |
| Trial module | `src/identity/hybrid/trial.py` (`hybrid_trial/1`) | [MEASURED] tests 66–72 |
| Frozen item set | `outputs/hybrid_identity_trial/trial_manifest.json`, sha256 `30d69af95d55a7fffbd37d50826450963bb7c1aab6adec6a2fd0cf4ab0c86637` (pinned in `.sha256`) | [MEASURED] |
| Item provenance (internal) | `outputs/hybrid_identity_trial/trial_item_provenance.json` | [MEASURED] every picture re-rendered byte-identical |
| Participant screen | `streamlit_app/dashboard/views/hybrid_trial.py`, at `?section=whoami` on a trial instance | [MEASURED] §5 |
| Operator CLI | `scripts/hybrid_trial.py` (add-participant, withdraw, verify, export, status) | [MEASURED] |
| Analysis | `scripts/hybrid_trial_analyze.py` | [MEASURED] runs; 0 real participants |
| Isolation / rollback check | `scripts/hybrid_trial_isolation_check.py` | [MEASURED] PASS (§4) |
| Consent text | `config/hybrid_identity_trial_consent_v1.md` (sha256 `1d7cf24f…`) | **DRAFT**, not approved |

## 2. Items

The item set was built by `scripts/hybrid_trial_build.py`. Its selection rule is in the script's docstring and was fixed before any participant existed.

There are 19 items: 12 crossing questions ("Did these two players swap places here?") and 7 continuity questions ("Is this the same player in all of these pictures?"). Every participant gets the same items in their own random order. The order and seed are recorded per session.

| item | kind | clip | target | why selected | model-made category |
|---|---|---|---|---|---|
| i01 | CROSSING | upload_85833c4c32 | X12-16@161-203 | known failure, case 1 | SWAP |
| i02 | CONTINUITY | upload_85833c4c32 | C:T12.0 | known failure, case 1 | SWAP |
| i03 | CONTINUITY | upload_85833c4c32 | J:T35.2 | known failure, case 2 (tracker jump) | SWAP |
| i04–i06 | CROSSING | upload_85833c4c32 | X12-16@324-345, X34-35@2807-2814, X34-35@2832-2837 | stratified | CONTINUE |
| i07 | CONTINUITY | upload_85833c4c32 | C:T35.0 | stratified | CONTINUE |
| i08–i10 | CROSSING | heldout_ashith_1000 | X12-13@32689-32818, @32884-32931, @34240-34360 | stratified | CONTINUE |
| i11, i12 | CONTINUITY | heldout_ashith_1000 | C:T13.5, C:T12.5 | stratified | CONTINUE |
| i13–i15 | CROSSING | heldout_compilation_560 | X3-4@16820-16857, X1-13@19005-19067, X1-13@19176-19215 | stratified | CONTINUE |
| i16 | CONTINUITY | heldout_compilation_560 | C:T4.0 | stratified | CONTINUE |
| i17 | CONTINUITY | upload_0e46ae10d1 | C:T1.0 | stratified | CONTINUE |
| i18 | CROSSING | video5_s0 | X2-3@381-394 | stratified (singles; opposite halves) | CONTINUE |
| i19 | CROSSING | upload_acde4ff912 | X3-5@273-287 | the end-of-clip crossing | UNKNOWN |

**Coverage limits [MEASURED]:**

- **Swaps:**
  - The only model-labelled swaps among askable events are the three known-failure items, all from one clip.
  - The build records the candidate pool per clip (`candidate_coverage_model_made`). Across all six clips it holds 1 swap crossing and 1 swap continuity unit.
- **Camera cuts:** no item lies within 1 s of a camera cut (`near_camera_cut` is false for all 19).
- **Occlusion and interruption:** these are represented only by crossings themselves (players overlapping), by the tracker-jump item i03, and by the clip-end crossing i19.

A broader trial needs footage with more swaps and cuts (see `HYBRID_IDENTITY_DOUBLES_CALIBRATION.md`).

**The categories are not truth.** The "model-made category" column comes from labels made by a model (`claude-opus-5-5`, see the `annotator` field of each file in `outputs/player_identity_benchmark/ground_truth/`). It is used only to choose items. Accuracy is computed only against independent human ground truth (§6).

**Rights [MEASURED from registries]:**

- **16 items:** NEEDS_HUMAN_RIGHTS_REVIEW (11 from source f274affa, 5 from ace52375; `config/stroke_video_rights_registry.json`). Corrected 2026-10-09: an earlier version of this report said 13.
- **3 items:** NO_RIGHTS_RECORD (one each from sources 8a92b8d4, a7fda09d and ea675eba). Corrected 2026-10-09: an earlier version said 4.
- `footage_rights_declaration.json` and `first_party_recording_consent.json` are both EMPTY.

This is why sessions refuse to start until `trial.footage_use_confirmed_by` is set.

**This is development footage.** Every trial clip was used to design the policy, so the trial measures usability, never a final test.

**One rebuild before any session [MEASURED]:**

- The first build (sha256 `d10c88d8…`) is kept in `superseded/`. No session ever used it.
- It was rebuilt to record the model-made category of the mandatory items and the candidate coverage.

## 3. What a participant sees and what is recorded

- **Sign-in:** a study code issued once by the operator. The participant id is pseudonymous (`tp_<hex>`). No name, email or device data is stored.
- **Consent:** the consent text is shown in full. "I agree" stores a consent record with the text's sha256; "I do not agree" stores a refusal and ends the visit.
  - A changed consent text invalidates earlier consent.
- **Instructions:** neutral. "I can't tell" is a useful answer.
- **Each item** shows:
  - the question and pictures (continuity: "Moment 1…n"; crossing: "Player 1/2 before/after" and a short boxed sequence);
  - the same explanation of each crossing choice the production card gives, minus its remark about the system;
  - an optional "How sure are you?" (1–3);
  - three plain answers.

  Nothing shown names a model outcome, a category, a score or a tracker id (tests 70 and 71).
- **Changing an answer:** any earlier answer can be changed. The change is a new CHANGE event and the original stays on record.
- **Stopping:** "Stop here" ends the session at any time (FINISH with `stopped_early`).
- **The record** is append-only SQLite with UPDATE and DELETE triggers. Each participant's events are hash-chained.
- **Timing:**
  - Response time is measured by the server, from the item's first SHOWN event to the ANSWER.
  - A Streamlit re-render is not a new showing. This was a bug in the first draft: every click re-ran `next_item` and reset the clock to about 0 ms. It was fixed and is pinned by test 67.
- **Session timeout:** a session idle for longer than `session_timeout_minutes` (60) is closed and counts as abandoned.
- **Picture integrity:** a picture whose sha256 changed is never shown. The item is recorded as EVIDENCE_CHANGED and skipped (test 68).
- **Test principals** (`--test`) can run before the footage confirmation, for screen checks only. They are excluded from every analysis.

## 4. Isolation and rollback, tested before anyone is invited [MEASURED]

**The selftest.** `python scripts/hybrid_trial_isolation_check.py selftest` writes `outputs/hybrid_identity_trial/isolation_check.json` and gave a PASS at 2026-10-09T14:16:22:

| check | result |
|---|---|
| I1 protected production identity files hashed | 338 files: identity configs, `outputs/identity_*`, `outputs/analysis/**`, `outputs/hybrid_identity/**`, `outputs/player_names.json` |
| I2 full session on the REAL trial config, store and items (TEST principal) | 19 of 19 items shown once each; 6 "I can't tell"; 1 change; finish; chains verify |
| I3 production files after the session | 0 changed; trial writes only `outputs/hybrid_identity_trial/{store,trial}/*.sqlite3` |
| I3 legacy identity output (3 stored analyses) | byte-identical before and after; determinism control passes |
| RB1 shipped config | `instance: production`, rollout `off`; the analysis hook returns None and writes nothing |
| RB2 trial process launching an analysis | hook returns None (fix: `shadow.after_identity` ignores trial instances) |
| RB3 production instance set to `hybrid` | runs as shadow: asking people is refused until READY |
| RB4 a trial pointed at the production store | refused by `store_dir`, by the `HYBRID_IDENTITY_ROOT` override (a hole found and closed in this work), and by `trial.enabled: false` |
| RB5 trial records after rollback | intact; no production file mentions them |

**Two failed selftest runs are kept.** They are `isolation_check.run1_timing_fields_FAIL.json` and `isolation_check.run2_decode_seconds_FAIL.json`.

- **Cause:** the comparator hashed the legacy output including wall-clock runtimes (`timing_seconds`, `appearance_run.*_seconds`).
- **What was found:** diffing two identical runs showed these were the only differing fields. They are now excluded by name, and nothing else is.
- **Guards added:** a determinism control (two runs before the session must already be equal) and a non-vacuity check (the compared output must contain a `track_map`).

**Since then:** the GT store (`artifacts/identity_ground_truth/**`) was added to the protected set, and the selftest was re-run in the regression stage (see `HYBRID_IDENTITY_REGRESSION_AND_PERFORMANCE.md`).

**A separate URL is not the isolation.** The boundary is the instance:

- its own store namespace;
- refusals at load, at store resolution and at service construction;
- no hook into analyses;
- the checks above.

## 5. Port 8502: restart and verification [MEASURED]

The project's coach dashboard was identified before anything was stopped:

- **Process tree:** `python run_coach_dashboard.py` (PID 29672, started 2026-10-06 05:20:37) → `streamlit.exe` (27772) → 25872 → worker 19668.
- **Command line:** `streamlit run streamlit_app/dashboard/app.py --server.port 8502`.
- **Who started it:** this project's own earlier background task.
- **Clients:** two idle browser connections (chrome 14692, msedge 14284), which lost their session state.

| step | observed |
|---|---|
| Stage A baseline | `outputs/hybrid_identity_trial/stageA_baseline.json` (git HEAD `bb4363a`, 484 dirty entries, config hashes, process table) |
| stop | the task that owned PID 29672 was stopped; all four PIDs gone; port free |
| start (trial) | `HYBRID_IDENTITY_CONFIG=config/hybrid_identity.trial.yaml python run_coach_dashboard.py` → PID 30940 → 26700 → 30752 → worker 24032; log `outputs/dashboard_8502_trial.log` |
| version | screen caption: `Player identity study (non-production) · build hybrid_trial/1 · items 30d69af9 · resolver hybrid_resolver/3 · code 06ec8ec8`; items and code matched the files on disk |
| UI walk-through (Playwright, TEST principal `tp_cde567c4215e`) | consent, instructions, Q1 CROSSING (i14) answered "I can't tell", Q2 CONTINUITY (i07) "Different players" with confidence "Fairly sure", i14 changed to "No - the same players (no swap)", then "Stop here" |
| recorded | events 121–127: SHOWN i14 → ANSWER NOT_SURE (29.4 s, one SHOWN despite re-renders) → SHOWN i07 → ANSWER NOT_THE_SAME_PLAYER conf 2 → SHOWN i08 → CHANGE i14 NO_SWAP `{"previous":"NOT_SURE"}` → FINISH `{"answered":2,"stopped_early":true}` |
| picture binding | the first picture on screen matched `items/i14/p1_before_18973.jpg`, i14 being the item the server logged as SHOWN (`verification/q1_crossing.png`) |
| production after the walk-through | `verification/compare_after_trial_ui_session.json`: 0 of 338 protected files changed |
| rollback (process level) | trial stopped; `run_coach_dashboard.py` started WITHOUT the variable; `?section=whoami` showed "Player identification help is off." with no study screen (`verification/rollback_whoami_off.png`); 0 protected files changed; trial chains still verify |
| restore | the rollback instance's verified tree (18720 → … → 24756, started 14:22:30) was ended with `taskkill /T`; 8502 restarted on the trial config at 14:23:39 (24228 → 15720 → 29440 → 19024 → 18680) and showed the study caption; `?section=overview` renders normally |

**Final restart (15:26).** The code changed after 14:23 (`readiness.py`, reported fields only), so 8502 was restarted once more on the trial config to make the running code match the files on disk.

- **Process tree:** `run_coach_dashboard.py` (32648) → 21204 → 27740 → 22696 → worker 32260; log `outputs/dashboard_8502_trial_final2.log`.
- **Caption:** `… items 30d69af9 · resolver hybrid_resolver/3 · code f22364dd`, equal to the fingerprint on disk.
- **Log:** one `ConnectionResetError [WinError 10054]` from asyncio's Windows proactor, raised when the automation browser dropped its old socket. It is not an application error.

**Commands the owner needs:**

- **Rollback:** stop the 8502 process tree, then run `python run_coach_dashboard.py` without `HYBRID_IDENTITY_CONFIG`.
- **Re-enable the trial:** start it again with the variable set.

## 6. Metrics: defined, computed, and none yet measured

`scripts/hybrid_trial_analyze.py` (rewritten 2026-10-09) analyses real participants only: consented, not test principals, not withdrawn.

- **Exclusions.** Test principals, withdrawn participants and refusals appear only as counts. Today it reports `test_principals: 6`, which shows they are excluded.
- **Reproducibility.** It is a pure function of the trial records. It records the sha256 of every input (records, manifest, ground truth, script, code) and a `result_sha256`; the bootstrap is seeded. Two runs gave the same `result_sha256`.

| metric group | what is computed |
|---|---|
| accuracy | only against human ground truth: decided-answer accuracy (final and first answer), coverage (decided ÷ scored), per question kind, a truth × answer confusion matrix, and a 95 % participant-bootstrap interval; UNDETERMINED truth excluded |
| response times | server-measured, first showing to first answer: median and IQR, per kind, per position in the session (fatigue) |
| question burden | items answered per session, session duration, completed, abandoned, stopped early and timed out, and where people stop |
| corrections | answers changed, change events, participants who changed; with ground truth, wrong→right, right→wrong and wrong→wrong |
| abstentions | the "I can't tell" share of first and final answers, per kind and per participant; abstain→decided and decided→abstain changes |
| unresolved cases | per item: NO_DATA, ABSTAINED, CONTESTED (no 2/3 majority) or AGREED; items whose truth is UNDETERMINED |
| agreement | Fleiss' kappa over final answers |

Test 74 pins the arithmetic on a hand-built synthetic export, including a test principal and a withdrawn participant who must change nothing.

**Accuracy** is computed only from `item_ground_truth.json`, which `scripts/hybrid_trial_item_truth.py` derives from FROZEN, adjudicated identity ground truth. Entries without an adjudication source, or carrying model-made labels, are refused (test 72).

| metric | value |
|---|---|
| real participants / sessions / answers | **0 / 0 / 0** [MEASURED] |
| accuracy | **BLOCKED**: no independent human ground truth for the trial items |
| everything else | not measured: no participant |

`trial_analysis_TEST_ONLY.json` runs the same pipeline over the test principals' scripted answers only. It shows the computations run. **Its numbers are not results.**

## 7. What has to happen, and who must do it [BLOCKED]

1. **Project owner:**
   - approve or edit the consent text;
   - remove its DRAFT paragraph, which changes its sha256 (version it as `-v2` if edited);
   - set `trial.consent_version` to match.
2. **Project owner:** confirm the footage may be shown, covering both the footage rights and the depicted players' consent, by setting `trial.footage_use_confirmed_by`. Today every source is NEEDS_HUMAN_RIGHTS_REVIEW or has no rights record.
3. **Operator:**
   - recruit participants and issue codes with `scripts/hybrid_trial.py add-participant --operator "<name>"`;
   - participants must not be the identity GT annotators for the same clips.
4. After sessions:
   - run `scripts/hybrid_trial.py verify` and `scripts/hybrid_trial_analyze.py`;
   - the owner signs off;
   - then record `outputs/hybrid_identity/real_user_trials.json` (real participants, analysis sha256, signed_off_by). Gate R07 reads this file.
5. **Accuracy needs the human ground truth** in `HYBRID_IDENTITY_HUMAN_GROUND_TRUTH.md`.
