# FINAL PRODUCTION READINESS AUDIT

# PRODUCTION STATUS: **NOT_READY**

**Audit date:** 2026-10-08 · **Audit mode:** READ-ONLY
**Production identity verified:** `config/player_identity.yaml` → `mode: legacy` — **UNCHANGED**
**Git HEAD:** `bb4363a1748332b85c190694ee6cf3f865ceaac8` (14 Sep 2026), branch `main`
**Production readiness: ~42 %** (weighted, see §Scorecard — not an average; critical failures are not averaged away)

**P0 blockers: 9 · P1: 17 · P2: 14 · P3: 8**

---

## Executive Summary

This is a serious, unusually well-documented engineering project whose **governance is far
ahead of its deployability**. The perception stack is genuinely good: the court model is
validated to 5.9–7.2 cm median error with a decoder bug found and fixed at source rather than
compensated; detector thresholds were promoted on held-out splits with the recall cost stated;
negative results (shuttle temporal filtering, appearance ReID, identity V3) were measured,
failed, and are retained in the repository **with their numbers** and shipped disabled. The
evidence vocabulary — MEASURED / NOT_VALIDATED / UNAVAILABLE / AMBIGUOUS / NOT_MEASURED — is
carried through the schema, the config, the analytics and the LLM layer, and is enforced by
raises rather than documented as a convention. A Kalman prediction cannot be posed, cannot be
identity evidence, and cannot carry a detector confidence. `global_player_id` cannot be
non-null. The AI Coach cannot invent a stroke, a winner or a number. These are not easy
properties to achieve and they were achieved.

The problem is the gap between that discipline and what actually ships.

**Three findings dominate.** First, the production tree is **not in version control** — the
file that defines production identity mode, the service that serves stroke labels, the
production taxonomy, and the entire `src/identity/` and `src/stroke/` trees are untracked,
against a HEAD that is three weeks stale. There is no rollback point, no audit trail, and no
way to show two machines run the same code. Second, the dashboard **serves a stroke checkpoint
that the repository's own manifest marks `REJECTED`**: 12 classes against a declared 9-class
contract, unable to emit High Serve or Low Serve, able to emit five labels the contract names
as "must never be mapped in", with `test_partition_read: false` — no held-out metric exists at
all. Third, that checkpoint and the contact detector beside it are trained on **BFMD, which
the repository classifies `LICENSE_BLOCKED`** ("solely for non-commercial academic research",
video owned by BWF TV), and **14.94 GB of that broadcast footage sits in the tree** with no
packaging-exclusion mechanism because there is no packaging mechanism at all.

A fourth finding is structural and makes the repository harder to audit than it should be:
`config/unified_pipeline.yaml` ships every downstream layer disabled with null thresholds, but
**that file is not what runs**. `scripts/analyse_video.py` expands it through
`build_production_config()`, which force-enables nine layers with parameters self-labelled
`DECLARED_FOR_MEASUREMENT_NOT_CALIBRATED` and sets `pipeline_mode = "experimental_full_stack"`.
Every production run is an experimental run by design. The layers are honestly labelled
`NOT_VALIDATED`, so nothing is *misrepresented* — but reading the config to understand
production behaviour is misleading.

**What is genuinely production-ready:** court detection, the frame schema and its enforced
invariants, the pose quality gate, the ID vocabulary separation, the LLM grounding and
injection defences, and the decisions to keep the shuttle temporal filter and appearance ReID
disabled. **What is not:** stroke recognition, contact detection, rally segmentation, match
analytics, training plans, weakness detection, doubles identity, ground truth, deployment,
CI/CD, observability, reproducibility, and disaster recovery.

Measured throughput is **2.96–3.23 FPS on an RTX 3060** — roughly a tenth of real time — and
the pipeline service's default timeout is 3600 s, so **any source longer than about six minutes
of footage times out at defaults**. The repository states the honest version itself:
`real_time_claim: "NONE"`.

This system is a strong research platform and a credible pre-production prototype. It is not a
commercial product today, and the distance is measured in months of data and legal work, not
weeks of engineering.

---

## Actual Production Path

```
browser (127.0.0.1:8501 / :8502, NO AUTH)
  -> streamlit_app/pages/02_*.py  |  dashboard/views/overview.py
  -> services/pipeline_service.py : start_analysis -> subprocess.Popen (timeout 3600 s)
  -> scripts/analyse_video.py
       session_id = "upload_" + digest(basename)            <-- FILENAME ONLY
       config/unified_pipeline.yaml + configs/tracking.yaml
       EFS.build_production_config()  -> pipeline_mode = experimental_full_stack
                                      -> 9 downstream layers force-enabled, uncalibrated
  -> src/unified_pipeline.py : UnifiedPerceptionPipeline.run()
       per chunk (8 frames, FP16): preprocess -> court -> person -> racket -> shuttle(9-tile)
       per frame, sequential:
         shot_boundary -> tracker+recovery -> player_filter -> continuity_capture
         -> court_record -> court_position -> pose(+quality gate) -> stable_identity
         -> player_records -> racket_objects -> [racket_assoc OFF]
         -> player_racket_attribution -> shuttle(+temporal filter OFF)
         -> [shuttle_validity OFF] -> make_frame_record -> [shuttle_assoc OFF]
         -> contact_candidate -> contact_event_segmentation -> contact_event_attribution
         -> shot_features -> shot_classification(SHOT_CANDIDATE only)
         -> rally_segmentation -> player_performance_analytics -> match_analytics
         -> S.validate()                                      <-- NOT guarded; kills the run
       end of video: flush contact/segmentation/rally -> analytics -> match -> manifest
  -> scripts/analyse_video.py : CPI.resolve_analysis()        <-- PERSISTENT IDENTITY (legacy)
  -> outputs/analysis/<session>.jsonl   (SCHEMA_VERSION "1.0", local_track_id)
     outputs/analysis/<session>.json    (players keyed by player_id)

AT DISPLAY TIME, inside Streamlit, NOT in the pipeline:
  -> services/contact_stroke_service.py
       ContactDetector.load(outputs/contact_models/contact_offline_h15_tcn_E_full.pt)
       StrokeClassifier.load(outputs/stroke_models/BFMD_offline_tcn.pt)   <-- REJECTED, 12-class
       both via torch.load(weights_only=False)
  -> services/ai_coach/coach_service.py -> Qwen2.5-1.5B-Instruct via Ollama localhost:11434
```

---

## Components That Are Truly Production Ready

| Component | Class | Evidence |
|---|---|---|
| **Court detection** | **A** | median court error 7.15 / 5.90 cm; P95 10.67 / 8.40; valid quadrilaterals 98.7 % / 100 %; ordering errors 3 / 0; LOSO 2 folds; decoder window selected on validation only; +2 px bug fixed at source, **no fitted correction applied** |
| **Frame schema + invariants** | **A** | `SCHEMA_VERSION "1.0"`; court-valid ⇔ homography; no court_position without a valid court; no duplicate `local_track_id`; `global_player_id` must be null; predicted ≠ confidence; pose exactly 17 finite keypoints |
| **Pose quality gate** | **A** | decision-locked thresholds, strict load; `left_right_reliable`/`occlusion_measured` must be `false` at the boundary; `wrist_trajectory` + `shuttle_contact_determination` restricted at every level; LOW poses withhold keypoints |
| **ID vocabulary separation** | **A** | gate 01 PASS; 42 tests; five-field contract; `track_players` preserved; verified independently |
| **Shuttle temporal filter (disabled)** | **A** | the disable is the measured correct answer: TP/FP displacement indistinguishable; frozen test F1 0.6754 → 0.6747 |
| **Appearance ReID (disabled)** | **A** | HSV AUC 0.948 beat ResNet-50's 0.885, yet re-running model selection gave ΔSAME-F1 0.0, Δfalse-merges 0 → not promoted |
| **LLM grounding + injection defence** | **A** | flat id-addressed whitelist; `evidence_cell` refuses a value under a non-MEASURED status; 5-stage validator discards whole responses; numeric re-verification; `FORBIDDEN_CLAIM_PATTERNS`; injection refused not sanitised; `BUNDLE_FORBIDDEN_KEYS` |
| **Cross-video identity refusal** | **A** | `merge_across_videos()` raises; `CROSS_VIDEO_RECORD` rejected; `identity_scope: WITHIN_ONE_VIDEO` |
| **Court heatmap** | **A** | raw observations, no smoothing/interpolation, with the consequence stated |
| **Failure isolation (`_guard`)** | **B** | counts + first traceback per component reach the manifest; aggregate records get `REFUSED_BY_SCHEMA` stubs rather than being dropped |
| **Player/racket/shuttle detection** | **B** | thresholds promoted on held-out splits with costs stated; see risks |
| **Tracking mechanism** | **B** | 4→4 IDs per shot, 0 confirmed in-play switches (manual); no MOT metric |
| **Pose model** | **B** | AP 0.6446, PCK@0.10 0.8547, coverage 0.999, confidence monotonically calibrated |
| **Within-video stable identity** | **B** | court-gated; SAME_PLAYER F1 0.875 vs 0.0 for the shipped classifier; memory bounded after a measured 54k-frame soak |
| **Movement analytics** | **B** | distance/speed/coverage/visibility MEASURED; kinematic validity enforced; intensity withheld (thresholds null) |
| **AI Coach safety architecture** | **B** | facts computed first, model only rephrases; every failure path returns the deterministic report |

## Components That Are Not Production Ready

| Component | Class | Why |
|---|---|---|
| **Stroke recognition (served)** | **F** | `REJECTED` 12-class checkpoint; 2 of 9 required labels unreachable; 5 forbidden labels emittable; `test_partition_read: false`; val macro-F1 0.600; `LICENSE_BLOCKED` |
| **Stroke ground truth** | **F** | 0 annotations, 0 double-annotated, 0 eligible reviewers, `INTER_RATER_POLICY_NOT_APPROVED` (all 7 fields missing) |
| **Human validation infrastructure** | **F** | F-ANN-1 — last-write-wins across reviewers, labels visible as "Your labels so far" |
| **Version control of production code** | **F** | identity config, identity tree, stroke service, taxonomy all untracked |
| **Deployment / CI/CD** | **F** | no requirements, no pyproject, no Dockerfile, no CI, no lint, no health check, no monitoring |
| **Contact detection** | **D** | `CONTACT_ACCURACY = NOT_MEASURED`; no contact GT anywhere; racket-head confounder unguarded |
| **Rally segmentation** | **D** | NOT_VALIDATED; no rally GT; all 5 calibrated values declared not measured |
| **Match analytics** | **D** | NOT_VALIDATED; no path to production by design |
| **Player-racket attribution** | **D** | NOT_VALIDATED; no attribution GT |
| **Shot feature extraction** | **D** | geometry MEASURED, semantics NOT_VALIDATED |
| **In-pipeline shot classification** | **D** | one label `SHOT_CANDIDATE`; `model_version: null`; cannot name a stroke |
| **Training plans** | **D** | 3-entry hardcoded `DRILL_MAPPING`; no persistence, completion, progress or re-evaluation |
| **Weakness detection** | **MISSING** | "weakness" exists only as an intent keyword and a **forbidden output pattern** |
| **Doubles persistent identity** | **C** | IDF1 0.4089 (dev) / 0.4541 (held-out); recall 0.3054; 7 participants for 4 players |
| **Cross-shot / cross-cut identity** | **H** | NOT_MEASURED; zero SAME_PLAYER positives in the corpus; thresholds null |
| **V6-P + TrackPurity** | **C** | 23/33 gates PASS, 10 not passing, `NO_ADMISSIBLE_ARM` |
| **Racket association** | **C** | decision lock NEEDS_IMPROVEMENT: P 0.7333, 4 false associations on 32 episodes |
| **Shuttle validity gate** | **H** | NOT_MEASURED; thresholds null; frozen test has zero labelled confounders |
| **Multilingual** | **MISSING** | no i18n of any kind |
| **Cross-match progress loop** | **MISSING** | structurally impossible — cross-video identity is refused |

---

## Critical Correctness Risks

1. **A rejected checkpoint produces user-facing stroke names** (B-02). `block` — 919 training
   instances, the most frequent real output — is a label the product contract forbids.
2. **No held-out stroke metric exists** (B-03). `test_partition_read: false`. Clear/Drop/Drive
   validation F1 0.39–0.48. `flick_serve` validation support = **1**.
3. **Racket-head shuttle confounder is unguarded** (B-18). 7.1 % of shuttle detections sit
   inside a racket box, producing containment 1.0 / gap 0.0 — identical geometry to a real
   contact. Five measured false associations all scored exactly 1.0.
4. **`session_id` is the filename hash only** (B-13). Two segments of one video silently
   overwrite each other — flagged twice in the repo's own scripts.
5. **`shot_boundary` failure is fail-unsafe** (B-19). The fallback `(False, 0.0)` tells the
   tracker no cut happened, carrying tracks across a real cut.
6. **`S.validate` is outside `_guard`** (B-20). One schema violation at minute 50 of a 60-minute
   video destroys ~2.7 h of GPU work with no partial output.
7. **Doubles identity: recall 0.3054, precision 0.6183, 7 participants for 4 players** (B-14).
8. **Four same-team false merges** persist, accepted only because *"no approved limit exists"*
   (B-15).
9. **Nine uncalibrated layers run in production** (B-09) under
   `DECLARED_FOR_MEASUREMENT_NOT_CALIBRATED` parameters.
10. **`is_contact_frame` is a stroke input feature**, sourced from BFMD annotation at training
    and an unvalidated detector at inference — an unrecorded train/inference mismatch.
11. **Unvalidated counts in measured-looking cards** and an **uncalibrated "Mean conf." column**
    (B-23, B-24).
12. **A 414.53 m/s peak speed was displayed** in the same voice as every other number; now
    flagged but **not clamped**, and not every render path was verified to route through the
    flag (B-25).

## Critical Security Risks

1. **`torch.load(..., weights_only=False)` on both served checkpoints** —
   `src/stroke/stroke_inference.py:268`, `src/contact/detect.py:381`. Arbitrary code execution
   inside the Streamlit process. Most other loaders in the repo correctly use
   `weights_only=True`; these two are the exceptions, and they are the two production serves.
2. **No digest verification at load** for any checkpoint, despite the stroke SHA256 being
   recorded in the manifest. Person/racket/shuttle/court have no recorded hash at all.
3. **No authentication, authorization, session isolation or tenant isolation** in either
   dashboard. Mitigated only by the loopback bind.
4. **No retention or deletion** for 677 MB of uploaded user video; 13.8 GB of `outputs/` total.
5. **No secrets found** — this was checked thoroughly and is clean. `ROBOFLOW_API_KEY` is read
   from the environment, which is correct.

## Critical ML Risks

- Stroke: no test metric, 12 vs 9 class mismatch, 12 training videos total, 2 validation
  videos, class imbalance 33.8×, `causal_safe: false`, **no racket features** with the wrist
  as proxy — and the wrist is the weakest pose joint (PCK@0.10 0.736/0.783, p90 71.2 px) whose
  trajectory the pose gate **permanently forbids relying on**.
- Identity: production operating point selected on **two development videos** at **4/8
  SAME_PLAYER recall**; TrackPurity precision 0.19–0.26; no human GT.
- Contact/rally/attribution/match: **no ground truth of any kind exists** in the repository.
- Shuttle: tile→frame precision drop −19.4 pp; recall plateaus ~0.68 and is worse on broadcast.
- Court: validates on **2 % of real 1080p broadcast badminton** — accurate when it validates,
  rarely available on realistic input.

## Critical Data Risks

- **Player leakage: 6 of 9 players span train/val/test** in the stroke corpus;
  player-disjoint splitting is **impossible** (1 connected component); **662 contradictory
  ownership events**. The count was self-corrected upward from 3-of-18 when the derivation
  improved — good practice, bad news.
- **High Serve and Low Serve have 0 instances in every corpus.** The 9-class contract is
  unsatisfiable with the data on hand.
- BFMD video-level split is clean (`clean: true`) — the leakage is at player level.
- ShuttleSet22 has **no video or frames**, so its 8 mappings are `CANDIDATE` and blocked.
- **BFMD harness leaks sessions into `outputs/analysis`** (`isolated: False`, 3 named leaked
  sessions), raising the project corpus count from a baseline of 20 to 26.

## Critical Identity Risks

Covered above and in `IDENTITY_PRODUCTION_AUDIT.md`. The headline: the repository's own gate
says **`NOT_READY_FOR_PRODUCTION`** — PASS 23, FAIL 4, BLOCKED 5, NOT_EVALUATED 1, with
`selection.status: "NO_ADMISSIBLE_ARM"` and `hashes.ground_truth: null`.

**The false-merge-over-false-split discipline is correct and must not be relaxed.** Zero
cross-team merges on every labelled clip is a real achievement. Recall must come from better
evidence, not looser thresholds.

## Critical Ground-Truth Risks

**`GROUND_TRUTH_NOT_READY`** across every domain:

| Domain | State |
|---|---|
| Stroke | 0 annotated of 14 eligible; 0 reviewers; `first_failing_gate: HUMAN_ANNOTATED` |
| Inter-rater policy | `NOT_APPROVED`, all 7 required fields missing; agreement `NOT_MEASURABLE — never 1.0, and never fabricated` |
| Identity | `FROZEN_HUMAN_PLAYER_IDENTITY.json` `exists: false`; labels `MODEL_MADE` |
| Blind review | **F-ANN-1** — last-write-wins across reviewers |
| Contact | *"there is NO contact/hit ground truth anywhere in this repository"* |
| Rally | *"no rally ground truth exists anywhere in this repository"* |
| Attribution | none |
| `ground_truth_hash` | **null** |

## Performance Risks

| Measured on RTX 3060 12 GB, 4 real clips | Value |
|---|---|
| **FPS end-to-end** | **2.961 – 3.233** |
| end_to_end_frame | 307.70 – 334.31 ms |
| shuttle_inference (dominant) | **203.06 – 204.47 ms = ~65 % of the budget** |
| racket / court / person / pose | 31.3 / 17.6–45.8 / 14.4–15.1 / 17.9–32.2 ms |
| all 9 downstream layers | p50 **0.1748 ms** (CPU) |
| peak VRAM | **2116.4 MB** of 12287.5 |
| RSS delta | +60.77 MB · VRAM delta 0.0 |
| `real_time_claim` | **"NONE"** |

Extrapolated (the longest measured run is 6,000 frames): 30 s → ~4.8 min · 60 s → ~9.7 min ·
5 min → ~48 min · **30 min → ~4.8 h** · **60 min → ~9.7 h**.

**`AnalysisRun.timeout_seconds = 3600.0`, so anything beyond ~6 minutes of footage times out at
defaults.** Percentiles are honestly reported `NOT_MEASURED` — *"the pipeline records a mean per
stage per run, not a per-frame series, so a p95 here would be invented."* Memory growth was
measured and a prior bounded-memory claim was **retracted** (2,344 retained profiles, +10.4 MB
over 54,000 frames; after the fix 8 profiles, +10.9 KB).

## Reliability Risks

| Scenario | Behaviour | Verdict |
|---|---|---|
| detector unavailable | `_guard` → empty detections, status FAILED, frame continues | degrades, observable |
| shuttle detector fails | `shuttle: null` | degrades |
| pose fails | pose field only degrades; no player disappears | **correct** |
| identity fails | `player_identity_error` recorded; **raw per-track players published instead** | degrades, labelled |
| court fails | `valid=false`, no homography | **correct** |
| **shot_boundary fails** | **treated as no cut — fail-unsafe** | **wrong** |
| **schema violation** | **subprocess dies, whole analysis lost** | **wrong** |
| camera cut | tracks stranded; identity fragments (no cross-shot recovery) | known limit |
| GPU OOM | not handled explicitly; would surface as a component failure or a crash | **UNKNOWN** |
| process killed / interrupted | **no resume, no partial result** | **wrong** |
| disk full | not handled | **UNKNOWN** |
| DB unavailable | N/A — no database | — |
| network unavailable | LLM fails closed → deterministic report | **correct** |
| malformed / corrupt / empty / unsupported-codec video | validated at upload (decode probe, extension allowlist, size cap) | **adequate** |
| duplicate upload | **silently overwrites** (B-13) | **wrong** |
| concurrent run of same video | refused with `ALREADY_RUNNING` | **correct** |

## Legal / License Risks

| Asset | Status |
|---|---|
| **BFMD** | **`LICENSE_BLOCKED`** / `RESTRICTED_TO_RESEARCH`; *"must not be redistributed"*; *"All video content belongs to BWF TV"*; **no licence file on disk** |
| **Served stroke + contact checkpoints** | **UNCERTAIN — fitted on BFMD**; `redistribution_status: NOT_PERMITTED_PENDING_DETERMINATION` |
| **14.94 GB of BWF broadcast video in-tree** | real files, not symlinks; protected only by `.gitignore`; **no packaging exclusion mechanism exists** |
| 4 × Roboflow datasets | **CC BY 4.0 — VERIFIED**, commercial use yes, **attribution required and emitted nowhere in the product** |
| Person/racket/shuttle/court weights | likely shippable (CC BY 4.0 data), attribution advised |
| **ViTPose** | **NOT VERIFIED** |
| RF-DETR architecture licence | **NOT AUDITED** — only the data was |
| ReID / jersey providers | Apache-2.0 verified, `LICENCE_VERIFIED_NOT_APPROVED`, **both disabled** |
| ShuttleSet22 | no licence file, UNKNOWN, not in the production flow |
| Qwen2.5-1.5B(-Instruct) | Apache-2.0 |

## Observability Gaps

For a production result, can we answer:

| Question | Answer |
|---|---|
| Which video? | **YES** (`video_id`, `clip_paths`, session registry) |
| Which frames? | **YES** (`frame_index` = source frame; `records_written`) |
| Which model? | **PARTIAL** — `models` metadata is in the manifest; **no digest for person/racket/shuttle/court** |
| Which checkpoint? | **PARTIAL** — paths yes, hashes no |
| Which configuration? | **NO** — no config hash in the result |
| Which code version? | **NO** — no git commit, and the code is untracked anyway |
| Which player identity? | **YES** (`player_id`, `identity_state`, `identity_certainty`) |
| Which evidence? | **YES** — the best-implemented part: per-cell status, reason codes, provenance |
| Which uncertainty? | **YES** for identity and evidence status; **NO** calibrated confidence anywhere |
| Which pipeline version? | **PARTIAL** — `schema_version`, `policy_version` per layer; no overall pipeline version |

Also absent: structured logging, request/job ids, metrics, tracing, health endpoint,
monitoring, alerting. `ComponentFailure` keeps **only the first** exception string per
component with **no stack frames**.

## Reproducibility Gaps

| Required | Recorded in a production result? |
|---|---|
| git commit | **NO** |
| code hash | **NO** (recorded in `PRODUCTION_READINESS.json` for identity files only) |
| model hash | **NO** (stroke only, in a manifest the runtime does not read) |
| config hash | **NO** (`config_digest` exists in `experimental_full_stack` but is not written out) |
| dataset hash | **NO** |
| ground-truth hash | **NO — `null`** |
| dependency versions | **NO** (no manifest exists at all) |
| Python / torch / CUDA | **NO** (only in a 2026-09-18 training report) |
| GPU name | **NO** (same) |
| random seeds | **NO** — none set in the production path |

**Can an old result be reproduced?** Identity resolution: **yes** — gate 30 PASS, 119
comparisons, `all_identical: true`, and `scripts/resolve_player_identity.py` re-resolves from a
pristine pre-identity copy. Perception: **not demonstrably** — no code/config/model hash is
recorded, and the code is untracked.

## Deployment Gaps

Everything: `requirements.txt`, `pyproject.toml`, `setup.py`, `environment.yml`, `Dockerfile`,
`docker-compose.yml`, `.github/`, `.gitlab-ci.yml`, `.pre-commit-config.yaml`, `Makefile`,
`pytest.ini`, lint/type config, health checks, readiness checks, graceful shutdown, worker
model, GPU configuration, deployment documentation — **all ABSENT**. Four in-tree virtualenvs
with no manifest. **A fresh machine cannot reproduce production.**

## Testing Gaps

Authoritative measured state — `outputs/player_identity_benchmark/production_tests.json`,
produced by `scripts/player_identity_v6_test_suite.py --workers 1` on **2026-10-08**:

| | |
|---|---|
| Modules | **130** |
| ok | **109** |
| **FAILED** | **19** |
| **TIMEOUT** | **2** |
| Tests passed | **5,844** |
| **Tests failed** | **30** |
| Errors | 0 |

Modules not clean: `test_badminton_court` (1), `test_bfmd_audit` (1), `test_bfmd_bridge` (2),
`test_bfmd_contact_recall` (**TIMEOUT 2400 s**), `test_bfmd_dataset` (4),
`test_bfmd_freeze_audit` (**TIMEOUT**), `test_coach_dashboard` (1), `test_coach_insights` (1),
`test_coach_intelligence_phase` (2), `test_coach_phase2` (1), `test_dashboard_pillars` (1),
`test_domain_review_ground_truth` (1), `test_final_freeze_gate` (1),
`test_final_training_dataset` (3), `test_governance_persistence` (1),
`test_governance_readiness` (1), `test_interactive_dashboard` (1), `test_project_annotation` (2),
`test_rally_segmentation` (1), `test_shot_serve_dashboard` (1), `test_stroke_inference` (1),
`test_stroke_model_training` (1), `test_unseen_video_pipeline` (1),
`test_visual_disambiguation` (1).

The identity modules are clean: `test_player_identity_production` 42/0,
`_v6` 25/0, `_v5_1` 24/0, `_v5` 24/0, `_v4` 29/0, `_hardening` 24/0, `_layer` 31/0,
`test_annotation_app_reliability` 9/0.

**An independent `pytest src/tests tests` run was started during this audit and had not
completed at audit close.** No `pytest.ini` exists (`inifile: None`), `pytest-timeout` is not
installed, and two modules are known to exceed a 2400 s budget — so the suite is effectively
unbounded. **This is itself a finding (B-46).**

Classification of the 165 test files: predominantly **integration and contract/regression**
tests asserting documented behaviour and refusals. Present: unit, integration, regression,
data/dataset, governance, schema-contract, UI-source-inspection, annotation-reliability,
determinism, memory-soak. **Absent: security tests, load/performance tests, failure-injection
tests (GPU OOM, disk full, kill-and-resume), API contract tests, authn/authz tests.**

**Passing tests are not production readiness.** Untested critical paths: the display-time
stroke/contact serving path under a tampered checkpoint; upload handling under adversarial
filenames beyond the sanitiser; concurrent multi-user access; long-video timeout and resume;
GPU OOM recovery.

## Competitive Gaps

Comparison against the **actual implemented product**, using only capability categories. No
claim is made about any competitor's internals — their public positioning is the reference, and
where that is unclear the cell says `UNKNOWN`.

| Capability | This system | goSmash | ABC Badminton AI Coach | LynseeAI |
|---|---|---|---|---|
| Player detection + tracking | **IMPLEMENTED / VALIDATED (mechanism)** | UNKNOWN | UNKNOWN | UNKNOWN |
| Court detection + homography | **IMPLEMENTED / VALIDATED** (5.9–7.2 cm) | UNKNOWN | UNKNOWN | UNKNOWN |
| Shuttle tracking | **IMPLEMENTED / PARTIAL** (P 0.728 / R 0.677) | UNKNOWN | UNKNOWN | UNKNOWN |
| Pose | **IMPLEMENTED / VALIDATED with named limits** | UNKNOWN | UNKNOWN | UNKNOWN |
| Persistent player identity (within video) | **IMPLEMENTED / PARTIAL** — singles good, doubles weak | UNKNOWN | UNKNOWN | UNKNOWN |
| Identity across videos / matches | **MISSING — structurally refused** | UNKNOWN | UNKNOWN | UNKNOWN |
| Stroke recognition | **PARTIAL and NOT VALIDATED** — rejected 12-class checkpoint | UNKNOWN | UNKNOWN | UNKNOWN |
| Rally analysis | **PARTIAL / NOT_VALIDATED** — candidates only, no GT | UNKNOWN | UNKNOWN | UNKNOWN |
| Tactical analysis | **MISSING — refused by name** | UNKNOWN | UNKNOWN | UNKNOWN |
| Heatmaps | **IMPLEMENTED** (raw observations, no smoothing) | UNKNOWN | UNKNOWN | UNKNOWN |
| Shuttle trajectory / speed | **MISSING** from the UI | UNKNOWN | UNKNOWN | UNKNOWN |
| Player performance (movement) | **IMPLEMENTED / MEASURED** | UNKNOWN | UNKNOWN | UNKNOWN |
| Winners / errors / score | **MISSING — refused by name** | UNKNOWN | UNKNOWN | UNKNOWN |
| AI coaching | **IMPLEMENTED (grounded, movement-only)** | UNKNOWN | UNKNOWN | UNKNOWN |
| Weakness detection | **MISSING — a forbidden output** | UNKNOWN | UNKNOWN | UNKNOWN |
| Training plans | **PARTIAL** — 3 hardcoded court-region drills | UNKNOWN | UNKNOWN | UNKNOWN |
| Progress tracking | **MISSING** | UNKNOWN | UNKNOWN | UNKNOWN |
| Multilingual | **MISSING** | UNKNOWN | UNKNOWN | UNKNOWN |
| Evidence / provenance | **IMPLEMENTED — likely a differentiator** | UNKNOWN | UNKNOWN | UNKNOWN |
| Real-time / fast turnaround | **MISSING** — ~0.1× real time | UNKNOWN | UNKNOWN | UNKNOWN |

**Honest read:** against any product promising shot counts, rally outcomes, tactical insight,
weakness detection and multi-match progress, this system currently delivers **movement
analytics plus unvalidated event candidates**, at a tenth of real time, on one video at a time.
Its genuine differentiator is **evidence discipline** — it will tell a user what it does not
know, which the category generally does not. That is a real commercial asset and currently the
main thing it has that a competitor would struggle to copy quickly.

---

## P0 Blockers

| # | Blocker |
|---|---|
| B-01 | Production code + config not in version control; HEAD 3 weeks stale |
| B-02 | `REJECTED` 12-class stroke checkpoint served to users against a 9-class contract |
| B-03 | No held-out test metric for any stroke model (`test_partition_read: false`) |
| B-04 | BFMD `LICENSE_BLOCKED`; both served checkpoints fitted on it |
| B-05 | 14.94 GB BWF broadcast video in-tree, no packaging exclusion mechanism |
| B-06 | No deployment artefact, no dependency manifest, no CI |
| B-07 | No human ground truth anywhere; `ground_truth_hash: null` |
| B-08 | Blind review is not blind — last-write-wins across reviewers (F-ANN-1) |
| B-09 | Production runs in `experimental_full_stack` mode with 9 uncalibrated layers |

## P1 Blockers

B-10 `torch.load(weights_only=False)` on both served checkpoints · B-11 no digest verification
at load · B-12 no authn/authz · B-13 `session_id` from filename → silent overwrite · B-14
doubles identity weak (IDF1 0.41, recall 0.31, 7 participants for 4) · B-15 four same-team
false merges accepted for want of a limit · B-16 no camera-cut identity recovery · B-17
TrackPurity precision 0.19–0.26 · B-18 racket-head confounder unguarded · B-19 `shot_boundary`
fail-unsafe · B-20 `S.validate` outside `_guard` destroys the run · B-21 no MOT metric ever
computed · B-22 court validates on ~2 % of broadcast badminton · B-23 uncalibrated "Mean conf."
displayed · B-24 unvalidated counts in measured-looking cards · B-25 implausible speeds flagged
but displayed · B-26 pose wrists weakest and most critical.

## P2 Work

B-27 reproducibility provenance absent · B-28 no structured logging/ids/metrics/tracing · B-29
no monitoring/health/graceful shutdown · B-30 13.8 GB outputs, no retention/deletion/backup ·
B-31 two id spaces reconciled by convention · B-32 contact/stroke events absent from the stored
`.jsonl` · B-33 3600 s timeout vs ~3.1 FPS · B-34 no resume/checkpointing · B-35 24 test
modules not clean (30 failures, 2 timeouts) · B-36 BFMD harness leaks sessions into
`outputs/analysis` · B-37 `racket_association` NEEDS_IMPROVEMENT vs an earlier "perfect frozen
test" · B-38 CC BY 4.0 attribution not emitted · B-39 ViTPose licence not verified · B-40
legacy `pipeline.py` is a production import.

## P3 Improvements

B-41 ~325 dead files · B-42 483 root-level governance documents · B-43 `StageCounters` coupled
to the experimental namespace · B-44 two test roots, no `pytest.ini` · B-45 four in-tree
virtualenvs · B-46 `pytest-timeout` absent, suite unbounded · B-47 AI Coach hides per-turn
provenance · B-48 no multilingual support.

---

## Recommended Production Architecture

Keep the architecture. It is sound. Change the packaging and the scope.

1. **Make the config on disk the config that runs.** Write `build_production_config`'s output
   to a checked-in, hashed `config/production.resolved.yaml`; assert equality in a test. Keep
   `full_stack_rollback: true` as the operator kill switch and wire it to a UI/CLI control.
2. **Split the product into two tiers, and sell only the first.**
   *Tier 1 (shippable after P0 work):* court, players, tracking, pose, within-video singles
   identity, movement analytics, heatmaps, grounded AI Coach over movement.
   *Tier 2 (research preview, clearly labelled):* contact, stroke, rally, attribution, match
   analytics.
3. **Move all event serving into the pipeline.** Persist contact/stroke records into the
   `.jsonl` with provenance, so the stored artefact and the UI agree, and so the display path
   stops loading checkpoints inside the web process.
4. **Model registry.** A signed manifest with path + SHA256 + licence + taxonomy per model;
   `weights_only=True`; digest verified at load; refuse to start on a mismatch.
5. **Version control + CI.** Commit the tree, pin dependencies exactly, containerise with a
   `.dockerignore` excluding `dataset/`/`outputs/`/`.venv*`, and gate merges on lint + the test
   suite + a secret scan + a licence scan.
6. **Provenance block in every result:** git commit, config hash, per-model hash, dataset hash,
   GT hash, dependency versions, Python/torch/CUDA, GPU, seed.
7. **Long-video handling.** Segment into chunks with resume; derive the timeout from frame
   count; make `session_id` content-addressed including `start` and `seconds`.
8. **Fix the two fail-unsafe paths:** treat a `shot_boundary` failure as a boundary; convert a
   per-frame `SchemaError` into a counted refused frame rather than a dead run.
9. **Rebuild the annotation store** append-only, keyed by `(event_id, reviewer_id)`, with
   reviewer-scoped views, explicit adjudication and a freeze step emitting a SHA256.
10. **Resolve the licence question before any commercial launch.** Either obtain a BWF/BFMD
    grant, or retrain stroke + contact on licence-clear data and move the BFMD corpus out of
    the tree.

---

## Required Validation Before Launch

| # | Validation | Gate |
|---|---|---|
| 1 | Written BFMD/BWF rights grant, **or** stroke + contact retrained on licence-clear data with a provenance chain | **hard** |
| 2 | Packaging dry-run manifest containing **zero** video files | **hard** |
| 3 | A 9-class stroke checkpoint with per-class precision/recall/F1 + confusion matrix on the match-disjoint test split, scored **once** | **hard** |
| 4 | Unseen-match stroke evaluation | **hard** |
| 5 | ≥2 independent reviewers on a rebuilt append-only blind store; inter-rater policy approved with all 7 fields; frozen GT with a reproducible SHA256 | **hard** |
| 6 | Identity final test on `v4_test_compilation_900`, scored once, after freeze | **hard** |
| 7 | MOTA / IDF1 / HOTA / IDSW / Frag on a GT-annotated held-out clip | **hard** |
| 8 | Clean-machine build from a pinned manifest reproducing a stored analysis | **hard** |
| 9 | Test suite green (or every remaining failure triaged with a documented accepted reason) and **bounded** | **hard** |
| 10 | `weights_only=True` + digest verification on every checkpoint load | **hard** |
| 11 | Authn/authz, per-user storage scoping, retention + deletion before any non-loopback exposure | **hard** |
| 12 | Failure-injection suite: GPU OOM, disk full, kill-and-resume, tampered checkpoint, duplicate upload | **hard** |
| 13 | Racket-confounder corpus labelled across ≥3 clips, guard calibrated, frozen test containing labelled confounders | **hard for any contact claim** |
| 14 | Court validation rate measured and published per footage class (broadcast / amateur / fixed camera) | **hard for any court-metre claim** |
| 15 | Throughput target agreed and met, with a timeout derived from frame count | **hard** |
| 16 | Every peak-speed render path verified to route through `measurement_plausibility.assess` | **hard** |
| 17 | CC BY 4.0 attribution surface shipped; ViTPose + RF-DETR licences verified | **hard** |
| 18 | Doubles scope decision: either per-person doubles is validated, or the product states it is per-half | **hard** |

---

## Production Readiness Scorecard

Scores reflect evidence, not effort. A category with an unmitigated P0 is capped at 25.

| # | Category | Score | Status | Evidence | Blocking issues | Required before production |
|---|---|---|---|---|---|---|
| 1 | Architecture | **78** | GOOD | single-pass, all models resident, 2116 MB peak; declared DAG; `_guard` isolation; additive layers proven byte-identical when disabled | B-09, B-32, B-40 | resolved config on disk; move event serving into the pipeline |
| 2 | Perception | **72** | GOOD WITH RISK | court 5.9–7.2 cm; shuttle P 0.728/R 0.677; racket P 0.810/R 0.613; pose AP 0.645 | B-18, B-21, B-22, B-26 | confounder corpus; MOT metrics; per-footage court rates |
| 3 | Tracking | **60** | PARTIAL | 4→4 IDs/shot, 0 confirmed in-play switches (manual); 107 lost episodes | B-21, B-19 | MOT metrics; fail-safe cut handling |
| 4 | Persistent Identity | **38** | **NOT READY** | repo gate `NOT_READY_FOR_PRODUCTION`: PASS 23 / FAIL 4 / BLOCKED 5 / NOT_EVAL 1; doubles IDF1 0.41 | B-07, B-08, B-14, B-15, B-16, B-17 | human GT; blind store; doubles scope |
| 5 | Stroke Recognition | **12** | **BROKEN** | `REJECTED` 12-class checkpoint served; `test_partition_read: false`; val macro-F1 0.600 | B-02, B-03, B-04, B-05 | 9-class model + held-out metrics + licence |
| 6 | Rally Analysis | **20** | **NOT READY** | NOT_VALIDATED; no rally GT; 5 values uncalibrated | B-07, B-09 | rally GT + calibration |
| 7 | Analytics | **52** | PARTIAL | movement MEASURED + kinematically validated; event counts NOT_VALIDATED | B-23, B-24, B-25 | badge every card; fix confidence presentation |
| 8 | AI Coach | **66** | GOOD WITH RISK | 5-stage validator, id-addressed whitelist, injection refusal, fail-closed | B-47; scope limited to movement | per-turn provenance |
| 9 | Training Plans | **15** | **NOT READY** | 3-entry hardcoded mapping; no persistence/completion/progress | missing feature | design + evidence basis |
| 10 | Data Quality | **30** | **NOT READY** | 6 of 9 players span partitions; 662 contradictory ownership events; high/low serve 0 instances | B-07, B-36 | player-disjoint corpus; serve subtypes |
| 11 | Ground Truth | **8** | **BROKEN** | 0 annotations, 0 reviewers, policy unapproved, `ground_truth_hash: null`, F-ANN-1 | B-07, B-08 | rebuild store; recruit reviewers; freeze |
| 12 | Testing | **55** | PARTIAL | 130 modules, 5844 passed / 30 failed, 19 FAILED + 2 TIMEOUT | B-35, B-46 | triage; bound the suite; add security/load/failure tests |
| 13 | Security | **35** | **NOT READY** | no secrets found (good); but `weights_only=False` on both serves, no digest check, no authn | B-10, B-11, B-12 | fix all three |
| 14 | Privacy | **28** | **NOT READY** | consent docs exist; **no retention, deletion or backup**; 677 MB uploads retained | B-30 | retention + deletion |
| 15 | Model Supply Chain | **30** | **NOT READY** | pose revision pinned (good); no digest verification; no registry; `models/` holds no production checkpoint | B-10, B-11, B-39 | signed registry |
| 16 | Licensing | **18** | **BROKEN** | BFMD `LICENSE_BLOCKED`; 14.94 GB BWF video in-tree; CC BY attribution not emitted; ViTPose unverified | B-04, B-05, B-38, B-39 | grant or retrain; move corpus; attribute |
| 17 | Performance | **40** | PARTIAL | 2.96–3.23 FPS; 2116 MB VRAM; memory bounded after a measured fix | B-33, B-34 | throughput target; timeout; resume |
| 18 | Reliability | **45** | PARTIAL | isolation good; two fail-unsafe paths; no resume | B-19, B-20, B-34 | fix both; add resume |
| 19 | Observability | **25** | **NOT READY** | manifest + evidence status are strong; no logging/ids/metrics/tracing/monitoring | B-28, B-29 | structured logging + monitoring |
| 20 | Reproducibility | **22** | **NOT READY** | identity reproduction exact (gate 30, 119/119); perception has **no** commit/config/model/dataset/GT hash or seed | B-01, B-27 | provenance block |
| 21 | Database | **30** | PARTIAL | no DB; local JSON/JSONL; atomic `.part`+`os.replace` in the identity backfill (good); `session_id` collision; no retention | B-13, B-30, B-31 | content-addressed ids; retention |
| 22 | Deployment | **5** | **BROKEN** | every deployment artefact ABSENT; 4 virtualenvs | B-06 | pin, containerise, document |
| 23 | CI/CD | **0** | **ABSENT** | no CI, lint, type check, test gate, security or dependency scan | B-06 | build it |
| 24 | Disaster Recovery | **15** | **NOT READY** | `full_stack_rollback` exists and is well-designed, but **no code rollback point**, no model/config/data rollback, no backup, no failed-job recovery | B-01, B-30, B-34 | version control + backups + resume |
| 25 | Documentation | **70** | GOOD | exceptional per-decision documentation (483 root docs + ~300 reports); **no runtime description**, no deployment guide, 483 files is itself a navigability problem | B-42 | an authoritative runtime + ops doc |
| 26 | Competitive Readiness | **30** | **NOT READY** | movement analytics + unvalidated candidates, 0.1× real time, one video at a time; evidence discipline is a genuine differentiator | most of the above | Tier-1 scope decision |

**Weighted production readiness: ~42 %.** Averaging is explicitly avoided — the arithmetic mean
of the above is ~37, but the zeroes in CI/CD and Deployment are fast to fix while Ground Truth
and Licensing are slow, so a single number is less informative than the table. **No category
containing a P0 may be reported as ready.**

---

## Final Verdict

**PRODUCTION STATUS: NOT_READY.**

**Can this system safely serve real users today? No**, on four independent grounds, any one of
which is sufficient:

- **Legal.** The stroke and contact capabilities are built on a corpus the repository itself
  classifies `LICENSE_BLOCKED` for commercial use, and 14.94 GB of third-party broadcast video
  sits in the tree with nothing but `.gitignore` between it and the first `tar` or `COPY`.
- **Correctness.** The product shows users stroke names from a checkpoint its own manifest
  marks `REJECTED`, with no held-out metric of any kind, whose most frequent output is a label
  the product contract forbids.
- **Operational.** There is no dependency manifest, no container, no CI, no monitoring, no
  rollback point, and the production code is not in version control.
- **Validation.** There is no human ground truth anywhere in the system, and the infrastructure
  built to produce it is not blind — it is last-write-wins across reviewers, so any agreement
  measured on it would be contaminated by construction.

**What this project has that most do not:** it already knows almost all of this. The blockers
above were, in large part, *found in the repository's own artefacts* —
`final_status: "NOT_READY_FOR_PRODUCTION"`, `production_status: "REJECTED"`,
`test_partition_read: false`, `LICENSE_BLOCKED`, `GROUND_TRUTH_NOT_READY`,
`"fabricated": {metrics: 0}`, `real_time_claim: "NONE"`. The instinct to measure a thing,
fail it, and keep the failing number is the hardest engineering habit to build and it is
present throughout. Negative results are retained. Thresholds name their split. Absence is not
zero. A Kalman prediction cannot become a pose.

**The gap is not honesty. It is scope and packaging.** The system is trying to be a stroke-,
rally- and tactics-level coaching product on data that supports a movement- and
positioning-level product. The fastest credible path to something commercially sellable is to
**ship the Tier-1 scope** — court, players, tracking, pose, singles identity, movement
analytics, heatmaps, and the grounded coach over movement only — after closing B-01, B-04,
B-05, B-06, B-10, B-11, B-12, B-13 and B-30, while stroke and rally continue as a clearly
labelled research preview until the data and licence questions are answered.

Estimated effort: **P0 engineering 3–6 weeks** (version control, packaging, CI, security,
session ids, retention). **Licence resolution and ground-truth collection: 2–6 months**, and
both are gated on decisions outside engineering — a rights grant, and the recruitment of
qualified badminton domain reviewers.

---

### Reports generated by this audit (all under `reports/`, nothing else written)

| File |
|---|
| `reports/FULL_REPOSITORY_INVENTORY.md` |
| `reports/PRODUCTION_EXECUTION_GRAPH.md` |
| `reports/PERCEPTION_PRODUCTION_AUDIT.md` |
| `reports/IDENTITY_PRODUCTION_AUDIT.md` |
| `reports/STROKE_PRODUCTION_AUDIT.md` |
| `reports/PRODUCTION_BLOCKERS_FULL_AUDIT.md` |
| `reports/FINAL_PRODUCTION_READINESS_AUDIT.md` (this file) |
| `reports/PRODUCTION_AUDIT.json` |

`reports/PRODUCTION_BLOCKERS.md` already existed and was **left unmodified**.

*End of audit.*
