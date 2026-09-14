"""
Natural player references: five ways of pointing at a player, one resolver, no guessing.

THE FAILURE THIS MODULE EXISTS TO PREVENT
    Answering about the wrong player. Every number in that answer would be real, the name
    beside it would be real, and only the join would be false — the one error a reader
    cannot detect by looking.

    Two routes lead there and both are tested against:
      · resolving an ambiguous reference by picking one (the first, the nearest, the
        lowest track number, the most confident appearance);
      · letting a language model decide which player was meant.

WHY THE MODEL IS TESTED FOR ABSENCE
    A 1.5B model asked "which yellow player did they mean?" will answer. It will answer
    confidently, with no evidence behind the choice, and the resulting comparison will
    look exactly like a correct one. So the tests assert the model is not called at all
    while a reference is unresolved.

Additive. No existing test or assertion is modified.
"""
from __future__ import annotations

import glob
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from streamlit_app.services import identity_mapping as IM                  # noqa: E402
from streamlit_app.services import player_display_service as PDS           # noqa: E402
from streamlit_app.services import player_performance_service as PPS       # noqa: E402
from streamlit_app.services import player_reference_resolver as PRR        # noqa: E402
from streamlit_app.dashboard.components import navigation as NAV           # noqa: E402

DASH = os.path.join(ROOT, "streamlit_app", "dashboard")
APP = os.path.join(DASH, "app.py")
SERVICE = os.path.join(ROOT, "streamlit_app", "services",
                       "player_reference_resolver.py")

CLIP = "aaaa1111"
VIDEO_A = {"session_id": "an_a", "video": f"C:/clips/{CLIP}.mp4", "players": []}
VIDEO_B = {"session_id": "an_b", "video": "C:/clips/bbbb2222.mp4", "players": []}
TRACKS = ["track_1", "track_2", "track_3", "track_4"]


def _src(path):
    with io.open(path, encoding="utf-8") as handle:
        return handle.read()


def _code_only(path):
    """The module's source with docstrings and comments removed. Prose is not a call."""
    import ast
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


def _labels(analysis=None, tracks=TRACKS):
    return PDS.resolve_all(analysis or VIDEO_A, tracks)


def _attr(value, status="MEASURED"):
    return {"value": value, "status": status, "evidence_id": "ev_a",
            "observations": 30}


def _record(track, shirt="BLACK", shorts="BLACK", video=CLIP):
    return {
        "video_id": video, "track_id": str(track),
        "scoped_track_id": f"{video}:{track}",
        "attributes": {
            "shirt_color": _attr(shirt) if shirt else _attr(None, "AMBIGUOUS"),
            "shorts_color": _attr(shorts) if shorts else _attr(None, "AMBIGUOUS"),
            "shoe_color": _attr(None, "AMBIGUOUS"),
            "jersey_number": _attr(None, "UNAVAILABLE"),
        },
        "crops": [{"frame_index": 10, "crop_digest": "d1", "quality": "GOOD"}],
        "appearance_vector": [0.1] * 432,
        "appearance": {"embedding_dimension": 432},
        "identity_status": "APPEARANCE_RESOLVED",
    }


def _unique_colours():
    """One of each colour, so a colour is a usable reference."""
    return [_record("1", shirt="YELLOW"), _record("2", shirt="BLACK"),
            _record("3", shirt="RED"), _record("4", shirt="BLUE")]


def _shared_colours():
    """Two yellow, two black — the case that must never resolve to one."""
    return [_record("1", shirt="YELLOW", shorts="BLACK"),
            _record("2", shirt="YELLOW", shorts="WHITE"),
            _record("3", shirt="BLACK"), _record("4", shirt="BLACK")]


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


# ==================================================== 1. the five priorities
def test_01_the_priority_order_is_the_one_the_brief_names():
    assert PRR.PRIORITY == (PRR.USER_ENTERED_NAME, PRR.DEFAULT_PLAYER_LABEL,
                            PRR.APPEARANCE_DESCRIPTOR, PRR.COMPOSITE_DESCRIPTOR,
                            PRR.TRACK_ID)


def test_02_a_user_entered_name_resolves():
    _clean(VIDEO_A)
    try:
        PDS.assign_name(VIDEO_A, "track_1", "Aarav")
        out = PRR.resolve_player_reference("Aarav", VIDEO_A, _labels())
        assert out["status"] == PRR.RESOLVED
        assert out["track_id"] == "track_1"
        assert out["matched_by"] == PRR.USER_ENTERED_NAME
        assert out["confidence"] == PRR.EXACT
    finally:
        _clean(VIDEO_A)


def test_03_a_default_player_label_resolves():
    out = PRR.resolve_player_reference("Player 2", VIDEO_A, _labels())
    assert out["status"] == PRR.RESOLVED
    assert out["track_id"] == "track_2"
    assert out["matched_by"] == PRR.DEFAULT_PLAYER_LABEL


def test_04_a_shirt_colour_resolves_when_it_is_unique():
    out = PRR.resolve_player_reference("the yellow shirt player", VIDEO_A,
                                       _labels(), _unique_colours())
    assert out["status"] == PRR.RESOLVED
    assert out["track_id"] == "track_1"
    assert out["matched_by"] == PRR.APPEARANCE_DESCRIPTOR


def test_05_a_black_shirt_resolves_the_same_way():
    out = PRR.resolve_player_reference("black shirt player", VIDEO_A,
                                       _labels(), _unique_colours())
    assert out["status"] == PRR.RESOLVED
    assert out["track_id"] == "track_2"


def test_06_a_composite_descriptor_is_recognised_as_composite():
    out = PRR.resolve_player_reference("yellow shirt with black shorts", VIDEO_A,
                                       _labels(), _shared_colours())
    assert out["matched_by"] == PRR.COMPOSITE_DESCRIPTOR


def test_07_a_track_id_resolves_but_is_an_advanced_input():
    out = PRR.resolve_player_reference("track_3", VIDEO_A, _labels())
    assert out["status"] == PRR.RESOLVED
    assert out["track_id"] == "track_3"
    assert out["matched_by"] == PRR.TRACK_ID
    assert out["label"] == "Player 3", "the answer still uses the display label"


def test_08_a_name_outranks_everything_below_it():
    _clean(VIDEO_A)
    try:
        PDS.assign_name(VIDEO_A, "track_2", "Player 1")   # a name that looks default
        out = PRR.resolve_player_reference("Player 1", VIDEO_A, _labels())
        assert out["track_id"] == "track_2"
        assert out["matched_by"] == PRR.USER_ENTERED_NAME
    finally:
        _clean(VIDEO_A)


# ==================================================== 2. ambiguity
def test_09_two_yellow_players_are_never_resolved_to_one():
    out = PRR.resolve_player_reference("the yellow player", VIDEO_A,
                                       _labels(), _shared_colours())
    assert out["status"] == PRR.AMBIGUOUS
    assert len(out["matches"]) == 2
    assert out["track_id"] is None
    assert out["player_id"] is None


def test_10_two_black_players_are_never_resolved_to_one():
    out = PRR.resolve_player_reference("black shirt", VIDEO_A,
                                       _labels(), _shared_colours())
    assert out["status"] == PRR.AMBIGUOUS
    assert len(out["matches"]) == 2


def test_11_two_players_with_the_same_name_are_ambiguous():
    """A name is not an identifier. Typing "Aarav" means either of them."""
    _clean(VIDEO_A)
    try:
        PDS.assign_name(VIDEO_A, "track_1", "Aarav")
        PDS.assign_name(VIDEO_A, "track_2", "Aarav")
        out = PRR.resolve_player_reference("Aarav", VIDEO_A, _labels())
        assert out["status"] == PRR.AMBIGUOUS
        assert {m["track_id"] for m in out["matches"]} == {"track_1", "track_2"}
    finally:
        _clean(VIDEO_A)


def test_12_the_disambiguated_label_still_resolves_exactly():
    _clean(VIDEO_A)
    try:
        PDS.assign_name(VIDEO_A, "track_1", "Aarav")
        PDS.assign_name(VIDEO_A, "track_2", "Aarav")
        out = PRR.resolve_player_reference("Aarav · Player 1", VIDEO_A, _labels())
        assert out["status"] == PRR.RESOLVED
        assert out["track_id"] == "track_1"
    finally:
        _clean(VIDEO_A)


def test_13_the_resolver_has_no_first_match_shortcut():
    """
    Indexing the ONE match is not a shortcut; indexing the first of several is. So the
    single-match branch has to be guarded by a length check, and there must be no ranking
    that could turn several matches into a winner.
    """
    src = _src(SERVICE)
    assert "len(hits) == 1" in src, "the single-match branch must be guarded"
    assert "len(hits) > 1" in src, "several matches must reach the ambiguous branch"
    for ranking in ("min(", "max(", "sorted(hits", "best", "closest", "score"):
        assert ranking not in src, ranking


def test_14_an_ambiguous_result_carries_every_match_not_a_choice():
    out = PRR.resolve_player_reference("the yellow player", VIDEO_A,
                                       _labels(), _shared_colours())
    assert out["label"] is None, "an ambiguous reference names nobody"
    assert len(out["matches"]) > 1


def test_15_the_no_guessing_rule_is_stated_where_it_is_enforced():
    assert "first" in PRR.NO_GUESSING and "lowest track number" in PRR.NO_GUESSING


# ==================================================== 3. not found and invalid
def test_16_a_player_who_is_not_here_is_not_found():
    out = PRR.resolve_player_reference("Player 99", VIDEO_A, _labels())
    assert out["status"] == PRR.NOT_FOUND
    assert "no Player 99" in out["message"]


def test_17_an_unrecognised_reference_is_invalid_not_a_guess():
    out = PRR.resolve_player_reference("the tall one", VIDEO_A, _labels())
    assert out["status"] in (PRR.INVALID_REFERENCE, PRR.NOT_FOUND)
    assert out["track_id"] is None


def test_18_an_empty_reference_is_refused():
    assert PRR.resolve_player_reference("", VIDEO_A, _labels())["status"] == \
        PRR.INVALID_REFERENCE


def test_19_not_found_and_cross_video_are_different_states():
    """Silently reporting "no player found" for stored-but-foreign data hides the cause."""
    assert PRR.MESSAGES[PRR.NOT_FOUND] != PRR.MESSAGES[PRR.CROSS_VIDEO_REJECTED]
    assert "does not belong to this video" in PRR.MESSAGES[PRR.CROSS_VIDEO_REJECTED]


# ==================================================== 4. cross-video safety
def test_20_appearance_records_from_another_video_are_rejected():
    out = PRR.resolve_player_reference("the yellow shirt player", VIDEO_B,
                                       _labels(VIDEO_B), _unique_colours())
    assert out["status"] == PRR.CROSS_VIDEO_REJECTED


def test_21_a_name_does_not_cross_videos():
    _clean(VIDEO_A)
    _clean(VIDEO_B)
    try:
        PDS.assign_name(VIDEO_A, "track_1", "Aarav")
        out = PRR.resolve_player_reference("Aarav", VIDEO_B, _labels(VIDEO_B))
        assert out["status"] != PRR.RESOLVED
    finally:
        _clean(VIDEO_A)


def test_22_a_scope_the_caller_disagrees_with_is_refused():
    out = PRR.resolve_player_reference("Player 1", VIDEO_A, _labels(),
                                       analysis_id="an_b", video_id="bbbb2222")
    assert out["status"] == PRR.CROSS_VIDEO_REJECTED


def test_23_a_stored_selection_from_other_footage_is_not_current():
    stored = PRR.selection_record(VIDEO_A, "track_1", "Aarav")
    assert PRR.selection_is_current(stored, VIDEO_A) is True
    assert PRR.selection_is_current(stored, VIDEO_B) is False


def test_24_a_stored_selection_from_another_analysis_is_not_current():
    stored = PRR.selection_record(VIDEO_A, "track_1")
    rerun = dict(VIDEO_A, session_id="an_a_rerun")
    assert PRR.selection_is_current(stored, rerun) is False


def test_25_a_selection_stores_the_track_never_the_name():
    stored = PRR.selection_record(VIDEO_A, "track_1", "Aarav")
    assert stored["track_id"] == "track_1"
    assert "Aarav" not in json.dumps({k: v for k, v in stored.items()
                                      if k != "reference"})
    assert set(stored) >= {"video_id", "analysis_id", "track_id"}


def test_26_the_stale_selection_message_says_what_happened():
    assert "different footage" in PRR.STALE_SELECTION


# ==================================================== 5. finding references
def test_27_a_question_naming_two_players_finds_both():
    _clean(VIDEO_A)
    try:
        PDS.assign_name(VIDEO_A, "track_1", "Aarav")
        PDS.assign_name(VIDEO_A, "track_2", "Veer")
        out = PRR.resolve_question("Compare Aarav and Veer", VIDEO_A, _labels())
        assert [p["track_id"] for p in out["players"]] == ["track_1", "track_2"]
        assert out["blocked"] is False
    finally:
        _clean(VIDEO_A)


def test_28_default_labels_are_found_in_a_question():
    out = PRR.resolve_question("Compare Player 1 and Player 2", VIDEO_A, _labels())
    assert [p["track_id"] for p in out["players"]] == ["track_1", "track_2"]


def test_29_a_name_is_found_inside_a_longer_sentence():
    _clean(VIDEO_A)
    try:
        PDS.assign_name(VIDEO_A, "track_1", "Aarav")
        out = PRR.resolve_question("Show Aarav's heatmap please", VIDEO_A, _labels())
        assert [p["track_id"] for p in out["players"]] == ["track_1"]
    finally:
        _clean(VIDEO_A)


def test_30_only_labels_that_exist_are_treated_as_names():
    """
    A question mentioning somebody who is not in this footage yields no reference for
    them, which is the truthful outcome rather than a guess at which word is a name.
    """
    out = PRR.resolve_question("How did Priya perform?", VIDEO_A, _labels())
    assert out["players"] == []


def test_31_the_same_player_named_twice_is_one_player():
    _clean(VIDEO_A)
    try:
        PDS.assign_name(VIDEO_A, "track_1", "Aarav")
        out = PRR.resolve_question("Compare Aarav and Aarav", VIDEO_A, _labels())
        assert len(out["players"]) == 1
    finally:
        _clean(VIDEO_A)


def test_32_an_ambiguous_reference_blocks_the_question():
    out = PRR.resolve_question("How did the yellow player do?", VIDEO_A,
                               _labels(), _shared_colours())
    assert out["blocked"] is True
    assert out["needs_selection"]


# ==================================================== 6. no model during resolution
def test_33_the_resolver_never_imports_a_model():
    src = _src(SERVICE)
    for forbidden in ("ai_coach", "llm_service", "narration", "transformers",
                      "tokenizer", "generate("):
        assert forbidden not in src, forbidden


def test_34_the_resolver_is_deterministic():
    src = _src(SERVICE)
    for forbidden in ("random", "shuffle", "sample("):
        assert forbidden not in src.lower(), forbidden
    first = PRR.resolve_player_reference("Player 2", VIDEO_A, _labels())
    second = PRR.resolve_player_reference("Player 2", VIDEO_A, _labels())
    assert first["track_id"] == second["track_id"]


def test_35_the_chat_resolves_players_before_it_calls_the_model():
    """
    The chat now reaches the resolver through `coach_question_router`, which runs the
    ordered gate — intent, context, resolution, availability — before a model becomes
    reachable. The guarantee asserted is unchanged and slightly stronger: resolution
    happens BEFORE the model, and so do three further checks.
    """
    src = _src(os.path.join(DASH, "pillars", "coach_dashboard.py"))
    block = src.split("def ask(")[1].split('\ndef ')[0]
    assert block.index("ROUTE.route(") < block.index("AC.coach(")
    router = _src(os.path.join(ROOT, "streamlit_app", "services",
                               "coach_question_router.py"))
    routed = router.split("def route(")[1].split('\ndef ')[0]
    assert "PRR.resolve(" in routed


def test_36_an_ambiguous_question_returns_before_the_model_is_called():
    """The blocked branch is now keyed on the router's status; the guard is the same."""
    src = _src(os.path.join(DASH, "pillars", "coach_dashboard.py"))
    block = src.split("def ask(")[1].split('\ndef ')[0]
    guard = block.split("ROUTE.NEEDS_SELECTION")[1].split("tracks =")[0]
    assert "return" in guard
    assert "AC.coach(" not in guard


def test_37_no_model_answer_is_rendered_while_a_reference_is_ambiguous():
    analysis = _analysis()
    if not analysis:
        return
    tracks = [(b.get("name") or {}).get("track_id")
              for b in PPS.all_bundles(analysis)]
    _clean(analysis, tracks)
    try:
        PDS.assign_name(analysis, tracks[0], "Aarav")
        PDS.assign_name(analysis, tracks[1], "Aarav")
        at = _apptest("overview", {"analysis": analysis,
                                   "cd_question": "How did Aarav perform?"})
        assert not at.exception
        answers = [t for t in _md(at) if "🤖" in t and "recorded" in t]
        assert not answers, "the model must not answer an unresolved reference"
        assert [b.key for b in at.button if b.key.startswith("cd_pick_")]
    finally:
        _clean(analysis, tracks)


def test_38_after_the_user_selects_the_question_is_answered():
    analysis = _analysis()
    if not analysis:
        return
    tracks = [(b.get("name") or {}).get("track_id")
              for b in PPS.all_bundles(analysis)]
    _clean(analysis, tracks)
    try:
        PDS.assign_name(analysis, tracks[0], "Aarav")
        PDS.assign_name(analysis, tracks[1], "Aarav")
        # The stored choice is now a scoped RECORD, not a bare track: it is re-validated
        # against this analysis on every render, so it has to carry the scope it was
        # made in.
        at = _apptest("overview", {
            "analysis": analysis,
            "cd_question": "How did Aarav perform?",
            "cd_confirmed": PRR.selection_record(analysis, tracks[0], "Aarav")})
        assert not at.exception
        answers = [t for t in _md(at) if "🤖" in t and "recorded" in t]
        assert answers, "after an explicit choice the answer is produced"
    finally:
        _clean(analysis, tracks)


# ==================================================== 7. one resolver
def test_39_no_view_bypasses_the_central_resolver():
    """
    Calling `PRR` is correct; calling the descriptor or appearance services directly is
    the bypass, because those know appearance but not names or default labels — a view
    using one would answer "Aarav" questions differently from the rest of the dashboard.
    """
    watched = (glob.glob(os.path.join(DASH, "views", "*.py"))
               + glob.glob(os.path.join(DASH, "pillars", "*.py"))
               + glob.glob(os.path.join(DASH, "components", "*.py"))
               + glob.glob(os.path.join(DASH, "charts", "*.py")))
    for path in watched:
        body = _src(path)
        if os.path.basename(path) == "players.py":
            continue          # the roster's own appearance FILTER, not a reference
        for bypass in ("VD.resolve(", "PR.resolve(", "PR.resolve_pair("):
            assert bypass not in body, (os.path.basename(path), bypass)


def test_40_only_the_surfaces_that_take_a_typed_reference_call_the_resolver():
    """
    Three surfaces accept free text naming a player — two chats and the roster search —
    so three call the resolver. The roster's "Find a player" box was added to this list
    deliberately: it used to call the descriptor service directly, which knew shirt
    colours but not names, so typing "Aarav" there found nobody.

    A chart, a card or a comparison must still not call it: they are handed players, they
    do not work out who was meant.
    """
    callers = sorted(os.path.basename(path)
                     for path in glob.glob(os.path.join(DASH, "**", "*.py"),
                                           recursive=True)
                     if "PRR.resolve" in _src(path))
    assert callers == ["ai_coach.py", "players.py"], callers
    # The unified chat reaches the same resolver through the router, which is still one
    # resolver — the call moved, the number of them did not.
    chat = _src(os.path.join(DASH, "pillars", "coach_dashboard.py"))
    assert "ROUTE.route(" in chat
    for folder in ("charts", "components"):
        for path in glob.glob(os.path.join(DASH, folder, "*.py")):
            assert "PRR." not in _src(path), os.path.basename(path)


def test_41_the_resolver_reads_the_central_label_map():
    src = _src(SERVICE)
    assert "player_labels" in src
    block = src.split("def resolve_player_reference(")[1].split("def extract_references(")[0]
    assert "PDS.USER_ENTERED" in block


def test_42_the_chat_passes_the_central_map_to_the_resolver():
    """
    The map the screen is DISPLAYING is the map the question is resolved against. Two
    maps would let the name on the card and the name in the answer disagree.
    """
    src = _src(os.path.join(DASH, "pillars", "coach_dashboard.py"))
    block = src.split("def ask(")[1].split('\ndef ')[0]
    assert 'ROUTE.route(question, ctx["analysis"], ctx["player_labels"]' in block


# ==================================================== 8. identity discipline
def test_43_the_analytics_key_is_never_the_label():
    _clean(VIDEO_A)
    try:
        PDS.assign_name(VIDEO_A, "track_1", "Aarav")
        out = PRR.resolve_player_reference("Aarav", VIDEO_A, _labels())
        assert out["track_id"] == "track_1"
        assert out["player_id"].endswith("track_1")
        assert "Aarav" not in out["player_id"]
    finally:
        _clean(VIDEO_A)


def test_44_an_appearance_descriptor_is_not_treated_as_a_name():
    """It identifies a track in this video. It is not a personal identity."""
    out = PRR.resolve_player_reference("the yellow shirt player", VIDEO_A,
                                       _labels(), _unique_colours())
    assert out["matched_by"] == PRR.APPEARANCE_DESCRIPTOR
    assert out["matched_by"] != PRR.USER_ENTERED_NAME
    assert out["label"] == "Player 1", "the LABEL stays the display label"
    assert "not a personal identity" in PRR.NOT_A_NAME


def test_45_resolving_by_appearance_does_not_rename_the_player():
    out = PRR.resolve_player_reference("yellow shirt", VIDEO_A, _labels(),
                                       _unique_colours())
    entry = PDS.resolve(VIDEO_A, out["track_id"], TRACKS)
    assert entry["source"] == PDS.DEFAULT
    assert entry["label"] == "Player 1"


def test_46_two_tracks_with_one_name_stay_two_tracks():
    _clean(VIDEO_A)
    try:
        PDS.assign_name(VIDEO_A, "track_1", "Aarav")
        PDS.assign_name(VIDEO_A, "track_2", "Aarav")
        labels = _labels()
        assert labels["track_1"]["track_id"] == "track_1"
        assert labels["track_2"]["track_id"] == "track_2"
        assert labels["track_1"]["label"] != labels["track_2"]["label"]
    finally:
        _clean(VIDEO_A)


def test_47_a_track_id_reference_never_produces_a_track_id_label():
    out = PRR.resolve_player_reference("track_1", VIDEO_A, _labels())
    assert "track" not in str(out["label"]).lower()


# ==================================================== 9. the dashboard
def test_48_the_chat_invites_natural_references():
    src = _src(os.path.join(DASH, "pillars", "coach_dashboard.py"))
    block = src.split("def ask(")[1].split("# ====")[0]
    assert "name a player" in block or "what they were" in block


def test_49_the_selection_cards_show_a_label_and_a_descriptor_never_a_track_id():
    src = _src(os.path.join(DASH, "pillars", "coach_dashboard.py"))
    block = src.split("def selection_cards(")[1].split("def ST_position(")[0]
    assert "PC.descriptor(" in block
    assert "Select player" in block
    assert "Track ID" not in block


def test_50_the_selection_state_is_video_scoped():
    from streamlit_app.services import dashboard_state as DSTATE
    for key in ("cd_question", "cd_confirmed"):
        assert key in DSTATE.SCOPED_KEYS, key


def test_51_a_video_change_clears_the_question_and_the_selection():
    from streamlit_app.services import dashboard_state as DSTATE
    state = {}
    DSTATE.init(state, {"session_id": "one"})
    DSTATE.set_value(state, "cd_question", "How did Aarav perform?",
                     {"session_id": "one"})
    DSTATE.set_value(state, "cd_confirmed", ["track_1"], {"session_id": "one"})
    cleared = DSTATE.init(state, {"session_id": "two"})["cleared"]
    assert "cd_question" in cleared and "cd_confirmed" in cleared
    assert state["cd_question"] is None and state["cd_confirmed"] is None


def test_52_no_screen_shows_a_track_id_outside_the_developer_line():
    analysis = _analysis()
    if not analysis:
        return
    at = _apptest("overview", {"analysis": analysis})
    for text in _md(at):
        assert "Track track_" not in text, text[:120]


# ==================================================== 10. nothing else changed
def test_53_the_resolver_touches_no_analytics():
    """
    Scanned over PARSED code, not raw text.

    The raw scan flagged a comment that named `report_service` in order to say the
    resolver must not select a metric — the ban catching the prose that explains it. The
    rule is unchanged and the tokens are unchanged; only comments and docstrings are now
    excluded, because prose is not a call.
    """
    code = _code_only(SERVICE)
    for forbidden in ("from src.components", "import torch", "cv2.",
                      "player_performance_service", "report_service"):
        assert forbidden not in code, forbidden


def test_54_resolving_a_reference_changes_no_measurement():
    analysis = _analysis()
    if not analysis:
        return
    tracks = [(b.get("name") or {}).get("track_id")
              for b in PPS.all_bundles(analysis)]
    before = json.dumps([b.get("cells") for b in PPS.all_bundles(analysis)],
                        sort_keys=True, default=str)
    PRR.resolve_question("Compare Player 1 and Player 2", analysis,
                         PDS.resolve_all(analysis, tracks))
    after = json.dumps([b.get("cells") for b in PPS.all_bundles(analysis)],
                       sort_keys=True, default=str)
    assert before == after


def test_55_the_resolver_delegates_appearance_rather_than_reimplementing_it():
    """
    A second opinion on which descriptions are unique would eventually disagree with the
    descriptor service, and the disagreement would be a wrong player.
    """
    src = _src(SERVICE)
    assert "VD.resolve(" in src
    for reimplemented in ("shirt_color", "COLOR_GLYPHS", "def _colour"):
        assert reimplemented not in src, reimplemented


if __name__ == "__main__":
    from src.tests._runner import main
    main(dict(globals()), "player_reference_resolution")
