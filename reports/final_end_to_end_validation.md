# Final end-to-end validation

Written for the engineers and reviewers who decide whether this dashboard ships.

One stored analysis was driven through all nine production pages. Every number below was
read back out of the running application or out of the services those pages call. Nothing
was fabricated, no fixture was authored, and no model was retrained or replaced.

**Verdict: the cross-page contract holds. Three real defects were found and fixed during
this validation, one of which meant a whole production page had never reported this
video's events at all. Six pre-existing failures remain, listed in §20.**

---

## 1. Test video

`E:\badmitnton\outputs\uploads\c3b748e38dc38936826b72f159feb1db.mp4`, 328.77 MB.

## 2. Analysis ID

`upload_5f3b8c2ce1`. Selected, not created — see `end_to_end_validation.md` for why this
one and what it lacks.

## 3. Video metadata

| Field | Value |
| --- | --- |
| Resolution | 1920 × 1080 |
| Frame rate | 30.001 fps |
| Video duration | 1313.27 s (21 min 53 s) |
| Frames in the analysis | 810 |
| Footage analysed | ~27.0 s |

**The analysis covers ~27 seconds of a 21-minute video.** Every count below describes those
810 frames. This is the single most important caveat in this report.

## 4. Perception results

| Layer | Result |
| --- | --- |
| Court geometry | present on 810 / 810 frames, confidence 0.894, fit residual 0.027 m |
| Player tracks (movement) | 13 local tracks, each with a movement bundle |
| Player attribution (events) | 2 court halves — `PLAYER_01`, `PLAYER_02`. **This clip is DOUBLES, so each half holds two people.** |
| Identity | `global_player_id` null, scope `LOCAL_TRACK` — no person is identified |

## 5. Contact results

9 contacts, 00:04.033 – 00:26.733. `PLAYER_01` 6, `PLAYER_02` 3. Mean contact confidence
0.921 / 0.927 per half.

## 6. Stroke results

6 of the 9 contacts carry a label; 3 do not. Distribution: **Block 4, Smash 2.**

On the brief's "9 stroke classes can appear correctly" criterion — the nine requested
classes are all surfaced, and they resolve as:

| State | Count | Classes |
| --- | --- | --- |
| Emittable, in the requested nine | 7 | Smash, Drop, Clear, Drive, Lift, Net Shot, Flick Serve |
| Requested but not separable by this model | 2 | High Serve, Low Serve |
| Emittable, outside the requested nine | 5 | Block, Net Kill, Press, Push, Serve (undifferentiated) |

The two unseparable classes carry `count: null`, **not zero**, and the dashboard says so in
words. This distinction is load-bearing: a zero would claim the video contained no high
serve, when the truth is that this model cannot tell one from a low serve.

Note that the most frequent label in this video, **Block, is outside the requested nine.**

## 7. Rally results

4 rallies. Stroke counts 1 / 1 / 0 / 7. Longest 11.63 s (00:07.466 – 00:19.099), which is
the one containing 0 labelled strokes. No winner is reported for any rally: no layer in
this pipeline observes a point outcome.

## 8. Player results

> **CORRECTION (2026-09-22).** This analysis measures as **DOUBLES** (doubles-shaped
> frame share 0.442 of 808 resolvable frames). The two columns below are therefore
> **per-COURT-HALF totals covering two people each**, not per-person totals. The
> dashboard now labels them FAR HALF / NEAR HALF and carries the doubles limitation on
> every affected page; this section is left as it was written, with this correction
> above it, rather than quietly rewritten. The numbers are unchanged and were always
> correct — what was wrong was the noun.

| | `PLAYER_01` | `PLAYER_02` |
| --- | --- | --- |
| Contacts | 6 | 3 |
| Labelled strokes | 5 | 1 |
| Unlabelled | 1 | 2 |
| Rallies appeared in | 2 | 2 |
| By stroke | Block 4, Smash 1 | Smash 1 |

These are court halves taken from the measured side of the net. They are not people and
they swap when the players change ends.

## 9. Performance results

`performance_summary_service` reports contacts 9, strokes named 6, rallies 4, players 2 —
the canonical figures. Rally aggregates: mean duration 6.38 s, longest 11.63 s, mean 2.25
strokes per rally, 4 of 4 durations measured.

## 10. Report consistency

`match_report_service` overview: contacts 9, strokes named 6, unknown 3, rallies 4, players
2. Per-player 6 / 3. Distribution Block 4, Smash 2. CSV exports 9 data rows. PDF generation
is available and produces a real PDF (reportlab), not HTML with a `.pdf` extension.

**Event timestamps were compared across three independent surfaces** — the canonical
events, the Contact & Stroke seek timeline, and the exported report CSV. All nine clocks
are identical in all three.

## 11. AI Coach consistency

**This is where the validation found its most serious defect.** The brief's seven questions
were put to the coach against this analysis.

*Before the fix:* all seven returned the **same** answer — a movement summary beginning
"Player 1 recorded 37.84 m of measured movement distance." One distinct answer for seven
questions, none of them mentioning a contact, a stroke or a rally. The coach had never been
given the event data at all; the movement bundles were the only thing it could see. The
answers were true sentences about a question nobody asked, which is the hardest kind of
wrong to notice.

*After the fix:* seven questions, seven distinct answers, every number matching the
canonical analysis.

| Question | Answer (abridged) |
| --- | --- |
| How many contacts were detected? | 9 contacts … 6 labelled, 3 not … 00:04.033 to 00:26.733 |
| How many strokes were detected? | … Smash 2, Block 4 … 12 emittable classes, other 10 absent |
| How many rallies were detected? | 4 rallies … longest 11.63 s |
| What strokes did Player 1 perform? | PLAYER_01 6 contacts: Block 4, Smash 1, 1 unlabelled; PLAYER_02 3 contacts: Smash 1, 2 unlabelled |
| How many smashes did Player 1 play? | PLAYER_01 played 1 smash. PLAYER_02 played 1 smash. |
| Describe Rally 1. | 00:00.033 – 00:04.100, 4.07 s, 1 stroke; PLAYER_01 Block at 00:04.033 |
| Give me a summary of the match. | all of the above combined |

Against the brief's five prohibitions, measured rather than assumed:

| Must not | Result |
| --- | --- |
| Rerun computer vision | Not once. `pipeline_service.start_analysis` was wrapped with a spy across all seven questions; zero calls. The coach reads the same cached result the other pages render, through the shared accessor. |
| Invent events | Every figure traces to `contact_stroke_service.overview` / `.distribution` / `.player_performance` — the same functions the other pages call. The coach counts nothing itself. |
| Use ShuttleSet22 research results | No validation figure appears in any answer; asserted over the assembled response, not just the fact builder. |
| Use old classifier artifacts | No B-10 or research token in any answer. |
| Claim person identity | **Explicitly refused.** The question says "Player 1"; the data has `PLAYER_01`. These are different identifier spaces — a tracker index versus a court half — so the coach answers for *both* halves and states that the two numberings cannot be matched. Silently resolving "Player 1" to `PLAYER_01` would have been an identity claim drawn from evidence that only records which side of the net someone stood on. |

## 12. Empty-state validation

All nine production pages rendered with no analysis loaded: no exception, no traceback, no
fabricated zero. Pages state what is absent and why.

## 13. Partial-data validation

Rendered against `upload_b44dd2375c` — 20 frames, court on 20/20, 2 movement tracks, **0
contacts, 0 rallies, 0 attributed players.** All nine pages rendered cleanly; the
event-dependent sections report absence rather than showing empty charts or zeros presented
as measurements.

## 14. Navigation validation

9 production pages: Overview, Video Analysis, Contact & Stroke, Rallies, Players,
Performance, Reports, AI Coach, Compare.

7 retained-but-hidden routes: `analytics`, `journey`, `story`, `stroke_analyst`,
`stroke_classification`, `strokes`, `training`. Each is absent from both navigation bars and
**still resolves to a live view** — asserted in both directions, so "hidden" cannot quietly
become "deleted" or drift back into the sidebar.

## 15. Research-data isolation

No research token (`shuttleset22`, `test.jsonl`, `B-10`, `OPTION_B_10_FEATURE`,
`RESEARCH_ONLY`, `DO_NOT_SHIP`, `b5_comparison`, `PROVISIONAL_COMPARISON`) appears in the
canonical analysis or in any surface built from it. Checked on the built surfaces as well as
the raw result, because a service attaching a corpus path to its own output would not show
up in the result alone.

The obsolete research banner is gone from Video Analysis, and the genuine limitation that
replaced it is retained — see §19.

## 16. Test results

Authoritative run recorded in §16 table below; the two dedicated modules for this brief are
`test_end_to_end_consistency` (26 tests) and `test_production_dashboard` (18 tests).

| Module | Passed | Failed |
| --- | --- | --- |
| test_end_to_end_consistency | 26 | 0 |
| test_performance_consolidation | 16 | 0 |
| test_production_dashboard | 18 | 0 |
| test_contact_stroke_dashboard | 50 | 0 |
| test_stroke_rally_dashboard | 58 | 0 |
| test_streamlit_dashboard | 110 | 0 |
| test_video_analysis_workflow | 34 | 0 |
| test_coach_conversation | 63 | 0 |
| test_coach_dashboard_unified | 52 | 0 |
| test_rally_story_stroke | 48 | 0 |
| test_ai_coach | 52 | 0 |
| test_coach_dashboard | 75 | 1 |
| test_dashboard_pillars | 50 | 1 |
| test_coach_insights | 51 | 1 |
| test_shot_serve_dashboard | 76 | 1 |
| test_interactive_dashboard | 66 | 1 |

No test was weakened to make it pass. One test (`test_15`) had its *example question*
changed, because the new event mode now answers that question correctly — the test needed a
question the router genuinely still does not match, and it now asserts that premise before
asserting the behaviour, so it cannot pass for the wrong reason.

## 17. Mutation results

| Suite | Killed | Notes |
| --- | --- | --- |
| Cross-page consistency | 12 / 12 | contact counts, rally key, identity, validation-metric injection |
| Coach honesty fixes | 6 / 6 | unrecognised-question flag, notice ordering, comparison detection, speed routing |
| Coach event answers | 7 / 7 | count inflation, wrong rally key, zero-for-unseparable, dropped caveat, mode disabled |
| Stale-banner guard | 3 / 3 | escape-sequence form, runtime assembly, populated-only banner |

Two mutants had to be corrected before they measured anything, and both are worth recording
because they are easy to repeat:

- A mutant keyed on a state value (`"OK"`) the page never produces. Its branch never ran, so
  it "survived" without ever having been shown. A mutant that cannot fire measures nothing.
- A mutant that injected a validation metric inside `coach_service` survived because the
  test read the fact builder's output rather than the assembled response. The test now reads
  what the reader sees.

## 18. UI render results

27 renders — 9 production pages × 3 states (empty, populated, partial). **27 clean, 0 with a
problem.** Checked for tracebacks, stale warnings, `None`, `NaN`, wrong counts, research
tokens and empty charts. Two `nan` / `None` hits were investigated and are false positives
inside the words "inference" and the English "None of them characterises…".

An earlier pass of this same matrix was **not** clean and is what found two of the three
defects in §19.

## 19. Known limitations

Retained deliberately. These are real and they change how the numbers read.

1. **No accuracy figure exists for this video.** It carries no human annotation. The
   repository's validation numbers (contact recall, stroke accuracy, rally F1) were measured
   on other corpora and are never displayed as this video's results.
2. **`PLAYER_01` / `PLAYER_02` are court halves, not people**, and they swap at a change of
   ends. No person is identified anywhere.
3. **Two player numberings coexist** — court halves for events, local track indices for
   movement. They cannot be mapped to each other, and the coach says so rather than guessing.
4. **High Serve and Low Serve are not separable** by this model; they carry no count rather
   than a count of zero.
5. **Block, the most frequent label in this video, is outside the requested nine classes.**
6. **A peak court speed of 414.53 m/s** appears in the movement bundles. It is physically
   impossible (≈1,492 km/h) and is an artefact of the movement layer, which was out of scope
   here and was not modified. It is surfaced plainly rather than suppressed. **This is the
   one item in this report that a reader could mistake for a measurement and should not.**
7. **The longest rally contains 0 labelled strokes**, which is what the segmenter produced.
8. **The analysis covers ~27 s of a 21-minute video.**
9. **This clip is DOUBLES footage** (measured 2026-09-22), so every per-half figure in
   this report covers two people. The models were validated on singles, and person-level
   attribution on doubles is not validated.

## 20. Remaining pre-existing failures

Six, none introduced by this work. Each was confirmed to fail identically on unmodified
sources before being classified as pre-existing.

| Test | Cause |
| --- | --- |
| `test_coach_insights.test_29` | Asserts hardcoded fixture numbers (19.56 m / 19.14 m / 0.43 m); the selected analysis now yields 30.17 / 47.11 / 16.94. Confirmed failing on pristine sources via `git checkout` before any attribution. |
| `test_coach_dashboard.test_16` | Data-dependent on `upload_fbc41c248c`, a clip whose court positions are `DATA_UNAVAILABLE`. |
| `test_dashboard_pillars.test_44` | Same clip, same cause. |
| `test_shot_serve_dashboard.test_12` | Same clip, same cause. |
| `test_interactive_dashboard.test_28` | Same clip, same cause. |

The `test_coach_insights` case is the one worth acting on: it is not a data-availability
problem but a test pinned to numbers that have drifted, and it will keep failing until it is
rewritten against the analysis it actually receives.

---

## What this validation changed

Three defects, all found by driving the real application rather than by reading code.

1. **The AI Coach never received this video's events** (§11). Seven different questions, one
   identical movement answer. Fixed by giving the coach the same cached canonical result the
   other pages render, through the shared accessor — not a second inference path.
2. **A question the router did not understand was answered as if it had been.** `classify`
   recorded `defaulted: True` and nothing read the flag. Now the reply says so first, and a
   comparison with only one player selected says that nothing was compared.
3. **"Who moved faster?" was answered with a distance.** `metric_from_question` keyed on the
   literal token "speed", so the most natural phrasing of a speed question fell through to
   distance — the exact failure that function's own docstring warns about.

Two further defects were fixed earlier in this validation and re-verified here: a pyarrow
serialisation failure that silently blanked the stroke distribution table whenever one class
had no count, and the obsolete research banner on Video Analysis.

The banner is worth one closing note. Its guard had been green for three rounds while the
banner was still on screen, because the source contained the escape `\u2014` and the guard
searched for the em dash character. A substring scan of source code cannot see what a page
prints. That guard now renders all nine pages, in both the empty and populated states, and
is mutation-tested against the exact evasion that defeated it.
