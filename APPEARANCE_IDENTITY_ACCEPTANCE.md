# Identity → Track Mapping, Appearance Search & Jersey Search — Acceptance

```
IDENTITY -> TRACK MAPPING:      IMPLEMENTED
SHIRT COLOR SEARCH:             IMPLEMENTED
JERSEY NUMBER SEARCH:           IMPLEMENTED
PLAYER APPEARANCE UI:           IMPLEMENTED

CROSS-VIDEO ISOLATION:          PASS
BARE TRACK LOOKUP:              REFUSED
PERSONAL IDENTITY CLAIMS:       REFUSED

LLM REQUIRED:                   NO
DETERMINISTIC SEARCH:           ENABLED

TESTS:
  existing: 2796
  new:        63
  total:    2859
  failures:    0

Analytics values modified:    0
Evidence values modified:     0
Pipeline modules modified:    0
Production tracking modified: 0
Existing tests modified:      0
```

---

## Files created

`identity_mapping/` — `identity_scope`, `track_identity_models`, `identity_evidence`,
`identity_mapping_service`, `appearance_matcher`, `__init__`
`appearance_search/` — `color_resolver`, `search_models`, `appearance_query_parser`,
`appearance_search_service`, `__init__`
`jersey_search/` — `number_evidence`, `number_conflict`, `jersey_number_resolver`,
`jersey_search_service`, `__init__`
Plus `streamlit_app/pages/12_Player_Appearance.py` and
`src/tests/test_appearance_identity.py`.

**Modified:** `intent_resolver.py` only (two new intents, one widened pattern).

## Cross-video isolation, on real data

The four appearance records on disk come from the *Ashith & Amrutha* clip. Against the
currently loaded analysis:

```
mapped: 0    rejected: 4    reason: CROSS_VIDEO_RECORD_REJECTED
message: "Appearance information is not available for this video."
```

Against their own footage they map correctly — 4 tracks, shirt colours
YELLOW / BLACK / YELLOW / BLACK.

Rejected records are **reported, not dropped**: "no appearance data" and "data exists but
belongs to another video" need different responses from the user.

Matching is on **video scope only**. The track suffix is never used, because `...:2`
matches in every video ever processed — and that is the failure that attaches one match's
jersey number to another match's player with a real evidence id behind it.

## Refusals that are callable facts, not conventions

- `bare_lookup("track_2")` **raises**. Returning `None` would let a caller treat "no
  record" and "you asked an unanswerable question" as the same outcome.
- `merge_across_videos(...)` **raises**.
- `similarity(a, b)` across videos **raises**; within one video it returns a score
  carrying `means: SIMILARITY_NOT_IDENTITY`, `same_person: None`, and the prohibited-use
  list in the same dictionary — a caller reading `score` cannot avoid having been told.

## No personal identity, structurally

`display_name` derives from the track and nothing else. There is **no field anywhere in
this layer** for a person's name — asserted by test against `person`, `real_name`,
`full_name`, `player_name`, `surname`. Questions about real names or nationality remain
refused by the intent resolver.

## Jersey numbers: absence is the expected case

Rules are declared, not buried: **≥3 observations, ≥0.75 agreement, ≥0.5 confidence.**

| Input | Result |
|---|---|
| 3 × `18` | `MEASURED` 18 |
| 1 × `18` @ 0.99 confidence | `UNAVAILABLE` — *a single frame is never sufficient* |
| 5 × `18` @ 0.1 confidence | `UNAVAILABLE` — all discarded |
| `18, 16, 13, 11` | `CONFLICTED` — no value |
| 3 × `18` + 1 × `16` | `MEASURED` 18, disagreement recorded in the tally |
| none | `UNAVAILABLE`, never `0` |

On real data **all four tracks report no jersey number**, which is correct: badminton
players commonly wear none. Every absence carries *"An absent jersey number is not the
number 0."*

A value is also **re-checked at display time**, so a number that reached the record by a
weaker path is still refused.

## Search behaviour

| Question | Result |
|---|---|
| Who is wearing a black shirt? | `FOUND_MANY` — Track 2, Track 4, plus *"cannot determine which person you mean from shirt colour alone"* |
| Show the player in yellow | `FOUND_MANY` — Track 1, Track 3 |
| Find the player with the red shirt | `NO_MATCH` |
| Who is wearing a **dark** shirt? | `AMBIGUOUS_QUERY` |
| Which track is wearing blue shorts? | `NO_MATCH` |

**"Dark" is refused, not guessed.** BLACK, navy and dark grey are all "dark"; mapping the
word to one of them picks a winner the evidence never named. Tested that no vague word
has a declared synonym.

Two matches is an **answer**, not a failure. Choosing between them — by confidence, by
track order, by anything — would settle a question the evidence does not.

## Multi-step query stops at the first ambiguity

`number → track → colour`. When the number resolves to two tracks the chain stops at
`TRACK_RESOLUTION` and says so; continuing would present one track's clothing as the
answer to a question about two. Each refusal records `stopped_at`.

## A defect found while wiring intents

**"Find the player in yellow" was refused as UNSUPPORTED.** The appearance pattern
contained garment and colour *nouns* but no colour *names*, so a question naming only a
colour fell through every rule — telling the user the tool was broken when the search
answers it directly. Colour names are now appearance words.

## Determinism

10 identical runs of mapping, colour search and jersey search each produce **one distinct
output**. Mapping order is stable and sorted by scoped key. Representative-crop selection
is deterministic and follows a **declared rule** (earliest GOOD crop) — without one, the
temptation is to pick the most flattering frame, which silently misrepresents how the
track was observed.

## Limitations

- **The currently loaded analysis has no appearance data at all.** Everything above was
  exercised against the records that exist plus synthetic fixtures. The page correctly
  shows "not available for this video" rather than importing another match's data.
- **Shoe colour is AMBIGUOUS on every real track** and shorts colour on one; those are
  reported as ambiguous, never resolved to a best guess.
- **Nothing here is VALIDATED.** No appearance attribute has been checked against
  independent ground truth, and none is claimed to be.
- **The 432-dimensional descriptor is a colour histogram.** It supports exploration and
  candidate retrieval within one video. It is not re-identification and cannot become it
  by being used more confidently.
