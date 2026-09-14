# Central Player Reference Resolution — Acceptance

```
ONE CENTRAL RESOLVER:            IMPLEMENTED
SECOND RESOLVERS REMOVED:        3
ONE LABEL MAP:                   ctx["player_labels"], keyed by track_id
AUTOMATIC AMBIGUITY CHOICES:     0
CROSS-VIDEO IDENTITY LEAKAGE:    0
LLM INVOLVEMENT IN RESOLUTION:   NONE

ANALYTICS MODIFIED:              0
EVIDENCE MODIFIED:               0
EVIDENCE IDs MODIFIED:           0
TRACKING PIPELINE MODIFIED:      0
METRIC VALUES MODIFIED:          0

VALIDATION STATUS:               NOT_VALIDATED
```

---

## 1. What was actually wrong

The resolver already existed. It was not the only one. Three surfaces still worked out
who a person meant by themselves, and each knew a different subset of the ways a player
can be named:

| Surface | What it called | What it could not understand |
|---|---|---|
| 👤 Players — "Find a player" | `visual_descriptor.resolve` | a name, "Player 2" |
| `ui/player_selector.resolve_description` (🤖 Identity page) | `visual_descriptor.resolve` | a name, "Player 2" |
| 🤖 AI Coach page — the typed question | *nothing* | every reference in the question |

The third is the one worth stating plainly. On that page the answer came from **the
selector dropdown**, and the question text was never examined for a player at all. Type
"How did Aarav perform?" while the selector sat on Player 2 and you got a paragraph of
real measurements about Player 2, under the heading the reader had just typed Aarav into.
Every number correct, the name correct, only the join false.

All three now call `player_reference_resolver`. `test_39` scans `views/`, `pillars/`,
`components/`, `charts/` and `ui/` and fails on any direct `VD.resolve(` / `PR.resolve(` /
`APS.search(` in parsed code.

## 2. The one resolver

`streamlit_app/services/player_reference_resolver.py` — `test_38` asserts it is the only
module in the app defining `resolve_player_reference`.

```python
resolve(question, analysis, analysis_id=…, video_id=…, players=…,
        player_labels=…, appearance_records=…, frames=…, bundles=…)
→ {"status": "RESOLVED",
   "player_ids": ["<video>:track_1"],
   "references": [{"track_id": "track_1", "label": "Aarav",
                   "resolved_by": "USER_ENTERED_NAME", "reference": "Aarav"}],
   "needs_selection": False}
```

Five priorities, in this order, and the order **is** the resolution order:

| # | `resolved_by` | Example |
|---|---|---|
| 1 | `USER_ENTERED_NAME` | "How did **Aarav** perform?" |
| 2 | `DEFAULT_PLAYER_LABEL` | "Compare **Player 1** and **Player 2**" |
| 3 | `APPEARANCE_DESCRIPTOR` | "the **yellow** player" |
| 4 | `COMPOSITE_DESCRIPTOR` | "**yellow shirt with black shorts**" |
| 5 | `TRACK_ID` | "**track_5**" — accepted, never displayed |

## 3. A defect this pass found and fixed

**"Player 1" stopped existing the moment somebody typed a name onto track_1.**

Priority 2 matched the *visible* label, so naming track_1 "Aarav" deleted the only handle
"Player 1" had. Asking about Player 1 then returned `NOT_FOUND` — the system reporting no
such player about a player it had shown a second earlier, and whose ordinal it still
prints beside the name whenever two players share one ("Aarav · Player 1").

Priority 2 now matches the **default ordinal**, which is a position in this video's track
order and therefore unique by construction — so this lookup cannot itself create an
ambiguity. `test_07` covers it: `"How did Player 1 do?"` → `track_1`, label `"Aarav"`,
`resolved_by: DEFAULT_PLAYER_LABEL`.

## 4. Ambiguity is never resolved by the system

`AMBIGUOUS`, every match returned, none chosen, and a `reason` that explains the stop
without being usable to break the tie:

```
MULTIPLE_PLAYERS_MATCH_NAME · MULTIPLE_PLAYERS_MATCH_DEFAULT_LABEL
MULTIPLE_PLAYERS_MATCH_APPEARANCE
```

Four separate tests assert there is no shortcut in the code: no `hits[0]`/`matches[0]`
(`test_10` — the single-match branch is guarded by `len(hits) == 1`), no `sorted`/`min`/
`max` over candidates (`test_11`), no `best_`/`closest`/`score`/`similarity` (`test_12`),
and `player_ids == []` while a reference is ambiguous (`test_08`, `test_13`).

Those checks run over the module with **docstrings and comments stripped** — banned-token
scans over raw text keep catching the prose that explains why the token is banned.

## 5. The label map

`ctx["player_labels"]`, keyed by **track id**, built once per render by
`player_display_service.resolve_all`:

```python
{"track_1": {"label": "Aarav",    "source": "USER_ENTERED"},
 "track_3": {"label": "Player 3", "source": "DEFAULT"}}
```

Never keyed by name (`test_28`): two tracks named Aarav stay two entries with distinct
labels. Never used as an analytics key (`test_29`) — the heatmap, the charts and every
bundle lookup key on the track.

## 6. Name propagation — and a second gap found

The shared `ui/player_selector.label_map` was building its own labels from the appearance
ladder. Five pages select through it, so a name typed on the Players screen never arrived
there: the same track was **"Aarav" on one screen and "Yellow Shirt" on the comparison
screen in the same session**, with nothing to tell a reader they were the same person.

It now reads the central map. One change, and the name reaches 🎥 Video Analysis,
📊 Movement, 🗺️ Court, ⚖️ Comparison and 🤖 AI Coach.

| Surface | Test |
|---|---|
| Overview | `test_30` |
| Player cards | `test_31` |
| Compare | `test_32` |
| Charts / heatmap legend | `test_33` |
| Deterministic report sentences | `test_34` |
| AI Coach (dashboard) | `test_35` |
| AI Coach (page 07) | `test_52` |

`test_34` is the one worth reading: the engine writes `"Track 2 recorded 31.55 m …"` with
its own identifiers, the display layer swaps only the **name**, and the test asserts every
numeral-carrying-a-unit is byte-identical before and after. It deliberately does *not*
compare bare digits — the `1` in "Track 1" is a digit that is supposed to disappear.

## 7. Selection is validated on read, not cleared on write

A confirmed choice stores `{video_id, analysis_id, track_id}` — never the name, because a
stored name re-resolves to a different player the moment a second track shares it
(`test_26`).

`validate_selection()` runs on every render. The event that invalidates a selection
happens on a different screen, and a selection cleared only by the code that knows to
clear it survives every path nobody thought of. A stale one is **discarded, not
re-pointed** at whichever track now carries that id (`test_20`): `track_1` in another
video is a different person.

## 8. Advanced Details

One definition of a player's technical identity, `PRR.advanced_details`, rendered by the
one collapsed drawer:

```
Player Label: Aarav · Label Source: USER_ENTERED · Track ID: track_1
Analysis ID: upload_af9cbeec82 · Video ID: …
```

`test_47` asserts every track id anywhere on the Overview is an audit row and none has
leaked into a heading, card, caption or sentence. Note the honest limit: `AppTest` renders
collapsed expander contents, so the test cannot prove the drawer is shut — it proves
nothing outside it mentions a track.

## 9. Acceptance scenarios, run against the real analysis

`upload_af9cbeec82`, tracks `track_1, 2, 3, 5, 6, 9`:

```
S1  How did Aarav perform?      RESOLVED   track_1  Aarav      USER_ENTERED_NAME
S2  Compare Aarav and Veer.     RESOLVED   track_1  Aarav  +  track_2  Veer
S3  Show Aarav's heatmap.       RESOLVED   track_1  Aarav
S4  How did track_5 do?         RESOLVED   track_5  "Player 4"  TRACK_ID
S5a How did Player 99 do?       NOT_FOUND  no model call
S5  (two tracks named Aarav)    AMBIGUOUS  MULTIPLE_PLAYERS_MATCH_NAME
                                           Aarav · Player 1 | Aarav · Player 3
                                           blocked=True — no model call
```

S4 is the brief's own example and behaves exactly as specified: the technical reference is
accepted, the label stays `Player 4`, and nothing on screen says "track".

`"Show Aarav's heatmap."` additionally reports `intent: SHOW_REQUEST`, and the chat draws
the court for the resolved player using the **same** `CT.render` the heatmap section uses
(`test_54`, `test_55`). The intent never changes who was meant — `test_54` asserts the
references are identical with and without the verb — and it never picks a metric;
`report_service` still does that from the same question, as it always has.

## 10. The model is not consulted about who was meant

Resolution is deterministic and finishes before any model is reachable. `test_40` asserts
both coach surfaces call `PRR.resolve` inside their resolve/ask block and contain no
`re.search`, no `re.findall`, no `VD.resolve`. `test_44` asserts the resolver imports no
`llm_service`, `ai_coach`, `narration_service`, `transformers` or `torch`; `test_45`
asserts it contains no randomness.

`coach_service` never infers a player — it is *handed* them.

## 11. Limitations

- **The loaded analysis has no appearance records.** `identity_records` returns empty for
  `upload_af9cbeec82`, so priorities 3 and 4 cannot fire on this footage; every reference
  resolves by name, default label or track id. The appearance paths are exercised against
  constructed records, as the existing appearance suites do.
- Where appearance data does exist, every record carries `APPEARANCE_RESOLVED` — a colour
  was read, not a person identified. `player_display_service.APPEARANCE_RESOLVED_IS_NOT_VERIFIED`
  now states that as a named constant, and `test_37` asserts a record carrying both
  `APPEARANCE_RESOLVED` and a `player_name` still resolves to `Player 1` / `DEFAULT`.
- `VERIFIED_IDENTITY` remains **implemented and unreachable**: no component produces a
  verified identity-to-name mapping (`global_player_id` is null on every record). That is
  the honest state, not a reason to promote a weaker source into the slot.
- **Appearance records carry no analysis id.** Names and selections are keyed by video
  AND analysis AND track; appearance records are keyed by video only, because the identity
  pipeline writes no analysis id on them. Two analyses of one video therefore share them,
  and a re-run that renumbers tracks could join a colour to the wrong track. Closing it
  means changing the identity record schema, which §19 puts out of scope — so it is
  recorded as `PRR.APPEARANCE_SCOPE` and pinned by `test_53`, which will fail if the field
  ever appears.
- Nothing here is validated against human ground truth. `NOT_VALIDATED`.

## 12. One flake, and what it was hiding

`test_52` failed once and passed on re-run. The cause is worth stating rather than
retrying past: `assign_name` replaces `outputs/player_names.json` atomically and returns
**`saved: False`** when the replace loses to another process holding the file — a running
dashboard, or a parallel test. The tests were ignoring that field, so a lost write showed
up later as a missing name with nothing to say why.

Every name assignment in the new module now goes through a helper that asserts the write
happened. The name editor in the UI already checked it and shows *"The name could not be
written to disk, so it was not saved."* — so the product behaviour was right and only the
tests were credulous.

## 13. Tests

```
Existing                                            3456
New in src/tests/test_central_player_resolution.py    55
Total                                               3511 + 1
Failures                                               1   (pre-existing, unrelated)
```

Full suite: **3511 passed, 1 failed**, run with both dashboards stopped so nothing
competed for the names file. The failure is `test_interactive_dashboard.test_28` — a
path-adopted analysis has no content digest because `pipeline_service.adopt_local_path`
does not hash the file. Unchanged by this work and diagnosed in
`BADMINTON_COURT_HEATMAP.md`.

Eight existing assertions were **repointed, not weakened**. Every one named a spelling
that moved when a screen stopped resolving players for itself; every guarantee is intact
and none was deleted.

| Module · test | Was | Now |
|---|---|---|
| `player_reference_resolution.test_35` | `PRR.resolve_question(` before `AC.coach(` | `PRR.resolve(` before `AC.coach(` |
| `player_reference_resolution.test_40` | callers == ai_coach, coach_dashboard | **+ `players.py`** — the roster search is now a resolver caller, which is the fix |
| `player_reference_resolution.test_42` | one exact call string | `PRR.resolve(question, ctx["analysis"]` + `player_labels=…` |
| `player_reference_resolution.test_38` | `cd_confirmed: [track]` | `PRR.selection_record(…)` — the stored choice is a scoped record now |
| `player_reference_resolution.test_53` | raw-source ban | the same ban over **parsed** code |
| `coach_dashboard.test_49` | split on `PR.AMBIGUOUS` | split on `PRR.AMBIGUOUS` |
| `complete_dashboard.test_22`, `test_24` | split on `PR.AMBIGUOUS` | split on `PRR.AMBIGUOUS` |
| `player_display_names.test_58` | `"Player label source:"` | `"Player Label:"`, `"Label Source:"`, `"Track ID:"`, `"Analysis ID:"` |

Two of these are worth a sentence each.

**`test_53`** failed on a *comment* of mine that named `report_service` while explaining
that the resolver must not select a metric — the ban catching the prose that explains it.
This is the fifth raw-source ban in this repo to match prose, so the check now runs over
parsed code with docstrings and comments stripped. Same tokens, same rule, no false
failure.

**`player_display_names.test_58`** is the one place the brief overrode existing code:
§18 names the drawer's fields exactly, so `"Player label source"` became `"Label Source"`
and `"Player Label"` was added. The fields now come from `PRR.advanced_details` rather
than being assembled in the drawer.

## 14. Nothing else changed

`test_49` resolves a question against the live analysis and compares every bundle cell
before and after. `test_50` asserts the resolver imports no `player_performance_service`,
`analytics_service`, `evidence_service`, `pipeline_service`, `measurement_quality` or
`comparability`. Player naming is display and reference resolution only.
