# Complete AI Badminton Analytics Dashboard — Acceptance

```
TEN-PAGE DASHBOARD:            IMPLEMENTED (+2 restored utility pages)
GLOBAL SIDEBAR / SHELL:        IMPLEMENTED
SHARED PLAYER SELECTOR:        IMPLEMENTED
VIDEO-SCOPED STATE:            IMPLEMENTED
PROGRESSIVE DISCLOSURE:        IMPLEMENTED
AUTO-SELECTION:                REFUSED
CAPABILITY REGRESSIONS:        25 FAILING TESTS, ALL CLOSED IN THE PAGE
TESTS DELETED:                 0
VALIDATORS WEAKENED:           0

ANALYTICS MODIFIED:            0
EVIDENCE MODIFIED:             0
TRACKING PIPELINE MODIFIED:    0
DETECTION PIPELINE MODIFIED:   0
MEASUREMENT CALCULATIONS:      0

VALIDATION STATUS:             NOT_VALIDATED
```

---

## The finding this report exists for

The dashboard was rebuilt as ten pages. Rebuilding a UI moves capabilities between
files, and moving them is fine — but **fifteen pages were archived and ten written, and
the new ten did not carry everything the fifteen did.** The suite caught 25 failures,
and every one of them was a real capability that had gone missing, not a stale
assertion:

| Lost in the restructure | Why it mattered | Restored to |
|---|---|---|
| Upload, validate, run | **There was no way to analyse a new video.** Every page read as empty and the only route back was the CLI. | `02_🎥_Video_Analysis.py` |
| System Status | Runtime and evidence shown as two independent columns | `11_⚙️_System_Status.py` |
| Validation blockers | The reasons nothing is validated, on a page of their own | `12_🧪_Validation.py` |
| Rally Analysis, Shot Analysis | Candidate counts stated as proposals, never as events | `09_📈_Match_Insights.py` |
| Player Movement Summary, Court Activity, Match Insights, Data Quality & Limitations | The match report's own sections | `09_📈_Match_Insights.py` |
| Player Overview, Performance Metrics, Court Activity, Player Comparison, Key Insights, Data Quality & Limitations | The player report's own sections | `04_📊_Movement_Analysis.py` |
| Player Card / Analytics / Visuals / Limitations; the shared-colour note | Per-track detail, and the explanation of a dropped label | `03_👥_Players.py` |
| Appearance cards, appearance search, jersey search, player detail, minimal unique descriptors | Appearance without the identity claim | `08_👤_Player_Identity.py` |
| Narration answer/validation trail, Developer Mode | The audit trail behind a generated sentence | `07_🤖_AI_Coach.py` |
| Frame inspector, detection timelines | Per-frame inspection of what each component proposed | `02_🎥_Video_Analysis.py` |

**No pre-existing test was deleted and no pre-existing assertion was changed.** The only
edit made to an existing test file was mechanical: 42 references to a renamed page file
were repointed to its new filename. The 25 assertions that still failed afterwards were
the ones whose subject had gone missing, and every one was closed by restoring the
capability to a page — not by softening the check.

`src/tests/test_complete_dashboard.py` now holds the capability map explicitly
(`test_05`), so the next restructure fails by name instead of quietly passing.

## The defect found while writing the tests

`dashboard_state.cache_key()` computed a `video_scope` and reported it beside the key
without folding it in. `cache_service.video_digest()` returns
`"UNKNOWN:video_digest"` whenever the stored path carries no content hash — a local path
adopted in place, for instance — so **two such videos shared one cache entry, and the
second was served the first one's numbers with nothing on screen to say so.** The scope
is now mixed into the key, and every page reads its key from
`dashboard_state.cache_key` rather than `cache_service.cache_key` directly.

## The pages

| Page | Lines | Carries |
|---|---:|---|
| `01_🏠_Dashboard.py` | 143 | Status bar, match overview, player cards, quick actions |
| `02_🎥_Video_Analysis.py` | 319 | Upload → validation → run → status → video → tracks → detection timelines |
| `03_👥_Players.py` | 237 | Filterable track list, then one track in full |
| `04_📊_Movement_Analysis.py` | 188 | The player report: overview → metrics → court → timeline → comparison → insights → limitations → evidence |
| `05_🗺️_Court_Analysis.py` | 107 | Heatmap / per-player scatter, measured court position, coverage |
| `06_⚖️_Player_Comparison.py` | 129 | Deterministic two-player comparison with comparability |
| `07_🤖_AI_Coach.py` | 450 | Insight-first coach, then Ask & verify with the full validation trail |
| `08_👤_Player_Identity.py` | 257 | Appearance cards, descriptors, appearance and jersey search, player detail |
| `09_📈_Match_Insights.py` | 204 | The match report, including rally and shot as proposals |
| `10_🔬_Advanced_Evidence.py` | 138 | Every cell, every id, unrounded — the only page that shows them |
| `11_⚙️_System_Status.py` | 156 | Components, model, configuration, verification, production safety |
| `12_🧪_Validation.py` | 168 | Reviewers, ground truth, frozen evaluation, the blockers |

Supporting modules: `ui/dashboard_shell.py` (203), `ui/player_selector.py` (153),
`services/dashboard_state.py` (175).

The fifteen previous pages are archived under `streamlit_app/_retired_pages/`, not
deleted — they are the record of what the dashboard used to do, and a lost capability is
unprovable without them.

## The guarantees, and how each is held

**Never auto-select.** `player_selector.resolve_description()` returns
`{"selected": None, "requires_selection": True}` for an ambiguous description and renders
one card per candidate. There is no first-match, longest-track or highest-confidence
shortcut anywhere in the module (`test_23` asserts the absence by name). Choosing would
attach one player's measurements to a description that fits another, and every number on
screen would still be real.

**State belongs to one video.** `dashboard_state.init()` runs inside `SHELL.setup()`
before any page body, and clears **every** scoped key together on a video change — a
partial reset leaves a comparison whose second player belongs to the previous match,
which is worse than no state because it looks deliberate. Preferences (advanced mode,
developer mode) are unscoped and survive. A read against a stale scope returns the
default, not the stale value.

**Progressive disclosure.** Evidence identifiers appear on `10_🔬_Advanced_Evidence.py`
and inside collapsed `🔎 Advanced Evidence` sections, nowhere else; both sidebar toggles
default off. Hiding the machinery did not soften it: every validator still runs on every
turn, and a response that fails any gate is still discarded whole.

**Measurement status travels with the number.** `SHELL.metric_card()` renders the badge
with the value and has no path that renders one without the other. Quality is reported as
`POLICY_NOT_LOCKED`, never as LOW/MEDIUM/HIGH: no threshold has been approved by a named
human authority, so no classification exists to report.

**Nothing claims validation.** `test_29` scans every page for the word and requires it to
appear only as `NOT_VALIDATED`, as a status badge, or as a count of validated cells —
which is zero.

## Tests

```
Existing                                     3137
New in src/tests/test_complete_dashboard.py    45
Total                                        3182
Failures                                        0

Repointed path references                      42
Tests deleted                                   0
Assertions weakened                             0
```

Run with `.venv313`. `.venv-bench` has no `streamlit`, so every `AppTest` test there
fails with `ModuleNotFoundError` and reads as a code defect — that is an artefact of the
interpreter, not a result.

Three of the 45 are worth naming:

- `test_05` — the capability map. A section that disappears from the dashboard fails here
  by name.
- `test_13` — renders every page once per radio option. Both duplicate-chart-key bugs in
  this project hid behind an option nobody clicked; the default view alone passed.
- `test_20` — the cache key must differ for two videos whose content digest is unknown.
  This is the test that found the defect above.

## What this dashboard does NOT establish

- **No measurement in it has been validated.** Zero components have been compared against
  human ground truth, and the reason is on `12_🧪_Validation.py` rather than buried.
- **A track id is not a person.** Appearance identifies a track inside one video. It does
  not identify a person and does not persist across videos.
- **A jersey number is not a verified identity**, and an unavailable one is not zero.
- **Rally and shot counts are proposals from experimental components**, never counts of
  events that happened.
- **No page ranks players.** "Highest measured movement distance" names a measurement;
  "best player" names a person, and this pipeline has no validated criterion for one.
