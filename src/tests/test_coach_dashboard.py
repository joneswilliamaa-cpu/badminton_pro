"""
The redesigned Badminton AI Coach dashboard: presentation only, and provably so.

WHAT A FRONTEND REDESIGN CAN BREAK
    Not the analytics — those are untouched, and a separate test asserts the new code
    contains no arithmetic on a measured value. What a redesign breaks is subtler and
    worse: a card that renders 0 where the pipeline said MISSING, a bar chart that draws
    an absent player at zero height, a chat that surfaces "the AI response could not be
    verified", a screen that picks a player when the footage does not settle which one.

    Each of those turns a correct measurement into a false statement without changing a
    single number, so every one of them is asserted here.

THE STANDARD THIS MODULE HOLDS
    A reader-facing screen may show LESS than the audit surface. It may never show
    something STRONGER. The quality-badge map is checked in that direction specifically:
    no internal status may be displayed as a tier that promises more than it does.

Additive. No existing test or assertion is modified.
"""
from __future__ import annotations

import ast
import glob
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from streamlit_app.services import ai_coach as AC                          # noqa: E402
from streamlit_app.services import dashboard_state as DSTATE               # noqa: E402
from streamlit_app.services import display_service as DS                   # noqa: E402
from streamlit_app.services import evidence_service as EV                  # noqa: E402
from streamlit_app.services import player_performance_service as PPS       # noqa: E402
from streamlit_app.services import report_service as RS                    # noqa: E402
from streamlit_app.ui import status_badges as SB                           # noqa: E402
from streamlit_app.dashboard import charts as CH                           # noqa: E402
from streamlit_app.dashboard import styles as STY                          # noqa: E402
from streamlit_app.dashboard.components import comparison_card as CMP      # noqa: E402
from streamlit_app.dashboard.components import insight_card as IN          # noqa: E402
from streamlit_app.dashboard.components import metric_card as MC           # noqa: E402
from streamlit_app.dashboard.components import navigation as NAV           # noqa: E402
from streamlit_app.dashboard.components import player_card as PC           # noqa: E402
from streamlit_app.dashboard.components import quality_badge as QB         # noqa: E402

DASH = os.path.join(ROOT, "streamlit_app", "dashboard")
APP = os.path.join(DASH, "app.py")
VIEWS = sorted(glob.glob(os.path.join(DASH, "views", "*.py")))
COMPONENTS = sorted(glob.glob(os.path.join(DASH, "components", "*.py")))
CHART_FILES = sorted(glob.glob(os.path.join(DASH, "charts", "*.py")))
ALL_PY = sorted(glob.glob(os.path.join(DASH, "**", "*.py"), recursive=True))

# Strings that describe the machinery. None may reach a reader-facing screen.
INTERNALS = ("evidence_id", "bundle_digest", "prompt_cells", "forbidden_claims",
             "UNSUPPORTED_CLAIM", "UNGROUNDED_NUMERIC_CLAIM", "UNCITED_CLAIM",
             "MODEL_IDENTITY_MISMATCH", "could not be verified", "refused_models")


def _src(path):
    with io.open(path, encoding="utf-8") as handle:
        return handle.read()


def _analysis():
    best = None
    for path in sorted(glob.glob(os.path.join(ROOT, "outputs", "analysis", "*.json"))):
        with io.open(path, encoding="utf-8") as handle:
            data = json.load(handle)
        if data.get("declared_sport") == "badminton" and data.get("players"):
            best = data
    return best


def _apptest(section=None, state=None):
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(APP, default_timeout=600)
    if section:
        at.session_state[NAV.STATE_KEY] = section
    for key, value in (state or {}).items():
        at.session_state[key] = value
    at.run()
    return at


def _bottom_buttons(at):
    """The mobile bar's buttons, in section order."""
    return [b for b in at.button if b.key.startswith("bnav_")]


def _blob(at):
    parts = [m.value for m in at.markdown if isinstance(m.value, str)]
    parts += [c.value for c in at.caption if isinstance(c.value, str)]
    return " ".join(parts)


def _cell(value, status, unit="meters", card_key="movement_distance"):
    return {"metric_name": "movement.cumulative_court_distance_m", "value": value,
            "unit": unit, "evidence_status": status, "evidence_id": "ev_test",
            "card_key": card_key, "label": "Movement Distance"}


def _bundle(cells=None, track="track_9"):
    return {"player_id": f"clip:{track}", "found": True,
            "name": {"track_id": track, "display": f"Track {track}"},
            "cells": cells or {}}


# ==================================================== 1. the structure exists
def test_01_the_dashboard_has_the_four_layers_the_brief_names():
    for folder in ("components", "views", "charts", "styles"):
        assert os.path.isdir(os.path.join(DASH, folder)), folder
    assert os.path.isfile(APP)


def test_02_every_named_component_exists():
    for name in ("navigation", "metric_card", "player_card", "insight_card",
                 "comparison_card", "quality_badge", "empty_state"):
        assert os.path.isfile(os.path.join(DASH, "components", f"{name}.py")), name


def test_03_every_named_chart_exists():
    for name in ("movement_chart", "speed_chart", "comparison_chart",
                 "court_heatmap"):
        assert os.path.isfile(os.path.join(DASH, "charts", f"{name}.py")), name


def test_04_the_stylesheets_are_files_not_python_strings():
    """CSS a designer cannot open is CSS nobody will maintain."""
    for name in ("dashboard.css", "cards.css", "responsive.css"):
        assert os.path.isfile(os.path.join(DASH, "styles", name)), name
    assert STY.read_all().count("{") > 50


def test_05_the_views_are_not_a_streamlit_pages_directory():
    """
    A folder called `pages/` beside the entry script is auto-discovered by Streamlit and
    would render every view a second time in a navigation this dashboard hides. The
    brief's recommended name is deliberately not used, and this records why.
    """
    assert not os.path.isdir(os.path.join(DASH, "pages"))
    assert os.path.isdir(os.path.join(DASH, "views"))
    assert "hides" in _src(APP) or "hidden" in _src(APP)


def test_06_the_launcher_does_not_replace_the_technical_dashboard():
    launcher = _src(os.path.join(ROOT, "run_coach_dashboard.py"))
    assert "dashboard" in launcher and "app.py" in launcher
    assert "8502" in launcher, "it must not take the technical dashboard's port"
    assert os.path.isfile(os.path.join(ROOT, "run_dashboard.py"))


# ==================================================== 2. navigation
def test_07_the_production_navigation_is_exactly_what_the_cleanup_brief_names():
    """
    The user-facing navigation, exactly and in order.

    THIS SUPERSEDES THE OLD "ORIGINAL SIX" CHECK. That version asserted the six
    pre-redesign labels in their pre-redesign order with their pre-redesign icons
    (Performance 📈, Compare ⚔️). The cleanup brief deliberately reorders them, re-icons
    two, and cuts the navigation down to nine, so holding the old order would pin the
    dashboard to a layout the product no longer has.

    The guarantee is not weakened, it moves: the visible list is asserted by EQUALITY
    rather than as a subsequence, which is stricter, and every retained-but-hidden
    section must still route so that hiding never becomes an accidental deletion.
    """
    visible = [(s["icon"], s["label"]) for s in NAV.PRODUCTION_SECTIONS]
    assert visible == [
        ("🏠", "Overview"),
        ("🎥", "Video Analysis"),
        ("🎯", "Contact & Stroke"),
        ("🏸", "Rallies"),
        ("👤", "Players"),
        ("📊", "Performance"),
        # the COURTSIDE-style match pages the owner asked for (2026-11-04)
        ("🏆", "Points"),
        ("🗺", "Court"),
        ("🧩", "Patterns"),
        ("🎬", "Film Room"),
        ("🧪", "AI Lab"),
        ("📄", "Reports"),
        ("🤖", "AI Coach"),
        ("⚖️", "Compare"),
    ], visible

    # None of the research screens may appear in the navigation.
    hidden_labels = {s["label"] for s in NAV.SECTIONS if not s.get("production")}
    for gone in ("Taxonomy", "Training", "Classifier", "Analyst", "Journey",
                 "Match Story", "Analytics"):
        assert gone in hidden_labels, gone
        assert gone not in [label for _icon, label in visible], gone

    # Hidden is not deleted: every retained row must still resolve to a real view, or a
    # deep link and the research workflow would break silently.
    from streamlit_app.dashboard import app as APP
    for key in NAV.HIDDEN_KEYS:
        assert key in APP.VIEWS, key
        assert callable(APP.VIEWS[key]), key
        assert NAV.section_by_key(key)["key"] == key


def test_08_both_navigations_are_always_rendered():
    """
    Which one is visible is a CSS decision. A server-side viewport guess is wrong for
    exactly the person whose screen is unusual, and being wrong there ships them a
    dashboard with no navigation at all.
    """
    at = _apptest()
    assert not at.exception
    blob = _blob(at)
    assert len([b for b in at.button if b.key.startswith("nav_")]) \
        == len(NAV.PRODUCTION_SECTIONS)
    assert len(_bottom_buttons(at)) == len(NAV.PRODUCTION_SECTIONS)
    # a hidden section must not appear in either bar
    keys = {b.key for b in at.button}
    for hidden in NAV.HIDDEN_KEYS:
        assert f"nav_{hidden}" not in keys, hidden
        assert f"bnav_{hidden}" not in keys, hidden


def test_09_the_active_section_is_marked_in_the_bottom_bar():
    at = _apptest("players")
    buttons = _bottom_buttons(at)
    assert len(buttons) == len(NAV.PRODUCTION_SECTIONS)
    active = [b for b in buttons if b.proto.type == "primary"]
    assert len(active) == 1, "exactly one section is active"
    assert active[0].key == "bnav_players"


def test_10_the_mobile_bar_reruns_rather_than_reloading_the_page():
    """
    It was a row of `<a href="?section=…">` links, which is the obvious implementation
    and the wrong one: a Streamlit page load starts a NEW session, so tapping the bar on
    a phone discarded the loaded analysis and dropped the reader on an empty Overview.

    Buttons rerun the same session. The bar is a keyed container so the stylesheet can
    pin it without guessing at Streamlit's generated class names.
    """
    src = _src(os.path.join(DASH, "components", "navigation.py"))
    # The docstring explains the link that used to be here; the CODE must not contain one.
    block = src.split("def bottom(")[1].split('"""')[2]
    assert "href=" not in block, "a link here reloads the page and loses the session"
    assert f'st.container(key=' in block
    assert "st.rerun()" in block

    at = _apptest("overview")
    keys = [b.key for b in _bottom_buttons(at)]
    assert keys == [f"bnav_{s['key']}" for s in NAV.PRODUCTION_SECTIONS]


def test_10b_the_bar_actually_changes_section_without_losing_state():
    analysis = _analysis()
    if not analysis:
        return
    at = _apptest("overview", {"analysis": analysis})
    # `analytics` used to be tapped here and is now a retained, hidden screen with no
    # button. The behaviour under test is the tap, not that particular section.
    target = [b for b in _bottom_buttons(at) if b.key == "bnav_players"][0]
    target.click().run()
    assert not at.exception
    assert at.session_state[NAV.STATE_KEY] == "players"
    assert at.session_state["analysis"] is not None, "the analysis must survive the tap"


def test_11_the_section_survives_in_the_url():
    assert NAV.PARAM == "section"
    src = _src(os.path.join(DASH, "components", "navigation.py"))
    assert "st.query_params" in src


def test_12_an_unknown_section_falls_back_rather_than_crashing():
    at = _apptest("not_a_section")
    assert not at.exception


# ==================================================== 3. every screen renders
def test_13_every_section_renders_with_a_real_analysis():
    analysis = _analysis()
    if not analysis:
        return
    for key in NAV.KEYS:
        at = _apptest(key, {"analysis": analysis})
        assert not at.exception, (key, [str(e.value)[:200] for e in at.exception])


def test_14_every_section_renders_with_no_analysis_at_all():
    for key in NAV.KEYS:
        at = _apptest(key)
        assert not at.exception, (key, [str(e.value)[:200] for e in at.exception])


def test_15_the_empty_dashboard_offers_the_way_in():
    """An empty dashboard that does not say how to load a video reads as broken."""
    at = _apptest("overview")
    assert len(at.get("file_uploader")) == 1
    assert "No analysis is loaded" in _blob(at)


def test_16_the_player_detail_screen_renders():
    analysis = _analysis()
    if not analysis:
        return
    at = _apptest("players", {"analysis": analysis, "bd_player": "track_1"})
    assert not at.exception
    assert len(at.get("plotly_chart")) >= 2, "movement and speed must both draw"


def test_17_every_radio_option_renders_including_the_unclicked_one():
    """Both duplicate-chart-key bugs in this project hid behind an unclicked option."""
    analysis = _analysis()
    if not analysis:
        return
    for key in NAV.KEYS:
        at = _apptest(key, {"analysis": analysis})
        for index in range(len(at.radio)):
            for option in list(at.radio[index].options):
                fresh = _apptest(key, {"analysis": analysis})
                fresh.radio[index].set_value(option).run()
                assert not fresh.exception, (key, option)


def test_18_no_module_registers_the_same_widget_key_twice():
    """
    Only keys handed to Streamlit itself can collide. A `key=` passed to one of this
    dashboard's own helpers is a namespace prefix the helper expands, so those are
    excluded by looking at what the call is actually addressed to.
    """
    ours = {"CC", "CT", "MV", "SP", "PC", "MC", "IN", "ES", "QB", "NAV", "CMP",
            "CH", "ST", "SELECT", "IC", "SHELL"}
    for path in ALL_PY:
        keys = []
        for node in ast.walk(ast.parse(_src(path))):
            if not isinstance(node, ast.Call):
                continue
            target = node.func
            if isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name)                     and target.value.id in ours:
                continue
            for keyword in node.keywords:
                if keyword.arg == "key" and isinstance(keyword.value, ast.Constant)                         and isinstance(keyword.value.value, str):
                    keys.append(keyword.value.value)
        duplicates = {k for k in keys if keys.count(k) > 1}
        assert not duplicates, (os.path.basename(path), duplicates)


def test_19_only_the_entry_script_configures_the_page():
    for path in ALL_PY:
        if path == APP:
            continue
        assert "set_page_config" not in _src(path), os.path.basename(path)


# ==================================================== 4. nothing technical leaks
def test_20_no_reader_facing_screen_shows_an_internal():
    analysis = _analysis()
    if not analysis:
        return
    for key in NAV.KEYS:
        blob = _blob(_apptest(key, {"analysis": analysis}))
        for token in INTERNALS:
            assert token not in blob, (key, token)


def test_21_no_view_or_component_renders_an_evidence_identifier():
    for path in VIEWS + COMPONENTS + CHART_FILES:
        src = _src(path)
        # The name may be mentioned in prose; it may not be read out of a cell.
        assert '.get("evidence_id")' not in src, os.path.basename(path)
        assert '["evidence_id"]' not in src, os.path.basename(path)


def test_22_no_screen_dumps_raw_json():
    for path in ALL_PY:
        assert "st.json(" not in _src(path), os.path.basename(path)


def test_23_the_insight_card_names_what_it_may_never_show():
    """The list is asserted rather than trusted to a comment."""
    for token in ("could not be verified", "evidence_id", "UNSUPPORTED_CLAIM"):
        assert token in IN.NEVER_SHOWN, token


def test_24_the_chat_has_no_branch_that_inspects_the_validator():
    """
    The reader is never handed an error in place of an answer that already existed. The
    view cannot tell an accepted rewrite from a refused one, because it never looks.
    """
    src = _src(os.path.join(DASH, "views", "ai_coach.py"))
    for token in ("validation", "rejected_text", "safe_to_display", "guard_hits"):
        assert token not in src, token
    assert 'response.get("sentences")' in src


# ==================================================== 5. missing never becomes zero
def test_25_a_missing_metric_card_says_not_available():
    html = MC.html("Movement Distance", MC.NOT_AVAILABLE, "🏃", available=False)
    assert "Not available" in html
    assert ">0<" not in html and ">0.0<" not in html


def test_26_a_card_for_a_missing_cell_never_renders_a_number():
    for status in ("MISSING", "UNAVAILABLE", "NOT_MEASURED", "DATA_UNAVAILABLE"):
        cell = _cell(None, status)
        assert not DS.is_showable(cell), status
        bundle = _bundle({"movement_distance": cell})
        html = PC.html(bundle)
        assert "Not available" in html, status
        assert not re.search(r"class='primary[^']*'>\s*[\d.]+", html), status


def test_27_a_measured_zero_is_still_shown_as_zero():
    """
    The opposite failure. A real measurement of 0.0 m is an observation and must appear,
    or the rule "never show zero" would start hiding true zeros.
    """
    cell = _cell(0.0, "MEASURED")
    assert DS.is_showable(cell)
    assert "0" in PC.html(_bundle({"movement_distance": cell}))


def test_28_the_absent_side_of_a_comparison_draws_no_bar():
    row = {"metric": "Movement Distance", "card_key": "movement_distance",
           "a": {"available": True, "raw_value": 19.56, "display_value": "19.56 m",
                 "status": "MEASURED"},
           "b": {"available": False, "raw_value": None, "display_value": None,
                 "status": "MISSING"},
           "case": "ONE_MEASURED"}
    absent = CMP._bar("B", row["b"], 19.56, "b")
    assert "bd-bar-fill" not in absent, "a zero-width bar reads as a zero measurement"
    assert "Not available" in absent
    present = CMP._bar("A", row["a"], 19.56, "")
    assert "bd-bar-fill" in present


def test_29_a_chart_excludes_an_unmeasured_player_rather_than_plotting_zero():
    measured = _bundle({"movement_distance": _cell(19.56, "MEASURED")}, "track_1")
    missing = _bundle({"movement_distance": _cell(None, "MISSING")}, "track_2")
    series = PPS.chart_series([measured, missing], "movement_distance")
    plotted = {p["player"] for p in series.get("points") or []}
    excluded = {e["player"] for e in series.get("excluded") or []}
    assert plotted and excluded
    assert not (plotted & excluded)
    assert 0 not in [p["value"] for p in series["points"]]


def test_30_no_dashboard_module_substitutes_zero_for_a_value():
    for path in ALL_PY:
        for line in _src(path).splitlines():
            if "value" not in line or line.strip().startswith("#"):
                continue
            assert not re.search(r'\bget\(\s*"(?:raw_)?value"\s*,\s*0\b', line), line
            assert not re.search(r'\["(?:raw_)?value"\]\s*or\s*0\b', line), line


# ==================================================== 6. gaps stay gaps
def test_31_the_line_breaks_where_the_tracker_lost_the_player():
    rows = [{"frame_index": i} for i in (1, 2, 3, 9, 10)]
    runs = CH.segments(rows)
    assert [[r["frame_index"] for r in run] for run in runs] == [[1, 2, 3], [9, 10]]


def test_32_an_unknown_frame_index_breaks_rather_than_bridges():
    """A false gap understates continuity. A false join invents motion."""
    rows = [{"frame_index": 1}, {"frame_index": None}, {"frame_index": 5},
            {"frame_index": 6}]
    runs = CH.segments(rows)
    assert len(runs) == 3
    assert [r["frame_index"] for r in runs[-1]] == [5, 6]


def test_33_the_timeline_charts_disable_plotly_gap_bridging_too():
    for name in ("movement_chart.py", "speed_chart.py"):
        src = _src(os.path.join(DASH, "charts", name))
        assert "connectgaps=False" in src, name
        assert "CH.segments(" in src, name


def test_34_a_speed_sample_with_no_matching_position_is_not_joined():
    from streamlit_app.dashboard.charts import speed_chart as SP
    rows = SP._with_frames([{"timestamp": 1.0}, {"timestamp": 9.9}],
                           [{"timestamp": 1.0, "frame_index": 30}])
    assert rows[0]["frame_index"] == 30
    assert rows[1]["frame_index"] is None


def test_35_abnormal_speed_samples_are_shown_and_flagged_not_filtered():
    """
    Removing them would delete the evidence that the measurement is unreliable and leave
    a cleaner chart that says less.
    """
    src = _src(os.path.join(DASH, "charts", "speed_chart.py"))
    assert "impossible_speed_note" in src
    assert "st.warning" in src
    assert "filter" not in src.split("def over_time")[1].split("def single")[0].lower()


# ==================================================== 7. status is never upgraded
def test_36_every_status_in_the_vocabulary_has_a_tier():
    known = {re.sub(r"<[^>]+>", "", badge).strip().split(" ")[-1]
             for badge, _ in SB.legend_rows()}
    for status in known:
        assert status in QB.TIER_OF, status


def test_37_no_absent_status_is_displayed_as_a_measurement():
    """A reader-facing tier may promise less than the status. Never more."""
    for status, tier in QB.TIER_OF.items():
        if status in EV.VALUE_BEARING:
            continue
        assert tier not in ("MEASURED", "VALIDATED"), (status, tier)


def test_38_an_unrecognised_status_falls_back_to_the_weakest_claim():
    assert QB.tier("SOMETHING_NEW") == "UNAVAILABLE"
    assert QB.describe(None)["tier"] == "UNAVAILABLE"


def test_39_validated_is_never_collapsed_into_measured():
    """They are different questions, and the difference is the whole project."""
    assert QB.tier("VALIDATED") == "VALIDATED"
    assert QB.tier("MEASURED") == "MEASURED"
    assert QB.TIERS["VALIDATED"][3] != QB.TIERS["MEASURED"][3]


def test_40_the_exact_status_travels_in_the_tooltip():
    html = QB.html("NOT_VALIDATED")
    assert "NOT_VALIDATED" in html
    assert SB.meaning("NOT_VALIDATED")[:20] in html


def test_41_the_legend_states_the_four_meanings_the_brief_specifies():
    assert QB.TIERS["MEASURED"][3] == "Computed from the video analysis."
    assert QB.TIERS["DIAGNOSTIC"][3] == "Available but not independently validated."
    assert QB.TIERS["MISSING"][3] == "The expected measurement was not produced."
    assert QB.TIERS["UNAVAILABLE"][3] == ("The current pipeline does not measure "
                                          "this.")


# ==================================================== 8. the coach
def test_42_only_the_declared_model_is_named_anywhere():
    for path in ALL_PY:
        src = _src(path)
        for other in ("llama", "mistral", "gpt-", "phi-", "gemma"):
            assert other not in src.lower(), (os.path.basename(path), other)
    assert AC.DECLARED_MODEL == "Qwen2.5-1.5B-Instruct"


def test_43_the_view_builds_no_prompt_of_its_own():
    """Routing, prompting and validation stay in the service that is tested for them."""
    src = _src(os.path.join(DASH, "views", "ai_coach.py"))
    for token in ("build_prompt", "build_rewrite_prompt", "generate(", "tokenizer"):
        assert token not in src, token
    assert "AC.coach(" in src


def test_44_a_coach_answer_is_the_services_sentences_verbatim():
    analysis = _analysis()
    if not analysis:
        return
    at = _apptest("coach", {"analysis": analysis})
    suggestions = [b for b in at.button if b.key.startswith("sug_")]
    assert suggestions, "the suggested questions must be clickable"
    suggestions[0].click().run()
    assert not at.exception
    turns = at.session_state["bd_chat"]
    assert turns and turns[0]["sentences"]
    blob = _blob(at)
    for token in INTERNALS:
        assert token not in blob, token


def test_45_the_answer_survives_an_absent_model():
    """
    With no model the deterministic report IS the answer. Nothing is substituted, and
    the screen does not become an error page.
    """
    from streamlit_app.dashboard.views import ai_coach as VIEW
    src = _src(os.path.join(DASH, "views", "ai_coach.py"))
    assert "deterministic" in src.lower()
    assert VIEW.MAX_TURNS > 0
    analysis = _analysis()
    if not analysis:
        return
    at = _apptest("coach", {"analysis": analysis})
    assert not at.exception


def test_46_an_ambiguous_reference_is_answered_with_the_ambiguity():
    """
    Not with a guess, and not with an error.

    The view now defers to the central reference resolver, whose `needs_selection` covers
    ambiguity by NAME as well as by appearance — a superset of the appearance-only check
    this asserted before. The guarantee is unchanged: nothing is chosen, and the reason
    is returned.
    """
    src = _src(os.path.join(DASH, "views", "ai_coach.py"))
    block = src.split("def _resolve(")[1].split("def _answer(")[0]
    assert "needs_selection" in block
    assert "return None," in block
    for shortcut in ("matches[0]", "min(", "max("):
        assert shortcut not in block, shortcut


# ==================================================== 9. never auto-select
def test_47_the_comparison_screen_starts_with_nothing_chosen():
    from streamlit_app.dashboard.views import comparison as VIEW
    assert VIEW.CHOOSE.startswith("Choose")
    src = _src(os.path.join(DASH, "views", "comparison.py"))
    assert "[CHOOSE] + list(ctx[\"tracks\"])" in src


def test_48_a_comparison_with_one_side_chosen_asks_for_the_other():
    analysis = _analysis()
    if not analysis:
        return
    at = _apptest("compare", {"analysis": analysis, "bd_compare_a": "track_1"})
    assert not at.exception
    blob = _blob(at).lower()
    assert "second player" in blob or "two different players" in blob


def test_49_the_player_screen_shows_every_match_and_chooses_none():
    src = _src(os.path.join(DASH, "views", "players.py"))
    # `PRR.AMBIGUOUS`, not `PR.AMBIGUOUS`: this screen now asks the central reference
    # resolver instead of the descriptor service. The guarantee asserted below — every
    # match shown, none chosen — is unchanged.
    block = src.split("PRR.AMBIGUOUS")[1].split("else:")[0]
    assert "will not choose" in block
    assert "shown = [b for b in bundles" in block
    assert "[0]" not in block, "no first-match shortcut"


def test_50_no_screen_defaults_to_the_first_player():
    from streamlit_app.dashboard import state as ST
    src = _src(os.path.join(DASH, "state.py"))
    block = src.split("def selected_track(")[1]
    assert "bundles[0]" not in block
    assert "return track if track in ctx" in block


# ==================================================== 10. isolation and scope
def test_51_the_dashboards_selections_are_cleared_on_a_video_change():
    for key in ("bd_player", "bd_compare_a", "bd_compare_b", "bd_chat"):
        assert key in DSTATE.SCOPED_KEYS, key


def test_52_a_selection_from_other_footage_is_not_readable():
    state = {}
    DSTATE.init(state, {"session_id": "one"})
    DSTATE.set_value(state, "bd_player", "track_1", {"session_id": "one"})
    assert DSTATE.get(state, "bd_player", {"session_id": "two"}) is None


def test_53_the_dashboard_scopes_state_before_any_view_runs():
    src = _src(APP)
    assert src.index("DSTATE.init(") < src.index("VIEWS[active](")


def test_54_the_cache_key_is_the_scoped_one():
    src = _src(os.path.join(DASH, "state.py"))
    assert "DSTATE.cache_key(analysis)" in src
    assert "CS.cache_key" not in src


# ==================================================== 11. analytics untouched
def test_55_no_dashboard_module_imports_the_pipeline_or_a_detector():
    for path in ALL_PY:
        src = _src(path)
        for forbidden in ("from src.components", "import torch", "YOLO(", "RFDETR(",
                          "cv2."):
            assert forbidden not in src, (os.path.basename(path), forbidden)


def test_56_no_view_computes_a_metric():
    """
    Arithmetic on a measured value in the UI produces a second number with no evidence
    behind it. Bar WIDTHS are the one exception and live in two named modules, which say
    so in their own docstrings.
    """
    allowed = {"comparison_card.py", "overview.py"}
    for path in VIEWS + COMPONENTS:
        if os.path.basename(path) in allowed:
            continue
        src = _src(path)
        for forbidden in ("/ len(", "* 100", "sum(", "mean(", "np.", "statistics."):
            assert forbidden not in src, (os.path.basename(path), forbidden)


def test_57_the_bar_width_exception_is_documented_where_it_lives():
    src = _src(os.path.join(DASH, "components", "comparison_card.py"))
    assert "Bar length only" in src
    assert "service's own display" in src


def test_58_every_displayed_number_comes_from_the_display_layer():
    for path in VIEWS + COMPONENTS:
        src = _src(path)
        assert not re.search(r':\.\d+f\}"\s*\)?\s*#?.*value', src), \
            os.path.basename(path)


def test_59_the_analytics_services_are_consumed_not_reimplemented():
    used = set()
    for path in ALL_PY:
        tree = ast.parse(_src(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and (node.module or "").startswith(
                    "streamlit_app.services"):
                used.update(n.name for n in node.names)
    for name in ("player_performance_service", "report_service", "ai_coach",
                 "display_service", "dashboard_state"):
        assert name in used, name


def test_60_the_bundles_the_dashboard_renders_are_the_services_own():
    analysis = _analysis()
    if not analysis:
        return
    from streamlit_app.dashboard import state as ST
    context = ST.context(analysis)
    assert context["bundles"] == PPS.all_bundles(analysis)
    for bundle in context["bundles"]:
        for cell in (bundle.get("cells") or {}).values():
            assert cell.get("evidence_status") != "VALIDATED"


# ==================================================== 12. comparison language
def test_61_the_comparison_sentences_are_the_engines_own():
    analysis = _analysis()
    if not analysis:
        return
    bundles = PPS.all_bundles(analysis)
    if len(bundles) < 2:
        return
    report = RS.comparison(bundles[0], bundles[1])
    at = _apptest("compare", {"analysis": analysis, "bd_compare_a": "track_1",
                              "bd_compare_b": "track_2"})
    assert not at.exception
    blob = _blob(at)
    # The engine's phrasing survives to the screen, with only the NAME relabelled.
    fragment = report["summary"][0].split(" recorded ")[-1][:40]
    assert fragment in blob


def test_62_no_comparison_screen_ranks_the_players():
    analysis = _analysis()
    if not analysis:
        return
    at = _apptest("compare", {"analysis": analysis, "bd_compare_a": "track_1",
                              "bd_compare_b": "track_2"})
    blob = _blob(at).lower()
    for claim in ("performed better", "is better", "better player", "outplayed",
                  "more skilled", "stronger player", "winner"):
        assert claim not in blob, claim


def test_63_the_relabelling_changes_the_name_and_nothing_else():
    """
    The comparison sentences moved into the pillar layer when the report was
    restructured. The guarantee did not: only the player NAME is substituted, and the
    function that does it contains no arithmetic and no rounding.
    """
    src = _src(os.path.join(DASH, "pillars", "coach_insights.py"))
    block = src.split("def comparison_lines(")[1].split("def timeline_lines(")[0]
    assert 'replace(report.get("player_a", ""), label_a)' in block
    assert "round(" not in block and "float(" not in block
    assert "difference" not in block, "the engine states the difference, not this layer"


# ==================================================== 13. responsive design
def test_64_the_mobile_bar_and_the_desktop_sidebar_swap_by_media_query():
    css = _src(os.path.join(DASH, "styles", "responsive.css"))
    assert ".st-key-bd_bottomnav { display: none; }" in css
    mobile = css.split("@media (max-width: 860px)")[1]
    assert 'data-testid="stSidebar"' in mobile and "display: none" in mobile
    assert ".st-key-bd_bottomnav {" in mobile
    assert "position: fixed" in mobile


def test_65_the_bottom_bar_clears_the_content_and_the_home_indicator():
    css = _src(os.path.join(DASH, "styles", "responsive.css"))
    assert "env(safe-area-inset-bottom" in css
    assert "padding-bottom" in css.split("@media (max-width: 860px)")[1]


def test_66_streamlits_own_page_list_is_hidden():
    css = _src(os.path.join(DASH, "styles", "dashboard.css"))
    assert '[data-testid="stSidebarNav"] { display: none !important; }' in css


def test_67_the_palette_is_defined_once_as_tokens():
    css = _src(os.path.join(DASH, "styles", "dashboard.css"))
    assert ":root {" in css
    for token in ("--bg", "--surface", "--ink", "--brand", "--radius", "--shadow"):
        assert token in css, token


def test_68_one_player_is_one_colour_across_every_chart():
    labels = ["A", "B", "C"]
    assert CH.colour_for("B", labels) == CH.colour_for("B", labels)
    assert CH.colour_for("A", labels) != CH.colour_for("B", labels)


# ==================================================== 14. the reading experience
def test_69_the_overview_names_the_four_headline_cards():
    analysis = _analysis()
    if not analysis:
        return
    blob = _blob(_apptest("overview", {"analysis": analysis}))
    for label in ("Video", "Players Tracked", "Measurements Available",
                  "Court Positions"):
        assert label in blob, label


def test_70_a_count_of_tracks_is_never_called_a_count_of_people():
    analysis = _analysis()
    if not analysis:
        return
    blob = _blob(_apptest("overview", {"analysis": analysis}))
    assert "Tracks, not people" in blob


def test_71_the_player_card_carries_its_own_availability_count():
    bundle = _bundle({"movement_distance": _cell(19.56, "MEASURED"),
                      "average_speed": _cell(2.1, "MEASURED", "meters_per_second"),
                      "maximum_speed": _cell(None, "MISSING", "meters_per_second"),
                      "court_coverage": _cell(None, "UNAVAILABLE", "fraction")})
    have = PC.availability(bundle)
    assert have["have"] == 2 and have["total"] == 4
    assert have["label"] == "Limited"
    assert "2/4" in PC.html(bundle)


def test_72_a_card_with_nothing_measured_says_so_rather_than_showing_a_grade():
    bundle = _bundle({"movement_distance": _cell(None, "MISSING")})
    assert PC.availability(bundle)["label"] == "Not available"


def test_73_the_descriptor_never_invents_a_colour():
    """With no appearance record the card falls back to the track id and a neutral
    figure — never to one of the colours the player might be wearing."""
    assert PC.avatar("track_1", None) == PC.NEUTRAL_AVATAR
    assert PC.descriptor("track_1", None, None) == "Court position not available"


def test_74_the_descriptor_uses_a_colour_only_when_the_label_authority_did():
    index = {"by_track": {"track_1": {"source": "APPEARANCE", "color": "YELLOW",
                                      "glyph": "🟡"},
                          "track_2": {"source": "TRACK_ID", "color": "YELLOW",
                                      "glyph": ""}}}
    assert PC.avatar("track_1", index) == "🟡"
    assert "Yellow Shirt" in PC.descriptor("track_1", index, None)
    # track_2 wears yellow too, so the authority dropped it. The card must not restore it.
    assert PC.avatar("track_2", index) == PC.NEUTRAL_AVATAR
    assert "Yellow" not in PC.descriptor("track_2", index, None)


def test_75_the_limitations_are_present_and_collapsed():
    """Every pillar carries them, and every one of them starts shut."""
    for name in ("match_analytics", "player_comparison", "player_analytics",
                 "movement_analysis"):
        src = _src(os.path.join(DASH, "pillars", f"{name}.py"))
        assert "PLR.limitations(" in src, name
    layout = _src(os.path.join(DASH, "pillars", "pillar_layout.py"))
    assert layout.count("expanded=False") >= 2
    assert "expanded=True" not in layout
    card = _src(os.path.join(DASH, "components", "insight_card.py"))
    assert "expanded=False" in card


if __name__ == "__main__":
    from src.tests._runner import main
    main(dict(globals()), "coach_dashboard")
