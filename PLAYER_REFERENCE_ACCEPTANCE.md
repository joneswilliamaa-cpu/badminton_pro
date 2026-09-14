# Natural Player Reference & Appearance-Based Analytics — Acceptance

```
IMPLEMENTATION STATUS

NATURAL PLAYER RESOLUTION:   IMPLEMENTED
APPEARANCE -> TRACK MAPPING: IMPLEMENTED
PERFORMANCE REPORTS:         IMPLEMENTED
PLAYER COMPARISON:           IMPLEMENTED
IDENTITY-AWARE CHARTS:       IMPLEMENTED
STREAMLIT SELECTOR:          IMPLEMENTED
CROSS-VIDEO ISOLATION:       PASS

TESTS:
  existing 2859
  new        52
  total    2911
  failures    0

ANALYTICS VALUES MODIFIED:  0
EVIDENCE VALUES MODIFIED:   0
PIPELINE MODULES MODIFIED:  0

VALIDATION STATUS: NOT_VALIDATED
  No independent ground-truth evaluation has been run against any appearance
  attribute, label, or resolution. Nothing here is claimed as validated or
  production-ready.
```

---

## Implementation

New package `streamlit_app/services/player_reference/`:
`reference_models`, `appearance_label`, `reference_resolver`, `appearance_report`,
`__init__`. Plus `streamlit_app/pages/13_Player_Selector.py` and
`src/tests/test_player_reference.py`.

**Modified:** `narration_service.py` only — one additive route and one ordering fix. No
analytics, evidence, tracking or pipeline module was touched.

## Routing changes

`_appearance_route` runs **before** the ordinary entity resolver and returns `None` when
a question contains no appearance reference, so existing behaviour is untouched. Verified
end to end:

| Question | State | `model_used` |
|---|---|---|
| How did the player in yellow perform? | OK | **False** |
| What is the performance of the player wearing black? | OK | **False** |
| Show movement for the yellow shirt player. | OK | **False** |
| Compare the player in yellow and the player in black. | OK | **False** |
| How did the player in green perform? | UNAVAILABLE | **False** |
| Show me Track 5. | SHOW_PLAYER | unchanged |

## Natural language examples (real analysis, colours made unique)

**Performance:**
> Here is the measured information available for **Player in Yellow Shirt**:
> • Tracking Duration: 7.90 s • Movement Distance: 19.56 m • Average Speed: 2.48 m/s
> • Court Coverage: 8.33% • Visibility: 100.00%
> These measurements describe what was detected and measured in this video. They do not
> determine player skill or overall playing ability.

**Comparison:**
> Player in Yellow Shirt recorded 19.56 m of measured movement distance, compared with
> 19.14 m for Player in Black Shirt. That is 0.43 m more measured movement distance in
> this video. … Both tracks recorded the same measured court coverage of 8.33%.

`verdict: NOT_PRODUCED` throughout. Only the *labels* change — the existing deterministic
comparison engine produces every sentence.

## Ambiguity handling

Six reference shapes recognised: *player in yellow*, *yellow player*, *player wearing
yellow*, *yellow shirt player*, *the one in yellow*, *wearing a yellow shirt* — plus
jersey numbers and track ids.

| Situation | Status |
|---|---|
| One track matches | `RESOLVED` |
| Two tracks match | `AMBIGUOUS` — both named, neither chosen |
| No track matches | `UNAVAILABLE` |
| No appearance data at all | `APPEARANCE_NOT_AVAILABLE` |
| Data exists, other video | `CROSS_VIDEO_RECORD_REJECTED` |
| Vague colour ("dark") | `UNAVAILABLE` with the reason |

**The resolver never chooses between candidates.** Picking one would put a real player's
measurements under a description that fits someone else — and nothing on screen would
look wrong, because the numbers and the label are both real. Only the join is false.

## Labels

A colour becomes a label **only when it is unique in that video**. Otherwise the track id
is used, because a label that reads as a unique reference and is not one is worse than no
label. AMBIGUOUS and UNAVAILABLE both fall back to the track id — never to "Player in
Unknown Shirt", which would invent a description.

Chart relabelling returns a **copy**: values, units, statuses, evidence ids, exclusions
and ordering are carried through untouched, asserted by test. A relabelling that also
reordered would be an analytics change wearing a display change's clothes.

## Cross-video isolation

The four appearance records belong to the *Ashith & Amrutha* clip. Against a different
analysis: `CROSS_VIDEO_RECORD_REJECTED`, 4 records rejected, `appearance_available:
False`, and `chart_label("track_1")` falls back to `"Track 1"`. No label, no report and
no comparison can use them.

## Follow-ups

"their" inherits **only** when all three hold: the previous turn resolved to exactly one
player, the previous player belongs to this video, and the previous resolution succeeded.
Otherwise `AMBIGUOUS_REFERENCE` or `CROSS_VIDEO_RECORD_REJECTED`. Verified for all four
cases. Silently inheriting would answer about a player nobody chose — and because the
previous turn was correct, nothing would look wrong.

## Defects discovered

1. **"Show movement for the yellow shirt player" returned `PLAYER_NOT_FOUND`.** The
   show-request branch runs before intent resolution and sent it to the entity resolver,
   which reads a colour as an unnamed player. It now defers to the appearance route when
   the question carries an appearance reference.
2. **`answer()` receives bundles, not the analysis**, so there was no video scope to
   check appearance records against — and an unchecked record is exactly the cross-video
   contamination the identity layer exists to prevent. `analysis_of()` reconstructs the
   scope from the scoped player ids.

## The honest state of the real data

On the clip that actually has appearance records: **2 tracks in yellow, 2 in black.** So
every colour reference is genuinely `AMBIGUOUS`, and every label falls back to the track
id. Tracks 5 and 6 have no appearance record at all. Test 44 pins this as the real
outcome rather than a contrived fixture; the RESOLVED paths are exercised against the
same analysis with colours made unique, clearly marked as such.

The analysis you currently have loaded has **no appearance data whatsoever** — every
record on disk belongs to different footage, and is rejected.

## Remaining limitations

- **Nothing is VALIDATED.** No appearance attribute, label or resolution has been checked
  against independent ground truth.
- **Shoe colour is AMBIGUOUS on every real track**, and shorts colour on one. Reported as
  ambiguous, never resolved to a best guess.
- **No real track has a jersey number**, so the jersey-reference path is exercised only
  against synthetic records. That is correct for badminton, not a gap in the code.
- **Labels use shirt colour only.** Shorts and shoe colour are searchable but are not
  used to build display labels; with shoe colour ambiguous everywhere, a shoe-based label
  would almost always fall back anyway.
- **A colour unique in this video is not a unique person.** The label is scoped to one
  video and means nothing outside it.
