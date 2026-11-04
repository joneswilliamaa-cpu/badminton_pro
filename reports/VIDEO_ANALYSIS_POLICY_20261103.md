# Video analysis unblocked for coach and local/evaluation analysis (2026-11-03)

Written for the project owner.

## 1. What was changed

**The gate.** `streamlit_app/services/video_eligibility_service.py` (`check_path`, `processing_status`) answered every video question from the project's five rights records (`src/stroke_temporal/data_readiness.validate_candidate`). Every route asks it:
- the coach dashboard's upload box, local-path box, Start analysis and playback;
- `pipeline_service`, `scripts/analyse_video.py` and `src/components/video_reader.py`;
- the evaluation and local dashboards.

It was added in uncommitted changes on 1–2 Nov; the 27 Oct commit had none of it.

**Assessment.** The five records are this project's own governance. They were written for training data, then extended to all analysis. No law or licence requires them for running analysis.

**The change.** A policy file, `config/video_analysis_policy.json` (`"analysis": "UNRESTRICTED"`), records your decision. With it, for **product (coach), local and evaluation** use:
- every existing video file can be uploaded, selected by path, analysed through the existing pipeline, saved, reopened and played back;
- no record or statement is required.

Each answer still carries two facts from the records:
- `licence_notices`, shown on the page when the video is chosen;
- `product_cleared`, which comes from the records and so is `false` for every video today.

Nothing is marked as cleared for deployment.

## 2. Restrictions removed, and what each one actually was

| Restriction | What it was | Now |
|---|---|---|
| Rights declaration, consent declaration, candidate entry, rights reviewer, review decision | project governance for training data | **removed for analysis** in all three modes |
| The box shut while no video is cleared | project governance | **removed**: the boxes are always enabled |
| Research-dataset footage (BFMD, FineBadminton, ShuttleSet …) refused | their licences permit research / non-commercial use | **analysis allowed**, with the notice "research and non-commercial use only; not in a commercial product, not redistributed" |
| BWF / third-party broadcast refused (LICENSE_BLOCKED) | third-party copyright; no licence granted to the project | **analysis allowed**, with the notice "private analysis of a lawfully obtained copy may be permitted where you are; no redistribution of it or its render, no commercial use" |
| Consumed final-test footage refused | evaluation integrity, not a legal rule | **analysis allowed**, with a notice that it can no longer be independent evaluation evidence |
| The per-video statement on the evaluation and local dashboards | earlier today's interim step | **not required** under this policy; it applies again only if the policy is set back to RECORDS |

## 3. What remains, and why

**Legal obligations the code cannot decide for you.** Not legal advice; take advice for your country.
- **Copyright:** BWF broadcasts and research-dataset videos keep their owners' terms. The notices state them. Redistributing that footage or its annotated renders, or using them commercially, needs the rights holder's permission.
- **Personal data:** identifiable players' images are personal data under data-protection law (for example GDPR, or India's DPDP Act). Analysing them, and above all serving results to others in a product, needs a lawful basis, normally their consent. Unblocking the software does not supply that.

**Still enforced in code:**
- **Deployment.** Production features are unchanged: rollout `LEGACY_ALL_OFF`, release `INTEGRATED_DISABLED`, the same production flag files, layer switch absent, legacy route. `product_cleared` stays false for every video until the records clear it.
- **Data governance.** Annotation, training and the formal evaluations still need the records: `check_path` for `annotation` and `training`, `records_clear` (used by the frozen doubles evaluation scorer), the training-readiness and held-out gates. Analysis is open; turning footage into training data or evaluation evidence is not.
- **Fail-closed.** A missing or malformed policy file means RECORDS, the old behaviour.

## 4. Files changed

| File | Change |
|---|---|
| `config/video_analysis_policy.json` | **new**: your decision; `"analysis": "UNRESTRICTED"` |
| `streamlit_app/services/video_eligibility_service.py` | `analysis_policy()`, `_unrestricted()`, `NOTICES`; the `local` use and `GATE_USE`; `processing_status` open under the policy |
| `streamlit_app/services/pipeline_service.py` | uploads and paths carry `licence_notices` and `product_cleared`; `list_analyses` reads `ANALYSIS_DIR`; a refused file on another drive no longer crashes |
| `streamlit_app/dashboard/views/overview.py`, `views/shots.py` | the notices and "Analysis only: … not cleared for … deployment" shown with the chosen video |
| `streamlit_app/services/contact_evaluation_scope.py` | the 8538 banner states the policy |
| `streamlit_app/services/evaluation_attestation_service.py` | statements per use (evaluation, local); used only under RECORDS |
| `streamlit_app/dashboard/local_app.py`, `run_local_analysis.py` | **new**: local analysis dashboard on 127.0.0.1:8540 |
| `tests/test_video_eligibility.py` | tests 23–27 (local use, the policy, fail-closed parsing, open panels, notices); 16 adapted |
| `tests/test_video_eligibility_routes.py`, `tests/test_contact_evaluation_scope.py`, `tests/test_trajectory_layers.py`, `tests/test_trajectory_evidence_panel.py` | pin the RECORDS policy, because they test the records gate itself; scope test 07 allows the local dashboard to set its use |

Backups and undo steps are in:
- `outputs/stroke_classification/rollback/analysis_unrestricted_20261103/`;
- earlier today's `local_analysis_mode_20261103/`, `evaluation_attestation_20261103/` and `analysis_workflow_fix_20261103/`.

The quickest undo is to set the policy to `RECORDS`.

## 5. Verification

**End to end through the dashboard's own route,** on generated clips. No real video was run, and every file created was removed afterwards.

| Mode | upload | analysis | result | save | reopen | listed | annotated video | product_cleared |
|---|---|---|---|---|---|---|---|---|
| product (coach) | ok | ok (60 frames) | ok | ok | ok | ok | 60 frames | false |
| local | ok | ok (60 frames) | ok | ok | ok | ok | 60 frames | false |

The upload went through `store_upload_stream` → eligibility → `AnalysisRun` (subprocess `analyse_video.py`, asking the mode's use) → saved JSON and per-frame records → `load_analysis` / `list_analyses` → `frame_records`. Earlier today's in-process run gave the same result on a 90-frame clip, under the restricted-video guard, with 0 restricted attempts.

**The panels:** test 27 renders the Start an analysis panel in all three modes. There is no warning, no statement, and both boxes are enabled. A chosen broadcast copy shows its notice and the "analysis only" caption.

**Tests:**
- **Full guarded regression `unrestricted_RUN_20261103T221116`** (now the current record): VALID_PASS, 86/86 modules, 3,532 passed, 4 failed (the same four known failures), 0 new; 0 restricted-video attempts in 134 guarded processes.
- Outside the runner: the 19 related suites pass except the two known failures (coach dashboard 16, annotation app 15).
- `tests/test_video_eligibility.py` 27/27.

## 6. How to use it

- **Coach dashboard:** restart it so it loads the new code (the environment refused my restart).
  1. `Get-CimInstance Win32_Process | ? { $_.CommandLine -like '*--server.port 8502*' } | % { Stop-Process -Id $_.ProcessId -Force }`
  2. `cd E:\badmitnton`, then `Remove-Item Env:HYBRID_IDENTITY_CONFIG -ErrorAction SilentlyContinue`, then `.\.venv313\Scripts\python.exe run_coach_dashboard.py`.
  3. Open http://127.0.0.1:8502.
- **Local analysis:** http://127.0.0.1:8540 (`python run_local_analysis.py`).
- **Evaluation:** http://127.0.0.1:8538 (`python -X utf8 scripts/evaluation_scope.py dashboard --label owner-review`).

On any of them: Overview → Start an analysis → upload a file or paste a path → choose the seconds; tick "Annotated video" for a render → **▶ Start analysis**. The result is saved to `outputs/analysis/` and appears under "Open a previous analysis". Your 14 earlier analyses now play back their annotated videos too.
