"""
The unified AI Coach dashboard: an arrangement of what exists, and nothing new.

WHAT THIS MODULE GUARDS
    A summary page is the easiest place in a product to grow a second implementation. It
    needs "just the headline number", so somebody computes one; it needs "a short version
    of the comparison", so somebody phrases one. Then two screens disagree and neither is
    obviously wrong.

    So the tests here are mostly about what this page must NOT contain: no arithmetic on
    a measured value, no name resolution, no comparison sentence of its own, no second
    card implementation. It may only arrange.

WHAT IT MUST STILL SHOW
    The nine sections, in the brief's order, with the deep screens left intact behind
    them. A page that quietly replaced the Players screen would satisfy every "does it
    render" test and still be wrong.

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
from streamlit_app.services import measurement_quality as MQ               # noqa: E402
from streamlit_app.services import player_display_service as PDS           # noqa: E402
from streamlit_app.services import player_performance_service as PPS       # noqa: E402
from streamlit_app.services import report_service as RS                    # noqa: E402
from streamlit_app.dashboard.components import navigation as NAV           # noqa: E402
from streamlit_app.dashboard.pillars import coach_dashboard as CD          # noqa: E402
from streamlit_app.dashboard.pillars import plain_language as PL           # noqa: E402

DASH = os.path.join(ROOT, "streamlit_app", "dashboard")
APP = os.path.join(DASH, "app.py")
MODULE = os.path.join(DASH, "pillars", "coach_dashboard.py")

# The sections, in the order the CURRENT brief specifies.
#
# Reordered again by the coach-intelligence brief, whose §15 lays the page out as:
# insights second, then players, comparison, story, journey, heatmap, movement, the event
# summaries, recommendations, the chat and the limitations. Four sections were added
# (Match story, Player journey, Stroke summary, Rally summary, Coach recommendations).
#
# Three briefs have now specified three orders; the latest is the instruction in force.
# Every section previously asserted is still asserted here, so each change has been a
# reorder of the requirement rather than a relaxation of it.
SECTIONS = ("AI Badminton Coach", "Match summary", "AI Coach insights",
            "Player overview", "Player comparison", "Match story", "Player journey",
            "Court movement heatmap", "Movement insights", "Stroke summary",
            "Rally summary", "Smart review suggestions", "Available measurements",
            "Ask your AI Coach", "What this system does not measure")

# Never on the unified page: build identifiers and validator internals.
NEVER_SHOWN = ("digest", "quantization", "bundle_digest", "prompt_cells",
               "forbidden_claims", "could not be verified", "UNSUPPORTED_CLAIM",
               "MODEL_IDENTITY_MISMATCH")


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


def _apptest(section="overview", state=None):
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(APP, default_timeout=600)
    at.session_state[NAV.STATE_KEY] = section
    for key, value in (state or {}).items():
        at.session_state[key] = value
    at.run()
    return at


def _md(at):
    return [m.value for m in at.markdown
            if isinstance(m.value, str) and "dashboard.css" not in m.value]


def _captions(at):
    return [c.value for c in at.caption if isinstance(c.value, str)]


def _cell(value, status, unit="meters", card_key="movement_distance"):
    return {"metric_name": "m", "value": value, "unit": unit,
            "evidence_status": status, "evidence_id": "ev_x", "card_key": card_key,
            "label": "Movement Distance"}


def _bundle(cells=None, track="track_9"):
    return {"player_id": f"clip:{track}", "found": True,
            "name": {"track_id": track, "display": f"Track {track}"},
            "cells": cells or {}}


# ==================================================== 1. it is an arrangement
def test_01_the_unified_page_computes_no_analytic():
    """
    A summary page is where a second implementation grows. This one may arrange and
    nothing else, so any arithmetic on a measured value would be a second answer.
    """
    src = _src(MODULE)
    for forbidden in ("/ len(", "* 100", "mean(", "np.", "statistics.", "round(",
                      ":.2f", ":.1f"):
        assert forbidden not in src, forbidden


def test_02_the_only_counting_it_does_is_of_statuses():
    """
    The page counts cells that carry a value. It never adds measurements together.

    `sum(` is banned across the whole pillar layer, so the counting is written as
    `len([...])` over an `is_showable` filter — a form nobody has to read twice to tell a
    count from an addition.
    """
    src = _src(MODULE)
    assert "sum(" not in src, "the pillar layer bans sum(); count with len([...])"
    block = src.split("def match_overview(")[1].split("def player_overview(")[0]
    assert "len([c for c in cells if DS.is_showable(c)])" in block
    assert "len(cells)" in block


def test_03_it_resolves_no_player_name():
    src = _src(MODULE)
    for forbidden in ("PDS.resolve(", "PDS.resolve_all(", "PDS.resolve_player_labels(",
                      "chart_label("):
        assert forbidden not in src, forbidden
    assert 'ctx["labels"]' in src or 'ctx["tracks"]' in src


def test_04_it_phrases_no_comparison_of_its_own():
    """The natural way to write a comparison is to rank; only the engine's wording is safe."""
    src = _src(MODULE)
    block = src.split("def comparison(")[1].split("def ask(")[0]
    assert "CI.comparison_lines(" in block
    assert "difference" not in block, "the engine states the difference, not this page"
    for claim in ("better", "worse", "stronger", "outperformed"):
        assert claim not in block.lower(), claim


def test_05_it_reuses_the_player_card_rather_than_drawing_one():
    """A second card would eventually round a number differently."""
    src = _src(MODULE)
    block = src.split("def player_overview(")[1].split("def insight_cards(")[0]
    assert "PA.player_block(" in block
    assert "bd-stat" not in block, "the stat markup belongs to one component"


def test_06_it_reuses_the_existing_heatmap():
    src = _src(MODULE)
    block = src.split("def heatmap(")[1].split("def comparison(")[0]
    assert "CT.render(" in block
    for forbidden in ("Histogram2d", "add_shape", "court_points("):
        assert forbidden not in block, forbidden


def test_07_it_touches_no_pipeline():
    src = _src(MODULE)
    for forbidden in ("from src.components", "import torch", "cv2.", "YOLO(",
                      "RFDETR("):
        assert forbidden not in src, forbidden


# ==================================================== 2. the sections, in order
def test_08_every_section_renders():
    analysis = _analysis()
    if not analysis:
        return
    at = _apptest("overview", {"analysis": analysis})
    assert not at.exception, [str(e.value)[:200] for e in at.exception]
    blob = " ".join(_md(at))
    for section in SECTIONS:
        assert section in blob, section


def test_09_the_sections_appear_in_the_briefs_order():
    analysis = _analysis()
    if not analysis:
        return
    blob = " ".join(_md(_apptest("overview", {"analysis": analysis})))
    positions = [blob.index(section) for section in SECTIONS]
    assert positions == sorted(positions), list(zip(SECTIONS, positions))


def test_10_the_about_section_and_the_audit_trail_come_last():
    analysis = _analysis()
    if not analysis:
        return
    at = _apptest("overview", {"analysis": analysis})
    captions = " ".join(_captions(at))
    assert "Measurement quality" in " ".join(_md(at)) + captions
    assert "Track ID:" in captions, "the audit trail stays reachable"


def test_11_the_deep_screens_are_not_replaced():
    """
    A page that quietly replaced the Players screen would pass every render test and
    still be wrong. All six sections must still exist and still work.
    """
    analysis = _analysis()
    if not analysis:
        return
    for key in NAV.KEYS:
        at = _apptest(key, {"analysis": analysis})
        assert not at.exception, (key, [str(e.value)[:200] for e in at.exception])
    for name in ("performance", "players", "comparison", "analytics", "ai_coach"):
        assert os.path.isfile(os.path.join(DASH, "views", f"{name}.py")), name


def test_12_it_renders_with_no_analysis_and_offers_the_way_in():
    at = _apptest("overview")
    assert not at.exception
    assert len(at.get("file_uploader")) == 1


def test_13_a_video_with_no_players_says_so_rather_than_showing_empty_sections():
    src = _src(os.path.join(DASH, "pillars", "coach_dashboard.py"))
    block = src.split("def render(")[1]
    assert "ES.no_players()" in block
    assert block.index("ES.no_players()") < block.index("player_overview(")


# ==================================================== 3. the header
def test_14_the_header_states_players_metrics_model_and_status():
    analysis = _analysis()
    if not analysis:
        return
    blob = " ".join(_md(_apptest("overview", {"analysis": analysis})))
    # "Measurable metrics", not "Available measurements": this field lists which metric
    # TYPES this pipeline can produce, and the phrase now names the per-player
    # availability SECTION that §11 adds further down the page. Two different facts had
    # the same words, and the header's was the inaccurate one.
    for field in ("Players", "Measurable metrics", "Model", "Status"):
        assert field in blob, field
    assert AC.DECLARED_MODEL in blob


def test_15_the_header_shows_no_build_identifier():
    """A hash does not help a reader decide whether to trust a sentence."""
    analysis = _analysis()
    if not analysis:
        return
    at = _apptest("overview", {"analysis": analysis})
    header = [t for t in _md(at) if "AI Badminton Coach" in t]
    assert header
    for token in ("digest", "quantization", AC.DECLARED_DIGEST[:8]):
        assert token not in header[0], token


def test_16_the_available_measurements_line_is_a_presence_check():
    measured = _bundle({"movement_distance": _cell(19.5, "MEASURED")}, "track_1")
    missing = _bundle({"average_speed": _cell(None, "MISSING", "meters_per_second",
                                              "average_speed")}, "track_2")
    present = CD._available_metrics([measured, missing])
    assert PL.name("movement_distance") in present
    assert PL.name("average_speed") not in present


def test_17_no_screen_shows_a_validator_internal():
    analysis = _analysis()
    if not analysis:
        return
    at = _apptest("overview", {"analysis": analysis})
    blob = " ".join(_md(at) + _captions(at))
    for token in NEVER_SHOWN:
        assert token not in blob, token


# ==================================================== 4. the metric rules
def test_18_the_four_headline_metrics_are_the_ones_the_brief_names():
    assert CD.HEADLINE_METRICS == ("movement_distance", "average_speed",
                                   "court_coverage", "tracking_duration")


def test_19_missing_and_unavailable_stay_different_words():
    """
    A card has no room for a sentence, but it still must not collapse "the pipeline never
    measures this" into "we did not measure it here".
    """
    assert PL.short_absence("MISSING") == "Not measured"
    assert PL.short_absence("UNAVAILABLE") == "Not available in this analysis"
    assert PL.short_absence("MISSING") != PL.short_absence("UNAVAILABLE")


def test_20_no_short_absence_is_a_zero_or_a_status_code():
    for status, text in list(PL.SHORT_ABSENCE.items()) + [("_", PL.SHORT_ABSENCE_DEFAULT)]:
        assert "0" not in text, status
        assert text != status
        assert not text.isupper(), status


def test_21_a_missing_metric_is_never_rendered_as_zero():
    from streamlit_app.dashboard.pillars import player_analytics as PA
    html = PA.stat_row(_bundle({"movement_distance": _cell(None, "MISSING")}))
    assert "Not available" in html
    assert not re.search(r"bd-stat-v[^>]*>\s*0", html)


def test_22_a_measured_zero_is_still_shown():
    from streamlit_app.dashboard.pillars import player_analytics as PA
    assert "0" in PA.stat_row(_bundle({"movement_distance": _cell(0.0, "MEASURED")}))


# ==================================================== 5. insights
def test_23_the_insight_cards_use_the_engines_ranking_language():
    """
    "recorded the largest measured movement distance" is the sanctioned phrasing: it
    names a measurement, not a better player. Only the engine may produce it.
    """
    src = _src(MODULE)
    block = src.split("def insight_cards(")[1].split("def heatmap(")[0]
    assert "RS.quality_ranking(" in block
    assert "among_available_only=True" in block


def test_24_the_insight_cards_relabel_only_the_name():
    src = _src(MODULE)
    block = src.split("def insight_cards(")[1].split("def heatmap(")[0]
    assert "PDS.relabel_text(" in block
    for forbidden in ("replace(\"m\"", "format(", "round("):
        assert forbidden not in block, forbidden


def test_25_an_unrankable_metric_says_so_rather_than_showing_nothing():
    src = _src(MODULE)
    block = src.split("def insight_cards(")[1].split("def heatmap(")[0]
    assert "is not available for any track" in block


def test_26_the_ranking_carries_its_own_caveat():
    analysis = _analysis()
    if not analysis:
        return
    lines = RS.quality_ranking(PPS.all_bundles(analysis), "movement_distance",
                               among_available_only=True).get("lines") or []
    text = " ".join(lines).lower()
    if text:
        assert "does not represent overall player performance" in text \
            or "do not establish player skill" in text


# ==================================================== 6. heatmap
def test_27_the_heatmap_selector_uses_display_labels():
    src = _src(MODULE)
    block = src.split("def heatmap(")[1].split("def comparison(")[0]
    assert 'CT.player_filter(list(ctx["tracks"])' in block
    assert "track_id" in block, "the filter still resolves to a track"


def test_28_the_label_is_never_the_filter_key():
    src = _src(MODULE)
    block = src.split("def heatmap(")[1].split("def comparison(")[0]
    assert 'ctx["tracks"].get(who)' in block
    assert '(b.get("name") or {}).get("track_id") == track' in block


def test_29_the_heatmap_legend_gets_the_display_names():
    src = _src(MODULE)
    block = src.split("def heatmap(")[1].split("def comparison(")[0]
    assert "names=PLR.court_names(" in block


def test_30_the_heatmap_says_what_it_plots():
    analysis = _analysis()
    if not analysis:
        return
    captions = " ".join(_captions(_apptest("overview", {"analysis": analysis})))
    assert "Observed court positions only." in captions


# ==================================================== 7. comparison
def test_31_neither_side_of_the_comparison_is_chosen_for_you():
    assert CD.CHOOSE.startswith("Choose")
    src = _src(MODULE)
    block = src.split("def comparison(")[1].split("def ask(")[0]
    assert "[CHOOSE] + list(" in block
    assert "does not pick for you" in block


def test_32_the_same_player_twice_is_refused():
    src = _src(MODULE)
    block = src.split("def comparison(")[1].split("def ask(")[0]
    assert "if first == second:" in block


def test_33_a_missing_metric_is_not_compared_or_zeroed():
    """`metric_block` draws no bar for an absent side, and the engine states the case."""
    from streamlit_app.dashboard.components import comparison_card as CMP
    absent = CMP._bar("B", {"available": False, "raw_value": None, "status": "MISSING"},
                      19.5, "b")
    assert "bd-bar-fill" not in absent
    assert "Not available" in absent


def test_34_the_comparison_metrics_include_tracking_duration():
    assert "tracking_duration" in CD.COMPARE_METRICS


def test_35_the_rendered_comparison_never_ranks_the_players():
    analysis = _analysis()
    if not analysis:
        return
    tracks = [(b.get("name") or {}).get("track_id")
              for b in PPS.all_bundles(analysis)]
    if len(tracks) < 2:
        return
    at = _apptest("overview", {"analysis": analysis})
    blob = " ".join(_md(at)).lower()
    for claim in ("is better", "better player", "performed better", "more skilled",
                  "outplayed"):
        assert claim not in blob, claim


# ==================================================== 8. the chat
def test_36_the_chat_goes_through_the_existing_coach_chain():
    src = _src(MODULE)
    block = src.split("def ask(")[1].split("def about(")[0]
    assert "AC.coach(" in block
    for forbidden in ("build_prompt", "build_rewrite_prompt", "generate(",
                      "tokenizer"):
        assert forbidden not in block, forbidden


def test_37_the_chat_renders_whatever_the_service_returns():
    """
    The ANSWER is the same on every path. No branch here inspects the validator.

    `model_used` is now read, and is deliberately not banned: the current brief asks for
    an "AI-Rephrased" badge, and that flag says whether a rewrite was used — not whether
    one failed. It changes a caption, never the sentences. The failure this test exists
    to prevent is a reader being shown a verification error INSTEAD of an answer that
    already existed, so what stays banned is the validator's own vocabulary.
    """
    src = _src(MODULE)
    block = src.split("def ask(")[1].split("def about(")[0]
    for token in ("validation", "rejected_text", "safe_to_display",
                  "VALIDATION_FAILED", "could not be verified"):
        assert token not in block, token
    assert 'response.get("sentences")' in block

    # The sentences are rendered by a call that does not mention the flag, and they are
    # rendered BEFORE the badge is even computed.
    answer = block.split("CI.card(\"🤖\"")[1].split(")\n")[0]
    assert "model_used" not in answer, "the badge must not gate the answer"
    assert block.index("CI.card(\"🤖\"") < block.index('response.get("model_used")')


def test_38_only_the_declared_model_is_named():
    src = _src(MODULE).lower()
    for other in ("llama", "mistral", "gpt-", "phi-", "gemma"):
        assert other not in src, other
    assert "AC.DECLARED_MODEL" in _src(MODULE)


def test_39_an_absent_model_leaves_the_page_working():
    src = _src(MODULE)
    block = src.split("def header(")[1].split("# ====")[0]
    assert "MODEL NOT INSTALLED" in block
    assert "computed, not generated" in block


def test_40_the_chat_passes_the_label_with_its_track():
    """
    The model sees the name; grounding keeps the track.

    The players list is now built from the reference resolution rather than from the
    dropdown, so the assertion moved with it — the pairing is what matters, not where it
    is constructed.

    The question passed is now `effective`, not `question`: a follow-up like "what about
    his movement?" is expanded to name the player BEFORE the model sees it, so the model
    is never handed a pronoun it would have to resolve itself.
    """
    src = _src(MODULE)
    block = src.split("def ask(")[1].split("def about(")[0]
    assert '"label": ctx["labels"].get(' in block
    assert '"track_id": (b.get("name") or {}).get("track_id")' in block
    assert "AC.coach(effective, players," in block


# ==================================================== 9. quality and disclosure
def test_41_the_quality_state_is_reported_not_graded():
    src = _src(MODULE)
    block = src.split("def quality_note(")[1].split("# ====")[0]
    assert 'policy["mode"]' in block
    for band in ("LOW", "MEDIUM", "HIGH"):
        assert f'"{band}"' not in block, band


def test_42_the_policy_is_still_the_services_own():
    assert MQ.policy_state()["mode"] == "DIAGNOSTIC_ONLY"


def test_43_the_about_section_says_what_the_numbers_do_not_mean():
    text = " ".join(CD.ABOUT).lower()
    assert "not a zero" in text
    assert "do not independently establish" in text
    for word in ("skill", "fitness", "tactics"):
        assert word in text, word


def test_44_the_about_section_shows_no_identifier():
    for line in CD.ABOUT:
        assert "ev_" not in line
        assert "track_" not in line


def test_45_the_audit_trail_is_collapsed_and_complete():
    src = _src(MODULE)
    assert "PLR.advanced_details(" in src
    layout = _src(os.path.join(DASH, "pillars", "pillar_layout.py"))
    assert "expanded=False" in layout.split("def advanced_details(")[1]


# ==================================================== 10. labels and isolation
def test_46_no_track_id_reaches_the_unified_page():
    analysis = _analysis()
    if not analysis:
        return
    at = _apptest("overview", {"analysis": analysis})
    for text in _md(at):
        assert "Track track_" not in text, text[:120]
    for text in _captions(at):
        if "Track ID:" in text:
            continue
        assert "Track track_" not in text, text[:120]


def test_47_the_page_reads_the_central_label_map():
    src = _src(MODULE)
    assert 'ctx["labels"]' in src
    assert 'ctx["player_labels"]' in src


def test_48_an_assigned_name_reaches_the_unified_page():
    analysis = _analysis()
    if not analysis:
        return
    tracks = [(b.get("name") or {}).get("track_id")
              for b in PPS.all_bundles(analysis)]
    for track in tracks:
        PDS.clear_name(analysis, track)
    try:
        PDS.assign_name(analysis, tracks[0], "Aarav")
        blob = " ".join(_md(_apptest("overview", {"analysis": analysis})))
        assert "Aarav" in blob
    finally:
        for track in tracks:
            PDS.clear_name(analysis, track)


def test_49_a_name_from_another_video_does_not_appear():
    analysis = _analysis()
    if not analysis:
        return
    other = {"session_id": "someone_elses", "video": "C:/x/other_video.mp4",
             "players": []}
    PDS.clear_name(other, "track_1")
    try:
        PDS.assign_name(other, "track_1", "Contaminant")
        blob = " ".join(_md(_apptest("overview", {"analysis": analysis})))
        assert "Contaminant" not in blob
    finally:
        PDS.clear_name(other, "track_1")


# ==================================================== 11. analytics untouched
def test_50_rendering_the_page_changes_no_measurement():
    analysis = _analysis()
    if not analysis:
        return
    before = json.dumps([b.get("cells") for b in PPS.all_bundles(analysis)],
                        sort_keys=True, default=str)
    _apptest("overview", {"analysis": analysis})
    after = json.dumps([b.get("cells") for b in PPS.all_bundles(analysis)],
                       sort_keys=True, default=str)
    assert before == after


def test_51_the_page_renders_the_services_own_bundles():
    analysis = _analysis()
    if not analysis:
        return
    from streamlit_app.dashboard import state as ST
    assert ST.context(analysis)["bundles"] == PPS.all_bundles(analysis)


def test_52_the_evidence_layer_is_unchanged():
    analysis = _analysis()
    if not analysis:
        return
    for bundle in PPS.all_bundles(analysis):
        assert (bundle.get("name") or {}).get("track_id", "").startswith("track_")
        for cell in (bundle.get("cells") or {}).values():
            assert str(cell.get("evidence_id", "")).startswith("ev_")
            assert cell.get("evidence_status") != "VALIDATED"


if __name__ == "__main__":
    from src.tests._runner import main
    main(dict(globals()), "coach_dashboard_unified")
