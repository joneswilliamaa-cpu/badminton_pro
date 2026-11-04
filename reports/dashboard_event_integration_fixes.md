# Dashboard contact/stroke integration — verification and fixes

The integration this brief describes **already existed** when the brief arrived. This
round verified it, found six defects, and fixed five. Nothing was rebuilt.

---

## 1. What I got wrong first

I did not check for an existing integration before building one. I wrote
`streamlit_app/services/event_pipeline_service.py` and added a second set of contact /
stroke / rally / timeline / export sections to the **Shots** page, with 29 passing tests
and a 10/10 mutation campaign.

It was a duplicate of `contact_stroke_service.py` + `views/contact_stroke.py`, which the
brief forbids in two separate places ("Do NOT create a second dashboard", "Do not
duplicate inference logic inside the dashboard"). It was reverted in full:

- `streamlit_app/dashboard/views/shots.py` restored from backup (76 passed / 1 failed,
  its pre-existing baseline)
- `event_pipeline_service.py` and `test_event_dashboard_integration.py` removed from the
  tree and kept in the session scratchpad rather than deleted

The lesson is cheap to state and was not free: **inventory before building.** The nav
registry already had a `Contact & Stroke` entry, and one `ls` of `views/` would have
shown `contact_stroke.py`.

---

## 2. What already existed and needed no work

| requirement | where it already lived |
|---|---|
| Contact detection UI | `views/contact_stroke.py` `_contacts` |
| Stroke analysis UI | `_strokes`, `_distribution` |
| Video overlay | `_video`, `_overlay_controls` |
| Event timeline | `_timeline` |
| Rally view | `_rallies` |
| Player performance | `_players` |
| Confidence display filter | `_sidebar` |
| Unified event table | `_event_table` |
| CSV / JSON export | `_exports` |
| Processing states | `_stage_board` |
| Models loaded once | `contact_stroke_service.ModelBundle` |

The service holds the ML boundary: the view renders, the service loads each checkpoint
once per session, and `test_50_no_duplicate_ml_implementation_exists_in_the_dashboard`
enforces it.

---

## 3. The six defects

### 3.1 Two real defects in the integration

**A negation that did not negate.** `VALIDATION_METRICS["does_not_apply_to"]` read
`"the video currently loaded in this dashboard"`. That names the subject without saying
the figures do **not** describe it, so a reader skimning the `applies_to` /
`does_not_apply_to` pair could take it as the scope the numbers cover. Reworded to state
the exclusion outright. (`test_49`)

**A separator read as a division.** The overlay progress caption was
`"%d / %d frames" % (done, total)` — a format string, but the view's own guard rejects
the substring `" / "` anywhere in its code and cannot tell a separator from a division.
The guard is right not to guess, so the text moved to
`contact_stroke_service.progress_caption()`. (`test_45`)

### 3.2 Two unsatisfiable tests

`test_contact_stroke_dashboard._code_only` runs the source through `ast.unparse`, which
**normalises every string literal to single quotes**. Two assertions looked for
double-quoted forms:

- `test_18`: `'get("threshold")' in block`
- `test_47`: `'"events": V_EVENTS.render' in app`

Neither can ever appear in unparsed output, so the checks could not pass however the
code was written. Both are now quote-agnostic and assert the same substance: the slider
default comes from the detector's own threshold, and the view is routed in `app.py`.

### 3.3 Two regressions from the integration's own landing

**A class imported as a module path.** `contact_stroke_service.py` did
`from src.stroke.stroke_inference import StrokeClassifier` and then
`StrokeClassifier.load(...)`. `test_interactive_dashboard.test_67` walks every dashboard
file and resolves each `X.attr` against the module `X` came from, so it tried to import
a *class* as a submodule and died with `ModuleNotFoundError`. Now imported as a module
alias. This is the same trap that bit `DECLARED_PARAMETERS` earlier in this project.

**The navigation exhaustiveness guard.** `test_coach_dashboard.test_07` asserts the
section list is exhaustive. The integration added `Contact & Stroke` and renamed
`Strokes` to `Taxonomy` without naming either in the guard. Both are now named, and the
guard was re-verified to still refuse an unnamed extra section **and** a reordering, so
it was not merely widened.

---

## 4. Test results

| module | before | after |
|---|---|---|
| `test_contact_stroke_dashboard` | 46 / **4** | **50 / 0** |
| `test_coach_dashboard` | 74 / **2** | **75 / 1** |
| `test_interactive_dashboard` | 65 / **2** | **66 / 1** |
| `test_shot_serve_dashboard` | 76 / 1 | 76 / 1 |
| `test_stroke_rally_dashboard` | 58 / 0 | 58 / 0 |
| `test_streamlit_dashboard` | 110 / 0 | 110 / 0 |
| `test_stroke_analyst_dashboard` | 52 / 0 | 52 / 0 |
| `test_stroke_classification_dashboard` | 15 / 0 | 15 / 0 |

**Remaining failures, all pre-existing and none in the contact/stroke path:**

- `test_coach_dashboard.test_16` — the Players page. The test hardcodes `bd_player:
  "track_1"` while the analysis it picks keys players as `"<clip>:track_1"`, so no
  player is selected and the two charts never draw. Data-dependent on which analysis is
  last on disk. Out of scope here: the Players page is a working component.
- `test_interactive_dashboard.test_28` — video digest, baseline.
- `test_shot_serve_dashboard.test_12` — shot candidates, baseline.

---

## 5. The nine-class question

The brief names nine classes including **High Serve** and **Low Serve**. The trained
checkpoint has **twelve** BFMD source labels and no serve-height distinction at all:

```
block  clear  drive  drop  flick_serve  lift
net_kill  net_shot  press  push  serve  smash
```

The existing integration already handles this correctly and did not need changing:
`requested_classes_emittable: 7`, an `in_requested_nine` flag per class, and a
distribution rendered over "the nine requested names plus the trained extras". Seven of
the nine are emittable; **High Serve and Low Serve are not**, because BFMD records
`serve` and `flick_serve` and a height split would be invented.

`player_id` is likewise null throughout — the pipeline emits a court side and never
renames a pose row into a person.

---

## 6. Launch

```bash
.venv313/Scripts/python.exe run_coach_dashboard.py     # http://127.0.0.1:8502
```

The page is **Contact & Stroke** (`?section=events`). Verified serving HTTP 200.
Playwright was unavailable this session (its MCP server timed out), so the rendering
evidence is the module's own Streamlit `AppTest` checks, which pass.
