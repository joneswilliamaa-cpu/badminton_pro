"""
Four-player attribution, wrong-but-valid-looking courts, landing evidence, the scoring additions,
the dashboard rows and the embedded overlay. Generated rallies only: no figure here is an accuracy.
"""
from __future__ import annotations

import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.contact_events import hitter_attribution as HA                    # noqa: E402
from src.contact_events import landing_estimate as LE                      # noqa: E402
from src.contact_events import production_layers as PL                     # noqa: E402
from src.contact_events import shuttle_trajectory as ST                    # noqa: E402
from src.contact_events import synthetic_rally as SR                       # noqa: E402
from src.contact_events import trajectory_layers as TRL                    # noqa: E402
from src.eval import trajectory_scoring as TS                              # noqa: E402
from streamlit_app.services import trajectory_evidence_service as TES      # noqa: E402

GEOM = {"width": 1280, "height": 720, "status": "VALID", "source": "SYNTHETIC_DECLARED"}
ROTATED = [SR.SOUND_QUAD[2], SR.SOUND_QUAD[3], SR.SOUND_QUAD[0], SR.SOUND_QUAD[1]]
MIRRORED = [SR.SOUND_QUAD[1], SR.SOUND_QUAD[0], SR.SOUND_QUAD[3], SR.SOUND_QUAD[2]]


def _run(world, discipline="DOUBLES"):
    events = [{"frame": k["frame"], "side": k["side"]} for k in world["contacts"]]
    result = {"contact": {"events": events}, "rally": {"rallies": []},
              "discipline": {"state": discipline}}
    ctx = PL.Context(world["records"], SR.analysis(world), result, None, GEOM)
    return ctx, result, HA.layer(ctx), LE.layer(ctx, result)


def _shifted(dy):
    return [[x, y + dy] for x, y in SR.SOUND_QUAD]


def test_01_each_of_the_four_players_can_be_the_named_hitter():
    named = set()
    for track in (1, 2, 3, 4):
        other = 2 if SR.side_of_track(track) == "top" else 1
        world = SR.rally(contacts=((12, other), (36, track), (60, other)), doubles=True)
        _, _, att, _ = _run(world)
        truth = {k["frame"]: k["track"] for k in world["contacts"]}
        for r in att["records"]:
            if r["attribution"] == HA.TRACK:
                assert r["track_id"] == truth[r["frame"]], (track, r["frame"], r["track_id"])
                named.add(r["track_id"])
    assert named == {1, 2, 3, 4}, named


def test_02_the_record_carries_what_a_reader_needs():
    _, _, att, _ = _run(SR.rally(doubles=True))
    assert att["schema"] == HA.SCHEMA == "side_first_hitter_attribution/3"
    named = next(r for r in att["records"] if r["attribution"] == HA.TRACK)
    assert named["event_id"] == "contact_%d" % named["frame"]
    assert isinstance(named["confidence"], float)
    assert named["confidence_meaning"] == "UNCALIBRATED_EVIDENCE_STRENGTH_NOT_A_PROBABILITY"
    assert named["abstention_reason"] is None
    assert named["court"]["orientation"] == "OK"
    assert named["court"]["placement"]["status"] == HA.PLACEMENT_PLAUSIBLE
    for used in ("OBSERVED_SHUTTLE_EXTREMUM", "DETECTOR_SIDE", "VALIDATED_SHOT_COURT",
                 "PLAYERS_STAND_ON_THIS_COURT", "STABLE_TRACK_ID"):
        assert used in named["evidence_used"], used
    unknown = next(r for r in att["records"] if r["attribution"] == HA.UNKNOWN)
    assert unknown["track_id"] is None and unknown["confidence"] is None
    assert unknown["abstention_reason"] == unknown["reasons"][0]
    assert "STABLE_TRACK_ID" not in unknown["evidence_used"]


def test_03_a_rotated_or_mirrored_court_gets_no_answer_and_says_which():
    for quad, word in ((ROTATED, "FLIPPED"), (MIRRORED, "MIRRORED")):
        world = SR.rally(doubles=True, record_quad=quad)
        _, _, att, land = _run(world)
        for r in att["records"]:
            assert r["attribution"] == HA.UNKNOWN and r["court"]["available"] is False
            assert HA.U_COURT in r["reasons"]
            assert word in r["court"]["orientation"], r["court"]["orientation"]
        assert not [x for x in land["records"] if x["status"] == LE.ESTIMATED]


def test_04_a_court_far_from_the_players_is_refused_though_its_shape_passes():
    for dy in (-160, 160, 240, -240):
        world = SR.rally(doubles=True, record_quad=_shifted(dy))
        _, _, att, land = _run(world)
        assert all(r["court"]["orientation"] == "OK" for r in att["records"]), "the shape passed"
        assert all(r["court"]["placement"]["status"] == HA.PLACEMENT_IMPLAUSIBLE
                   for r in att["records"]), dy
        assert all(r["attribution"] == HA.UNKNOWN and HA.U_PLACEMENT in r["reasons"]
                   for r in att["records"]), dy
        est = [x for x in land["records"] if x["status"] == LE.ESTIMATED]
        assert not est, (dy, est)
        assert any(LE.A_PLACEMENT in x["reasons"] for x in land["records"])


def test_05_a_small_displacement_is_not_detected_and_the_record_says_it_excludes_that():
    """The known limit. Players stay in bounds under 40 px, so nothing in the records reveals it."""
    world = SR.rally(doubles=True, record_quad=_shifted(40))
    _, _, att, land = _run(world)
    assert all(r["court"]["placement"]["status"] == HA.PLACEMENT_PLAUSIBLE for r in att["records"])
    truth = {k["frame"]: k["track"] for k in world["contacts"]}
    assert all(r["track_id"] == truth[r["frame"]] for r in att["records"]
               if r["attribution"] == HA.TRACK), "the hitter rule still names no wrong track"
    for r in land["records"]:
        if r["status"] == LE.ESTIMATED:
            assert r["uncertainty_excludes"] == "SYSTEMATIC_COURT_CALIBRATION_ERROR"


def test_06_clean_rallies_are_never_refused_for_placement():
    for doubles in (False, True):
        for contacts in (((12, 2), (36, 1), (60, 2)), ((12, 1), (36, 2), (60, 1), (84, 2))):
            _, _, att, _ = _run(SR.rally(contacts=contacts, doubles=doubles))
            assert not [r for r in att["records"] if HA.U_PLACEMENT in r["reasons"]], doubles


def test_07_placement_does_not_count_predicted_boxes_or_too_few_feet():
    by_frame = {f: {"players": [{"provenance": "predicted", "bbox": [0, 0, 1, 1]}]}
                for f in range(100)}
    run = {"records": [{"frame_index": f} for f in range(100)]}

    class Court:
        net_y = 0.5

        def to_court(self, x, y):
            return 50.0, 50.0

    out = HA.court_placement(by_frame, run, Court())
    assert out["feet"] == 0 and out["status"] == HA.PLACEMENT_NOT_CHECKED
    assert HA.court_placement(by_frame, None, Court())["status"] == HA.PLACEMENT_NOT_CHECKED
    assert HA.court_placement(by_frame, run, None)["status"] == HA.PLACEMENT_NOT_CHECKED
    for f in by_frame:
        by_frame[f]["players"] = [{"bbox": [0, 0, 1, 1]}]
    assert HA.court_placement(by_frame, run, Court())["status"] == HA.PLACEMENT_IMPLAUSIBLE

    class OffButBalanced:
        """Both halves occupied, everybody far off the side of the court."""
        net_y = 0.5
        calls = 0

        def to_court(self, x, y):
            OffButBalanced.calls += 1
            return 5.0, (0.25 if OffButBalanced.calls % 2 else 0.75)

    out = HA.court_placement(by_frame, run, OffButBalanced())
    assert out["status"] == HA.PLACEMENT_IMPLAUSIBLE
    assert out["reasons"] == ["PLAYERS_STAND_OFF_THIS_COURT"], out["reasons"]


def test_24_a_track_refused_on_placement_is_not_listed_as_evidence():
    ctx, _, att, _ = _run(SR.rally(doubles=True))
    rec = next(r for r in att["records"] if r["attribution"] == HA.TRACK)
    from src.contact_events import player_evidence as PE
    frame = rec["frame"]
    run = ctx.run_for(frame)
    court = ctx.court_for(run)
    contact = next(c for c in ctx.contacts if c["frame"] == frame)
    out = HA.attribute(contact, ctx.traj, ctx.idx, PE.window(ctx.by_frame, frame, run, court),
                       PE.tracker_state(frame, run, ctx.fps, times=ctx.times), court, None, 720.0,
                       run["shot_id"], {"status": HA.PLACEMENT_IMPLAUSIBLE}, {"orientation": "OK"})
    assert out["attribution"] == HA.UNKNOWN and out["abstention_reason"] == HA.U_PLACEMENT
    assert "STABLE_TRACK_ID" not in out["evidence_used"]
    assert "PLAYERS_STAND_ON_THIS_COURT" not in out["evidence_used"]


def test_08_a_landing_says_it_rests_on_observed_points_and_ignores_the_rest():
    court = SR.CourtFrame("t", SR.SOUND_QUAD) if hasattr(SR, "CourtFrame") else None
    if court is None:
        from src.stroke.court_frame import CourtFrame
        court = CourtFrame("t", SR.SOUND_QUAD)
    points = []
    for f in range(0, 30):
        status = ST.OBSERVED if f % 4 else "INTERPOLATED"
        points.append({"frame": f, "segment": 0, "shot_id": 0, "x": 640.0, "status": status,
                       "y": 300.0 + 8.0 * f if f < 22 else 300.0 + 8.0 * 22})
    traj = {"points": points}
    rec = LE.estimate(0, 29, traj, ST.index(traj), court, (1280, 720))
    assert rec["evidence"]["basis"] == "OBSERVED_SHUTTLE_POINTS_ONLY"
    assert rec["evidence"]["is_a_prediction"] is False
    assert rec["evidence"]["not_observed_points_ignored"] > 0
    assert rec["evidence"]["observed_points_used"] + rec["evidence"]["not_observed_points_ignored"] \
        <= len(points)
    if rec["status"] == LE.ESTIMATED:
        last = rec["landing_frame"]
        assert points[last]["status"] == ST.OBSERVED, "the landing is a measured point"


def test_09_every_interpolated_track_gives_no_landing():
    from src.stroke.court_frame import CourtFrame
    court = CourtFrame("t", SR.SOUND_QUAD)
    traj = {"points": [{"frame": f, "segment": 0, "shot_id": 0, "x": 640.0, "y": 300.0 + 8.0 * f,
                        "status": "INTERPOLATED"} for f in range(30)]}
    rec = LE.estimate(0, 29, traj, ST.index(traj), court, (1280, 720))
    assert rec["status"] == LE.ABSTAINED and rec["evidence"]["observed_points_used"] == 0
    assert LE.A_FEW in rec["reasons"]


def test_10_missing_detections_stop_the_estimate_with_a_reason():
    from src.stroke.court_frame import CourtFrame
    court = CourtFrame("t", SR.SOUND_QUAD)
    traj = {"points": [{"frame": f, "segment": 0, "shot_id": 0, "x": 640.0, "y": 300.0 + 8.0 * f,
                        "status": ST.OBSERVED if f < 8 else "MISSING"} for f in range(40)]}
    rec = LE.estimate(0, 39, traj, ST.index(traj), court, (1280, 720))
    assert rec["status"] == LE.ABSTAINED and rec["reasons"]


# ==================================================================== scoring
def test_11_calibration_says_how_often_the_stated_uncertainty_holds():
    rows = [{"truth_m": [0, 0], "pred_m": [0, 1.0], "uncertainty_m": 2.0},
            {"truth_m": [0, 0], "pred_m": [0, 3.0], "uncertainty_m": 2.0},
            {"truth_m": [0, 0], "pred_m": [0, 5.0], "uncertainty_m": 2.0},
            {"truth_m": None, "pred_m": [0, 5.0], "uncertainty_m": 2.0},
            {"truth_m": [0, 0], "pred_m": None, "uncertainty_m": None}]
    c = TS.uncertainty_calibration(rows)
    assert c["landings"] == 3 and c["coverage"]["1x"] == round(1 / 3, 4)
    assert c["coverage"]["2x"] == round(2 / 3, 4) and c["median_error_over_stated"] == 1.5
    assert TS.uncertainty_calibration([])["coverage"]["1x"] is None


def test_12_results_group_by_match_view_and_condition_and_a_missing_tag_shows():
    rows = [{"truth": "T1", "pred": "T1", "match_id": "a", "camera_view": "behind"},
            {"truth": "T1", "pred": "T2", "match_id": "b"}]
    g = TS.grouped(rows, ("match_id", "camera_view", "condition"), TS.hitter_metrics)
    assert g["match_id"]["a"]["correct"] == 1 and g["match_id"]["b"]["correct"] == 0
    assert g["camera_view"]["NOT_RECORDED"]["contacts"] == 1
    assert g["condition"]["NOT_RECORDED"]["contacts"] == 2


def test_13_labelled_data_is_counted_per_class_and_match():
    rows = [{"truth": "smash", "match_id": "a"}, {"truth": "smash", "match_id": "b"},
            {"truth": "clear", "match_id": "a"}]
    c = TS.label_counts(rows, ["smash", "clear", "drop"])
    assert c["per_class"] == {"smash": 2, "clear": 1, "drop": 0}
    assert c["per_match"]["a"] == {"smash": 1, "clear": 1, "drop": 0}


def test_14_the_evaluation_command_refuses_without_truth_and_on_uncleared_or_synthetic_rows():
    import importlib.util
    import json
    spec = importlib.util.spec_from_file_location(
        "doubles_evaluation", os.path.join(ROOT, "scripts", "doubles_evaluation.py"))
    E = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(E)
    assert E.main([]) == 3
    d = tempfile.mkdtemp()
    truth, pred, out = (os.path.join(d, n) for n in ("t.jsonl", "p.jsonl", "o.json"))
    row = {"event_id": "e", "video_sha256": "ab" * 32, "match_id": "m", "frame": 1, "hitter": "T1",
           "stroke": "smash"}
    open(pred, "w").write(json.dumps({"event_id": "e", "hitter": "T1", "stroke": "smash"}))
    open(truth, "w").write(json.dumps(row))
    args = ["--truth", truth, "--pred", pred, "--classes", "smash,clear", "--out", out]
    assert E.main(args) == 3 and not os.path.exists(out), "the records clear no video"
    open(truth, "w").write(json.dumps({**row, "synthetic": True}))
    assert E.main(args) == 3 and not os.path.exists(out)
    doc = E.score([row], [{"event_id": "e", "hitter": "T1", "stroke": "smash"}], ["smash", "clear"])
    assert doc["production_accuracy"] is True and doc["hitter"]["correct"] == 1
    assert doc["by_group"]["stroke"]["match_id"]["m"]["contacts"] == 1
    assert doc["labelled"]["per_class"]["smash"] == 1


# ==================================================================== dashboard rows
def _attached(doubles=True):
    world = SR.rally(doubles=doubles)
    events = [{"frame": k["frame"], "side": k["side"]} for k in world["contacts"]]
    result = {"contact": {"events": events}, "rally": {"rallies": []}, "events": [],
              "discipline": {"state": "DOUBLES" if doubles else "SINGLES"}}
    switch = TRL.Switch({"side_first_attribution": True, "landing_estimate": True}, "<t>",
                        TRL.STATUS_LOADED)
    out = TRL.attach(result, world["records"], SR.analysis(world), switch, frame_geometry=GEOM,
                     rights={"state": "CLEARED", "reasons": []})
    return out, world


def test_15_the_panel_shows_each_status_a_coach_needs():
    result, _ = _attached()
    ev = TES.evidence(result)
    assert ev["rights"]["state"] == "CLEARED"
    assert ev["model_status"] == "NOT_TRAINED"
    row = next(r for r in ev["contacts"] if r["hitter"] != TES.UNKNOWN)
    assert row["court_orientation"] == "OK" and row["court_placement"] == "PLAUSIBLE"
    assert "STABLE_TRACK_ID" in row["evidence"] and row["event_id"]
    assert row["stroke"] == TES.UNKNOWN and "NOT_TRAINED" in row["stroke_reason"]


def test_16_a_served_label_is_never_shown_beside_a_doubles_hitter():
    result, _ = _attached()
    frames = [r["frame"] for r in result["side_first_attribution"]["records"]]
    result["events"] = [{"frame_id": f, "stroke": "smash", "stroke_label": "smash",
                         "stroke_confidence": 0.9} for f in frames]
    ev = TES.evidence(result)
    assert all(r["stroke"] == TES.UNKNOWN and r["stroke_confidence"] is None
               for r in ev["contacts"]), "the served classifier reads the rear partner"


def test_17_the_doubles_column_reads_the_hitters_own_stroke_when_there_is_one():
    result, _ = _attached()
    frame = next(r["frame"] for r in result["side_first_attribution"]["records"]
                 if r["attribution"] == HA.TRACK)
    for r in result["hitter_stroke"]["records"]:
        if r["frame"] == frame:
            r.update({"status": "CLASSIFIED", "stroke": "drive", "confidence": 0.8, "reasons": []})
    rows = {r["frame"]: r for r in TES.evidence(result)["contacts"]}
    assert rows[frame]["stroke"] == "drive" and rows[frame]["stroke_confidence"] == 0.8


def test_18_switched_off_there_is_no_stroke_layer_and_no_panel():
    result = {"contact": {"events": []}}
    switch = TRL.Switch({"side_first_attribution": False, "landing_estimate": False}, "<t>",
                        TRL.STATUS_LOADED)
    out = TRL.attach(result, [], None, switch)
    assert "hitter_stroke" not in out and "trajectory_layers" not in out
    assert TES.evidence(out)["present"] is False


def test_19_a_stroke_layer_failure_is_printed_and_attribution_survives():
    import src.doubles_stroke.inference as DSI
    real = DSI.layer

    def boom(*a, **k):
        raise RuntimeError("no")

    DSI.layer = boom
    try:
        result, _ = _attached()
    finally:
        DSI.layer = real
    assert result["hitter_stroke"]["state"] == "LAYER_FAILED"
    assert result["side_first_attribution"]["state"] == "OK"
    row = TES.evidence(result)["contacts"][0]
    assert row["stroke"] == TES.UNKNOWN


# ==================================================================== the embedded overlay
def test_20_the_overlay_draws_exactly_what_the_panel_shows():
    from streamlit_app.services import courtside_overlay_service as COS
    result, world = _attached()
    view = COS.view_for(result, world["records"], SR.analysis(world))
    ev = TES.evidence(result)
    assert COS.consistency(ev, view) == []
    drawn = view["side_first_attribution"]
    for row in ev["contacts"]:
        assert (row["hitter"] == TES.UNKNOWN) == (drawn[row["frame"]]["attribution"] != "TRACK")


def test_21_the_consistency_check_catches_each_kind_of_disagreement():
    from streamlit_app.services import courtside_overlay_service as COS
    ev = {"contacts": [{"frame": 1, "hitter": "Track 2", "stroke": "smash"}],
          "landings": [{"frame": 9, "status": "ESTIMATED", "court_xy_m": [1.0, 2.0], "line_call": "IN"}]}
    view = {"side_first_attribution": {1: {"attribution": "UNKNOWN"}},
            "events": {1: {"label": "clear"}},
            "landings": [{"contact_frame": 9, "court_xy": [1.0, 2.5], "call": "IN"}]}
    bad = COS.consistency(ev, view)
    assert {"HITTER_DIFFERS:1", "STROKE_DIFFERS:1", "LANDING_DIFFERS:9"} <= set(bad)
    assert "NO_ATTRIBUTION_DRAWN:1" in COS.consistency(ev, {"landings": []})
    assert "NO_LANDING_DRAWN:9" in COS.consistency(ev, {"side_first_attribution": {}})


def test_22_a_served_label_is_not_drawn_on_a_doubles_overlay():
    from streamlit_app.services import courtside_overlay_service as COS
    result, world = _attached()
    frames = [r["frame"] for r in result["side_first_attribution"]["records"]]
    real = COS.AD.build

    def served(*a, **k):
        view = real(*a, **k)
        view["events"] = {f: {"frame": f, "label": "smash", "score": 0.9, "outcome": "PREDICTED"}
                          for f in frames}
        return view

    COS.AD.build = served
    try:
        view = COS.view_for(result, world["records"], SR.analysis(world))
    finally:
        COS.AD.build = real
    assert len(view["events"]) == len(frames)
    assert all(e["label"] is None and e["score"] is None and e["outcome"] == "UNKNOWN"
               for e in view["events"].values()), "the served label reads the rear partner"
    assert COS.consistency(TES.evidence(result), view) == []


def test_23_the_overlay_refuses_an_uncleared_video_before_opening_it():
    from streamlit_app.services import courtside_overlay_service as COS
    import cv2
    result, world = _attached()
    view = COS.view_for(result, world["records"], SR.analysis(world))
    real = cv2.VideoCapture

    def refuse(*a, **k):
        raise AssertionError("opened")

    cv2.VideoCapture = refuse
    try:
        out = COS.annotated_frame({"video": os.path.join(tempfile.gettempdir(), "ab" * 16 + ".mp4")},
                                  world["records"], view, 12)
    finally:
        cv2.VideoCapture = real
    assert out["image"] is None and out["reason"].startswith("VIDEO_NOT_ELIGIBLE")
    assert COS.replay(view, 12)["image"] is not None, "the court replay needs no video"
    assert "COURTSIDE" in COS.LICENCE_NOTE and "MIT" in COS.LICENCE_NOTE
    assert os.path.isfile(os.path.join(ROOT, "courtside_viz", "LICENSE_COURTSIDE.txt"))


def test_25_a_cleared_video_gives_the_annotated_frame():
    import cv2
    import numpy as np
    from streamlit_app.services import courtside_overlay_service as COS
    from streamlit_app.services import video_eligibility_service as VE
    result, world = _attached()
    view = COS.view_for(result, world["records"], SR.analysis(world))
    d = tempfile.mkdtemp()
    path = os.path.join(d, "generated.mp4")
    out = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"mp4v"), 30.0, (1280, 720))
    for _ in range(20):
        out.write(np.zeros((720, 1280, 3), np.uint8))
    out.release()
    with VE.register_synthetic_scoped(path):
        shot = COS.annotated_frame({"video": path}, world["records"], view, 12)
    assert shot["image"] is not None and shot["image"].shape[:2] == (720, 1280)
    assert shot["drawn"]["base"] is True and shot["drawn"]["skeletons"] >= 2


TESTS = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]


def main() -> int:
    failed = 0
    for t in TESTS:
        try:
            t()
            print("  PASS", t.__name__)
        except Exception as exc:                                          # noqa: BLE001
            failed += 1
            print("  FAIL %s: %s: %s" % (t.__name__, type(exc).__name__, str(exc)[:400]))
    print("\n%d passed, %d failed" % (len(TESTS) - failed, failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
