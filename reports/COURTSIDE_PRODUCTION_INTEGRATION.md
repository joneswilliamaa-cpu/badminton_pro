# COURTSIDE integration: readiness report

**Date:** 2026-11-02. **For:** the project owner, to decide what happens next.

## 1. Decision

**Not ready to activate.** Production stays off (`LEGACY_ALL_OFF`, `INTEGRATED_DISABLED`, `TRAINING_BLOCKED`).

| acceptance criterion | status |
|---|---|
| Hitter attribution works on stable single-camera doubles footage | **Not shown.** It passes on generated rallies only |
| Landing estimation is validated | **Not validated.** Generated rallies only, with a known weakness (section 5) |
| Stroke classification integrated, if the model supports it | **Not integrated: COURTSIDE has no usable model** (section 3). Training was not started |
| Taxonomy mapping explicit and validated | **Explicit, proposed.** Not validated against labelled footage (section 4) |
| Dashboard shows the outputs and their uncertainty | **Done, off by default.** The overlay viewer stays separate (section 7) |
| Rights checks before video processing | **Done for the new features.** The dashboard's existing upload path is still ungated (section 7) |
| Existing behaviour preserved when disabled | **Done and tested** |
| Tests and guarded regression without new failures | **Met.** `VALID_PASS`, 80 of 80 modules, 0 new failures, the same 4 known failures (section 10) |
| No restricted video accessed | **Met.** 0 attempts in the regression. Outside it, the guard refused the 2 known attempts before access (section 10) |
| No unapproved training | **Met** |
| Production disabled until separately approved | **Met** |

**The two criteria that are not met need footage and people, not code.** Your authorisation to use project footage and BFMD was conditional on the licence terms and the access mechanisms. I checked both, and they do not permit it (section 6). I did not create records to change that.

## 2. What COURTSIDE provides

Inspected: `jayclim/BadmintonAI` at commit `5c356f05` (2026-09-25, still the latest), from the upstream repository and a local clone. Its clips were deleted unopened in an earlier round.

| component | what it is | used here? |
|---|---|---|
| Doubles hitter method (`doubles/strokes.py`) | the side from the shuttle's image-y extremum, then the nearest partner | **The idea only.** The project's layer adds detector agreement, a validated court, a wrist-reach margin and overlap checks, and refuses instead of guessing |
| Landing method (`hits.find_landing`) | lowest image point of the continuous track | **The continuity limits only.** The lowest point is wrong for flights into the far court |
| Visualization | skeleton, trail, contact marker, mini-court | **Reused** in `courtside_viz/` (MIT notice kept) |
| Stroke classifier | see section 3 | **No** |
| YOLO11-Pose, ByteTrack | AGPL-3.0, and duplicates of project components | **No** |
| Weights | none in the repository | **None reused** |

**Licences, layer by layer:**
- **COURTSIDE code:** MIT.
- **YOLO11-Pose:** AGPL-3.0, including network use.
- **BST and TrackNetV3 code:** MIT, per their upstream repositories or COURTSIDE's notes.
- **BST weights:** three Google Drive folders, with no checksum and no terms stated for them. MIT is stated for the repository only.
- **ShuttleSet annotations:** MIT, per COURTSIDE's notes.
- **The BWF broadcast video those annotations describe:** copyrighted. An annotation licence gives no rights in the footage.

## 3. The stroke classifier needs training

**A trained model is not available, so nothing was integrated and nothing else was substituted.**

**What exists:**

| path | architecture | where its model comes from |
|---|---|---|
| Singles (`pipeline.classify`) | stacked `HistGradientBoostingClassifier`: BST-0 probabilities + geometry + contact height (27 features) | **fitted at run time** on every other ShuttleSet-labelled match. Nothing is saved |
| BST-0 | transformer; 31-frame window resampled to 30, two players, 17 COCO keypoints + 19 bones, shuttle | a file under `third_party/`, gitignored. Not in the repository, and no link in the files read |
| Doubles (`doubles/strokes.classify`) | the same boosted trees, geometry only (14 features) | **fitted at run time on one singles match** (`india_open_2022_final`) |

**Is it doubles-capable? No.** COURTSIDE's own words: *"transferred, NOT validated on doubles. Don't read it as truth."* Also, in its docs: ShuttleSet is singles-only, and there is no public doubles stroke dataset. BST-0's input has two player slots, and `bst_eval` puts `near2` and `far2` in the near slot. Its published accuracy is singles only.

**Can it consume our outputs?** The geometry features could be derived from our records (positions, timing, contact height). The stacker's fitted model cannot exist without training, and BST-0 was built on another pose model (MMPose in its paper, YOLO in COURTSIDE), so ours would be a domain change that nobody has measured.

**If you want it trained, this is what it takes:**

| need | status |
|---|---|
| **Training run** | fit the boosted trees (minutes). For the stack, also BST-0 inference over each training match |
| **Features** | our perception run over the training videos |
| **Video** | the 4 BWF broadcasts ShuttleSet annotates. The project's gate refuses that source for training (`RESEARCH_ONLY_SOURCE_NOT_PERMITTED_FOR`), and local broadcast copies are recorded as licence-blocked |
| **Labels** | ShuttleSet's singles labels are usable as text. **No licensed doubles stroke labels with video exist here.** S² has hitter and stroke but no video or licence; BFMD doubles has timing only |
| **Licence decisions** | the BST weights' terms (or skip BST and accept geometry only); the footage |
| **Evaluation** | a separately annotated doubles set from different matches (section 6), with no video in both training and evaluation |

**My recommendation:** do not train this on singles broadcasts. A singles-trained geometry model is what its own author calls a guess on doubles. Collecting and annotating your own doubles footage comes first; it is needed for evaluation anyway, and it could then train a classifier that fits your footage.

## 4. Taxonomy mapping

**Status: proposed, not approved, not wired.** Source of truth: `config/courtside_taxonomy_mapping.proposed.json`. Each row was compared on the raw ShuttleSet labels behind the class, not its English name. The tests check its structure only: no row has been validated on labelled footage. The seven targets are also still your unapproved draft.

| source class | built from | target | match | rationale |
|---|---|---|---|---|
| smash | 殺球, 點扣 | Smash | exact | both are smashes |
| clear | 長球 | Clear | exact | one label |
| drop | 切球, 過度切球 | Drop | approximate | includes transitional slices |
| drive | 平球, 後場抽平球 | Drive | approximate | excludes 小平球 and defensive drives |
| net shot | 網前球, 放小球, 勾球 | Net shot | approximate | includes cross-court; blocks are elsewhere |
| lob | 挑球 | Lift | approximate | the raw label is a lift; defensive lifts are elsewhere |
| short service | 發短球 | Serve | exact | serve types not split |
| long service | 發長球 | Serve | exact | serve types not split |
| push/rush | 推球, 撲球 | **Unknown** | unsupported | a push and a net kill merged; neither has a target, and your record leaves it unresolved |
| defensive shot | 接殺防守, 擋小球, 防守回挑, 防守回抽 | **Unknown** | unsupported | a block, a lift and a drive merged, so no single target is true |

**Classes you asked about:**
- **Block, Push, Net kill:** BST has separate classes for them. All map to Unknown: no draft label exists, and calling a net kill a smash would be mapping by resemblance.
- **Press:** no COURTSIDE or BST class has this name.
- **Serves:** high, low and flick are not forced apart. COURTSIDE has short and long only.
- **Original output:** the mapping keeps the source class alongside the target (`preserve_source_output`).

## 5. What changed, and how it behaves

### Hitter attribution
The existing layer already met most of Phase 2. Every listed test case already had a test except the two below.

| change | why |
|---|---|
| An attributed track is named through the project's identity resolution, when one exists; otherwise it stays "Track N" | Phase 2 asks for stable IDs. The name-bearing `stable_player_id` is deliberately not copied |
| New test: a plausible but displaced court never names a wrong track | "Validated" is not "right". It held across 6 displacements, singles and doubles |
| New test: the record is identical with or without a stroke label | hitter and stroke stay separate |

**Known limit:** every serve whose shuttle is not seen before the contact is UNKNOWN. A serve's first movement cannot give the side, because a high serve from the far side also rises first, so a direction rule would be a guess.

### Landing estimation (`shuttle_landing_estimate/3`)

| change | why |
|---|---|
| **Uncertainty now includes how much the shot's court moves** | it covered detection only, so a noisy court could still produce a confident IN. The record also states what the figure excludes |
| **Detector jitter can no longer pass as a bounce** | found by this round's evaluation: a landing 3.7 m off under 6 px noise. On a slow descent at 6 px, false bounces fell from 35 in 200 tracks to 1 in 200; at 10 px, from 137 to 6 |

### Results on generated rallies

**These are not accuracy figures.** Contacts are given, the rallies are drawn by the same project, and a noise-free landing is close to circular. They show how the rules behave. 40 seeds, 16 scenarios, singles and doubles: `outputs/trajectory_layers/evaluation_synthetic.json`.

**Hitter: 2,211 of 4,448 contacts attributed, 0 wrong, 2,237 abstained.** The scenarios remove evidence on purpose, so the abstention rate is high by design. On clean doubles rallies, 91 of 136 were attributed.

| landing scenario | estimated | median error | wrong line calls |
|---|---|---|---|
| clean, doubles | 40 / 40 | 0.003 m | 0 |
| 1 px noise, doubles | 40 / 40 | 0.018 m | 0 |
| 3 px noise, doubles | 26 / 40 | 0.039 m | 0 |
| 6 px noise, doubles | 3 / 40 | 0.159 m | 0 |
| rotated or mirrored court | 0 / 40 | none: refused | 0 |
| occluded, out of frame, camera cut | 0 | none: refused | 0 |
| **plausible but displaced court, doubles** | **36 / 40** | **1.54 m** | **2** |
| **plausible but displaced court, singles** | **30 / 40** | **1.75 m** | **2** |

**The weakness to weigh:** a court that passes every check but sits in the wrong place gives confident wrong landings. All 4 wrong line calls came from this case, with errors of 1.3 to 5.1 m, and the stated uncertainty does not cover it. The record says so (`uncertainty_excludes`) and the panel says so. How common this is on real footage is unknown, and only real evaluation can tell. Hitter attribution held up in the same scenario: 0 wrong.

**Also:** at 6 px noise, 1 of the 3 singles estimates was still 2.5 m off.

## 6. Evaluation on real doubles footage: not run

**Nothing in Phase 6 was measured.** No hitter accuracy, per-class stroke figures, confusion matrix, landing error or line-call accuracy exists for real footage, and none is claimed. COURTSIDE's published numbers are for singles broadcasts and are not evidence here.

**Why your authorisation does not unlock it:**

| source | what the check found |
|---|---|
| **BFMD** | Live on 2026-11-02: *"provided solely for non-commercial academic research and must not be redistributed"*; *"All video content belongs to BWF TV."* No licence file. It is also broadcast footage, and its doubles labels are generic hit events, so it has no per-player stroke labels. **It cannot serve as this evaluation even with permission** |
| **Project footage** | The gate reads records, and they are empty: **0 rights declarations, 0 consent declarations**, no rights review ledger. The registry has 5 videos: 2 licence-blocked, 3 needing human review, 0 cleared |
| **People** | 1 reviewer registered; the gate needs 2 annotators and an adjudicator, each granted. The annotation contract is not approved |

An authorisation in a brief is not a record the gate can read, and the brief itself forbids creating those records, so I did not. A test now pins that the live records clear nothing.

**What it takes (yours to do):**
1. Stable single-camera doubles footage you own or have written rights to, with everyone filmed consenting.
2. For each video: a rights declaration, a consent declaration and a review decision naming `evaluation` and `product`.
3. Reviewers granted, and the annotation contract approved.
4. A separately annotated set: contact time, hitter, stroke class, and landing where visible. The scoring code is ready and tested (`src/eval/trajectory_scoring.py`); it computes every figure Phase 6 lists.
5. **One code gap:** the annotation app's gate never copies `partition` from the owner's list, so `evaluation` is always blocked there (`NO_PARTITION_ASSIGNED`). Changing that gate is your decision.

## 7. Dashboard

**A panel, "Hitter and landing evidence", now sits under the Contact & Stroke page.** It shows hitter and strength, stroke and confidence, landing and ±, line call, each abstention reason, and court validation. Failed and refused layers are printed. A failed layer or rights check is never cached.

**On the default route it reads nothing and adds nothing.** The panel is a separate view (`views/trajectory_evidence.py`), so the protected page is unchanged. No allow-list was extended and no test was loosened.

**The rights check (`services/video_eligibility_service.py`) runs first.**
- It calls the project's own gate, for `product` use.
- It decides from the records alone: the file name's digest, then the records.
- Only if they clear the video are the bytes hashed, and they must match. An uncleared video is never opened, decoded or hashed by this check.
- Any error fails closed. A rights change misses the cache.

**Three things it does not do:**
- **The stroke column is Unknown unless the format is singles.** On doubles the served model reads the partner standing further back, whoever hit, so a label beside the hitter would describe someone else.
- **The dashboard's own upload and analyse path is still ungated.** The check protects the new features, not that path. Likewise, the frame decode for the five existing flags is unchanged. Gating the upload path is a product change for you to decide.
- **The COURTSIDE overlay is not embedded.** `courtside_viz` test 13 forbids production code naming that package, and you asked me not to add exceptions. The panel points to the separate viewer (port 8537). Embedding it needs your approval to change that test.

**Smoke test:** the real page, router, cached accessor and rights check ran in Streamlit's test runner with stub models on a generated rally. It was refused with its reason when switched on, and unchanged when off. It was **not** run in a browser or on real footage.

**To activate later (not done):** create `config/coach_video_candidates.json`, the rights records above, the flagged route and the layer switch. The rollout gate also needs an authorisation record and a passing independent evaluation, and for attribution a human-review workflow.

## 8. Court correction (Phase 7): evaluated, not enabled

Synthetic records, the served models, under the guard: `outputs/trajectory_layers/court_consensus_comparison_synthetic_v3.json`. Hitter errors are those of production's own hitter rule on a rally with 4 known contacts.

| first-valid court | check result | first-valid: wrong hitters | consensus: wrong hitters |
|---|---|---|---|
| rotated | flipped, mirrored, inverted | **4 of 4** | 0 |
| flipped | flipped, inverted | **4 of 4** | 0 |
| mirrored | mirrored | 0 | 0 |
| collapsed | non-convex, flipped, mirrored | 0 (all 4 refused) | 0 (none refused) |

With the served contact detector, the first-valid court also costs contacts: 1 instead of 2 on the flipped court, and 0 instead of 2 on the collapsed one. Stroke status changes the same way. The side-first layer is correct on every run where it attributes, because it never uses the first-valid court.

**The case for consensus is strong on synthetic data, and it is not enabled.** The blockers are unchanged since 2026-11-01: production flags on, an authorisation record, an independent evaluation, or re-freezing two manifests, plus a baseline re-record.

## 9. The four known failures: documented, not resolved

None can be fixed inside the constraints of this brief. None touches this round's files.

| test | cause | what would fix it |
|---|---|---|
| `test_bfmd_contact_recall` test 24 | 4 uploaded analyses in `outputs/analysis/` are newer than the corpus baseline, so they read as leaks | your check that they are genuine, then a new baseline. Re-baselining without that would hide a real leak |
| `test_rally_segmentation` test 48 | FineBadminton Zenodo CSVs have `start`/`end` columns and count as project rally ground truth | declaring that corpus as external, with evidence of no overlap |
| `test_stroke_inference`, online checkpoint | `BFMD_online_tcn.pt` was fitted with `pre_frames=30`; the build uses 15 | retraining (blocked), or retiring the online checkpoint |
| `test_stroke_model_training` test 11 | the training manifest's digest differs from a recomputation (split plan, train and test groups) | investigation. The code says a mismatch is *"never repaired by re-freezing"* |

**Other failures outside the regression runner, all present before this round:** `test_coach_dashboard` test 16, `test_footage_rights_gate` (the guard refuses an open), annotation app test 15, ground-truth test 07. I re-ran the first two against the original `app.py` and got the same results.

## 10. Tests, regression and verification

**Full regression: `courtside22_RUN_20261102T043606`, `VALID_PASS`.** It is now the current record.

| | previous (`wiring_RUN_20261101T153602`) | this round |
|---|---|---|
| modules | 77 | 80 (3 new, none removed) |
| passed | 3,323 | **3,364** (41 added, none removed) |
| failed | 4 | **4, the same four** (section 9) |
| new failures | | **0** |
| guard (deny mode) | | **0 restricted attempts**, 121 guarded processes |

**It took three full runs. The first two failed because of my own work, and both stay in the history as `VALID_FAIL`:**
- **Run 1 (`..._011606`), 3,363 / 5:** my new `test_trajectory_scoring.py` imported the BST package, and BST's isolation test caught it. My focused runs had not included that test. I changed my test to carry the 12 labels as literals. The isolation test and its list were not touched.
- **Run 2 (`..._030812`), 3,360 / 8:** run 1 had left its failure in the live `test_results.json`, and the release gate reads that file, so four tests asserting `INTEGRATED_DISABLED` read `IMPLEMENTATION_INCOMPLETE` while run 2 was under way. I restored the live file from the then-current record, after checking its sha256 against its `run_meta.json`. Those tests were right and were not changed.

| check, on the final files | result |
|---|---|
| Layer mutation check | **92 of 92** mutants caught, 0 restricted attempts, nothing left behind |
| Overlay viewer mutation check | **31 of 31** caught. Run before the last test edit, which does not touch that code |
| New tests | hitter 17/0, landing 18/0, layers 16/0, rights check 12/0, panel 12/0, scoring 9/0 (all inside the regression) |
| Synthetic evaluation (hitter, landing) | section 5 |
| Dashboard smoke test | section 7; also inside the regression |
| Doubles or real-footage evaluation | **not run** (section 6) |
| Protected files (`dashboard_wiring_protection` compare `wiring_after` to `courtside22_after`) | **59 compared, 0 changed**; live fingerprint identical; manifest verification OK; rollback materials preserved; git HEAD unchanged |
| Stroke readiness baseline (`after_courtside_production_20261102`) | differs only in timestamp, git counts, regression record and rollback listings |

**Suites outside the regression runner, on the final files:**

| suite | result | note |
|---|---|---|
| `courtside_viz` | 21 / 0 | |
| `four_player_annotation` app | 51 / 1 | test 15, known since 2026-10-22: an isolation scan matches `court_side_validation.py:774` |
| `four_player_annotation` hitter ground truth | 19 / 1 | test 07: the guard refuses the subprocess that opens the generated `synthetic_demo.mp4` |
| `src/tests/test_coach_dashboard.py` | 75 / 1 | test 16, same with the original `app.py` |
| `tests/test_footage_rights_gate.py` | stops with no summary | the guard refuses an `outside_roots` open, same with the original `app.py` |

**The guard counted 2 attempts across these suites, the same two as before this round, and refused both before access:** the generated demo clip, and the `outside_roots` open in the rights-gate test. The regression and the mutation checks counted 0.

## 11. Rights, training and production

| check | result |
|---|---|
| Rollout state | `LEGACY_ALL_OFF`, 9 flags, 0 on, 0 violations |
| Release state | `INTEGRATED_DISABLED` |
| Training readiness | `TRAINING_BLOCKED`, exit 3, `training_started: false` |
| Layer switch `config/contact_trajectory_layers.json` | absent, so both layers are off |
| Owner list `config/coach_video_candidates.json` | absent |
| Rights records | unchanged: 0 rights declarations, 0 consent declarations, no rights review ledger; 5 findings (3 needing human review, 2 licence-blocked) |
| People and contract | 1 reviewer; annotation contract and held-out set `NOT_APPROVED` |
| Dashboard route | `legacy` |
| Footage | no real or restricted video opened, decoded, hashed or processed by this round |
| Training | none started; nothing was downloaded or fitted |

**One standing qualification:** the regression and the baseline verification read stored analysis records under `outputs/analysis/`, as every earlier round did. Those are derived records, not video, and the guard does not count them.

## 12. Files changed

| file | change |
|---|---|
| new `streamlit_app/services/video_eligibility_service.py` | the rights check |
| new `streamlit_app/services/trajectory_evidence_service.py`, `streamlit_app/dashboard/views/trajectory_evidence.py` | the panel |
| new `src/eval/trajectory_scoring.py`, `scripts/trajectory_layers_evaluation.py` | scoring, and the synthetic run |
| new `config/courtside_taxonomy_mapping.proposed.json` | the mapping; nothing reads it in production |
| new `tests/test_video_eligibility.py`, `test_trajectory_evidence_panel.py`, `test_trajectory_scoring.py` | 12 + 12 + 9 tests |
| `streamlit_app/services/contact_analysis_router.py` | rights first; refusal keys; identity on attribution; rights in the cache key |
| `streamlit_app/dashboard/app.py` | shows the panel after the Contact & Stroke page |
| `src/contact_events/landing_estimate.py` | /3: court spread, jitter |
| `src/contact_events/trajectory_layers.py` | `refused()`, `rights`, docstring |
| `tests/test_hitter_attribution.py`, `test_landing_estimate.py`, `test_trajectory_layers.py` | new cases; test 11 and 12 pin the rights-first order |
| `tests/trajectory_layers_mutation.py` | 53 → 92 mutants |
| `scripts/contact_stroke_tests.py` | 3 new modules listed |
| `reports/DASHBOARD_WIRING_20261101.md` | a "superseded in part" note |
| new outputs: `evaluation_synthetic.json`, `court_consensus_comparison_synthetic_v3.{py,json}` | records (gitignored) |

**Tests changed for a reason, none loosened:** `test_trajectory_layers` test 11 now requires the rights check before the decode, test 12 expects it to run, and landing test 14 expects schema /3.

## 13. Git and rollback

**Nothing is committed and nothing is staged.** HEAD is still `530a38d`.

The git listing grew by 10 entries, all this round's: `app.py` modified, and the 9 new code, config and test files in section 12. `reports/` was already untracked as a folder.

**Rollback:** `outputs/stroke_classification/rollback/courtside_production_20261101/`. `before/` holds byte-exact copies, `SNAPSHOT.json` the hashes, and `ROLLBACK.md` the steps:
1. Restore each modified file from `before/`.
2. Delete the created files.
3. Put `wiring_RUN_20261101T153602` back as the current record: `CURRENT_RUN`, the live `test_results.json`, and the note suffix in `INDEX.json`. Do this before running any test, because of what run 2 showed above.
4. Check the hashes, the protection compare, and the rollout and release states.

## 14. Decisions for you

1. **Footage:** record stable single-camera doubles with consent, and file the records in section 6. This is the blocker for almost everything else.
2. **Classifier:** train only after that, on your own footage (my recommendation), or say otherwise.
3. **Taxonomy:** approve the seven labels and the mapping, including push/rush and block.
4. **Court:** approve one of the routes in section 8.
5. **Overlay:** whether to allow embedding it in the coach dashboard (changes a test).
6. **Upload path:** whether the dashboard's upload-and-analyse path should also pass the rights gate.
