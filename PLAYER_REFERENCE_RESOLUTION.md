# Natural Player Reference Resolution — Acceptance

```
NATURAL PLAYER RESOLUTION:     IMPLEMENTED
USER NAME RESOLUTION:          IMPLEMENTED
APPEARANCE RESOLUTION:         IMPLEMENTED
AMBIGUITY HANDLING:            IMPLEMENTED
VISUAL PLAYER SELECTION:       IMPLEMENTED
CROSS-VIDEO ISOLATION:         PASS
AI COACH PLAYER CONTEXT:       IMPLEMENTED
LLM PLAYER RESOLUTION:         NOT USED
TRACK ID LEAKAGE:              BLOCKED

ANALYTICS MODIFIED:            0
EVIDENCE MODIFIED:             0
TRACKING PIPELINE MODIFIED:    0

VALIDATION STATUS:             NOT_VALIDATED
```

---

## 1. How users can now refer to players

Five ways, resolved in this order by `services/player_reference_resolver.py`:

| Priority | Matched by | Example | Confidence |
|---|---|---|---|
| 1 | `USER_ENTERED_NAME` | "How did **Aarav** perform?" | EXACT |
| 2 | `DEFAULT_PLAYER_LABEL` | "Compare **Player 1** and **Player 2**" | EXACT |
| 3 | `APPEARANCE_DESCRIPTOR` | "the **yellow shirt** player" | DESCRIPTOR |
| 4 | `COMPOSITE_DESCRIPTOR` | "**yellow shirt with black shorts**" | DESCRIPTOR |
| 5 | `TRACK_ID` | "**track_1**" — accepted, never displayed | EXACT |

Measured on the live analysis:

```
How did Aarav perform?          → Aarav      USER_ENTERED_NAME
Compare Aarav and Veer          → Aarav, Veer
Compare Player 3 and Player 4   → DEFAULT_PLAYER_LABEL ×2
Show Aarav's heatmap            → Aarav
How did track_5 do?             → Player 4   TRACK_ID   (label stays "Player 4")
How did Player 99 do?           → NOT_FOUND, blocked
```

**Priorities 1 and 2 did not exist before this work.** The previous extractor understood
appearance and track ids only — "Aarav" and "Player 1" produced no reference at all.

## 2. How player names are assigned

Unchanged from the previous pass: typed in the dashboard's name editor, stored in
`outputs/player_names.json` keyed **video + analysis + track**. All three must match.

## 3. How appearance descriptors work

Delegated to `visual_descriptor`, which already applies the descriptor ladder and refuses
a colour worn by two tracks. The resolver does not reimplement any of it — `test_55`
asserts there is no second colour-matching implementation, because a second opinion on
which descriptions are unique would eventually disagree, and the disagreement would be a
wrong player.

An appearance match sets `matched_by = APPEARANCE_DESCRIPTOR` and **leaves the label
alone**: resolving "the yellow shirt player" returns `label: "Player 1"`, not "Yellow
Shirt". Appearance identifies a track; it never becomes a name (`test_44`, `test_45`).

## 4. How ambiguity is handled

`AMBIGUOUS`, with every match returned and none chosen. The resolver has no first-match
shortcut, no ranking, no scoring — `test_13` asserts the single-match branch is guarded by
a length check and that no `min(`, `max(`, `sorted`, `best`, `closest` or `score` appears.

Three routes reach it, and all three are tested: two yellow shirts, two black shirts, and
**two tracks carrying the same typed name**. That last one matters — a name is not an
identifier, so "Aarav" with two Aaravs means either, and the resolver says so rather than
picking. The disambiguated label ("Aarav · Player 1") still resolves exactly.

In the dashboard the reader gets selection cards — label, appearance, court position, and
a Select button. Never a default.

## 5. How cross-video safety works

Every resolution checks video, analysis and track:

- appearance records belonging to another video → `CROSS_VIDEO_REJECTED` (`test_20`)
- a name assigned in another video → not resolved (`test_21`)
- a caller stating a scope that disagrees with the analysis → refused (`test_22`)
- a stored selection from another video or another analysis → not current
  (`test_23`, `test_24`)

`CROSS_VIDEO_REJECTED` and `NOT_FOUND` are **different states with different messages**
(`test_19`). Reporting "no player found" for data that exists but belongs elsewhere would
hide the cause.

A confirmed selection stores `{video_id, analysis_id, track_id}` — never the name
(`test_25`), because a stored name would re-resolve to a different player the moment a
second track shared it.

## 6. How the AI Coach receives player context

```
question → extract references → resolve → RESOLVED? → intent → deterministic report → coach
                                        ↓ AMBIGUOUS
                                   selection cards → user confirms → re-run
```

The model receives `{"label": "Aarav", "track_id": "track_1"}` — the name it should use,
with the track that grounds it. `test_35` asserts `PRR.resolve_question` is called before
`AC.coach`; `test_36` asserts the ambiguous branch returns without reaching it; `test_37`
drives the real dashboard with two same-named players and asserts **no model answer is
rendered**, only selection buttons. `test_38` asserts the answer appears after an explicit
choice.

The resolver imports no model, no `ai_coach`, no `llm_service` (`test_33`) and contains no
randomness (`test_34`).

## 7. What happens when a reference cannot be resolved

| Status | When | What the reader sees |
|---|---|---|
| `AMBIGUOUS` | fits more than one player | selection cards, no answer |
| `NOT_FOUND` | names nobody in this video | "There is no Player 99 in this video." |
| `CROSS_VIDEO_REJECTED` | the data is stored but foreign | "…does not belong to this video." |
| `INVALID_REFERENCE` | not a player reference at all | stated, not guessed at |

A question naming somebody who is not in the footage yields **no reference for them**
(`test_30`) — names are matched against the labels that exist, never guessed from which
words look like names.

## 8. Limitations in the current appearance data

**The analysis currently loaded has no appearance records at all.** `identity_records`
returns an empty list for it, so priorities 3 and 4 cannot fire on this footage — every
track resolves by name or by default label. The appearance paths are exercised against
constructed records in the tests, exactly as the existing appearance suites do.

Where appearance data does exist (`upload_5fc664c081` has four records), every record
carries `identity_status: APPEARANCE_RESOLVED` — a colour was read, not a person
identified. That remains a descriptor and can never become a display name.

## One finding

`views/ai_coach.py` was **a second resolver**. It called `player_reference.resolve`
directly, which knows appearance but not names or default labels — so the older chat
screen would have answered "How did Aarav perform?" differently from the new one. It now
defers to the central resolver like everything else.

Two views call `PRR.resolve_question`, both of them question surfaces; no chart, card or
comparison does (`test_40`), and nothing bypasses it to the appearance services
(`test_39`).

## Tests

```
Existing                                              3473
New in src/tests/test_player_reference_resolution.py     55
Total                                                 3528
Failures                                                 1   (pre-existing, unrelated)
```

Two existing assertions were **repointed, not weakened**, because the code they named
moved: `test_coach_dashboard.test_46` now checks the resolver's `needs_selection` (which
covers name ambiguity as well as appearance — a superset of what it checked before), and
`test_coach_dashboard_unified.test_40` checks the label/track pairing where it is now
built. Both guarantees are unchanged.

The remaining failure is `test_interactive_dashboard.test_28` — the path-adopted analysis
with no content digest, unchanged and diagnosed in `BADMINTON_COURT_HEATMAP.md`.
