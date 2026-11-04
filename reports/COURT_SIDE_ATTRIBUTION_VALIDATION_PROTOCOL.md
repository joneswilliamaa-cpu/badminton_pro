# Frozen validation protocol: court-side hitter attribution

**Version:** `court_side_attribution_validation/1` (2026-10-23). **Status:** protocol frozen, **evaluation NOT_EVALUATED**.

> **No validation has occurred.** No eligible footage or ground truth exists, so neither rule has been evaluated. The diagnostic result (candidate coverage 74 / 270 anchors against the original's 35 / 270) is **not** evidence of accuracy. The anchors are shuttle-path turns, not contacts, and they are never pooled with this evaluation.

This document defines how the original and candidate hitter-attribution rules will be compared once eligible data exists.

**What this round changed and did not change:**
- No production behaviour, routing, threshold, flag or governance record changed.
- No restricted footage was opened, no model loaded and nothing trained. No approval was created.
- `TRAINING_BLOCKED`, `INTEGRATED_DISABLED` and `LEGACY_ALL_OFF` are unchanged.

**Machine-readable artifacts** (`outputs/court_side_attribution/validation/`):

| file | what it is |
|---|---|
| `protocol.json` | the protocol (`FROZEN_PROTOCOL_NOT_RUN`) |
| `acceptance_criteria.json` | the acceptance criteria (`PROPOSED_NOT_APPROVED`, owner values null) |
| `freeze_manifest.json` + `.sha256` | the hashes of both rules, their dependencies, the evaluator, the protocol and the criteria |
| `status.json` | today's `NOT_EVALUATED` status with its blockers |

**Code:**
- `src/stroke_doubles/court_side_validation.py`: the enforcement and the evaluator;
- `scripts/court_side_validation.py`: `freeze`, `status`, `evaluate`;
- `tests/test_court_side_validation.py`.

## 1. The question

On the **same** adjudicated contacts, does the court-side candidate rule name the right hitter often enough? And does it add no more wrong-player assignments than the owner tolerates, compared with the original rule?

| | original rule | candidate rule |
|---|---|---|
| code | `src/contact_events/doubles_attribution.attribute` via `DoublesStrokePipeline.attribute_hitter` | `src/stroke_doubles/research_court_side_attribution.evaluate` (`court_side_attribution_candidate/1`) |
| behaviour | refuses whenever another player's box touches the hitter's | discounts that refusal only for measured opposite-half players on a validated court, with every safeguard of the experiment report |
| status | unchanged production rule (the attribution layer itself is disabled) | `DIAGNOSTIC_ONLY` |

## 2. Eligible data

All of the following are required. The evaluator enforces each one and otherwise reports `NOT_EVALUATED` with the reasons.

| requirement | how it is checked |
|---|---|
| rights-cleared doubles footage, cleared for **evaluation** on the exact bytes | a rights check against the footage rights-review log (`src/stroke_temporal/rights_review`): current decision `RIGHTS_CLEARED`, `evaluation` permitted, the session citing that decision. No check supplied means `RIGHTS_NOT_VERIFIED` |
| participant consent recorded | each session's `permissions.consent_ref` |
| held out, match-disjoint | partition `HELDOUT`; no prior use of the bytes in the data-usage registry (development, detector training, consumed final test) |
| development data excluded | the 21 rallies the candidate was designed on are registered `DEVELOPMENT`, and BFMD footage is licence-blocked, so they can never qualify |
| independent annotation | two blind passes by two different people plus a third, distinct adjudicator; the hashes of both pass files and the adjudicated file |
| no anchoring | every contact `origin: MANUAL`, labelled with **no AI or reference suggestion visible** (`ai_suggestions_shown: false`, `reference_suggestions_shown: false`); nothing derived from shuttle-path anchors (`ANCHORS_ARE_NOT_CONTACTS`) |
| frozen inputs | each session names its perception records by path **and sha256**; the records are verified before use, and no video is decoded |

**Ground-truth format:** `court_side_attribution_ground_truth/1`, labelled under the frozen protocol's sha256. Each session declares:
- a pseudonymous `match_group` and four player slots P1–P4;
- `video_context` (fps, width, height);
- its contacts.

Each contact holds:
- `frame`: the actual contact frame;
- `adjudication`: `CONFIRMED_AGREEMENT`, `RESOLVED` or `UNRESOLVED_DISAGREEMENT`;
- `hitter`, as `contact_hitter_label/1`: a `PERSON_BOX` drawn by the annotator with its `player_slot`, or `UNSURE` / `NOT_VISIBLE`;
- `conditions`.

No name-like field is allowed.

**Matching the truth to a track** happens at scoring time only, with `evaluation_manifest.hitter_track_from_box`:
- IoU ≥ 0.5 with exactly one track at the contact frame;
- no track, or two tracks, means the contact is excluded and counted.

## 3. Annotation guidance

This is for the people labelling, under the blind two-pass workflow. AI output, tracker ids and references stay hidden throughout.

**The contact frame.** Mark the first frame where racket and shuttle visibly meet. If the meeting is not visible, mark the frame where the shuttle's flight visibly changes, and add `CONTACT_FRAME_UNCERTAIN`.

**The hitter.** Draw a box around the **whole body** of the player who struck the shuttle, at the contact frame, and choose that player's slot (P1–P4, fixed for the whole match). Never pick from a list of tracker ids.

| situation | what to do |
|---|---|
| **overlapping players** (boxes or bodies cover each other in the image) | if the hitter is still clear, draw the box around the hitter only and add `PLAYERS_OVERLAP`. If you cannot tell which of the overlapping players struck, mark the hitter **UNSURE** and do not guess |
| **hidden wrist or racket** (body visible, striking arm hidden) | name the hitter only if the body motion and shuttle flight leave no doubt; add `HITTER_WRIST_HIDDEN`. Otherwise **UNSURE**. A hidden wrist is exactly the case where an automatic rule can name the wrong player, so certainty matters most here |
| **partner collision** (the two players of a team cross, touch or both swing) | name the player whose racket met the shuttle; add `PARTNER_COLLISION`. If both swung and you cannot tell, **UNSURE** |
| **suspected track switch** (players swap places through an occlusion, or one leaves and re-enters the frame) | the slot belongs to the **person**, not to a position: keep each person's slot by appearance across the switch, and add `TRACK_SWITCH_SUSPECTED`. If you cannot tell who is who after the switch, **UNSURE** |
| **net-line ambiguity** (a player at the net, or perspective making the side unclear) | name the hitter by who struck, never by which half they seem to stand on; add `NET_LINE_AMBIGUOUS` |
| **hitter off frame** | **NOT_VISIBLE**; add `HITTER_OFF_FRAME` |
| **unknown hitter** | **UNSURE** (visible but not identifiable) or **NOT_VISIBLE** (not in view), always with the reason. Never guess: a guessed hitter is a wrong label that a rule could be scored against |

**Adjudication.**
- The adjudicator resolves disagreements between the two passes on the contact frame (within the protocol tolerance) and on the hitter.
- Agreement is recorded as `CONFIRMED_AGREEMENT`, a reasoned decision as `RESOLVED`, and anything still disputed as `UNRESOLVED_DISAGREEMENT`.
- `UNRESOLVED_DISAGREEMENT` contacts are excluded and counted.
- The adjudicator also sees no model output.

**Tooling gap (blocker).**
- The four-player annotation app records a hitter **slot** (A–D), and a tracker id only while AI output is shown. It records no drawn box.
- `src/contact_events/annotation_workflow` defines the `contact_hitter_label/1` box label and its two-pass agreement, but no user interface draws it for doubles.
- A blind box-drawing step is needed before any data collection (section 9).

## 4. The freeze

Both rules and everything that decides their answers were hashed **before any eligible evaluation**:
- `freeze_manifest.json`, frozen 2026-10-23T21:48:56+05:30, Python 3.13.14;
- manifest sha256 `a1533a3a9cfb046527a23c86dbf98f7693d176e9b528a1682a8612aeb5cfe1e6`.

| group | file | sha256 (first 16) |
|---|---|---|
| original rule | `src/contact_events/doubles_attribution.py` | `cead2b09f195f43a` |
| | `src/contact_events/player_evidence.py` | `ba998c98c1b51b91` |
| | `src/contact_events/shuttle_trajectory.py` | `616f539b2e7ac749` |
| | `src/contact_events/court_policy.py` | `bb3e7f840f67d824` |
| | `src/contact_events/production_layers.py` | `8e4e009e4443d263` |
| | `src/contact_events/timeline.py` | `5b38c2ad7b30dcc2` |
| | `src/stroke/court_frame.py` | `832bc83b542142a7` |
| | `src/stroke_doubles/pipeline.py` | `fc980d3b25a962e3` |
| | `streamlit_app/services/contact_stroke_service.py` | `6aa2a68c0745b745` |
| candidate rule | `src/stroke_doubles/research_court_side_attribution.py` | `22ee5a98fe2c3546` |
| | `src/stroke_doubles/research_features.py` | `643585be2852aea4` |
| evaluator | `src/stroke_doubles/court_side_validation.py` | `100cb2825b1ad81b` |
| | `src/contact_events/evaluation_manifest.py` | `4c3fc67ac5648eac` |
| | `src/contact_events/eval_plan.py` | `0414476c11d3ddcb` |
| | `src/contact_events/data_usage.py` | `7974abaf9cfdc2f0` |

| item | identity |
|---|---|
| original rule configuration | `doubles_attribution_layer/1`, config fingerprint `131564345c329402` |
| candidate rule configuration | `court_side_attribution_candidate/1`, fingerprint `4ee979e06517b3d8` (side margin 0.05, court quality flags rejected, in-court margins 0.25 / 0.30) |
| `protocol.json` | `99f48ec3e7796e8a15777e43cd5ad835a0894654a20ecc5befabc29141bf0737` |
| `acceptance_criteria.json` | `055a9e897c2b61076d39bcdc79357fb2d548c3be9cf048eda9e045619a6ac1b2` |
| development evidence (`experiment.json`, the anchors seen while designing the candidate) | `250ff41bde0ba057e8d464b0821317b43d402c70b6b2b3a1f1375cbc9cbf001d` |

**Enforced rules:**
1. Any change to these files, either configuration, the protocol or the criteria refuses the evaluation (`FROZEN_FILE_CHANGED`, `RULE_CONFIG_CHANGED`, `PROTOCOL_CHANGED`, `ACCEPTANCE_CRITERIA_CHANGED`).
2. A configuration override is refused (`CONFIG_OVERRIDE_NOT_ALLOWED`); the evaluator takes no rule parameters.
3. A deliberate re-freeze (`scripts/court_side_validation.py freeze`) is allowed only **before** the final read. After a logged final read it is refused (`REFREEZE_REFUSED_AFTER_A_FINAL_READ`).
4. When the owner sets the acceptance values, the criteria file changes, so it must be re-frozen **before** the final read.

## 5. Procedure

1. **Before any label is read:** the owner sets and approves the acceptance values (section 7), and the protocol is re-frozen.
2. **Collect** eligible footage, perception records and blind two-pass adjudicated ground truth (sections 2 and 3). Freeze the ground truth: its hash, its records' hashes, and the protocol hash it was labelled under.
3. **Check** with `scripts/court_side_validation.py status --ground-truth <file>`. Every blocker must be clear.
4. **Run once:** `scripts/court_side_validation.py evaluate --ground-truth <file>`.
   - The gates are checked first; nothing about the sessions is read until they pass.
   - Both frozen rules then run at **every ground-truth contact frame** with no served side (attribution evidence only, as in the diagnostic).
   - The read is logged in `final_access_log.jsonl`, and the sessions are registered `CONSUMED_FINAL_TEST` in the data-usage registry.
   - A second read is refused (`FINAL_SET_ALREADY_READ`).
5. **No tuning on the final set.** Neither rule may change after the read. A changed rule is a new candidate and needs new held-out data.

## 6. What is reported

Both rules are reported on the same contacts. Every ratio carries its numerator and denominator.

| measure | definition |
|---|---|
| known-hitter contacts | adjudicated contacts with a drawn box matched to exactly one track (the denominator below) |
| coverage / abstention rate | assigned ÷ known; 1 − coverage |
| accuracy among assigned | correct ÷ assigned |
| wrong-player assignment rate | wrong ÷ known (also wrong ÷ assigned) |
| forced assignments on human-unknown | assignments where people marked `UNSURE` / `NOT_VISIBLE`, ÷ those contacts; unverifiable by definition |
| excluded truth, counted | `UNRESOLVED_DISAGREEMENT`; box matching no track; box matching two tracks |
| gained assignments | contacts only the candidate assigns: how many, how many right |
| lost / changed | assignments only the original makes, or made to different tracks (0 by construction; checked) |
| per match | every measure, per match |
| per player | every measure per (match, slot); counts only, since samples are small |
| subgroups | by the candidate's **own** category on each contact, computed from records before scoring: original attributed, other reasons, same-side overlap, **far-side overlap on a validated court**, side uncertain |
| by condition | by the annotators' recorded conditions (overlap, hidden wrist, partner collision, track switch, net line, off frame, uncertain frame) |
| paired differences | candidate − original coverage, and candidate − original wrong-player rate, on the same contacts |

**Intervals.**
- 95% percentile bootstrap resampling **whole matches** with replacement: 10,000 resamples, seed 20261023. Contacts within a match are not independent.
- Paired differences resample both rules on the same matches.
- Fewer than 2 matches gives `NOT_ESTIMABLE`; fewer than 10 is flagged `FEW_MATCHES`, because cluster bootstrap intervals under-cover with few clusters.
- Per-player results get no intervals.

## 7. Acceptance criteria (PROPOSED_NOT_APPROVED)

Every value marked *owner* is **null**, and only the project owner sets it, before any held-out result is seen, with an approval reference. Until then the decision is `INCOMPLETE`. This round created no approval.

| id | criterion | direction | bound used | value |
|---|---|---|---|---|
| C1 | candidate − original wrong-player rate | ≤ | upper | *owner* (non-inferiority margin) |
| C2 | accuracy of the candidate's gained assignments | ≥ | lower | *owner* |
| C3 | candidate accuracy among assigned, far-side-overlap subgroup | ≥ | lower | *owner* |
| C4 | candidate accuracy among assigned, overall | ≥ | lower | *owner* |
| C5 | candidate forced assignments on human-unknown contacts | ≤ | upper | *owner* |
| C6 | candidate − original coverage | > | lower | 0 (structural: no added coverage, no purpose) |
| D1 | independent matches | ≥ | — | *owner* |
| D2 | known-hitter contacts | ≥ | — | *owner* |
| D3 | far-side-subgroup contacts | ≥ | — | *owner* |
| D4 | largest single-match share of known contacts | ≤ | — | *owner* |
| D5 | distinct people per session | ≥ | — | 3 (structural: two passes plus an adjudicator) |

**Decision.** `PASS` only when every criterion holds on its declared bound. A metric that cannot be estimated **fails**; it never passes vacuously. A `PASS` would make the candidate eligible to be *proposed* for further work. It would not enable anything.

## 8. Tests and checks

All tests are synthetic: invented rallies and invented ground-truth documents in temporary folders. They prove the protocol is enforced and the evaluator computes what it declares. They prove nothing about either rule's accuracy.

| check | result |
|---|---|
| `tests/test_court_side_validation.py` (new) | **10 passed, 0 failed** |
| related modules (allow-lists updated) | `test_court_side_attribution` 10/10, `test_four_player_stroke_research` 18/18, `test_upstream_evidence_audit` 11/11, `test_doubles_stroke_classification` 35/35, `test_bst_stroke_classifier` 36/36, `test_four_player_stroke_adapter` 16/16, `test_four_player_event_adapter` 17/17, `test_four_player_training_readiness` 15/15 |
| mutation check (in memory; the evaluator's file on disk is never changed, so the freeze stays valid) | **35 of 35 killed**. The first pass left 1 survivor: a sign error in the paired bootstrap, invisible while the original rule made no wrong assignment. Identical-composition matches whose paired interval must collapse to the point value closed it |
| full regression `validation16_RUN_20261023T215040` | 70 of 70 modules, **3,110 passed, 4 failed**. The 4 are the same pre-existing baseline failures as the previous record; 0 new failures |
| record check | `VALID_PASS`; release gate on this record `INTEGRATED_DISABLED`; `CURRENT_RUN` moved from `courtside15_RUN_20261023T112427` |
| the shipped freeze after the regression | verifies (`verify_freeze() == []`); 0 final reads |

**What the tests cover:**

| test | proves |
|---|---|
| 1 | the freeze hashes every rule, dependency and evaluator file and both configurations. A changed protocol, criteria file, sidecar, recorded hash or rule configuration breaks it. Re-freezing after a final read is refused |
| 2 | the shipped freeze verifies; the criteria are `PROPOSED_NOT_APPROVED` with every owner value null; no final read or final report exists |
| 3 | the ground-truth checks refuse 21 kinds of ineligible input, among them anchors as contacts, AI-proposed origin, visible suggestions, unadjudicated items, a missing consent reference, two people instead of three, a non-held-out session and a name field |
| 4 | every gate refuses: no ground truth, no rights check, rights not cleared or failing, prior data use (exact and by content), a configuration override, a second read, a broken freeze (and then no records are read) |
| 5 | both frozen rules run on the same synthetic contacts. Coverage, abstention, accuracy, wrong-player rate, gained assignments, paired differences, far-side subgroup, per match, per player, conditions and excluded truth all equal hand-computed values. The decision is `INCOMPLETE`; the read is logged once and a second is refused |
| 6 | the metric arithmetic, match-cluster intervals, `FEW_MATCHES` and `NOT_ESTIMABLE`, and determinism |
| 7 | the decision is `INCOMPLETE` until approval. On a synthetic approved fixture, `PASS` and `FAIL` use the declared bounds (the upper bound for ≤), and an inestimable metric fails rather than passing |
| 8 | today's status is `NOT_EVALUATED` with the five live blockers; the command line refuses without ground truth and writes nothing |
| 9 | an audit hook shows no video, checkpoint, dataset, annotation or anchor file opened, and no write into the repository. No model or label module is imported. The production attribution file, flags and release states are unchanged |
| 10 | isolation: nothing outside the evaluator's own files references it; no training, network or model code; the rule functions take no tuning parameters |

## 9. Remaining blockers

`scripts/court_side_validation.py status` reports these five live blockers today (`status.json`). Each is computed from the repository, read-only:

1. **No eligible ground truth.** No adjudicated court-side ground-truth file exists.
2. **No rights-cleared footage for evaluation.** The footage rights-review ledger holds 0 `RIGHTS_CLEARED` decisions permitting evaluation; the ledger file does not exist. Every real video the project holds is rights-blocked.
3. **Not enough registered people.** `config/reviewer_registry.json` has 0 active reviewers with `contact_annotation` (2 needed) and 0 with `contact_adjudication` (1 needed, distinct).
4. **Acceptance criteria not approved.** `PROPOSED_NOT_APPROVED`; every owner value is null.
5. **No tool records a blind hitter box for doubles.**
   - The four-player annotation app stores a slot, plus a tracker id that it shows only with AI output on.
   - `annotation_workflow` checks box labels but has no user interface.
   - A blind box-drawing step must be built first.

**Further, not counted by the status check:**
- **The results will be wide.** The intervals are match-clustered, and a credible far-side-subgroup result needs many independent matches. The owner's minimums (D1–D4) set the dataset size.
- **The rules see no served side.** A second, end-to-end analysis (the rules on the served detector's matched contacts) would need the detector run on the eligible footage. It is out of scope here.
- **The net line is the unit-court midline,** and the court plan is validated geometrically only. Both are inside the frozen rules, so the evaluation measures their effect; it does not remove it.

## 10. Files and rollback

**New files:**

| file | lines | sha256 (first 12) |
|---|---|---|
| `src/stroke_doubles/court_side_validation.py` | 784 | `100cb2825b1a` (also in the freeze) |
| `scripts/court_side_validation.py` | 116 | `91516401f663` |
| `tests/test_court_side_validation.py` | 517 | `8d1865110fb3` |
| `outputs/court_side_attribution/validation/protocol.json` | — | `99f48ec3e779` |
| `outputs/court_side_attribution/validation/acceptance_criteria.json` | — | `055a9e897c2b` |
| `outputs/court_side_attribution/validation/freeze_manifest.json` (+ `.sha256`) | — | `a1533a3a9cfb` |
| `outputs/court_side_attribution/validation/status.json` | — | `078dde821951` |
| `reports/COURT_SIDE_ATTRIBUTION_VALIDATION_PROTOCOL.md` | — | in `SNAPSHOT.json` |

**Edited files.** Each edit is allow-list entries only; all five files are untracked by git, so the diff is kept in the rollback folder.

| file | change | before → after |
|---|---|---|
| `scripts/contact_stroke_tests.py` | the new test appended to `NEW` | `fcaec69320b4` → `927b203d0eb9` |
| `tests/test_doubles_stroke_classification.py` | allow-list (test 22) | `a6d3ad33941f` → `7927ccd3fe43` |
| `tests/test_bst_stroke_classifier.py` | allow-list (test 32) | `ce9ddf7acbad` → `fbfdd3fcea5d` |
| `tests/test_four_player_stroke_research.py` | allow-lists (test 15) | `2741a87ff4f0` → `06f1444c2b26` |
| `tests/test_court_side_attribution.py` | allow-list (test 10) | `9ff4ed7fde09` → `680edc9f7aa3` |

**Unchanged, verified byte-identical:**
- `src/contact_events/doubles_attribution.py` (`cead2b09f195`);
- `src/stroke_doubles/research_court_side_attribution.py` (`22ee5a98fe2c`).

**Standard procedures also wrote:**
- `production_verify.json` and `test_results.json`;
- the regression run folder, `INDEX.json` and `CURRENT_RUN`;
- the before/after baselines.

**Rollback** (`outputs/stroke_classification/rollback/validation_protocol_20261023/`):
1. Copy the five byte-exact backups in `before/` over their files. The diff is in `diff_edited_files.patch`, and the hashes are in `SNAPSHOT.json`.
2. Delete the new files, including the whole `outputs/court_side_attribution/validation/` folder.
3. Write `courtside15_RUN_20261023T112427` into `regression_history/CURRENT_RUN`.

No evaluation, approval, rights, consent or data-usage record was created, so none needs reverting.
