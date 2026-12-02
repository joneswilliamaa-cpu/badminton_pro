# Dashboard validation report

For engineers and the project owner. Date: 2026-11-12. Result label: **SYNTHETIC_ONLY**.

## 1. Method

**Rendering:**

- All 25 production views were rendered by the real entry script
  (`streamlit_app/dashboard/app.py`) under Streamlit's AppTest, with the navigation preset to
  each section.
- Two states:
  - **no analysis loaded**;
  - **a synthetic singles analysis** with known facts: 2,669 frames, 8 rallies, per-player
    distances 151.27 m and 153.17 m. It was built by `evaluation/synthetic/analysis.py` and passed
    through the real persistent-identity post-pass.
- The services' storage folders were redirected to a temporary folder, so nothing was written
  under `outputs/`.

**Record:** `dashboard_views-20261112T054509Z-a0014e`. A first run with a faulty empty-state check
is superseded.

**Limits of AppTest:**

- It renders server-side. Browser layout, charts as drawn, video playback and annotated-video
  display were not exercised.
- The synthetic analysis names no video, so the playback pages were checked for exceptions only.

## 2. Results

| Metric | Value |
| --- | --- |
| Views / renders | 25 / 50 |
| Python exceptions | **0** |
| Views showing measurements with no analysis loaded | **0** |
| Views showing the shared empty state with no analysis | 18 of 25. The other 7 show their own content: the About page, two research views, two identity pages, Shots and Rallies |
| `st.error` elements | 5, all deliberate: the two research views (Stroke Classification, Stroke Analyst) label themselves "RESEARCH ONLY — NOT FOR PRODUCTION USE" in both states; Shots states that a domain decision on the DEFENCE class is required |
| Per-player distance shown where movement is shown | Overview, Players and Story show both players' exact values; Shots, Performance, Journey, Training and Analytics show the near player's value on their default selection |
| Distances agree with the record and the generator | yes: 151.27 / 153.17 m on every page that shows them (true 151.275 / 153.169) |
| Prediction and validation status stated | events pages state that every event is a prediction, that the video has no annotation, and that accuracy is not measured; model-validation figures are labelled as such |

### By view

| View | Empty state | Errors (both states) | Distance shown | States 8 rallies | Says "no rally was produced" | Render (s) |
| --- | --- | --- | --- | --- | --- | --- |
| overview | yes | 0 | both | — | **yes** | 12.5 |
| shots | own text | 1 (domain decision) | near | — | **yes** | 5.1 |
| events (Contact & Stroke) | yes | 0 | — | **yes** | — | 4.5 |
| rallies | own text | 0 | — | — | **yes** | 4.3 |
| players | yes | 0 | both | — | — | 8.6 |
| performance | yes | 0 | near | **yes** | — | 8.8 |
| points, court, patterns, film, lab | yes | 0 | — | — | — | 4.4 each |
| reports | yes | 0 | — | — | — | 5.0 |
| coach | yes | 0 | — | — | — | 8.5 |
| compare | yes | 0 | — (needs a second player chosen) | — | — | 4.4 |
| strokes | yes | 0 | — | — | — | 4.7 |
| story | yes | 0 | both | — | — | 4.4 |
| journey, training | yes | 0 | near | — | — | 4.4 |
| stroke_classification, stroke_analyst | own text | 2 each (research-only banner) | — | — | — | 4.3–4.4 |
| analytics | yes | 0 | near | — | — | 8.5 |
| identity | yes | 0 | — | — | — | 4.4 |
| whoami, identity_diagnostics, about | own text | 0 | — | — | — | 4.4 |

## 3. Finding: three pages contradict each other about rallies (O18, P1, open)

**On one analysis the dashboard gives three answers:**

| Page | What it shows |
| --- | --- |
| Contact & Stroke | "Rallies: **8**" |
| Performance | "**8** rallies" |
| Rallies, Overview | "Rally detection did not produce any rally for the current analysis" |
| Shots | "Total rallies **0**" |

**Root cause: three sources.**

1. `rally_service.summary` and `video_analysis_service.match_analytics` read only the rally records
   the pipeline's experimental rally layer wrote into the frames.
2. `contact_stroke_service._rally_block` falls back to segmenting the contact TCN's events when
   the pipeline published none, and says so.
3. Shots additionally renders an unmeasured count as **0**.

**Effect:** any analysis whose pipeline rally layer published no rally shows this contradiction.

**Why it is not fixed this round:** choosing the canonical rally source (the rule-based pipeline
layer or the TCN-contact segmenter) is a product decision, and three pages and their pinned tests
depend on it.

**Recommended fix:**

1. one rally source for every page: the shared contact/stroke result, which already records its
   source;
2. "Not available" instead of 0.

## 4. Status distinctions the brief asks for

| State | How the dashboard shows it |
| --- | --- |
| Inference available / disabled / model unavailable | the About page's "Runtime models" panel (from the release-readiness round) shows the policy state per role; the contact and stroke layers report a missing model as `contact_error` / `stroke_error` |
| Analysis incomplete / failed | stage board with ⚠️ rows and the reason ("every other section on this page still works") |
| Evaluation-only result | the evaluation scope dashboard (8538) is separate; nothing on the coach dashboard is labelled evaluation-only |
| Commercially approved result | none exists (0 of 7 core roles approved) |

The commercial inference-disabled state was not changed.
