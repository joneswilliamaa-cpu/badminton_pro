# Scoreboard OCR and the COURTSIDE-style match pages (2026-11-04)

Written for the project owner.

## 1. What was built

**Reference studied:** COURTSIDE (`jayclim/BadmintonAI`, commit 5c356f05, MIT), from the copy an earlier round audited. Its 441 BWF clips had already been deleted unopened. Files read:
- `src/badminton/scoreboard.py`, `labelfree.py`, `insights.py`, `analytics.py`, `export_web.py`, `render_overlay.py`;
- `docs/SCHEMA.md`, `docs/WEBAPP_DESIGN.md`, `docs/ADD_A_MATCH.md`;
- `web/components/`.

**Taken:**
- the OCR's algorithms: glyphs as connected components, numbers split at gaps, digits by normalised correlation against templates, a change accepted only when consecutive samples agree, a winner only for a single +1, a set boundary when a completed-game cell appears;
- the page design: score worm, rally-length win rates, clutch points, movement heat, response matrix, film room, AI lab.

**Not taken:**
- **Its fixed BWF-graphic geometry and its digit templates.** The templates were harvested from BWF broadcasts using ShuttleSet labels, which are third-party footage and research-only labels.
- **Its YOLO11 and ByteTrack runtime.** It is AGPL, and this project has its own pipeline.
- **Its Next.js app.** The pages are built in this project's Streamlit coach dashboard.

**No MongoDB or GridFS exists in this project.** Analyses are JSON and per-frame JSONL files in `outputs/analysis`. The scoreboard record follows the same file-based storage and analysis ID (`outputs/scoreboard/<analysis id>/`), so no migration was made.

### 1.1 Scoreboard OCR (`src/scoreboard/`, schema `scoreboard_ocr/1`)

| Requirement | Where |
|---|---|
| Region selection and calibration | `ocr.validate_calibration`: one box per row in the pixels of `frame_size`, scaled to other frame sizes; polarity; maximum cells; optional row names and game-1 ends. Edited live in the **AI Lab**. |
| Digit detection and recognition | `ocr.glyphs`: morphological top-hat, Otsu, components of digit height. Touching digits are split and held to stricter bounds. Digits by correlation against templates (`ocr.classify`). |
| Templates | `ocr.font_templates`, rendered from fonts. `ocr.harvest_templates` and `store.build_templates` use frames whose score you typed in the AI Lab. |
| Frame-level score | `ocr.read_frame`: READ / UNCERTAIN / UNREADABLE, each digit's correlation and margin, the reasons |
| Temporal voting | `score_state.accept`: a board state counts after 2 consecutive READ samples no more than 10 s apart; uncertain samples neither confirm nor break a run |
| Score history | `history` in the record: frame, timestamp, every cell, the confirming samples |
| Rally winner | `score_state.events` / `rally_winners`: one row +1 = that row won. Jumps, corrections and inconsistencies are flagged and never counted. |
| Set boundaries | GAME_END when a completed-game cell appears, or both scores reset on a board without game cells; checked against the rules (21 by two, or 30) |
| Side changes and the deciding game | `score_state.ends`: after each game, and in the deciding game when the lead first reaches 11. Absolute (near/far) when the game-1 ends are calibrated; otherwise relative to game 1, never guessed. |
| Confidence and uncertain flags | every reading; the bounds are in the record (`accept_score` 0.70, `min_margin` 0.06, split digits 0.80 / 0.12) |
| Inspection crops | `store.run` keeps the row crops of every uncertain or unreadable sample and of each accepted change (up to 80); the AI Lab shows them |
| Resumable, cached | readings appended per sample to `outputs/scoreboard/<id>/<cache key>/readings.jsonl`. The key fingerprints the calibration, templates, step and window. An interrupted run resumes; a changed calibration starts afresh. |
| One clock | frames are read through the pipeline's own `VideoReader` (and its eligibility check), so OCR frames and timestamps follow the analysis records' rule (source frame index; index / fps) |

### 1.2 Pages (coach dashboard, data from `streamlit_app/services/match_visuals_service.py`)

| Page | What it shows | What it says it cannot show |
|---|---|---|
| **Overview** (existing) | + the score read from the scoreboard, and the winner | — |
| **Points** (new) | match winner and game scores; a score worm per game, with dots coloured by rally winner; points won, best run, clutch points (18+); rally-length win rates (needs points matched to detected rallies); every settled point with its rally and the board's lag; end changes; flagged board changes | winners and errors by shot; serve and receive |
| **Court** (new) | per-player position heat on a true-proportion court, cells visited, tracked distance | shuttle landing map (the landing layer is evaluation-only) |
| **Patterns** (new) | stroke response matrix, rally openings, stroke mix, on request from the same cached result as Contact & Stroke, all labelled as unvalidated model output | serve types (not in the taxonomy); trends by game |
| **Film Room** (new), tab *Film room* | rally picker with score and winner; the video seeked to the rally (annotated render or source); 2D court replay per frame; shot timeline | — |
| **Film Room**, tab *AI overlay* | the pipeline's own annotated render (player boxes, IDs, court, rackets, shuttle); the per-frame overlay (pose skeletons, shuttle trail, stroke labels) through the existing overlay service | the per-frame overlay needs the frame size the trajectory layers record, so on the production route it is not drawn (`FRAME_SIZE_UNKNOWN`) |
| **AI Lab** (new) | what each stage produced (players, court, shuttle, rackets, pose per frame), tracker ids, stage timing, failures; the OCR workspace: calibration with live crops and readings, typing in the shown score, building templates, running the OCR, inspecting uncertain readings | accuracy of any model (no ground truth for this footage) |
| **Reports** (existing) | + the scoreboard record (JSON) and the settled points (CSV) | — |

### 1.3 Existing models connected

Nothing was retrained, and no weights, thresholds or taxonomy changed. The pages read what the existing chain stored:
- player detection, tracking and identity (records' `players`, `court_position`);
- pose (`pose`);
- shuttle and racket detection (`shuttle`, `rackets`);
- the per-frame court (`court`);
- the rally service;
- the served contact detector and stroke classifier, through the same cached `contact_stroke.result_for` as the Contact & Stroke page.

Two of the brief's names differ in this project:
- **Pose model:** this project uses ViTPose, not RTMPose.
- **Tracker:** it uses its own tracker in the unified pipeline; ByteTrack is not used.

**Doubles:** the four-player role and formation work already in the project was not extended. Doubles stroke attribution and shot classification remain untrained and blocked, as before.

## 2. Test results (generated footage only)

**OCR reading** (`tests/test_scoreboard_ocr.py` 01–04), 120 to 200 generated boards per condition:

| Templates | Board | READ correct | Read wrong |
|---|---|---|---|
| fonts | clean, fonts in the template set | 60–99% | **0** |
| fonts | noisy, blurred, JPEG; small digits | 1–97% (the rest flagged) | **0** |
| harvested from 30 labelled frames | small digits | 99% | **0** |
| harvested from 30 labelled frames | noisy TRIPLEX | 88% | **0** |
| any | a font thinner than the minimum glyph height (Hershey PLAIN) | 0% (all UNREADABLE) | **0** |

No condition produced a confidently wrong reading; every miss is flagged UNCERTAIN or UNREADABLE. Font templates alone are weak on small or unusual digits, so labelling a few frames in the AI Lab is the intended path for a real scoreboard.

**Match logic:** a generated best-of-three (114 points, with board lag, a hidden board during replays and one-frame glitches) gives:
- every rally winner correct;
- every game score and the match winner correct;
- the end changes after games 1 and 2 and at 11 in the deciding game;
- 0 flagged events.

Also tested:
- jumps, corrections, unfinished-game finals and boards without game cells are flagged or counted correctly;
- an interrupted run resumes to the same result, and a new calibration starts afresh;
- the page data contracts, including one clock (rally seconds × fps = frame);
- the pages render from a stored record.

The module passes 15/15.

**Complete data flow on a generated 65-second match video:**
1. The video was uploaded through the dashboard's own route.
2. The real pipeline (subprocess) analysed a 4-second window, and the result was stored and reopened.
3. The calibration was saved, with 4 labelled frames.
4. Templates were built and the OCR read the whole video through the real reader.

Results:
- **Games** 18-21, 21-13, 21-14 and the **match winner**, all correct.
- **End changes:** after games 1 and 2, and at 11 in the deciding game.
- **Rally winners:**
  - at a 0.2 s step: 101 of 108 settled, 0 wrong, the other 7 flagged as 3 score jumps;
  - at a 0.1 s step: 108 of 108.
- **Resume:** a second run read nothing new.
- **Pages:** Points, AI Lab, Court, Film Room, Overview and Reports rendered from the stored records without exception.

Every file the run created was removed. The real detectors find no players on drawn frames, so that run has no rallies to align to; rally alignment is tested on synthetic rallies.

**Suites:**
- **Full guarded regression `courtsideocr_RUN_20261104T014816`:** 87/87 modules (the new OCR module included), 3,547 passed, 4 failed (the same four known failures), 0 new failures.
  - The guard refused 4 opens of a video outside the repository, before any access. `src/tests/test_rally_story_stroke.py` and `test_stroke_rally_dashboard.py` render the newest stored analysis. That analysis is now one of your own, from last night, and under the video analysis policy its page opens the video.
  - Both modules were then pinned to the RECORDS rule (they test records, not footage) and re-run under the guard: 48 and 58 passed, 0 attempts.
  - Because of those attempts the run is recorded as history only. The current record stays `unrestricted_RUN_20261103T221116`.
- **Outside the runner:**
  - the OCR tests 15/15, eligibility 27/27, routes 21/21, streamlit dashboard 110/110, courtside 21/21;
  - coach dashboard 75/76: the known test 16, plus test 07's sidebar list updated for the new pages;
  - the annotation app's known test 15.

## 3. Unsupported metrics, and blockers

- **Winners and errors by shot, forced and unforced errors, and serve and receive splits.** They need validated shot outcomes and the server, which the project does not have.
- **Shot landing map.** The landing layer is on only in the evaluation scope.
- **Serve types.** They are not in the approved taxonomy.
- **Model accuracy of any kind.** There is no human ground truth for this footage.
- **The OCR on your own videos is not yet measured.** Calibrating and labelling a few frames of each scoreboard design in the AI Lab is the step that makes it read well. Its accuracy on your footage needs frames whose score you check.
- **Doubles stroke attribution and classification** stay blocked, as before.

## 4. Starting the application

1. Stop the old coach dashboard on 8502 and start it again on today's code:
   - `Get-CimInstance Win32_Process | ? { $_.CommandLine -like '*--server.port 8502*' } | % { Stop-Process -Id $_.ProcessId -Force }`
   - `cd E:\badmitnton`, then `.\.venv313\Scripts\python.exe run_coach_dashboard.py`
   - open http://127.0.0.1:8502.
2. Alternatively, use the local analysis dashboard: `python run_local_analysis.py` (127.0.0.1:8540).
3. Load an analysis, then **AI Lab → Scoreboard OCR**:
   - choose a time where the scoreboard is visible and move each row's box onto it;
   - type the score shown and press "Add this frame as a labelled frame" (repeat for 3 to 5 frames with different digits), then "Build templates";
   - press "Run scoreboard OCR".
4. Open **Points**, **Film Room** and **Overview** for the match.

Files and rollback: section 5.

## 5. Files

New:
- `src/scoreboard/__init__.py`, `ocr.py`, `score_state.py`, `store.py`, `synthetic.py`;
- `streamlit_app/services/match_visuals_service.py`;
- `streamlit_app/dashboard/views/points.py`, `court_map.py`, `patterns.py`, `film_room.py`, `ai_lab.py`;
- `tests/test_scoreboard_ocr.py`.

Changed:
- `streamlit_app/dashboard/components/navigation.py`: five sections;
- `streamlit_app/dashboard/app.py`: five views;
- `streamlit_app/dashboard/views/overview.py`: the score line;
- `streamlit_app/dashboard/views/reports.py`: two downloads;
- `scripts/contact_stroke_tests.py`: the new test module in the runner;
- `tests/test_video_eligibility_routes.py`: the Film Room in the gated-decoder inventory;
- `src/tests/test_coach_dashboard.py`: test 07's pinned sidebar list includes the five pages;
- `src/tests/test_rally_story_stroke.py`, `src/tests/test_stroke_rally_dashboard.py`: ask under the RECORDS rule, so they never open real footage.

Backups are in `outputs/stroke_classification/rollback/courtside_ocr_viz_20261104/before/`. To undo, restore those files and delete the new ones; `outputs/scoreboard/` holds only OCR records.
