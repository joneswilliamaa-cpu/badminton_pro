# Why the dashboard cannot analyse a video, what was broken, and what was fixed (2026-11-03)

Written for the project owner.

## 1. Root causes

**`NO_VIDEO_IS_CLEARED_FOR_THIS_USE` and the disabled controls: a rights check, working as built, with no records to pass.**
- **The gate:**
  - the coach dashboard's Start an analysis panel (`streamlit_app/dashboard/views/overview.py: upload_panel`);
  - the Video Analysis page (`views/shots.py: _upload`);
  - the older app's page 02.

  Each asks `streamlit_app/services/video_eligibility_service.py: processing_status()`, which runs the project's rights gate (`src/stroke_temporal/data_readiness.py: validate_candidate`). While no video passes, both input boxes are disabled. The same check repeats at every later step: `pipeline_service.require_eligible_upload` / `adopt_local_path` / `AnalysisRun.run`, `scripts/analyse_video.py: main`, and `src/components/video_reader.py`.
- **When it arrived:**
  - The last commit (`530a38d`, 27 Oct) has none of this, so uploads and analysis ran directly then.
  - The gate is in uncommitted working-tree changes from 1–2 Nov: the COURTSIDE production round created the service, and the four-player doubles round put it on every video route. That round's brief listed "Video eligibility before processing", and its report records the refusal as what the brief asked for.
- **Why every video fails:** no record exists for any video. There are 0 rights declarations, 0 consent declarations, no candidate file, nobody holding the rights-review permission, and 0 review decisions. Of the 70 videos the project knows, 55 can never be cleared (2 BWF broadcasts, 53 research-dataset videos). Your own videos, such as the WhatsApp clips, need the five records described in `reports/VIDEO_CLEARANCE_OWNER_PACK_20261103.md`.
- **It is a genuine refusal, not an exception.** Rendering every stored analysis on today's code raised no exception, and the restricted-video guard logged no file access (section 3).

**"Unknown error": not produced by this project.** The phrase exists nowhere in its code. It is Streamlit's own browser message, from `streamlit/static/.../FileUploader.*.js` when a file upload request fails without a reason, or from its connection manager.
- It could not be reproduced on today's code.
- A dashboard whose server stops shows "Connection error", not "Unknown error" (tested).
- **The dashboard on 8502 has been running since 26 Oct.** Many of its files have changed since, and a running Streamlit server keeps the modules it loaded, so it runs a mix of old and new code. It still shows the pre-guide warning, for example. It should be restarted (section 8).

**Real defects found and fixed.** They sit in the contract between the dashboard and the analysis script:
1. **A refusal by the script looked like a crash.** `scripts/analyse_video.py` re-checks the video and prints `@@REFUSED@@{code, reasons}` before exiting 3. `pipeline_service.AnalysisRun.run` parsed only `@@PROGRESS@@` and `@@RESULT@@`, so you saw `PIPELINE_FAILED: exit 3; no result record`. It now shows `VIDEO_NOT_ELIGIBLE: <reasons>`.
2. **A crash hid its cause.** A failed run reported only `exit N; no result record`. The detail now includes the script's last output line, normally the exception, and both start pages show the last lines in an expander.
3. **The script asked about the wrong use.** It always asked whether the video is cleared for `product`, even when started from the evaluation dashboard, which asks about `evaluation`. A video cleared only for evaluation would pass the dashboard's check and then fail in the script. The use is now passed to the subprocess (`VIDEO_ELIGIBILITY_USE`), which the service already reads. The records must still clear that use.

**Not defects (checked):**
- The research messages on Video Analysis ("DOMAIN DECISION REQUIRED…") sit inside its collapsed "research detail" expander.
- Coach dashboard test 16 expects two charts for a stored analysis that has no measured court positions. The page correctly shows only the speed chart and says why.

## 2. Stored analyses and uploaded videos

- **All 14 stored analyses still exist** (`outputs/analysis/*.json` plus the per-frame `.jsonl`) and **open on today's code.** Overview and Video Analysis were rendered for each in a fresh process: 0 exceptions, 0 attempts to open a video. Opening reads stored records only; no inference is re-run.
- **What is withheld:** playback of the annotated render, because its source video is not cleared ("The rights records do not clear this video, so it is not played here"). Starting a new analysis is withheld for the same reason.
- **The dashboard uses the right IDs.** Stored analyses are listed and loaded by `session_id` (`PS.list_analyses` / `PS.load_analysis`), and uploads are named by the first 32 hex characters of their sha256. The gate looks videos up by that digest, or by the exact `video_path` in a rights declaration.
- **Re-upload is not needed.** The five dashboard uploads in `outputs/uploads/` keep their digest names. Once a video's records exist, it is recognised from that file (paste its path in the path box) and its stored analysis plays again. The seven older analyses whose video sits on the Desktop or in Downloads are recognised once the rights declaration's `video_path` names that exact file.

## 3. Verification

| Check | Result |
|---|---|
| Every stored analysis (14) and the empty state: Overview and Video Analysis rendered on today's code, in fresh processes under the restricted-video guard (deny), with Desktop and Downloads also protected | 0 exceptions; 0 restricted-access attempts in 30 guarded processes; the gate warning only where it belongs |
| `tests/test_video_eligibility_routes.py` | 21/21, including new test 21 (the script's refusal, crash cause and rights use, with stand-in scripts on a generated clip). 3/3 mutants of the fixes caught. |
| `tests/test_video_eligibility.py` | 21/21 |
| The 19 suites that touch the edited files: eligibility, routes, rights gate, evaluation scope, hardening, flagged dashboard, four-player court, evidence panel, layers, increment, phase 5C, BST, failure isolation, frame sync, streamlit dashboard 110, unified coach dashboard 52, courtside_viz 21 | all pass except the two failures known before today: coach dashboard test 16 (above) and annotation app test 15 (since 22 Oct) |
| Full regression `prodprep_RUN_20261103T193915` (now the current record) | **VALID_PASS:** 86/86 modules, 3,525 passed, 4 failed (the same four known failures), 0 new; 0 restricted-video attempts in 130 guarded processes. **Caveat:** this round's fixes were made while it ran (about 20:30), so modules logged before then, including the routes suite with 20 tests, measured the earlier code. The suites that touch the edited files were re-run afterwards (row above). |

**Not verified:** a full new analysis of a real video from upload to saved result. No video is cleared, and no real footage may be run until one is. The pipeline's own tests (failure isolation, frame synchronisation) run on generated frames. The dashboard-to-script contract is tested with stand-in scripts. The full upload → analyse → reopen path on a real video is the first thing to run once one is cleared.

## 4. What works end to end, and what is blocked

| Step | State |
|---|---|
| Open the app; open any stored analysis; Overview, players, rallies and statistics from stored records; export | **Works** |
| Play the annotated render of a stored analysis | **Blocked:** the video is not cleared |
| Upload or select a video, start an analysis, progress, view results, save, reopen | **Code path in place; blocked** until one video is cleared. The panel then opens by itself, with no switch. |
| Hitter attribution, landing, evidence panel, overlay | evaluation only (8538); production off |
| Court consensus, production features | blocked (`reports/PRODUCTION_READINESS_20261103.md`) |

## 5. Changes (backups in `outputs/stroke_classification/rollback/analysis_workflow_fix_20261103/`)

| File | Change |
|---|---|
| `streamlit_app/services/pipeline_service.py` | `AnalysisRun.run`: reads `@@REFUSED@@`; adds the last output line to a failure; passes the process's rights use to the script |
| `streamlit_app/dashboard/views/overview.py`, `views/shots.py` | on a failed run, an expander with the last lines the analysis printed |
| `tests/test_video_eligibility_routes.py` | test 21 |

No gate, rights record, flag, model, threshold, manifest or taxonomy was changed.

## 6. How to run the app and analyse an eligible video

1. **Restart the coach dashboard on today's code.** I could not: the environment's permission check refused stopping the running server.
   1. Stop the old one: close its terminal, or in PowerShell run `Get-CimInstance Win32_Process | ? { $_.CommandLine -like '*--server.port 8502*' } | % { Stop-Process -Id $_.ProcessId -Force }`.
   2. Start it: `cd E:\badmitnton`, then `Remove-Item Env:HYBRID_IDENTITY_CONFIG -ErrorAction SilentlyContinue`, then `.\.venv313\Scripts\python.exe run_coach_dashboard.py`.
   3. Open http://127.0.0.1:8502.
2. **Clear one video you hold the rights and signed consent for.** Follow `reports/VIDEO_CLEARANCE_OWNER_PACK_20261103.md`. Check it with `.\.venv313\Scripts\python.exe -X utf8 scripts\video_clearance.py --sha256 <hash> --use product`; exit 0 means cleared.
3. **Analyse it.** Overview → Start an analysis:
   1. The box is now open. Upload the file, or paste its path (for an existing upload, `E:\badmitnton\outputs\uploads\<digest>.mp4`).
   2. Choose the content and the seconds to analyse; tick "Annotated video" for a render.
   3. Press **▶ Start analysis**. Progress shows frames processed; when it finishes the result loads.
   4. It is saved as `outputs/analysis/upload_<id>.json`, and it is listed under "Open a previous analysis".
