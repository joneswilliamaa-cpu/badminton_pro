# Production dashboard cleanup

The dashboard now exposes nine user-facing pages. Seven research screens were removed
from navigation and **kept**, two reported crashes were fixed, and the obsolete
classifier gate was replaced with one that reads reality.

No model was retrained, no backend component was modified, and no research code was
deleted.

---

## 1. The navigation

```
🏠 Overview      🎥 Video Analysis   🎯 Contact & Stroke
🏸 Rallies       👤 Players          📊 Performance
📄 Reports       🤖 AI Coach         ⚖️ Compare
```

**Compare was kept** because the brief said to keep it only if it works: it renders
without exception both with an analysis loaded and without one.

### Hidden, not deleted

`Taxonomy`, `Training`, `Classifier`, `Analyst`, `Journey`, `Match Story`, `Analytics`.

Each row stays in the registry with `production: False`. They are absent from the
sidebar and the mobile bar, and they still route — `?section=training` still opens.

That distinction is deliberate. Several test modules walk `NAV.KEYS` and assert every
key resolves to a view, the AI Coach navigates by key, and the research workflow reaches
these screens directly. **Deleting the rows would have broken routing rather than tidied
it.** `test_04` walks every hidden key and calls its entry, so hiding can never quietly
become deletion.

---

## 2. The two reported crashes

**`KeyError: None` in `contact_stroke.py`.** `st.selectbox` returns `None` when its
stored value belongs to a previous video and no longer names an option; `options[None]`
then raised on a page the reader could not navigate away from. The player now renders
from the start and says *"Select an event to jump to."* The seek path is unchanged for
the valid case, and `test_11` asserts the guard precedes the lookup.

**`AttributeError: 'NoneType' has no attribute 'replace'` in `player_journey.py`.**
`region["named"]` can be true while **both** `depth` and `side` are `None`, so
`area.replace(...)` raised. An unnamed area is now skipped rather than printed as
"None position observed". The page is out of the navigation anyway; the code is null-safe
because it is retained.

---

## 3. The obsolete classifier gate

`video_analysis_service.live_classification()` returned a hardcoded refusal:

> "UNAVAILABLE — no validated classifier is compatible with the live pipeline feature
> domain."

That was **correct when it was written**: the only checkpoint was the ShuttleSet22 B-10
model, whose feature domain does not overlap this pipeline's. It is false now. A BFMD
temporal classifier exists, is wired to the learned contact detector, and is served on
Contact & Stroke.

It now reports what is on disk, by file existence rather than a checkpoint load, so a
banner never costs a model read:

| checkpoint | state | message |
|---|---|---|
| present | `STROKE_CLASSIFICATION_AVAILABLE` | available; strokes shown on Contact & Stroke |
| absent | `STROKE_CLASSIFICATION_UNAVAILABLE` | **a missing artefact**, not a compatibility problem |

`test_08` drives **both** directions, because a hardcoded `True` would be as wrong as the
hardcoded `False` it replaced.

A second obsolete state was corrected alongside it. Rows produced by the perception
service are not labelled *there* — labelling happens in `contact_stroke_service`. They
now carry `STROKE_LABELLED_ON_CONTACT_STROKE_PAGE` instead of repeating the "no
compatible classifier" story, which is a different statement from "no classifier exists".

---

## 4. What was scrubbed and what was kept

The brief drew this line explicitly, and it is the most consequential part of the work.

**Removed from user-facing surfaces** — obsolete research framing belonging to the old
classifier: `RESEARCH ONLY — NOT FOR PRODUCTION USE`, `DO_NOT_SHIP`,
`Production ready: False`, and the B-10 domain-overlap explanation. `test_07` proves no
production view can emit any of them.

**Kept, in the report and on the pages, because they change how a number reads:**

- *The pipeline resolves a court SIDE, not a person.* Players appear as Top and Bottom
  because the association layer never names anybody. A report that silently printed
  "Player 1" would be claiming an identification that was never made.
- *Model validation figures are not this video's accuracy.* This video has no ground
  truth, so its own accuracy is not measurable.

`test_09` requires governance to be gone; `test_10` requires those two to survive. The
pair is what stops "cleanup" from becoming "claim more than we measured".

---

## 5. Reports

New page and new service (`match_report_service`). Three formats over the same structure:

- **PDF** — a real PDF via `reportlab 5.0.1` (newly installed). Seven sections: match
  overview, player statistics, contact analysis, stroke analysis, rally analysis,
  performance summary, analysis metadata.
- **JSON** — the full structure.
- **CSV** — one row per detected contact.

If `reportlab` is ever absent the button disables and says so. It **never writes HTML
under a `.pdf` name** — a file that lies about its own format is worse than an honest
refusal, and `test_14` pins that.

The page reuses the cached analysis through `contact_stroke.result_for`, so the models
load once and Reports cannot disagree with Contact & Stroke. `test_17` forbids it from
calling the analyser itself.

---

## 6. Overview

Video facts (name, duration, resolution, frame rate, players, frames) render always —
they are already in the loaded analysis and cost nothing.

Contact/stroke/rally counts sit behind a **Load event summary** button. Producing them
loads two checkpoints, and doing that on the landing page would put a multi-second pause
in front of every visit. Once loaded they are cached under the same key Contact & Stroke
uses, so the two screens show identical numbers and the work happens at most once.

---

## 7. Tests

**New: `src/tests/test_production_dashboard.py` — 18 passed, 0 failed.**
**Mutation campaign: 11 injected regressions, 11 killed, 0 survived**, all sources
restored byte-identical.

The mutants included putting Training back in the sidebar, deleting a research row
instead of hiding it, restoring the hardcoded refusal, removing the seek guard, leaking
`DO_NOT_SHIP` into the report, scrubbing the side-not-identity limit, and writing a PDF
with no PDF library.

Navigation tests that asserted *every registered section is a navigation button* were
updated to the production subset. That statement was true and is now deliberately false;
the guarantee did not weaken — the visible list is asserted by **equality**, which is
stricter than the subsequence check it replaced.

### Pre-existing failures, unrelated to this work

- `test_coach_dashboard.test_16` — the Players page. The test hardcodes
  `bd_player: "track_1"` while the analysis it picks keys players as `"<clip>:track_1"`,
  so no player is selected and the two charts never draw. Data-dependent on which
  analysis is last on disk.
- `test_shot_serve_dashboard.test_12`, `test_interactive_dashboard.test_28` — baseline.

---

## 8. Not done, and why

**The Performance page was not merged with Analytics / Analyst / Journey / Match Story.**
The brief asked for their useful content to be combined into one page. Performance is in
the navigation and those four are hidden, so the *navigation* requirement is met — but
their content has not been folded in, and saying otherwise would be untrue. Doing it
properly means deciding which of four overlapping screens' sections survive, which is a
product decision with real test surface behind it. It is the obvious next task.

---

## 9. Launch

```bash
.venv313/Scripts/python.exe run_coach_dashboard.py     # http://127.0.0.1:8502
```
