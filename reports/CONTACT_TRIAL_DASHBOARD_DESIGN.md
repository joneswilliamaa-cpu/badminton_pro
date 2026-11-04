# Contact trial display: design

**For:** engineers and the project owner. The display itself is for people reviewing trial runs, not for coaches.

**What it is:** a **trial-only**, read-only display of the trial contact path's output.

**What it is not:** the production dashboard. That is unchanged, and this display is neither linked from it nor reachable from it.

```
python scripts/contact_trial_run.py                                   # produce trial results
streamlit run trial_apps/contact_trial_app.py --server.port 8541      # view them
```

## 1. Isolation

- **Location:** the app is `trial_apps/contact_trial_app.py`, **outside `streamlit_app/`**. Any entry script under `streamlit_app/` inherits `streamlit_app/pages/` through Streamlit's page auto-discovery, which would put the production coach pages (and their models) inside a trial app; memory `external-validation` records that hole. `trial_apps/` has no `pages/` folder.
- **Reachability:** no production entry point imports or links it (test 19).
- **Data:** it reads only `outputs/contact_stroke/trial/results/*.json`, or a folder named by `CONTACT_TRIAL_RESULTS`. It writes nothing.

## 2. What it shows

**Per trial run:**

| item | source |
|---|---|
| predicted contacts in the **scored** interval | `run_trial` candidates (warm-up and context events are never shown as results; their count is) |
| tracker state at the start of scoring | COLD, PARTIAL, REINITIALISED_BY_CUT or WARM, with the cuts in the warm-up and the frames since the last cut; a warning unless WARM |
| timestamp quality | the timing class, nominal vs OpenCV fps, and the largest drift of `index / fps`; a **warning listing every timestamp gap** inside the interval; boundary snap notes |
| requested vs realised interval | seconds |
| model and inference configuration | trial version, model and detector version, threshold and its level, candidate-config sha256, frame reader, reader verification |

**Per predicted contact:**

| column | meaning |
|---|---|
| Frame / Time (pts, s) | the frame reference and its authoritative presentation time |
| index/fps would say (s) | what the production convention would display, so a drift is visible |
| Status / Reason | CONFIRMED, UNRESOLVED (with the abstention reason) or REJECTED |
| Score (uncalibrated) | the detector's peak sigmoid, labelled uncalibrated |
| Shuttle detections nearby / offsets | count and frame offsets within ±7 frames |
| Racket near / Wrist visible | evidence availability at the peak |
| Player (local track) | a local track number, never a persistent identity or a name |
| Label | **UNVERIFIED** on every row |

## 3. Personal data

**Nothing personal is shown:**

- no video file name: a video is `sha256:<12 hex>`;
- no player name: BFMD and FineBadminton file names carry players' names;
- no frame image.

**Results are masked when written.** `contact_trial_run.py` drops the video id and keeps only the local track, side and association status of the candidate player.

**Test 18** renders the app with Streamlit's `AppTest` and checks:

- the UNVERIFIED label and the gap warning;
- the tracker-state warning;
- the per-row labels;
- that no `.mp4` name or player name appears.

## 4. Labelling of predictions

**Every surface says these are unverified model predictions:**

- a red banner at the top: "UNVERIFIED MODEL PREDICTION - not a validated contact … no accuracy figure applies to them";
- the per-row Label column;
- `unverified: true` in every result file.

The app quotes **no accuracy figure**; none exists for these events.

## 5. What is not done

- **No production change.** The coach dashboard's Contact & Stroke page still shows uncalibrated events with no per-event evidence. Adding the trial's evidence columns there would change production and needs authorization.
- **No live hosting.** The app is not started as a service. It runs on demand and was exercised through `AppTest`.
