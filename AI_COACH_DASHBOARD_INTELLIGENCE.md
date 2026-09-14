# AI Coach Dashboard Intelligence Layer — Acceptance

```
AI COACH INSIGHTS:            IMPLEMENTED
CENTRAL PLAYER RESOLUTION:    REUSED (unchanged)
MOVEMENT INSIGHTS:            IMPLEMENTED
COURT POSITION INSIGHTS:      IMPLEMENTED
PLAYER COMPARISON:            REUSED (deterministic engine)
HEATMAP INTEGRATION:          REUSED (one renderer)
QUALITY-AWARE REPORTING:      IMPLEMENTED
LLM REWRITE LAYER:            REUSED (unchanged)
DETERMINISTIC FALLBACK:       VERIFIED

ANALYTICS MODIFIED:           0
EVIDENCE MODIFIED:            0
EVIDENCE IDs MODIFIED:        0
TRACKING PIPELINE MODIFIED:   0
MEASUREMENT CALCULATIONS:     0

VALIDATION STATUS:            NOT_VALIDATED
```

---

## 1. What was added

One service — `streamlit_app/services/coach_intelligence.py` — and two new sections on
the existing unified page. Nothing was rewritten: the report engine, comparability
engine, quality service, player resolver, label map and heatmap renderer are all called,
not reimplemented.

The service **arranges and does not calculate**. `test_60` walks its AST and fails on any
arithmetic operator applied to a value, so a number on a card cannot differ from the
number in the evidence — it is the same string, formatted once by the display layer.

## 2. The line the layer must not cross

A measurement may be **described**. It may not become a claim about a person.

> "Aarav recorded 29.08 m of measured movement" — what the system computed.
> "Aarav moves well" — a quality of a human being, which nothing here measures.

The banned vocabulary is stored as data (`ABILITY_WORDS`) rather than as a comment, so
`test_50` can assert no rendered insight sentence on the real analysis contains one, and
`test_52` can assert the same of the whole rendered page.

## 3. The §18 acceptance output, from the live analysis

```
Aarav recorded 29.08 m of measured movement.
Most tracked positions for Aarav were observed in the back-court area (57 measured positions).
11 of 13 measurements are available for Aarav. The rest are shown as unavailable rather than as zero.
```

29.08 m is the brief's own example figure, unchanged. Under the answer the page then
shows Aarav's five movement cards, the court sentence, the availability count, the court
heatmap filtered to Aarav, and the data-limitations section — because a coaching answer a
reader cannot check is a claim.

## 4. "Observed", never "prefers"

The brief's sharpest requirement, and the one worth restating:

| Written | Not written |
|---|---|
| "Most tracked positions for Aarav were observed in the back-court area (57 measured positions)." | "Aarav prefers the back court." |

"Prefers" claims a disposition that outlives the footage, inferred from 57 samples in one
video. It is unfalsifiable, it reads as the more useful sentence, and it is the one a
coach would change a training plan over. `test_28` bans *prefers, likes, favours, tends
to, usually, habit, chooses* from the court card, and the card carries
`visual_descriptor.NOT_A_HABIT` with it rather than restating the rule in weaker words.

Five regions, closed vocabulary: **front-court, mid-court, back-court, left, right**
(`test_21`–`test_25`, `test_30`). Which one applies is decided by `visual_descriptor`,
which owns the sample threshold — an ambiguous position names **no** area (`test_27`) and
absent data says so rather than guessing (`test_26`).

## 5. A real bug this found

**`EQUAL` rows were being reported as unavailable for both players.**

My first cut branched on `case != "BOTH_MEASURED"`. `EQUAL` is a case where both sides
*were* measured and happen to match — so four measured metrics (tracking duration,
visibility, frames observed, track fragments) were captioned *"is not available for
either player in this video"* with their values on the same screen.

The branch now reads each side's `available` flag, which is the actual fact. `test_15`
pins it against the live analysis.

```
Tracking Duration   0.00 s   Both tracks recorded the same measured tracking duration of 9.90 s.
```

## 6. Missing is never zero

| Status | Card value | Meaning |
|---|---|---|
| `MEASURED` value 29.0752 | **29.08 m** | computed |
| `MEASURED` value 0.0 | **0** | computed, and genuinely zero |
| `MISSING` | **Not measured** | not produced for this video |
| `UNAVAILABLE` | **Not available in this analysis** | the pipeline does not measure it |

`test_09` asserts a measured zero still shows a zero — hiding it would be as wrong as
inventing one. `test_10` asserts a missing metric's value string contains no `0` at all.
`test_11` asserts MISSING and UNAVAILABLE keep different words. `test_12` asserts an
unmeasured metric still gets a card, because a row that quietly disappears leaves a screen
that looks complete while omitting what the reader came to check.

## 7. Ranking, only in the sanctioned wording

"Who recorded the highest measured movement distance?" is answered **deterministically,
with no model call at all** (`test_59`). `report_service.quality_ranking` is the only
phrasing allowed to say who recorded the most of something without saying who is better,
and its exclusions and caveat travel with it:

> "Among the compared tracks, Player 4 recorded the largest measured movement distance at
> 65.68 m." · "This ranking includes only tracks with available measurements and does not
> represent overall player performance." · "Excluded: Player 5, Player 6."

Only the player names are relabelled. A rewrite of this is a rewrite of the one sentence
on the page most likely to be read as a verdict.

## 8. Quality is stated, not graded

`DIAGNOSTIC_ONLY` / `POLICY_NOT_LOCKED`, reported as-is:

> "Measurement quality thresholds are not currently locked."

No HIGH/MEDIUM/LOW — `test_19` asserts the bands appear nowhere in the service. 19
thresholds are unset and no authority is named; a threshold fitted to this pipeline's own
output would only prove the system agrees with itself, while reading to a coach as a
verdict.

## 9. The LLM layer, unchanged and verified

```
MEASUREMENTS → DETERMINISTIC REPORT → STRUCTURED INSIGHTS → optional rewrite → validation → user
```

The insight service imports no model (`test_37`), so the answer cannot depend on one being
present, and `test_38` builds a full insight set with no model in the picture. Six
validator behaviours are pinned exactly as §17 lists them:

| Rewrite | Verdict |
|---|---|
| faithful | `ok` |
| invents a metric ("14 smashes") | `ADDED_NUMBER` |
| changes a number (29.08 → 39.08) | `ADDED_NUMBER` + `DROPPED_NUMBER` |
| changes a unit (m → km) | `UNIT_CHANGED` |
| "is the fitter player" | `PROHIBITED_CLAIM` |
| "performed better than Veer" | `PROHIBITED_CLAIM` |

On every failure path the reader gets the deterministic sentences. `test_39` asserts the
rendered page contains no "could not be verified", no "validation failed", no
`MODEL_IDENTITY_MISMATCH`.

## 10. §14 — why the claim guard does not reject the denial statements

The brief asks that the limitation sentences not be rejected as claims. They are not,
**and no validator was weakened to achieve it**: the guard runs on a model *rewrite* only
(`RV.validate_rewrite`), and these sentences are authored by `coach_intelligence` and
rendered as written. `test_40` asserts both halves — that the guard checks the rewrite,
and that it never sees this service's text.

That distinction matters. Checking the guard's own behaviour shows it *does* flag
*"…have not been validated against independent human ground truth"* on the word
`validated`. Teaching it to accept that sentence would also teach it to accept a **model**
writing it, which is a different and much weaker system. The architectural answer is the
right one: the system may state its own denials; the model may not.

A consequence worth knowing: whenever a limitation sentence is in scope for a rewrite, the
rewrite must reproduce it and will then be refused. That is one more contributor to the
already-recorded finding that the Qwen rewrite reaches the reader rarely.

## 11. Section order (§13)

```
🏸 AI Badminton Coach   →   Match overview   →   👥 Player overview
→ 🏃 Movement insights  →   🗺 Court movement heatmap   →   ⚖️ Player comparison
→ 🧠 AI Coach insights  →   💬 Ask your AI Coach   →   ⚠️ Data limitations
→ 📊 Measurement quality · ℹ️ About · 🔬 Advanced Details
```

Verified rendering in order against the live analysis (`test_46`).

**This order contradicts the previous brief**, which put AI Coach insights before the
heatmap. The two briefs genuinely disagree; the later one is in force, so
`test_coach_dashboard_unified.SECTIONS` was reordered and two sections added to it. Every
section it asserted is still asserted — a reorder of the requirement, not a relaxation.

## 12. Heatmap and player names

One renderer. `test_43` asserts the page contains no `Histogram2d`, no `add_shape`, no
`go.Figure` and does call `CT.render`. The selector shows display labels and resolves back
through `ctx["tracks"]` to a track before filtering — the label is never the key
(`test_42`). `test_41` asserts a typed name reaches the selector and no `track_` string is
in it.

Track ids appear in exactly one place: the Advanced Details rows (`test_44`, `test_45`).

## 13. One gap found and reported, not patched

`response_validator.check_no_new_entities` is documented as *"No player named that the
facts did not name"*, but it only detects invented **track** references — a rewrite saying
*"Rahul recorded more"* passes it. Measured, not fixed: closing it means matching arbitrary
capitalised tokens against the label set, which would refuse legitimate rewrites over words
like "Court" or "Movement", and the rewrite path already reaches the reader rarely.
Reported here rather than patched, because §16 says compose rather than change validators.

## 14. Tests

```
Existing                                     3511
New in src/tests/test_coach_intelligence.py    64
Total                                        3576
Failures                                        1   (pre-existing, unrelated)
```

Full suite: **3575 passed, 1 failed**. The failure is
`test_interactive_dashboard.test_28` — a path-adopted analysis has no content digest
because `pipeline_service.adopt_local_path` does not hash the file. Unchanged by this
work, diagnosed in `BADMINTON_COURT_HEATMAP.md`, and still open by decision.

Covering every group §17 names: player resolution (7), movement (6), comparison (7), court
insights (10), LLM (10), heatmap (5), sections (4), ability claims (5), question intent
(5), nothing-recalculated (5).

One existing assertion was **repointed, not weakened** —
`test_coach_dashboard_unified.SECTIONS`, for the §13 reorder described above. No test was
deleted.

One of my own new tests failed on itself and was corrected rather than relaxed: `test_51`
banned comparative words from the service source, and the service's own `ABILITY_WORDS`
list — the ban, written down — matched. The scan now excludes that tuple and separately
asserts it is still complete.

## 15. Nothing else changed

`test_62` renders the whole page and compares every bundle cell before and after.
`test_63` asserts evidence ids are carried, never created. `test_61` asserts the service
imports no pipeline module, detector or OpenCV. `test_64` asserts nothing claims
`VALIDATED` — because nothing is. No ground-truth validation has been run, and none is
claimed.
