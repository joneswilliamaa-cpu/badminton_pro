# Player & Match Analytics Report Format

Presentation refactor over the existing evidence system. No analytics, tracking,
detection or segmentation code was touched, and no evidence status was changed. The
validators are unchanged in this task.

- Suite: **2702 passed, 0 failed, 46 modules**
- New tests: `src/tests/test_report_format.py` (42)
- New: `report_service`, `ui/report_view`, court heatmap; pages 02 and 05 rebuilt as
  reports

---

## 1. The change that matters most: comparisons are computed, not generated

A comparison is the question a small language model is worst at answering safely,
because the natural way to phrase one is to rank — and ranking is the exact claim the
evidence cannot support. Asking Qwen for a comparison and then refusing its output
produced a refusal nearly every time, which taught the user the tool was broken when the
honest answer was computable from the cells all along.

`report_service.comparison()` now templates every sentence from measurements. It has no
way to express a ranking, no way to invent a number, and it always answers. Live output:

> Track 1 was observed for 1.3 s, while Track 2 was observed for 0.7 s.
>
> Both tracks had 100.00% visibility during their respective tracking periods.
>
> Movement distance is available for Track 2, which recorded 7.24 m and an average
> measured speed of 19.73 m/s.
>
> The same movement metrics are unavailable for Track 1, so a complete movement
> comparison cannot be made from this video.
>
> **Track 2 has more available movement measurements in this clip** (Average Speed,
> Maximum Speed, Movement Distance). **This describes data availability, not
> performance.**

`Compare Track 1 and Track 2` on the AI page now returns `source:
DETERMINISTIC_REPORT`, `model_used: False`. The gates still pass over it — verified, not
assumed — but nothing depends on that, because it makes no claim beyond restating a cell.

## 2. Absence never becomes zero

| Status | Shown as | Reason line |
|---|---|---|
| `MISSING` | Not available | This metric could not be measured for this track. |
| `UNAVAILABLE` | Not available | This metric is not produced by the current pipeline. |
| `NOT_VALIDATED` | Not available | Produced by an experimental component and not yet checked. |
| `AMBIGUOUS` | Not available | The video does not settle this. |

The status vocabulary is untouched underneath and appears verbatim in Advanced Evidence.
Only the reading changed. Tested: no status renders as `0`, `0.0`, `-`, or blank.

## 3. Tracking Quality is a derived label, and says so

The brief asks for it, and there is no such measurement — so it is computed by a stated
rule from `detection_availability` (Good ≥ 90%, Partial ≥ 50%, else Limited), shown with
that rule on screen, and never presented as evidence.

It describes **the tracker**, not the player. "Limited" applied to a person would be a
verdict; applied to their tracking it is a fact.

## 4. Rally and shot: a measured zero is not zero rallies

- No data → *"Rally analysis is currently unavailable because validated rally data is
  not available."*
- Zero candidates → *"The rally detector ran and proposed no rally candidates. That is a
  measured zero for the detector, not a confirmed count of rallies in the match."*
- Some candidates → reported as **candidates**, explicitly not validated.

## 5. Court activity

A real heatmap: **597 tracked positions across 4 players** on this clip. No smoothing and
no density floor — an empty region means nothing was observed there, and a filled-in
heatmap cannot tell you the difference. Heatmap and per-player scatter both available.

## 6. What the model receives

The brief's `PLAYER_COMPARISON_DATA` shape, with two corrections found while building it:

- Internal dotted paths (`tracking_quality.track_duration_seconds`) were leaking into the
  payload. A model handed a pipeline internal will repeat it to the user. Public names
  only now.
- Fractions are spoken as `percent`, so `visibility: 100.0 percent` rather than `1.0
  fraction`.

Unavailable metrics appear as `NOT_AVAILABLE` rather than being dropped: a model shown
only what exists will compare as though nothing were missing, and in these clips the
absence is the most important fact.

## 7. Two regressions the tests caught

Rebuilding the pages silently dropped two things, and existing tests failed rather than
letting them go:

- **The movement timeline** disappeared from the player page. Restored as its own
  section.
- **The "what this system does not measure" block** disappeared from the match page.
  Restored. Naming what cannot be seen is part of the report — a match dashboard that
  simply lacks a score reads as one that has not finished loading.

Three tests then needed updating because the layout deliberately changed from
view-selectors to report sections. They now assert the **capabilities** rather than the
old widget labels, at the same strength.

## 8. Structure

Both reports: overview cards → charts → court activity → comparison/insights →
limitations → **🔎 Advanced Evidence (collapsed)**. Tested: no evidence id and no
`st.json` appears anywhere before the Advanced Evidence section on either page.

## 9. Unchanged

Nothing is `VALIDATED`. `MEASURED` means the pipeline computed it, not that anyone
checked it — stated in the limitations block of every report. Qwen2.5-1.5B-Instruct
remains the only model, with no fallback.
