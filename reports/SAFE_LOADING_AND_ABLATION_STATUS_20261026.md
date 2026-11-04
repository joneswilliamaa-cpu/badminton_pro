# Safe-loading verification and ablation status

**Written:** 2026-10-26 03:35 (+05:30). **Final state: `SAFE_LOADING_VERIFIED_ABLATION_BLOCKED`.**

It continues from the current regression record, `loaderA20_RUN_20261026T015944`:

- **VALID_PASS**, 72 of 72 modules;
- 3,236 passed, 4 pre-existing failures, 0 new;
- 0 restricted-video access attempts.

No full regression was repeated: no code file changed in this task.

## 1. Dashboard launchers

| check | result |
|---|---|
| `run_dashboard.py` (port 8501, `DASHBOARD_PORT`) and `run_coach_dashboard.py` (port 8502, `COACH_DASHBOARD_PORT`) | each starts Streamlit through `subprocess.call(..., env=dict(os.environ, TORCH_FORCE_WEIGHTS_ONLY_LOAD="1"))`. The launchers import no PyTorch code, so the variable is set before the dashboard process imports anything. |
| running now? | **No.** At 03:2x no Python or Streamlit process existed, and none of the 27 listening sockets was in the 8500–8599 range. That includes the annotation app usually on 8535. |
| restart needed? | **No.** Nothing is running, so any start through a launcher picks up the setting. |

**Launch commands** (from the repository root):

```powershell
.venv313\Scripts\python.exe run_dashboard.py          # technical dashboard, http://127.0.0.1:8501
.venv313\Scripts\python.exe run_coach_dashboard.py    # coach dashboard,     http://127.0.0.1:8502
```

The variable is not covered if a dashboard is started any other way, for example `streamlit run streamlit_app/app.py`. In that case set it first:

```powershell
$env:TORCH_FORCE_WEIGHTS_ONLY_LOAD = "1"
```

## 2. Safe-loading evidence and its scope

**Startup check without starting a dashboard.** Each launcher's real `main()` ran with `subprocess.call` intercepted.

- **The command passed through unchanged:** `streamlit.exe run app.py --server.address 127.0.0.1 --server.port 8501|8502 …`, with cwd at the repository root.
- **The dashboard's own environment was used.** A probe ran in that exact environment and directory in place of Streamlit.

| launcher | variable in the child | synthetic malicious checkpoint (`weights_only=False` passed) | synthetic valid checkpoint | embedded code ran |
|---|---|---|---|---|
| `run_dashboard.py` | `1` | refused (`UnpicklingError`) | loaded | no |
| `run_coach_dashboard.py` | `1` | refused (`UnpicklingError`) | loaded | no |

The guard saw 0 attempts.

**Verified so far:**

- the launch path of both dashboards, through this check;
- every regression module (`loaderA20`);
- the four-player adapter's hash-first loader (adapter test 17, 11/11 mutants).

**Not verified:**

- a live dashboard session loading the real checkpoints; that would load the restricted checkpoint;
- processes started other than through the launchers.

Earlier, by safe deserialisation only, every checkpoint the project serves was shown to load under `weights_only=True`: stroke, contact (6), person, racket, shuttle and court.

## 3. BFMD research-use decision: pending

The decision package is `reports/BFMD_CHECKPOINT_RESEARCH_USE_REVIEW.md`, with a per-use matrix added in §7.

| use | status |
|---|---|
| research use, local evaluation, publication of metrics, modification | **UNRESOLVED** (not addressed by the terms; research training rated `NEEDS_HUMAN_RIGHTS_REVIEW`) |
| commercial use, deployment, redistribution | **PROHIBITED** |

**Who decides:** the project owner, advised legally. Any rights in the underlying video can only come from BWF (BWF TV).

**How a decision is recorded:**

- a registered reviewer records it through `RightsReviews.record()`;
- the owner updates the manifest's `license_status`;
- the owner approves a gate code change naming the permitting value.

There is no model-specific record type today, and the reviewer registry has one reviewer with no scopes. **No record was created.**

## 4. Evaluation sets

**Status: `ABLATION_BLOCKED_NO_ELIGIBLE_EVALUATION_SET`.**

| candidate | missing evidence |
|---|---|
| **External-validation set** (`validation_external/`, 29 videos) | a rights decision for any video (all are BWF or other broadcasts, user downloads or uploads, or BFMD); independence (7 are BFMD doubles; it is also the frozen external test set of a different model); labels (**4** ground-truth events); a mapping from its production 9-class vocabulary to the checkpoint's 12 BFMD classes |
| **FineBadminton-20K** | a rights decision (BWF broadcast video); contact-frame labels (it has spans); a documented mapping of its class definitions; a check against already-consumed serve units |
| **BFMD singles** | independence: it is the checkpoint's training and selection data. Rights: LICENSE_BLOCKED. |
| **ShuttleSet** | video (labels only) |
| **VideoBadminton** | only two classes are extracted locally (Short Serve, Long Serve; the archive was not inspected further); clips lack pre-contact frames; no rights decision; no mapping to the checkpoint's classes |

The project holds no rights decision of any kind (no rights-review or permission ledger exists).

## 5. Minimum sample: approved by the owner

Approved before any result existed, and recorded in `ablation_config.proposed.json` as `APPROVED_BY_OWNER_BEFORE_ANY_RESULT`:

- at least 3 independent eligible matches; events from one match never count as separate matches;
- at least 30 eligible ground-truth events in every reported class;
- a 95 % interval from a bootstrap that resamples whole matches (paired);
- macro-F1 as the primary metric.

The acceptance rule recorded before any result is **unchanged**: the upper end of the interval for the macro-F1 drop must be at most **0.05**, and no class may lose more than **0.10** F1. These are screening requirements, not production readiness.

**The implementation does not yet compute the pre-registered analysis.** `compare_opponent_masking()` returns:

- accuracy;
- macro-F1 per condition;
- prediction changes;
- accuracy per match group.

It does **not** return:

- per-class precision, recall and F1, or confusion matrices;
- the paired macro-F1 difference;
- a match-level bootstrap interval;
- the minimum-sample filter;
- a check against the recorded rule (it always returns `OWNER_DECISION_REQUIRED_NO_ACCEPTANCE_VALUE_SET`).

This is recorded as a blocker. It must be implemented and tested on synthetic data **before** any real run, and it was not changed in this task.

## 6. Ablation status

**Not run.** The blockers, recorded in the configuration:

1. no eligible evaluation set;
2. checkpoint research use unresolved;
3. analysis implementation incomplete (§5).

The minimum sample was approved during this task, so it is no longer a blocker.

## 7. Files changed

Backups are in `outputs/stroke_classification/rollback/ablation_readiness_20261026/before/`.

| file | sha256 before → after | change |
|---|---|---|
| `outputs/stroke_classification/proposals/loader_hardening_20261026/ablation_config.proposed.json` | `9c9f7b62…` → `8faddd71…` | status `ABLATION_BLOCKED_NO_ELIGIBLE_EVALUATION_SET`, plus the blocker list; minimum sample marked approved by the owner. The acceptance rule is unchanged. |
| `reports/BFMD_CHECKPOINT_RESEARCH_USE_REVIEW.md` | `9eeaeaab…` → `3cfd560a…` | §7 decision matrix appended; earlier text unchanged |
| `reports/SAFE_LOADING_AND_ABLATION_STATUS_20261026.md` | new | this report |

**Not changed:**

- code, launchers, frozen or fingerprinted files, manifests, flags, rights and permission records;
- Option B, which stays unapplied;
- the four-player adapter, which stays disabled.

## 8. Tests

| test | result |
|---|---|
| launcher startup check (both launchers, synthetic checkpoints) | as in §2 |
| restricted-video guard | 0 attempts |
| regression impact | none: no code changed. The current record stays `loaderA20_RUN_20261026T015944`. |

The real BFMD checkpoint was not loaded. No inference, training or real-video access happened.

## 9. Rollback

1. Copy the two files in `outputs/stroke_classification/rollback/ablation_readiness_20261026/before/` back over their originals: the configuration into `outputs/stroke_classification/proposals/loader_hardening_20261026/`, the review package into `reports/`.
2. Delete this report.

Option A's own rollback is unchanged: `outputs/stroke_classification/rollback/loader_option_a_20261026/ROLLBACK.md`.

## Next actions

1. **Owner:** the BFMD research-use decision, through the route in the review package's §7.
2. **Owner:** authorise, or acquire, a labelled singles set independent of BFMD, and record its rights decision.
3. **Engineering, when asked:** implement and test the pre-registered analysis in `compare_opponent_masking()` on synthetic data:
   - paired difference;
   - match-level bootstrap;
   - per-class metrics and confusion matrices;
   - minimum-sample filter;
   - the check against the recorded rule.

   Then run a regression.
