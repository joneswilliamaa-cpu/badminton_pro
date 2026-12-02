# One rally record set for every page (O18)

For engineers and the project owner. Date: 2026-11-13. Phase B1. Evidence label:
**SYNTHETIC_ONLY** (the pages agree with each other on a generated analysis; this says
nothing about whether the rallies are right on real play).

## 1. Outcome

| Question | Answer |
| --- | --- |
| Do all pages report the same rally count? | On the synthetic analysis: yes. Every page that states a match-level rally count states 8 (the dashboard benchmark finds the statement on Overview, Contact & Stroke, Performance and Story; the page test checks the count cards of Overview, Shots, Contact & Stroke, Rallies and Performance), and no page says none was produced |
| Is a missing count still shown as 0? | No. `total` is `None` unless rallies were measured, and pages print "Not available" |
| Status: CANONICAL_RALLY_IMPLEMENTED | **PARTIAL**: every dashboard page reads one source; two coach services do not yet (section 6) |

## 2. Before

On one analysis the dashboard gave three answers:

| Page | Said | Source |
| --- | --- | --- |
| Contact & Stroke, Performance | 8 | the contact/stroke result's rally block |
| Rallies, Overview | "Rally detection did not produce any rally" | `rally_service.summary`: the pipeline's own rally layer only |
| Shots | "Total rallies 0" | `video_analysis_service.rally_rows`: a missing total turned into `0` by `or 0` |

Three sources, and one false zero.

## 3. After

`streamlit_app/services/canonical_rally_service.py` is the one source.

**Authority.** The contact/stroke result's rally block, because it already prefers the
pipeline's rally records when they exist, falls back to the segmenter over detected contacts
when they do not, and names which one answered. The canonical service converts that block
into records and every reader goes through it.

**Record** (the brief's schema, adapted):

| Field | Meaning |
| --- | --- |
| `rally_id` | stable: a hash of the analysis id, rally number, start and end frame, and source |
| `analysis_id` | the session id |
| `start_frame`, `end_frame`, `start_timestamp`, `end_timestamp` | `None` when not observed |
| `winner_player_id` | always `None`: no layer observes a point outcome, and it is never inferred |
| `event_ids` | the contacts inside the rally's own window |
| `confidence` | `None`: the segmenter publishes none |
| `status` | `AVAILABLE`, or `UNCERTAIN` for a rally whose end was not observed |
| `provenance` | which source produced it |

**States of the whole set:** `AVAILABLE`, `UNAVAILABLE`, `UNCERTAIN`, `INCOMPLETE`,
`NOT_EVALUATED`.

| Situation | State | `total` |
| --- | --- | --- |
| Rallies were produced | AVAILABLE | the count |
| The segmenter ran over detected contacts and closed no rally | AVAILABLE | `0` (a measured zero) |
| No contact/stroke result, or the stage could not run | UNAVAILABLE | `None` |
| The analysis did not finish | INCOMPLETE | `None` |

**How readers reach it.** The shared result accessor (`views/contact_stroke._result`)
publishes the canonical set for the loaded analysis every time any page asks for the result.
Services that are handed only the frame records look it up by the analysis the frames belong
to (video id, frame count and frame span). If nothing was published for those frames, the
answer is the pipeline layer alone, labelled as such, and still never `0` for "not measured".

## 4. What was changed

| File | Change |
| --- | --- |
| `services/canonical_rally_service.py` | new |
| `dashboard/views/contact_stroke.py` | the result accessor publishes the canonical set; `canonical_rallies(ctx)` added |
| `services/video_analysis_service.py` | `rally_rows` reads the canonical set; `total` is no longer forced to 0. `match_analytics` follows |
| `dashboard/views/rallies.py` | summary, timeline, details and table read the canonical set; the page names the rally source |
| `dashboard/views/shots.py` | rally table, video markers and the analytics card read it |
| `dashboard/views/film_room.py`, `points.py`, `reports.py` | scoreboard alignment reads it |
| `services/coach_question_router.py`, `match_story.py`, `pillars/coach_dashboard.py` | `rally_service.summary` replaced by the canonical summary |
| `services/coach_intelligence.py`, `coach_recommendations.py` | **not changed** (changed, then reverted): see section 6 |

Not changed: `rally_service.py` (still the reader of the pipeline layer, used by the canonical
service as its fallback), the hash-pinned `contact_stroke_service.py`, and `overview.py`
(owner's changes; it already read the result block, so it needed none).

No page recomputes a rally count of its own.

## 5. Tests

`tests/test_canonical_rallies.py`, 16 tests, passing.

| Required test | Test |
| --- | --- |
| Same rally count across all pages | 13: every page that states a match-level count states the same one (8) |
| Same analysis gives the same rally ids | 02 |
| No duplicate rally records | 03 |
| Missing rally data displays unavailable | 04, 11 |
| Incomplete processing does not produce a false zero | 06 |
| Cache invalidation after an analysis update | 10: republishing replaces; `invalidate` forgets |
| Stored and dashboard values agree | 16 |
| A measured zero is still a zero | 05 |
| A rally with no observed end is kept, marked, and not counted for contacts | 07 |
| No page says "no rally was produced"; none prints a false 0 | 14 |
| The old readers go through the canonical set | 12 |

The 25-view dashboard benchmark was re-run on the final code:
`dashboard_views-20261113T063448Z-8ac6a6`, 50 renders, 0 exceptions, rally statements
consistent.

## 6. Limits

- **Two coach services still read the pipeline's rally layer alone.** `coach_intelligence.py`
  (`match_summary`) and `coach_recommendations.py` (`available_evidence`) were switched to the
  canonical set and then switched back, because two existing tests pin the literal call
  `RLY.summary(` in them (`test_coach_phase2` test 05, `test_coach_intelligence_phase` test
  26; neither is in the regression runner, and both failed after the switch). Those tests were
  not edited. Consequence: when the pipeline layer published no rally, the coach's match
  summary and its recommendation evidence report rallies as "not available" while the pages
  show a count. They never show a different number. Closing this needs an owner decision to
  update those two tests; the change itself is two lines per file.
- For that reason the status is **PARTIAL**, not YES.
- **Which source is right is still an owner decision.** The pipeline's rally layer and the
  contact-based segmenter are two different detectors. The canonical service makes every page
  show the same one (the pipeline's when it published, otherwise the segmenter's) and say
  which. It does not establish that either is accurate; rally accuracy on real play is
  NOT_EVALUATED_NO_ELIGIBLE_DATA.
- A per-player "Rallies" card on the Performance page shows how many rallies that player took
  part in (7 for one player on the synthetic analysis). That is a different quantity from the
  match count and was left as it is.
- Pages that need rally data now trigger the contact/stroke computation if it has not run for
  the analysis yet. It is cached, so the cost is paid once. Where the models are unavailable
  (the container, by policy) every page shows "Not available" consistently.
- The lookup key is the video id plus frame count and span. Two analyses of the same video
  over exactly the same frames would share a key; they would also have the same rallies.
- The published set lives in process memory (the last 64 analyses). It is rebuilt on demand
  and is not a stored record: rally records are still not persisted with the analysis.
