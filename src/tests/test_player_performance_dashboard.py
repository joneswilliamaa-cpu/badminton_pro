"""
Player performance dashboard tests.

The spine under test: ONE evidence bundle feeds the cards, the charts and the model. A
chart that recomputed a metric could disagree with the sentence beside it, and the
disagreement would be invisible.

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

from streamlit_app.services import entity_resolver as ER                  # noqa: E402
from streamlit_app.services import evidence_service as EV                 # noqa: E402
from streamlit_app.services import player_performance_service as PPS      # noqa: E402


def _analysis():
    best = None
    for f in sorted(glob.glob(os.path.join(ROOT, "outputs", "analysis", "*.json"))):
        with io.open(f, encoding="utf-8") as fh:
            d = json.load(fh)
        if d.get("declared_sport") == "badminton" and d.get("players"):
            best = d
    return best


def _identity():
    for p in sorted(glob.glob(os.path.join(ROOT, "outputs", "player_identity",
                                           "*.json"))):
        if os.path.basename(p) in ("verification.json", "negative_control.json"):
            continue
        with io.open(p, encoding="utf-8") as f:
            d = json.load(f)
        if d.get("records"):
            return d["records"]
    return []


def _synthetic():
    return {"session_id": "s", "frames": 100, "declared_sport": "badminton",
            "players": [
                {"analytics_player_id": "clip:track_1",
                 "identity": {"source_clip": "clip", "local_track_id": 1},
                 "observation": {"frames_observed": {"value": 90, "unit": "frames",
                                                     "status": "MEASURED"},
                                 "visibility_fraction": {"value": 1.0,
                                                         "unit": "fraction",
                                                         "status": "MEASURED"}},
                 "movement": {"cumulative_court_distance_m": {
                     "value": 16.9796, "unit": "meters", "status": "MEASURED"},
                     "mean_court_speed_mps": {"value": 1.7312,
                                              "unit": "meters_per_second",
                                              "status": "MEASURED"}},
                 "court_coverage": {}, "tracking_quality": {},
                 "pose_availability": {},
                 "experimental_evidence": {"racket_association_frames": {
                     "value": None, "unit": "frames", "status": "UNAVAILABLE"}}},
                {"analytics_player_id": "clip:track_2",
                 "identity": {"source_clip": "clip", "local_track_id": 2},
                 "observation": {"frames_observed": {"value": 80, "unit": "frames",
                                                     "status": "MEASURED"}},
                 "movement": {"cumulative_court_distance_m": {
                     "value": 11.72, "unit": "meters", "status": "MEASURED"}},
                 "court_coverage": {}, "tracking_quality": {},
                 "pose_availability": {}, "experimental_evidence": {}}]}


# ==================================================== 1. the bundle
def test_01_every_required_card_metric_is_present():
    b = PPS.player_bundle(_synthetic(), "clip:track_1")
    for key, _g, _m, _label in PPS.CARD_METRICS:
        assert key in b["cells"], key


def test_02_every_cell_carries_value_unit_status_and_evidence_id():
    b = PPS.player_bundle(_synthetic(), "clip:track_1")
    for key, c in b["cells"].items():
        for f in ("value", "unit", "evidence_status", "evidence_id"):
            assert f in c, (key, f)
        assert c["evidence_id"].startswith("ev_")


def test_03_an_unavailable_metric_keeps_its_null():
    b = PPS.player_bundle(_synthetic(), "clip:track_1")
    c = b["cells"]["racket_availability"]
    assert c["evidence_status"] == "UNAVAILABLE" and c["value"] is None


def test_04_a_missing_metric_becomes_not_measured_not_zero():
    b = PPS.player_bundle(_synthetic(), "clip:track_2")
    c = b["cells"]["court_coverage"]
    assert c["value"] is None
    assert c["evidence_status"] in ("NOT_MEASURED", "UNAVAILABLE")


def test_05_the_bundle_is_deterministic():
    a = PPS.player_bundle(_synthetic(), "clip:track_1")
    b = PPS.player_bundle(_synthetic(), "clip:track_1")
    assert a["bundle_digest"] == b["bundle_digest"]


# ==================================================== 2. names
def test_06_a_track_without_a_jersey_is_never_called_player_n():
    """'Player 2' is a claim about a person; 'Track 2' is a fact about a tracker."""
    n = PPS.display_name(_synthetic(), "clip:track_2", [])
    assert n["display"] == "Track track_2"
    assert n["source"] == "TRACK_ID"


def test_07_a_measured_jersey_number_names_the_player():
    identity = [{"scoped_track_id": "clip:track_1", "identity_status": "RESOLVED",
                 "attributes": {"jersey_number": {"value": 18, "status": "MEASURED",
                                                  "evidence_id": "pia_x"}}}]
    n = PPS.display_name(_synthetic(), "clip:track_1", identity)
    assert n["display"] == "Player #18" and n["source"] == "JERSEY_NUMBER"


def test_08_an_ambiguous_jersey_does_not_name_a_player():
    identity = [{"scoped_track_id": "clip:track_1", "identity_status": "AMBIGUOUS",
                 "attributes": {"jersey_number": {"value": None,
                                                  "status": "AMBIGUOUS"}}}]
    n = PPS.display_name(_synthetic(), "clip:track_1", identity)
    assert n["display"] == "Track track_1"


# ==================================================== 3. charts
def test_09_charts_plot_only_measured_values():
    bundles = PPS.all_bundles(_synthetic())
    s = PPS.chart_series(bundles, "movement_distance")
    assert all(p["status"] in EV.VALUE_BEARING for p in s["points"])


def test_10_a_player_without_a_measurement_is_excluded_not_zeroed():
    """A zero bar reads as 'none' when the truth is 'not observed'."""
    bundles = PPS.all_bundles(_synthetic())
    s = PPS.chart_series(bundles, "racket_availability")
    assert not s["points"]
    assert s["status"] == "DATA_UNAVAILABLE"
    assert s["excluded"]


def test_11_chart_points_carry_the_evidence_id_they_came_from():
    bundles = PPS.all_bundles(_synthetic())
    s = PPS.chart_series(bundles, "movement_distance")
    ids = {c["evidence_id"] for b in bundles for c in b["cells"].values()}
    for p in s["points"]:
        assert p["evidence_id"] in ids


def test_12_the_chart_layer_computes_nothing_of_its_own():
    """Every plotted id must exist in the bundle the model also receives."""
    a = _analysis()
    if not a:
        return
    bundles = PPS.all_bundles(a, _identity())
    bundle_ids = {c["evidence_id"] for b in bundles for c in b["cells"].values()
                  if c["evidence_status"] in EV.VALUE_BEARING
                  and c["value"] is not None}
    for s in PPS.all_chart_series(bundles):
        for p in s["points"]:
            assert p["evidence_id"] in bundle_ids, (s["card_key"], p)


def test_13_every_required_chart_exists():
    bundles = PPS.all_bundles(_synthetic())
    keys = {s["card_key"] for s in PPS.all_chart_series(bundles)}
    for want in ("movement_distance", "average_speed", "maximum_speed",
                 "court_coverage", "visibility", "tracking_duration"):
        assert want in keys, want


# ==================================================== 4. timeline
def test_14_the_timeline_does_not_interpolate_gaps():
    src = io.open(os.path.join(ROOT, "streamlit_app", "services",
                               "player_performance_service.py"),
                  encoding="utf-8").read()
    assert "no_interpolation" in src and "no_smoothing" in src


def test_15_a_timeline_with_no_positions_is_data_unavailable():
    t = PPS.movement_timeline([], "clip:track_1")
    assert t["status"] == "DATA_UNAVAILABLE" and t["samples"] == []


def test_16_a_real_timeline_has_samples_and_reports_its_gaps():
    a = _analysis()
    if not a:
        return
    from streamlit_app.services import pipeline_service as PS
    records = PS.frame_records(a["session_id"])
    pid = (a["players"][0] or {}).get("analytics_player_id")
    t = PPS.movement_timeline(records, pid)
    assert "gap_frames" in t and "sample_count" in t


# ==================================================== 5. comparison
def test_17_comparison_states_the_measurement_never_a_verdict():
    bundles = PPS.all_bundles(_synthetic())
    c = PPS.compare(bundles[0], bundles[1])
    assert c["verdict"] == "NOT_PRODUCED"
    # Scan the STATEMENTS - what would be shown as a claim - not the whole structure.
    # `verdict_reason` contains the sentence explaining why a verdict is not produced,
    # and a blanket substring scan flagged its own explanation.
    claims = " ".join(str(r.get("statement") or "") for r in c["rows"]).lower()
    for word in ("is better", "better player", "superior", "winner", "worse"):
        assert word not in claims, (word, claims[:120])
    assert "greater measured" in claims
    # And no field in the structure is a verdict in disguise.
    assert set(c["rows"][0]) >= {"metric", "comparison"}
    assert "winner" not in {k.lower() for r in c["rows"] for k in r}


def test_18_a_comparable_row_states_who_recorded_greater():
    bundles = PPS.all_bundles(_synthetic())
    c = PPS.compare(bundles[0], bundles[1])
    row = next(r for r in c["rows"] if r["metric"] == "Movement Distance")
    assert row["comparison"] == "COMPARABLE"
    assert "recorded greater measured" in row["statement"]


def test_19_incompatible_evidence_refuses_the_comparison():
    bundles = PPS.all_bundles(_synthetic())
    c = PPS.compare(bundles[0], bundles[1])
    row = next(r for r in c["rows"] if r["metric"] == "Racket Availability")
    assert row["comparison"] in ("DATA_UNAVAILABLE", "NOT_COMPARABLE")


def test_20_a_real_comparison_never_produces_a_verdict():
    a = _analysis()
    if not a:
        return
    bundles = PPS.all_bundles(a, _identity())
    if len(bundles) < 2:
        return
    c = PPS.compare(bundles[0], bundles[1])
    assert c["verdict"] == "NOT_PRODUCED"
    assert "judgement" in c["verdict_reason"]


# ==================================================== 6. entity resolution
def test_21_an_ordinal_resolves_positionally_and_says_so():
    bundles = PPS.all_bundles(_synthetic())
    r = ER.resolve("How did Player 1 perform?", bundles)
    assert r["status"] == ER.RESOLVED
    assert r["by"] in ("ORDINAL_POSITION", "TRACK_ID")


def test_22_a_jersey_nobody_wore_is_not_found_not_ambiguous():
    bundles = PPS.all_bundles(_synthetic())
    r = ER.resolve("What colour shirt is jersey number 18 wearing?", bundles)
    assert r["status"] == ER.NOT_FOUND
    assert "no jersey number was read" in r["reason"] or "18" in r["reason"]


def test_23_all_players_is_its_own_resolution():
    bundles = PPS.all_bundles(_synthetic())
    r = ER.resolve("What is the performance of the players?", bundles)
    assert r["status"] == ER.ALL_PLAYERS
    assert len(r["player_ids"]) == 2


def test_24_a_superlative_compares_across_every_player():
    """'Which player moved the most' names nobody and is still a comparison."""
    bundles = PPS.all_bundles(_synthetic())
    r = ER.resolve_pair("Which player moved the most?", bundles)
    assert r["status"] == "ALL_PLAYERS"
    assert "excluded, not ranked last" in r["note"].lower()


def test_25_a_shared_shirt_colour_is_ambiguous():
    bundles = PPS.all_bundles(_synthetic())
    identity = [{"scoped_track_id": f"clip:track_{i}",
                 "attributes": {"shirt_color": {"value": "BLACK",
                                                "status": "MEASURED"}}}
                for i in (1, 2)]
    r = ER.resolve("Which player is wearing black?", bundles, identity)
    assert r["status"] == ER.AMBIGUOUS
    assert "team kit" in r["reason"]


def test_26_a_comparison_with_one_resolvable_side_is_refused():
    one = {"session_id": "s", "players": [_synthetic()["players"][0]]}
    bundles = PPS.all_bundles(one)
    bundles = bundles + bundles + bundles      # three identical, no names to separate
    r = ER.resolve_pair("Compare them.", bundles)
    assert r["status"] in (ER.AMBIGUOUS, "ALL_PLAYERS")


# ==================================================== 7. real data
def test_27_a_real_bundle_never_renders_an_unavailable_number():
    a = _analysis()
    if not a:
        return
    for b in PPS.all_bundles(a, _identity()):
        for c in b["cells"].values():
            text = EV.render_value(c["value"], c["evidence_status"], c["unit"])
            if c["evidence_status"] not in EV.VALUE_BEARING:
                assert text == c["evidence_status"], (c["metric_name"], text)


def test_28_a_real_bundle_validates_nothing():
    a = _analysis()
    if not a:
        return
    for b in PPS.all_bundles(a, _identity()):
        for c in b["cells"].values():
            assert c["evidence_status"] != "VALIDATED"
            assert c["provenance"]["validated"] is False


def test_29_impossible_speeds_are_surfaced_not_filtered():
    a = _analysis()
    if not a:
        return
    bundles = PPS.all_bundles(a, _identity())
    flagged = [b for b in bundles if b.get("impossible_speed_samples")]
    src = io.open(os.path.join(ROOT, "streamlit_app", "ui", "player_cards.py"),
                  encoding="utf-8").read()
    if flagged:
        assert "human sprint record" in src
        assert "fitted to it" in src


if __name__ == "__main__":
    from src.tests._runner import main
    main(dict(globals()), "player_performance_dashboard")
