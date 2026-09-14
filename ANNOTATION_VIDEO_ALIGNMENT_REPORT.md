# Annotation → Video Alignment — Report

```
SOURCE_ANNOTATIONS:            88,840
EXACT_FRAME_ALIGNMENTS:             0
NEARBY_ALIGNMENTS:                  0
AMBIGUOUS_ALIGNMENTS:               0
UNRESOLVED_ALIGNMENTS:              0
VIDEO_UNAVAILABLE:             88,840
CONTACT_EVENT_EXACT_MATCHES:        0
CONTACT_EVENT_UNRESOLVED:      88,840
FEATURE_EXTRACTION_POSSIBLE:        0
DOMAIN_APPROVED:                    0
TRAINING_ELIGIBLE:                  0
BLOCKED:                       88,840
```

**Every annotation is `VIDEO_UNAVAILABLE` — the earliest state in the chain. Nothing
reached alignment, so nothing could be NEARBY, AMBIGUOUS or UNRESOLVED.**

That distinction matters: a corpus with 88,840 UNRESOLVED alignments would mean alignment
was attempted and failed. Alignment was never attempted, because there was no video to
align against.

---

## 1. The chain, and where it stops

```
ANNOTATED                     ✓  88,840 strokes, 102 matches
→ VIDEO AVAILABLE             ✗  43 references resolve · 0 present locally
→ VIDEO IDENTITY VERIFIED     ✗  no digest exists for a video never ingested
→ FRAME ALIGNED               ✗  frame base UNKNOWN · tolerance NOT_CONFIGURED
→ CONTACT EVENT MATCHED       ✗  the pipeline has not run on any source video
→ FEATURE READY               ✗  no contact events, so no feature vector
→ DOMAIN APPROVED             ✗  0 eligible reviewers
→ TRAINING ELIGIBLE           ✗
```

Each transition is a separate gate with its own evidence, and each is reported on its own
(`test_30`). Collapsing them would hide which one to work on — and they do not fall in a
line: the mapping approval is blocked by something entirely unrelated to video.

## 2. Per dataset

```
                    ShuttleSet   ShuttleSet22   BadmintonDB
matches                     44             58        not in manifest
annotations             36,484         52,356        9,671 (not integrated)
video references            43              0        README links only
videos accessible           43              0        not checked
exact video identities       0              0        —
exact frame alignments       0              0        —
contact event matches        0              0        —
feature ready                0              0        —
domain approved              0              0        —
training eligible            0              0        —
```

## 3. Frame numbering

```
                        ShuttleSet        ShuttleSet22
annotation frame field  frame_num         frame_num
frame semantics         the hit frame     the hit frame
frame_index_base        UNKNOWN           UNKNOWN
known_offset            null              null
offset_status           NOT_ESTABLISHED   NOT_ESTABLISHED
fps_source              NOT_STATED        NOT_STATED
smallest frame seen     1,874             186
frames equal to zero    0                 0
```

The field name was read from the files, not assumed: both datasets carry `frame_num`, and
neither carries a `HitFrame` column. The published field list defines `frame_num` as
`sec * fps` — but the annotation files contain no fps column and no origin, and **no set
file in either dataset begins at 0 or 1**, so the data itself cannot settle the base.

**UNKNOWN blocks EXACT alignment**, which is the correct consequence rather than an
inconvenience: a one-frame convention error would be a one-frame error on every one of
88,840 strokes.

## 4. No tolerance, no offset

```
EVALUATION_POLICY.json         thresholds.contact.timing_tolerance_frames   null
CONTACT_PROMOTION_POLICY.json  matching_tolerance_frames                    null
                               state  UNDERIVABLE_WITHOUT_AN_ANNOTATION_PROTOCOL
```

Unchanged, and not invented. The alignment states are reused from `shuttleset_service`
rather than redeclared (`test_20`), and the three promotions the brief forbids are pinned:

```
NEARBY     Δ=2 with a tolerance of 5      stays NEARBY        (test_21)
AMBIGUOUS  two candidates within range    stays AMBIGUOUS     (test_22)
UNRESOLVED no tolerance configured        never becomes EXACT (test_23)
```

## 5. Contact events

No canonical contact event exists for any annotated match, because the pipeline has never
run on one. **None was fabricated to satisfy the dataset** — `test_27` walks the AST and
fails on any constructed event dict or any import of the contact layers.

The five event-match states are declared (`EXACT`, `NEARBY`, `AMBIGUOUS`, `UNRESOLVED`,
`NOT_FOUND`) so the machinery is in place, and every annotation currently sits at
`UNRESOLVED` — the evidence for a match is missing, not absent-and-checked.

## 6. Public coordinates were not substituted

ShuttleSet carries `hit_x`, `hit_y`, `landing_x`, `landing_y` and player locations. A
model could be trained on those today. **It would not be this project's classifier**, and
`test_29` asserts none of those column names appears anywhere in the alignment service.

The target remains:

```
PUBLIC ANNOTATION + PROJECT VIDEO → PROJECT PIPELINE → PROJECT CONTACT EVENT
                                  → PROJECT FEATURE VECTOR
```

## 7. Cross-dataset duplication — and the split it broke

**Eight matches appear in both ShuttleSet and ShuttleSet22 with identical per-stroke
content, 6,901 strokes.** Full detail in `SOURCE_VIDEO_ACQUISITION_REPORT.md` §5.

The consequence for alignment work: a match present twice would, if aligned, yield two
copies of the same annotated stroke pointing at the same video frame. Deduplication has to
happen at the match level before any of them enters a matrix, and the repaired
`partition_key` does that.

```
before   split keyed on dataset:match     8 matches could straddle partitions
after    split keyed on content           match-name overlaps: 0 / 0 / 0
```

## 8. Blocked rows are retained

All 102 matches are in `SOURCE_VIDEO_MANIFEST.json` with their own reference status,
access status, identity evidence and rejected candidates. Nothing was discarded: a record
that cannot become a training row is the evidence for why the count is zero, and deleting
it would leave the zero unexplained (`test_40`).

## 9. Counts are reproducible

`SV.counts()` called twice returns identical structures (`test_41`), every figure is read
from the manifest, and no figure is estimated or rounded. Where nothing was checked the
value is `NOT_CHECKED` — which is 0 here only because everything was checked.

## 10. Regression

```
TOTAL                4385 passed   18 failed   0 skipped
new tests               50          test_source_video_alignment.py, all passing
pre-existing failures   18
new failures             0
```

Entering this phase the suite stood at **4336 passed / 17 failed**. It now stands at
**4385 / 18**: the 50 new tests all pass, and one failure that was already there came
back. The arithmetic is only honest with both halves stated, so both are below.

### The one regression this phase caused, and how it was fixed

`test_public_dataset_training.test_33_the_split_unit_is_the_match` failed on the first
full run. The `partition_key` repair in §7 overwrote `split_unit` with a sentence:

```
before   "MATCH"
after    "MATCH, keyed by content so a match present in two datasets cannot straddle …"
```

**A manifest vocabulary field is a token, compared exactly** — the test asserts
`== "MATCH"`, exactly as `EVALUATION_SPLIT_MANIFEST.json`'s asserts `== "SESSION"`. Prose
in a token field is worse than a failing test: it means no reader, and no other manifest,
can compare two split units at all.

Fixed by restoring the token and moving the qualification to a sibling `split_unit_note`,
the shape `scripts/run_ground_truth_evaluation.py` already uses. **The test was not
touched.** All 56 of that module's tests now pass, and the split figures are unchanged:
102 matches, 94 partition keys, every overlap 0.

### The failure that is not this phase's, and the evidence

`test_ai_analysis_ui.test_02_no_answer_text_ever_carries_a_validator_internal` fails on
`"What is Track 2's average speed?"`, because the model rewrite reads:

```
Track 2's average court speed is 0.33 m/s (MEASURED).
```

Qwen echoes the evidence-state token out of the prompt cell and the narration validator
passes it. That is a real defect in the answer path — it is exactly the leak the banned
token list exists to catch — and it is **not caused by anything in this phase**, which
adds one service, one dashboard panel and a set of artefacts, none of them reachable from
`narration_service`.

The evidence is the suite history rather than an assurance:

```
run 22  2026-09-09 22:58   34 passed  1 failed   same test, same message
run 26  2026-09-10 08:02   34 passed  1 failed   same test, same message
run 28  2026-09-10 09:54   34 passed  1 failed   same test, same message
run 29  2026-09-10 10:43   35 passed  0 failed   <- the outlier
run 31  2026-09-10 12:47   34 passed  1 failed   same test, same message
```

**Run 29 is the anomaly, not run 31.** The test passes only when no local model answers:
with the server down the deterministic facts are returned unrewritten and carry no state
token; with it up the rewrite is produced (latency 2.36 s, temperature 0, so the same
sentence every time). Run 29 is the baseline this phase happened to be measured against,
which is why the count reads +1.

The practical consequence for anyone reading a future regression report: **diff the
failure list, never the totals**, and check whether a model server was responding before
attributing a change to code.

### The other 17

Unchanged, unmodified, and all three groups were established before this phase:

```
14   the stalled analysis upload_b44dd2375c   240 declared frames, 20 rows written
 2   tests that hardcode measured values      test_coach_insights.test_29,
                                              test_visual_disambiguation.test_27
 1   test_interactive_dashboard.test_28       a path-adopted run has no content digest
```

`upload_b44dd2375c` is the user's data and was never modified. Causation was proved by
copying the pair aside, moving it out of `outputs/analysis/`, re-running, and moving it
back — the files were restored byte- and mtime-identical.

## 11. Dashboards

```
run_dashboard.py        127.0.0.1:8501   http 200
run_coach_dashboard.py  127.0.0.1:8502   http 200
```

Both restarted after the service was added, because a running Streamlit server keeps
imported service modules cached and would otherwise serve the panel's previous shape.
