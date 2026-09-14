# AI Coach Insights & Interactive Coaching — Acceptance

```
AI COACH INSIGHTS:           IMPLEMENTED
INTERACTIVE COACH CHAT:      IMPLEMENTED
QWEN2.5-1.5B-INSTRUCT ONLY:  VERIFIED
MODEL FALLBACK:              REFUSED
DETERMINISTIC FALLBACK:      IMPLEMENTED
NUMERIC GROUNDING:           PASS
METRIC ATTRIBUTION:          PASS
COACH CLAIM VALIDATION:      PASS
CROSS-VIDEO ISOLATION:       PASS
INTERACTIVE CHART LINKING:   IMPLEMENTED
PLAYER INSIGHT CARDS:        IMPLEMENTED
MATCH INSIGHTS:              IMPLEMENTED

TESTS:
  Existing 3014
  New         52
  Total     3066
  Failures     0

ANALYTICS MODIFIED:          0
EVIDENCE MODIFIED:           0
TRACKING PIPELINE MODIFIED:  0

VALIDATION STATUS: NOT_VALIDATED
```

---

## The change that fixes the stated problem

The brief's problem was that Qwen writes "impressive", "consistent" and "better", gets
rejected, and the user sees a verification error.

**The architecture is now inverted.** Previously the model composed an answer and the
validator judged it. Now the insight engine produces the finished answer first, and the
model is offered those sentences and asked only to join them readably.

```
measurements → deterministic facts → Qwen rewrite → fidelity check → response
                      │                                                  ▲
                      └──────────── shown directly if anything fails ────┘
```

The model's job no longer contains an opportunity to evaluate. And when it evaluates
anyway, what it was given was already a complete answer — so the reader gets
measurements, never an error. **No path in the service returns a verification message to
a reader**, asserted by test across every question type.

## Files created

`ai_coach/`: `insight_engine`, `insight_rules`, `insight_templates`,
`metric_interpreter`, `coach_questions`, `coach_fallback`, `response_validator`,
`chart_context`. Plus a rebuilt `15_AI_Coach.py` and `src/tests/test_coach_insights.py`.

**No analytics, evidence, tracking or pipeline module was modified.**

## §22 scenario, as run

> Yellow Shirt player recorded **19.56 m** of measured movement distance, while Black
> Shirt player recorded **19.14 m**.
> The measured difference was **0.43 m**.

`source: 📊 Deterministic Analytics Report`, `model_used: False`, no ranking claim.

### One correction to the brief

§7 and §22 state the difference as **0.42 m**. That comes from subtracting the already
**rounded** display values (19.56 − 19.14). From the raw measurements it is
19.5635 − 19.1384 = 0.4251, which displays as **0.43 m**.

Rounding before subtracting is the wrong order of operations and loses precision, so the
engine keeps 0.43 and a test pins it. The brief's figure is a plausible-looking wrong
answer of exactly the kind this system exists to avoid.

## Rewrite fidelity

A rewrite may reorder and reword. It may not:

| Check | Example caught |
|---|---|
| add a number | "…and 42 rallies" |
| drop a number | a value silently omitted |
| change a unit | "19.56 m/s" where 19.56 m is a distance |
| invent a player | "Track 9 recorded…" |
| make a claim | "an impressive 19.56 m" |

**Expanding a unit is accepted**: "2.48 m/s" → "2.48 metres per second" is the same
measurement said more readably, and rejecting it would refuse the improvement the
language layer exists to make. Requiring a boundary after the unit is what stops `m`
matching the prefix of `m/s`.

## Defects discovered

1. **The mandated disclaimer was being rejected as a claim.** The closing note —
   *"…should not be interpreted as an assessment of playing skill, fitness, tactics or
   overall ability"* — contains the words it denies, so a **faithful** rewrite that
   reproduced it was refused. That is the most careful answer the model can give, and it
   was the one being thrown away. The guard now strips known fixed denial sentences
   before scanning; a claim appended *after* a disclaimer is still caught, verified by
   test.
2. **The unit check rejected correct expansions.** "19.56 meters" failed against
   "19.56 m". Fixed with a unit-equivalence map plus a boundary rule.
3. **`COMPARISON_BOTH` was missing a format argument** and raised on every comparison —
   caught immediately by running it rather than reading it.

## Coach behaviour

| Question | Mode | Source | model_used |
|---|---|---|---|
| Compare the yellow and black player | PLAYER_COMPARISON | deterministic | **False** |
| How did the yellow player move? | MOVEMENT | facts → rewrite → fallback | False |
| Where did the player spend most time? | COURT_MOVEMENT | facts | False |
| How reliable is this analysis? | LIMITATIONS | deterministic | False |
| Who is the better player? | REFUSED | — | False |

The refusal offers alternatives rather than stopping: *"I can compare measured movement
distance, average speed, or court coverage instead."*

## Suggestions, cards, insights, charts

- **Suggested questions are generated from metrics that are actually measured** for the
  selected player. A suggestion is a promise; offering one whose only answer is "that
  metric is missing" teaches a user the tool is broken.
- **Insight cards** carry value, status, what the metric shows **and what it does not**.
  The second half is the point: "Court Coverage 16.67%" invites a conclusion about court
  control, and only the denial stops it.
- **Match insights** count *tracks*, not players — a track that broke and re-acquired is
  two tracks and one person, and this layer cannot tell which happened.
- **Chart linking** returns highlight instructions. It never changes a value, a unit, a
  status, or which players are plotted; highlighting dims the others rather than removing
  them.

## Data Mode and Coach Mode

Both read the same evidence. Coach mode may rephrase; it cannot change a number, and a
test asserts the numerals in both modes are identical.

## Known limitations

- **Nothing is VALIDATED.** No independent ground-truth evaluation has run. Not
  promotable, and no coaching or skill accuracy is claimed.
- **Measurement quality is DIAGNOSTIC_ONLY** — thresholds remain unlocked, and the coach
  says so rather than implying reliability is established.
- **Most rewrites still fail validation.** Qwen2.5-1.5B-Instruct continues to reach for
  evaluative language even when asked only to rephrase. The difference is that this now
  costs fluency instead of costing the answer.
- **The suite takes ~10 minutes** because the coach tests exercise the live model rather
  than a stub. That is deliberate: a stubbed model would not have found any of the three
  defects above.
- **Player resolution is supplied by the caller.** The coach never chooses between
  ambiguous candidates; that decision belongs to a person on the disambiguation page.
