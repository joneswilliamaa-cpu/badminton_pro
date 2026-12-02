# Dashboard HTML injection (O10): remediation

For engineers and the project owner. Date: 2026-11-13. Task BADMINTON-PRODUCTION-HARDENING-002,
phases A1 and A2.

## 1. Outcome

| Question | Answer |
| --- | --- |
| Were all reported files reviewed? | Yes: 56 files render HTML (the 54 reported plus `identity_gt_app/app.py` and one annotation app). Each was read; section 4 lists every one |
| How many HTML-rendering calls? | 286 calls, 355 interpolated values |
| How many values are now unencoded in a file this round could edit? | **0** |
| How many remain unencoded? | **3 exploitable values in 2 files** that hold the owner's uncommitted changes, and were therefore not edited. Patches are ready (section 5) |
| Status | **PARTIAL** until those two patches are applied |

A new defect of the same kind was found and fixed on the way: the coach pillar echoed the
question being typed, unencoded (`coach_dashboard.py`, the live question; D3 last round had
fixed only the chat history).

## 2. What the problem was

The dashboards build HTML strings and pass them to `st.markdown(unsafe_allow_html=True)`.
Streamlit does not sanitise that path. A value that reaches such a string unencoded is
rendered as markup in the browser of whoever opens the page. The values that are not written
in this repository's source are:

| Value | Where it comes from | Reaches |
| --- | --- | --- |
| Player display name | typed by a user, stored with the analysis | player cards, headings, comparison header, journey, training, shots |
| Uploaded video's file name | the uploader | the sidebar |
| Coach question and answer sentences | typed by a user; produced by a model | the coach chat |
| Stored analysis fields (status words, colours, metric labels, notes) | the stored analysis file | cards, badges, tables |

Stored values are shown to later viewers, so this is stored injection, and with several users
it crosses from one user to another.

## 3. What was done

**One encoder, one function per context** (`streamlit_app/services/output_safety.py`):

| Function | Context | Behaviour |
| --- | --- | --- |
| `text(v)` | between tags | `&`, `<`, `>` encoded; control characters removed |
| `attr(v)` | inside a quoted attribute | also both quote characters and the backtick |
| `css(v)` | a class name | anything outside letters, digits, `_`, `-`, space is dropped |
| `url(v)` | `href` / `src` | empty unless relative or `http`/`https`; `javascript:`, `data:`, `vbscript:`, `file:`, `//host` refused, including with embedded tabs or newlines |
| `md(v)` | ordinary Markdown | link, image, emphasis and tag characters escaped |
| `fragment(v)` | a cell that may hold this repository's own small markup | re-emits an allow-list of tags (`b`, `i`, `span`, `br`, ...) with only `class`, a restricted `style` and `title`; everything else becomes text |

**Applied where a value is written out**, never where it is stored: a stored name stays what
was typed, and a value already in storage is not trusted either.

- The shared builders now encode their own arguments: metric card, player card, quality badge,
  comparison card, insight card, empty state, capability panel, pillar layout, and in the
  older dashboard the status badge, KPI tile, player view, report view and chips.
- The older dashboard's tables and banner take cells that are sometimes a badge and sometimes
  a stored value. They now pass every cell through `fragment`, so a badge survives and
  anything else is text. HTML was not switched off wholesale.
- Direct interpolations in views were encoded one by one (headings with a player name, the
  coach's live question, zone names, section titles).

**No search-and-replace.** Each call was classified by what it interpolates and into which
context (element content, attribute, class name). Static markup written in source was left
alone.

## 4. Per-file review

Columns: values encoded at the sink (SAFE), values that are the output of an encoding builder
(BUILDER), calls with no interpolation (STATIC), values individually reviewed with a recorded
reason (REVIEWED), values left for the owner (OWNER). "Edited" says whether this round changed
the file. The machine-readable version, with every expression and reason, is
`evaluation/results/html_sink_audit.json`; the reasons are in
`evaluation/security/html_sink_review.json`.

| File | Edited | SAFE | BUILDER | STATIC | REVIEWED | OWNER |
| --- | --- | --- | --- | --- | --- | --- |
| `identity_gt_app/app.py` | yes | | | | 1 | |
| `streamlit_app/app.py` | no | | 6 | | | |
| `dashboard/charts/comparison_chart.py` | no | | 1 | | | |
| `dashboard/components/capability_panel.py` | yes | 4 | 1 | | | |
| `dashboard/components/comparison_card.py` | yes | 12 | 2 | 2 | | |
| `dashboard/components/empty_state.py` | yes | 3 | | | | |
| `dashboard/components/insight_card.py` | yes | | 1 | 4 | | |
| `dashboard/components/metric_card.py` | yes | | 2 | | 1 | |
| `dashboard/components/navigation.py` | **no (owner's changes)** | | | 2 | | 8 |
| `dashboard/components/player_card.py` | yes | | 1 | | | |
| `dashboard/components/quality_badge.py` | yes | 1 | 1 | | | |
| `dashboard/pillars/coach_dashboard.py` | yes | 7 | 5 | 20 | 3 | |
| `dashboard/pillars/coach_insights.py` | yes | 4 | | | 1 | |
| `dashboard/pillars/match_analytics.py` | yes | | | | 2 | |
| `dashboard/pillars/pillar_layout.py` | yes | 6 | 1 | | | |
| `dashboard/pillars/player_analytics.py` | yes | 3 | 1 | | | |
| `dashboard/styles/__init__.py` | no | | | | 1 | |
| `dashboard/views/ai_coach.py` | yes | 2 | | 3 | 1 | |
| `dashboard/views/ai_lab.py` | yes | 2 | | 3 | 1 | |
| `dashboard/views/comparison.py` | yes | 1 | 1 | | | |
| `dashboard/views/contact_stroke.py` | yes (rally change only) | | 6 | 11 | | |
| `dashboard/views/film_room.py` | yes (rally change only) | | | 1 | | |
| `dashboard/views/journey.py` | yes | 4 | 1 | 1 | | |
| `dashboard/views/overview.py` | **no (owner's changes)** | | 2 | 3 | | |
| `dashboard/views/patterns.py` | no | | | 2 | | |
| `dashboard/views/performance.py` | yes | 1 | 4 | 6 | | |
| `dashboard/views/players.py` | **no (owner's changes)** | | | | | 2 |
| `dashboard/views/points.py` | yes (rally change only) | | 4 | 3 | | |
| `dashboard/views/rallies.py` | yes (rally change only) | | 4 | 4 | | |
| `dashboard/views/reports.py` | yes (rally change only) | | 1 | 4 | | |
| `dashboard/views/shots.py` | yes | 2 | 2 | 22 | | |
| `dashboard/views/story.py` | yes | 2 | | 1 | | |
| `dashboard/views/strokes.py` | no | | 1 | 7 | | |
| `dashboard/views/training.py` | yes | 2 | | 2 | | |
| `dashboard/views/trajectory_evidence.py` | no | | | 5 | | |
| `manual_stroke_annotation_app.py` | no | | | 1 | | |
| `pages/03 Players` | yes | 1 | 1 | | | |
| `pages/04 Movement Analysis` | yes | 1 | 1 | | | |
| `pages/06 Player Comparison` | no | | | 1 | | |
| `pages/07 AI Coach` | yes | 2 | 4 | | | |
| `pages/08 Player Identity` | yes | 3 | 2 | | | |
| `pages/09 Match Insights` | no | | | 1 | | |
| `pages/10 Advanced Evidence` | no | | | | 1 | |
| `pages/11 System Status` | no | | 6 | | | |
| `pages/12 Validation` | no | | 7 | | | |
| `ui/components.py` | yes | 8 | 3 | | 4 | |
| `ui/dashboard_shell.py` | yes | 8 | 2 | 1 | | |
| `ui/evidence_panel.py` | yes | 1 | 3 | | | |
| `ui/match_cards.py` | no | | 1 | 3 | | |
| `ui/match_charts.py` | no | | 3 | | | |
| `ui/player_cards.py` | yes | 2 | 3 | | | |
| `ui/player_charts.py` | yes | 1 | 2 | | | |
| `ui/player_view.py` | yes | 9 | 6 | | 3 | |
| `ui/report_view.py` | yes | 14 | | 2 | 2 | |
| `ui/tables.py` | yes | | 1 | | 2 | |
| `ui/video_viewer.py` | no | | 3 | 2 | | |

Totals: 106 encoded at the sink, 96 builder outputs, 117 static, 23 reviewed, 3 numeric
literals, 10 owner-held. A file marked "no" needed no change: everything it renders is
static, or comes from a builder that now encodes.

## 5. Not fixed: files holding the owner's uncommitted changes

These files were not edited. Each has a ready patch in `reports/owner_patches/`, checked with
`git apply --check` against the current working tree; details are in
`reports/OWNER_PATCH_REQUIRED.md`.

| File | Value | Exploitable? | Patch |
| --- | --- | --- | --- |
| `dashboard/views/players.py:163` | the player's display name, into `<h1>` | **yes**: a stored name is rendered as markup for every later viewer | `01_players_title_escape.patch` |
| `dashboard/views/players.py:163` | the player descriptor (built from a stored appearance colour) | yes, if a stored colour value carries markup | same patch |
| `dashboard/app.py:139-142` (rendered by `navigation.py:193`) | the loaded video's file name, into a single-quoted `title` attribute and into element content | **yes**: a file name containing `'` breaks out of the attribute on any OS; `<` and `>` are possible in file names on Linux, which is what the container runs | `02_app_sidebar_filename_escape.patch` |
| `dashboard/components/navigation.py` (7 values) | section icons, titles and labels | no: they come from a constant in the same file | none needed |

Until the first two patches are applied, a user who can set a display name or upload a file
with a crafted name can inject markup into pages other users open.

## 6. Tests

`tests/test_output_safety.py`, 16 tests, all passing; `tests/test_chat_html_escaping.py` (2)
still passes.

| Test | Shows |
| --- | --- |
| 01-06 | each encoder against 11 payloads, including `<script>alert(1)</script>`, `<img src=x onerror=alert(1)>`, `<svg onload=alert(1)>`, attribute break-outs, `javascript:` URLs with embedded whitespace, CSS `url()` and `expression()` |
| 07-11 | every shared builder fed hostile values in every argument: no live tag, no event-handler attribute |
| 12 | **stored**: a hostile display name rendered through the real components under Streamlit, for every payload: the page contains the encoded text and no live tag |
| 13 | **reflected**: the coach's live question is encoded in source and when rendered |
| 14 | the static audit: no unencoded, unreviewed value in any editable dashboard file; a new one fails the test |
| 15 | every reviewed exemption still matches real code (a stale exemption fails) |
| 16 | nothing is parked as "owner-held" outside the two files that really carried owner changes |

**Cross-user:** the stored-name test is the cross-user case at component level. A two-browser
test was not run.

## 7. Limits

- The audit reads source; it does not run a browser. No browser-based scanner was run.
- Plain Markdown (without `unsafe_allow_html`) is used in many places with stored values.
  Streamlit encodes HTML there, and its Markdown renderer blocks `javascript:` links, but a
  stored name could still produce a remote image request or a visible link. Not addressed
  (P3); `output_safety.md` exists for it.
- Plotly hover templates receive player labels. Plotly allows only a small tag set there. Not
  changed.
- CSV exports: a display name beginning with `=`, `+`, `-` or `@` is read as a formula by
  spreadsheet programs. The export service holds owner changes and was not edited. Open (P3).
- The content security policy in `deploy/secure/nginx.conf.template` must allow inline script
  because Streamlit needs it, so it does not contain an injection by itself. Encoding is the
  control.
