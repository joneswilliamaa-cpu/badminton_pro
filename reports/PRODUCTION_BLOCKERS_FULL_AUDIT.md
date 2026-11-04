# PRODUCTION BLOCKERS — FULL AUDIT 2026-10-08

**READ-ONLY audit.** No source, config, test, model, dataset or schema was modified.

> **Filename note.** The audit brief asked for `reports/PRODUCTION_BLOCKERS.md`. That file
> **already exists** and contains a prior, still-valid blocker analysis. Overwriting it would
> have destroyed evidence, which the audit's own rules forbid. This document is therefore
> written alongside it. `reports/PRODUCTION_BLOCKERS.md` is **unmodified**; its BLOCKER 1
> (stroke taxonomy) and BLOCKER 2 (BFMD licence) are independently confirmed below as
> **B-02/B-03** and **B-04/B-05**.

**Ranking:** P0 cannot safely deploy · P1 major correctness/reliability · P2 important gap ·
P3 improvement · P4 nice-to-have.

**Counts: P0 = 9 · P1 = 17 · P2 = 14 · P3 = 8**

---

# P0 — CANNOT SAFELY DEPLOY

## B-01 · The production code and configuration are not in version control

| | |
|---|---|
| **Files** | `config/player_identity.yaml`, `src/identity/**` (16 files), `src/components/player_identity.py`, `src/components/kinematic_validity.py`, `src/features/**`, `src/stroke/**`, `src/stroke_temporal/**`, `src/stroke_decision/**`, `src/contact/**`, `src/rally/**`, `src/governance/**`, `src/external_validation/**`, `streamlit_app/services/contact_stroke_service.py`, `streamlit_app/dashboard/views/contact_stroke.py`, `config/stroke_taxonomy.production.json`, `config/temporal_stroke_classifier.json`, `models/`, `reports/`, `artifacts/`, ~160 `scripts/*.py`, ~70 `test_*.py` |
| **Component** | Version control / release engineering |
| **Problem** | `git status --porcelain` shows **41 modified tracked files** and **several hundred untracked paths**, including the file that defines production identity mode and the service that serves stroke labels to users. Git HEAD is `bb4363a1`, dated **Mon 14 Sep 2026** — three weeks stale. |
| **Evidence** | `git status --porcelain`; `git log -1 --format='%H %ad %s'` |
| **Impact** | There is **no code rollback point** for identity, stroke serving, the production taxonomy or the UI. A bad edit cannot be reverted. Two machines cannot be shown to run the same code. No audit trail exists for who changed a threshold or when. Every provenance claim in `reports/` that cites a code sha256 is pinned to a file that git does not track. |
| **Reproduce** | `cd e:\badmitnton && git status --porcelain && git log -1` |
| **Recommended fix** | Commit the production tree. Add `.gitignore` entries for `outputs/`, `dataset/`, `*.mp4`, `*.pth`, `*.pt`, `.venv*` and use a model registry or LFS for checkpoints. Tag a release. **Do not commit `dataset/BFMD_data/videos*` — see B-05.** |
| **Validation required** | `git status` clean except intentional ignores; fresh clone + checkout reproduces the identity resolution byte-for-byte against `outputs/player_identity_benchmark/production_reproduce*.json` |
| **Rollback consideration** | This blocker *is* the absence of rollback. Fixing it is the precondition for every other rollback plan. |

## B-02 · A REJECTED, taxonomy-incompatible stroke checkpoint is served to users

| | |
|---|---|
| **Files** | `streamlit_app/services/contact_stroke_service.py:65` (`STROKE_CHECKPOINT`), `:212` (load); `outputs/stroke_models/BFMD_offline_tcn.pt`; `production_model_manifest.json`; `config/stroke_taxonomy.production.json` |
| **Component** | Stroke recognition (display-time) |
| **Problem** | The production contract declares **9** classes. The served checkpoint emits **12**. It **cannot emit High Serve or Low Serve** (2 of 9 required), and it **can emit 5 labels the contract names as "must never be mapped in"**: `block`, `net_kill`, `press`, `push`, `serve`. `block` is **class index 0 with 919 training instances — more support than `clear` (606) — and is the most frequent label on real footage.** |
| **Evidence** | `production_model_manifest.json` → `currently_served_checkpoint.production_status: "REJECTED"`, `rejection_reason: "checkpoint taxonomy incompatible with production 9-class taxonomy"`, and verbatim: *"This 12-class checkpoint is REJECTED for the 9-class contract and **is still what the dashboard serves**."* SHA256 verified on disk: `cb4b12b2…5317d9`, matches the manifest. `config/stroke_taxonomy.production.json` → `status: "DECLARED_NOT_YET_SATISFIED_BY_ANY_CHECKPOINT"`. |
| **Impact** | Users are shown stroke names from a model governance has already rejected. The most common output is a label the product does not claim to support. Two advertised classes can never appear. |
| **Reproduce** | Run any analysis, open **Performance → Stroke analysis**. Compare the rendered names to `config/stroke_taxonomy.production.json`. Call `stroke_display_taxonomy.coverage()` → verdict `CHECKPOINT_TAXONOMY_MISMATCH`. |
| **Recommended fix** | Short term: stop presenting stroke names as a product capability — demote to a clearly-labelled research view, or withhold entirely. Long term: train on the approved taxonomy. **Do not** rename `block`, and **do not** split `serve` on shuttle height (both prohibited by name). |
| **Validation required** | A checkpoint whose class list equals the 9 approved names, with a held-out per-class test report. |
| **Rollback consideration** | Hiding the UI section is reversible and requires no re-run of perception. |

## B-03 · No held-out test metric exists for any stroke model

| | |
|---|---|
| **Files** | `reports/stroke_test_metrics.json`; `reports/stroke_unseen_match_metrics.json`; `outputs/stroke_models/BFMD_offline_training_report.json`; `STROKE_CLASSIFICATION_STATUS.json` |
| **Component** | Stroke recognition (evaluation) |
| **Problem** | `reports/stroke_test_metrics.json` is `status: "NOT_ESTABLISHED"` with `macro_f1: null`, `weighted_f1: null`, `confusion_matrix: null`, and all nine per-class entries `null`. The served model's own report says **`test_partition_read: false`**. Its only accuracy figure is a **validation** macro-F1 of **0.600166** / accuracy 0.678612, on **2 validation videos**. |
| **Evidence** | `"test_set_touched": false`; `"note": "The test split EXISTS and is disjoint by match … but has never been evaluated against, because there is no model to evaluate."` `STROKE_CLASSIFICATION_STATUS.json`: `TEST_PARTITION_READS: 0`, `gates_passed: 0 of 10`. |
| **Impact** | There is **no number that bounds stroke accuracy on unseen footage**. Per-class validation F1 for three required classes is 0.39–0.48 (Clear, Drop, Drive). `flick_serve` has **1** validation sample, reported F1 1.000 — meaningless. |
| **Reproduce** | `Get-Content reports\stroke_test_metrics.json` |
| **Recommended fix** | Do not evaluate on the test split until a candidate is frozen — the split's untouched state is an asset. Train a 9-class candidate, then score **once**. |
| **Validation required** | Per-class precision/recall/F1 + confusion matrix on the match-disjoint test split, plus an unseen-match run. |
| **Rollback consideration** | None — evaluation is additive. |

## B-04 · BFMD licence is `LICENSE_BLOCKED` and both served checkpoints are fitted on it

| | |
|---|---|
| **Files** | `reports/bfmd_rights_assessment.md`; `reports/production_data_provenance.md`; `outputs/stroke_models/BFMD_offline_tcn.pt`; `outputs/contact_models/contact_offline_h15_tcn_E_full.pt`; `production_model_manifest.json` |
| **Component** | Legal / ML supply chain |
| **Problem** | The BFMD dataset page states verbatim: *"The dataset is provided **solely for non-commercial academic research and must not be redistributed**"*; *"The authors **do not own the rights** to the videos used in this dataset. **All video content belongs to BWF TV**"*; *"intended for **academic research purposes only**."* Filesystem search of `dataset/BFMD_data/**` for `*licen*`, `*copyright*`, `*terms*` returns **zero matches**. |
| **Evidence** | `reports/bfmd_rights_assessment.md`: *"Final status for our intended use: `LICENSE_BLOCKED`"*, *"The dataset's own terms: `RESTRICTED_TO_RESEARCH`"*. `production_model_manifest.json`: `license_status: "UNRESOLVED"`, `redistribution_status: "NOT_PERMITTED_PENDING_DETERMINATION"`. |
| **Impact** | **Commercial deployment of the current stroke and contact capability is legally blocked.** These are the two checkpoints the dashboard serves. |
| **Reproduce** | Read the assessment; verify `dataset/BFMD_data/` has no licence file. |
| **Recommended fix** | Either obtain a rights grant from BWF and the BFMD authors, or retrain both models on licence-clear data (the four Roboflow CC BY 4.0 corpora + first-party footage under `config/first_party_recording_consent.json`). **This is a legal decision requiring qualified human review, not an engineering one.** |
| **Validation required** | Written rights grant, or a provenance chain showing no BFMD-derived weights ship. |
| **Rollback consideration** | Removing the checkpoints disables the stroke/contact UI but does not affect perception, identity or movement analytics. |

## B-05 · 14.94 GB of BWF broadcast video is in-tree with no packaging exclusion mechanism

| | |
|---|---|
| **Files** | `dataset/BFMD_data/videos` (8.2 GB, 12 files), `dataset/BFMD_data/videos_doubles` (4.2 GB, 7 files) |
| **Component** | Legal / packaging |
| **Problem** | 19 **real files** (`islink()` false on all), 30 fps 1280×720, `channel = BWF TV` on all 19 rows of `Badminton_video_list.csv`. Protected **only** by `.gitignore`. There is **no `Dockerfile`, `.dockerignore`, `MANIFEST.in`, `setup.py` or `pyproject.toml`** anywhere in the repository. |
| **Evidence** | `reports/bfmd_rights_assessment.md` E5/E6; existence tests all **ABSENT**; `reports/PRODUCTION_BLOCKERS.md` BLOCKER 2: *"`.gitignore` does not govern `tar`, `COPY`, or an installer."* |
| **Impact** | **The first packaging step that copies the working tree ships 14.94 GB of copyrighted broadcast footage.** |
| **Reproduce** | `Get-ChildItem dataset\BFMD_data\videos* -Recurse -File \| Measure-Object Length -Sum` |
| **Recommended fix** | Move the corpus **outside** the repository root to an explicitly-referenced external path. Add a `.dockerignore`/`MANIFEST.in` when packaging is introduced. Add a pre-package assertion that no `*.mp4` exists under the tree. |
| **Validation required** | A packaging dry-run manifest containing zero video files. |
| **Rollback consideration** | Moving data requires updating dataset paths in `src/stroke/` and `bfmd_training/`; reversible. |

## B-06 · No deployment artefact, no dependency manifest, no CI

| | |
|---|---|
| **Files** | ABSENT: `requirements.txt`, `pyproject.toml`, `setup.py`, `setup.cfg`, `environment.yml`, `Dockerfile`, `docker-compose.yml`, `.github/`, `.gitlab-ci.yml`, `.pre-commit-config.yaml`, `Makefile`, `pytest.ini`, `tox.ini`, `.flake8`, `.ruff.toml`, `mypy.ini` |
| **Component** | Deployment / CI/CD |
| **Problem** | Nothing describes how to build this environment. Four in-tree virtualenvs (`.venv313`, `.venv-bench`, `.venv-gui`, and `.venv-bench`'s own) with no manifest saying which is authoritative. pytest reports `inifile: None`. |
| **Evidence** | direct existence test of all 16 paths; `pytest … → inifile: None, rootdir: E:\badmitnton` |
| **Impact** | **A fresh machine cannot reproduce production.** There is no gate preventing broken code from reaching users — no lint, no type check, no test gate, no security scan, no dependency scan, no deployment gate, no rollback automation. The only recorded environment is a line in a training report: Python 3.13.14, torch 2.13.0+cu126, RTX 3060. |
| **Reproduce** | attempt a clean install from the repository; no instruction exists |
| **Recommended fix** | Add a pinned `requirements.txt` (exact `==` versions), a `pyproject.toml`, a `pytest.ini` with the test paths and a timeout plugin, and a CI workflow running lint + the test suite + a secret scan. Containerise with a `.dockerignore` that excludes `dataset/`, `outputs/`, `.venv*`. |
| **Validation required** | A clean-machine build that reproduces a stored analysis. |
| **Rollback consideration** | None — purely additive. |

## B-07 · No human ground truth anywhere; `ground_truth_hash` is null

| | |
|---|---|
| **Files** | `PROJECT_GROUND_TRUTH_STATUS.json`; `outputs/player_identity_benchmark/PRODUCTION_READINESS.json`; `config/unified_pipeline.yaml` (contact + rally blocks) |
| **Component** | Ground truth / validation |
| **Problem** | Stroke: `ANNOTATION_COMPLETED: 0`, `DOUBLE_ANNOTATED: 0`, `APPROVED_GROUND_TRUTH: 0`, `eligible_reviewers: 0`, `first_failing_gate: "HUMAN_ANNOTATED"`, inter-rater `MEASURABLE: false`, `INTER_RATER_POLICY_NOT_APPROVED` with **all 7 required fields missing**. Identity: `FROZEN_HUMAN_PLAYER_IDENTITY.json` **`exists: false`**, `labels_in_use: "MODEL_MADE"`, `hashes.ground_truth: null`. Contact: *"there is NO contact/hit ground truth anywhere in this repository."* Rally: *"no rally ground truth exists anywhere in this repository."* |
| **Evidence** | the four files above |
| **Impact** | **`GROUND_TRUTH_NOT_READY`.** Nothing downstream of perception can be called validated. Every identity metric is scored against model-made labels. |
| **Reproduce** | read the four files |
| **Recommended fix** | Register ≥2 eligible domain reviewers; approve an inter-rater policy with all 7 fields; fix B-08; annotate; freeze with a SHA256. |
| **Validation required** | A frozen GT file with reviewer ids, annotation version, resolutions and a reproducible sha256. |
| **Rollback consideration** | None. |

## B-08 · Blind review is not blind — last-write-wins across reviewers (F-ANN-1)

| | |
|---|---|
| **Files** | `src/external_validation/annotation.py` (sha256 `33b00580…`), `src/external_validation/common.py` (sha256 `d345e998…`) |
| **Component** | Ground-truth infrastructure |
| **Problem** | Verbatim from `PRODUCTION_READINESS.json` gate 25: *"the store is **last-write-wins across reviewers** and the app shows **everyone's labels as 'Your labels so far'**."* Gate 21 adds: *"the annotation store keeps the **latest record per event ACROSS reviewers** … so **a second reviewer would not be independent**."* |
| **Evidence** | gates 21 and 25, both `BLOCKED`. Against the audit's §9 requirements: Reviewer A↔B isolation **FAIL**; immutable submissions **FAIL**; independent sessions **FAIL**; adjudication **ABSENT**; `ground_truth_hash` **ABSENT**; no-last-write-wins **FAIL**. |
| **Impact** | Any inter-rater agreement measured on this store would be **contaminated by construction**. The repository correctly refuses to compute one (`NOT_MEASURABLE — never 1.0, and never fabricated`), but the infrastructure cannot produce valid GT until it is fixed. |
| **Reproduce** | inspect the annotation store write path; two reviewers annotating the same event |
| **Recommended fix** | Make submissions append-only and keyed by `(event_id, reviewer_id)`. Scope the "your labels" view to the current reviewer. Add an explicit adjudication record and a freeze step emitting a SHA256. Both files are a frozen contract, so this needs a versioned successor rather than an edit. |
| **Validation required** | A test proving Reviewer B's session cannot read Reviewer A's label, and that a second write does not overwrite a first. |
| **Rollback consideration** | The contract files are sha256-pinned in the readiness record; a successor must be versioned. |

## B-09 · Production runs in experimental mode with nine uncalibrated layers

| | |
|---|---|
| **Files** | `scripts/analyse_video.py:200,225`; `src/experimental_full_stack.py:661-691` (`build_production_config`), `:368-416` (`expand_experimental_config`), `:147-162` (`DOWNSTREAM_LAYERS`), `DECLARED_PARAMETERS`; `src/unified_pipeline.py:281-285` |
| **Component** | Pipeline configuration |
| **Problem** | The shipped `config/unified_pipeline.yaml` has every downstream layer `enabled: false` with calibrated values `null`. **That file is not what runs.** `build_production_config` deep-merges `DECLARED_PARAMETERS` — self-labelled `DECLARED_FOR_MEASUREMENT_NOT_CALIBRATED`, with the comment *"EVERY VALUE HERE IS DECLARED FOR MEASUREMENT AND NONE IS CALIBRATED"* — into all nine layers and sets `pipeline_mode = "experimental_full_stack"`. |
| **Evidence** | `LAYER_SEMANTIC_STATUS` marks **all nine** `NOT_VALIDATED`. `self.experimental` is True on every dashboard run. Acknowledged in-repo at `scripts/probe_bfmd_features.py:45-53` and `src/tests/test_bfmd_bridge.py:597-601`: *"That file is a BASE: analyse_video.py expands it through build_production_config."* |
| **Impact** | Contact candidates, contact events, attribution, shot features, shot classification, rally segmentation and match analytics are all produced in production by **parameters nobody validated**. The honest labelling (`NOT_VALIDATED` everywhere) prevents misrepresentation but does not make the output usable. Reading `config/unified_pipeline.yaml` to understand production behaviour is **misleading**, which is itself an audit hazard. |
| **Reproduce** | `cfg = EFS.build_production_config(yaml.safe_load(open("config/unified_pipeline.yaml")))` then inspect `cfg["pipeline_mode"]` and `cfg["contact_detection"]` |
| **Recommended fix** | Either (a) write the declared parameters into a **separate, named, version-controlled production config** so the file on disk is the file that runs, or (b) disable the uncalibrated layers in production until calibrated. Option (a) is lower-risk and preserves current behaviour. |
| **Validation required** | A test asserting the resolved production config equals a checked-in file, hashed. |
| **Rollback consideration** | `full_stack_rollback: true` already exists (`apply_rollback`, `src/experimental_full_stack.py`) and disables all nine `enabled` flags before resolution. **This is a genuine, one-directional, low-risk rollback switch** — but it is not wired to any operator control. |

---

# P1 — MAJOR CORRECTNESS / RELIABILITY

## B-10 · `torch.load(..., weights_only=False)` on both served checkpoints

**Files:** `src/stroke/stroke_inference.py:268`, `src/contact/detect.py:381` (also
`src/stroke/evaluate.py:84` offline).
**Problem:** arbitrary code execution on checkpoint load. Both are reached from
`contact_stroke_service.load_models()` inside the Streamlit process.
**Evidence:** Most other loaders in the repo correctly use `weights_only=True`
(`src/stroke_temporal/classifier.py:130` even comments *"correct outcome rather than
unpickling arbitrary code to be helpful"*; also `stroke_multimodal/inference.py:87`,
`export.py:63`, `training.py:285`, `stroke_alternatives/prototype.py:230`,
`scripts/validate_stroke_checkpoint.py:58`). **The two exceptions are exactly the two
checkpoints production serves.**
**Impact:** a swapped or tampered `.pt` executes code with the dashboard's privileges.
**Fix:** `weights_only=True`, plus SHA256 verification at load against a signed manifest.
**Validation:** load succeeds on the real checkpoints; a tampered file is rejected.

## B-11 · No checkpoint digest is verified at load

**Files:** `src/stroke/stroke_inference.py::StrokeClassifier.load`; `src/contact/detect.py`;
`src/components/detectors.py`; `production_model_manifest.json`
(`runtime_loads_from_manifest: false`).
**Problem:** `StrokeClassifier.load` checks `expect_mode` and `expect_dataset` but **not the
digest**, although the manifest records `cb4b12b2…`. Person/racket/shuttle/court checkpoints
have **no recorded SHA256 anywhere**.
**Impact:** silent model substitution is undetectable; no result can be tied to a weight file.
**Fix:** manifest-driven loading with mandatory digest check.

## B-12 · Dashboard has no authentication or authorization

**Files:** `streamlit_app/app.py`, `streamlit_app/dashboard/app.py`, `run_dashboard.py`,
`run_coach_dashboard.py`, `.streamlit/config.toml`.
**Problem:** no login, no session isolation between users, no tenant isolation, no admin
gating. Any process on the host can start analyses, read every stored analysis, and reach the
annotation apps.
**Mitigation present:** `.streamlit/config.toml` binds **`127.0.0.1`** only, with a comment
explaining the choice, and `gatherUsageStats = false`. Streamlit `maxUploadSize 2048` matches
`dashboard_config.yaml` (asserted by a test).
**Impact:** acceptable for single-operator local use; **unacceptable for any multi-user or
hosted deployment**, which is what "commercial" implies.
**Fix:** put it behind an authenticating reverse proxy, or add real auth + per-user storage
scoping, before any non-loopback exposure.

## B-13 · `session_id` is derived from the filename alone → silent overwrite

**Files:** `scripts/analyse_video.py:203`
`session_id = "upload_" + SR.digest({"p": os.path.basename(a.video)}, 10)`.
**Problem:** `--start` and `--seconds` are **not** in the digest. Two segments of the same
video, or two different uploads with the same basename, collide.
**Evidence:** flagged in-repo twice — `scripts/player_identity_perceive.py:7-11` (*"analyse_video
names its session from the video's FILENAME alone, so a second segment of a video already
analysed would overwrite that analysis"*) and `scripts/build_bfmd_candidates.py:186-191`.
**Impact:** **silent data loss and silent result substitution.** A user analysing minutes 0-60
then 60-120 of `match.mp4` overwrites the first result, and the UI shows the second under the
first's identity.
**Fix:** include content hash + start + seconds in the digest, or refuse to overwrite.

## B-14 · Doubles persistent identity is weak and over-counts players

**Files:** `outputs/player_identity_benchmark/PRODUCTION_READINESS.json` gates 09, 10, 13, 16.
**Problem:** on the development doubles clip `upload_85833c4c32`: **IDF1 0.4089, precision
0.6183, recall 0.3054, and 7 predicted participants for 4 players.** Held-out doubles
compilation: IDF1 0.4541.
**Impact:** on doubles, two thirds of observations are not attributed to the right persistent
player. Any per-player analytic on doubles is unreliable.
**Mitigation present:** the UI reports per-COURT-HALF rather than per-person on doubles and on
undetermined format, and says so.
**Fix:** do not sell per-player doubles analytics. Pursue approved ReID or legible jersey
evidence; **do not relax identity thresholds.**

## B-15 · Four same-team false merges persist, accepted only because no limit is approved

**Files:** `PRODUCTION_READINESS.json` gate 06.
**Problem:** `upload_85833c4c32`: candidate 4, V5.1 4. Gate criterion is *"same-team merges ≤
V5.1 on every labelled clip (**no approved limit exists, so the baseline is the limit**)"*.
**Impact:** a false merge credits one player's movement and events to another. Four on one
clip is a real correctness defect, not a rounding issue.
**Fix:** declare an approved same-team merge budget and measure against it.

## B-16 · No camera-cut identity recovery in production

**Files:** `config/unified_pipeline.yaml` `identity.cross_shot`, `identity.across_shot_boundary`.
**Problem:** `cross_shot.enabled: false` with `max_gap_frames`, `court_distance_threshold_m`,
`ambiguity_margin` **all `null`** — because the mined corpus (89 candidates, 56 sampled, 42
labelled) contains **ZERO confirmed SAME_PLAYER episodes** and comes from **one video**.
Measured: different-team median 4.81 m (n=27) vs same-team 3.38 m (n=15), distributions
overlapping across almost their whole range; a **confirmed different-player pair sits at
0.72 m**.
**Impact:** *"a full broadcast fragments into many identities."* 35 % of track births are
within 12 frames of a cut.
**Fix:** collect a cross-shot corpus with real positives. Keep `enabled: true` + null a hard
`ConfigError`.

## B-17 · TrackPurity precision 0.19–0.26; splitting measured unaffordable

**Files:** `src/identity/track_purity.py`; `PRODUCTION_READINESS.json` gate 02;
`outputs/player_identity_benchmark/purity_probe*.json`.
**Problem:** per clip — `heldout_compilation_560` recall 0.50 / precision **0.2632**;
`upload_85833c4c32` recall 0.3571 / precision **0.1923**; `heldout_ashith_1000` precision
**0.0**. At best observed precision 0.385 it makes **8 spurious cuts to catch 5 of 30 real
changes**; recall 0.73 costs **158 spurious cuts** on a clip with 25 tracks.
**Mitigation present:** `purity.split: false` — purity scores and withholds privileges instead
of cutting. **This is the correct response.**
**Impact:** impure tracks remain impure; containment, not cure.

## B-18 · Racket-head shuttle confounder is unguarded in production

**Files:** `config/unified_pipeline.yaml` `shuttle_validity` (disabled, 3 nulls) and
`contact_detection.confounder_guard` (enabled, `containment_min: null`,
`max_relative_motion_norm: null`).
**Problem:** **169 of 2384 shuttle detections (7.1 %) have their centre INSIDE a racket box.**
The resulting geometry — containment 1.0, gap 0.0 — is **identical to a genuine contact**.
Measured: 5 false associations on the association dev split were **all one incident of this
kind, all scoring exactly 1.0**.
**Impact:** false contacts and false shot features in production, with no signal distinguishing
them.
**Why unfixed (honestly):** the confounder class is labelled on ONE clip, substantially ONE
incident; only 5 of 8 labelled confounders carry the needed motion evidence; the **frozen test
contains ZERO labelled racket confounders**; one labelled confounder in the tuning incident
scores 0.0145.
**Fix:** label racket confounders across multiple clips, then calibrate the guard.

## B-19 · `shot_boundary` failure silently makes a real cut invisible

**Files:** `src/unified_pipeline.py:672-675`, fallback `(False, 0.0)`.
**Problem:** the tracker needs the cut to strand tracks and block recovery across it. On
failure it is told *no cut happened*, so tracks are carried across a real cut — the exact
condition that produces an ID switch.
**Impact:** silent identity corruption rather than a visible degradation.
**Fix:** on `shot_boundary` failure, treat the frame as a boundary (fail-safe), or mark the
frame's identity output `UNCERTAIN`.

## B-20 · `S.validate` is outside `_guard` — a schema violation destroys the whole analysis

**Files:** `src/unified_pipeline.py:885`; `streamlit_app/services/pipeline_service.py:401-403`.
**Problem:** every other component call goes through `_guard`. A `SchemaError` on frame N
propagates out of `_process_one` → `run()` → kills the subprocess. The user sees
`PIPELINE_FAILED exit <code>; no result record` and **loses hours of completed work**.
**Impact:** at ~3.1 FPS, a failure at minute 50 of a 60-minute video discards ~2.7 h of GPU
time with no partial output.
**Fix:** write records incrementally (already done) and on `SchemaError` record the frame as
refused, continue, and report the count — the same discipline already used for the aggregate
records (`REFUSED_BY_SCHEMA` stubs).

## B-21 · No MOT metric has ever been computed

**Files:** `PLAYER_TRACKING_PRODUCTION_REPORT.md` §11.
**Problem:** *"No ground-truth track IDs exist for this footage, so MOTA / IDF1 / HOTA are not
[computed]."* The headline *"0 confirmed in-play ID switches"* rests on **manual inspection of
two clips**.
**Impact:** tracking quality is unbounded on unseen footage.
**Fix:** annotate track ids on a held-out clip; compute MOTA/IDF1/HOTA/IDSW/Frag.

## B-22 · Court homography validates on only ~2 % of real broadcast badminton frames

**Files:** `COURT_PRODUCTION_VALIDATION_REPORT.md`; `config/unified_pipeline.yaml`
`player_performance_analytics.domain_declaration`.
**Problem:** court validity was measured as a sport discriminator and **failed** — 1 % on
football, **2 % on real 1080p broadcast badminton (`video1_kff`)**.
**Impact:** every court-metre metric (distance m, court speed m/s, coverage, heatmap) is
unavailable or extremely thin on exactly the footage a commercial user is most likely to
upload. The court model itself is accurate **when it validates** (median 5.9–7.2 cm).
**Fix:** measure and publish per-footage-class validation rates; set user expectations, or
improve broadcast-framing court detection.

## B-23 · Uncalibrated classifier confidence shown as "Mean conf."

**Files:** `streamlit_app/dashboard/views/performance.py` `_stroke_analysis`.
**Problem:** a raw softmax confidence is rendered as a table column with no statement that it
is uncalibrated, on a page where stroke classification is `NOT_VALIDATED`. No calibration
(temperature/Platt/isotonic) is applied in the served path; `confidence_thresholds` is `null`
repo-wide.
**Impact:** readers treat a confidence column as a reliability estimate.
**Fix:** remove the column, or relabel it *"raw model score (uncalibrated)"*.

## B-24 · Unvalidated prediction counts rendered in measured-looking metric cards

**Files:** `streamlit_app/dashboard/views/performance.py` `_match_summary`,
`_player_performance`, `_rally_performance`.
**Problem:** "Contacts", "Strokes", "Rallies", "Mean strokes / rally" use the same
`MC.html(..., available=True)` chrome as "Frames analysed", with **no per-card evidence
badge**, while the repository has a perfectly good badge system
(`services/evidence_service.BADGES`).
**Impact:** NOT_VALIDATED output is visually indistinguishable from MEASURED output on the main
summary page.
**Fix:** apply the existing `evidence_service` badge per card.

## B-25 · Implausible measurements are flagged but still displayed as measurements

**Files:** `streamlit_app/services/measurement_plausibility.py:4-14,43`;
`streamlit_app/services/ai_coach/insight_rules.py`.
**Problem:** `peak_court_speed_mps` reached **414.53 m/s (~1,492 km/h)** and the reader *"was
told 'The highest measured court speed was 414.53 m/s' in the same flat voice as every other
number."* The remediation **flags but does not clamp** (`HUMAN_SPRINT_RECORD_MPS = 12.42`).
**Impact:** residual risk that a surface rendering peak speed does not route through
`PLAUS.assess`. I did not verify every chart.
**Fix:** audit every peak-speed render path; or route the value through a single accessor that
cannot return an unflagged implausible number.

## B-26 · Pose wrists are the weakest joint and the most badminton-critical

**Files:** `POSE_ACCURACY_VALIDATION_REPORT.md`; `src/components/pose_quality.py`
`ALWAYS_RESTRICTED`.
**Problem:** wrist PCK@0.10 **0.736 (L) / 0.783 (R)**, p90 error **71.2 px**; **~13.5 % of
persons whole-person mirrored** with confidence unable to separate them (0.883 vs 0.895).
**Mitigation present (correct):** `wrist_trajectory` and `shuttle_contact_determination` are
restricted at **every** quality level; `left_right_reliable` must be `false` at the schema
boundary.
**Impact:** a hard capability ceiling — no racket-hand, no technique, no contact-from-pose. And
the stroke feature builder's **racket proxy is exactly the wrist**.
**Fix:** a better pose model, or accept the ceiling and stop planning features that need wrists.

---

# P2 — IMPORTANT PRODUCTION GAPS

| # | Blocker | Files / evidence | Fix |
|---|---|---|---|
| **B-27** | **Reproducibility: no git commit, code hash, config hash, dataset hash, GT hash, dependency versions, Python/torch/CUDA version, GPU name or random seed in any production result.** The manifest records device/fp16/chunk/timings/model metadata only | `src/unified_pipeline.py:544-561`; `scripts/analyse_video.py` result doc | add a provenance block; the machinery exists (`experimental_full_stack.config_digest`, `src/stroke_multimodal/fingerprint.py`) but is not wired into the production result |
| **B-28** | **No structured logging, no request/job ids, no metrics, no tracing** in the production path. Observability is `print`/`@@PROGRESS@@` to stdout, a 400-line in-memory log tail (`pipeline_service`), and first-traceback-only per component | `pipeline_service.py` log buffer; `ComponentFailure.to_dict()` keeps only the **first** error string per component, no stack frames | adopt `logging` with a JSON formatter keyed by `session_id`; retain all tracebacks |
| **B-29** | **No monitoring, no alerting, no health or readiness endpoint, no graceful shutdown** | direct search — ABSENT | add before any hosted deployment |
| **B-30** | **13.8 GB of `outputs/` with no retention, cleanup, backup or deletion mechanism.** `outputs/bfmd_analysis` alone is 7.3 GB; `outputs/uploads` 677 MB; no deletion endpoint for uploaded video | `Get-ChildItem outputs -Recurse` | retention policy + a user-facing delete; required for privacy claims |
| **B-31** | **Two id spaces reconciled by convention.** The `.jsonl` carries `local_track_id`; the result doc carries `player_id`. `contact_stroke_service` reads the **`.jsonl`** and so works in court-half/track space | `src/components/player_identity.py` (post-pass does not rewrite the `.jsonl`) | publish an explicit `track_id → player_id` map alongside the `.jsonl`, or re-emit the records |
| **B-32** | **Contact and stroke events are absent from the stored `.jsonl` and from the annotated video** — they exist only at display time. The `.jsonl` and the UI disagree about what the analysis contains | `contact_stroke_service.py` docstring | persist the display-time events with their provenance |
| **B-33** | **`AnalysisRun` timeout is 3600 s** while throughput is ~3.1 FPS, so **any source longer than ~6 minutes of footage times out** at defaults | `pipeline_service.py:363` `timeout_seconds: float = 3600.0` | scale the timeout from frame count, or chunk long videos with resume |
| **B-34** | **No resume / checkpointing.** An interrupted or killed run loses everything; `stop_analysis` terminates the subprocess with no partial result | `pipeline_service.AnalysisRun.stop()` | persist progress and support resume from the last written frame |
| **B-35** | **24 test modules are not clean**: 19 FAILED + 2 TIMEOUT, 30 individual failures. Includes `test_rally_segmentation.py`, `test_stroke_inference.py`, `test_unseen_video_pipeline.py`, `test_coach_dashboard.py`, `test_dashboard_pillars.py` | `outputs/player_identity_benchmark/production_tests.json` (130 modules, 109 ok, **5844 passed / 30 failed**) | triage; several look like environment/corpus-state assertions rather than logic defects (e.g. `test_06_the_project_corpus_file_count_is_unchanged` reports 26 project files vs a baseline of 20, with 3 BFMD sessions leaked into `outputs/analysis`) |
| **B-36** | **BFMD harness leaks sessions into the production corpus directory.** `test_bfmd_dataset.py::test_05/test_06` report `leaked_sessions: [upload_84103b506e.json, upload_85833c4c32.json, upload_fbc41c248c.json]`, `isolated: False` | same artefact | isolate the BFMD harness output path; a leaked session raises the project's own event and group counts indistinguishably from new data |
| **B-37** | **`racket_association` decision lock says NEEDS_IMPROVEMENT** — precision 0.7333, 4 false associations on 32 held-out episodes, racket-id flip-rate upper bound 0.114 — yet an earlier frozen test reported 9/9 and 0 false associations with Wilson CI [0.70, 1.00]. Correctly shipped disabled | `config/unified_pipeline.yaml` `racket_association`; `PLAYER_RACKET_ATTRIBUTION_MODEL.json` | keep disabled; relabel the earlier "perfect frozen test" wherever it is quoted |
| **B-38** | **CC BY 4.0 attribution required for all four Roboflow datasets and emitted nowhere in the product** | `reports/production_data_provenance.md` §1 | add an attributions page/file |
| **B-39** | **ViTPose licence NOT VERIFIED** | `reports/production_data_provenance.md` §2 | verify before shipping |
| **B-40** | **Legacy `pipeline.py` is a production import** for `as_list/nms/tile_origins/unpack` | `src/components/rfdetr_backend.py:40` | move the helpers into `src/components/` |

---

# P3 — IMPROVEMENTS

| # | Item | Evidence |
|---|---|---|
| **B-41** | ~325 dead files: `infer_video.py`, `pipeline.py::main()`, the appearance-identity cluster (7 modules), `_retired_pages/`, `_superseded/`, ~90 root scripts, ~235 of 241 `scripts/*.py` | import graph |
| **B-42** | **483 root-level `.md`/`.json` governance documents.** Finding the current state of anything requires knowing which of 483 files is authoritative | directory listing |
| **B-43** | `StageCounters.observe` reads downstream status **only** from `experimental_analytics`, so the UI's stage indicators silently report `reached: False` in true `production` mode | `scripts/analyse_video.py:103-112` |
| **B-44** | **`src/tests/` holds 131 test files inside the source package**, while `tests/` holds 36. Two test roots, no `pytest.ini` to reconcile them | directory listing |
| **B-45** | **Four in-tree virtualenvs** with no manifest saying which is authoritative | `.venv313`, `.venv-bench`, `.venv-gui` |
| **B-46** | `pytest-timeout` is not installed, so the suite cannot be bounded; the repo's own harness had to implement a 2400 s budget itself | `--timeout` rejected: *"unrecognized arguments"* |
| **B-47** | **AI Coach hides per-turn provenance** — `views/ai_coach.py` renders `response["sentences"]` on every path, so a model rewrite and a deterministic fallback are indistinguishable to the reader. Page-level labelling exists | `dashboard/views/ai_coach.py` (documented in its own docstring) |
| **B-48** | **No multilingual support** — no gettext/babel/i18n/locale/language selector anywhere | repo-wide search |

---

# Explicitly checked and NOT found (good news)

| Checked | Result |
|---|---|
| Hardcoded secrets, API keys, tokens, passwords, private keys | **NONE FOUND.** No `.env`, `.pem`, `.key`, `credentials*`, `*.p12`. The only API key reference is `ROBOFLOW_API_KEY` read from `os.environ` (`scripts/prepare_roboflow_annotation_batch.py:45,409`) — correct pattern |
| `shell=True` subprocess | none in `src/`, `streamlit_app/`, `scripts/` |
| SQL / Mongo injection | **N/A — there is no database.** Storage is local JSON/JSONL |
| `eval()` / `exec()` on user input | none (matches were function names like `pr_eval`, `coco_eval`, `.eval()` on nn.Module) |
| Unpinned remote model download at runtime | pose revision is **pinned**; LLM is `local_only: true` with `allow_network: true` a hard `ConfigError` |
| Upload path traversal | `_SAFE = re.compile(r"[^A-Za-z0-9._-]+")` sanitises filenames; extension allowlist; 2 GB cap |
| Non-loopback bind | `.streamlit/config.toml` binds `127.0.0.1` with an explaining comment |
| `track_id` used as `player_id` | **not found** — four ids kept distinct, raw tracker records preserved as `track_players` |
| Silent mapping of Block/Push/Net Kill/Press/Serve into approved classes | **not found** — each is explicitly `REJECTED`/`AMBIGUOUS` in `config/stroke_taxonomy_mapping.json`, and derivation of serve subtype from any heuristic is prohibited by name |
| LLM inventing strokes/identity/numbers | **blocked** by `FORBIDDEN_CLAIM_PATTERNS`, a flat id-addressed evidence whitelist, numeric re-verification, and whole-response discard. `player_id` is in `coach_context.FORBIDDEN_KEYS` |
| Cross-video identity leakage | **structurally refused** — `merge_across_videos()` raises `IdentityClaimRefused` |
| `global_player_id` leaking a value | **impossible** — `S.validate` hard-fails a non-null value |
| Fabricated reviewers/approvals/metrics | `STROKE_CLASSIFICATION_STATUS.json` → `"fabricated": {reviewers: 0, approvals: 0, labels: 0, metrics: 0, training_rows: 0, splits_adopted: 0}` |
| Test-set contamination | `test_set_touched: false`; identity final clip `v4_test_compilation_900` **NOT read** |

---

*End of blockers. See `FINAL_PRODUCTION_READINESS_AUDIT.md` for the verdict and scorecard.*
