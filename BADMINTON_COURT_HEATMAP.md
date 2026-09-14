# Real Badminton Court Heatmap — Acceptance

```
REAL BADMINTON COURT:          IMPLEMENTED
COURT GEOMETRY:                IMPLEMENTED
NET:                           IMPLEMENTED
SERVICE LINES:                 IMPLEMENTED
FULL COURT VIEW:               IMPLEMENTED
HEATMAP OVERLAY:               IMPLEMENTED
PLAYER FILTERING:              IMPLEMENTED
CROSS-VIDEO ISOLATION:         PASS

ANALYTICS MODIFIED:            0
EVIDENCE MODIFIED:             0
TRACKING PIPELINE MODIFIED:    0
COURT COORDINATE DATA:         0
IDENTITY MAPPING:              0

VALIDATION STATUS:             NOT_VALIDATED
```

---

## What changed

Two files:

- **`streamlit_app/ui/badminton_court.py`** (new, 330 lines) — the court. Geometry
  constants, `get_court_geometry()`, `draw_court_background()`, `draw_badminton_court()`,
  `apply_court_axes()`, `add_court_heatmap()`, `add_position_points()`,
  `create_court_heatmap()`, `create_court_scatter()`, `split_on_court()`.
- **`streamlit_app/ui/interactive_charts.py`** — `court_heatmap()` and `court_scatter()`
  became thin Streamlit wrappers over it. Nothing else in that module was touched.

Both dashboards pick the new court up through the same call they already made, so the
technical dashboard's Court Analysis page and the coach dashboard's Pillars 1 and 4 all
show it without a change of their own.

## The finding: 8% of tracked positions are not on the court

The stored run has positions at **x = 6.92 m** on a 6.10 m court and **y = −0.10 m to
15.90 m** on a 13.40 m one — **19 of 240 samples, 7.9%**, outside the court rectangle.

Pinning the view to the court, as the brief requires, necessarily leaves them out of the
picture. Three ways to handle that, and only one is honest:

- crop the view to fit them — the brief rules this out, and it is what made the old chart
  unreadable;
- clamp them onto the boundary — this invents a position the tracker never reported, and
  it lands exactly where a real one would;
- **plot what is on the court and say how many are not.** The chart does this:

  > ⚠ 19 of 240 tracked positions fall outside the court rectangle and are not plotted.
  > They are left where the tracker reported them rather than moved onto the court.

Worth knowing: off-court positions and the 140 m/s speed samples are consistent with the
same cause — homography error. This chart does not fix that, and does not hide it.

## Geometry

The width and length are **imported** from the analytics component that produced the
coordinates (`visual_descriptor` → `src.components.player_performance`), not restated.
A chart declaring its own 6.10 and 13.40 would keep drawing a court after the pipeline
changed its mapping, and the positions would land in the wrong places on a picture that
still looked correct. `test_05` asserts the import and the absence of the literals.

Three official dimensions are declared once here — `SINGLES_WIDTH = 5.18`,
`SHORT_SERVICE_FROM_NET = 1.98`, `DOUBLES_LONG_SERVICE_FROM_BASELINE = 0.76` — and
everything else is derived, so one change cannot leave a stale line:

| Line | Position | Derived from |
|---|---|---|
| Net | 6.70 m | `COURT_LENGTH / 2` |
| Singles sidelines | 0.46 m, 5.64 m | `(COURT_WIDTH − SINGLES_WIDTH) / 2` |
| Short service lines | 4.72 m, 8.68 m | `NET_Y ± 1.98` |
| Doubles long service lines | 0.76 m, 12.64 m | baseline ± 0.76 |
| Centre lines | x = 3.05 m | `COURT_WIDTH / 2` |

## Layer order

```
background rect (layer="below")  →  Histogram2d  →  court lines (layer="above")  →  optional markers
```

Court lines are Plotly shapes with `layer="above"`, so the density **cannot** cover the
net or a service line — `test_13` asserts every line carries that layer.

## Full court, always

`range=[0, 6.10]` and `[0, 13.40]`, `fixedrange=True`, `scaleanchor="x"`,
`scaleratio=1`. The brief's mandatory case is a test: positions between 9 m and 13 m
still draw a court showing 0 m to 13.40 m (`test_16`).

Bins start and end at the court boundaries with `autobinx=False`/`autobiny=False`, so
Plotly never derives a range from the data (`test_19`–`test_21`). Two videos of the same
court therefore produce comparable pictures.

## Nothing is invented on it

- No smoothing, no `zsmooth`, no KDE, no interpolation — `test_23` scans the code.
- An empty bin is **fully transparent** (`rgba(…, 0.00)`), so the court shows through it.
  A filled zero bin would read as a measurement of none rather than as no measurement.
- No positions at all draws **no density trace** — the court is still drawn, and the
  message says the absence is not a zero (`test_30`, `test_31`).
- The colour legend says "Tracked positions". Not performance, dominance or court
  control — `test_24` asserts those words are absent.
- The caption states what an empty area means and does not say "avoided", "never went"
  or "performed poorly" (`test_33`).

## Hover

> Court position · Width: 3.20 m · Length: 10.40 m · Observed samples: 8

No evidence id, no metric path, no `tracking_quality.*` (`test_25`).

## Tests

```
Existing                                  3309
New in src/tests/test_badminton_court.py    50
Total                                     3359
Failures                                     1  (pre-existing, unrelated — see below)
```

## The one failing test, and why it is not this change

`test_interactive_dashboard.test_28_the_video_digest_comes_from_content_not_a_filename`
fails. It is not caused by this work and does not touch either file changed here.

**Cause.** The test takes the most recent analysis on disk and asserts its video digest
is a content hash. A new analysis appeared today — `upload_af9cbeec82`, created 22:15 —
produced from a video **adopted from a local path** rather than uploaded. `adopt_local_path`
does not hash the file, so `cache_service.video_digest` correctly returns
`UNKNOWN:video_digest`, and the assertion fails. `upload_d77844af3d` (29 Aug) is the same
case; the test only started failing when a path-adopted run sorted last.

**Why I have not fixed it.** The fix belongs in `pipeline_service.adopt_local_path`
(hash the file on adoption), which is outside this brief's allowed scope of `ui/`. It is
your call whether the digest should be computed there or the test should accept
`UNKNOWN` as a legitimate state — `cache_service`'s own docstring says an absent
component is recorded as absent rather than dropped, which argues for the latter.

**What already protects you.** Both path-adopted analyses share the digest
`UNKNOWN:video_digest`. The `dashboard_state.cache_key` change from the earlier redesign
folds the video scope into the key, so they do **not** share a cache entry — which is
exactly the collision that fix was written for, now demonstrated on real data.

## What did not change

No analytics value, evidence status, tracked coordinate or identity mapping differs.
`test_46` asserts every plotted point is an original object from `court_points`;
`test_47` re-renders the court and compares the bundles' cells before and after.
`test_41` asserts the court module never reaches for frames, bundles or an analysis — it
plots what it is handed, which is what keeps cross-video isolation a property of the
call rather than a promise of the chart.
