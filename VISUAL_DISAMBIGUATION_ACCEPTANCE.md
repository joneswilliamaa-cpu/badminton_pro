# Within-Video Visual Player Disambiguation — Acceptance

```
VISUAL DESCRIPTOR SERVICE:   IMPLEMENTED
COMPOSITE APPEARANCE SEARCH: IMPLEMENTED
COURT POSITION DESCRIPTORS:  IMPLEMENTED
VISUAL DISAMBIGUATION UI:    IMPLEMENTED
NATURAL LANGUAGE RESOLUTION: IMPLEMENTED
EXPLICIT USER SELECTION:     IMPLEMENTED
CROSS-VIDEO ISOLATION:       PASS

TESTS:
  existing 2911
  new         51
  total     2962
  failures     0

ANALYTICS MODIFIED: 0
EVIDENCE MODIFIED:  0
PIPELINE MODIFIED:  0

VALIDATION STATUS: NOT_VALIDATED
  No independent ground-truth evaluation has been run against any descriptor,
  court-position label, or resolution. Nothing here is claimed as validated.
```

---

## Implementation

New package `streamlit_app/services/visual_descriptor/`:
`court_position_descriptor`, `descriptor_service`, `composite_resolver`,
`selection_context`, `__init__`. Plus `streamlit_app/pages/14_Player_Disambiguation.py`
and `src/tests/test_visual_disambiguation.py`.

**No existing production file was modified.** Analytics, evidence, tracking and pipeline
modules are untouched.

## The problem, and whether it was actually solved

The real footage has **2 yellow-shirt tracks and 2 black-shirt tracks**, so shirt colour
alone identifies nobody. Court position turned out to separate both pairs:

| Track | Shirt | Shorts | Court | Descriptor | Level |
|---|---|---|---|---|---|
| 1 | YELLOW | AMBIGUOUS | Back | 🟡 Yellow Shirt · 📍 Back Court | **3** |
| 2 | BLACK | BLACK | Back | ⚫ Black Shirt · ⚫ Black Shorts · 📍 Back Court | **3** |
| 3 | YELLOW | BLACK | Front | 🟡 Yellow Shirt · ⚫ Black Shorts | **2** |
| 4 | BLACK | BLACK | Right, Front | ⚫ Black Shirt · ⚫ Black Shorts · 📍 Right Court · 📍 Front Court | **3** |

Every track ends with a unique descriptor and **none falls back to the track id** on this
data. Levels used: 2 and 3.

## Court position

Derived from **court metres, never image pixels** — a player on the left of the frame is
not a player on the left of the court. Geometry is imported from
`src.components.player_performance` rather than redeclared, so there is only one
definition of where the net is.

637 measured court points across 6 tracks. Rule, declared and printed with every
descriptor: **a side is named when ≥70% of positions fall on it, using ≥5 samples;
positions within 10% of the midline are centre.** This is a naming convention, not a
validated threshold, and the sample fractions travel with every label.

Statuses observed on real data: `LEFT`, `RIGHT`, `FRONT`, `BACK`, `CENTER`, `AMBIGUOUS`
(track 2 crosses the whole court front-to-back; track 3 crosses the midline),
`UNAVAILABLE` (fewer than 5 samples).

Wording is careful: *"Track 1's measured position was primarily back during the observed
tracking period"* — never *"stays at the back"*, which is a claim about how someone plays
over a period nobody measured.

## Resolution examples

| Question | Result |
|---|---|
| yellow shirt with black shorts | RESOLVED → 🟡 Yellow Shirt · ⚫ Black Shorts |
| black shirt player on the right | RESOLVED → Track 4 |
| player in yellow at the back | RESOLVED → Track 1 |
| yellow shirt player near the front | RESOLVED → Track 3 |
| player in yellow on the left | UNAVAILABLE — no yellow track is measured on the left |
| player in green on the left | UNAVAILABLE |

Filters are **applied, not scored**. No nearest-colour fallback, no HSV similarity — a
near match is exactly where the wrong player is most plausible, and a scored answer would
hide that behind a confident single result. Verified by AST inspection, not text search.

## Ambiguity handling

Zero matches → `UNAVAILABLE` with per-track elimination reasons.
Two or more → `AMBIGUOUS` with `requires_selection: true` and full candidate cards.

**Narrowing four candidates to two is progress, not an answer.** Nothing auto-selects:
the page shows every distinguishing attribute — including the ambiguous ones — and waits
for a person to press SELECT. A selection records `chosen_by: USER`.

## Selection context

Scoped to the video it was made in and checked on **every render**, so a video change
cannot leave a stale player silently in scope. Verified live: loading a different analysis
with a selection in session state produces *"The selected player was chosen in different
footage, so it no longer applies."*

Follow-ups use **only** an explicit selection — never a resolver guess. If the system
never resolved a single player, a follow-up has nothing legitimate to refer to.

## Defects discovered

1. **LEVEL 3 required shorts colour, so it was unreachable for real tracks.** Track 1's
   shorts are AMBIGUOUS, so it could never climb past level 2 and fell to the track id —
   discarding a measured court position that actually distinguished it. Level 3 now
   includes shorts when available and omits them when not; nothing is invented either way.
2. **Court positions were keyed `track_1` but looked up as `1`.** Every lookup silently
   returned nothing, so level 3 never fired at all. The ladder *looked* correct in code
   and never climbed. Found only by comparing the output against the data.
3. **A test scanned for "embedding" in a module whose docstring denies using embeddings**
   — the same disclaimer-scanning trap as earlier in this project. Rewritten to inspect
   the AST.

## Safety

No output can claim same-person, re-identification, biometric identity, face recognition,
persistent identity, "Player 1" or a real name — asserted by test over the full serialised
output. Every descriptor carries: *"A temporary reference to a tracked object within this
video. It is not a personal identity and does not persist across videos."*

## Remaining limitations

- **Nothing is VALIDATED.** No descriptor or court label has been checked against ground
  truth. The 70% dominance rule is a naming convention chosen for this display, not an
  evaluated threshold — a different convention would relabel some tracks.
- **Court position depends on homography quality.** It is inferred available when court
  coordinates exist; the pipeline emits no calibration status, and tracks with fewer than
  5 positioned samples are `UNAVAILABLE`.
- **Shoe colour is AMBIGUOUS on every real track**, so it never contributes to a
  descriptor despite being listed as a supported attribute.
- **Descriptors are only unique within one video.** "🟡 Yellow Shirt · 📍 Back Court"
  refers to a different tracked object in different footage, and means nothing outside
  the video it was computed in.
- **The analysis you currently have loaded has no appearance data at all**, so this page
  shows the unavailable state there. The work above was exercised on
  `upload_5fc664c081`, the one clip with both analytics and appearance records.
