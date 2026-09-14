# Streamlit Dashboard — Production Report

> The dashboard makes the system easier to use. It does not make the system appear more validated than it is.

A UI and orchestration layer over the existing pipeline. It runs no inference, computes no analytic, and cannot enable, promote or reconfigure anything.

## Startup

```bash
python run_dashboard.py          # → http://127.0.0.1:8501
```

Binds to loopback only. Streamlit's default binds every interface, and this app exposes analysis controls and a local model.

## Files created

```
streamlit_app/__init__.py
streamlit_app/app.py
streamlit_app/config/dashboard_config.yaml
streamlit_app/pages/01_Video_Analysis.py
streamlit_app/pages/02_Player_Performance.py
streamlit_app/pages/03_Shot_Analysis.py
streamlit_app/pages/04_Rally_Analysis.py
streamlit_app/pages/05_Match_Analytics.py
streamlit_app/pages/06_AI_Performance_Analysis.py
streamlit_app/pages/07_System_Status.py
streamlit_app/pages/08_Validation.py
streamlit_app/services/__init__.py
streamlit_app/services/analytics_service.py
streamlit_app/services/evidence_service.py
streamlit_app/services/llm_service.py
streamlit_app/services/pipeline_service.py
streamlit_app/services/session_service.py
streamlit_app/ui/__init__.py
streamlit_app/ui/charts.py
streamlit_app/ui/components.py
streamlit_app/ui/status_badges.py
streamlit_app/ui/tables.py
streamlit_app/ui/video_viewer.py
src/tests/test_streamlit_dashboard.py
STREAMLIT_DASHBOARD_REPORT.md
STREAMLIT_DASHBOARD_TEST_REPORT.json
```

## Integration points

| Dashboard layer | Calls | Never does |
|---|---|---|
| `pipeline_service` | `scripts/analyse_video.py` → `src.unified_pipeline` | open a model, re-implement a detector |
| `analytics_service` | reshapes `player_performance` / `match_analytics` output | derive a metric the pipeline did not emit |
| `llm_service` | `src.llm_performance_analysis` engine and validators | bypass a validator, substitute a model |
| `evidence_service` | wraps pipeline `{value, unit, status}` blocks | rewrite a status or invent a value |
| video annotation | `src/components/renderer.py` via `--annotate` | draw boxes in the UI |

The overlay checkboxes are the renderer's own `draw_court` / `draw_players` / `draw_rackets` / `draw_shuttle` switches passed through, so there is no second definition of what a player box looks like.

## Test results

| Suite | Result |
|---|---|
| Complete existing suite | **2,351 passed, 0 failed** across 39 modules |
| New dashboard module | **72 passed** (`test_streamlit_dashboard.py`) |
| Existing tests modified | **0** |

Every page is rendered through Streamlit's own `AppTest` harness, with and without an analysis in session state. A clean server log does not prove a page works: the script only executes when a session connects, so an exception can sit behind a page that loads.

### End-to-end on real footage

- **s Ashith & Amrutha - ALL INDIA SENIOR RANKING TOURNAMENT - Trim.mp4** — 1280x720 at 30.003 fps, codec `h264`
- 180 frames in 66.3s (**2.86 FPS** processing against 30.003 FPS source)
- 4 player tracks · 1 rally candidates · 1 contact events · 1 shot predictions
- Evidence: **{'MEASURED': 244, 'UNAVAILABLE': 40}** — **0 validated**
- Display-rule violations: **0**
- Data-quality flags raised: ['IMPOSSIBLE_SPEED_SAMPLES', 'IMPOSSIBLE_SPEED_SAMPLES']

### Negative control

- **21_ Video.mp4** (football) declared as another sport
- 180 frames · **3 player tracks detected** · 0 rallies · 0 contacts
- Validated contacts **0** · shots **0** · rallies **0** · player-performance claims **0** · match claims **0**
- Verdict: **PASS**

> the detectors fire on this footage and their candidates are counted above. The dashboard is safe because nothing turns a detection into a validated claim, not because it went quiet.

### Determinism

- Rendered values identical across runs: **True**
- Evidence IDs identical: **True** — verdict **PASS**

## Qwen2.5-1.5B

| Property | Value |
|---|---|
| Declared model | `Qwen2.5-1.5B` |
| Present | True |
| Verified | True |
| Parameters | 1,543,714,304 |
| Architecture | `['Qwen2ForCausalLM']` |
| Substitute used | False |

`Qwen3-VL-8B-Instruct` is cached on this machine and is never used. If the declared model were absent the dashboard would show `MODEL_ABSENT`, disable generation, and keep every other page working.

**It is a base model, not instruction-tuned.** It frequently fails to emit the JSON the evidence contract requires, so `INVALID_MODEL_JSON` is the expected outcome rather than a fault. An answer containing a claim without a valid evidence reference is withheld and the refusal shown instead.

## Final dashboard status

| Dimension | State |
|---|---|
| Runtime | **ONLINE** |
| Pipeline | **ENABLED** |
| Evidence | **NOT_VALIDATED** |
| Validation overall | **REFUSED_INSUFFICIENT_EVIDENCE** |
| Components validated | **0** |
| Components promoted | **0** |

## Known limitations

1. **Nothing is validated, and the dashboard says so on every page.** No output of this pipeline has been compared to a human label, because no human label exists in the repository. Movement and tracking are `MEASURED`; contact, shot and rally figures are `NOT_VALIDATED`.
2. **The LLM usually refuses.** The declared model is a base model. This is the grounding layer working, but it means the AI page returns refusals more often than answers.
3. **No real-time claim.** Measured throughput is roughly 3 FPS against 30–60 FPS sources — about a tenth of real time. The shuttle detector alone costs ~203 ms per frame.
4. **Overlay changes need a re-run.** Renderer overlays are burned into the annotated video at analysis time. The UI separates these from frame-inspector overlays, which toggle instantly.
5. **Player identity is per-clip.** A record is a tracker id, not a person. `global_player_id` is null everywhere, and tracks split on occlusion or camera cuts, so there are often more records than people.
6. **Score, winner, points and tactics are `UNAVAILABLE`, not zero.** This pipeline observes no score, no serve order and no point outcome, so those quantities do not exist here.
7. **Court-referenced metrics can carry impossible values.** Some speed samples exceed the human sprint record; these are tracking or homography artefacts. They are counted and flagged rather than filtered, because a filter chosen to remove a known bad case is fitted to it.

## What the dashboard cannot do

Change a checkpoint · change model weights · change pipeline configuration · modify the evaluation policy · modify ground truth · open the frozen evaluation · promote a component. Promotion remains an explicit backend operation, and no control here performs one.
