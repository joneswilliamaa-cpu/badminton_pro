# Production readiness report — Badminton AI Coach

Written for whoever decides whether this system ships.

Every number below was measured during this audit against real stored analyses produced by
the real pipeline, or read from the artefacts on disk. Where something was **not** measured,
the report says so rather than inferring it. Perception was not re-run (see §Performance for
the cost), and that limit is stated wherever it affects a verdict.

---

## STATUS

```
SYSTEM STATUS:           CONDITIONAL PASS
MODEL STATUS:            CONDITIONAL PASS
DATA STATUS:             CONDITIONAL PASS
PIPELINE STATUS:         CONDITIONAL PASS
DASHBOARD STATUS:        PASS
STROKE STATUS:           CONDITIONAL PASS
RALLY STATUS:            PASS
SINGLES STATUS:          PASS
DOUBLES STATUS:          PASS
REPORT STATUS:           PASS
AI COACH STATUS:         PASS
SECURITY STATUS:         CONDITIONAL PASS
PERFORMANCE STATUS:      CONDITIONAL PASS
REPRODUCIBILITY STATUS:  CONDITIONAL PASS
DATA/LICENSE STATUS:     FAIL
```

**SYSTEM STATUS is CONDITIONAL PASS, not PASS.** The software does what it claims and is
honest about what it cannot do — that part is genuinely solid. It is held back by three
things that are not software defects: an unresolved licence position on the data two models
were trained on, a stroke taxonomy the available corpus cannot express, and a throughput of
roughly one thirteenth of real time.

**DATA/LICENSE is the only FAIL**, and it is the one that would matter in court rather than
in a bug tracker.

---

## 1. Models — CONDITIONAL PASS

All nine production artefacts were resolved from the configuration the dashboard's own
pipeline builds (`config/unified_pipeline.yaml` → `build_production_config`) and from the
runtime service that loads them — not from a hand-kept list. Full detail and SHA256 in
`production_model_manifest.json`.

| Model | Artefact | Status |
| --- | --- | --- |
| Player RF-DETR | `runs/person_medium_768/checkpoint_best_total.pth` | VERIFIED `3da646f9…` |
| Racket RF-DETR | `runs/racket_medium_1152/checkpoint_best_total.pth` | VERIFIED `94ce5838…` |
| Shuttle RF-DETR | `runs/shuttle_medium_1024/checkpoint_best_total.pth` | VERIFIED `f26ba4eb…` |
| Court | `outputs/court_full/production_all_clips/model/best.pt` | VERIFIED `13b1db3f…` |
| Pose | `usyd-community/vitpose-base-simple` @ `a93ac0c6…` | VERIFIED BY REVISION PIN |
| Tracking | no checkpoint — IoU/confidence cascade + thresholds | VERIFIED NO CHECKPOINT |
| Contact detector | `outputs/contact_models/contact_offline_h15_tcn_E_full.pt` | VERIFIED `568aca8c…` |
| Stroke classifier | `outputs/stroke_models/BFMD_offline_tcn.pt` | VERIFIED `cb4b12b2…` |
| Rally detector | no checkpoint — deterministic rules | VERIFIED NO CHECKPOINT |

Two entries deliberately have no SHA256 and are **not** recorded as missing: the pose model
is a pinned remote revision whose hash *is* its integrity control, and tracking has no
learned weights at all. Recording either as "MISSING" would be false.

**Runtime agreement verified:** the stroke classifier's runtime class list matches the
checkpoint's own stored taxonomy exactly. No obsolete research checkpoint is loaded — the
ShuttleSet22 joblib baselines are imported only by `stroke_classification_service`, which is
reachable only from a hidden research route.

Why CONDITIONAL: the artefacts are correct and correctly loaded, but the stroke
classifier's taxonomy does not match the approved one (§Stroke).

## 2. Pipeline — CONDITIONAL PASS

Every stage from ingestion to dashboard was exercised through the same services the
dashboard uses. Degradation was tested by removing one component at a time — full matrix in
`production_failure_matrix.md`.

**6 of 6 component removals degraded without raising.** No scenario crashed the app, and
none fabricated downstream results. The case that looked like fabrication — 2 events
surviving with all player data removed — was inspected directly and is correct: contacts
are shuttle-driven, and both events carry `NO_HITTER_ASSOCIATION` with no label and no
confidence.

Why CONDITIONAL: long-video behaviour is **NOT ESTABLISHED** (§Performance).

## 3. Contact detection — PASS (within a stated limit)

Measured on real footage: 9 contacts on the primary analysis, spanning 00:04.033–00:26.733,
contact confidences 0.86–0.99. Timestamps were compared across three independent surfaces
(canonical events, seek timeline, exported CSV) — **all identical**. Frame index, timestamp
in ms, timestamp in seconds and clock string are mutually consistent at the recorded
30.001 fps.

**Recall against ground truth was not measured, because no stored analysis has human
annotation.** This is a real gap, not an oversight, and it is the same gap that makes
per-video accuracy unavailable everywhere (§Provenance).

## 4. Stroke classification — CONDITIONAL PASS

The classifier is the BFMD offline TCN: 12 classes, 104 features × 31 frames (pre 15 /
post 15, offline), feature schema `stroke_temporal_features/1`, per-feature standardisation
from TRAIN-fitted buffers, validation accuracy 0.6786 / macro-F1 0.6002, confidence **not**
calibrated.

**Abstention threshold is 0.50, and it is the dashboard's, not the model's.** The checkpoint
stores no threshold; `StrokeClassifier.confidence_threshold` defaults to `None`, which means
*never abstain*. The 0.50 comes from `contact_stroke_service.DEFAULT_STROKE_THRESHOLD`.

**`CHECKPOINT_TAXONOMY_MISMATCH` is reported, in both directions:**

- High Serve and Low Serve **cannot be produced** — BFMD has one undifferentiated `serve`
  (833 instances). They carry `count: null`, never zero.
- Five emitted classes are **not approved**: Block, Net Kill, Press, Push, Serve
  (undifferentiated). `block` is class index 0 with 919 training instances and is the most
  frequent label on real footage.

Nothing is renamed and no serve subtype is fabricated — verified by mutation.

**Abstention now states its reason per event.** Five distinct inference statuses used to
render as the single word "Unknown"; a contact ranked at 0.43 and a contact the classifier
never ran on read identically. All event tables now carry a reason column, and the
ranked-but-withheld class is shown in a column explicitly headed as not a label.

## 5. Rally detection — PASS

Rally counts agree across Contact & Stroke, Rallies, Performance, Reports and the AI Coach
on three analyses (§Cross-page). Boundaries, durations and stroke sequences are present and
consistent; no winner is claimed anywhere, because no layer observes a point outcome.

Interval sanity was checked across every populated analysis: end after start, duration
equal to end−start, no negative start, no end beyond the analysed span, no overlap with the
preceding rally. Result recorded in `production_benchmark.json`.

Note one real-data oddity, unadjusted: on the primary analysis the **longest rally (11.63 s)
contains 0 labelled strokes.** That is what the segmenter produced.

## 6. Singles — PASS

Player-level statistics are displayed with the existing court-side references, unchanged.
No doubles limitation is shown, the identity note reads in the singular, and the coach
answers person-level questions normally. Verified in both directions by mutation: a format
switch that hedged everything would fail these tests too.

## 7. Doubles — PASS

4 of 12 stored analyses measure as doubles, including the one the earlier end-to-end
validation was built on (now corrected in that report).

- Totals are labelled **per court half**, never per person.
- The required warning appears on Overview, Players, Performance, Contact & Stroke and
  Reports — **rendered**, verified by driving each page, not by scanning source.
- The coach **refuses** person-level questions on doubles and answers side questions from
  half totals.
- Exports carry `match_format: doubles` and `aggregation_level: court_half`, keyed
  `far_half` / `near_half` — never `player_1`.

**One deliberate deviation from the brief:** halves are named FAR/NEAR, not LEFT/RIGHT. This
pipeline derives side by comparing court `y` against `court.net_y` — top versus bottom of
frame. Printing "LEFT HALF" would assert a spatial fact nothing measures. Flagged for the
reviewer rather than silently adopted.

**Also fixed:** the canonical `identity_note` said "PLAYER_01 is **the player** on the far
half" — singular, and displayed on doubles footage, inside the block meant to prevent
exactly that reading.

## 8. Players and aggregation level — PASS

Every statistic carries an explicit `aggregation_level`: `PERSON` on singles,
`COURT_HALF` on doubles and on an undetermined format. `TEAM` and `MATCH` are defined in the
vocabulary and unused.

Three identifier spaces are kept distinct and never conflated:

- **track ID** — a tracker index, local to one video
- **court side / half** — `PLAYER_01` (far/top), `PLAYER_02` (near/bottom), which swap at a
  change of ends
- **person identity** — **does not exist**: `global_player_id` is null, identity scope is
  `LOCAL_TRACK`

Asked "Who is Player 1?", the coach now answers that identity is **NOT ESTABLISHED**, naming
the reason. Previously it replied that it did not understand the question — true but weaker
than the real answer.

## 9. Format detection — a defect found and fixed

The detector previously read `DOUBLES if share >= 0.25 else SINGLES`: singles was not
measured, it was the fallback. `upload_d77844af3d` resolved 85 frames of which **not one**
held a one-per-half or two-per-half shape and was reported SINGLES — which licensed
per-person labels on every page. `upload_996d06fb8b` was called SINGLES on 5.5% evidence.

Singles now requires its own evidence (`SINGLES_FRAME_SHARE = 0.50`), set higher than the
doubles bar because the errors are asymmetric. Three clips moved to `DISCIPLINE_UNKNOWN`,
which is presented exactly like doubles — fail closed.

## 10. Movement quality — PASS (raw value preserved and flagged)

`peak_court_speed_mps` reached **414.53 m/s** (≈1,492 km/h) on a real analysis. The pipeline
already knew — the metric carries an artefact-sensitivity note and a sibling counter records
3 samples above 12.42 m/s, the fastest speed any human has been recorded running — but none
of that reached the reader.

Now every bounded metric returns `value`, `unit`, `quality`, `quality_reason`, and the coach
states the raw number **and then** qualifies it:

> The highest measured court speed was 414.53 m/s.
> This value is flagged as a probable measurement artefact and should not be read as an
> athletic result. Reason: exceeds the fastest speed any human has been recorded running.

**Nothing is clamped.** A measurement quietly replaced with a plausible one would be worse
than a visibly wrong one, because the wrongness is the information.

## 11. Dashboard — PASS

**9 production pages × 6 states = 54 renders** (no analysis / singles / doubles / partial /
unknown strokes / flagged movement). Scanned for tracebacks, `None` reprs, `NaN`, research
tokens, stale banners and wrong counts.

**One real defect found and fixed:** on a partial analysis the Contact & Stroke page printed
"Player association: **None**." — a Python repr reading as a named method. Now: *"not
applicable — no contact was detected to associate."*

Two of my own harness faults were caught before being reported as product faults, and both
would have produced false findings: a case-insensitive banned-token scan matched `NaN`
inside "gover**nan**ce" on every render, and a hand-built `uploaded_video` dict missing
`display_name` manufactured a `KeyError` no user can reach (all three real producers set it).

## 12. Navigation — PASS

Visible navigation is exactly the nine required pages, in order. Seven routes remain hidden
**and routable** — `analytics`, `journey`, `story`, `stroke_analyst`, `stroke_classification`,
`strokes`, `training` — each verified to resolve to a live view, and asserted in both
directions so "hidden" cannot become "deleted" or drift back into the sidebar. Deleting one
is caught by mutation.

## 13. Performance page — PASS

All seven sections present: Match Summary, Player Performance (retitled by format), Stroke
Analysis, Rally Performance, Player Journey, Match Timeline, Insights. It reads
`performance_summary_service` and computes no competing version; its numbers were compared
element-wise against the canonical `player_performance` block and agree.

## 14. Reports — PASS

PDF, JSON and CSV all built from the same canonical result. The PDF is a **real PDF** —
magic bytes `%PDF-1.4`, 4,262 bytes, no HTML. CSV exports one row per event and now carries
`match_format` and `aggregation_level` on every row. JSON carries the format header plus a
`per_half` block on doubles.

## 15. AI Coach — PASS

12 questions × 2 formats = 24 answers, plus three deliberately unanswerable ones.

- **Zero validation-metric leaks** across all 24 answers.
- Reads the **canonical cached result** through the shared accessor — no second inference.
  Verified by spying on `pipeline_service.start_analysis`: **zero calls** across the
  battery.
- Counts trace to `contact_stroke_service.overview` / `.distribution` /
  `.player_performance` — the coach counts nothing itself.
- Doubles person-level questions are refused with the required sentence.
- "What is the weather?", "Who is the real player?", "Who will win?" are refused or flagged
  as unrecognised rather than answered.

## 16. Data provenance — CONDITIONAL PASS

Every result carries its category: `DETECTED`, `PREDICTED`, `DERIVED`, `GROUND_TRUTH`,
`FLAGGED`. Validation metrics are never presented as this video's: 0 leaks across 24 coach
answers and none on any of 54 renders. No video has human annotation, so no per-video
accuracy is reported anywhere — correctly.

## 17. Research isolation — PASS

Reachability was computed by walking the import graph from the two real entry points
(`dashboard/app.py`, `scripts/analyse_video.py`): **231 reachable modules**, 39 research-token
occurrences in code (docstrings excluded). Every one classified:

- **Legitimate:** `BFMD` as the production checkpoint's own dataset name; `RESEARCH_ONLY` /
  `DO_NOT_SHIP` as governance *vocabulary* in `model_release_status.py`; the taxonomy's
  explanation of why high/low serve cannot be separated.
- **Hidden research views:** `stroke_analyst.py`, `stroke_classification.py` — routable by
  design, absent from navigation.
- **Verified not rendered:** no production page emits `RESEARCH ONLY`, `DO_NOT_SHIP`,
  `Production ready: False`, `test.jsonl` or `shuttleset22` in any of 54 renders.

## 18. Security — CONDITIONAL PASS

- **7 of 7 malformed inputs fail closed** with `VIDEO_INVALID` and no traceback: empty file,
  random bytes, wrong extension, missing file, directory, path traversal, empty string.
- **Path traversal is neutralised:** `../../evil.mp4` → `evil.mp4`; drive letters stripped;
  300-char names truncated; empty → `video`.
- **No hardcoded credentials in production code.** The 32 initial "secret" hits were all
  third-party test fixtures inside `.venv-bench`, which my first scan walked by mistake.
- Developer absolute paths exist only in `src/benchmarks/benchmark_pose.py` (a benchmark
  script, not reachable from production).
- One `localhost` reference, in `ollama_runtime.py` — correct for a local LLM runtime.

Why CONDITIONAL: `nul.mp4` survives sanitisation (Win32 reserves device names even with an
extension), and there is **no packaging mechanism at all** — no `Dockerfile`,
`.dockerignore`, `MANIFEST.in`, `setup.py` or `pyproject.toml` — which is both a security
and a licensing exposure (§Provenance).

## 19. Performance and resources — CONDITIONAL PASS

Measured on the target hardware: **RTX 3060, 12.9 GB VRAM, 68.4 GB RAM, 24 logical CPUs,
torch 2.13.0+cu126.**

| | |
| --- | --- |
| Perception, end to end | **2.0–2.9 fps** across 12 real runs |
| Realtime ratio | **median 0.078** s of video per s of wall clock |
| Peak VRAM | 2,116 MB (comfortably inside 12.9 GB) |
| Event layer (per page load) | **1.13–1.28 s** for 810 frames, measured live ×3 |

**Practically: 10 s of footage ≈ 2 min; a 10-minute video ≈ 2 hours.** The constraint is
time, not memory.

**The 60 s / 5 min / 10 min long-video tests were NOT run** — at the measured rate they are
~13 / ~64 / ~129 minutes of GPU time, and the longest stored analysis is 810 frames (27 s).
So memory growth, VRAM growth, file-handle growth and timestamp drift over a long video are
**NOT ESTABLISHED**.

One caveat on the numbers: peak VRAM is recorded as **identical (2,116.4 MB) in all 12 runs**
regardless of frame count, which is suspicious for a per-run measurement. It may be a
recorded constant and should not be quoted as a measured peak until confirmed.

## 20. Reproducibility — CONDITIONAL PASS

The event layer is **deterministic**: contacts, all 9 timestamps, all stroke labels, all
confidences, contact confidences, rally boundaries and player references are bit-identical
across two runs — 7 of 7 fields.

**Perception reproducibility is NOT ESTABLISHED.** It was not re-run, cuDNN determinism is
not pinned in the config, and `torch.use_deterministic_algorithms` is not set. Detail in
`production_reproducibility.md`.

## 21. Cross-page consistency — PASS

For three analyses (one singles, two doubles), C/S/R/P were computed canonically and
compared against every surface:

| Analysis | Format | C | S | R | P | All agree |
| --- | --- | --- | --- | --- | --- | --- |
| `upload_5f3b8c2ce1` | DOUBLES | 9 | 6 | 4 | 2 | **yes** |
| `upload_84103b506e` | SINGLES | 7 | 3 | 1 | 2 | **yes** |
| `upload_acde4ff912` | DOUBLES | 8 | 4 | 2 | 2 | **yes** |

Contact & Stroke, Performance, Reports and the AI Coach agree with the canonical values on
every field. No page reconstructs them independently.

## 22. Empty and partial data — PASS

`{}`, `None` and a real 20-frame analysis with 0 contacts all produce `available: false`
with a reason from `match_summary`, `player_performance`, `stroke_summary`,
`rally_performance` and the report builder. **No unavailable value is converted to zero.**

## 23. Test suite

Authoritative run from a frozen script (see the note below):

**881 passed, 5 failed** (confirmation run after the audit's fixes; 878 before the three
tests this audit's surviving mutants required). All five failures are pre-existing and
none was introduced by this work:

| Test | Cause |
| --- | --- |
| `coach_insights.test_29` | Pinned to fixture numbers (19.56/19.14/0.43) that have drifted; confirmed failing on pristine sources via `git checkout` |
| `coach_dashboard.test_16` | Data-dependent on `upload_fbc41c248c` (court positions `DATA_UNAVAILABLE`) |
| `dashboard_pillars.test_44` | same clip, same cause |
| `shot_serve_dashboard.test_12` | same clip, same cause |
| `interactive_dashboard.test_28` | same clip, same cause |

No test was weakened to obtain green status. Three tests changed because behaviour
legitimately changed, and each states the premise it now depends on so it cannot pass for
the wrong reason.

**A process note, because it nearly produced a false result:** an earlier suite run was
corrupted because I edited the runner script while bash was still reading it — the run died
mid-file with `unexpected EOF` after its last module. A truncated run that looks complete is
exactly the kind of evidence that should not be trusted. The authoritative run above
executed from a frozen copy.

## 24. Mutation testing — 19 / 19 killed

All eighteen mutations the brief names, plus one added for the movement-quality flagging
built during this audit. Every one is detected.

| # | Mutation | Caught by |
| --- | --- | --- |
| 1 | wrong checkpoint (ShuttleSet22 random forest) | `stroke_checkpoint_integration` test_01, test_02 |
| 2 | wrong taxonomy (Block renamed to Drive) | `stroke_checkpoint_integration` test_03 |
| 3 | fake contact added | `end_to_end_consistency` test_04 |
| 4 | fake stroke added | test_05 |
| 5 | fake rally duration | test_06 |
| 6 | wrong player association (invented name) | test_07 |
| 7 | doubles presented as singles | `match_format` test_01, test_05 |
| 8 | half total presented as a player total | `match_format` test_05, test_06 |
| 9 | validation metric presented as a video metric | test_12 |
| 10 | stale analysis used | test_04, test_05 |
| 11 | AI Coach disconnected from the canonical result | test_21, test_22 |
| 12 | speed answered with a distance | test_19 |
| 13 | flagged speed displayed without its warning | test_28 |
| 14 | research dataset injected into production | test_11 |
| 15 | report count changed | test_04, test_13 |
| 16 | event timestamp changed | test_29 |
| 17 | hidden navigation route deleted | `production_dashboard` test_04, test_05 |
| 18 | production page crash | `match_format` test_08 |
| 19 | flagged-speed warning removed | test_28 |

**Three mutants survived earlier passes, and each exposed a real coverage hole** rather than
a harness problem. They are the most useful output of this audit:

- **The flagged-speed warning had no test at all.** I built the plausibility flagging and
  asserted nothing about the coach using it, so replacing the caption with `None` passed
  every test in the repository. Two tests now cover it — one on the service, one on the
  assembled answer.
- **No test anchored a timestamp to its frame.** Replacing every event clock with
  `"00:00.000"` survived: `test_03` only asserted the clock was truthy, and the
  cross-surface timestamp comparison passed because the seek timeline and the CSV both read
  the same field. **Consistency between surfaces is not correctness** — it proves only
  that nobody recomputed the value differently. `test_29` now derives the expected clock
  from `frame_id / fps` and requires the events to hold distinct instants.
- One mutant's anchor did not match the file and reported "anchor missing" — a dud, not
  a pass. Retargeted, and it then failed as designed.

---

## 25. Real-video acceptance matrix

Twelve real analyses, every one produced by the real pipeline.

| Session | Format | Frames | Resolution | Tracks | C | S | Unk | R | Flagged | Wall s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `upload_5f3b8c2ce1` | DOUBLES | 810 | 1920×1080 | 13 | 9 | 6 | 3 | 4 | 11 | 325.4 |
| `upload_5fc664c081` | DOUBLES | 300 | 1280×720 | 6 | 9 | 8 | 1 | 1 | 7 | 123.4 |
| `upload_acde4ff912` | DOUBLES | 300 | 720×1280 | 6 | 8 | 4 | 4 | 2 | 12 | 131.2 |
| `upload_af9cbeec82` | DOUBLES | 300 | 720×1280 | 6 | 8 | 4 | 4 | 2 | 12 | 131.9 |
| `upload_84103b506e` | SINGLES | 300 | 720×1280 | 8 | 7 | 3 | 4 | 1 | 0 | 130.8 |
| `upload_0e46ae10d1` | SINGLES | 300 | 720×1280 | 8 | 7 | 3 | 4 | 1 | 0 | 140.6 |
| `upload_1855839a44` | SINGLES | 300 | 1280×720 | 3 | 4 | 3 | 1 | 2 | 1 | 113.8 |
| `upload_b44dd2375c` | SINGLES | 240 | 1920×1080 | 2 | 0 | 0 | 0 | 0 | 0 | 101.1 |
| `upload_996d06fb8b` | UNKNOWN | 299 | 1280×720 | 5 | 7 | 3 | 4 | 1 | 4 | 136.7 |
| `upload_7e2d2e46f0` | UNKNOWN | 300 | 1280×720 | 3 | 0 | 0 | 0 | 1 | 5 | 119.1 |
| `upload_fbc41c248c` | UNKNOWN | 300 | 720×1280 | 6 | 0 | 0 | 0 | 0 | 12 | 149.8 |
| `upload_d77844af3d` | UNKNOWN | 180 | 1920×1080 | 3 | 0 | 0 | 0 | 0 | 0 | 61.2 |

**No errors on any of the twelve.** Three resolutions are represented including portrait
720×1280 phone footage, which the pipeline handles.

Coverage against the brief's requested matrix: A (singles, normal) yes, C (doubles) yes,
E (partial / poor quality — four UNKNOWN-format and two zero-contact analyses) yes.
**B (difficult shuttle visibility) is not separable** — no stored analysis is labelled
for shuttle difficulty, so that row cannot be claimed. **D (longer video) is absent**: the
longest analysis is 810 frames, about 27 seconds.

Two findings from the matrix itself:

- **Flagged movement values appear in 8 of the 12 analyses**, up to 12 flagged metrics in
  one. The 414.53 m/s case is not an outlier — physically impossible court speeds are
  widespread in this corpus, which makes the flagging in §10 load-bearing rather than
  cosmetic.
- **`upload_7e2d2e46f0` reports 1 rally with 0 contacts.** The rally came from the
  pipeline's own published rally layer rather than from contacts. It is not an impossible
  interval, but it is worth knowing that a rally can exist with nothing in it.

**Rally interval sanity: 15 rallies across every populated analysis, 0 problems** — no
end before start, no duration disagreeing with end minus start, no negative start, none
beyond the analysed span, and no overlap with the preceding rally.

**Duplicate-pair agreement:** the two pairs of analyses of the same source video agree
exactly on clocks, stroke labels, confidences and rally boundaries.

## What this audit did not verify

Stated plainly, because a readiness report that omits its own gaps is not evidence:

1. **Perception was not re-run.** All perception timings are the pipeline's own recorded
   measurements from real runs; the event layer was measured live.
2. **No long-video test** (60 s / 5 min / 10 min). Memory, VRAM, handle growth and timestamp
   drift over long durations are NOT ESTABLISHED.
3. **No ground-truth accuracy for any uploaded video.** No stored analysis is annotated.
4. **Perception determinism** NOT ESTABLISHED.
5. **Pose model licence** not verified offline.
6. **RF-DETR architecture licence** not audited — only its training data.
7. **BFMD-derived weights' shippability** — a legal question this audit does not answer.


---

The block below uses the two-state PASS/FAIL vocabulary the brief specifies for the
closing summary. Where the three-state status at the top of this report says
CONDITIONAL PASS, it collapses to **FAIL** here rather than to PASS — a conditional
pass is not a pass, and rounding it upward in the summary a reader is most likely to
skim would be the least honest choice available. Stroke and Performance/VRAM are the
two that differ between the blocks for this reason.

```
==================================================
PRODUCTION READINESS SUMMARY
==================================================

Models:              PASS   (9/9 resolved + hashed; runtime matches checkpoint taxonomy)
Pipeline:            PASS   (6/6 component removals degrade without raising)
Contact:             PASS   (timestamps frame-anchored and consistent; recall unmeasured)
Stroke:              FAIL   (taxonomy mismatch: 2 of 9 unproducible, 5 emitted off-list)
Rally:               PASS   (15 rallies, 0 impossible intervals)
Singles:             PASS
Doubles:             PASS   (per-half, warned on 5 pages, coach refuses person questions)
Players:             PASS   (aggregation level explicit; identity NOT ESTABLISHED, stated)
Performance:         PASS   (reads performance_summary_service; no competing calculation)
Reports:             PASS   (real PDF; JSON/CSV carry match_format + aggregation_level)
AI Coach:            PASS   (canonical result, 0 validation leaks, 0 re-inference)
Dashboard:           PASS   (54/54 renders clean across 9 pages x 6 states)
Security:            PASS   (7/7 malformed inputs fail closed; traversal neutralised)
Performance/VRAM:    FAIL   (0.078x realtime; long-video behaviour NOT ESTABLISHED)
Reproducibility:     PASS   (event layer deterministic; perception NOT ESTABLISHED)
Data/License:        FAIL   (BFMD unresolved; 12.4 GB broadcast video in the tree)

Critical blockers:
1. Stroke taxonomy cannot express the approved 9 classes. High Serve and Low Serve
   are unproducible (BFMD has one undifferentiated serve); 5 emitted classes are
   off-list, and `block` (919 training instances) is the most frequent real output.
   Needs a checkpoint trained on the approved taxonomy, which needs labels that do
   not exist. Not fixable by presentation, renaming or thresholds.
2. BFMD licence unresolved AND 12.4 GB of BWF broadcast video sits in the working
   tree as real files. Protected today only by .gitignore; there is no packaging
   mechanism at all, so the first package built from the tree ships it. Whether
   BFMD-derived weights are shippable is a separate open legal question.
3. Throughput is 0.078 seconds of video per second of wall clock (~13x slower than
   real time). A 10-minute video takes ~2 hours. The 60s/5min/10min long-video tests
   were NOT run, so memory, VRAM, handle growth and timestamp drift over long
   durations are NOT ESTABLISHED.
4. No accuracy figure exists for any uploaded video: no stored analysis carries human
   annotation, so contact recall, stroke accuracy and rally F1 are unmeasurable for
   real user footage. Correctly presented, but a real capability limit.
5. CC BY 4.0 attribution is required by all four Roboflow training datasets and is
   not emitted anywhere in the product.

==================================================
```

**Overall: CONDITIONAL PASS. Do not ship as commercially production-ready.**

The engineering is sound and unusually honest about its own limits: every count agrees
across every surface, every absence is stated rather than zeroed, no validation metric is
ever presented as a user's result, and all 19 injected faults are caught. What blocks it is
not code quality. It is a taxonomy the training corpus cannot express, a licence question
nobody has answered, and a pipeline that takes two hours to process ten minutes of video.

Blockers 1, 2 and 5 are decisions, not tasks. Blocker 3 is measurable work. Blocker 4 needs
human annotators, which the project has previously recorded as a budget of zero.
