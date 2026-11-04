# Shots → Video Analysis: navigation and live-video workflow

The **Shots** page is now the primary uploaded-video workflow. **Rallies** reads what it
produced. **Classifier** is explicitly research-only. Nothing was retrained, promoted or
overwritten.

---

## 1. The finding that shapes everything else

**No validated classifier is compatible with the live pipeline's feature domain**, so the
Shots page names no stroke. This is not a gap in the implementation — it is the honest
state of the repository, and the brief anticipated it ("If no validated live-compatible
classifier exists, still provide … Do not invent specific stroke labels").

The approved B-10 model was fitted on ShuttleSet22's human annotations. All ten of its
feature names also exist in this project's own nineteen, so slicing ten out and calling
the model **would run cleanly and return confident labels that mean nothing** — nine of
the ten have almost no distributional overlap (normalised court fractions against metres,
bearings in (-180, 180] against [0, 360)).

So every live event carries:

```
STROKE_CLASSIFICATION_UNAVAILABLE
UNAVAILABLE - no validated classifier is compatible with the live pipeline feature domain.
```

…with `predicted_label` and `confidence` null, and everything that **is** measured
reported in full beside it: player, frame, timestamp, tracking, rallies, movement.

What a live analysis actually yields today, measured on a stored run:

| layer | result |
|---|---|
| Player detection | **works** — detections, tracks, court positions, provenance split |
| Racket detection | **works** |
| Shuttle tracking | **works**, reported by provenance (detected / recovered / predicted) |
| Stroke events | contact **candidates** only, never named |
| Rally segmentation | **works** — e.g. `upload_af9cbeec82` yields rallies, longest 6.8 s |
| Movement analytics | **works** — court distance from measured positions only |

---

## 2. The architectural constraint I had to work within

The Shots view is guarded by its own module. `test_shot_serve_dashboard` reads the file
and rejects:

| guard | forbids |
|---|---|
| `test_23` | `classify`, `predict`, `proximity` in code |
| `test_24` | `-`, `*`, `/`, `**`, `%` on a measurement — **including `%` string formatting** |
| `test_25` | `from src.components`, `cv2`, `torch`, anywhere in the file |
| `test_26` | any stroke name written into the page |
| `test_27` | charts; and requires "counts are not available" to remain |
| `test_56` | an `or 0` fallback |

Those guards are right: a page that computes is a page that can quietly disagree with the
service behind it. **So all logic went into a new service**,
`streamlit_app/services/video_analysis_service.py`, and the view renders it. That is the
architecture the guards were written to enforce, so the brief and the repository agree
once the work is placed correctly.

All 77 of that module's tests still behave exactly as before.

---

## 3. Three defects found while building

**A count that flattered.** Reading the per-frame contact block directly reported **20
events from 20 frames**, because a frame with no contact still carries a block whose
status is the string `NONE`. The capability layer reported 0. Fixed by delegating to
`shot_event_service.shot_events`, which keys by the pipeline's own `event_id`.
(`test_08`)

**A test that asserted a false equivalence.** My first `test_08` pinned the event count to
`stroke_capability["events"]`. Those count different things — the latter counts frames
carrying shot *features*, and an `AMBIGUOUS` contact event has no features and is still an
event (3 vs 2 on a real run). The test now asserts the substance: rows are delegated, and
strictly fewer than the frames.

**A page that could not open its own data.** After the rewrite, Shots was the primary
workflow but could only reach an analysis by going to Overview. An "Open a previous
analysis" control now reads through the same `pipeline_service` loader.

---

## 4. Navigation

The required order **already matched** — no reordering was needed:

```
Overview  Performance  Players  Compare  Strokes  Shots  Rallies
Match Story  Journey  Training  Classifier  Analyst  Analytics  AI Coach
```

Only the titles and subtitles changed to match the new responsibilities. Labels and icons
are pinned by `test_coach_dashboard.test_07` and were left alone.

| page | title | subtitle |
|---|---|---|
| Shots | **Video Analysis** | Upload a match, then events, rallies and analytics |
| Rallies | Rally Analysis | Rallies from the analysis the Shots page produced |
| Classifier | **Research Classifier Validation** | Held-out testing only; not the video workflow |

Registry consistency is asserted by `test_30` (every entry resolves to a registered,
callable page and back), `test_31` (no entry missing a field, no duplicate label) and
`test_29` (exact order).

---

## 5. Shared session state — the existing one

No new store. `st.session_state["analysis"]` is set by Shots and read by
`state.context()`, which is the single loader every page already uses. Rallies, Analytics,
Match Story and AI Coach therefore see the same analysis by construction, not by copying.
`test_33` asserts it; `test_25` asserts Rallies runs no pipeline of its own.

---

## 6. Output contract

`video_analysis_service.session_payload()` returns every named key:

```
session_metadata  video_metadata  detection_events  tracking_events
stroke_events     rallies         analytics         warnings
prediction_exports
```

`prediction_exports.predictions` is an empty list with the reason attached, and names
`stroke_review_service` as the separate owner of manual corrections — original inference
output and corrections are never merged.

---

## 7. Test results

**New module `src/tests/test_video_analysis_workflow.py` — 34 passed, 0 failed**, covering
all 14 areas the brief lists.

Regression modules, run after every change:

| module | result | baseline | verdict |
|---|---|---|---|
| `test_video_analysis_workflow` | **34 / 0** | new | — |
| `test_shot_serve_dashboard` | 75 / 2 | 75 / 2 | identical |
| `test_stroke_rally_dashboard` | 57 / 1 | 57 / 1 | identical |
| `test_stroke_classification_dashboard` | 15 / 0 | 15 / 0 | identical |
| `test_stroke_analyst_dashboard` | 52 / 0 | 52 / 0 | identical |
| `test_coach_dashboard` | 76 / 0 | 76 / 0 | identical |
| `test_streamlit_dashboard` | 110 / 0 | 110 / 0 | identical |
| `test_interactive_dashboard` | 66 / 1 | 66 / 1 | identical |
| `test_rally_segmentation` | 113 / 0 | 113 / 0 | identical |

**Pre-existing failures** (unchanged by this work, all present in the `full_suite3`
baseline of 2026-09-16): `test_shot_serve_dashboard` test_12 and test_35,
`test_stroke_rally_dashboard` test_20, `test_interactive_dashboard` test_28,
`test_ai_analysis_ui` test_02.

**Newly introduced failures: none.**

The complete suite is running. Baseline for comparison is `full_suite3`: 97 modules,
5116 passed, 18 failed, 11 modules not clean. Numbers will be reported against it when it
finishes; this report does not claim a whole-suite pass it has not seen.

---

## 8. Files changed

| file | change |
|---|---|
| `streamlit_app/services/video_analysis_service.py` | **new** — all workflow logic |
| `streamlit_app/dashboard/views/shots.py` | video workflow added first; research sections moved into an expander, none deleted |
| `streamlit_app/dashboard/views/rallies.py` | reads the Shots analysis; brief's empty state; seek-to-Shots link |
| `streamlit_app/dashboard/views/stroke_classification.py` | relabelled "Research classifier validation"; B-10 / B-5 scope stated |
| `streamlit_app/dashboard/components/navigation.py` | titles and subtitles only |
| `src/tests/test_video_analysis_workflow.py` | **new** — 34 tests |

### Intentionally left unchanged

- **`pipeline_service.py`** — already owns upload, validation, `AnalysisRun`, progress and
  stored analyses. Reused, not duplicated.
- **`shot_event_service.py`, `rally_service.py`, `analysis_capability.py`** — the event,
  rally and capability sources. Delegated to.
- **`state.py` / `dashboard_state.py`** — the existing shared session state.
- **`overview.py`** — still offers upload; it is the landing page, and removing its entry
  point would break the path new users already know.
- **Every model artifact** — nothing retrained, no official run touched.
- **The Shots page's research sections** — kept whole. Each answers a question from an
  earlier brief, and the states they distinguish (`INACTIVE` / `NOT_DECLARED` /
  `SHOT_CANDIDATE`) are exactly what a summary would collapse.

---

## 9. Manual verification performed

Driven in a real browser at `http://127.0.0.1:8502`, **0 console errors** throughout:

1. Shots opens as **🎯 Video Analysis** with the uploader first, state `IDLE`.
2. The status block shows `RESEARCH_ONLY` / `DO_NOT_SHIP` / `False` and the
   classification-unavailable notice with its reason.
3. With no analysis: "No video analysis is available yet." plus an open-a-previous
   control.
4. Opening a stored run renders, in order: video preview → player detection and shuttle
   tracking → stroke events → rally analysis → match analytics (RESEARCH ANALYTICS,
   longest rally 6.8 s) → export.
5. Rallies shows "Rallies in this analysis", an "Open on the video" selector
   (`R001 at 0.2s`) and "Go to Shots".
6. Rallies with no analysis shows exactly the brief's empty state.
7. Classifier opens as **Research classifier validation** with B-10 official and B-5
   `PROVISIONAL_COMPARISON` side by side.

### Known cosmetic issue, not introduced here

Navigating between pages client-side can briefly leave a caption from the previous page in
the DOM (Streamlit identifies elements positionally). It clears on reload and affects the
pre-existing pages equally. Worth knowing; not a data or safety defect.

### Not verified end-to-end

I did not upload a new video and run the pipeline to completion in the browser — that is a
GPU job of minutes to hours depending on the clip. The upload, validation, state-machine
and progress paths are covered by tests, and the **result-rendering** path was verified
against a real stored analysis.
