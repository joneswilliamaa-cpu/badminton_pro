"""
Central player reference resolution: ONE resolver, ONE label map, zero automatic choices.

WHAT THIS MODULE GUARDS THAT THE OTHERS DO NOT
    `test_player_reference_resolution` proves the resolver is correct. This module proves
    it is the ONLY one — that no screen has quietly grown a second answer to "which player
    did they mean".

    A second resolver does not announce itself. It returns a different track for the same
    words on a different screen, and both screens look right: the numbers are real, the
    name beside them is real, and only the join is false. That is the one error a reader
    cannot catch by looking, so it is checked structurally rather than by inspection.

WHY THE ARCHITECTURE TESTS READ SOURCE
    "Does the roster resolve players itself?" is not answerable from behaviour: a second
    implementation that currently agrees with the first passes every behavioural test and
    starts disagreeing the first time either is edited. So the shape of the code is the
    thing asserted.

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

from streamlit_app.services import player_display_service as PDS           # noqa: E402
from streamlit_app.services import player_performance_service as PPS       # noqa: E402
from streamlit_app.services import player_reference_resolver as PRR        # noqa: E402
from streamlit_app.services import dashboard_state as DSTATE               # noqa: E402
from streamlit_app.dashboard.components import navigation as NAV           # noqa: E402

APP_DIR = os.path.join(ROOT, "streamlit_app")
DASH = os.path.join(APP_DIR, "dashboard")
APP = os.path.join(DASH, "app.py")
SERVICE = os.path.join(APP_DIR, "services", "player_reference_resolver.py")

CLIP = "cccc3333"
VIDEO_A = {"session_id": "an_a", "video": f"C:/clips/{CLIP}.mp4", "players": []}
VIDEO_B = {"session_id": "an_b", "video": "C:/clips/dddd4444.mp4", "players": []}
ANALYSIS_2 = {"session_id": "an_a2", "video": f"C:/clips/{CLIP}.mp4", "players": []}
TRACKS = ["track_1", "track_2", "track_3", "track_4"]


def _src(path):
    with io.open(path, encoding="utf-8") as handle:
        return handle.read()


def _code_only(path):
    """
    The module's source with every docstring removed.

    Banned-token checks that run over raw text catch the prose explaining why the token is
    banned, which has cost this suite a false failure more than once. Prose is not code.
    """
    tree = ast.parse(_src(path))
    spans = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) \
                and isinstance(node.value.value, str):
            spans.append((node.lineno, node.end_lineno))
    lines = _src(path).splitlines()
    keep = [line for number, line in enumerate(lines, 1)
            if not any(start <= number <= end for start, end in spans)]
    return "\n".join(line for line in keep if not line.strip().startswith("#"))


def _clean(analysis, tracks=TRACKS):
    for track in tracks:
        PDS.clear_name(analysis, track)


def _name(analysis, track, name):
    """
    Assign a name and REQUIRE the write to have happened.

    `assign_name` replaces `outputs/player_names.json` atomically and returns
    `saved: False` when the replace loses to another process holding the file — a running
    dashboard, or a parallel test. Ignoring that turns a failed write into a test that
    fails much later with a missing name and no indication why, which is exactly how this
    module first flaked.
    """
    result = PDS.assign_name(analysis, track, name)
    assert result["saved"], f"the names file could not be written: {result}"
    assert result["name"] == name
    return result


def _labels(analysis=None, tracks=TRACKS):
    return PDS.resolve_all(analysis or VIDEO_A, tracks)


def _attr(value, status="MEASURED"):
    return {"value": value, "status": status, "evidence_id": "ev_c",
            "observations": 30}


def _record(track, shirt="BLACK", shorts="BLACK", video=CLIP):
    return {
        "video_id": video, "track_id": str(track),
        "scoped_track_id": f"{video}:{track}",
        "attributes": {
            "shirt_color": _attr(shirt),
            "shorts_color": _attr(shorts),
            "shoe_color": _attr(None, "AMBIGUOUS"),
            "jersey_number": _attr(None, "UNAVAILABLE"),
        },
        "crops": [{"frame_index": 10, "crop_digest": "d1", "quality": "GOOD"}],
        "appearance_vector": [0.1] * 432,
        "appearance": {"embedding_dimension": 432},
        "identity_status": "APPEARANCE_RESOLVED",
    }


def _unique_colours():
    return [_record("1", shirt="YELLOW"), _record("2", shirt="BLACK"),
            _record("3", shirt="RED"), _record("4", shirt="BLUE")]


def _two_yellow():
    return [_record("1", shirt="YELLOW", shorts="BLACK"),
            _record("2", shirt="YELLOW", shorts="WHITE"),
            _record("3", shirt="BLACK"), _record("4", shirt="RED")]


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
    at = AppTest.from_file(APP, default_timeout=900)
    at.session_state[NAV.STATE_KEY] = section
    for key, value in (state or {}).items():
        at.session_state[key] = value
    at.run()
    return at


def _text(at):
    out = []
    for element in list(at.markdown) + list(at.caption):
        value = getattr(element, "value", "")
        if isinstance(value, str) and "dashboard.css" not in value:
            out.append(value)
    return out


# ============================================================ 1. RESOLUTION
def test_01_resolve_user_entered_name():
    _clean(VIDEO_A)
    try:
        _name(VIDEO_A, "track_1", "Aarav")
        out = PRR.resolve("How did Aarav perform?", VIDEO_A,
                          player_labels=_labels(VIDEO_A))
        assert out["status"] == PRR.RESOLVED
        assert out["references"] == [{"track_id": "track_1", "label": "Aarav",
                                      "resolved_by": PRR.USER_ENTERED_NAME,
                                      "reference": "Aarav"}]
        assert out["needs_selection"] is False
    finally:
        _clean(VIDEO_A)


def test_02_resolve_default_player_label():
    out = PRR.resolve("How did Player 3 perform?", VIDEO_A,
                      player_labels=_labels(VIDEO_A))
    assert out["status"] == PRR.RESOLVED
    assert out["references"][0]["track_id"] == "track_3"
    assert out["references"][0]["resolved_by"] == PRR.DEFAULT_PLAYER_LABEL


def test_03_resolve_track_id():
    out = PRR.resolve("How did track_5 do?", VIDEO_A,
                      player_labels=_labels(VIDEO_A, TRACKS + ["track_5"]))
    assert out["status"] == PRR.RESOLVED
    assert out["references"][0]["track_id"] == "track_5"
    assert out["references"][0]["resolved_by"] == PRR.TRACK_ID


def test_04_resolve_appearance_reference():
    out = PRR.resolve("How did the yellow player perform?", VIDEO_A,
                      player_labels=_labels(VIDEO_A),
                      appearance_records=_unique_colours())
    assert out["status"] == PRR.RESOLVED
    assert out["references"][0]["track_id"] == "track_1"
    assert out["references"][0]["resolved_by"] in (PRR.APPEARANCE_DESCRIPTOR,
                                                   PRR.COMPOSITE_DESCRIPTOR)


def test_05_resolve_comparison_with_two_names():
    _clean(VIDEO_A)
    try:
        _name(VIDEO_A, "track_1", "Aarav")
        _name(VIDEO_A, "track_2", "Veer")
        out = PRR.resolve("Compare Aarav and Veer.", VIDEO_A,
                          player_labels=_labels(VIDEO_A))
        assert out["status"] == PRR.RESOLVED
        assert [r["track_id"] for r in out["references"]] == ["track_1", "track_2"]
        assert [r["label"] for r in out["references"]] == ["Aarav", "Veer"]
    finally:
        _clean(VIDEO_A)


def test_06_resolve_heatmap_request_with_name():
    """The verb does not change who was named. "Show Aarav's heatmap" is about Aarav."""
    _clean(VIDEO_A)
    try:
        _name(VIDEO_A, "track_1", "Aarav")
        out = PRR.resolve("Show Aarav's heatmap.", VIDEO_A,
                          player_labels=_labels(VIDEO_A))
        assert out["status"] == PRR.RESOLVED
        assert out["references"][0]["track_id"] == "track_1"
    finally:
        _clean(VIDEO_A)


def test_07_a_named_track_is_still_addressable_by_its_default_number():
    """
    "Player 1" keeps meaning the first track after somebody names it Aarav.

    Matching only the visible label would make the reference vanish the moment a name was
    typed, which reads as the system forgetting a player it had a second ago — and the
    ordinal is on screen beside the name whenever two players share one.
    """
    _clean(VIDEO_A)
    try:
        _name(VIDEO_A, "track_1", "Aarav")
        out = PRR.resolve("How did Player 1 do?", VIDEO_A,
                          player_labels=_labels(VIDEO_A))
        assert out["status"] == PRR.RESOLVED
        assert out["references"][0]["track_id"] == "track_1"
        assert out["references"][0]["label"] == "Aarav", "the LABEL stays the name"
        assert out["references"][0]["resolved_by"] == PRR.DEFAULT_PLAYER_LABEL
    finally:
        _clean(VIDEO_A)


# ============================================================ 2. AMBIGUITY
def test_08_duplicate_name_is_ambiguous():
    _clean(VIDEO_A)
    try:
        _name(VIDEO_A, "track_1", "Aarav")
        _name(VIDEO_A, "track_3", "Aarav")
        out = PRR.resolve("How did Aarav perform?", VIDEO_A,
                          player_labels=_labels(VIDEO_A))
        assert out["status"] == PRR.AMBIGUOUS
        assert out["needs_selection"] is True
        assert out["reason"] == PRR.MULTIPLE_PLAYERS_MATCH_NAME
        assert out["player_ids"] == [], "nothing is resolved while it is ambiguous"
        matches = out["selection_required"][0]["matches"]
        assert sorted(m["track_id"] for m in matches) == ["track_1", "track_3"]
    finally:
        _clean(VIDEO_A)


def test_09_duplicate_yellow_shirt_is_ambiguous():
    out = PRR.resolve("How did the yellow player perform?", VIDEO_A,
                      player_labels=_labels(VIDEO_A),
                      appearance_records=_two_yellow())
    assert out["status"] == PRR.AMBIGUOUS
    assert out["reason"] == PRR.MULTIPLE_PLAYERS_MATCH_APPEARANCE
    matches = out["selection_required"][0]["matches"]
    assert len(matches) >= 2


def test_10_no_first_match_selection():
    """
    The single-match branch is guarded by a LENGTH check, not by taking element zero.

    `hits[0]` after an unguarded search is the whole failure in one line: it resolves,
    it looks resolved, and it is wrong half the time.
    """
    code = _code_only(SERVICE)
    for shortcut in ("hits[0] if", "matches[0]", "candidates[0]", "[0] or None"):
        assert shortcut not in code, shortcut
    assert "len(hits) == 1" in code


def test_11_no_sorted_selection():
    """Ordering candidates would make "first" mean "lowest track number"."""
    code = _code_only(SERVICE)
    for token in ("sorted(hits", "sorted(matches", "sorted(candidates", "min(hits",
                  "max(hits"):
        assert token not in code, token


def test_12_no_best_match_selection():
    code = _code_only(SERVICE).lower()
    for token in ("best_", "closest", "score", "confidence_rank", "most_likely",
                  "similarity"):
        assert token not in code, token


def test_13_ambiguity_returns_every_match_and_chooses_none():
    _clean(VIDEO_A)
    try:
        _name(VIDEO_A, "track_2", "Sam")
        _name(VIDEO_A, "track_4", "Sam")
        out = PRR.resolve_player_reference("Sam", VIDEO_A, _labels(VIDEO_A))
        assert out["status"] == PRR.AMBIGUOUS
        assert out["track_id"] is None and out["player_id"] is None
        assert out["player_ids"] == []
        assert len(out["matches"]) == 2
    finally:
        _clean(VIDEO_A)


def test_14_a_blocked_question_carries_a_reason_not_a_choice():
    """The reason explains the stop. It is never used to break the tie."""
    _clean(VIDEO_A)
    try:
        _name(VIDEO_A, "track_1", "Aarav")
        _name(VIDEO_A, "track_3", "Aarav")
        out = PRR.resolve("Compare Aarav and Player 2.", VIDEO_A,
                          player_labels=_labels(VIDEO_A))
        assert out["blocked"] is True
        assert out["reason"] == PRR.MULTIPLE_PLAYERS_MATCH_NAME
        assert "track_1" not in [r["track_id"] for r in out["references"]]
    finally:
        _clean(VIDEO_A)


# ============================================================ 3. NOT FOUND
def test_15_player_99_is_not_found_and_nothing_is_substituted():
    out = PRR.resolve("How did Player 99 perform?", VIDEO_A,
                      player_labels=_labels(VIDEO_A))
    assert out["status"] == PRR.NOT_FOUND
    assert out["player_ids"] == []
    assert out["needs_selection"] is False
    assert out["references"] == []


def test_16_not_found_and_cross_video_rejected_are_different_states():
    """
    Reporting "no player found" for data that exists but belongs to another video would
    hide the cause, and the reader would go looking for a player that is genuinely there.
    """
    assert PRR.NOT_FOUND != PRR.CROSS_VIDEO_REJECTED
    assert PRR.MESSAGES[PRR.NOT_FOUND] != PRR.MESSAGES[PRR.CROSS_VIDEO_REJECTED]


# ============================================================ 4. SAFETY
def test_17_cross_video_name_isolation():
    _clean(VIDEO_A)
    _clean(VIDEO_B)
    try:
        _name(VIDEO_A, "track_1", "Aarav")
        out = PRR.resolve("How did Aarav perform?", VIDEO_B,
                          player_labels=_labels(VIDEO_B))
        assert out["status"] != PRR.RESOLVED
        assert out["player_ids"] == []
    finally:
        _clean(VIDEO_A)
        _clean(VIDEO_B)


def test_18_cross_analysis_name_isolation():
    """Same video, a different analysis run. The scope key is all three parts."""
    _clean(VIDEO_A)
    _clean(ANALYSIS_2)
    try:
        _name(VIDEO_A, "track_1", "Aarav")
        assert PDS.assigned_names(ANALYSIS_2) == {}
        out = PRR.resolve("How did Aarav perform?", ANALYSIS_2,
                          player_labels=_labels(ANALYSIS_2))
        assert out["status"] != PRR.RESOLVED
    finally:
        _clean(VIDEO_A)
        _clean(ANALYSIS_2)


def test_19_a_stale_selection_is_rejected():
    stored = PRR.selection_record(VIDEO_A, "track_1", "Aarav")
    checked = PRR.validate_selection(stored, VIDEO_B, _labels(VIDEO_B))
    assert checked["status"] == PRR.STALE
    assert checked["current"] is False
    assert checked["track_id"] is None, "a stale selection is discarded, not re-pointed"


def test_20_a_stale_selection_is_not_repointed_at_the_same_track_id():
    """`track_1` in another video is a different person, not the same one moved."""
    stored = PRR.selection_record(VIDEO_A, "track_1", "Aarav")
    checked = PRR.validate_selection(stored, ANALYSIS_2, _labels(ANALYSIS_2))
    assert checked["current"] is False
    assert checked["track_id"] != "track_1"


def test_21_a_current_selection_survives():
    stored = PRR.selection_record(VIDEO_A, "track_1", "Aarav")
    checked = PRR.validate_selection(stored, VIDEO_A, _labels(VIDEO_A))
    assert checked["status"] == PRR.CURRENT
    assert checked["current"] is True
    assert checked["track_id"] == "track_1"


def test_22_a_selection_naming_a_missing_track_is_discarded():
    stored = PRR.selection_record(VIDEO_A, "track_9", "")
    checked = PRR.validate_selection(stored, VIDEO_A, _labels(VIDEO_A))
    assert checked["current"] is False


def test_23_an_appearance_record_from_another_video_is_rejected():
    foreign = [_record("1", shirt="YELLOW", video="ffff9999")]
    out = PRR.resolve_player_reference("the yellow shirt player", VIDEO_A,
                                       _labels(VIDEO_A), foreign)
    assert out["status"] in (PRR.CROSS_VIDEO_REJECTED, PRR.NOT_FOUND)
    assert out["track_id"] is None


def test_54_a_show_request_is_reported_as_an_intent_not_as_a_player():
    """
    "Show Aarav's heatmap" resolves to Aarav AND records that the reader asked to be
    shown something. The intent never changes WHO was meant, and it never picks a metric —
    `report_service` still does that, from the same question, as it always has.
    """
    _clean(VIDEO_A)
    try:
        _name(VIDEO_A, "track_1", "Aarav")
        labels = _labels(VIDEO_A)
        shown = PRR.resolve("Show Aarav's heatmap.", VIDEO_A, player_labels=labels)
        assert shown["status"] == PRR.RESOLVED
        assert shown["references"][0]["track_id"] == "track_1"
        assert shown["intent"] == PRR.SHOW_REQUEST

        asked = PRR.resolve("How did Aarav perform?", VIDEO_A, player_labels=labels)
        assert asked["intent"] is None
        assert asked["references"] == shown["references"], \
            "the verb must not change who was meant"
    finally:
        _clean(VIDEO_A)


def test_55_the_chat_draws_the_shared_court_for_a_show_request():
    """The same `CT.render` the heatmap section uses. A second court would drift."""
    code = _code_only(os.path.join(DASH, "pillars", "coach_dashboard.py"))
    block = code.split("def ask(")[1].split("\ndef ")[0]
    assert "PRR.SHOW_REQUEST" in block
    assert "CT.render(" in block
    for own in ("Histogram2d", "add_shape", "court_points("):
        assert own not in block, own


def test_53_appearance_records_carry_no_analysis_id_and_the_gap_is_stated():
    """
    A limit, pinned so it stays a known gap rather than an assumed guarantee.

    Names and selections are keyed by video AND analysis AND track. Appearance records
    are keyed by video only — the identity pipeline writes no analysis id — so two
    analyses of one video share them, and a re-run that renumbers tracks could join a
    colour to the wrong track. Fixing it means changing the identity record schema, which
    is pipeline territory this layer must not touch.
    """
    from streamlit_app.services import identity_service as IDS
    for record in IDS.identity_records(None) or []:
        assert "video_id" in record
        assert "analysis_id" not in record, "the gap closed — update APPEARANCE_SCOPE"
    assert "video only" in PRR.APPEARANCE_SCOPE
    assert "video AND analysis AND track" in PRR.APPEARANCE_SCOPE


def test_24_a_caller_stating_the_wrong_scope_is_refused():
    out = PRR.resolve("How did Player 1 do?", VIDEO_A, analysis_id="somebody_else",
                      video_id=CLIP, player_labels=_labels(VIDEO_A))
    assert out["status"] == PRR.CROSS_VIDEO_REJECTED
    assert out["player_ids"] == []


def test_25_the_track_id_stays_internal_when_a_track_id_was_used():
    """
    `track_5` in, "Player 5" out. Accepting a technical reference is a convenience for
    somebody who read the audit trail; it is not permission to answer in that language.
    """
    labels = _labels(VIDEO_A, TRACKS + ["track_5"])
    out = PRR.resolve_player_reference("track_5", VIDEO_A, labels)
    assert out["status"] == PRR.RESOLVED
    assert out["track_id"] == "track_5"
    assert not str(out["label"]).lower().startswith("track")
    assert out["label"] == labels["track_5"]["label"]


def test_26_a_stored_selection_holds_the_track_never_the_name():
    stored = PRR.selection_record(VIDEO_A, "track_1", "Aarav")
    assert stored["track_id"] == "track_1"
    assert stored["video_id"] and stored["analysis_id"]
    assert "Aarav" not in json.dumps({k: v for k, v in stored.items()
                                      if k != "reference"})


# ============================================================ 5. DISPLAY
def test_27_the_label_map_is_keyed_by_track_id():
    labels = _labels(VIDEO_A)
    assert set(labels) == set(TRACKS)
    for track, entry in labels.items():
        assert track.startswith("track_")
        assert "label" in entry and "source" in entry


def test_28_the_label_map_is_never_keyed_by_name():
    _clean(VIDEO_A)
    try:
        _name(VIDEO_A, "track_1", "Aarav")
        _name(VIDEO_A, "track_3", "Aarav")
        labels = _labels(VIDEO_A)
        assert len(labels) == len(TRACKS), "two players with one name stay two players"
        assert labels["track_1"]["label"] != labels["track_3"]["label"]
    finally:
        _clean(VIDEO_A)


def test_29_a_label_is_never_used_as_an_analytics_key():
    """
    Every heatmap, chart and bundle lookup keys on the track. A label may repeat and may
    change; a track id may not.
    """
    for name in ("court_heatmap.py", "comparison_chart.py", "movement_chart.py",
                 "speed_chart.py"):
        code = _code_only(os.path.join(DASH, "charts", name))
        for pattern in ("[label]", "[name]", "points[display", "by_track[label"):
            assert pattern not in code, f"{name}: {pattern}"


def test_30_the_name_propagates_to_the_overview():
    analysis = _analysis()
    if not analysis:
        return
    tracks = [(b.get("name") or {}).get("track_id") for b in PPS.all_bundles(analysis)]
    _clean(analysis, tracks)
    try:
        _name(analysis, tracks[0], "Aarav")
        at = _apptest("overview", {"analysis": analysis})
        assert not at.exception
        assert any("Aarav" in t for t in _text(at))
    finally:
        _clean(analysis, tracks)


def test_31_the_name_propagates_to_the_player_screen():
    analysis = _analysis()
    if not analysis:
        return
    tracks = [(b.get("name") or {}).get("track_id") for b in PPS.all_bundles(analysis)]
    _clean(analysis, tracks)
    try:
        _name(analysis, tracks[0], "Aarav")
        at = _apptest("players", {"analysis": analysis})
        assert not at.exception
        assert any("Aarav" in t for t in _text(at))
    finally:
        _clean(analysis, tracks)


def test_32_the_name_propagates_to_the_comparison_screen():
    analysis = _analysis()
    if not analysis:
        return
    tracks = [(b.get("name") or {}).get("track_id") for b in PPS.all_bundles(analysis)]
    _clean(analysis, tracks)
    try:
        _name(analysis, tracks[0], "Aarav")
        at = _apptest("compare", {"analysis": analysis})
        assert not at.exception
        blob = " ".join(_text(at)) + " ".join(
            str(getattr(s, "options", "")) for s in at.selectbox)
        assert "Aarav" in blob
    finally:
        _clean(analysis, tracks)


def test_33_the_name_reaches_the_charts_and_the_heatmap_legend():
    """
    The chart is relabelled, not recomputed: values, units, statuses and evidence ids are
    carried through and only the `player` field changes.
    """
    analysis = _analysis()
    if not analysis:
        return
    bundles = PPS.all_bundles(analysis)
    tracks = [(b.get("name") or {}).get("track_id") for b in bundles]
    series = PPS.chart_series(bundles, "movement_distance")
    before = [(p.get("value"), p.get("status"), p.get("evidence_id"))
              for p in series.get("points") or []]
    renamed = PDS.relabel_series(series, {tracks[0]: "Aarav"}, bundles)
    after = [(p.get("value"), p.get("status"), p.get("evidence_id"))
             for p in renamed.get("points") or []]
    assert before == after, "relabelling changed a measurement"
    assert any(p.get("player") == "Aarav" for p in renamed.get("points") or [])


def test_34_the_name_reaches_the_deterministic_report_sentences():
    """
    The engine computes with its own identifiers and the display layer swaps the NAME.
    The measurement, the unit and the claim are the engine's own words.
    """
    analysis = _analysis()
    if not analysis:
        return
    from streamlit_app.services import report_service as RS
    bundles = PPS.all_bundles(analysis)
    if len(bundles) < 2:
        return
    tracks = [(b.get("name") or {}).get("track_id") for b in bundles]
    report = RS.comparison(bundles[0], bundles[1])
    lines = [str(line) for line in (report.get("summary") or [])]
    if not lines:
        return
    swapped = [PDS.relabel_text(line, {tracks[0]: "Aarav"}, bundles) for line in lines]

    # Only the NAME may change. Every MEASUREMENT the engine wrote survives verbatim.
    #
    # Matched on numerals carrying a unit rather than on every digit: the "1" in
    # "Track 1" is a digit that is SUPPOSED to disappear when the name replaces it, and
    # counting it would make a correct relabelling look like a corrupted number.
    import re as _re
    measurement = _re.compile(r"-?\d+(?:\.\d+)?\s*(?:m/s|m|%)")
    for original, shown in zip(lines, swapped):
        assert measurement.findall(original) == measurement.findall(shown), original
    assert any("Aarav" in line for line in swapped), swapped
    assert all("recorded" in line or "measurement" in line or "measurements" in line
               or "These measurements" in line
               for line in swapped if "recorded" in " ".join(lines))


def test_35_the_name_reaches_the_ai_coach():
    analysis = _analysis()
    if not analysis:
        return
    tracks = [(b.get("name") or {}).get("track_id") for b in PPS.all_bundles(analysis)]
    _clean(analysis, tracks)
    try:
        _name(analysis, tracks[0], "Aarav")
        at = _apptest("coach", {"analysis": analysis})
        assert not at.exception
        blob = " ".join(_text(at)) + " ".join(
            str(getattr(s, "options", "")) for s in at.selectbox)
        assert "Aarav" in blob
    finally:
        _clean(analysis, tracks)


def test_36_an_appearance_descriptor_never_becomes_the_name():
    """
    "Yellow Shirt" describes what was worn. Letting it occupy the name slot would merge a
    description with a claim about who somebody is.
    """
    out = PRR.resolve_player_reference("the yellow shirt player", VIDEO_A,
                                       _labels(VIDEO_A), _unique_colours())
    assert out["status"] == PRR.RESOLVED
    assert out["label"] == "Player 1"
    assert "yellow" not in str(out["label"]).lower()
    assert PDS.APPEARANCE_IS_NOT_A_NAME
    assert PDS.APPEARANCE_RESOLVED_IS_NOT_VERIFIED


def test_37_appearance_resolved_is_not_a_verified_identity():
    record = _record("1", shirt="YELLOW")
    record["player_name"] = "Aarav"
    assert record["identity_status"] == "APPEARANCE_RESOLVED"
    entry = PDS.resolve(VIDEO_A, "track_1", TRACKS, [record])
    assert entry["source"] == PDS.DEFAULT, "a colour is not a person"
    assert entry["label"] == "Player 1"


# ============================================================ 6. ARCHITECTURE
def test_38_there_is_exactly_one_reference_resolver_module():
    modules = sorted(
        os.path.relpath(path, APP_DIR)
        for path in glob.glob(os.path.join(APP_DIR, "**", "*.py"), recursive=True)
        if "def resolve_player_reference(" in _src(path))
    assert modules == [os.path.join("services", "player_reference_resolver.py")], modules


def test_39_no_view_pillar_component_or_chart_resolves_a_description_itself():
    """
    Calling PRR is correct. Calling the descriptor or appearance-search services to turn
    TYPED TEXT into a player is the bypass: those know shirt colours but not names or
    default labels, so a screen using one answers "Aarav" questions differently from the
    rest of the dashboard.
    """
    watched = []
    for folder in ("views", "pillars", "components", "charts"):
        watched += glob.glob(os.path.join(DASH, folder, "*.py"))
    watched += glob.glob(os.path.join(APP_DIR, "ui", "*.py"))
    for path in watched:
        code = _code_only(path)
        for bypass in ("VD.resolve(", "PR.resolve(", "APS.search(",
                       "visual_descriptor.resolve(", "appearance_search.search("):
            assert bypass not in code, f"{os.path.relpath(path, APP_DIR)}: {bypass}"


def test_40_the_ai_coach_does_not_bypass_the_resolver():
    """
    Both coach surfaces resolve the question BEFORE the model, and neither builds its own
    idea of who was meant. A 1.5B model asked "which yellow player?" will answer, with no
    evidence behind the choice, in prose indistinguishable from a correct answer.

    The unified chat now reaches the resolver THROUGH `coach_question_router`, which runs
    the ordered gate (intent, context, resolution, availability) before a model becomes
    reachable. That is still one resolver — so the accepted spellings are `PRR.resolve`
    directly, or `ROUTE.route`, whose own source is checked here to be a caller of it.
    """
    reaches = ("PRR.resolve", "ROUTE.route(")
    for path, opener in ((os.path.join(DASH, "views", "ai_coach.py"), "def _resolve("),
                         (os.path.join(DASH, "pillars", "coach_dashboard.py"),
                          "def ask(")):
        code = _src(path)
        block = code.split(opener)[1].split("\ndef ")[0]
        assert any(token in block for token in reaches), os.path.basename(path)
        for bypass in ("VD.resolve(", "PR.resolve(", "re.search", "re.findall"):
            assert bypass not in block, f"{os.path.basename(path)}: {bypass}"

    router = _src(os.path.join(ROOT, "streamlit_app", "services",
                               "coach_question_router.py"))
    assert "PRR.resolve(" in router
    for bypass in ("VD.resolve(", "PR.resolve(", "appearance_search"):
        assert bypass not in router, f"coach_question_router.py: {bypass}"


def test_41_the_coach_page_resolves_the_typed_question():
    """
    The selector says who is on screen; the question says who was asked about. When they
    disagree the QUESTION wins, or the page would answer correctly about the wrong player
    under the right heading.
    """
    page = os.path.join(APP_DIR, "pages", "07_🤖_AI_Coach.py")
    code = _src(page)
    assert "PRR.resolve(" in code
    assert code.index("PRR.resolve(") < code.index("AC.coach(")
    guard = code.split("PRR.resolve(")[1].split("AC.coach(")[0]
    assert "needs_selection" in guard and "st.stop()" in guard


def test_42_the_roster_search_uses_the_central_resolver():
    code = _code_only(os.path.join(DASH, "views", "players.py"))
    assert "PRR.resolve_player_reference(" in code
    assert "VD.resolve(" not in code


def test_43_the_shared_selector_uses_the_central_resolver():
    code = _code_only(os.path.join(APP_DIR, "ui", "player_selector.py"))
    assert "PRR.resolve_player_reference(" in code
    assert "VD.resolve(" not in code


def test_44_the_resolver_imports_no_model():
    code = _src(SERVICE)
    for banned in ("llm_service", "ai_coach", "narration_service", "transformers",
                   "torch"):
        assert banned not in code, banned


def test_45_the_resolver_contains_no_randomness():
    code = _code_only(SERVICE)
    for banned in ("random", "shuffle", "choice(", "uuid"):
        assert banned not in code, banned


def test_46_the_advanced_details_fields_come_from_the_resolver():
    """
    One definition of "the technical identity of this player". An audit trail that
    describes a player differently from the system it audits is worse than none.
    """
    fields = PRR.advanced_details("track_1", _labels(VIDEO_A), VIDEO_A)
    assert list(fields) == ["Player Label", "Label Source", "Track ID", "Analysis ID",
                            "Video ID"]
    assert fields["Track ID"] == "track_1"
    assert fields["Label Source"] == PDS.DEFAULT
    code = _code_only(os.path.join(DASH, "pillars", "pillar_layout.py"))
    assert "PRR.advanced_details(" in code


def test_47_a_track_id_appears_only_as_an_advanced_details_row():
    """
    `AppTest` renders the contents of COLLAPSED expanders, so the Advanced Details rows
    are in this output even though a reader has to open the drawer to see them. The
    guarantee that can still be asserted is the one that matters: every track id on the
    page is an "Track ID: …" audit row, and none has leaked into a heading, a card, a
    caption or a sentence.
    """
    analysis = _analysis()
    if not analysis:
        return
    at = _apptest("overview", {"analysis": analysis})
    assert not at.exception
    leaked = [t for t in _text(at)
              if "track_" in t.lower() and not t.startswith("Track ID:")]
    assert not leaked, leaked


def test_48_the_scoped_state_keys_include_the_question_and_the_selection():
    for key in ("cd_question", "cd_confirmed"):
        assert key in DSTATE.SCOPED_KEYS, key


# ============================================================ 7. NOTHING ELSE MOVED
def test_49_resolution_changes_no_measurement():
    analysis = _analysis()
    if not analysis:
        return
    bundles = PPS.all_bundles(analysis)
    before = [{k: dict(v) for k, v in (b.get("cells") or {}).items()} for b in bundles]
    tracks = [(b.get("name") or {}).get("track_id") for b in bundles]
    _clean(analysis, tracks)
    try:
        _name(analysis, tracks[0], "Aarav")
        PRR.resolve("How did Aarav perform?", analysis,
                    player_labels=PDS.resolve_all(analysis, tracks))
        after = [{k: dict(v) for k, v in (b.get("cells") or {}).items()}
                 for b in PPS.all_bundles(analysis)]
        assert before == after
    finally:
        _clean(analysis, tracks)


def test_50_the_resolver_touches_no_analytics_module():
    code = _src(SERVICE)
    for banned in ("player_performance_service", "analytics_service", "evidence_service",
                   "pipeline_service", "measurement_quality", "comparability"):
        assert banned not in code, banned


def test_52_the_coach_page_shows_display_names_not_appearance_labels():
    """
    The multi-page 🤖 AI Coach screen used to build its own labels from the appearance
    ladder, so a name typed on the Players screen never arrived: the same track was
    "Aarav" there and "Yellow Shirt" here, in one session, with no way for a reader to
    tell they were the same person.
    """
    analysis = _analysis()
    if not analysis:
        return
    from streamlit.testing.v1 import AppTest
    page = os.path.join(APP_DIR, "pages", "07_\U0001f916_AI_Coach.py")
    tracks = [(b.get("name") or {}).get("track_id") for b in PPS.all_bundles(analysis)]
    _clean(analysis, tracks)
    try:
        _name(analysis, tracks[0], "Aarav")
        at = AppTest.from_file(page, default_timeout=900)
        at.session_state["analysis"] = analysis
        at.run()
        assert not at.exception
        options = [str(s.options) for s in at.selectbox]
        assert any("Aarav" in option for option in options), options
    finally:
        _clean(analysis, tracks)


def test_51_nothing_here_claims_the_system_is_validated():
    code = _src(SERVICE)
    assert "VALIDATED" not in code.upper().replace("NOT_VALIDATED", "")


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from _runner import main
    main(dict(globals()), "central_player_resolution")
