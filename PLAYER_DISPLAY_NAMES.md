# Player Display Names — Acceptance

```
CENTRAL RESOLVER:              IMPLEMENTED (exactly one)
THREE-TIER PRIORITY:           IMPLEMENTED
CENTRAL LABEL MAP:             ctx["player_labels"]
NAME EDITING UI:               IMPLEMENTED (rename / remove)
CROSS-VIDEO ISOLATION:         PASS
CROSS-ANALYSIS ISOLATION:      PASS
DUPLICATE NAMES:               DISAMBIGUATED, NEVER MERGED
APPEARANCE AS A NAME:          REFUSED
TRACK IDs IN NORMAL UI:        NONE
TRACK IDs IN ADVANCED DETAILS: PRESENT (+ label source + analysis id)

NAMES INVENTED:                0
ANALYTICS MODIFIED:            0
EVIDENCE MODIFIED:             0
TRACKING PIPELINE MODIFIED:    0
IDENTITY MAPPING MODIFIED:     0

VALIDATION STATUS:             NOT_VALIDATED
```

---

## What changed in this pass

The first implementation of this feature (previous turn) had five priorities. This brief
specifies three, and two of its rules contradicted what I had built. Both were corrected:

| | Was | Now | Why |
|---|---|---|---|
| **Priority order** | verified identity outranked a typed name | **typed name outranks verified identity** | Somebody who watched the footage knows something no component here does; a later pipeline claim must not silently overwrite them |
| **Appearance descriptors** | could become the display name | **never a name** | §11 — a description that becomes a name quietly merges two systems that have to stay separate |
| **Analysis-embedded `player_name`** | fired as `EXPLICIT_NAME` | **ignored** | §2 gates Priority 2 on a verified status; an unverified name sitting in a file is a claim nobody checked |
| **Result key** | `display_name` | **`label`** | the key the brief names |
| **Sources** | `USER_ASSIGNED` / `SAFE_FALLBACK` | **`USER_ENTERED` / `DEFAULT`** | the vocabulary the brief names |

Appearance descriptions did not disappear — they still sit under the name on every card
("Yellow Shirt · Back Court"), which is where they say what they mean.

## The three tiers

| Priority | Source | Fires today? |
|---|---|---|
| 1 | `USER_ENTERED` — typed in the dashboard, scoped to this video and analysis | **Yes** |
| 2 | `VERIFIED_IDENTITY` — a verified, video-scoped identity record | **No, and cannot** |
| 3 | `DEFAULT` — `Player 1`, `Player 2`, … | Yes, and it is what every track gets by default |

**Priority 2 is implemented and unreachable.** No component of this pipeline produces a
verified identity-to-name mapping: `global_player_id` is null on every record,
`cross_shot_identity` is `UNAVAILABLE`, and the identity vocabulary has no `VERIFIED`
member. `test_05` asserts that against your real data, so the claim cannot quietly become
false.

The available shortcut was `APPEARANCE_RESOLVED` — there are records carrying it. It means
*a colour was read*, not that a person was identified. `test_04` asserts it is refused.

## Cross-video and cross-analysis isolation

A name is keyed on **video + analysis + track**. All three must match.

```
Video A, analysis A, track_1 → "Aarav"
Video B, analysis B, track_1 → "Player 1"     (different video)
Video A, analysis A', track_1 → "Player 1"    (same video, re-analysed)
```

`test_15`–`test_19` cover each route, including an identity record whose own `video_id`
differs, and the documented entry point refusing a scope that disagrees with the analysis
it was handed (`scope_refused: True`).

## One resolver, one map

```
tracking → track_id → player_display_service → ctx["player_labels"] → every view
```

`state.py` calls `resolve_all` once per render. `test_60` walks every view, pillar,
component and chart module and asserts none of them calls a resolver function — the sole
exception is the name **editor**, which writes names and never resolves them (`test_61`).

`ctx["player_labels"]` is `{track_id: {label, source, verified, video_scoped, track_id,
video_id, analysis_id, …}}`, keyed by track id. Never by the label: two players may share
a name and a name may change, while a track id may not (`test_53`).

## Where the names now appear

Player cards, the roster, the player detail heading, the selectors, the comparison bars
and sentences, the insight cards, the AI Coach payload, the chart legends — and, new in
this pass, **the per-player court view**. `court_points` labels each position with the
report service's own name; `pillar_layout.court_names` is the single place that join is
made, and `test_55`–`test_57` cover it.

## Advanced Details

Per §6, the drawer now shows all three:

> *Player 1*
> Track ID: `track_1` · Player label source: `DEFAULT` · Analysis ID: `upload_af9cbeec82`

Verified rendering (`test_58`), and the source shown is the resolver's own — assigning a
name flips it to `USER_ENTERED` (`test_59`).

## Nothing else changed

`report_service` still names players its own way ("Track 1") and the display layer
relabels on the way out (`test_49`) — that is what keeps renaming a player from being an
evidence change. Evidence keeps `player_id`, `track_id` and `evidence_id` exactly as
before (`test_46`); naming a player changes no measurement (`test_47`); removing a name
returns the default and leaves the track intact (`test_62`).

## Tests

```
Existing                                       3359
In src/tests/test_player_display_names.py        62   (50 revised + 12 new)
Total                                          3421
Failures                                          1   (pre-existing, unrelated)
```

Two of my own tests from the previous pass were corrected rather than weakened: one
asserted `Track ID:` in markdown when it is now a caption, and one in
`test_badminton_court.py` banned the substring `court_points` where a new *comment*
mentions it — now checked against what the module calls, not what its prose says.

The one remaining failure is `test_interactive_dashboard.test_28`, unchanged and
unrelated: a path-adopted analysis on disk has no content digest. It is diagnosed in
`BADMINTON_COURT_HEATMAP.md` and the fix belongs in `pipeline_service.adopt_local_path`.
