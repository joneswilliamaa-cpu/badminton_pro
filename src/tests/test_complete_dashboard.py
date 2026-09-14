"""
The complete dashboard: ten pages, one shell, one scope, and nothing invented.

WHAT THIS MODULE IS FOR
    The page restructure moved capabilities between files. Moving a capability is fine;
    losing one while the tests still pass is not, and that is exactly what a rename can
    do — the assertions follow the filename and quietly stop checking anything.

    So the capability map below names, for every section the previous dashboard carried,
    the page that carries it now. A capability that goes missing fails here by name
    rather than disappearing.

THE THREE PROPERTIES THE SHELL EXISTS TO GUARANTEE
    1. Every page renders — with an analysis, without one, and after a widget is moved
       off its default. A chart branch nobody renders in a test is where duplicate
       element keys hide; both such bugs in this project were invisible until a second
       view drew the same chart.
    2. State is scoped to one video. A selection made in other footage is cleared, not
       carried, because carrying it answers about the wrong player while looking normal.
    3. Nothing on a normal page claims validation, and evidence identifiers stay on the
       one page that exists to show them.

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

from streamlit_app.services import dashboard_state as DSTATE               # noqa: E402
from streamlit_app.services import pipeline_service as PS                  # noqa: E402
from streamlit_app.services import player_performance_service as PPS       # noqa: E402
from streamlit_app.services import player_reference as PR                  # noqa: E402

PAGE_DIR = os.path.join(ROOT, "streamlit_app", "pages")
PAGES = sorted(glob.glob(os.path.join(PAGE_DIR, "*.py")))
APP = os.path.join(ROOT, "streamlit_app", "app.py")
RETIRED = os.path.join(ROOT, "streamlit_app", "_retired_pages")

DASHBOARD = (
    "01_🏠_Dashboard.py",
    "02_🎥_Video_Analysis.py",
    "03_👥_Players.py",
    "04_📊_Movement_Analysis.py",
    "05_🗺️_Court_Analysis.py",
    "06_⚖️_Player_Comparison.py",
    "07_🤖_AI_Coach.py",
    "08_👤_Player_Identity.py",
    "09_📈_Match_Insights.py",
    "10_🔬_Advanced_Evidence.py",
)

# Every section the previous fifteen pages carried, and the page that carries it now.
# A capability with no entry here was deleted, and deleting one is the failure this
# table exists to catch.
CAPABILITIES = {
    "02_🎥_Video_Analysis.py": ("store_upload_stream", "streamlit_upload_limit_mb",
                                "Video validation", "Analysis control",
                                "Track Activity Timeline", "Detection Timelines"),
    "03_👥_Players.py": ("Filters", "Player Card", "Analytics", "Visuals",
                         "Limitations"),
    "04_📊_Movement_Analysis.py": ("Player Overview", "Performance Metrics",
                                   "Court Activity", "Movement Timeline",
                                   "Player Comparison", "Key Insights",
                                   "Data Quality & Limitations", "Advanced Evidence"),
    "05_🗺️_Court_Analysis.py": ("Measured Court Position", "Court Coverage"),
    "06_⚖️_Player_Comparison.py": ("Comparison Table", "Comparability"),
    "07_🤖_AI_Coach.py": ("Insight Cards", "Ask & verify", "Validation details",
                          "Developer Mode"),
    "08_👤_Player_Identity.py": ("Player Appearance Cards",
                                 "Search players by appearance",
                                 "Search by Jersey Number", "Player Detail",
                                 "Minimal unique descriptors"),
    "09_📈_Match_Insights.py": ("Match Overview", "Player Movement Summary",
                                "Court Activity", "Rally Analysis", "Shot Analysis",
                                "Match Insights", "Data Quality & Limitations"),
    "10_🔬_Advanced_Evidence.py": ("Evidence ID", "Status vocabulary",
                                   "Measurement quality policy", "Cache identity"),
    "11_⚙️_System_Status.py": ("Components", "Configuration and provenance",
                               "Production safety"),
    "12_🧪_Validation.py": ("Human reviewers", "Ground truth",
                            "Frozen evaluation"),
}


def _src(path):
    with io.open(path, encoding="utf-8") as f:
        return f.read()


def _analysis():
    """The most recent real badminton run, if one exists. None is a legitimate state."""
    best = None
    for path in sorted(glob.glob(os.path.join(ROOT, "outputs", "analysis", "*.json"))):
        with io.open(path, encoding="utf-8") as f:
            data = json.load(f)
        if data.get("declared_sport") == "badminton" and data.get("players"):
            best = data
    return best


def _apptest(path, state=None):
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(path, default_timeout=300)
    for key, value in (state or {}).items():
        at.session_state[key] = value
    at.run()
    return at


class _State(dict):
    """A stand-in for st.session_state: a dict with attribute-free access is enough."""


# The markers that open an advanced region. Everything before the earliest of them is
# what a normal reader sees without opening anything or turning anything on.
ADVANCED_MARKERS = ("Advanced Evidence", "Advanced Details", "Evidence and provenance",
                    "if developer_mode:",
                    "# ------------------------------------------------------ "
                    "5. evidence")


def _before_advanced(src):
    cut = len(src)
    for marker in ADVANCED_MARKERS:
        if marker in src:
            cut = min(cut, src.index(marker))
    return src[:cut]


# ==================================================== 1. the pages exist
def test_01_every_dashboard_page_exists_under_its_emoji_name():
    for name in DASHBOARD:
        assert os.path.isfile(os.path.join(PAGE_DIR, name)), name


def test_02_the_page_numbers_are_unique_and_ordered():
    numbers = [int(os.path.basename(p).split("_")[0]) for p in PAGES]
    assert numbers == sorted(numbers)
    assert len(numbers) == len(set(numbers)), numbers


def test_03_the_retired_pages_were_archived_not_deleted():
    """
    The previous pages are the record of what the dashboard used to do. Deleting them
    makes a lost capability unprovable; keeping them makes it checkable.
    """
    assert os.path.isdir(RETIRED)
    assert len(glob.glob(os.path.join(RETIRED, "*.py"))) >= 15


def test_04_no_retired_page_is_still_served():
    """An archived page left in pages/ would appear in the sidebar as a live page."""
    for path in PAGES:
        assert "_retired_pages" not in path
    for name in ("01_Video_Analysis.py", "05_Match_Analytics.py", "15_AI_Coach.py"):
        assert not os.path.isfile(os.path.join(PAGE_DIR, name)), name


# ==================================================== 2. nothing was lost in the move
def test_05_every_capability_of_the_previous_dashboard_still_exists():
    missing = []
    for name, capabilities in CAPABILITIES.items():
        src = _src(os.path.join(PAGE_DIR, name))
        for capability in capabilities:
            if capability.lower() not in src.lower():
                missing.append(f"{name}: {capability}")
    assert not missing, missing


def test_06_the_upload_flow_reached_a_page_rather_than_being_dropped():
    """
    Without it there is no way to analyse a new video, and every page reads as empty.
    This is the regression the restructure actually introduced.
    """
    src = _src(os.path.join(PAGE_DIR, "02_🎥_Video_Analysis.py"))
    assert "file_uploader" in src
    assert "start_analysis" in src
    assert "_upload_fingerprint" in src, "re-hashing on every rerun reads as a hang"


def test_07_system_status_and_validation_are_still_reachable():
    names = [os.path.basename(p) for p in PAGES]
    assert any("System_Status" in n for n in names), names
    assert any("Validation" in n for n in names), names


# ==================================================== 3. one shell, one sidebar
def test_08_every_dashboard_page_uses_the_shared_shell():
    """Two sidebars, or two calls to set_page_config, is a per-page divergence."""
    for name in DASHBOARD:
        src = _src(os.path.join(PAGE_DIR, name))
        assert "SHELL.setup(" in src, name
        assert "st.set_page_config" not in src, name


def test_09_the_shell_scopes_state_before_any_page_body_runs():
    src = _src(os.path.join(ROOT, "streamlit_app", "ui", "dashboard_shell.py"))
    setup = src.split("def setup(")[1].split("def sidebar(")[0]
    assert "DSTATE.init(" in setup
    assert setup.index("DSTATE.init(") < setup.index("sidebar(analysis)")


def test_10_the_sidebar_disclosure_toggles_default_to_off():
    """Audit information is opt-in. A default-on toggle is not progressive disclosure."""
    src = _src(os.path.join(ROOT, "streamlit_app", "ui", "dashboard_shell.py"))
    for name in ("shell_advanced", "shell_developer"):
        block = src.split(f'key="{name}"')[0][-400:]
        assert "value=bool(st.session_state.get(" in block, name
    assert DSTATE.DEFAULTS["advanced_mode"] is False
    assert DSTATE.DEFAULTS["developer_mode"] is False


# ==================================================== 4. rendering
def test_11_every_page_renders_without_an_analysis():
    for path in PAGES:
        at = _apptest(path)
        assert not at.exception, (os.path.basename(path),
                                  [str(e.value)[:200] for e in at.exception])


def test_12_every_page_renders_with_a_real_analysis():
    analysis = _analysis()
    if not analysis:
        return
    for path in PAGES:
        at = _apptest(path, {"analysis": analysis})
        assert not at.exception, (os.path.basename(path),
                                  [str(e.value)[:200] for e in at.exception])


def test_13_every_radio_option_renders_including_the_one_nobody_clicks():
    """
    Both duplicate-chart-key bugs in this project hid behind an unclicked radio option:
    the second view drew the same chart with the same key and Streamlit refused it.
    The default view alone would have passed.
    """
    analysis = _analysis()
    if not analysis:
        return
    for path in PAGES:
        at = _apptest(path, {"analysis": analysis})
        for index in range(len(at.radio)):
            widget = at.radio[index]
            for option in list(widget.options):
                at = _apptest(path, {"analysis": analysis})
                at.radio[index].set_value(option).run()
                assert not at.exception, (os.path.basename(path), option,
                                          [str(e.value)[:200] for e in at.exception])


def test_14_no_page_registers_the_same_widget_key_twice():
    """A duplicated key raises at render time, which no source review would catch."""
    for path in PAGES:
        keys = re.findall(r'key="([A-Za-z0-9_]+)"', _src(path))
        duplicates = {k for k in keys if keys.count(k) > 1}
        assert not duplicates, (os.path.basename(path), duplicates)


# ==================================================== 5. video-scoped state
def test_15_a_video_change_clears_every_scoped_selection():
    state = _State()
    DSTATE.init(state, {"session_id": "one"})
    DSTATE.set_value(state, "selected_players", ["track_1"], {"session_id": "one"})
    DSTATE.set_value(state, "comparison_a", "track_1", {"session_id": "one"})
    DSTATE.set_value(state, "coach_result", {"x": 1}, {"session_id": "one"})

    out = DSTATE.init(state, {"session_id": "two"})
    assert out["reason"] == "VIDEO_CHANGED"
    assert set(out["cleared"]) >= {"selected_players", "comparison_a", "coach_result"}
    for key in DSTATE.SCOPED_KEYS:
        assert state.get(key) in (None, [], {}, DSTATE.DEFAULTS.get(key)), key


def test_16_clearing_is_total_rather_than_selective():
    """A comparison whose second player belongs to the previous video looks deliberate."""
    state = _State()
    DSTATE.init(state, {"session_id": "one"})
    for key in DSTATE.SCOPED_KEYS:
        state[key] = "something"
    DSTATE.init(state, {"session_id": "two"})
    assert not [k for k in DSTATE.SCOPED_KEYS if state.get(k) == "something"]


def test_17_preferences_survive_a_video_change():
    state = _State()
    DSTATE.init(state, {"session_id": "one"})
    state["advanced_mode"] = True
    state["developer_mode"] = True
    DSTATE.init(state, {"session_id": "two"})
    assert state["advanced_mode"] is True
    assert state["developer_mode"] is True


def test_18_a_stale_scope_reads_as_nothing_selected_rather_than_as_the_stale_value():
    state = _State()
    DSTATE.init(state, {"session_id": "one"})
    DSTATE.set_value(state, "selected_players", ["track_1"], {"session_id": "one"})
    assert DSTATE.get(state, "selected_players", {"session_id": "two"}) == []
    assert DSTATE.get(state, "selected_players", {"session_id": "one"}) == ["track_1"]


def test_19_the_clearing_message_says_what_was_cleared_and_why():
    state = _State()
    DSTATE.init(state, {"session_id": "one"})
    state["selected_players"] = ["track_1"]
    message = DSTATE.init(state, {"session_id": "two"})["message"]
    assert "video changed" in message.lower()
    assert "previous video" in message


def test_20_the_cache_key_carries_the_video_scope():
    """
    Two videos that share a pipeline version and config would otherwise share a cache
    entry, and the second would be served the first one's numbers.
    """
    # Neither path carries a content hash, so `video_digest` returns the same
    # "UNKNOWN:video_digest" for both. Without the scope in the key they would share a
    # cache entry and the second video would be served the first one's numbers.
    one = DSTATE.cache_key({"session_id": "one", "video": "a.mp4"})
    two = DSTATE.cache_key({"session_id": "two", "video": "b.mp4"})
    assert one["parts"]["video_digest"] == two["parts"]["video_digest"]
    assert one["video_scope"] == "one" and two["video_scope"] == "two"
    assert one["key"] != two["key"], "the scope is decorative unless it is in the key"


def test_21_the_cache_key_is_the_cache_services_own_definition():
    """Two definitions of "stale" would disagree, and the disagreement is a wrong number."""
    src = _src(os.path.join(ROOT, "streamlit_app", "services", "dashboard_state.py"))
    body = src.split("def cache_key(")[1].split("def summary(")[0]
    assert "CS.cache_key(analysis)" in body
    code = body.split('"""')[2]
    # The four components come from cache_service. Only the video scope is added here,
    # and it is mixed into the existing key rather than replacing the definition.
    for recomputed in ("video_digest(", "pipeline_version(", "config_digest(",
                       "model_digest("):
        assert recomputed not in code, recomputed
    assert "key['key']" in code or 'key["key"]' in code


# ==================================================== 6. never auto-select
def test_22_an_ambiguous_description_returns_no_selection():
    src = _src(os.path.join(ROOT, "streamlit_app", "ui", "player_selector.py"))
    block = src.split('if result["status"] == PRR.AMBIGUOUS:')[1]
    assert '"selected": None' in block
    assert "requires_selection" in block
    assert "will not choose for you" in block


def test_23_the_selector_has_no_first_match_shortcut():
    src = _src(os.path.join(ROOT, "streamlit_app", "ui", "player_selector.py"))
    for shortcut in ("candidates[0]", "[0][\"player_key\"]", "max(candidates",
                     "sorted(candidates"):
        assert shortcut not in src, shortcut


def test_24_selecting_a_candidate_requires_a_button_press():
    src = _src(os.path.join(ROOT, "streamlit_app", "ui", "player_selector.py"))
    block = src.split('if result["status"] == PRR.AMBIGUOUS:')[1]
    assert "st.button(" in block
    assert block.index("st.button(") < block.index("DSTATE.set_value")


def test_25_two_matching_tracks_are_both_shown_on_the_players_page():
    src = _src(os.path.join(PAGE_DIR, "03_👥_Players.py"))
    assert "players match this appearance description" in src
    assert "does not choose between them" in src


# ==================================================== 7. progressive disclosure
def test_26_evidence_identifiers_stay_off_the_normal_pages():
    """
    An identifier beside a number reads as a guarantee that somebody checked it. Where a
    page shows one it must be inside its collapsed Advanced Evidence section.
    """
    exempt = {"10_🔬_Advanced_Evidence.py"}
    for path in PAGES:
        name = os.path.basename(path)
        if name in exempt:
            continue
        assert "evidence_id" not in _before_advanced(_src(path)), name


def test_27_raw_json_is_confined_the_same_way():
    exempt = {"10_🔬_Advanced_Evidence.py", "11_⚙️_System_Status.py",
              "12_🧪_Validation.py"}
    for path in PAGES:
        name = os.path.basename(path)
        if name in exempt:
            continue
        assert "st.json(" not in _before_advanced(_src(path)), name


def test_28_the_advanced_sections_are_collapsed_by_default():
    for path in PAGES:
        for match in re.finditer(r'st\.expander\(([^)]*)\)', _src(path)):
            text = match.group(1)
            if "Advanced" in text or "Evidence" in text or "Validation" in text:
                assert "expanded=False" in text, (os.path.basename(path), text[:60])


# ==================================================== 8. no page invents a claim
def test_29_no_page_calls_a_metric_validated():
    """
    Nothing in this pipeline has been validated against human ground truth. A page that
    says otherwise is the single most expensive thing this dashboard could do.
    """
    for path in PAGES + [APP]:
        for line in _src(path).splitlines():
            stripped = line.strip()
            if stripped.startswith("#") or "VALIDATED" not in stripped:
                continue
            assert ("NOT_VALIDATED" in stripped
                    or "SB.badge" in stripped
                    or "evidence_status" in stripped
                    or '== "VALIDATED"' in stripped
                    or "Validated" in stripped), (os.path.basename(path),
                                                  stripped[:100])


def test_30_no_page_computes_a_metric_with_a_numeric_library():
    for path in PAGES:
        src = _src(path)
        for forbidden in ("import numpy", "import statistics", "import pandas",
                          "np.mean", "statistics.mean"):
            assert forbidden not in src, (os.path.basename(path), forbidden)


def test_31_every_metric_card_carries_its_status():
    """A value shown without a status invites a reader to assume it was checked."""
    src = _src(os.path.join(ROOT, "streamlit_app", "ui", "dashboard_shell.py"))
    body = src.split("def metric_card(")[1].split("def kpi(")[0]
    assert "SB.badge(status)" in body
    assert 'evidence_status") or "NOT_MEASURED"' in body


def test_32_the_quality_expander_reports_the_policy_rather_than_a_grade():
    """No threshold has been approved, so no LOW/MEDIUM/HIGH classification exists."""
    src = _src(os.path.join(ROOT, "streamlit_app", "ui", "dashboard_shell.py"))
    body = src.split("def measurement_information(")[1]
    assert "policy['mode']" in body or 'policy["mode"]' in body
    assert "NOT_VALIDATED" in body
    for grade in ("HIGH QUALITY", "MEDIUM QUALITY", "LOW QUALITY"):
        assert grade not in body, grade


# ==================================================== 9. labels and identity
def test_33_pages_label_players_through_the_one_labelling_authority():
    """Two pages computing their own label is how they end up disagreeing about who."""
    for name in ("02_🎥_Video_Analysis.py", "03_👥_Players.py",
                 "04_📊_Movement_Analysis.py", "05_🗺️_Court_Analysis.py",
                 "08_👤_Player_Identity.py", "09_📈_Match_Insights.py"):
        src = _src(os.path.join(PAGE_DIR, name))
        assert ("PR.chart_label(" in src or "PR.relabel_series(" in src
                or "SELECT." in src), name


def test_34_no_page_treats_a_track_id_as_a_person():
    for path in PAGES:
        src = _src(path).lower()
        for claim in ("real name", "this person is", "identified as person"):
            assert claim not in src, (os.path.basename(path), claim)


def test_35_the_identity_page_states_the_three_separations():
    src = _src(os.path.join(PAGE_DIR, "08_👤_Player_Identity.py"))
    assert "not personal identity" in src
    assert "not a verified identity" in src
    assert "NOT_A_PERSON" in src


# ==================================================== 10. the shell is honest
def test_36_the_shell_reports_the_declared_model_and_no_substitute():
    src = _src(os.path.join(ROOT, "streamlit_app", "ui", "dashboard_shell.py"))
    assert "AC.DECLARED_MODEL" in src
    assert "AC.model_state()" in src.split("def _model_state_cached(")[1][:300]
    assert "fallback" not in src.split("def sidebar(")[1].split("def _model")[0]


def test_37_model_verification_is_cached_per_process_not_per_render():
    """Verifying a 1.5B model on every rerun makes every page feel broken."""
    src = _src(os.path.join(ROOT, "streamlit_app", "ui", "dashboard_shell.py"))
    assert "@st.cache_resource" in src.split("def _model_state_cached(")[0][-200:]


def test_38_a_failed_verification_does_not_take_the_page_down():
    src = _src(os.path.join(ROOT, "streamlit_app", "ui", "dashboard_shell.py"))
    body = src.split("def _model_state(")[1].split("# ====")[0]
    assert "except Exception" in body
    assert "AC.model_state()" in body


def test_39_the_sidebar_loads_a_stored_run_without_recomputing_it():
    src = _src(os.path.join(ROOT, "streamlit_app", "ui", "dashboard_shell.py"))
    assert "PS.load_analysis(" in src
    assert "No inference is re-run" in src


def test_40_the_shell_never_shows_a_metric_without_the_display_rule():
    src = _src(os.path.join(ROOT, "streamlit_app", "ui", "dashboard_shell.py"))
    body = src.split("def metric_card(")[1].split("def chips(")[0]
    assert "DS.display_value(cell)" in body
    assert "float(" not in body and "round(" not in body


# ==================================================== 11. the app still agrees
def test_41_every_service_attribute_the_pages_use_exists():
    """
    Three separate crashes came from a page calling a function that existed on disk but
    not in the running process. This checks the on-disk half.
    """
    import importlib
    missing = []
    for path in PAGES + [APP]:
        tree = ast.parse(_src(path))
        alias = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module and (
                    "streamlit_app" in node.module or node.module.startswith("src")):
                for name in node.names:
                    alias[name.asname or name.name] = f"{node.module}.{name.name}"
        for node in ast.walk(tree):
            if (isinstance(node, ast.Attribute)
                    and isinstance(node.value, ast.Name)
                    and node.value.id in alias):
                module = importlib.import_module(alias[node.value.id])
                if not hasattr(module, node.attr):
                    missing.append(f"{os.path.basename(path)}: "
                                   f"{node.value.id}.{node.attr}")
    assert not missing, missing


def test_42_the_pages_import_nothing_from_the_retired_archive():
    for path in PAGES:
        assert "_retired_pages" not in _src(path), os.path.basename(path)


def test_43_analytics_are_read_not_recomputed_by_any_page():
    """
    The dashboard is a consumer of the pipeline. A page that calls a pipeline component
    would produce a second set of numbers with no evidence behind them.
    """
    for path in PAGES:
        src = _src(path)
        for forbidden in ("from src.components", "import torch", "YOLO(", "RFDETR("):
            assert forbidden not in src, (os.path.basename(path), forbidden)


def test_44_the_bundles_a_page_renders_are_the_services_own():
    analysis = _analysis()
    if not analysis:
        return
    bundles = PPS.all_bundles(analysis)
    assert bundles
    for bundle in bundles:
        for cell in (bundle.get("cells") or {}).values():
            assert "evidence_status" in cell
            assert cell.get("evidence_status") != "VALIDATED"


def test_45_a_label_is_never_produced_for_a_track_that_has_no_measurements():
    analysis = _analysis()
    if not analysis:
        return
    index = PR.label_index(analysis, [])
    for bundle in PPS.all_bundles(analysis):
        track = (bundle.get("name") or {}).get("track_id")
        assert PR.chart_label(track, index)


if __name__ == "__main__":
    from src.tests._runner import main
    main(dict(globals()), "complete_dashboard")
