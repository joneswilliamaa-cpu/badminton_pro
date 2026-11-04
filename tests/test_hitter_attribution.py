"""
Side-first hitter attribution (src/contact_events/hitter_attribution.py): the right track when the
evidence holds, an explicit UNKNOWN with its reasons when it does not.

    python tests/test_hitter_attribution.py      (or pytest)

SYNTHETIC ONLY. Rallies come from src/contact_events/synthetic_rally.py (generated records with
KNOWN hitters) or are built by hand below. No stored analysis, dataset or video is read, and no
model is loaded. Passing tests prove the rule's behaviour on known answers - never its accuracy on
real footage, which is NOT_MEASURED (no hitter ground truth is cleared for evaluation).
"""
from __future__ import annotations

import copy
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.contact_events import hitter_attribution as HA                    # noqa: E402
from src.contact_events import player_evidence as PE                       # noqa: E402
from src.contact_events import shuttle_trajectory as ST                    # noqa: E402
from src.contact_events import synthetic_rally as SR                       # noqa: E402
from src.contact_events import trajectory_layers as TRL                    # noqa: E402

_PASSED, _FAILED = [], []
GEOM = {"width": 1280, "height": 720, "status": "VALID", "source": "SYNTHETIC_DECLARED"}
ON = TRL.Switch({"side_first_attribution": True, "landing_estimate": False}, "<test>",
                TRL.STATUS_LOADED)
TRUTH = {f: t for f, t in ((12, 2), (36, 1), (60, 2))}
# the contacts the shuttle's path can decide: the serve at 12 has no shuttle seen before it
MID = {36: 1, 60: 2}
# two corners 2 px apart and one above the frame: the shape of upload_0fa84e5a3b's first court
COLLAPSED_QUAD = [[1040.0, 650.0], [1042.0, 651.0], [440.0, -30.0], [840.0, 200.0]]


def attribute(world, sides=None, geometry=GEOM, events=None):
    """The layer's records for a world, through trajectory_layers.attach (the real entry)."""
    events = events or [{"frame": c["frame"], "side": (sides or {}).get(c["frame"], c["side"])}
                        for c in world["contacts"]]
    result = {"contact": {"events": events}, "rally": {"rallies": []},
              "discipline": {"state": "SINGLES"}}
    out = TRL.attach(result, world["records"], SR.analysis(world), ON, frame_geometry=geometry)
    block = out["side_first_attribution"]
    assert block["state"] == "OK", block
    return {r["frame"]: r for r in block["records"]}, block


class _Court:
    """A unit court for hand-built windows: court_xy is given directly."""
    net_y = 0.5

    def to_court(self, x, y):
        return (x, y)


def _traj(points):
    """A trajectory from (frame, x, y, status) tuples, one segment."""
    pts = [{"frame": f, "segment": 0, "shot_id": 0, "status": s, "x": x, "y": y,
            "evidence": s == ST.OBSERVED} for f, x, y, s in points]
    traj = {"points": pts}
    return traj, ST.index(traj)


def _player(tid, court_xy, wrist=None, frames=range(45, 56), bbox=(0, 0, 40, 100),
            continuity=1.0, flags=()):
    kps = {"left_wrist": None, "right_wrist": wrist and {"x": wrist[0], "y": wrist[1],
                                                         "confidence": 0.9}}
    return {"track_id": tid, "continuity": continuity, "flags": list(flags),
            "series": [{"frame": f, "court_xy": list(court_xy), "bbox": list(bbox),
                        "keypoints": kps} for f in frames]}


def _near_contact_traj():
    """A near contact at frame 50: image-y peaks there (local maximum)."""
    return _traj([(f, 100.0, 300.0 + 10.0 * (f - 44) if f <= 50 else 360.0 - 12.0 * (f - 50),
                   ST.OBSERVED) for f in range(44, 57)])


# ============================================================== 1 correct attribution
def test_01_a_clean_singles_rally_attributes_every_decidable_contact_to_the_true_hitter():
    w = SR.rally()
    recs, block = attribute(w)
    for f, t in MID.items():
        r = recs[f]
        assert r["attribution"] == HA.TRACK and r["track_id"] == t, (f, r["reasons"])
        assert r["side"] == SR.side_of_track(t) and r["reasons"] == []
        assert 0.0 < r["confidence"] <= 1.0
        assert r["confidence_meaning"] == "UNCALIBRATED_EVIDENCE_STRENGTH_NOT_A_PROBABILITY"
        assert r["player_identity"] is None
        # the side is decided by the shuttle's path AND the detector agreeing - never one alone
        assert r["side_evidence"]["decided_by"] == "TRAJECTORY_AND_DETECTOR"
    assert recs[60]["side_evidence"]["trajectory"]["side"] == "bottom"
    assert recs[36]["side_evidence"]["trajectory"]["side"] == "top"
    assert recs[36]["confidence"] == 1.0
    # the serve: no shuttle is seen before it, so its path cannot give the side, and the
    # detector's side alone is not enough (/2) -> UNKNOWN, never the detector's guess
    s = recs[12]
    assert s["side_evidence"]["trajectory"]["status"] == HA.T_TOO_FEW
    assert s["side_evidence"]["trajectory"]["points_before"] == 0
    assert s["attribution"] == HA.UNKNOWN and s["reasons"] == [HA.U_SIDE_UNRESOLVED], s["reasons"]
    assert s["side"] is None and s["track_id"] is None and s["confidence"] is None
    assert s["side_evidence"]["decided_by"] is None
    assert block["summary"]["attributed_to_a_track"] == 2
    assert block["metrics"]["attribution_accuracy"] == "NOT_MEASURED"
    assert block["schema"] == HA.SCHEMA == "side_first_hitter_attribution/3"


def test_02_doubles_partners_are_separated_by_wrist_reach_on_the_decided_side_only():
    w = SR.rally(contacts=((12, 2), (36, 3), (60, 4)), doubles=True, landing_m=(4.0, 2.5))
    recs, _ = attribute(w)
    for f, t in ((36, 3), (60, 4)):
        r = recs[f]
        assert r["attribution"] == HA.TRACK and r["track_id"] == t, (f, r["reasons"])
        assert r["selection"]["method"] == "NEAREST_WRIST_AMONG_PARTNERS"
        assert r["selection"]["margin_ratio"] >= HA.DEFAULT_CONFIG["min_margin_ratio"]
        partner = {3: 1, 4: 2}[t]
        reach = {c["track_id"]: c.get("reach_ratio") for c in r["candidates"]}
        assert reach[t] < reach[partner], reach
        # the far side's players are never in the choice for a near contact, and vice versa
        assert all(c["half"] != r["side"] for c in r["candidates"]
                   if c["track_id"] not in (t, partner))


# ============================================================== 2 ambiguous contacts
def test_03_ambiguous_contacts_are_refused_with_the_reason_that_applied():
    w = SR.rally()
    # the detector's side contradicts the shuttle's extremum -> conflict, never a quiet override
    recs, _ = attribute(w, sides={36: "bottom"})
    r = recs[36]
    assert r["attribution"] == HA.UNKNOWN and HA.U_SIDE_CONFLICT in r["reasons"]
    assert r["track_id"] is None and r["side"] is None and r["confidence"] is None
    # a player standing on the net line cannot be excluded
    w = SR.rally(feet_m={1: (3.05, 6.6), 2: (3.05, 10.4)})
    recs, _ = attribute(w)
    assert HA.U_NET in recs[36]["reasons"] and recs[36]["attribution"] == HA.UNKNOWN
    # doubles partners whose boxes overlap at the contact
    w = SR.rally(contacts=((12, 2), (36, 3), (60, 4)), doubles=True, landing_m=(4.0, 2.5),
                 feet_m={1: (4.05, 3.4), 3: (4.35, 3.4), 2: (1.6, 10.0), 4: (4.5, 10.0)})
    recs, _ = attribute(w)
    assert recs[36]["attribution"] == HA.UNKNOWN
    assert HA.U_OVERLAP in recs[36]["reasons"], recs[36]["reasons"]


def test_04_partners_too_close_or_out_of_reach_are_refused():
    traj, idx = _near_contact_traj()
    tracker = {"state": PE.WARM, "reason": "HISTORY_AT_LEAST_WARMUP"}
    contact = {"frame": 50, "side": "bottom"}
    shuttle = (100.0, 360.0)
    # reach 0.20 vs 0.25 box heights: a margin of 0.05 < 0.15
    win = {"players": [_player(2, (0.3, 0.8), (shuttle[0], shuttle[1] + 20)),
                       _player(4, (0.7, 0.8), (shuttle[0], shuttle[1] + 25), bbox=(300, 0, 340, 100))]}
    r = HA.attribute(contact, traj, idx, win, tracker, _Court(), frame_h=720)
    assert r["attribution"] == HA.UNKNOWN and r["reasons"] == [HA.U_PARTNER_MARGIN], r["reasons"]
    # both beyond reach
    win = {"players": [_player(2, (0.3, 0.8), (shuttle[0], shuttle[1] + 70)),
                       _player(4, (0.7, 0.8), (shuttle[0], shuttle[1] + 95), bbox=(300, 0, 340, 100))]}
    r = HA.attribute(contact, traj, idx, win, tracker, _Court(), frame_h=720)
    assert r["reasons"] == [HA.U_PARTNER_REACH], r["reasons"]
    # three players on one side
    win = {"players": [_player(t, (0.2 * t, 0.8), (100, 380), bbox=(100 * t, 0, 100 * t + 40, 100))
                       for t in (2, 3, 4)]}
    r = HA.attribute(contact, traj, idx, win, tracker, _Court(), frame_h=720)
    assert HA.U_CAPACITY in r["reasons"]


# ============================================================== 3 missing pose data
def test_05_missing_pose_does_not_block_a_lone_hitter_but_blocks_a_partner_choice():
    # singles: the side decides; no wrist is needed
    recs, _ = attribute(SR.rally(pose=False))
    assert all(recs[f]["attribution"] == HA.TRACK and recs[f]["track_id"] == t
               for f, t in MID.items())
    # doubles: a partner with no pose can never be ruled out (the hidden-wrist trap)
    for kw in ({"no_pose_tracks": (1,)}, {"hidden_wrist_tracks": (1,)}):
        w = SR.rally(contacts=((12, 2), (36, 3), (60, 4)), doubles=True, landing_m=(4.0, 2.5),
                     **kw)
        recs, _ = attribute(w)
        assert recs[36]["attribution"] == HA.UNKNOWN, kw
        assert HA.U_PARTNER_WRIST in recs[36]["reasons"], (kw, recs[36]["reasons"])
        assert recs[60]["attribution"] == HA.TRACK and recs[60]["track_id"] == 4


# ============================================================== 4 occlusion
def test_06_an_occluded_hitter_is_never_replaced_by_another_player():
    # singles: the far hitter is missing around the contact -> no candidate, and the near player
    # (present, on the other half) is not chosen
    recs, _ = attribute(SR.rally(absent={1: (30, 40)}))
    r = recs[36]
    assert r["attribution"] == HA.UNKNOWN and r["track_id"] is None
    assert HA.U_MISSING in r["reasons"] and HA.U_NO_CANDIDATE in r["reasons"]
    # doubles: the far hitter (3) is missing; its partner (1) is present on the same side and is
    # NOT chosen, because the missing one may be the hitter
    w = SR.rally(contacts=((12, 2), (36, 3), (60, 4)), doubles=True, landing_m=(4.0, 2.5),
                 absent={3: (34, 38)})
    recs, _ = attribute(w)
    assert recs[36]["attribution"] == HA.UNKNOWN and HA.U_MISSING in recs[36]["reasons"]
    # a cross-side image overlap does not block a side-first decision; it is recorded
    traj, idx = _near_contact_traj()
    near = _player(2, (0.5, 0.8), flags=("OVERLAP", "IDENTITY_SWAP_RISK"))
    near["overlaps_with"] = [1]
    far = _player(1, (0.5, 0.2))
    r = HA.attribute({"frame": 50, "side": "bottom"}, traj, idx, {"players": [near, far]},
                     {"state": PE.WARM}, _Court(), frame_h=720)
    assert r["attribution"] == HA.TRACK and r["track_id"] == 2
    assert "CROSS_SIDE_IMAGE_OVERLAP" in r["flags"]


# ============================================================== 5 invalid court geometry
def test_07_an_invalid_court_attributes_nothing_and_a_broken_first_court_does_not_leak():
    for bad in (SR.FLIPPED_QUAD, SR.MIRRORED_QUAD, SR.ROTATED_QUAD):
        recs, block = attribute(SR.rally(record_quad=bad))
        assert all(r["attribution"] == HA.UNKNOWN and HA.U_COURT in r["reasons"]
                   for r in recs.values()), bad
        assert block["summary"]["attributed_to_a_track"] == 0
        # the trajectory evidence is still reported, court-free, for the operator
        assert recs[36]["side_evidence"]["trajectory"]["side"] == "top"
        # the detector's side is court-derived: without a validated court it decides nothing
        assert recs[12]["side"] is None and HA.U_SIDE_UNRESOLVED in recs[12]["reasons"]
        assert recs[12]["side_evidence"]["decided_by"] is None
    # production's FIRST valid court is flipped (as on upload_0fa84e5a3b); the shot's validated
    # court is not: the layer uses the shot court and attributes correctly
    from streamlit_app.services import contact_stroke_service as CSS
    from src.contact_events import court_policy as CP
    w = SR.rally(first_valid_frame=5, first_valid_quad=SR.ROTATED_QUAD)
    first = CSS.court_frame_for(w["video_id"], w["records"])
    assert {"FLIPPED", "MIRRORED"} <= set(CP.check_quad(first.quad, (1280, 720)))
    recs, _ = attribute(w)
    assert all(recs[f]["track_id"] == t for f, t in MID.items())
    # no frame size: no area test, so no court is ever validated - never a default size
    recs, _ = attribute(SR.rally(), geometry={"status": "UNAVAILABLE",
                                             "reasons": ["NO_FRAME_SIZE_SUPPLIED"]})
    assert all(HA.U_COURT in r["reasons"] for r in recs.values())


# ============================================================== 6 unavailable tracks
def test_08_unavailable_or_unusable_tracks_are_refused():
    w = SR.rally()
    for rec in w["records"]:
        rec["players"] = []
    recs, _ = attribute(w)
    assert all(recs[f]["reasons"] == [HA.U_NO_PLAYERS] for f in MID), \
        [r["reasons"] for r in recs.values()]
    assert recs[12]["reasons"] == [HA.U_SIDE_UNRESOLVED, HA.U_NO_PLAYERS]
    # a hitter present at the contact but missing from most of the window
    traj, idx = _near_contact_traj()
    sparse = _player(2, (0.5, 0.8), frames=(49, 50, 51), continuity=0.2)
    r = HA.attribute({"frame": 50, "side": "bottom"}, traj, idx,
                     {"players": [sparse, _player(1, (0.5, 0.2))]}, {"state": PE.WARM},
                     _Court(), frame_h=720)
    assert r["reasons"] == [HA.U_DISCONTINUOUS] and r["track_id"] is None
    assert r["confidence"] is None and r["attribution"] == HA.UNKNOWN
    # a cold tracker (the run starts at a frame gap just before the contact)
    w = SR.rally()
    w["records"] = [r for r in w["records"] if not 26 <= r["frame_index"] <= 30]
    recs, _ = attribute(w)
    assert recs[36]["tracker"]["state"] == PE.COLD
    assert HA.U_COLD in recs[36]["reasons"] and recs[36]["attribution"] == HA.UNKNOWN
    # a present player whose feet cannot be placed on the court cannot be excluded
    w = SR.rally()
    for rec in w["records"]:
        for p in rec["players"]:
            if p["local_track_id"] == 2:
                p["foot_image_xy"], p["bbox"] = None, None
    recs, _ = attribute(w)
    assert HA.U_UNPLACEABLE in recs[36]["reasons"] and recs[36]["attribution"] == HA.UNKNOWN


# ============================================================== 7 temporal association
def test_09_a_mistimed_contact_loses_its_trajectory_support():
    w = SR.rally()
    events = [{"frame": 44, "side": "top"}]          # 8 frames after the real far contact
    recs, _ = attribute(w, events=events)
    r = recs[44]
    tr = r["side_evidence"]["trajectory"]
    assert tr["status"] != HA.T_RESOLVED, tr
    # what remains is the detector's side only, which never decides on its own (/2)
    assert r["attribution"] == HA.UNKNOWN and r["reasons"] == [HA.U_SIDE_UNRESOLVED]
    assert r["side_evidence"]["decided_by"] is None and r["confidence"] is None
    # 4 frames late: the real extremum (frame 36) is inside the window but outside the
    # tolerance, so it is reported as NOT at the contact and decides nothing
    recs, _ = attribute(w, events=[{"frame": 40, "side": "top"}])
    tr = recs[40]["side_evidence"]["trajectory"]
    assert tr["status"] == HA.T_NOT_AT_CONTACT and tr["extremum_frame"] == 36, tr
    assert recs[40]["attribution"] == HA.UNKNOWN
    assert recs[40]["reasons"] == [HA.U_SIDE_UNRESOLVED] and recs[40]["confidence"] is None
    # a contact frame the records do not hold has no trajectory point at all
    recs, _ = attribute(w, events=[{"frame": 5000, "side": "top"}])
    assert recs[5000]["side_evidence"]["trajectory"]["status"] == HA.T_NO_POINT
    assert recs[5000]["attribution"] == HA.UNKNOWN
    # a hitter seen only three frames BEFORE the contact is missing AT it
    traj, idx = _near_contact_traj()
    early = _player(2, (0.5, 0.8), frames=range(40, 48))
    r = HA.attribute({"frame": 50, "side": "bottom"}, traj, idx,
                     {"players": [early, _player(1, (0.5, 0.2))]}, {"state": PE.WARM},
                     _Court(), frame_h=720)
    assert HA.U_MISSING in r["reasons"] and r["attribution"] == HA.UNKNOWN


def test_10_only_observed_points_count_as_side_evidence():
    # the same peak, but every point near it is INTERPOLATED: no evidence
    traj, idx = _traj([(f, 100.0, 300.0 + 10.0 * (f - 44) if f <= 50 else 360.0 - 12.0 * (f - 50),
                        ST.OBSERVED if abs(f - 50) > 6 else ST.INTERPOLATED)
                       for f in range(40, 61)])
    tside = HA.trajectory_side(traj, idx, 50, HA.DEFAULT_CONFIG, 720)
    assert tside["status"] == HA.T_TOO_FEW, tside
    # a flat track has no prominent extremum
    traj, idx = _traj([(f, 100.0 + f, 300.0, ST.OBSERVED) for f in range(40, 61)])
    assert HA.trajectory_side(traj, idx, 50, HA.DEFAULT_CONFIG, 720)["status"] == HA.T_FLAT


# ============================================================== 8 abstention behaviour
def test_11_an_abstention_never_carries_a_guess():
    worlds = [SR.rally(record_quad=SR.FLIPPED_QUAD), SR.rally(absent={1: (30, 40)}),
              SR.rally(contacts=((12, 2), (36, 3), (60, 4)), doubles=True, landing_m=(4.0, 2.5),
                       no_pose_tracks=(1,))]
    seen = 0
    for w in worlds:
        recs, _ = attribute(w)
        for r in recs.values():
            if r["attribution"] == HA.UNKNOWN:
                seen += 1
                assert r["track_id"] is None and r["confidence"] is None and r["reasons"]
                assert set(r["reasons"]) <= set(HA.REASONS)
            else:
                assert r["reasons"] == [] and r["track_id"] is not None
    assert seen >= 4


def test_12_the_rule_is_pure_and_deterministic():
    w = SR.rally()
    before = json.dumps(w["records"], sort_keys=True)
    a, _ = attribute(copy.deepcopy(w))
    b, _ = attribute(copy.deepcopy(w))
    assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)
    attribute(w)
    assert json.dumps(w["records"], sort_keys=True) == before, "the records were mutated"


def test_14_neither_side_source_decides_alone():
    w = SR.rally()
    # the shuttle's path resolves the far contact, but the detector gave no side to agree with
    recs, _ = attribute(w, events=[{"frame": 36, "side": None}])
    r = recs[36]
    assert r["side_evidence"]["trajectory"]["status"] == HA.T_RESOLVED
    assert r["attribution"] == HA.UNKNOWN and r["reasons"] == [HA.U_NO_DETECTOR_SIDE], r["reasons"]
    assert r["side"] is None and r["track_id"] is None
    # an unrecognised detector side is no side at all
    recs, _ = attribute(w, events=[{"frame": 36, "side": "left"}])
    assert recs[36]["reasons"] == [HA.U_NO_DETECTOR_SIDE]
    # with the detector's side, the same contact is decided
    recs, _ = attribute(w, events=[{"frame": 36, "side": "top"}])
    assert recs[36]["attribution"] == HA.TRACK and recs[36]["track_id"] == 1


def test_15_a_collapsed_first_court_does_not_leak_into_the_layer():
    """The production first-valid court collapses (as on upload_0fa84e5a3b): every player maps
    onto one half and the stroke layer's own rule refuses every contact. The layer uses the
    shot's validated court and binds the true hitters."""
    from streamlit_app.services import contact_stroke_service as CSS
    from src.contact_events import court_policy as CP
    from src.stroke import court_frame as CF
    w = SR.rally(first_valid_frame=3, first_valid_quad=COLLAPSED_QUAD)
    first = CSS.court_frame_for(w["video_id"], w["records"])
    assert {"FLIPPED", "MIRRORED"} <= set(CP.check_quad(first.quad, (1280, 720)))
    by_frame = {r["frame_index"]: r for r in w["records"]}
    for c in w["contacts"]:
        v = CF.associate_hitter(by_frame[c["frame"]]["players"], c["side"], first)
        assert v["status"] in ("AMBIGUOUS_SAME_SIDE", "NO_CANDIDATE_ON_SIDE"), v["status"]
    recs, _ = attribute(w)
    assert all(recs[f]["attribution"] == HA.TRACK and recs[f]["track_id"] == t
               for f, t in MID.items()), {f: recs[f]["reasons"] for f in MID}


def test_16_a_plausible_but_displaced_court_never_names_a_wrong_track():
    """A court can pass every quad check and still sit in the wrong place, so `validated` is not
    `right`. Slide the records' court along the image: each contact stays the true hitter or UNKNOWN."""
    for doubles, contacts in ((False, ((12, 2), (36, 1), (60, 2))),
                              (True, ((12, 2), (36, 1), (60, 4), (84, 3)))):
        truth = dict(contacts)
        for dy in (-160.0, -80.0, -40.0, 40.0, 80.0, 120.0):
            quad = [[x, y + dy] for x, y in SR.SOUND_QUAD]
            w = SR.rally(contacts=contacts, doubles=doubles, record_quad=quad)
            recs, _ = attribute(w)
            for f, r in recs.items():
                if r["attribution"] == HA.TRACK:
                    assert r["track_id"] == truth[f], (doubles, dy, f, r["track_id"])
                else:
                    assert r["track_id"] is None and r["reasons"], (doubles, dy, f)


def test_17_hitter_and_stroke_stay_separate():
    """The hitter is found without the stroke and says nothing about it."""
    w = SR.rally()
    events = [{"frame": c["frame"], "side": c["side"], "stroke_label": "smash",
               "stroke": "Smash"} for c in w["contacts"]]
    with_label, _ = attribute(w, events=events)
    without, _ = attribute(w)
    assert json.dumps(with_label, sort_keys=True) == json.dumps(without, sort_keys=True)
    for r in with_label.values():
        assert not {k for k in r if "stroke" in k}, sorted(r)


def test_13_the_regression_runner_lists_this_module():
    runner = open(os.path.join(ROOT, "scripts", "contact_stroke_tests.py"),
                  encoding="utf-8").read()
    assert '"tests/test_hitter_attribution.py"' in runner


# ==================================================================== runner
def _all():
    return sorted((k, v) for k, v in globals().items()
                  if k.startswith("test_") and callable(v))


if __name__ == "__main__":
    for name, fn in _all():
        try:
            fn()
            _PASSED.append(name)
            print(f"  PASS {name}")
        except Exception as exc:                                          # noqa: BLE001
            _FAILED.append(name)
            print(f"  FAIL {name}: {type(exc).__name__}: {exc}")
    print(f"\n{len(_PASSED)} passed, {len(_FAILED)} failed")
    raise SystemExit(1 if _FAILED else 0)
