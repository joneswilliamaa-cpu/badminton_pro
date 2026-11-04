# courtside_viz

COURTSIDE-style visualization over **this project's** models and events.

This package draws four things the project's renderer does not:
- **pose skeletons**;
- **a fading shuttle trail**;
- **a marker at each contact**, with what the stroke model did;
- **a top-down mini-court** with live player positions.

It also draws a **court-space replay**, built from records alone.

The drawing ideas come from COURTSIDE (`jayclim/BadmintonAI`, MIT, commit `5c356f05`; notice in `LICENSE_COURTSIDE.txt`).

**What it never does:**
- run a model of its own;
- replace this project's models;
- add a dependency, or import Ultralytics/YOLO;
- enable a flag.

The audit behind it is `reports/COURTSIDE_INTEGRATION_AUDIT.md`.

## Run

```powershell
# the viewer (synthetic demo + stored analyses, court-space only)
.venv313\Scripts\streamlit.exe run courtside_viz/app.py --server.port 8537

# tests and the mutation check
.venv313\Scripts\python.exe -X utf8 courtside_viz/tests/test_courtside_viz.py
.venv313\Scripts\python.exe -X utf8 courtside_viz/tests/mutation_check.py
```

## The integrated path (`orchestrator.run`)

1. **Gate.** The project's rights gate checks the sha256 the caller names, for the intended use `product`, from the records alone. Nothing is read unless the records clear it.
2. **Bytes.** Only then is the file hashed. It must be the cleared bytes.
3. **Perceive.** `src.unified_pipeline.UnifiedPerceptionPipeline` runs RF-DETR (person, racket, shuttle), **ViTPose**, the project's tracker and its court component.
   - It is configured as `scripts/analyse_video.py` configures it, in **one pass**.
   - The records stay in memory: nothing is written to `outputs/analysis`.
4. **Analyse.** `contact_stroke_service.analyse` (the contact detector plus the served stroke classifier, loaded once per process), then `contact_identity_service.apply`.
5. **Diagnose.** `stroke_report_diagnostics.diagnose`: the court check, and one outcome per contact.
6. **View.** `adapter.build`, then `render.render_video`. Rendering is a second decode of the **same cleared video**; there is no second inference.

## What the view shows, and what it refuses to show

| field | shown as | never |
|---|---|---|
| player box | its **tracker id** (`T7`), a transient id | a person's name; a tracker id is not an identity |
| hitter of a contact | the identity layer's player, when it resolved one | the nearest box; otherwise `UNATTRIBUTED` |
| stroke | the label and its **score** (uncalibrated), only when the outcome is `PREDICTED` | a label for `ABSTAINED`, `ATTRIBUTION_UNRESOLVED`, `INVALID_FEATURES`, `MODEL_UNAVAILABLE` or `NOT_INVOKED`; those show their outcome instead |
| court position | only from a frame whose own court passes `court_policy.check_quad` | positions from a flipped, mirrored or degenerate court; that frame says "court failed check" |
| shuttle | image position, trail | a court position: this pipeline does not measure one |

## Side-first attribution and landings (off by default)

Two additive layers from `src/contact_events/` (`trajectory_layers.py`) can be attached to the analysis on the gated path, between the analysis (step 4) and the diagnostics (step 5). Their switch is `config/contact_trajectory_layers.json`, and the file does not exist, so both are off. Both are BLOCKED features in `src/contact_events/rollout.py`.

| layer | in the view | never |
|---|---|---|
| side-first hitter attribution | a line under the call: `side-first (unverified): T2 bottom`, or `side-first: UNKNOWN <reason>` | in place of the event's `player`; a track is not a person |
| landing estimate | a cross in a circle of its uncertainty on the mini-court and the replay, marked `est. IN` / `est. OUT` / `est. UNCERTAIN`, with the legend `landing = estimate, unverified`, for 45 frames after the landing frame; the replay text reads `landing (est.) IN +/-0.10 m, unverified` | on a frame whose own court fails the check; a landing for a mid-rally flight |
| a REFUSED landing | the replay text reads `landing refused: <reason>` for 45 frames after the rally's final contact | a cross, a circle or any position |

The side is decided only when the shuttle's path AND the contact detector agree, so a serve (no shuttle seen before it) shows `side-first: UNKNOWN SIDE_UNRESOLVED`. Positions are reported to 0.01 m, and the uncertainty is rounded up.

Both read the SAME result and records: no second perception, analysis or decode. With the switch off, the result, the view and the drawing are exactly what they were before the layers existed. Accuracy of both is NOT_MEASURED (no ground truth is cleared for evaluation).

## Court frames

| frame | origin | y increases toward |
|---|---|---|
| project (records, quads) | far-left corner | the **near** baseline |
| COURTSIDE | near-left corner | the **far** baseline |

`court.project_to_courtside` is the one conversion (y' = 13.40 − y). Mixing the two frames without it would put every player on the wrong half. Tests 1–3 pin the orientation, and that a flipped or mirrored court places nobody.

## Synthetic demo

The demo's synthetic world is built outside the repository by `four_player_annotation/demo.build`:
- its rights records clear `product` for **its own synthetic video only**;
- the project gate refuses any other bytes.

**What is real, and what is invented:**
- **Real:** the stroke model is the project's served checkpoint, loaded through the dashboard's loader with weights-only loading forced.
- **Invented:** the two contacts are fixed by a labelled stand-in, `demo.StubContactDetector`. They are not detections.

## Limitations

- The package does not fix the court defect behind 0 named strokes on `upload_0fa84e5a3b`. It makes the defect visible ("court failed check") instead of drawing a flipped court. The fix is an owner decision; see the audit, section 5.
- The shuttle has no court position, so the replay cannot draw it on the court.
- On drawn synthetic frames, the real detectors find no players, so the end-to-end synthetic test feeds synthetic records to the analysis stage. The perception call itself is pinned by test 11. A real-model smoke run on the synthetic video is reported in the audit.
