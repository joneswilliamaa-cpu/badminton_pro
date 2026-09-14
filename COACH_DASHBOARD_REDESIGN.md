# Badminton AI Coach Dashboard — Redesign Acceptance

```
DASHBOARD REDESIGN:            IMPLEMENTED
SIX-SECTION NAVIGATION:        IMPLEMENTED
MOBILE BOTTOM NAVIGATION:      IMPLEMENTED
INTERACTIVE PLOTLY CHARTS:     IMPLEMENTED
COURT HEATMAP:                 IMPLEMENTED
AI COACH CHAT:                 IMPLEMENTED
QWEN2.5-1.5B-INSTRUCT ONLY:    VERIFIED
FALLBACK MODEL:                REFUSED
DETERMINISTIC FALLBACK:        IMPLEMENTED
VERIFICATION ERROR TO USER:    UNREACHABLE
MISSING → ZERO:                UNREACHABLE
AUTO-SELECTION:                REFUSED

ANALYTICS MODIFIED:            0
EVIDENCE MODIFIED:             0
TRACKING MODIFIED:             0
DETERMINISTIC REPORT MODIFIED: 0
QWEN CONFIGURATION MODIFIED:   0

VALIDATION STATUS:             NOT_VALIDATED
```

---

## What was built

A new presentation layer at `streamlit_app/dashboard/`, launched by
`python run_coach_dashboard.py` → **http://127.0.0.1:8502**.

```
streamlit_app/dashboard/
├── app.py                shell + router (the only set_page_config)
├── state.py              the single data loader; video scoping; readable filenames
├── components/           navigation · metric_card · player_card · insight_card
│                         comparison_card · quality_badge · empty_state
├── views/                overview · performance · players · comparison
│                         analytics · ai_coach
├── charts/               movement_chart · speed_chart · comparison_chart
│                         court_heatmap
└── styles/               dashboard.css · cards.css · responsive.css
```

It consumes the existing services and adds nothing to them: `player_performance_service`,
`report_service`, `ai_coach`, `comparability`, `measurement_quality`, `display_service`,
`identity_mapping`, `player_reference`, `visual_descriptor`, `appearance_search`,
`cache_service`, `dashboard_state`, `interactive_charts`.

**The technical dashboard is untouched.** `run_dashboard.py` still serves the twelve-page
audit surface on port 8501, with all its tests passing unchanged. The redesign is a second
front door onto the same analyses, not a replacement — evidence identifiers, validator
output, prompts and provenance live there, in full, and are deliberately absent here.

## Two deviations from the brief, and why

**`views/` rather than `pages/`.** A folder named `pages/` beside the entry script is
auto-discovered by Streamlit and rendered as a second navigation — the exact navigation
this dashboard hides in order to provide the sidebar/bottom-bar switching the brief asks
for. The recommended name would have produced two disagreeing navigations. `test_05`
records the reason.

**"Measurements Available" rather than "Tracking Coverage".** The card counts evidence
cells that carry a value (58 / 78 on the sample run). A card labelled *Tracking Coverage*
showing 74% would read as "the tracker followed the players for 74% of the match", which
is a different claim and one nothing measured. The count is real; the flattering label
was not available honestly, so it was not used.

## Three defects found and fixed during the build

**1. The mobile bottom bar discarded the analysis on every tap.** It was implemented the
obvious way — a row of `<a href="?section=…">` links. A Streamlit page load starts a *new
session*, so tapping any tab on a phone dropped the loaded analysis and returned the
reader to an empty Overview. It is now a keyed container of buttons, which rerun the same
session. `test_10` and `test_10b` pin both halves: no `href` in the code, and the analysis
survives a tap.

**2. On a phone there was no way to open an existing analysis at all.** The "load a
previous run" control lived only in the sidebar, which the responsive stylesheet hides
below 861px — and the empty state told the reader to use it. The control is now in the
page body as well, and the empty state no longer points at something invisible.

**3. An unknown section crashed the app.** `navigation.current()` validated the incoming
query parameter but not a value already in session state, so a stale or hand-edited
section reached the view table and raised `KeyError` on a screen with no way out. Both
are validated now (`test_12`).

Also corrected during the build: the stored video filename is a SHA-256, which wrapped
over four lines in the headline card and told the reader nothing. It is elided in the
middle with the full name in the tooltip.

## How each acceptance criterion is held

**Raw technical evidence hidden by default.** `test_20` renders all six sections against
a real analysis and asserts that no `evidence_id`, digest, prompt count, validator status
or refusal string appears in any rendered markdown or caption. `test_21` asserts no view
or component *reads* an evidence id out of a cell, and `test_22` that no module calls
`st.json` at all.

**Missing data never becomes zero.** Four separate assertions, because this is the failure
that changes a true measurement into a false statement:
- a card for a MISSING / UNAVAILABLE / NOT_MEASURED / DATA_UNAVAILABLE cell renders
  "Not available" and no numeral (`test_26`);
- a comparison row with one side absent draws **no bar at all** — not a zero-width one,
  which is visually identical to a measurement of zero (`test_28`);
- a chart excludes an unmeasured player and names them beneath it (`test_29`);
- and a *measured* zero is still shown, so the rule cannot start hiding true zeros
  (`test_27`).

**Gaps stay gaps.** The timeline charts split each track into runs of consecutive observed
frames and draw each run as its own trace. The break rule needs no threshold: a jump in
`frame_index` *is* a frame the tracker did not see. A speed sample whose timestamp has no
matching position breaks the line rather than joining it — a false gap understates
continuity, a false join invents motion (`test_31`, `test_32`, `test_34`).

**Abnormal speeds are shown, not filtered.** `movement_timeline` names the speed above
which samples are tracking or homography artefacts. Those samples stay plotted and the
note is raised beside the chart. Removing them would delete the evidence that the
measurement is unreliable and leave a cleaner chart that says less (`test_35`).

**Status is never upgraded.** The reader-facing badge groups nineteen internal statuses
into five tiers, and `test_37` asserts the direction: no status outside
`evidence_service.VALUE_BEARING` may display as MEASURED or VALIDATED. VALIDATED is never
collapsed into MEASURED (`test_39`), an unrecognised status falls back to the weakest
claim (`test_38`), and the exact status always travels in the tooltip (`test_40`).

**The AI Coach.** The view calls `ai_coach.coach()` and renders `response["sentences"]` on
every path. It contains no reference to `validation`, `rejected_text`, `safe_to_display`
or `guard_hits` — `test_24` asserts their absence — so there is no branch that *could*
print "the AI response could not be verified". When the rewrite is refused or the model is
absent, the service returns the deterministic sentences and the card cannot tell the
difference. Only Qwen2.5-1.5B-Instruct is named anywhere in the new code (`test_42`), and
no prompt is built outside the service (`test_43`).

**Appearance ambiguity requires a person.** A description matching two tracks shows both
cards and opens neither detail screen; the ambiguity block contains no `[0]` index
(`test_49`). The comparison screen starts with both selectors on "Choose a player…"
(`test_47`), and `state.selected_track` returns None rather than the first bundle
(`test_50`).

**Cross-video isolation.** The dashboard's four selections are registered in
`dashboard_state.SCOPED_KEYS`, so a video change clears them with everything else
(`test_51`), a stale selection reads as nothing selected (`test_52`), scoping runs before
any view (`test_53`), and the loader uses the video-scoped cache key (`test_54`).

**Analytics unchanged.** No dashboard module imports a pipeline component, torch or a
detector (`test_55`). No view or component performs arithmetic on a measured value
(`test_56`) — the one exception is bar *length*, confined to `comparison_card` and
documented in its own docstring (`test_57`). `test_60` asserts the bundles the dashboard
renders are `player_performance_service.all_bundles` output, unmodified.

**Comparison is measurement-based.** Every sentence is `report_service.comparison`'s own,
with only the player NAME relabelled to the visual descriptor — the relabel function
contains no `round(` or `float(` (`test_63`). `test_62` scans the rendered screen for
"performed better", "is better", "better player", "outplayed", "more skilled",
"stronger player" and "winner".

**Responsive.** The sidebar and the bottom bar swap by media query at 861px
(`test_64`); the bar is fixed, clears the iOS home indicator (`test_65`), and stays a
horizontal row where Streamlit would otherwise collapse its columns into a vertical stack.
Streamlit's own page list is hidden (`test_66`) and the palette is defined once as tokens
(`test_67`).

## Verified in a browser, not only in the harness

Rendered at 1440×1000 and at 390×844 (iPhone-class) against the stored run
`upload_acde4ff912` (6 tracks):

- Overview — four headline cards, the deterministic coach insight, six player cards.
- Players — Tracks 6 and 9 have no movement measurement and show **"Not available"** with
  a "⚪ Not available · 0/4" chip, beside tracks showing 29.08 m / 31.55 m / 54.54 m.
- Compare — with one side chosen: *"A comparison needs two different players. Choose a
  second player above. The system does not pick one for you."*
- Analytics on mobile — legend-toggleable movement chart, *"Excluded rather than plotted
  at zero: Track 9 (DATA_UNAVAILABLE)"*, *"1260 gap frame(s) are left empty rather than
  interpolated"*, and the bottom bar with Analytics highlighted.

## Tests

```
Existing                                   3182
New in src/tests/test_coach_dashboard.py     76
Total                                      3258
Failures                                      0
```

Run with `.venv313`. Every pre-existing test passes unmodified; the only change to a
shipped module outside `streamlit_app/dashboard/` is four key names added to
`dashboard_state.SCOPED_KEYS`, so the new dashboard's selections are cleared by the same
video-change rule as every other selection.

## What this redesign does NOT change

- **No measurement is validated.** Zero components have been compared against human
  ground truth. The dashboard says so on every screen's limitations block and in the
  sidebar.
- **A track is not a person.** The Players screen carries the appearance-is-not-identity
  caption, and a colour is used as a label only where `player_reference` already
  established it is unique in that video.
- **A speed of 140 m/s is displayed as measured**, because it was measured. The
  unreliability note is shown beside it rather than the sample being quietly dropped.
- **Nothing here ranks players.** "Highest measured movement distance" names a
  measurement; "better player" names a person, and this pipeline has no validated
  criterion for one.
