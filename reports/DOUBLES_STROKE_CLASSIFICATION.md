# Four-player (doubles) stroke classification: audit, implementation and status

**Date:** 2026-10-12. **Component:** `src/stroke_doubles/` (`doubles_stroke_pipeline/1`, event `doubles_stroke_event/1`).

**Final status: `BLOCKED`.**

- **What is in place:** the isolated layer, its tests, the evaluation gate and the benchmark. All are implemented, tested and disabled.
- **What does not work:** four-player stroke classification.
  - **No candidate model supports four players with a verifiable, licensed checkpoint.**
  - **No authorised, labelled doubles dataset exists** to evaluate hitter attribution or strokes.
- **Project state:** unchanged, `INTEGRATED_DISABLED`. Nothing was downloaded, trained, enabled, approved or mapped onto the production taxonomy.

**State legend:**

- **IMPLEMENTED**: the code exists.
- **TESTED**: a test proves it.
- **BLOCKED**: a prerequisite is missing.
- **NOT DONE**: deliberately not done.

## 1. Repository and baseline audit

### 1.1 Repository

| item | value |
|---|---|
| root, branch, HEAD | `E:/badmitnton`, `main`, `bb4363a` (2026-09-14) |
| working tree at the start | 573 porcelain entries, 42 tracked-modified (the owner's uncommitted work). None was reset or touched |
| baseline before this change | `outputs/stroke_classification/baselines/before_doubles_stroke_20261012.json` |
| protected-state capture before | `bst_after` (`dashboard_wiring_protection.py`) |
| regression baseline | `bst_RUN_20261012T113722`: `VALID_PASS`, 60 / 60 modules, 2,958 passed / 4 failed |

**The four known failures** are pre-existing, not introduced here:

- `bfmd_contact_recall` test_24;
- `rally_segmentation` test_48;
- `stroke_inference` online check;
- `stroke_model_training` test_11.

### 1.2 What the brief assumed, and what the code actually holds

| brief | actual (verified in code) |
|---|---|
| RF-DETR detection | **yes**: `src/components/rfdetr_backend.py` (`RFDETRMedium`) for person, racket and shuttle |
| ByteTrack | **yes**: `player_tracking/tracker.ByteTrackCourt`, wrapped by `src/components/player_tracker.py` |
| **RTMPose** | **no.** Pose is **ViTPose-base** (`usyd-community/vitpose-base-simple`, `src/components/pose_estimator.py`), COCO-17 |
| shuttle | the RF-DETR shuttle detector plus the temporal filter; the observed / interpolated / missing trajectory is in `src/contact_events/shuttle_trajectory.py` |
| court | a homography per frame; a per-camera-shot validated court plan (`src/contact_events/court_policy.py`) |
| events and identity | contact events (`src/stroke_temporal/contact_adapter`), tracker `local_track_id`, and a legacy identity layer that is never touched here |

### 1.3 Doubles machinery that already existed (reused, not duplicated)

| module | purpose |
|---|---|
| `player_evidence.window` | up to **four** plausible players per contact, a COCO keypoint visibility mask, overlap / identity-swap flags, and no merging of track ids |
| `doubles_attribution.attribute` | the hitter as a TRACK or `UNKNOWN`. Declared, untuned rule: observed shuttle, visible wrist, reach ÷ box height, court half, margin, overlap, tracker warm-up, motion agreement. Racket evidence is excluded (not validated) |
| `production_layers.Context` | per-video evidence the contact page builds: shot court plan, contiguous runs, timeline, trajectory |
| `evaluation_manifest`, `evaluation.match`, `CONTACT_EVALUATION_READINESS.md` | blind hitter-box labels (`contact_hitter_label/1`), a frozen matching plan, cluster bootstrap |

**Existing acceptance criteria:**

- **Contact detection only.** `CONTACT_GROUND_TRUTH_FINAL.json`, still **PROPOSED**:
  - precision lower bound ≥ 0.80;
  - recall lower bound ≥ 0.70;
  - dataset minimums.
- **None exist for hitter attribution or stroke accuracy.**

### 1.4 Evaluation data

**`scripts/contact_evaluation_dataset_check.py`:** BLOCKED.

- `NO_FROZEN_EVALUATION_MANIFEST`.
- Readiness is unmet on footage, people, dataset, exclusion, separation and authorisation.

**No label in the repository names the hitting person in doubles:**

- BFMD doubles hits have `side: null`.
- Protocol v2 records a court half.

**Side effect (disclosed):** running that check rewrote its untracked status file `outputs/contact_stroke/production_readiness/evaluation_dataset_check.json`. That file is regenerated on every run (content BLOCKED, new timestamp); no test reads it. Afterwards I called the check's logic directly instead.

## 2. Candidate comparison and selection

**Each candidate was cloned into a scratch folder,** never into the repository. No weight was downloaded, and none was loaded: no pickle was executed.

| | Badminton-hit-detection | TemPose | BSDPose | BST (local adapter) |
|---|---|---|---|---|
| repository | `kwyoke/Badminton-hit-detection` | `MagnusPetersenIbh/TemPose-BadmintonActionRecognition` | `lechan775/BSDPose` | `Va6lue/BST-Badminton-Stroke-type-Transformer` |
| commit | `7dad97e2da86332158319451ec5c2ab1a1f4a289` (2022-12-09) | `b9ddec535864d950827f97ae3a86eaba42e6af65` (2026-06-17) | `e56eb75bd099d1b3bb11792eeb43624052dd5134` (2026-05-11) | `fb9b310bf4c8a8e3d89c75e61bc06a7ac3de62df` |
| hit-event detection | **yes**: 14-frame GRU, classes no-hit / near-player hit / far-player hit | no (stroke segments are given) | no | no (hits are given) |
| stroke type | **no** | yes: 13 classes, including `inaction` and `react` (not strokes); smash, lob, forehand, backhand, serve; top / bottom | yes: 6 classes (fore / back × clear, smash, net lift) | yes: 25 / 35 / 18 classes with hitter side |
| four players | claims some generalisation to doubles; output is still a **side**, not a person | **no**: `num_people` = 2 in the config, and `forward` hard-wires exactly two position streams (`tcn1` on channels 0–1, `tcn2` on 2–3) | **no**: single-person features | **no**: two slots; its frame rule zeroes any frame without exactly two in-court players |
| player attribution | near / far side only | top / bottom in the label | none | Top / Bottom in the label |
| checkpoint | **in the repository:** TensorFlow `mm_weights/shuttlepose/150.*` (data `51b8c28d…`, index `d6b5311e…`) and a 94 MB ResNet `.pt` (`24d65b0d…`, pickle; not loaded) | **none published** | **none published** | Drive folders; no checksum |
| code licence | **none** (no LICENSE file: all rights reserved by default) | MIT © 2023 | MIT © 2026 | MIT © 2025 |
| weight terms | none stated | n/a | n/a | none stated |
| training data | TrackNetV2 professional broadcast singles, plus amateur sets on Google Drive (no licence) | 2012 Olympics broadcasts (YouTube) with IIIT-H ELAN labels | VideoBadminton: its paper is CC BY-NC-SA, **the dataset states no licence** | ShuttleSet / BadmintonDB broadcasts |
| inputs | court + pose + shuttle coordinates, 14 frames | HRNet COCO-17, 2 players, ground-plane positions, shuttle; 100 frames | YOLOv8-Pose keypoints → 62-D kinematics, 16 frames | COCO-17 joints + bones, positions, shuttle; 30 / 100 frames |
| framework | TensorFlow / Keras (**not installed**) | PyTorch + einops (einops **not installed**) | PyTorch + **Ultralytics (AGPL-3.0)**, not installed; its evaluator loads with `weights_only=False` | PyTorch (vendored, runs) |
| reported accuracy | mAP on their sets | paper | 57.8 % (6 classes) | paper |

**Selection: no candidate is suitable for four-player stroke classification.**

- **Hit detection:**
  - it has no licence;
  - it carries broadcast-derived training;
  - it gives no stroke type;
  - it gives only a side, which in doubles holds two people.
- **TemPose and BSDPose** publish no weights, and neither is four-player.
- **BST** is two-player and has no verifiable checkpoint (`BST_STROKE_CLASSIFIER_INTEGRATION.md`).

**Nothing was substituted.** The only usable path is the project's own hit-and-hitter machinery, wrapped in a doubles event contract that refuses doubles stroke classes.

**Is per-player or per-side inference safe?**

- **BST:** no. Its preprocessing defines a frame as exactly two in-court players (one per half). A doubles frame is, by upstream's own rule, a zero frame. Choosing two of four players would feed a distribution the model never saw.
- **TemPose:** no. Its architecture hard-codes two position streams.
- **BSDPose:** it is per-person, but publishes no weights.

## 3. Commit SHAs, checkpoint provenance and hashes

**Commits:** §2.

**Hashes** were taken of files that came with a clone; nothing was fetched separately.

| file | sha256 | bytes | loaded? |
|---|---|---|---|
| `Badminton-hit-detection/mm_weights/shuttlepose/150.data-00000-of-00001` | `51b8c28dc4dc53a436877b911b8d343be742cc0000cfb963d3d0187fc51dfdc6` | 185,715 | no |
| `…/150.index` | `d6b5311eeda461618396728276728212130a54a988bca7b883c5abcbc4b32666` | 2,450 | no |
| `…/checkpoint` | `789cf338004cbb3719248ad4cba41861281fe38e162261f37b941eb303181342` | 65 | no |
| `Badminton-hit-detection/resnet_data/resnet_nov_15epoch_indv_clearnohit.pt` | `24d65b0dfb38561dc71739e282cc3e1ddd56a8f42e3aaf70e76ed5908b83fa08` | 94,373,441 | **no** (a pickle) |

These hashes record what the clone contained. **They are not a verification against an author-published checksum:** none exists.

**No checkpoint is registered** in `config/doubles_stroke_classification.json`. The event field `checkpoint_sha256` is `null` unless a backend reports a verified one.

## 4. Licence and data-permission findings

| item | finding | consequence |
|---|---|---|
| hit-detection code and weights | no licence file | not usable |
| hit-detection training data | professional broadcast plus amateur sets, no licence | not usable |
| TemPose code | MIT | usable as code, but no weights; its training data is Olympic broadcasts |
| BSDPose code | MIT; requires Ultralytics (AGPL-3.0) | AGPL would need a decision; no weights anyway |
| VideoBadminton | paper CC BY-NC-SA; dataset licence not stated | non-commercial at best |
| broadcast footage | the project treats BWF broadcast as `LICENSE_BLOCKED` | none was used to validate, fine-tune or deploy |

**No consent, rights clearance, dataset approval, freeze or other governance record was created.**

## 5. Architecture and integration

```
stored frame records ──► Context (court plan per camera shot, runs, timeline, observed trajectory)
existing contact events ──► detect_candidate_hit  (normalise, anchors only, dedupe, stable id)
                              │
                              ▼
                       attribute_hitter  = player_evidence.window (≤ 4 players)
                                         + doubles_attribution.attribute (unchanged rule)
                              │
                              ▼
                       classify_stroke   DOUBLES / UNKNOWN_FORMAT → unsupported
                                         SINGLES → backend (BST, singles only) or no_classifier
                              │
                              ▼
                       predict_event     doubles_stroke_event/1
```

**The required interfaces:**

| method | behaviour |
|---|---|
| `load_model()` | through the backend's own once-per-process cache. Never raises; the reason is kept |
| `validate_checkpoint()` | delegates to the backend; without one, `NO_CLASSIFIER_BACKEND_CONFIGURED` |
| `prepare_player_sequence()` | one tracker id's own observations, full COCO-17 |
| `detect_candidate_hit()` | from existing contact events |
| `attribute_hitter()` | the existing doubles rule |
| `classify_stroke()` | refuses doubles and unknown formats; singles go to a backend |
| `predict_event()` | one event record |
| `health_check()` | the layer's state; never claims a classifier |

**Conventions followed:**

- **Configuration:** a JSON file that fails closed, like `config/bst_stroke_classifier.json`.
- **Errors:** a status per event. A raising stage becomes a reason, never an exception into the caller.
- **Dependency injection:** the backend is a constructor argument (tests use stubs).
- **Isolation:** no module outside this package's tooling imports it (test 22). BST's own isolation test was extended to be **transitive**: BST may be imported by the doubles layer only while the doubles layer is itself unreachable from production.

**Event contract** (`src/stroke_doubles/contract.py`). This adapts the brief's example to the project's conventions:

- **`event_id`:** the attribution layer's `candidate_event_id`, built from a pseudonymous video reference plus the frame. It is stable across runs and does not depend on the track.
- **`track_id`:** `local_track_id` at the contact frame.
  - The event deliberately carries **no person identity**.
  - A consumer that needs one calls the identity layer's existing four-key `event_identity(track_id, frame)` with this event's `track_id` and `frame_index`. That contract stays unchanged and is not duplicated here.
- **`player_side`:** `FAR` / `NEAR`, the match-format vocabulary. It is never LEFT / RIGHT. It is `null` when the shot has no court.
- **`timestamp_ms`:** from the shared timeline (`timestamp_source` says which).
- **Separate fields:** `hit_detected`, `hitter_attribution_status` (`candidate` / `unknown_hitter`) and `classification_status` (`disabled`, `unsupported`, `no_classifier`, `model_unavailable`, `not_attempted`, `insufficient_input`, `unknown_stroke`, `candidate`, `error`) are kept apart.
- **`validated_stroke_event`:** always `false`.
- **Scores:** `confidence` exists only from a backend's finite score, typed `uncalibrated`. The attribution score is labelled `UNCALIBRATED_RULE_SCORE`.
- **Abstention threshold:** `abstain_below_score` is an owner setting. It is null, so no threshold is applied (none is validated).

## 6. Four-player attribution design

**Separate sequences:**

- `player_evidence.window` keeps one series per tracker id.
- `prepare_player_sequence` takes only frames where that exact id appears once. It follows the id, not the place:
  - at a crossing, each id keeps its own boxes;
  - after a renumbering, the old id simply ends;
  - a duplicated id in one frame is refused;
  - `predicted` boxes are excluded, because they carry no measured pose.

**The hitter** is not the nearest player. `doubles_attribution` requires:

- an **observed** shuttle;
- a **visible wrist in the same frame**;
- reach ÷ box height ≤ 0.6;
- the contact's **court half** when the shot has a validated court (a nearer wrist across the net is `SIDE_CONFLICT`);
- a 0.15 margin over the runner-up;
- **no box overlap** at the contact;
- a warm tracker;
- **agreeing wrist motion** (a faster-swinging eligible partner gives `MOTION_EVIDENCE_CONFLICT`).

Any failure gives `unknown_hitter`, with every reason that applied.

**Track id changes after a contact** do not move the event: its `track_id` is the id at the contact frame.

**Duplicates:**

- Contacts are de-duplicated by frame and by source id (`contact_adapter.dedupe`).
- Event ids are also checked once per video. Repeats are reported in `skipped`.

**Without a court for the shot:**

- attribution proceeds court-free, by the existing rule;
- `court_geometry_valid: false` and `player_side: null`;
- the next camera shot with a valid court recovers (test 10).

## 7. Changed and newly created files

**Modified** (each backed up first):

| file | change |
|---|---|
| `scripts/contact_stroke_tests.py` | `tests/test_doubles_stroke_classification.py` added to `NEW` (a 2-line diff) |
| `tests/test_bst_stroke_classifier.py` | test 32 made transitive: BST may be imported by `src/stroke_doubles` only while nothing outside the doubles tooling imports `src.stroke_doubles`; positive and negative controls added |

**Created** (sha256 in the snapshot's `created_by_the_change`; to roll back, delete them):

- `src/stroke_doubles/`: `__init__.py`, `pipeline.py`, `contract.py`, `metrics.py`
- `config/doubles_stroke_classification.json`
- `tests/test_doubles_stroke_classification.py`
- `scripts/doubles_stroke_offline_evaluation.py`, `scripts/doubles_stroke_benchmark.py`, `scripts/doubles_stroke_mutation_check.py`
- `outputs/stroke_classification/doubles/`: `evaluation_status.json`, `benchmark.json`, `mutation_check.json`
- `outputs/stroke_classification/baselines/before_doubles_stroke_20261012.json`, `after_doubles_stroke_20261012.json`
- this report

**Not touched:**

- protected or fingerprinted files;
- `config/bst_stroke_classifier.json` (still disabled, no checkpoint);
- `config/stroke_classification.json`;
- the contact flags and route;
- `doubles_attribution` and its configuration;
- the taxonomy contracts;
- detectors, tracker, pose and court models;
- consent, rights and approval records.

## 8. Backups and hash verification

**Rollback folder:** `outputs/stroke_classification/rollback/doubles_stroke_20261012/` (a new folder; no earlier snapshot was overwritten).

| backed-up file | sha256 (before) | verified |
|---|---|---|
| `scripts/contact_stroke_tests.py` | `9877be72a4850b700e8e01f7b60cfd77eef2f35b9238ab9c9c9094a73216d3d9` | copy = original before the edit; line endings (LF) preserved |
| `tests/test_bst_stroke_classifier.py` | in `SNAPSHOT.json` | the snapshot tool hashes the copy on write |

**Rollback:**

1. Copy both files back from `files/`.
2. Delete the created files listed in §7.

Nothing else references them.

## 9. Focused tests and full regression

**Focused tests:**

```
.venv313/Scripts/python.exe -X utf8 tests/test_doubles_stroke_classification.py     26 passed, 0 failed
.venv313/Scripts/python.exe -X utf8 tests/test_bst_stroke_classifier.py             36 passed, 0 failed
.venv313/Scripts/python.exe -X utf8 scripts/doubles_stroke_mutation_check.py --write   20 / 20 killed
.venv313/Scripts/python.exe -X utf8 scripts/bst_mutation_check.py --write              21 / 21 killed
```

**What the doubles tests cover:**

| area | tests |
|---|---|
| config disabled, fail-closed, disabled reads nothing, video context | 01–03 |
| checkpoint / backend validation, missing weights, load failure | 04 |
| four simultaneous players, the right hitter and side, over-capacity | 05 |
| per-player sequence isolation: crossing, id switch, predicted boxes, duplicated id | 06 |
| crossing / occlusion → unknown | 07 |
| nearest ≠ hitter (other half, faster partner) | 08 |
| missing shuttle / pose | 09 |
| court failure and recovery per shot | 10 |
| duplicates and track-id changes | 11 |
| only anchor contacts | 12 |
| doubles never classified; unknown format fails closed | 13 |
| singles paths | 14 |
| owner threshold and abstention | 15 |
| BST backend singles-only, hitter agreement | 16 |
| contract never invents values | 17 |
| deterministic, device-independent | 18 |
| long-video latency and bounded event size | 19 |
| no network | 20 |
| no names or paths | 21 |
| isolation and production gates | 22 |
| attribution rule unchanged | 23 |
| evaluation refuses | 24 |
| metric arithmetic | 25 |
| singles / doubles separation and the baseline | 26 |

**Errors found while writing the tests** (all three were test-setup errors, fixed in the tests, not the code):

- **Test 10:** the second camera shot reused the first shot's swing timing.
- **Test 25:** compared a value the matcher rounds to 6 decimals at 1e-9.
- **Test 26:** the decoy wrist was not actually the nearest.

The cross-suite isolation conflict with BST test 32 is described in §7.

**Full regression** (`scripts/contact_stroke_tests.py run`): launched once, not interrupted. Preserved as `outputs/contact_stroke/regression_history/doubles_RUN_20261012T130904/`; `CURRENT_RUN` and `INDEX.json` were updated.

| item | value |
|---|---|
| start → end | 2026-10-12 13:09:04 → 14:35:05 (+05:30); exit **0** |
| modules | **61 / 61 executed**, 0 startup crashes |
| tests | **2,984 passed, 4 failed** (2,958 last run + 26 new) |
| the 4 failures | the same pre-existing four: `bfmd_contact_recall` test_24, `rally_segmentation` test_48, `stroke_inference` online check, `stroke_model_training` test_11 |
| new failures | **0** (47 compared) |
| record check | `VALID_PASS`; the control `r4_INVALID_20261011T0417` → `INVALID_INCOMPLETE`, as it must |

**Afterwards:**

- **Protected files:** `compare bst_after doubles_after`. 59 files, **0 changed**; fingerprint identical; manifest `OK`; git HEAD the same.
- **Rollout:** `LEGACY_ALL_OFF`, 0 violations. **Release state:** `INTEGRATED_DISABLED`.
- **Baseline:** `before_doubles_stroke_20261012` vs `after_doubles_stroke_20261012` differ only in the regression record, git counts and the new rollback folder.

## 10. Singles and doubles evaluation

**`scripts/doubles_stroke_offline_evaluation.py --check --write`:** exit **3**, **BLOCKED** for both formats → `outputs/stroke_classification/doubles/evaluation_status.json`.

**Blockers for both formats:**

- `NO_FROZEN_EVALUATION_MANIFEST`
- `READINESS_UNMET` × 6: footage, people, dataset, exclusion, separation, authorisation
- `NO_ACCEPTANCE_THRESHOLDS_FOR_ATTRIBUTION_OR_STROKE`
- `NO_STROKE_LABELS_IN_A_CLASSIFIER_TAXONOMY`

**Singles only:** `NO_VERIFIED_SINGLES_CLASSIFIER`.

**Doubles only:**

- `NO_HITTER_IDENTITY_LABELS`: the blind hitter boxes of protocol v3 are not adopted.
- `NO_VALIDATED_FOUR_PLAYER_STROKE_CLASSIFIER`.

**No metric was computed on real data, and no ground truth was manufactured.**

**What `run()` computes** (tested on synthetic data in tests 25–26), separately for singles and doubles, with the project's one-to-one matcher:

- hit precision / recall / F1;
- timing error;
- hitter attribution accuracy over all four players, in both forms, with known-hitter coverage;
- stroke accuracy conditional on the correct hitter;
- the end-to-end rate;
- unknown / abstention rates;
- per-class P / R / F1, macro-F1 and confusion;
- strata by condition (occlusion, crossing, missing detection), by hitter track, by side and by class, each with a minimum support.

**Explicit baselines:**

- **Hit detection:** the frozen production detector (arm A of contact plan v1).
- **Attribution:** **nearest wrist**, i.e. no side, margin, overlap or motion check. Test 26 shows it naming the wrong player where the rule abstains.
- **Stroke:** none until a classifier exists.

**Acceptance thresholds must be set before results.** The project has PROPOSED contact thresholds (precision LB ≥ 0.80, recall LB ≥ 0.70) and none for attribution or stroke.

## 11. Latency, memory and hardware

**Hardware:** RTX 3060 present; **no GPU is used**, because there is no doubles model.

**Source:** `scripts/doubles_stroke_benchmark.py --write` → `outputs/stroke_classification/doubles/benchmark.json`. Synthetic four-player rallies, CPU, measured under `tracemalloc` (which inflates times).

| frames | events | shared evidence build | per event (median / p90) | Python heap peak |
|---|---|---|---|---|
| 900 | 9 | 106 ms (0.12 ms/frame) | 9.2 / 10.1 ms | 2.0 MB |
| 2,700 | 29 | 257 ms (0.095 ms/frame) | 8.5 / 8.9 ms | 2.6 MB |
| 9,000 | 99 | 848 ms (0.094 ms/frame) | 8.4 / 9.1 ms | 8.0 MB |

**Without tracemalloc,** test 19 measured 3.2 ms per event, the evidence build included.

**Memory:**

- grows with the video (the shared evidence is per video, as on the contact page);
- each event is bounded: no frame series; under 8 KB of JSON.

## 12. Limitations, blockers and rollback

| # | item | kind |
|---|---|---|
| 1 | no four-player stroke classifier with a verifiable, licensed checkpoint exists among the candidates | **blocker** |
| 2 | no authorised labelled doubles data; no hitter-identity labels; no attribution / stroke acceptance thresholds | **blocker** (owner) |
| 3 | hitter attribution is a declared, untuned rule. Its known-player coverage was about 7 % (10 of 139 contacts, 21 development doubles rallies, measured 2026-10-10), before the motion-agreement rule was added, so it is likely lower now. Its accuracy is unmeasurable today | limitation |
| 4 | without a validated court, attribution runs court-free and no side is reported | limitation |
| 5 | contact events are not validated; every hit is a candidate | inherited |
| 6 | singles classification depends on BST, itself `BLOCKED` | inherited |

**Rollback:** §8.

## 13. Production remains disabled

| check | state |
|---|---|
| `config/doubles_stroke_classification.json` | `enabled: false`, `classifier_backend: null` |
| `config/bst_stroke_classifier.json` | `enabled: false`, `checkpoint: null` |
| rollout | `LEGACY_ALL_OFF` (test 22, and the gate after the regression) |
| release state | `INTEGRATED_DISABLED` |
| consumers | no pipeline, router, service or dashboard imports `src.stroke_doubles` |

## 14. Final status

**`BLOCKED`.**

- **What works:** the doubles layer is implemented, with tests (26 / 26) and mutation checks (20 / 20), and disabled. It attributes hits among four tracked players with the project's existing rule, or abstains.
- **What does not:**
  - **no four-player stroke classifier exists** that is verifiable and licensed;
  - **no authorised labelled doubles data exists** to evaluate attribution or strokes.

**Next action to unblock (owner):**

1. Adopt protocol v3: blind hitter boxes.
2. Register two annotators and an adjudicator.
3. Provide consented, rights-cleared singles and doubles footage.
4. Set the attribution and stroke acceptance thresholds.
5. Obtain, or commission, a four-player-capable stroke model whose weights and training data have written terms.


---

## 15. Round 2 (2026-10-12, afternoon): the four-player production brief

**Status: still `BLOCKED`.** Sections 1–14 above stand. This section adds to them; it does not replace them.

### 15.1 Audit, re-confirmed

| item | finding |
|---|---|
| repository | `main`, HEAD `bb4363a`; 579 porcelain entries at the start of round 2. The owner's changes are untouched |
| baseline | `outputs/stroke_classification/baselines/before_doubles_round2_20261012.json`; protected-state capture `doubles_after` |
| regression baseline | `doubles_RUN_20261012T130904`: `VALID_PASS`, 61 / 61, 2,984 passed / 4 failed (the 4 pre-existing) |
| protected files | the 59 in `dashboard_wiring_protection.py` (incl. the fingerprint-locked stroke files) and the frozen external-validation manifest (`870a3bc8…`, verify `OK`). None is touched |
| pose | **ViTPose-base**, confirmed again in `src/components/pose_estimator.py` |
| upstream repositories | `git ls-remote` shows the same HEAD for all four (§2): `7dad97e`, `b9ddec5`, `e56eb75`, `fb9b310` |
| kept from round 1 | four-player evidence windows, per-track sequences, `unknown_hitter`, the unchanged attribution rule |
| a script that writes unexpectedly | `scripts/contact_evaluation_dataset_check.py` says it "reads only" but rewrites `outputs/contact_stroke/production_readiness/evaluation_dataset_check.json` (§1.4). This round calls the validator in-process instead |

### 15.2 Additional candidates audited this round

Searched GitHub, Hugging Face and arXiv. Repository metadata was cloned with `--filter=blob:none --no-checkout`: **no weight blob was downloaded, and nothing was loaded or run.**

| candidate | pinned | task | four players | weights | licence | training data | verdict |
|---|---|---|---|---|---|---|---|
| `100-heon/badminton_double_analysis` (Baek & Yun, arXiv 2508.13507) | `8ac12fb7673f599440b2acdaf499b9d3b473e270` | per-player **shot / not-shot** (ST-GCN + Transformer, separate front / back models); the hitter is the highest-scoring player | **yes, for occurrence**; no stroke type | in the repository (`front`/`back` backbones ~6.2 MB, classifiers ~0.4 MB, `best_court.pt`); loaded with `torch.load` (pickle) | **no LICENSE file** | ShuttleSet singles; doubles evaluated on two BWF finals the authors labelled, 66.9 % accuracy at a 0.86 threshold | no stroke classes; no licence; uses Ultralytics (AGPL), and its `yolo11x.pt` is downloaded at run time |
| `navneethdg/JVC` (Hugging Face) | model card read 2026-10-12 | 9-way strokes (Serve, Clear, Smash, Drop, Drive, Net_Shot, Lob, Defensive_Shot, Other); RGB R(2+1)D + SkateFormer | not addressed | `jvc.pth` (not fetched) | **none stated** | FineBadminton-20K: BWF broadcast, `LICENSE_BLOCKED` here | needs MediaPipe-33 pose (replacing ViTPose is out of scope); no licence |
| `RichardPinter/badminton_shot_type` | `e8341d71cd5a27c747094af27c4e9512ab2dbc25` | 6 strokes; Keras LSTM + a BST variant | no ("bottom" player) | the LSTM is in the repository; **the BST `.pt` named in the README is absent from the tree** | no root licence (a BST MIT copy under `models/bst`) | "15 professional matches" | no licence; TensorFlow not installed; two-player at best |
| `shinbkb/pose-based-badminton-stroke-recognition` | `de39838aae71ca9e77ffaff8c7987975353afa58` | stroke recognition (work in progress) | no (input `(T, 2, 17, 2)`) | **none** | none stated | not included | nothing to integrate |
| TemPose-TF-ASF (arXiv 2605.02558) | paper only | stroke context fusion | not stated | none found | arXiv licence | not stated | no code |
| arXiv 2608.01696 | paper only | player-centric action spotting | — | — | — | **football** (FOOTPASS) | off-domain |
| `omayib/badak` (Hugging Face) | — | stroke type from **smartwatch IMU** | — | — | — | BadminSense | not video |

**Selection: none.** No candidate provides all of:

- stroke-type output;
- four-player or validated per-player input;
- a checkpoint with verifiable integrity and written terms;
- legally usable training data.

**Unresolved alternatives,** each needing the owner:

1. **Train in-house** through the project's governed path: `DOUBLES_STROKE_TRAINING_FEASIBILITY.md`.
2. **Use the Baek & Yun per-player shot detector as an attribution comparator.** That needs a licence from its authors, and evaluation on the project's own labelled doubles footage.
3. **Request terms and checksums** from the JVC or BST authors. Even then, their broadcast training data stays a rights question.

### 15.3 What changed this round, and why

**Modified** (each backed up first, §15.6):

| file | change | why |
|---|---|---|
| `src/stroke_doubles/contract.py` | `doubles_stroke_event/2` | v1 used `candidate` for both the hitter and the class. The real-class status is now **`classified`**. Added **`invalid_geometry`** and **`score_calibrated`** (always `false` when a score exists) |
| `src/stroke_doubles/pipeline.py` | a backend can declare `requires_court_geometry` (BST does) → `invalid_geometry` without a valid shot court. BST's own court failure maps to `invalid_geometry`. **Overlapping candidate events:** a hit within the project's declared event tolerance (5/30 s, `evaluation.TOLERANCE_MS`) of the previous kept hit is the same hit, and is reported in `skipped` | the brief's invalid-geometry and overlapping-event requirements, using an existing project constant rather than a new threshold |
| `src/stroke_doubles/metrics.py` | `missed_rate`, `duplicate_events`, `duplicate_rate` | the brief's "duplicate and missed event rates" |
| `scripts/doubles_stroke_offline_evaluation.py` | requires and validates `config/doubles_stroke_evaluation_manifest.json`; checks that the template is refused | evaluation is gated on a versioned manifest |
| `scripts/doubles_stroke_mutation_check.py` | mutants 21–28 | the new safeguards |
| `tests/test_doubles_stroke_classification.py` | tests 27–29; tests 14, 17 and 25 extended; the stub uses `C_CLASSIFIED` | coverage |

**Created:**

| file | purpose |
|---|---|
| `src/stroke_doubles/evaluation_manifest.py` | `doubles_stroke_evaluation_manifest/1`: validator, `summary`, `reference_events` (hitter boxes matched to tracks only at scoring time, by the existing `hitter_track_from_box`) |
| `config/doubles_stroke_evaluation_manifest.template.json` | the form of a manifest, `template: true`, refused as a dataset |
| `reports/DOUBLES_STROKE_TRAINING_FEASIBILITY.md` | the brief's §8 report; **no training performed** |

**Interface names:** the brief's `classify_stroke_event()` is this layer's `classify_stroke()`. The other five names match.

### 15.4 Status vocabulary, mapped to the brief

| brief | this layer |
|---|---|
| `candidate` (hit and hitter) | `hit_detected: true` + `hitter_attribution_status: candidate` |
| `unknown_hitter` | `hitter_attribution_status: unknown_hitter` (every reason listed) |
| `classified` | `classification_status: classified` (never in doubles today) |
| `unknown_stroke` | `classification_status: unknown_stroke` (BST unknown / ambiguous, the owner threshold, hitter disagreement) |
| `insufficient_input` | `classification_status: insufficient_input`, or the pipeline-level `INSUFFICIENT_INPUT` for a bad video context |
| `invalid_geometry` | `classification_status: invalid_geometry`, plus `input_quality.court_geometry_valid: false` |
| validated event | `validated_stroke_event`: always `false` |

### 15.5 Four-player attribution: unchanged rule, two additions

The rule and its configuration are untouched: test 23 pins the fingerprint.

**Added:**

- **Overlapping candidate events** collapse to one hit. The rest are reported (test 29).
- **A classifier needing a court is never run on a shot without one** (test 28).

### 15.6 Backups and rollback verification

**Rollback folder:** `outputs/stroke_classification/rollback/doubles_stroke_round2_20261012/`. It is new; the round-1 folder `doubles_stroke_20261012` and its `SNAPSHOT.json` were not overwritten.

**Seven files were backed up before editing.** Each backup was re-hashed and equals its recorded sha256.

- The six code files equal **exactly** the hashes recorded in round 1's `created_by_the_change`.
- The report differs, because round 1's regression section was filled in after that record was taken.

**Rollback:**

1. Copy the seven files back from `files/`.
2. Delete `src/stroke_doubles/evaluation_manifest.py`, the template and the feasibility report.

### 15.7 Focused tests

```
tests/test_doubles_stroke_classification.py         29 passed, 0 failed
tests/test_bst_stroke_classifier.py                 36 passed, 0 failed
scripts/doubles_stroke_mutation_check.py --write    28 / 28 killed (20 earlier + 8 new)
```

**What the eight new mutants disable** (each killed by its own test):

- near-duplicate suppression (test 29);
- the court requirement (28);
- BST court mapping (28);
- template refusal (27);
- group leakage (27);
- the singles-only held-out set (27);
- the doubles hitter label (27);
- duplicate counting (25).

**A defect the tests found in my own schema:**

- The validator's ban on name-like keys flagged the manifest's `classifier_taxonomy.name`.
- The field was renamed to `id` rather than loosening the ban.

**Full regression for round 2.** Two runs, both preserved and both recorded as `VALID_FAIL`. `CURRENT_RUN` was not moved.

| run | result | cause |
|---|---|---|
| `doubles2_RUN_20261012T143701` (14:37 → 15:59) | 61 / 61; 2,986 passed / 5 failed: the 4 known + **`test_serve_collection` test_23** | a defect in the morning's manifest-folder guard: the (size, mtime) state misses same-size rewrites inside one timestamp tick (343 / 500). **Fixed:** sha256 guard, deterministic test. Correction appended to `STROKE_PRODUCTION_READINESS_IMPLEMENTATION.md` |
| `doubles2b_RUN_20261012T160254` (16:02 → 17:25) | 61 / 61; 2,986 passed / 5 failed: the 4 known + **`test_dashboard_flagged_integration` test_12** | a cascade: test_12 asserts that the *latest* regression record has no new failure, and at 16:03 that record was still `doubles2`. In this run `test_serve_collection` passes 23 / 23. Standalone, against this run's record, test_12 passes (12 / 12) |

**The next full regression covers the round-2 and round-3 code together:** `FOUR_PLAYER_STROKE_IMPLEMENTATION.md` §8.

**Protected-file compare** `doubles_after` vs `doubles2_after`:

- 59 protected files, 0 changed; fingerprint identical; git HEAD the same.
- Rollout `LEGACY_ALL_OFF`.
- The release gate reads the latest record, so it showed `IMPLEMENTATION_INCOMPLETE` until a valid record exists.

### 15.8 The evaluation manifest, and exactly what is missing

**Schema:** `doubles_stroke_evaluation_manifest/1` (`src/stroke_doubles/evaluation_manifest.py`).

**Every session declares:**

- dataset, session and video-content id;
- references to permissions (rights decision, consent);
- provenance;
- SINGLES or DOUBLES;
- partition by match group;
- the annotation version;
- pseudonymous player slots: P1–P4, **exactly four for doubles**;
- three distinct annotators and their label-file hashes;
- events with timestamps, blind hitter boxes, stroke labels **in the classifier's own taxonomy**, conditions and uncertainty;
- exclusions.

**It refuses:**

- a template;
- a group in two partitions;
- a held-out set without doubles (or without singles);
- any name-like key.

**`--check` reports, specifically:**

| missing | owner action |
|---|---|
| `config/doubles_stroke_evaluation_manifest.json` (and the contact manifest) | write it from adjudicated labels; freeze it before held-out results |
| footage | first-party singles and **four-player doubles**, each with a rights declaration, participant consent and a `RIGHTS_CLEARED` decision |
| people | two blind annotators and an adjudicator, registered and granted |
| hitter-identity labels | adopt protocol v3 (`contact_hitter_label/1`, the annotator draws the hitter's box) |
| stroke labels | in the evaluated classifier's taxonomy. For a model trained here, the nine-class contract (PROPOSED) |
| acceptance thresholds | for hitter attribution and stroke accuracy (`config/doubles_stroke_acceptance_criteria.json`), set before results |
| a classifier | singles: a verified checkpoint; doubles: a validated four-player model (none exists) |

### 15.9 Singles and doubles metrics

**None.** The evaluation is `BLOCKED`, and no number was computed on real data.

The evaluation code is tested on synthetic events (tests 25–27). It covers:

- hit precision / recall / missed / duplicate rates;
- timing;
- hitter accuracy across four players, with coverage;
- stroke accuracy given the right hitter;
- the end-to-end rate;
- per-class P / R / F1, macro-F1 and confusion;
- abstention;
- strata by condition (occlusion, crossing, missing pose, shuttle gap, front / rear court, track-id change, invalid geometry, overlapping events), by track, by side and by class;
- the nearest-wrist baseline.

### 15.10 Performance

`outputs/stroke_classification/doubles/benchmark.json`, rerun on the round-2 code, synthetic, CPU, under tracemalloc:

| frames | evidence build | per event, median | heap peak |
|---|---|---|---|
| 900 | 0.11 ms/frame | 8.6 ms | 2.0 MB |
| 2,700 | 0.09 ms/frame | 8.5 ms | 2.6 MB |
| 9,000 | 0.09 ms/frame | 8.4 ms | 8.0 MB |

- **Model-load time, VRAM, GPU behaviour:** not applicable. There is no doubles model, and CUDA is never touched (test 18).
- **Failure recovery:** a backend that raises on load gives `LOAD_FAILED`, and events become `model_unavailable` (test 4). A non-finite backend score becomes a per-event `error` (test 15). A raising backend is caught in `classify_stroke`, and a raising attribution in `predict_event`; both become a status and a reason, never an exception into the caller.
- **The singles BST cost,** if ever enabled, is in `BST_STROKE_CLASSIFIER_INTEGRATION.md` §8.

### 15.11 Known issues and blockers

| # | item | kind |
|---|---|---|
| 1 | no four-player stroke classifier with verifiable, licensed weights | **blocker** |
| 2 | no authorised labelled singles or doubles dataset; no hitter-identity labels; no attribution / stroke thresholds | **blocker** (owner) |
| 3 | training is not authorised; the governance prerequisites are unmet (feasibility report §9) | **blocker** (owner) |
| 4 | the attribution rule is untuned and of low coverage; accuracy unmeasured | limitation |
| 5 | contact events are unvalidated | inherited |

### 15.12 Exact next steps toward release

1. **Owner:** decide to pursue in-house training; register the reviewers; adopt protocol v3; approve the nine-class contract and the minimums.
2. **Footage:** collect consented, rights-cleared singles and four-player doubles. Record a rights decision per video.
3. **Labels:** two blind passes plus adjudication. Hits, hitter boxes, nine-class strokes and conditions.
4. **Freeze:** write and freeze `config/doubles_stroke_evaluation_manifest.json` and the acceptance criteria, before held-out labels are seen.
5. **Train** under the training gate (option A via C, feasibility report §4). Register the checkpoint with its hash, terms and approval.
6. **Evaluate once** on the held-out set: `scripts/doubles_stroke_offline_evaluation.py`, singles and doubles separately, against the baselines.
7. **Only if the frozen criteria pass:** `VALIDATED_DISABLED`. Enabling needs the owner's separate approval.

### 15.13 Production remains disabled

| check | state |
|---|---|
| `config/doubles_stroke_classification.json` | `enabled: false`, `classifier_backend: null`; unchanged this round |
| BST config | disabled, no checkpoint |
| rollout | `LEGACY_ALL_OFF` |
| release state | `INTEGRATED_DISABLED` |
| consumers | no consumer imports the layer (test 22, BST test 32) |

### 15.14 Final status

**`BLOCKED`.**

- The doubles layer, the evaluation manifest and gate, and the feasibility plan are implemented, tested (29 / 29, mutations 28 / 28) and disabled.
- Stroke classification for any of the four players is **not** claimed:
  - no compatible, verifiable, licensed model exists;
  - no authorised, labelled doubles data exists to validate one.


---

## 16. Round 3 (2026-10-12, evening): the four-player production brief

**Status: still `BLOCKED`.** This round's deliverables are separate reports. Sections 1–15 above stand.

| report | content |
|---|---|
| `FOUR_PLAYER_STROKE_MODEL_AUDIT.md` | the ten requested sources plus earlier ones, each pinned (commit / revision); H / S / I / D4 kept apart; ranking; **no eligible model**. The S² Doubles Dataset is the best label-design reference (hitter A–D + stroke), but it is broadcast and unlicensed |
| `FOUR_PLAYER_STROKE_IMPLEMENTATION.md` | contract v3; `player_sequence` + `FourPlayerBuffers`; rights gate; acceptance criteria (`PROPOSED`); write-attempt audit; files, backups, tests, regression |
| `FOUR_PLAYER_STROKE_EVALUATION.md` | `NOT_EVALUATED`; the gate's exact blockers; what the harness will report; what data is missing |
| `FOUR_PLAYER_STROKE_TRAINING_PLAN.md` | eligibility checks, label fields, player-to-track mapping validation, match splits, class imbalance, reproducible config |

## Correction (2026-10-12): one hash in the checkpoint table

**The `…/checkpoint` row of the hash table above is wrong.** It records 65 bytes and sha256 `789cf338…`: the file as Git checked it out on Windows, with line endings converted. The repository's file at commit `7dad97e2da86332158319451ec5c2ab1a1f4a289` is **63 bytes**, sha256 `209669ac4e04a9f8b82ff8b50eeda054b7a9773955caf50b93c24299fab29dca`.

The other three rows are binary files; their hashes are unchanged and correct. Details: `BADMINTON_HIT_DETECTION_AUDIT.md` (Correction) and `FOUR_PLAYER_DATA_INVENTORY.md`.
