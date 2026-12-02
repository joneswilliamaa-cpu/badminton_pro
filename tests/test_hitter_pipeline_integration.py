"""
Hitter evidence wired into the real contact/stroke result path
(BADMINTON-PRODUCTION-READINESS-003, phase B2; defect O1).

Two kinds of test. The unit tests feed `hitter_evidence_service.apply` hand-built results in the
shape the contact service returns. The path tests go through the accessor every page uses
(`views/contact_stroke.result_for`) on the generated singles analysis and then read the
consumers: the canonical rally set, the Contact & Stroke page and the report.

SYNTHETIC_ONLY. A pass shows the states reach every consumer and that no hitter is forced. It
says nothing about hitter accuracy on real play.
"""
from __future__ import annotations

import copy
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import hitter_evidence_service as HES        # noqa: E402

HALF = {"top": "PLAYER_01", "bottom": "PLAYER_02"}


def _contact(frame, side, geometric="same", confidence=0.9, player="auto"):
    geometric = side if geometric == "same" else geometric
    return {"frame": frame, "clock": "0:00", "side": side, "side_geometric": geometric,
            "player_confidence": confidence, "confidence": 0.95,
            "player_id": HALF.get(side) if player == "auto" else player}


def _result(contacts, fps=30.0):
    events = [{"frame_id": c["frame"], "player_id": c["player_id"], "contact": True}
              for c in contacts]
    strokes = [{"frame": c["frame"], "player_id": c["player_id"]} for c in contacts]
    sequence = [{"order": i + 1, "frame": c["frame"], "player_id": c["player_id"]}
                for i, c in enumerate(contacts)]
    return {"fps": fps, "contact": {"events": contacts}, "stroke": {"events": strokes},
            "events": events,
            "rally": {"available": True, "source": "rally_segmenter_over_detected_contacts",
                      "rallies": [{"number": 1, "start_seconds": 0.5, "end_seconds": 60.0,
                                   "duration_seconds": 59.5, "sequence": sequence,
                                   "stroke_count": len(sequence)}], "total": 1}}


def _states(result):
    return [c["hitter_state"] for c in result["contact"]["events"]]


# ------------------------------------------------------------------ the states
def test_01_a_detected_contact_with_agreeing_cues_is_confirmed():
    out = HES.apply(_result([_contact(30, "bottom"), _contact(60, "top")]))
    assert _states(out) == [HES.CONFIRMED, HES.CONFIRMED]
    first = out["contact"]["events"][0]
    assert first["hitter_player_id"] == "PLAYER_02" and first["hitter_candidates"] == ["bottom"]
    assert first["decoder_player_id"] == "PLAYER_02" and first["player_id"] == "PLAYER_02"


def test_02_after_a_missed_contact_the_sequence_alone_names_nobody():
    # 30 -> 100 is 2.3 s: a contact was probably missed. The next contact has no position cue.
    out = HES.apply(_result([_contact(30, "bottom"), _contact(100, "top", geometric=None)]))
    second = out["contact"]["events"][1]
    assert second["hitter_state"] == HES.HITTER_UNKNOWN
    assert second["hitter_player_id"] is None and second["missed_contact_before"] is True
    assert second["hitter_reason"] == "ONLY_SEQUENCE_CUE_AFTER_PROBABLE_MISSED_CONTACT"
    # owner decision 2 (round 006, P03): the legacy field is blank; the answer is kept for audit
    assert second["player_id"] is None and second["decoder_player_id"] == "PLAYER_01"
    gaps = out["hitter_attribution"]["inferred_gaps"]
    assert len(gaps) == 1 and gaps[0]["hitter_side"] is None
    assert gaps[0]["hitter_state"] == HES.HITTER_UNKNOWN, "an inferred contact has no hitter"


def test_03_a_missed_contact_never_makes_the_previous_hitter_the_hitter():
    contacts = [_contact(30, "bottom"), _contact(100, "bottom", geometric=None),
                _contact(170, "bottom", geometric=None)]
    out = HES.apply(_result(contacts))
    for row in out["contact"]["events"][1:]:
        assert row["hitter_state"] == HES.HITTER_UNKNOWN and row["hitter_player_id"] is None


def test_04_a_delayed_contact_with_agreeing_cues_re_anchors_the_rally():
    contacts = [_contact(30, "bottom"), _contact(100, "top", geometric=None),
                _contact(130, "bottom"), _contact(160, "top", geometric=None)]
    out = HES.apply(_result(contacts))
    assert _states(out) == [HES.CONFIRMED, HES.HITTER_UNKNOWN, HES.CONFIRMED, HES.INFERRED]
    assert out["contact"]["events"][3]["hitter_player_id"] == "PLAYER_01"


def test_05_an_occluded_shuttle_leaves_only_the_sequence_and_that_is_an_inference():
    out = HES.apply(_result([_contact(30, "bottom"), _contact(60, "top", geometric=None)]))
    second = out["contact"]["events"][1]
    assert second["hitter_state"] == HES.INFERRED, "never CONFIRMED without a position cue"
    assert second["hitter_basis"] == "sequence_only_no_position_cue"


def test_06_disagreeing_cues_and_low_confidence_are_uncertain_with_both_candidates_kept():
    out = HES.apply(_result([_contact(30, "top", geometric="bottom"),
                             _contact(60, "bottom", geometric=None, confidence=0.41)]))
    crossing, weak = out["contact"]["events"]
    assert crossing["hitter_state"] == HES.UNCERTAIN and crossing["hitter_player_id"] is None
    assert crossing["hitter_candidates"] == ["bottom", "top"]
    assert weak["hitter_state"] == HES.UNCERTAIN
    assert weak["hitter_reason"] == "CONFIDENCE_BELOW_THRESHOLD"


def test_07_a_missing_player_track_and_a_missing_side_are_unknown():
    out = HES.apply(_result([_contact(30, "bottom", player=None),
                             _contact(60, None, geometric=None, player=None)]))
    no_track, no_side = out["contact"]["events"]
    assert no_track["hitter_state"] == HES.HITTER_UNKNOWN
    assert no_track["hitter_reason"] == HES.REASON_NO_TRACK
    assert no_side["hitter_state"] == HES.HITTER_UNKNOWN and no_side["hitter_candidates"] == []


def test_08_a_low_confidence_court_mapping_gives_no_position_cue_and_no_confirmation():
    """When the court fit is unusable the contact service publishes no geometric side."""
    contacts = [_contact(30 + 25 * i, "bottom" if i % 2 == 0 else "top", geometric=None)
                for i in range(6)]
    out = HES.apply(_result(contacts))
    assert HES.CONFIRMED not in _states(out)
    assert set(_states(out)) == {HES.INFERRED}


def test_09_invalid_frame_numbers_are_unknown_and_break_nothing():
    contacts = [_contact(30, "bottom"), _contact(None, "top"), _contact(-5, "top"),
                _contact("60", "top"), _contact(True, "top"), _contact(60, "top")]
    out = HES.apply(_result(contacts))
    assert _states(out) == [HES.CONFIRMED, HES.HITTER_UNKNOWN, HES.HITTER_UNKNOWN,
                            HES.HITTER_UNKNOWN, HES.HITTER_UNKNOWN, HES.CONFIRMED]
    for row in out["contact"]["events"][1:5]:
        assert row["hitter_reason"] == HES.REASON_INVALID_FRAME and row["hitter_player_id"] is None


def test_10_doubles_partner_overlap_downgrades_a_named_hitter_to_uncertain():
    doubt = lambda frame, ref: "PARTNER_OVERLAP" if frame >= 60 and ref == "D1" else None  # noqa: E731
    contacts = [_contact(30, "bottom", player="D1"), _contact(60, "top", player="D3"),
                _contact(90, "bottom", player="D1"), _contact(120, "top", player="D3")]
    out = HES.apply(_result(contacts), doubt)
    assert _states(out) == [HES.CONFIRMED, HES.CONFIRMED, HES.UNCERTAIN, HES.CONFIRMED]
    third = out["contact"]["events"][2]
    assert third["hitter_reason"] == HES.REASON_SLOT_UNCERTAIN and third["hitter_player_id"] is None
    # the identity is not swapped or rewritten: the decoder's D1 is kept for audit, and the
    # legacy field is blank for an uncertain hitter (owner decision 2, round 006, P03)
    assert third["decoder_player_id"] == "D1" and third["player_id"] is None


def test_11_the_layer_never_upgrades_and_never_invents_a_contact():
    contacts = [_contact(30, "bottom"), _contact(100, "top", geometric=None)]
    result = _result(contacts)
    out = HES.apply(result)
    assert len(out["contact"]["events"]) == len(result["contact"]["events"]) == 2
    assert out["hitter_attribution"]["contacts"] == 2
    assert out["hitter_attribution"]["named"] + out["hitter_attribution"]["not_named"] == 2


# ------------------------------------------------------------------ propagation
def test_12_the_state_reaches_the_stroke_event_the_match_event_and_the_rally_step():
    out = HES.apply(_result([_contact(30, "bottom"), _contact(100, "top", geometric=None)]))
    for collection, key in ((out["stroke"]["events"], "frame"), (out["events"], "frame_id")):
        by_frame = {row[key]: row for row in collection}
        assert by_frame[30]["hitter_state"] == HES.CONFIRMED
        assert by_frame[100]["hitter_state"] == HES.HITTER_UNKNOWN
        assert by_frame[100]["hitter_player_id"] is None
    steps = out["rally"]["rallies"][0]["sequence"]
    assert [s["hitter_state"] for s in steps] == [HES.CONFIRMED, HES.HITTER_UNKNOWN]
    assert [s["hitter_player_id"] for s in steps] == ["PLAYER_02", None]


def test_13_the_input_is_not_modified_and_applying_twice_changes_nothing():
    result = _result([_contact(30, "bottom"), _contact(60, "top", geometric="bottom")])
    before = copy.deepcopy(result)
    once = HES.apply(result)
    assert result == before, "the cached result was modified in place"
    assert HES.apply(once) is once


def test_14_no_contact_means_not_evaluated_not_zero_hitters():
    out = HES.apply({"fps": 30.0, "contact": {"events": []}, "events": [], "rally": {}})
    assert out["hitter_attribution"]["state"] == "NOT_EVALUATED"
    assert HES.summary_sentence(out) is None and HES.rows_for_table(out) == []
    assert HES.apply(None) is None


def test_15_the_sentence_states_exactly_the_counted_states():
    out = HES.apply(_result([_contact(30, "bottom"), _contact(60, "top", geometric="bottom"),
                             _contact(130, "bottom", geometric=None)]))
    text = HES.summary_sentence(out)
    assert text.startswith("1 of 3 detected contacts has a hitter"), text
    assert "1 confirmed" in text and "0 inferred" in text
    assert "2 are not attributed (1 uncertain, 1 unknown)" in text
    assert "1 contact was probably missed" in text


# ------------------------------------------------------------------ the real path
_STATE = {}


def _setup():
    if not _STATE:
        from evaluation.benchmarks import ai_coach as ACB
        from streamlit_app.dashboard.views import contact_stroke as VIEW
        analysis, _truth, ctx = ACB._setup(tempfile.mkdtemp(prefix="hitter_path_"))
        _STATE.update(analysis=analysis, ctx=ctx, result=VIEW.result_for(ctx), view=VIEW)
    return _STATE


def test_16_the_accessor_every_page_uses_returns_contacts_with_a_hitter_state():
    state = _setup()
    result = state["result"]
    block = result["hitter_attribution"]
    assert block["available"] and block["service_version"] == HES.SERVICE_VERSION
    contacts = result["contact"]["events"]
    assert contacts and all(c["hitter_state"] in HES.STATES for c in contacts)
    assert sum(block["counts"].values()) == len(contacts)
    for contact in contacts:
        named = contact["hitter_state"] in HES.NAMES_A_HITTER
        assert (contact["hitter_player_id"] is not None) == named, contact
    # every route to the result is the same function: nothing reaches a page around it
    source = open(state["view"].__file__, encoding="utf-8").read()
    accessor = source.split("def result_for(ctx):")[1].split("\ndef ")[0]
    assert "with_hitter_evidence(_result(ctx), ctx)" in accessor
    assert "CRS.publish(" in accessor, "the canonical set must be built from the annotated result"
    # the page itself, and the canonical-rally helper, go through the public accessor; the
    # internal `_result` (frozen to the legacy output by existing tests) is called nowhere else
    import re
    uses = re.findall(r"(?<![A-Za-z_])_result\(ctx\)", source)
    assert len(uses) == 2, "a route around result_for exists (definition + one call expected)"
    render = source.split("def render(ctx)")[1]
    assert "result = result_for(ctx)" in render and "= _result(ctx)" not in render
    # and outside this module every page calls result_for
    views = os.path.dirname(state["view"].__file__)
    for name in os.listdir(views):
        if name.endswith(".py") and name != "contact_stroke.py":
            text = open(os.path.join(views, name), encoding="utf-8").read()
            assert "CS._result(" not in text and "contact_stroke._result(" not in text, name


def test_17_the_pinned_contact_service_and_decoder_were_not_edited():
    import hashlib
    import json
    baseline = json.load(open(os.path.join(ROOT, "outputs", "contact_stroke",
                                           "production_baseline.json"), encoding="utf-8"))
    text = json.dumps(baseline)
    for rel in ("src/contact/association.py", "src/contact/detect.py"):
        digest = hashlib.sha256(open(os.path.join(ROOT, rel), "rb").read()).hexdigest()
        assert digest in text, "%s no longer matches its pinned hash" % rel


def test_18_the_canonical_rally_set_carries_the_same_states():
    from streamlit_app.services import canonical_rally_service as CRS
    state = _setup()
    by_frame = {c["frame"]: c for c in state["result"]["contact"]["events"]}
    seen = 0
    for record in CRS.for_frames(state["ctx"]["frames"])["rallies"]:
        for ref in record["hitter_refs"]:
            contact = by_frame[ref["frame"]]
            assert ref["hitter_state"] == contact["hitter_state"]
            assert ref["player_id"] == contact["hitter_player_id"]
            seen += 1
    assert seen >= 10


def test_19_the_contact_and_stroke_page_shows_the_states_and_the_counts():
    from evaluation.benchmarks import dashboard_views as DV
    state = _setup()
    rendered = DV._render("events", state["analysis"])
    assert not rendered["exceptions"], rendered["exceptions"]
    text = rendered["text"]
    assert "Hitter evidence" in text
    assert HES.summary_sentence(state["result"]) in text
    assert "accuracy on real play has not been measured" in text
    counts = state["result"]["hitter_attribution"]["counts"]
    if counts[HES.UNCERTAIN] + counts[HES.HITTER_UNKNOWN]:
        assert "Not attributed" in text


def test_20_the_json_export_on_the_page_carries_the_states():
    """The page's JSON download is built in the view, which adds the evidence beside the
    events. (The PDF/Markdown report service holds the owner's changes and does not carry the
    state yet: reports/OWNER_PATCH_REQUIRED.md.)"""
    state = _setup()
    source = open(state["view"].__file__, encoding="utf-8").read()
    export = source.split("def _exports(ctx, result, events)")[1].split("\ndef ")[0]
    assert 'payload["hitter_evidence"]' in export
    assert '"hitter_state": c.get("hitter_state")' in export
    assert '"decoder_player_id": c.get("decoder_player_id")' in export
