# Interactive AI Coach — Acceptance

```
AI COACH CONVERSATION:      IMPLEMENTED
CONTEXTUAL QUESTIONS:       IMPLEMENTED
FOLLOW-UP QUESTIONS:        IMPLEMENTED
DATA-AWARE SUGGESTIONS:     IMPLEMENTED
PLAYER RESOLUTION:          REUSED (unchanged)
DETERMINISTIC GROUNDING:    PASS
LLM CLAIM VALIDATION:       PASS
HEATMAP INTEGRATION:        IMPLEMENTED (one renderer)
COMPARISON EXPERIENCE:      IMPLEMENTED

ANALYTICS MODIFIED:         0
EVIDENCE MODIFIED:          0
EVIDENCE IDs MODIFIED:      0
PIPELINE MODIFIED:          0

VALIDATION STATUS:          NOT_VALIDATED
```

---

## 1. What was added

Three services, exactly as §15 names them, plus a rewritten `ask()` section:

| Module | Job |
|---|---|
| `services/coach_suggestions.py` | which questions this data can answer |
| `services/coach_question_router.py` | the ordered gate: intent → context → resolution → availability |
| `services/coach_conversation_service.py` | what "he" refers to, scoped to one analysis |

None of them calculates. `test_54` walks the router's AST and fails on arithmetic;
`test_56` and `test_57` assert the suggestion and conversation services never resolve a
player themselves.

## 2. The order is the safety property

```
question → intent → context → resolution → availability → deterministic → optional rewrite
```

Each stage can stop the pipeline, and **every stop happens before a language model is
reachable**. That is what makes "Who is fitter?" safe — not that the model declines, but
that the model is never asked. A 1.5B model given an unanswerable question answers it
fluently, and a fluent answer to an unanswerable question is indistinguishable from a
real one.

Measured on the live analysis:

```
Who is the better player?   INTENT  model=False
  → "This analysis contains tracking measurements, but the current analytics do not
     contain a validated measure of overall playing ability."
Who is fitter?              INTENT  model=False
  → "…but fatigue and fitness are not quantities anything here measures."
How is their technique?     INTENT  model=False
  → "…but tactics and technique are not observed; the pipeline measures movement."
```

`test_40` asserts all six refusal shapes stop at `INTENT` with `reaches_model: False`.
`test_42` asserts a refusal reads as an answer, not an error — no "error", "failed",
"invalid" or "sorry", because a refusal rendered as a fault reads as a broken system
rather than an honest one.

## 3. Follow-up questions

The brief's own example, working on the live analysis:

```
"How did Aarav perform?"      → track_1
"What about his movement?"    → "What about Aarav's movement?"   → track_1
"Compare him with Veer."      → "Compare Aarav with Veer."       → track_1, track_2
```

Two design decisions worth stating:

**The pronoun is expanded before resolution, not inside it.** The rewritten question then
takes exactly the path a typed question takes, so "his movement" and "Aarav's movement"
cannot resolve differently (`test_22` asserts the ordering in the router's source).
Teaching the resolver about pronouns would have given it a second job with no evidence
behind it.

**The context stores track ids, never a name.** `test_17` asserts "Aarav" appears nowhere
in a stored context. A stored name would silently change who the conversation is about
the moment a second track was given that name.

```python
{"selected_player_ids": ["<video>:track_1"], "last_resolved_players": ["track_1"],
 "last_metric": "movement_distance", "last_question_type": "MOVEMENT_COACH"}
```

A pronoun with nothing to refer to returns `NEEDS_CONTEXT` and is **not** answered about
a plausible substitute (`test_16`). A context from other footage is discarded, not
re-pointed at whichever track now carries that id (`test_18`, `test_19`, `test_20`).

## 4. Suggestions are gated on what was measured

A button reading "How far did Aarav move?" tells the reader the system knows how far
Aarav moved. Pressing it and being told the metric is missing is worse than never
offering it.

```
movement_distance MEASURED  → "How far did Aarav move?", "Show Aarav's movement."
movement_distance MISSING   → neither; "What was Aarav's average measured speed?" stays
one player missing a metric → that metric produces no comparison question
```

Ability questions are never suggested (`test_04`) — not because the coach answers them
badly, but because a suggested question is an offer, and offering one the system exists
to refuse teaches the reader the system is evasive rather than that the measurement is
absent. The ban is `coaching_modes`' own definition (`test_05`), so a topic that becomes
refusable stops being suggested at the same moment.

## 5. Two real defects found

**`NOT_COMPARABLE` was unreachable.** `coach_intelligence.comparison_cards` read
`comparable.get("comparable", True)` — a key the comparability engine has never
returned. It defaulted to `True`, so **every** metric compared, including any the engine
had ruled out. The engine reports a `status` (`COMPARABLE` / `LIMITED_COMPARABILITY` /
`NOT_COMPARABLE` / `POLICY_NOT_LOCKED`); the branch now reads it. `test_28` asserts the
boolean does not exist and that the code no longer looks for it.

The fix needed care in the other direction: **every** metric in this repo is currently
`POLICY_NOT_LOCKED`, so suppressing on that status would have emptied the comparison
table while the same values sat on screen above it. `POLICY_NOT_LOCKED` withholds a
*verdict*, not the measurements — `test_28b` pins that.

**The page passed the un-expanded question to the model.** Fixed as part of §8; the model
now receives `effective`, the expanded question, so it is never handed a pronoun it would
have to resolve itself.

## 6. Response structure (§3)

```
🤖 Coach answer            deterministic sentences, whichever path produced them
   📊 Measurement-Based Answer · 🤖 AI-Rephrased (only if a rewrite survived)
📊 Key measurements        the five movement cards, from coach_intelligence
   court sentence · availability count
📊 Metric comparison       the deterministic engine's rows, relabelled (two players)
📍 Court analysis          the existing CT.render, filtered to the resolved tracks
🔍 Explore further         navigation to Performance / Analytics / Compare
```

The badge **reports** what the coach service decided; it never decides it (`test_38`).
The sentences are rendered by a call that does not mention `model_used`, and before it is
computed — so the answer is identical on every path.

## 7. Contextual dashboard updates (§9)

Asking about Aarav selects Aarav everywhere: `_remember` writes to `ST.SELECTED`, and a
two-player question writes `ST.COMPARE_A`/`ST.COMPARE_B` — the same keys every other
screen reads (`test_52`). An **ambiguous** reference writes nothing (`test_53`): the
brief's "do not silently change the user's player selection if resolution is ambiguous",
asserted structurally.

## 8. Comparison cases (§5)

| Case | Behaviour | Test |
|---|---|---|
| `BOTH_MEASURED` | the engine's own sentence, relabelled | `test_23` |
| `ONE_MISSING` | "…available for Aarav but not for Veer" | `test_24` |
| `BOTH_MISSING` | "…not available for either player", no winner named | `test_25` |
| `EQUAL` | a **measured** case, not a missing one | `test_26` |
| `NOT_COMPARABLE` | not compared; the engine's reasons shown | `test_27` |
| `POLICY_NOT_LOCKED` | measurements shown, verdict withheld | `test_28b`, `test_29` |

No comparison number is computed in the dashboard (`test_30` bans `-`, `/`, `round(`,
`abs(` from that block).

## 9. Requirements that conflicted with the existing architecture

**Three, all resolved in favour of this brief, all recorded.**

1. **§12's "AI-Rephrased" badge vs. `test_37`'s ban on `model_used`.** The earlier brief
   banned the token from the chat block to guarantee no branch can tell an accepted
   rewrite from a refused one. §12 requires exactly that distinction — for a *caption*.
   Repointed: `validation`, `rejected_text`, `safe_to_display`, `VALIDATION_FAILED` and
   "could not be verified" remain banned, and two new assertions require the answer to be
   rendered by a call that does not mention the flag, before the flag is read. The
   guarantee that matters — the reader never gets an error instead of an answer that
   already existed — is unchanged and now asserted more precisely.

2. **`AC.coach(question, …)` vs. `AC.coach(effective, …)`** (`test_40`). The model must
   receive the expanded question, or §8's follow-ups would hand it a pronoun.

3. **§13's example refusal wording.** The brief asks for "Technique is not measured by the
   current analysis." The system answers *"This analysis contains tracking measurements,
   but tactics and technique are not observed; the pipeline measures movement."* The
   refusal reason is sourced from `coaching_modes` rather than restated here, so the rule
   and its explanation cannot drift apart — I judged one definition worth more than
   matching the example text exactly.

## 10. Unresolved limitations

- **"Who has better technique?" is refused as an *ability* question, not a *technique*
  one.** `coaching_modes` checks its patterns in order and "better" matches first. The
  refusal is correct and honest; only the attributed reason is the broader one.
  Reordering the patterns would change which reason fires for other questions too, so it
  is reported rather than changed.
- **`check_no_new_entities` still only catches invented *track* references** — a rewrite
  naming a person who is not in the evidence passes. Carried over from the previous phase,
  unchanged, and pinned by `test_36` at its actual behaviour.
- **Appearance records carry no analysis id**, so two analyses of one video share them.
  Unchanged from the previous phase; recorded as `PRR.APPEARANCE_SCOPE`.
- **Nothing is validated against human ground truth.** `NOT_VALIDATED`.

## 11. Tests

```
Existing                                        3576
New in src/tests/test_coach_conversation.py       61
Total                                           3637
Failures                                           1   (pre-existing, unrelated)
```

Full suite: **3636 passed, 1 failed**, run with both dashboards stopped so nothing
competed for the names file. The failure is `test_interactive_dashboard.test_28` — a
path-adopted analysis has no content digest because `pipeline_service.adopt_local_path`
does not hash the file. Unchanged by this work and still open by decision.

Six existing assertions were **repointed, not weakened**, all for the same reason: the
chat now reaches the resolver through `coach_question_router` rather than calling it
directly, so tests naming the direct call had to name the router instead. Each still
requires the resolver to run before the model, and one is now stronger — it additionally
checks the router's own source for the `PRR.resolve` call and for the absence of any
bypass.

| Test | Repointed to |
|---|---|
| `player_reference_resolution.test_35` | `ROUTE.route(` before `AC.coach(`, plus the router's own call |
| `player_reference_resolution.test_36` | the `NEEDS_SELECTION` guard |
| `player_reference_resolution.test_40` | caller list, plus `ROUTE.route(` in the chat |
| `player_reference_resolution.test_42` | `ROUTE.route(question, ctx[analysis], ctx[player_labels]` |
| `central_player_resolution.test_40` | either spelling, plus the router checked for bypasses |
| `coach_dashboard_unified.test_37`, `test_40` | the two §9 conflicts described above |

No test was deleted and no validator was weakened.

## 12. Regression

`test_58` routes three questions and compares every bundle cell before and after.
`test_59` compares every evidence id across a full page render. `test_46` renders all six
sections and asserts the five deep view modules still exist. `test_47` asserts one heatmap
renderer — and deliberately permits `RS.court_points(`, which is reuse of the report
service's own function rather than a second implementation.
