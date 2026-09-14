"""
Match analytics dashboard tests.

The distinction this module defends: a count of what a component EMITTED is not a count
of what HAPPENED. "12 rallies" reads as a fact about the match; it is a fact about the
segmenter. The two live in separate fields and are never summed.

Additive. No existing test or assertion is modified.
"""
from __future__ import annotations

import glob
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from streamlit_app.services import analytics_service as AS                # noqa: E402
from streamlit_app.services import evidence_service as EV                 # noqa: E402
from streamlit_app.services import match_analytics_service as MAS         # noqa: E402
from streamlit_app.services import pipeline_service as PS                 # noqa: E402


def _analysis():
    best = None
    for f in sorted(glob.glob(os.path.join(ROOT, "outputs", "analysis", "*.json"))):
        with io.open(f, encoding="utf-8") as fh:
            d = json.load(fh)
        if d.get("declared_sport") == "badminton" and d.get("players"):
            best = d
    return best


def _records(a):
    return PS.frame_records(a["session_id"]) if a else []


def _synthetic():
    return {"session_id": "s", "frames": 300, "declared_sport": "badminton",
            "players": [{"analytics_player_id": "s:track_1",
                         "identity": {"source_clip": "s", "local_track_id": 1},
                         "observation": {"frames_observed": {
                             "value": 290, "unit": "frames", "status": "MEASURED"}},
                         "movement": {}, "court_coverage": {}, "tracking_quality": {},
                         "pose_availability": {}, "experimental_evidence": {}}]}


# ==================================================== 1. emitted vs happened
def test_01_frame_and_track_counts_are_measured():
    """What the pipeline did is a fact. It is the only kind of fact here."""
    ov = MAS.overview(_synthetic(), [])
    assert ov["cells"]["frames_processed"]["evidence_status"] == "MEASURED"
    assert ov["cells"]["frames_processed"]["value"] == 300
    assert ov["cells"]["players_detected"]["evidence_status"] == "MEASURED"


def test_02_event_counts_are_not_validated_and_carry_no_value():
    for key in ("rally_candidates", "contact_events", "shot_candidates",
                "contact_candidates"):
        c = MAS.overview(_synthetic(), [])["cells"][key]
        assert c["evidence_status"] == "NOT_VALIDATED", key
        assert c["value"] is None, key


def test_03_the_emitted_count_is_kept_separately_from_the_value():
    """The number still exists. It is just not in the field that means it happened."""
    c = MAS.overview(_synthetic(), [])["cells"]["contact_events"]
    assert "emitted_count" in c and isinstance(c["emitted_count"], int)
    assert "EMITTED" in c["emitted_note"]


def test_04_an_unobservable_quantity_is_unavailable_not_zero():
    ov = MAS.overview(_synthetic(), [])
    for name in MAS.NOT_OBSERVED:
        c = ov["cells"][name]
        assert c["evidence_status"] == "UNAVAILABLE", name
        assert c["value"] is None, name
        assert "not zero" in c["reason"].lower()


def test_05_the_unobservable_list_covers_the_scoreboard_quantities():
    """
    These are the quantities a viewer most expects a match dashboard to show, and the
    ones this pipeline cannot see. Serve order is absent from the list because no serve
    metric is offered anywhere - there is no cell that could wrongly read zero.
    """
    joined = " ".join(MAS.NOT_OBSERVED).lower()
    for word in ("score", "winner", "point"):
        assert word in joined, word
    # The only mention of serving anywhere is inside an explanation of what cannot be
    # seen, never as a metric with a value slot.
    blob = json.dumps(MAS.overview(_synthetic(), [])["cells"]).lower()
    assert "serve" not in blob or "serve order" in blob


def test_06_statuses_are_counted_separately_never_summed():
    """1 MEASURED + 7 NOT_VALIDATED + 4 UNAVAILABLE is not 12 of anything."""
    b = MAS.match_bundle(_synthetic(), [])
    s = MAS.evidence_summary(b)
    assert len(s["counts"]) >= 2
    assert sum(s["counts"].values()) == s["total"]
    assert "never summed" in s["note"]


def test_07_nothing_in_the_match_bundle_is_validated():
    b = MAS.match_bundle(_synthetic(), [])
    assert b["validated_metrics"] == 0
    assert b["accuracy"] == "NOT_MEASURED"
    assert MAS.evidence_summary(b)["validated"] == 0


# ==================================================== 2. aggregation
def test_08_aggregation_cannot_upgrade_what_it_aggregates():
    ov = MAS.overview(_synthetic(), [])
    assert "cannot upgrade" in ov["aggregation_rule"]


def test_09_a_match_total_built_from_unvalidated_events_stays_unvalidated():
    a = _analysis()
    if not a:
        return
    ov = MAS.overview(a, _records(a))
    for key in ("rally_candidates", "contact_events", "shot_candidates"):
        assert ov["cells"][key]["evidence_status"] != "MEASURED"


def test_10_the_sport_is_declared_not_inferred():
    b = MAS.match_bundle(_synthetic(), [])
    assert b["sport_provenance"] == "DECLARED_BY_OPERATOR_NOT_INFERRED"


# ==================================================== 3. timeline
def test_11_an_empty_timeline_is_data_unavailable():
    t = MAS.event_timeline([])
    assert t["status"] == "DATA_UNAVAILABLE"
    assert t["events"] == []


def test_12_no_timeline_event_is_labelled_confirmed():
    """The status the pipeline emitted is carried through, not re-graded on the way out."""
    a = _analysis()
    if not a:
        return
    t = MAS.event_timeline(_records(a))
    for e in t["events"]:
        assert e["provenance"]["validated"] is False, e["kind"]
        st = str(e.get("evidence_status") or "")
        assert "CONFIRMED" not in st.upper(), (e["kind"], st)
        assert st != "VALIDATED", e["kind"]
    assert "carried through unchanged" in t["confirmed_rule"]


def test_12b_an_ambiguous_contact_stays_ambiguous_on_the_timeline():
    a = _analysis()
    if not a:
        return
    t = MAS.event_timeline(_records(a))
    emitted = {str(c.get("status")) for c in AS.contact_candidates(_records(a))}
    on_timeline = {str(e.get("evidence_status")) for e in t["events"]
                   if e["kind"] == "CONTACT_CANDIDATE"}
    assert on_timeline <= emitted or not on_timeline


def test_13_rally_durations_are_candidate_durations():
    d = MAS.rally_durations([])
    assert d["status"] == "DATA_UNAVAILABLE"
    src = io.open(os.path.join(ROOT, "streamlit_app", "services",
                               "match_analytics_service.py"), encoding="utf-8").read()
    assert "Candidates, not rallies" in src


# ==================================================== 4. single source
def test_14_the_charts_and_the_model_read_the_same_bundle():
    b = MAS.match_bundle(_synthetic(), [])
    assert "the charts and the language model both read this bundle" in \
        b["single_source_rule"]
    assert b["player_charts"] is not None
    assert b["players"] is not None


def test_15_every_player_chart_point_traces_to_a_bundle_cell():
    a = _analysis()
    if not a:
        return
    b = MAS.match_bundle(a, _records(a))
    ids = {c["evidence_id"] for p in b["players"] for c in p["cells"].values()}
    for s in b["player_charts"]:
        for p in s["points"]:
            assert p["evidence_id"] in ids, (s["card_key"], p)


def test_16_the_bundle_is_deterministic():
    d1 = MAS.match_bundle(_synthetic(), [])["overview"]["bundle_digest"]
    d2 = MAS.match_bundle(_synthetic(), [])["overview"]["bundle_digest"]
    assert d1 == d2


def test_17_evidence_ids_are_stable_across_calls():
    a = MAS.overview(_synthetic(), [])["cells"]
    b = MAS.overview(_synthetic(), [])["cells"]
    assert [c["evidence_id"] for c in a.values()] == \
           [c["evidence_id"] for c in b.values()]


# ==================================================== 5. display
def test_18_no_unavailable_cell_renders_as_a_number():
    a = _analysis()
    if not a:
        return
    for c in MAS.evidence_summary(MAS.match_bundle(a, _records(a)))["all_cells"]:
        text = EV.render_value(c["value"], c["evidence_status"], c.get("unit"))
        if c["evidence_status"] not in EV.VALUE_BEARING:
            assert text == c["evidence_status"]
            assert text not in ("0", "0.0", "", "-1", "unknown")


def test_19_quality_flags_are_surfaced_not_suppressed():
    a = _analysis()
    if not a:
        return
    b = MAS.match_bundle(a, _records(a))
    assert isinstance(b["quality_flags"], (list, dict))


def test_20_a_real_match_bundle_has_a_measured_frame_count():
    a = _analysis()
    if not a:
        return
    ov = MAS.match_bundle(a, _records(a))["overview"]
    c = ov["cells"]["frames_processed"]
    assert c["evidence_status"] == "MEASURED" and c["value"] > 0


if __name__ == "__main__":
    from src.tests._runner import main
    main(dict(globals()), "match_analytics_dashboard")
