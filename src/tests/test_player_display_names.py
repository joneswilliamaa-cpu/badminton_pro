"""
Player display names: five priorities, one video, and no invented people.

THE FAILURE THIS MODULE EXISTS TO PREVENT
    A real person's name attached to a track that is not them. Every measurement beside it
    would be real, the name would be real, and only the join would be false — which is the
    one error nobody looking at the screen can detect.

    Two routes lead there, and both are tested against:
      · inventing a name where none was supplied;
      · carrying a name from one video into another, because the tracker restarts its
        numbering per video and `track_1` is not the same player twice.

WHAT MAY AND MAY NOT BE PROMOTED
    `APPEARANCE_RESOLVED` means a colour was read. It does NOT mean a person was
    identified, and a resolver that treated it as verification would turn a description
    into a claim about who somebody is. The VERIFIED_IDENTITY priority accepts only a
    record that carries a name AND a verified status AND this video's scope — and no
    component of this pipeline currently produces one, which is asserted rather than
    papered over.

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

from streamlit_app.services import identity_service as IDS                 # noqa: E402
from streamlit_app.services import player_display_service as PDS           # noqa: E402
from streamlit_app.services import player_performance_service as PPS       # noqa: E402
from streamlit_app.services import report_service as RS                    # noqa: E402
from streamlit_app.dashboard.components import navigation as NAV           # noqa: E402

DASH = os.path.join(ROOT, "streamlit_app", "dashboard")
APP = os.path.join(DASH, "app.py")

VIDEO_A = {"session_id": "an_a", "video": r"C:\clips\aaaa1111.mp4", "players": []}
VIDEO_B = {"session_id": "an_b", "video": r"C:\clips\bbbb2222.mp4", "players": []}
TRACKS = ["track_1", "track_2", "track_3"]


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


def _clean(analysis, tracks=TRACKS):
    for track in tracks:
        PDS.clear_name(analysis, track)


def _apptest(section=None, state=None):
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(APP, default_timeout=600)
    if section:
        at.session_state[NAV.STATE_KEY] = section
    for key, value in (state or {}).items():
        at.session_state[key] = value
    at.run()
    return at


def _md(at):
    return [m.value for m in at.markdown
            if isinstance(m.value, str) and "dashboard.css" not in m.value]


def _index(track, colour="YELLOW", source="APPEARANCE"):
    return {"by_track": {track: {"source": source, "color": colour,
                                 "glyph": "🟡",
                                 "label": f"Player in {colour.title()} Shirt"}}}


# ==================================================== 1. the five priorities
def test_01_the_priority_order_is_the_one_the_brief_names():
    """Three tiers: what a person typed, what the pipeline verified, then an ordering."""
    assert PDS.PRIORITY == (PDS.USER_ENTERED, PDS.VERIFIED_IDENTITY, PDS.DEFAULT)


def test_02_a_typed_name_outranks_a_verified_identity():
    """
    Somebody who watched the footage and typed "Aarav" knows something no component of
    this system does. A later pipeline claim must not overwrite them silently.
    """
    record = {"track_id": "1", "identity_status": "VERIFIED",
              "player_name": "Veer", "video_id": "aaaa1111"}
    _clean(VIDEO_A)
    try:
        PDS.assign_name(VIDEO_A, "track_1", "Aarav")
        entry = PDS.resolve(VIDEO_A, "track_1", TRACKS, records=[record])
        assert entry["label"] == "Aarav"
        assert entry["source"] == PDS.USER_ENTERED
    finally:
        _clean(VIDEO_A)


def test_03_a_verified_identity_record_is_used_when_one_exists():
    record = {"track_id": "1", "identity_status": "VERIFIED",
              "player_name": "Veer", "video_id": "aaaa1111"}
    entry = PDS.resolve(VIDEO_A, "track_1", TRACKS, records=[record])
    assert entry["label"] == "Veer"
    assert entry["source"] == PDS.VERIFIED_IDENTITY
    assert entry["verified"] is True


def test_04_appearance_resolved_is_not_treated_as_verified():
    """
    A colour was read. That is not a person being identified, and promoting it here
    would turn a description into a claim about who somebody is.
    """
    record = {"track_id": "1", "identity_status": "APPEARANCE_RESOLVED",
              "player_name": "Veer", "video_id": "aaaa1111"}
    entry = PDS.resolve(VIDEO_A, "track_1", TRACKS, records=[record])
    assert entry["source"] != PDS.VERIFIED_IDENTITY
    assert entry["label"] != "Veer"


def test_05_no_component_of_this_pipeline_produces_a_verified_name():
    """
    Asserted so the report cannot claim a working priority that has never fired. If a
    verified source is ever added, this test is the one that should be updated.
    """
    analysis = _analysis()
    if not analysis:
        return
    for record in IDS.identity_records(analysis) or []:
        assert str(record.get("identity_status", "")).upper() != "VERIFIED"
    assert "unreachable" in PDS.NO_VERIFIED_SOURCE


def test_06_a_user_assigned_name_is_used_when_nothing_stronger_exists():
    _clean(VIDEO_A)
    try:
        PDS.assign_name(VIDEO_A, "track_1", "Aarav")
        entry = PDS.resolve(VIDEO_A, "track_1", TRACKS)
        assert entry["label"] == "Aarav"
        assert entry["source"] == PDS.USER_ENTERED
        assert entry["verified"] is False
    finally:
        _clean(VIDEO_A)


def test_07_an_unverified_name_in_the_analysis_is_not_used():
    """
    A `player_name` sitting in a file with nothing marking it verified is a claim nobody
    checked. It is not a person typing a label and it is not a verified identity, so it
    fires neither tier.
    """
    analysis = dict(VIDEO_A, players=[{"analytics_player_id": "clip:track_1",
                                       "player_name": "Aarav"}])
    _clean(analysis)
    entry = PDS.resolve(analysis, "track_1", TRACKS)
    assert entry["label"] == "Player 1"
    assert entry["source"] == PDS.DEFAULT


def test_08_an_appearance_descriptor_is_never_used_as_a_name():
    """
    "Player in Yellow Shirt" describes what was worn. Letting it occupy the name slot
    merges two systems that have to stay separate — the description still appears, on
    the card subtitle, beside the name rather than as it.
    """
    entry = PDS.resolve(VIDEO_A, "track_1", TRACKS, index=_index("track_1"))
    assert entry["label"] == "Player 1"
    assert entry["source"] == PDS.DEFAULT
    assert "Yellow" not in entry["label"]
    assert "DESCRIPTION, never a player name" in PDS.APPEARANCE_IS_NOT_A_NAME


def test_09_no_appearance_index_can_change_the_name():
    """Neither a unique colour nor a shared one reaches the name."""
    for source in ("APPEARANCE", "TRACK_ID"):
        entry = PDS.resolve(VIDEO_A, "track_1", TRACKS,
                            index=_index("track_1", source=source))
        assert entry["source"] == PDS.DEFAULT, source


def test_10_the_fallback_is_a_player_number_not_a_track_id():
    entry = PDS.resolve(VIDEO_A, "track_1", TRACKS)
    assert entry["label"] == "Player 1"
    assert "track" not in entry["label"].lower()


# ==================================================== 2. deterministic numbering
def test_11_the_fallback_numbering_follows_the_track_order():
    """track_1, track_2, track_4 -> Player 1, Player 2, Player 3. Never a random order."""
    tracks = ["track_1", "track_2", "track_4"]
    names = PDS.resolve_all(VIDEO_A, tracks)
    assert [names[t]["label"] for t in tracks] == [
        "Player 1", "Player 2", "Player 3"]


def test_12_the_numbering_does_not_depend_on_the_order_asked_in():
    forward = PDS.resolve_all(VIDEO_A, ["track_1", "track_2", "track_9"])
    backward = PDS.resolve_all(VIDEO_A, ["track_9", "track_2", "track_1"])
    assert {t: e["label"] for t, e in forward.items()} == \
        {t: e["label"] for t, e in backward.items()}


def test_13_the_numbering_sorts_numerically_not_lexicographically():
    names = PDS.resolve_all(VIDEO_A, ["track_10", "track_2"])
    assert names["track_2"]["label"] == "Player 1"
    assert names["track_10"]["label"] == "Player 2"


def test_14_a_non_numeric_track_still_gets_a_stable_position():
    names = PDS.resolve_all(VIDEO_A, ["track_2", "track_a"])
    assert names["track_2"]["label"] == "Player 1"
    assert names["track_a"]["label"] == "Player 2"


# ==================================================== 3. cross-video isolation
def test_15_the_same_track_id_in_another_video_gets_another_name():
    """The mandatory case: Video A track_1 is Aarav, Video B track_1 is not."""
    _clean(VIDEO_A)
    _clean(VIDEO_B)
    try:
        PDS.assign_name(VIDEO_A, "track_1", "Aarav")
        PDS.assign_name(VIDEO_B, "track_1", "Veer")
        assert PDS.resolve(VIDEO_A, "track_1", TRACKS)["label"] == "Aarav"
        assert PDS.resolve(VIDEO_B, "track_1", TRACKS)["label"] == "Veer"
    finally:
        _clean(VIDEO_A)
        _clean(VIDEO_B)


def test_16_a_name_from_one_video_never_appears_in_another():
    _clean(VIDEO_A)
    _clean(VIDEO_B)
    try:
        PDS.assign_name(VIDEO_A, "track_1", "Aarav")
        other = PDS.resolve(VIDEO_B, "track_1", TRACKS)
        assert other["label"] == "Player 1"
        assert other["source"] == PDS.DEFAULT
    finally:
        _clean(VIDEO_A)


def test_17_the_same_video_under_a_different_analysis_does_not_inherit():
    """The key is video AND analysis AND track. Two of three is not a match."""
    rerun = dict(VIDEO_A, session_id="an_a_rerun")
    _clean(VIDEO_A)
    _clean(rerun)
    try:
        PDS.assign_name(VIDEO_A, "track_1", "Aarav")
        assert PDS.resolve(rerun, "track_1", TRACKS)["source"] == PDS.DEFAULT
    finally:
        _clean(VIDEO_A)


def test_18_an_identity_record_from_another_video_is_rejected():
    record = {"track_id": "1", "identity_status": "VERIFIED",
              "player_name": "Veer", "video_id": "bbbb2222"}
    entry = PDS.resolve(VIDEO_A, "track_1", TRACKS, records=[record])
    assert entry["source"] != PDS.VERIFIED_IDENTITY


def test_19_the_scoped_entry_point_refuses_a_mismatched_scope():
    _clean(VIDEO_A)
    try:
        PDS.assign_name(VIDEO_A, "track_1", "Aarav")
        assert PDS.get_display_name("an_a", "aaaa1111", "track_1", VIDEO_A,
                                    TRACKS) == "Aarav"
        # the analysis is Video A, but the caller claims Video B's scope
        assert PDS.get_display_name("an_b", "bbbb2222", "track_1", VIDEO_A,
                                    TRACKS) == "Player 1"
    finally:
        _clean(VIDEO_A)


def test_20_every_resolution_reports_that_it_is_video_scoped():
    assert PDS.resolve(VIDEO_A, "track_1", TRACKS)["video_scoped"] is True


# ==================================================== 4. the result object
def test_21_the_result_carries_the_five_fields_the_brief_specifies():
    entry = PDS.resolve(VIDEO_A, "track_1", TRACKS)
    for field in ("label", "source", "verified", "video_scoped", "track_id"):
        assert field in entry, field


def test_22_the_track_id_travels_with_the_name():
    """The AI must never receive a name without the correct underlying track mapping."""
    entry = PDS.resolve(VIDEO_A, "track_2", TRACKS)
    assert entry["track_id"] == "track_2"


def test_23_only_a_supplied_name_claims_to_name_a_person():
    assert PDS.NAMES_A_PERSON == (PDS.USER_ENTERED, PDS.VERIFIED_IDENTITY)
    assert PDS.resolve(VIDEO_A, "track_1", TRACKS)["names_a_person"] is False
    entry = PDS.resolve(VIDEO_A, "track_1", TRACKS, index=_index("track_1"))
    assert entry["names_a_person"] is False, "a description is not a person"


def test_24_a_display_name_is_never_a_verified_identity_unless_it_says_so():
    for entry in PDS.resolve_all(VIDEO_A, TRACKS).values():
        assert entry["verified"] is False


# ==================================================== 5. duplicates
def test_25_two_players_with_the_same_name_are_not_merged():
    _clean(VIDEO_A)
    try:
        PDS.assign_name(VIDEO_A, "track_1", "Aarav")
        PDS.assign_name(VIDEO_A, "track_2", "Aarav")
        names = PDS.resolve_all(VIDEO_A, TRACKS)
        assert names["track_1"]["label"] != names["track_2"]["label"]
        assert names["track_1"]["track_id"] == "track_1"
        assert names["track_2"]["track_id"] == "track_2"
    finally:
        _clean(VIDEO_A)


def test_26_a_duplicated_name_is_disambiguated_not_replaced():
    _clean(VIDEO_A)
    try:
        PDS.assign_name(VIDEO_A, "track_1", "Aarav")
        PDS.assign_name(VIDEO_A, "track_2", "Aarav")
        names = PDS.resolve_all(VIDEO_A, TRACKS)
        for track in ("track_1", "track_2"):
            assert names[track]["label"].startswith("Aarav · ")
            assert names[track]["duplicate_of"] == "Aarav"
    finally:
        _clean(VIDEO_A)


def test_27_a_unique_name_is_left_alone():
    _clean(VIDEO_A)
    try:
        PDS.assign_name(VIDEO_A, "track_1", "Aarav")
        assert PDS.resolve_all(VIDEO_A, TRACKS)["track_1"]["label"] == "Aarav"
    finally:
        _clean(VIDEO_A)


# ==================================================== 6. the store
def test_28_an_empty_name_clears_rather_than_stores_a_blank():
    _clean(VIDEO_A)
    try:
        PDS.assign_name(VIDEO_A, "track_1", "Aarav")
        PDS.assign_name(VIDEO_A, "track_1", "   ")
        entry = PDS.resolve(VIDEO_A, "track_1", TRACKS)
        assert entry["source"] == PDS.DEFAULT
        assert entry["label"] == "Player 1"
    finally:
        _clean(VIDEO_A)


def test_29_a_name_is_trimmed_and_bounded():
    _clean(VIDEO_A)
    try:
        PDS.assign_name(VIDEO_A, "track_1", "  Aarav   Sharma  ")
        assert PDS.resolve(VIDEO_A, "track_1", TRACKS)["label"] == "Aarav Sharma"
        PDS.assign_name(VIDEO_A, "track_1", "x" * 200)
        assert len(PDS.resolve(VIDEO_A, "track_1",
                               TRACKS)["label"]) <= PDS.MAX_NAME
    finally:
        _clean(VIDEO_A)


def test_30_the_store_is_written_atomically():
    """A half-written file reads as "no names", silently renaming every player back."""
    src = _src(os.path.join(ROOT, "streamlit_app", "services",
                            "player_display_service.py"))
    block = src.split("def _write_store(")[1].split("def clean_name(")[0]
    assert "os.replace(" in block
    assert "NamedTemporaryFile" in block


def test_31_the_store_is_not_an_analysis_file():
    """Names are a display preference. Writing them into an analysis would edit evidence."""
    assert PDS.STORE.endswith("player_names.json")
    assert os.path.join("outputs", "analysis") not in PDS.STORE


# ==================================================== 7. nothing invented
def test_32_no_name_is_generated_from_a_track_id():
    """
    A name is supplied or it is not. There is no generator, no name list and no
    randomness anywhere in the resolver — the only strings it can produce that were not
    given to it are "Player N".
    """
    # Checked against what the module IMPORTS and CALLS, not against its prose: the
    # resolver's own docstring says "never a random order", which is the promise rather
    # than a violation of it.
    import ast as _ast
    tree = _ast.parse(_src(os.path.join(ROOT, "streamlit_app", "services",
                                        "player_display_service.py")))
    imported = set()
    for node in _ast.walk(tree):
        if isinstance(node, _ast.Import):
            imported.update(n.name.split(".")[0] for n in node.names)
        elif isinstance(node, _ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    for generator in ("random", "faker", "uuid", "secrets", "names"):
        assert generator not in imported, generator
    # The only literal a fallback can build.
    assert PDS.FALLBACK_PREFIX == "Player"
    made_up = {e["label"] for e in PDS.resolve_all(VIDEO_A, TRACKS).values()}
    assert made_up == {"Player 1", "Player 2", "Player 3"}


def test_33_the_fallback_claims_nothing_but_an_ordering():
    entry = PDS.resolve(VIDEO_A, "track_3", TRACKS)
    assert entry["label"] == "Player 3"
    assert entry["names_a_person"] is False
    assert entry["verified"] is False


def test_34_the_service_states_that_a_label_is_not_an_identity():
    assert "not a verified personal identity" in PDS.NOT_A_PERSON
    assert "does not carry to another video" in PDS.NOT_A_PERSON


# ==================================================== 8. presentation helpers
def test_35_relabelling_a_series_changes_only_the_player_field():
    series = {"card_key": "movement_distance", "unit": "meters", "status": "MEASURED",
              "points": [{"player": "Track 1", "value": 19.56, "unit": "meters",
                          "status": "MEASURED", "evidence_id": "ev_x"}],
              "excluded": [{"player": "Track 2", "status": "MISSING"}]}
    out = PDS.relabel_series(series, {"track_1": "Aarav"})
    assert out["points"][0]["value"] == 19.56
    assert out["points"][0]["evidence_id"] == "ev_x"
    assert out["points"][0]["unit"] == "meters"
    assert series["points"][0]["player"] == "Track 1", "the input is not mutated"


def test_36_relabelling_a_sentence_changes_only_the_name():
    analysis = _analysis()
    if not analysis:
        return
    bundles = PPS.all_bundles(analysis)
    original = f"{RS.player_name(bundles[0])} recorded 19.56 m of measured movement."
    track = (bundles[0].get("name") or {}).get("track_id")
    out = PDS.relabel_text(original, {track: "Aarav"}, bundles)
    assert out == "Aarav recorded 19.56 m of measured movement."


def test_37_relabelling_leaves_an_unknown_name_alone():
    series = {"points": [{"player": "Someone Else", "value": 1.0}], "excluded": []}
    out = PDS.relabel_series(series, {"track_1": "Aarav"})
    assert out["points"][0]["player"] == "Someone Else"


# ==================================================== 9. the dashboard uses it
def test_38_the_dashboard_resolves_names_in_one_place():
    """
    Every view reads `ctx["labels"]`. A page that decided for itself is how two screens
    end up disagreeing about who they are describing.
    """
    src = _src(os.path.join(DASH, "state.py"))
    assert "PDS.resolve_all(" in src
    for path in glob.glob(os.path.join(DASH, "views", "*.py")) + \
            glob.glob(os.path.join(DASH, "pillars", "*.py")):
        body = _src(path)
        assert "PDS.resolve(" not in body, os.path.basename(path)
        assert "PDS.resolve_all(" not in body, os.path.basename(path)


def test_39_the_context_carries_the_central_label_map():
    """`ctx["player_labels"]` is the map every view consumes."""
    analysis = _analysis()
    if not analysis:
        return
    from streamlit_app.dashboard import state as ST
    context = ST.context(analysis)
    assert context["labels"] and context["player_labels"]
    for track, name in context["labels"].items():
        assert context["tracks"][name] == track
        entry = context["player_labels"][track]
        assert entry["track_id"] == track
        assert entry["label"] == name
        assert entry["source"] in PDS.PRIORITY


def test_40_no_screen_shows_a_raw_track_id_outside_the_developer_line():
    analysis = _analysis()
    if not analysis:
        return
    for section in ("overview", "performance", "players", "analytics"):
        for text in _md(_apptest(section, {"analysis": analysis})):
            if "Track ID:" in text:
                continue
            assert "Track track_" not in text, (section, text[:120])


def test_41_the_player_screens_show_a_player_number_not_a_track():
    analysis = _analysis()
    if not analysis:
        return
    blob = " ".join(_md(_apptest("players", {"analysis": analysis})))
    assert "Player 1" in blob


def test_42_an_assigned_name_reaches_every_screen():
    analysis = _analysis()
    if not analysis:
        return
    tracks = [(b.get("name") or {}).get("track_id")
              for b in PPS.all_bundles(analysis)]
    _clean(analysis, tracks)
    try:
        PDS.assign_name(analysis, tracks[0], "Aarav")
        for section in ("overview", "players", "analytics"):
            blob = " ".join(_md(_apptest(section, {"analysis": analysis})))
            assert "Aarav" in blob, section
    finally:
        _clean(analysis, tracks)


def test_43_the_comparison_sentences_use_the_display_names():
    analysis = _analysis()
    if not analysis:
        return
    tracks = [(b.get("name") or {}).get("track_id")
              for b in PPS.all_bundles(analysis)]
    if len(tracks) < 2:
        return
    _clean(analysis, tracks)
    try:
        PDS.assign_name(analysis, tracks[0], "Aarav")
        PDS.assign_name(analysis, tracks[1], "Veer")
        at = _apptest("compare", {"analysis": analysis,
                                  "bd_compare_a": tracks[0],
                                  "bd_compare_b": tracks[1]})
        blob = " ".join(_md(at))
        assert "Aarav" in blob and "Veer" in blob
        assert re.search(r"(Aarav|Veer) recorded [\d.]+ m of measured movement", blob)
        assert "Track 1 recorded" not in blob
    finally:
        _clean(analysis, tracks)


def test_44_the_developer_line_keeps_the_track_id_reachable():
    """Hiding the identifier from a reader must not remove it from the audit trail."""
    analysis = _analysis()
    if not analysis:
        return
    at = _apptest("analytics", {"analysis": analysis})
    # The identity block is rendered as captions, not markdown.
    blob = " ".join(c.value for c in at.caption if isinstance(c.value, str))
    assert "Track ID:" in blob
    assert re.search(r"Track ID: `?track_\d", blob)


def test_45_the_name_editor_exists_and_is_scoped():
    src = _src(os.path.join(DASH, "views", "players.py"))
    assert "def name_editor(" in src
    assert "PDS.assign_name(" in src and "PDS.clear_name(" in src
    assert "PDS.NOT_A_PERSON" in src


# ==================================================== 10. nothing else changed
def test_46_the_evidence_layer_still_uses_technical_identifiers():
    analysis = _analysis()
    if not analysis:
        return
    for bundle in PPS.all_bundles(analysis):
        assert (bundle.get("name") or {}).get("track_id", "").startswith("track_")
        assert ":" in bundle["player_id"]
        for cell in (bundle.get("cells") or {}).values():
            assert str(cell.get("evidence_id", "")).startswith("ev_")


def test_47_naming_a_player_changes_no_measurement():
    analysis = _analysis()
    if not analysis:
        return
    tracks = [(b.get("name") or {}).get("track_id")
              for b in PPS.all_bundles(analysis)]
    before = json.dumps([b.get("cells") for b in PPS.all_bundles(analysis)],
                        sort_keys=True, default=str)
    _clean(analysis, tracks)
    try:
        PDS.assign_name(analysis, tracks[0], "Aarav")
        after = json.dumps([b.get("cells") for b in PPS.all_bundles(analysis)],
                           sort_keys=True, default=str)
        assert before == after
    finally:
        _clean(analysis, tracks)


def test_48_the_service_touches_no_pipeline():
    src = _src(os.path.join(ROOT, "streamlit_app", "services",
                            "player_display_service.py"))
    for forbidden in ("from src.components", "import torch", "cv2.", "YOLO("):
        assert forbidden not in src, forbidden


def test_49_the_report_service_still_names_players_its_own_way():
    """
    The engine is untouched: it keeps saying "Track 1", and the display layer relabels
    on the way out. That is what keeps a name change from being an evidence change.
    """
    analysis = _analysis()
    if not analysis:
        return
    bundles = PPS.all_bundles(analysis)
    assert RS.player_name(bundles[0]).startswith("Track ")


def test_50_a_name_is_never_the_primary_key():
    """Internally a player is video + analysis + track, never the label on the screen."""
    src = _src(os.path.join(ROOT, "streamlit_app", "services",
                            "player_display_service.py"))
    block = src.split("def scope_key(")[1].split("def bare_track(")[0]
    assert "video" in block and "analysis" in block and "track_id" in block
    assert PDS.scope_key("v", "a", "track_1") == "v::a::track_1"


# ==================================================== 11. the brief's entry points
def test_51_the_documented_resolver_returns_label_source_and_track():
    entry = PDS.resolve_player_display_name("aaaa1111", "an_a", "track_1", VIDEO_A,
                                            TRACKS)
    assert set(entry) >= {"label", "source", "track_id"}
    assert entry["track_id"] == "track_1"
    assert entry["source"] in PDS.PRIORITY


def test_52_the_documented_resolver_refuses_a_mismatched_scope():
    _clean(VIDEO_A)
    try:
        PDS.assign_name(VIDEO_A, "track_1", "Aarav")
        same = PDS.resolve_player_display_name("aaaa1111", "an_a", "track_1", VIDEO_A,
                                               TRACKS)
        assert same["label"] == "Aarav"
        other = PDS.resolve_player_display_name("bbbb2222", "an_b", "track_1", VIDEO_A,
                                                TRACKS)
        assert other["label"] == "Player 1"
        assert other["source"] == PDS.DEFAULT
        assert other.get("scope_refused") is True
    finally:
        _clean(VIDEO_A)


def test_53_the_label_map_is_keyed_by_track_never_by_name():
    """
    Two players may share a name and a name may change; a track id may not. Keying by
    the label would merge them the moment somebody typed the same name twice.
    """
    labels = PDS.resolve_player_labels("aaaa1111", "an_a", TRACKS, VIDEO_A)
    assert set(labels) == set(TRACKS)
    for track, entry in labels.items():
        assert entry["track_id"] == track


def test_54_the_label_map_accepts_bundles_or_bare_track_ids():
    analysis = _analysis()
    if not analysis:
        return
    bundles = PPS.all_bundles(analysis)
    from_bundles = PDS.resolve_player_labels(
        PDS.video_id(analysis), PDS.analysis_id(analysis), bundles, analysis)
    tracks = [(b.get("name") or {}).get("track_id") for b in bundles]
    from_tracks = PDS.resolve_player_labels(
        PDS.video_id(analysis), PDS.analysis_id(analysis), tracks, analysis)
    assert {k: v["label"] for k, v in from_bundles.items()} == \
        {k: v["label"] for k, v in from_tracks.items()}


# ==================================================== 12. the court chart
def test_55_the_court_legend_uses_display_names():
    """
    `court_points` labels each position with the report service's own player name. The
    per-player court view must show what every other screen shows.
    """
    from streamlit_app.ui import badminton_court as BC
    points = [{"player": "Track 1", "x": 3.0, "y": 3.0},
              {"player": "Track 2", "x": 4.0, "y": 9.0}]
    figure = BC.create_court_scatter(points, names={"Track 1": "Aarav",
                                                    "Track 2": "Player 2"})
    assert {t.name for t in figure.data} == {"Aarav", "Player 2"}


def test_56_an_unmapped_court_label_is_left_alone():
    from streamlit_app.ui import badminton_court as BC
    points = [{"player": "Track 9", "x": 3.0, "y": 3.0}]
    figure = BC.create_court_scatter(points, names={"Track 1": "Aarav"})
    assert [t.name for t in figure.data] == ["Track 9"]


def test_57_the_court_name_map_joins_the_service_name_to_the_display_name():
    analysis = _analysis()
    if not analysis:
        return
    from streamlit_app.dashboard import state as ST
    from streamlit_app.dashboard.pillars import pillar_layout as PLR
    context = ST.context(analysis)
    mapping = PLR.court_names(context, context["bundles"])
    for bundle in context["bundles"]:
        track = (bundle.get("name") or {}).get("track_id")
        assert mapping[RS.player_name(bundle)] == context["labels"][track]


# ==================================================== 13. the advanced drawer
def test_58_the_drawer_states_the_label_source_and_the_analysis():
    """
    The field names are now the ones the central-resolution brief specifies, and they
    come from `player_reference_resolver.advanced_details` rather than being assembled
    in the drawer — so the audit trail names a player the same way the resolver does.
    "Player label source" became "Label Source" and "Player Label" was added.
    """
    analysis = _analysis()
    if not analysis:
        return
    at = _apptest("analytics", {"analysis": analysis})
    captions = " ".join(c.value for c in at.caption if isinstance(c.value, str))
    for field in ("Player Label:", "Label Source:", "Track ID:", "Analysis ID:"):
        assert field in captions, field


def test_59_the_source_shown_is_the_resolvers_own():
    analysis = _analysis()
    if not analysis:
        return
    tracks = [(b.get("name") or {}).get("track_id")
              for b in PPS.all_bundles(analysis)]
    _clean(analysis, tracks)
    try:
        PDS.assign_name(analysis, tracks[0], "Aarav")
        at = _apptest("analytics", {"analysis": analysis})
        captions = " ".join(c.value for c in at.caption if isinstance(c.value, str))
        assert "USER_ENTERED" in captions
    finally:
        _clean(analysis, tracks)


# ==================================================== 14. one resolver, everywhere
def test_60_no_component_resolves_a_name_for_itself():
    """
    Player cards, charts, selectors, the coach and the comparison reports all read the
    one map. A component that resolved its own would eventually disagree with the others
    about who it is describing.
    """
    watched = (glob.glob(os.path.join(DASH, "views", "*.py"))
               + glob.glob(os.path.join(DASH, "pillars", "*.py"))
               + glob.glob(os.path.join(DASH, "components", "*.py"))
               + glob.glob(os.path.join(DASH, "charts", "*.py")))
    for path in watched:
        body = _src(path)
        if os.path.basename(path) == "players.py":
            continue          # the name EDITOR writes names; it does not resolve them
        for forbidden in ("PDS.resolve(", "PDS.resolve_all(",
                          "PDS.resolve_player_display_name(",
                          "PDS.resolve_player_labels("):
            assert forbidden not in body, (os.path.basename(path), forbidden)


def test_61_the_editor_only_writes_names_it_does_not_resolve_them():
    body = _src(os.path.join(DASH, "views", "players.py"))
    assert "PDS.assign_name(" in body and "PDS.clear_name(" in body
    assert "PDS.resolve(" not in body and "PDS.resolve_all(" not in body


def test_62_removing_a_name_returns_the_default_and_keeps_the_track():
    _clean(VIDEO_A)
    try:
        PDS.assign_name(VIDEO_A, "track_1", "Aarav")
        assert PDS.resolve(VIDEO_A, "track_1", TRACKS)["label"] == "Aarav"
        PDS.clear_name(VIDEO_A, "track_1")
        entry = PDS.resolve(VIDEO_A, "track_1", TRACKS)
        assert entry["label"] == "Player 1"
        assert entry["source"] == PDS.DEFAULT
        assert entry["track_id"] == "track_1", "the track survives the rename"
    finally:
        _clean(VIDEO_A)


if __name__ == "__main__":
    from src.tests._runner import main
    main(dict(globals()), "player_display_names")
