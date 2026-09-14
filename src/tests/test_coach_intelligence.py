"""
The AI Coach intelligence layer: measurements described, never converted into ability.

THE ONE LINE THIS MODULE POLICES
    A measurement may be DESCRIBED. It may not become a claim about a person.

    "Aarav recorded 29.08 m of measured movement" says what the system computed.
    "Aarav moves well" infers a quality of a human being from that number, and nothing in
    this pipeline measures a quality of a human being. The second sentence is more useful
    to read, impossible to check, and one word away from the first — which is why the
    vocabulary is asserted rather than trusted.

WHY SO MANY TESTS ARE ABOUT ABSENCE
    The failures here are things that must NOT appear: a ranking that is not the sanctioned
    one, a zero standing in for a missing measurement, a preference inferred from position
    samples, a track id on a coaching screen. Each is invisible once rendered — it looks
    like a normal, confident line of a report.

Additive. No existing test or assertion is modified by this module.
"""
from __future__ import annotations

import ast
import glob
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from streamlit_app.services import coach_intelligence as CINT              # noqa: E402
from streamlit_app.services import measurement_quality as MQ               # noqa: E402
from streamlit_app.services import player_display_service as PDS           # noqa: E402
from streamlit_app.services import player_performance_service as PPS       # noqa: E402
from streamlit_app.services import player_reference_resolver as PRR        # noqa: E402
from streamlit_app.services import pipeline_service as PS                  # noqa: E402
from streamlit_app.services import report_service as RS                    # noqa: E402
from streamlit_app.services import visual_descriptor as VD                 # noqa: E402
from streamlit_app.services.ai_coach import response_validator as RV       # noqa: E402
from streamlit_app.dashboard.components import navigation as NAV           # noqa: E402

APP_DIR = os.path.join(ROOT, "streamlit_app")
DASH = os.path.join(APP_DIR, "dashboard")
APP = os.path.join(DASH, "app.py")
SERVICE = os.path.join(APP_DIR, "services", "coach_intelligence.py")
MODULE = os.path.join(DASH, "pillars", "coach_dashboard.py")

CLIP = "eeee5555"
VIDEO_A = {"session_id": "ci_a", "video": f"C:/clips/{CLIP}.mp4", "players": []}
VIDEO_B = {"session_id": "ci_b", "video": "C:/clips/ffff6666.mp4", "players": []}
TRACKS = ["track_1", "track_2", "track_3", "track_4"]

# The sections in the order the CURRENT brief specifies.
#
# Reordered by the coach-intelligence brief (§15): insights move to second, the event
# summaries and recommendations follow the movement section, and Match story, Player
# journey, Stroke summary, Rally summary and Coach recommendations were added.
#
# Every section this module previously asserted is still asserted, so this is a reorder
# of the requirement rather than a relaxation of it.
SECTIONS = ("AI Badminton Coach", "Match summary", "AI Coach insights",
            "Player overview", "Player comparison", "Match story", "Player journey",
            "Court movement heatmap", "Movement insights", "Stroke summary",
            "Rally summary", "Smart review suggestions", "Available measurements",
            "Ask your AI Coach", "What this system does not measure")


def _src(path):
    with io.open(path, encoding="utf-8") as handle:
        return handle.read()


def _code_only(path):
    """Source with docstrings and comments stripped. Prose is not a claim."""
    text = _src(path)
    spans = []
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) \
                and isinstance(node.value.value, str):
            spans.append((node.lineno, node.end_lineno))
    keep = [line for number, line in enumerate(text.splitlines(), 1)
            if not any(start <= number <= end for start, end in spans)]
    return "\n".join(line for line in keep if not line.strip().startswith("#"))


def _analysis():
    best = None
    for path in sorted(glob.glob(os.path.join(ROOT, "outputs", "analysis", "*.json"))):
        with io.open(path, encoding="utf-8") as handle:
            data = json.load(handle)
        if data.get("declared_sport") == "badminton" and data.get("players"):
            best = data
    return best


def _clean(analysis, tracks=TRACKS):
    for track in tracks:
        PDS.clear_name(analysis, track)


def _name(analysis, track, name):
    """Assign a name and require the write to have happened."""
    result = PDS.assign_name(analysis, track, name)
    assert result["saved"], f"the names file could not be written: {result}"
    return result


def _labels(analysis=None, tracks=TRACKS):
    return PDS.resolve_all(analysis or VIDEO_A, tracks)


def _cell(value, status="MEASURED", unit="meters", evidence="ev_x"):
    return {"value": value, "unit": unit, "evidence_status": status,
            "evidence_id": evidence}


def _bundle(cells, track="track_1", display="Track 1"):
    return {"name": {"track_id": track, "display": display}, "cells": dict(cells)}


def _position(depth="BACK", side="AMBIGUOUS", samples=57):
    """A `describe_position` result, in the shape the descriptor service returns."""
    return {
        "depth": {"position": depth, "samples": samples,
                  "fractions": {"FRONT": 0.0, "BACK": 1.0, "CENTER": 0.0}},
        "side": {"position": side, "samples": samples,
                 "fractions": {"LEFT": 0.03, "RIGHT": 0.40, "CENTER": 0.56}},
        "samples": samples,
        "not_a_habit": VD.NOT_A_HABIT,
    }


def _apptest(section="overview", state=None):
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(APP, default_timeout=900)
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


def _all_text(at):
    return " ".join(_md(at) + _captions(at))


# ============================================================ 1. PLAYER RESOLUTION
def test_01_the_insight_layer_never_resolves_a_player_itself():
    """
    It is handed a label. Working out who was meant belongs to one module, and a second
    answer here would let the coaching answer name a different player from the card
    above it.
    """
    code = _code_only(SERVICE)
    for bypass in ("resolve_player_reference", "VD.resolve(", "PR.resolve(",
                   "player_reference"):
        assert bypass not in code, bypass


def test_02_a_user_entered_name_reaches_the_insight_sentences():
    bundle = _bundle({"movement_distance": _cell(29.0752)})
    out = CINT.player_insights(bundle, "Aarav", _position())
    assert "Aarav" in out["summary"][0]
    assert "29.08" in out["summary"][0]


def test_03_a_default_player_label_resolves_through_the_central_resolver():
    out = PRR.resolve("How did Player 3 perform?", VIDEO_A,
                      player_labels=_labels(VIDEO_A))
    assert out["status"] == PRR.RESOLVED
    assert out["references"][0]["resolved_by"] == PRR.DEFAULT_PLAYER_LABEL


def test_04_a_track_id_reference_resolves_but_never_becomes_the_label():
    labels = _labels(VIDEO_A)
    out = PRR.resolve_player_reference("track_2", VIDEO_A, labels)
    assert out["status"] == PRR.RESOLVED and out["track_id"] == "track_2"
    assert not str(out["label"]).lower().startswith("track")


def test_05_duplicate_names_are_ambiguous_not_guessed():
    _clean(VIDEO_A)
    try:
        _name(VIDEO_A, "track_1", "Aarav")
        _name(VIDEO_A, "track_3", "Aarav")
        out = PRR.resolve("How did Aarav perform?", VIDEO_A,
                          player_labels=_labels(VIDEO_A))
        assert out["status"] == PRR.AMBIGUOUS
        assert out["player_ids"] == []
    finally:
        _clean(VIDEO_A)


def test_06_an_ambiguous_appearance_is_not_resolved():
    def record(track, shirt):
        return {"video_id": CLIP, "track_id": str(track),
                "scoped_track_id": f"{CLIP}:{track}",
                "attributes": {
                    "shirt_color": {"value": shirt, "status": "MEASURED",
                                    "evidence_id": "e", "observations": 30},
                    "shorts_color": {"value": "BLACK", "status": "MEASURED",
                                     "evidence_id": "e", "observations": 30},
                    "shoe_color": {"value": None, "status": "AMBIGUOUS",
                                   "evidence_id": "e", "observations": 0},
                    "jersey_number": {"value": None, "status": "UNAVAILABLE",
                                      "evidence_id": "e", "observations": 0}},
                "crops": [{"frame_index": 10, "crop_digest": "d", "quality": "GOOD"}],
                "appearance_vector": [0.1] * 432,
                "appearance": {"embedding_dimension": 432},
                "identity_status": "APPEARANCE_RESOLVED"}
    two_yellow = [record(1, "YELLOW"), record(2, "YELLOW"), record(3, "BLACK"),
                  record(4, "RED")]
    out = PRR.resolve_player_reference("the yellow player", VIDEO_A,
                                       _labels(VIDEO_A), two_yellow)
    assert out["status"] == PRR.AMBIGUOUS
    assert out["track_id"] is None


def test_07_a_name_does_not_cross_videos():
    _clean(VIDEO_A)
    _clean(VIDEO_B)
    try:
        _name(VIDEO_A, "track_1", "Aarav")
        out = PRR.resolve("How did Aarav perform?", VIDEO_B,
                          player_labels=_labels(VIDEO_B))
        assert out["status"] != PRR.RESOLVED
    finally:
        _clean(VIDEO_A)
        _clean(VIDEO_B)


# ============================================================ 2. MOVEMENT
def test_08_a_measured_value_is_reported_with_its_unit():
    cards = CINT.movement_cards(_bundle({"movement_distance": _cell(29.0752)}),
                                "Aarav", ("movement_distance",))
    assert cards[0]["status"] == "MEASURED"
    assert cards[0]["value"] == "29.08 m"
    assert cards[0]["value_bearing"] is True
    assert "29.08" in cards[0]["explanation"]


def test_09_a_measured_zero_is_shown_as_zero():
    """
    A player who did not move recorded zero. That is a measurement, and hiding it would
    be as wrong as inventing one.
    """
    cards = CINT.movement_cards(_bundle({"movement_distance": _cell(0.0)}),
                                "Aarav", ("movement_distance",))
    assert cards[0]["status"] == "MEASURED"
    assert "0" in cards[0]["value"]
    assert cards[0]["value_bearing"] is True


def test_10_a_missing_metric_is_never_rendered_as_zero():
    cards = CINT.movement_cards(
        _bundle({"movement_distance": _cell(None, "MISSING")}), "Aarav",
        ("movement_distance",))
    assert cards[0]["status"] == "MISSING"
    assert cards[0]["value_bearing"] is False
    assert "0" not in cards[0]["value"], cards[0]["value"]
    assert "not" in cards[0]["explanation"].lower()


def test_11_unavailable_and_missing_stay_different():
    """
    MISSING was not produced for this video. UNAVAILABLE is not measured by the pipeline
    at all. Collapsing them tells a reader to go looking for data that cannot exist.
    """
    missing = CINT.movement_cards(
        _bundle({"movement_distance": _cell(None, "MISSING")}), "A",
        ("movement_distance",))[0]
    unavailable = CINT.movement_cards(
        _bundle({"movement_distance": _cell(None, "UNAVAILABLE")}), "A",
        ("movement_distance",))[0]
    assert missing["status"] != unavailable["status"]
    assert missing["explanation"] != unavailable["explanation"]
    for card in (missing, unavailable):
        assert card["value_bearing"] is False


def test_12_a_metric_that_was_not_measured_still_gets_a_card():
    cards = CINT.movement_cards(_bundle({}), "Aarav")
    assert len(cards) == len(CINT.MOVEMENT_METRICS)
    assert all(card["value_bearing"] is False for card in cards)


def test_13_the_movement_metrics_are_a_closed_list():
    assert CINT.MOVEMENT_METRICS == ("movement_distance", "average_speed",
                                     "maximum_speed", "tracking_duration",
                                     "court_coverage")


# ============================================================ 3. COMPARISON
def test_14_both_metrics_available_produces_the_engines_own_sentence():
    analysis = _analysis()
    if not analysis:
        return
    bundles = PPS.all_bundles(analysis)
    if len(bundles) < 2:
        return
    report = RS.comparison(bundles[0], bundles[1])
    cards = CINT.comparison_cards(report, "Aarav", "Veer", bundles[0], bundles[1])
    measured = [c for c in cards if c["status"] == "MEASURED"]
    assert measured
    engine = " ".join(str(r.get("sentence") or "") for r in report["rows"])
    for card in measured:
        body = card["explanation"].replace("Aarav", "").replace("Veer", "")
        stem = body.split(" recorded ")[-1][:40]
        assert stem in engine.replace(report["player_a"], "").replace(
            report["player_b"], ""), card["explanation"]


def test_15_an_equal_row_is_not_reported_as_unavailable():
    """
    EQUAL means both sides were measured and match. Reading it as "not both measured"
    reported four measured metrics as missing for both players — the opposite of true,
    with the values visible on the same screen.
    """
    analysis = _analysis()
    if not analysis:
        return
    bundles = PPS.all_bundles(analysis)
    if len(bundles) < 2:
        return
    report = RS.comparison(bundles[0], bundles[1])
    equal = [r for r in report["rows"] if r.get("case") == "EQUAL"]
    if not equal:
        return
    cards = CINT.comparison_cards(report, "Aarav", "Veer", bundles[0], bundles[1])
    by_key = {c["card_key"]: c for c in cards}
    for row in equal:
        card = by_key[row["card_key"]]
        assert card["status"] == "MEASURED", card
        assert "not available" not in card["explanation"].lower()


def test_16_one_missing_metric_names_which_player_is_missing_it():
    report = {
        "player_a": "Track 1", "player_b": "Track 2", "summary": [],
        "rows": [{"card_key": "movement_distance", "key": "movement_distance",
                  "case": "ONE_MEASURED", "sentence": "",
                  "a": {"available": True}, "b": {"available": False}}],
    }
    card = CINT.comparison_cards(report, "Aarav", "Veer")[0]
    assert card["comparable"] is False
    assert "Aarav" in card["explanation"] and "Veer" in card["explanation"]
    assert "complete comparison cannot be made" in card["explanation"]


def test_17_neither_measured_says_so_without_naming_a_winner():
    report = {
        "player_a": "Track 1", "player_b": "Track 2", "summary": [],
        "rows": [{"card_key": "movement_distance", "key": "movement_distance",
                  "case": "NEITHER_MEASURED", "sentence": "",
                  "a": {"available": False}, "b": {"available": False}}],
    }
    card = CINT.comparison_cards(report, "Aarav", "Veer")[0]
    assert "either player" in card["explanation"]
    for word in CINT.ABILITY_WORDS:
        assert word not in card["explanation"].lower(), word


def test_18_a_not_comparable_metric_is_not_compared():
    """
    Two numbers in the same unit measured under different conditions still do not
    compare, and the comparability engine is the thing that knows the difference.
    """
    code = _code_only(SERVICE)
    assert "CP.compare(" in code
    assert "NOT_COMPARABLE" in code


def test_19_the_policy_is_reported_not_translated_into_a_band():
    note = CINT.quality_note()
    assert note["mode"] == MQ.policy_state()["mode"]
    if note["mode"] == "DIAGNOSTIC_ONLY":
        assert note["message"] == ("Measurement quality thresholds are not currently "
                                   "locked.")
        assert note["bands_available"] is False
    code = _code_only(SERVICE)
    for band in ('"HIGH"', '"MEDIUM"', '"LOW"'):
        assert band not in code, band


def test_20_policy_not_locked_is_the_current_state():
    policy = MQ.policy_state()
    assert policy["policy_status"] == "POLICY_NOT_LOCKED"
    assert policy["locked"] is False
    assert CINT.quality_note()["bands_available"] is False


# ============================================================ 4. COURT INSIGHTS
def test_21_a_back_court_position_is_described_as_observed():
    line = CINT.court_position_sentence(_position(depth="BACK"), "Aarav")
    assert "back-court" in line
    assert "observed" in line
    assert "Aarav" in line


def test_22_a_front_court_position_is_described():
    line = CINT.court_position_sentence(_position(depth="FRONT"), "Aarav")
    assert "front-court" in line


def test_23_a_left_side_position_is_described():
    line = CINT.court_position_sentence(_position(depth="AMBIGUOUS", side="LEFT"),
                                        "Aarav")
    assert "left" in line


def test_24_a_right_side_position_is_described():
    line = CINT.court_position_sentence(_position(depth="AMBIGUOUS", side="RIGHT"),
                                        "Aarav")
    assert "right" in line


def test_25_a_mid_court_position_is_described():
    line = CINT.court_position_sentence(_position(depth="CENTER"), "Aarav")
    assert "mid-court" in line


def test_26_no_court_data_says_so_rather_than_naming_an_area():
    for empty in (None, {}, {"samples": 0}):
        line = CINT.court_position_sentence(empty, "Aarav")
        assert "No measured court positions" in line
        for region in ("back-court", "front-court", "mid-court"):
            assert region not in line


def test_27_an_ambiguous_position_names_no_area():
    line = CINT.court_position_sentence(
        _position(depth="AMBIGUOUS", side="AMBIGUOUS"), "Aarav")
    assert "without settling on one area" in line
    assert "back-court" not in line


def test_28_a_court_insight_is_never_a_preference():
    """
    "Aarav prefers the back court" claims a disposition that outlives the footage, from
    57 samples in one video. "Most tracked positions were observed in the back-court
    area" says what happened. Only the second is checkable, and only the first would
    change a training plan.
    """
    card = CINT.court_position_card(_position(depth="BACK"), "Aarav")
    text = (card["explanation"] + " " + card["value"]).lower()
    for word in ("prefers", "likes", "favours", "favors", "tends to", "usually",
                 "habit", "chooses"):
        assert word not in text, word
    assert "not a claim about where the player usually stands" in card["not_a_preference"]
    assert card["not_a_habit"] == VD.NOT_A_HABIT


def test_29_the_court_sentence_reports_the_sample_count():
    line = CINT.court_position_sentence(_position(samples=57), "Aarav")
    assert "57" in line


def test_30_the_named_regions_are_a_closed_vocabulary():
    assert set(CINT.COURT_REGIONS.values()) == {"front-court", "back-court",
                                                "mid-court", "left", "right"}


# ============================================================ 5. LLM LAYER
def test_31_a_valid_rewrite_is_accepted():
    out = RV.validate_rewrite(
        "Aarav recorded 29.08 m of measured movement in this video.",
        {"values": ["29.08 m"]}, ["Aarav"])
    assert out["ok"] is True
    assert out["failures"] == []


def test_32_an_invented_metric_is_rejected():
    out = RV.validate_rewrite("Aarav recorded 29.08 m and played 14 smashes.",
                              {"values": ["29.08 m"]}, ["Aarav"])
    assert out["ok"] is False
    assert "ADDED_NUMBER" in out["failures"]


def test_33_a_changed_number_is_rejected():
    out = RV.validate_rewrite("Aarav recorded 39.08 m of measured movement.",
                              {"values": ["29.08 m"]}, ["Aarav"])
    assert out["ok"] is False
    assert "ADDED_NUMBER" in out["failures"] or "DROPPED_NUMBER" in out["failures"]


def test_34_a_changed_unit_is_rejected():
    out = RV.validate_rewrite("Aarav recorded 29.08 km of measured movement.",
                              {"values": ["29.08 m"]}, ["Aarav"])
    assert out["ok"] is False
    assert "UNIT_CHANGED" in out["failures"]


def test_35_an_ability_claim_is_rejected():
    out = RV.validate_rewrite("Aarav recorded 29.08 m and is the fitter player.",
                              {"values": ["29.08 m"]}, ["Aarav"])
    assert out["ok"] is False
    assert "PROHIBITED_CLAIM" in out["failures"]


def test_36_a_ranking_claim_is_rejected():
    out = RV.validate_rewrite(
        "Aarav recorded 29.08 m and performed better than Veer.",
        {"values": ["29.08 m"]}, ["Aarav", "Veer"])
    assert out["ok"] is False
    assert "PROHIBITED_CLAIM" in out["failures"]


def test_37_the_deterministic_answer_exists_before_any_model_runs():
    """
    The chain is measurements → deterministic → optional rewrite. The insight layer
    imports no model, so the answer cannot depend on one being present.
    """
    code = _src(SERVICE)
    for banned in ("llm_service", "transformers", "torch", "narration_service"):
        assert banned not in code, banned


def test_38_an_absent_model_leaves_every_insight_working():
    analysis = _analysis()
    if not analysis:
        return
    bundles = PPS.all_bundles(analysis)
    out = CINT.player_insights(bundles[0], "Aarav", None)
    assert out["summary"][0]
    assert out["cards"]


def test_39_no_screen_shows_a_verification_error():
    at = _apptest("overview", {"analysis": _analysis()})
    text = _all_text(at).lower()
    for phrase in ("could not be verified", "validation failed",
                   "model_identity_mismatch", "prohibited_claim"):
        assert phrase not in text, phrase


def test_40_the_limitation_sentences_are_denials_and_are_not_model_output():
    """
    §14: the claim guard must not reject these. It never sees them — the guard runs on a
    model REWRITE only, and these are authored by this service and rendered as written.

    That is the architectural answer rather than a weakened guard: a guard taught to
    accept "this has not been validated" would also accept a model writing it.
    """
    code = _code_only(os.path.join(APP_DIR, "services", "ai_coach",
                                   "response_validator.py"))
    guarded = code.split("def validate_rewrite(")[1].split("\ndef ")[0]
    assert "GUARD.check(rewrite)" in guarded, "the guard checks the rewrite"
    assert "coach_intelligence" not in code, "it never sees this service's own text"
    assert "not been validated against independent human ground truth" in " ".join(
        CINT.LIMITATIONS)


# ============================================================ 6. HEATMAP
def test_41_the_heatmap_selector_shows_display_labels():
    analysis = _analysis()
    if not analysis:
        return
    tracks = [(b.get("name") or {}).get("track_id") for b in PPS.all_bundles(analysis)]
    _clean(analysis, tracks)
    try:
        _name(analysis, tracks[0], "Aarav")
        at = _apptest("overview", {"analysis": analysis})
        options = " ".join(str(s.options) for s in at.selectbox)
        assert "Aarav" in options
        assert "track_" not in options
    finally:
        _clean(analysis, tracks)


def test_42_the_heatmap_filters_by_track_never_by_label():
    code = _code_only(MODULE)
    block = code.split("def heatmap(")[1].split("\ndef ")[0]
    assert 'ctx["tracks"].get(who)' in block
    assert "track_id\") == track" in block


def test_43_only_one_heatmap_implementation_exists():
    code = _code_only(MODULE)
    for own in ("Histogram2d", "add_shape", "go.Figure"):
        assert own not in code, own
    assert "CT.render(" in code


def test_44_no_track_id_appears_outside_the_advanced_drawer():
    analysis = _analysis()
    if not analysis:
        return
    at = _apptest("overview", {"analysis": analysis})
    leaked = [t for t in _md(at) + _captions(at)
              if "track_" in t.lower() and not t.startswith("Track ID:")]
    assert not leaked, leaked


def test_45_the_track_id_is_reachable_in_advanced_details():
    analysis = _analysis()
    if not analysis:
        return
    at = _apptest("overview", {"analysis": analysis})
    captions = " ".join(_captions(at))
    for field in ("Player Label:", "Label Source:", "Track ID:", "Analysis ID:"):
        assert field in captions, field


# ============================================================ 7. SECTIONS
def test_46_the_sections_render_in_the_specified_order():
    analysis = _analysis()
    if not analysis:
        return
    blob = " ".join(_md(_apptest("overview", {"analysis": analysis})))
    positions = []
    for section in SECTIONS:
        assert section in blob, section
        positions.append(blob.index(section))
    assert positions == sorted(positions), list(zip(SECTIONS, positions))


def test_47_the_data_limitations_section_states_every_denial():
    analysis = _analysis()
    if not analysis:
        return
    text = _all_text(_apptest("overview", {"analysis": analysis}))
    for line in CINT.LIMITATIONS:
        assert line in text, line


def test_48_the_match_overview_counts_and_claims_nothing_else():
    analysis = _analysis()
    if not analysis:
        return
    bundles = PPS.all_bundles(analysis)
    overview = CINT.match_overview(analysis, bundles,
                                   PS.frame_records(analysis.get("session_id")))
    assert overview["players_tracked"] == len(bundles)
    assert "tracked in this video" in overview["sentence"]
    assert "Score" not in overview["sentence"]
    for invented in ("score", "winner", "rally", "set", "point"):
        assert invented not in overview["sentence"].lower(), invented


def test_49_the_dashboard_never_invents_a_match_event():
    text = _all_text(_apptest("overview", {"analysis": _analysis()})).lower()
    for claim in ("final score", "won the match", "winner:", "rallies won",
                  "match result"):
        assert claim not in text, claim


# ============================================================ 8. NO ABILITY CLAIMS
def test_50_no_insight_sentence_contains_an_ability_word():
    analysis = _analysis()
    if not analysis:
        return
    bundles = PPS.all_bundles(analysis)
    frames = PS.frame_records(analysis.get("session_id"))
    points = VD.points_by_track(frames, bundles)
    for bundle in bundles:
        track = (bundle.get("name") or {}).get("track_id")
        out = CINT.player_insights(
            bundle, "Aarav", VD.describe_position(points.get(track) or []))
        body = " ".join(out["summary"] + [c["explanation"] for c in out["cards"]])
        for word in CINT.ABILITY_WORDS:
            assert word not in body.lower(), (word, body[:160])


def test_51_the_service_composes_no_comparative_of_its_own():
    """
    Scanned with the ABILITY_WORDS list itself excluded.

    That tuple is the ban, written down. Its presence in the source is the opposite of a
    violation, and a check that cannot tell the rule from a breach of it fails on the one
    line most responsible for the rule holding.
    """
    code = _code_only(SERVICE)
    head, _, tail = code.partition("ABILITY_WORDS = (")
    outside = head + tail.partition(")")[2]
    for word in ("better", "worse", "stronger", "weaker", "fitter", "superior"):
        assert f'"{word}' not in outside and f"'{word}" not in outside, word
    # And the list is still there, still complete.
    assert {"better", "worse", "stronger", "weaker"} <= set(CINT.ABILITY_WORDS)


def test_52_the_rendered_page_carries_no_ability_claim():
    analysis = _analysis()
    if not analysis:
        return
    text = _all_text(_apptest("overview", {"analysis": analysis})).lower()
    for phrase in ("better player", "stronger player", "weaker player",
                   "fitter player", "more skilled", "performed better",
                   "prefers the back", "prefers the front"):
        assert phrase not in text, phrase


def test_53_ranking_uses_the_sanctioned_engine_wording_only():
    analysis = _analysis()
    if not analysis:
        return
    bundles = PPS.all_bundles(analysis)
    out = CINT.highest(bundles, "movement_distance")
    assert out["sentences"], "the ranking engine produced no sentence"
    joined = " ".join(out["sentences"])
    assert "does not represent overall player performance" in joined
    code = _code_only(SERVICE)
    assert "RS.quality_ranking(" in code


def test_54_the_ranking_carries_its_exclusions():
    analysis = _analysis()
    if not analysis:
        return
    bundles = PPS.all_bundles(analysis)
    ranking = CINT.highest(bundles, "movement_distance")["ranking"]
    excluded = [line for line in ranking.get("lines") or [] if "Excluded" in line]
    if ranking.get("subset_only"):
        assert excluded, "a partial ranking must say who it left out"


# ============================================================ 9. QUESTION INTENT
def test_55_a_ranking_question_is_recognised():
    for question in ("Who recorded the highest measured movement distance?",
                     "Which player recorded the most measured movement?"):
        assert CINT.question_intent(question) == CINT.RANKING, question


def test_56_a_court_question_is_recognised():
    assert CINT.question_intent(
        "Where was Aarav mostly observed on the court?") == CINT.COURT_POSITION


def test_57_a_plain_question_has_no_special_intent():
    assert CINT.question_intent("What can you tell me about this video?") is None


def test_58_the_intent_never_decides_which_player_was_meant():
    """
    "Who did they mean" and "what did they ask for" are different questions. A module
    answering both would make a change to one silently alter the other.
    """
    code = _code_only(SERVICE)
    block = code.split("def question_intent(")[1].split("\ndef ")[0]
    for token in ("track_id", "player_labels", "label"):
        assert token not in block, token


def test_59_the_ranking_branch_calls_no_model():
    code = _src(MODULE)
    block = code.split("if intent == CINT.RANKING")[1].split("with st.spinner")[0]
    assert "AC.coach(" not in block
    assert "CINT.highest(" in block


# ============================================================ 10. NOTHING RECALCULATED
def test_60_the_insight_layer_does_no_arithmetic():
    """
    It arranges. Every number it shows was computed elsewhere and formatted by the
    display layer, which is what lets a reader trust the figure on a card is the figure
    in the evidence.
    """
    tree = ast.parse(_src(SERVICE))
    for node in ast.walk(tree):
        if isinstance(node, ast.BinOp) and isinstance(
                node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow, ast.Mod)):
            # String building with + is not arithmetic on a measurement.
            operands = (node.left, node.right)
            if any(isinstance(o, ast.Constant) and isinstance(o.value, str)
                   for o in operands):
                continue
            if isinstance(node.op, ast.Add) and all(
                    isinstance(o, (ast.List, ast.Name)) for o in operands):
                continue
            raise AssertionError(f"arithmetic at line {node.lineno}")


def test_61_it_imports_no_pipeline_or_detector():
    code = _src(SERVICE)
    for banned in ("from src.components", "rfdetr", "cv2", "ultralytics",
                   "pipeline_service"):
        assert banned not in code, banned


def test_62_rendering_the_page_changes_no_measurement():
    analysis = _analysis()
    if not analysis:
        return
    before = [{k: dict(v) for k, v in (b.get("cells") or {}).items()}
              for b in PPS.all_bundles(analysis)]
    at = _apptest("overview", {"analysis": analysis})
    assert not at.exception
    after = [{k: dict(v) for k, v in (b.get("cells") or {}).items()}
             for b in PPS.all_bundles(analysis)]
    assert before == after


def test_63_evidence_ids_are_carried_not_created():
    bundle = _bundle({"movement_distance": _cell(29.0752, evidence="ev_real")})
    card = CINT.movement_cards(bundle, "Aarav", ("movement_distance",))[0]
    assert card["evidence_id"] == "ev_real"


def test_64_nothing_here_claims_the_system_is_validated():
    code = _src(SERVICE)
    assert "VALIDATED" not in code.upper().replace("NOT_VALIDATED", "").replace(
        "NOT BEEN VALIDATED", "")


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from _runner import main
    main(dict(globals()), "coach_intelligence")
