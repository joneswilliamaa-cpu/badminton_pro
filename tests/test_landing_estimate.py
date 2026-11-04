"""
Shuttle landing estimation (src/contact_events/landing_estimate.py): a landing in court metres when
the track shows the shuttle coming to rest on a validated court - otherwise an abstention with its
reasons, and never a point.

    python tests/test_landing_estimate.py      (or pytest)

SYNTHETIC ONLY. Rallies come from src/contact_events/synthetic_rally.py, whose landing points are
KNOWN. No stored analysis, dataset or video is read, and no model is loaded. A passing test proves
the rule on known answers, never its error on real footage, which is NOT_MEASURED (no landing
ground truth is cleared for evaluation).
"""
from __future__ import annotations

import copy
import json
import math
import os
import random
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.components.player_performance import COURT_LENGTH_M                # noqa: E402
from src.contact_events import landing_estimate as LE                      # noqa: E402
from src.contact_events import shuttle_trajectory as ST                    # noqa: E402
from src.contact_events import synthetic_rally as SR                       # noqa: E402
from src.contact_events import trajectory_layers as TRL                    # noqa: E402

_PASSED, _FAILED = [], []
GEOM = {"width": 1280, "height": 720, "status": "VALID", "source": "SYNTHETIC_DECLARED"}
ON = TRL.Switch({"side_first_attribution": False, "landing_estimate": True}, "<test>",
                TRL.STATUS_LOADED)
NEAR_END = ((12, 2), (36, 1), (60, 2), (84, 1))      # the far player hits last: lands near


def landings(world, discipline="SINGLES", rallies=None, geometry=GEOM):
    events = [{"frame": c["frame"], "side": c["side"]} for c in world["contacts"]]
    result = {"contact": {"events": events}, "rally": {"rallies": rallies or []},
              "discipline": {"state": discipline}}
    out = TRL.attach(result, world["records"], SR.analysis(world), ON, frame_geometry=geometry)
    block = out["landing_estimate"]
    assert block["state"] == "OK", block
    return {r["contact_frame"]: r for r in block["records"]}, block


def final(world, **kw):
    recs, _ = landings(world, **kw)
    return recs[world["contacts"][-1]["frame"]]


def _err(rec, world):
    return math.hypot(rec["court_xy_m"][0] - world["landing"]["court_m"][0],
                      rec["court_xy_m"][1] - world["landing"]["court_m"][1])


# ============================================================== 1 valid trajectory and court
def test_01_a_settled_landing_on_a_validated_court_is_estimated_where_it_fell():
    for contacts, land, half in ((NEAR_END, (4.6, 11.6), "NEAR"),
                                 (((12, 2), (36, 1), (60, 2)), (1.0, 1.4), "FAR")):
        w = SR.rally(contacts=contacts, landing_m=land)
        r = final(w)
        assert r["status"] == LE.ESTIMATED and r["reasons"] == [], r["reasons"]
        assert _err(r, w) < 0.05, (r["court_xy_m"], land)
        assert r["termination"] == "SETTLED" and r["half"] == half
        assert r["landing_frame"] == w["landing"]["frame"]
        assert 0.0 < r["uncertainty_m"] < 0.5
        assert r["line_call"]["call"] == "IN"
        assert r["coordinate_frame"] == "PROJECT_FAR_LEFT_ORIGIN_Y_TOWARD_NEAR_METRES"
        assert r["label"] == "UNVERIFIED"


def test_02_the_far_court_landing_is_not_the_lowest_image_point():
    """COURTSIDE's rule (lowest image point of the post-hit track) is right for a flight toward
    the camera and wrong for one away from it: the near hitter's contact is lower on screen than
    the far floor. Measured here on the same observed run."""
    w = SR.rally(landing_m=(1.0, 1.4))
    r = final(w)
    assert r["status"] == LE.ESTIMATED and _err(r, w) < 0.05
    from src.contact_events import court_policy as CP
    from src.contact_events import production_layers as PL
    ctx = PL.Context(w["records"], SR.analysis(w), {"contact": {"events": []}}, None, GEOM)
    obs = [p for p in ctx.traj["points"] if p["status"] == ST.OBSERVED and p["frame"] >= 62]
    lowest = max(obs, key=lambda p: p["y"])
    court = list(ctx.courts.values())[0]
    cx, cy = court.to_court(lowest["x"], lowest["y"])
    wrong = math.hypot(cx * 6.10 - 1.0, cy * 13.40 - 1.4)
    assert wrong > 3.0, wrong                   # COURTSIDE's point would be metres away
    assert CP.PLAN_VERSION


# ============================================================== 2 invalid court
def test_03_an_invalid_court_gives_no_landing_and_no_coordinates():
    for bad in (SR.FLIPPED_QUAD, SR.MIRRORED_QUAD, SR.ROTATED_QUAD):
        r = final(SR.rally(record_quad=bad))
        assert r["status"] == LE.ABSTAINED and r["reasons"] == [LE.A_COURT], (bad, r["reasons"])
        for k in ("court_xy_m", "court_xy_m_near_origin", "uncertainty_m", "line_call", "half"):
            assert r[k] is None, k
    # no frame size: no court is validated, and none is assumed
    r = final(SR.rally(), geometry={"status": "UNAVAILABLE", "reasons": ["NO_FRAME_SIZE"]})
    assert r["status"] == LE.ABSTAINED and LE.A_COURT in r["reasons"]


# ============================================================== 3 missing trajectory frames
def test_04_short_detection_gaps_are_bridged_and_long_ones_end_the_track():
    w = SR.rally(shuttle_gaps=[(68, 70), (76, 78)])
    r = final(w)
    assert r["status"] == LE.ESTIMATED and _err(r, w) < 0.05, r["reasons"]
    # a gap longer than max_gap_frames in mid-descent: the track is lost
    r = final(SR.rally(shuttle_gaps=[(74, 84)]))
    assert r["status"] == LE.ABSTAINED and r["court_xy_m"] is None
    assert set(r["reasons"]) & {LE.A_GAP, LE.A_NO_END, LE.A_FEW}, r["reasons"]
    # nothing after the contact at all
    r = final(SR.rally(shuttle_off_after=61))
    assert r["status"] == LE.ABSTAINED and LE.A_FEW in r["reasons"]


# ============================================================== 4 occluded shuttle
def test_05_an_occluded_shuttle_is_never_given_a_landing():
    # lost while still descending: no rest, no bounce -> no point
    r = final(SR.rally(shuttle_off_after=80))
    assert r["status"] == LE.ABSTAINED and r["court_xy_m"] is None and r["image_xy"] is None
    assert set(r["reasons"]) & {LE.A_GAP, LE.A_NO_END}, r["reasons"]
    # comes to rest on a player's body in the image (could be caught, or in front of the player)
    r = final(SR.rally(landing_m=(3.0, 2.2)))
    assert r["status"] == LE.ABSTAINED and r["reasons"] == [LE.A_BODY], r["reasons"]
    assert r["court_xy_m"] is None


# ============================================================== 5 shuttle leaving the frame
def test_06_a_shuttle_that_leaves_the_frame_has_no_landing():
    r = final(SR.rally(landing_m=None, leave_frame=True))
    assert r["status"] == LE.ABSTAINED and r["reasons"] == [LE.A_LEFT], r["reasons"]
    assert r["court_xy_m"] is None
    # it comes to rest, but at the very edge of the image: part of it may be outside the frame
    r = final(SR.rally(contacts=NEAR_END, landing_m=(-1.79, 13.3)))
    assert r["status"] == LE.ABSTAINED and r["reasons"] == [LE.A_EDGE], (r["reasons"],
                                                                         r["image_xy"])
    assert r["court_xy_m"] is None
    # a camera cut before the shuttle lands ends the flight: another shot is another view
    r = final(SR.rally(cut_at=74))
    assert r["status"] == LE.ABSTAINED and r["reasons"] == [LE.A_CUT], r["reasons"]
    assert r["court_xy_m"] is None


# ============================================================== 6 coordinate conversion
def test_07_coordinates_are_in_the_project_frame_and_the_near_origin_frame_is_labelled():
    w = SR.rally(contacts=NEAR_END, landing_m=(4.6, 11.6))
    r = final(w)
    x, y = r["court_xy_m"]
    assert r["court_xy_m_near_origin"] == [x, round(COURT_LENGTH_M - y, 2)]
    assert r["half"] == "NEAR" and y > COURT_LENGTH_M / 2
    # the hitter's own half: a flight must cross the net, so a landing there is refused
    w2 = SR.rally(landing_m=(4.6, 11.6))           # the NEAR player hits last
    r2 = final(w2)
    assert r2["status"] == LE.ABSTAINED and r2["reasons"] == [LE.A_OWN_HALF], r2["reasons"]
    assert r2["court_xy_m"] is None and r2["line_call"] is None
    assert r["flags"] == []


def test_13_a_missed_last_contact_never_moves_the_landing_onto_the_earlier_flight():
    """The detector misses the far player's last hit (frame 84). The near player's contact at 60
    then looks final, and the track runs through the missed hit to the real landing. The landing
    must not be credited to frame 60."""
    w = SR.rally(contacts=NEAR_END, landing_m=(4.6, 11.6))
    missed = dict(w, contacts=w["contacts"][:3])
    recs, _ = landings(missed)
    r = recs[60]
    assert r["status"] == LE.ABSTAINED and r["court_xy_m"] is None, r
    assert LE.A_REVERSAL in r["reasons"], r["reasons"]
    assert any(abs(f - 84) <= 2 for f in r["trajectory"]["reversal_frames"])
    # with the hit detected, the same landing is estimated for the right flight
    recs, _ = landings(w)
    assert recs[84]["status"] == LE.ESTIMATED


# ============================================================== 7 uncertainty
def test_08_uncertainty_grows_with_the_detection_box_and_with_distance():
    near = final(SR.rally(contacts=NEAR_END, landing_m=(3.0, 11.6)))
    far = final(SR.rally(landing_m=(1.0, 1.4)))
    big = final(SR.rally(contacts=NEAR_END, landing_m=(3.0, 11.6), shuttle_half_px=8.0))
    assert near["status"] == far["status"] == big["status"] == LE.ESTIMATED
    assert far["uncertainty_m"] > near["uncertainty_m"], (far["uncertainty_m"],
                                                          near["uncertainty_m"])
    assert big["uncertainty_m"] > near["uncertainty_m"]
    assert big["sigma_px"] > near["sigma_px"]
    # a bounce: the floor touch lies between frames, so the frame step is added
    b = final(SR.rally(contacts=NEAR_END, landing_m=(3.0, 11.6), bounce=True))
    assert b["status"] == LE.ESTIMATED and b["termination"] == "BOUNCE", b["reasons"]
    assert b["uncertainty_m"] > near["uncertainty_m"], (b["uncertainty_m"], near["uncertainty_m"])


# ============================================================== 8 boundary and out of court
def test_09_line_calls_respect_the_uncertainty_and_the_discipline():
    out = final(SR.rally(contacts=NEAR_END, landing_m=(6.5, 11.0)))
    assert out["line_call"]["call"] == "OUT" and out["line_call"]["margin_m"] < 0
    on_line = final(SR.rally(contacts=NEAR_END, landing_m=(6.10, 11.0)), discipline="DOUBLES")
    assert on_line["line_call"]["call"] == "UNCERTAIN", on_line["line_call"]
    on_singles_line = final(SR.rally(contacts=NEAR_END, landing_m=(5.64, 11.0)))
    assert on_singles_line["line_call"]["call"] == "UNCERTAIN"
    alley = SR.rally(contacts=NEAR_END, landing_m=(0.25, 11.0))     # doubles alley
    assert final(alley, discipline="SINGLES")["line_call"]["call"] == "OUT"
    assert final(alley, discipline="DOUBLES")["line_call"]["call"] == "IN"
    unk = final(alley, discipline="DISCIPLINE_UNKNOWN")["line_call"]
    assert unk["call"] == "UNCERTAIN" and unk["reason"] == "DISCIPLINE_UNKNOWN_AND_THE_CALLS_DIFFER"
    # a point that projects far off any floor is not a landing
    r = final(SR.rally(landing_m=(3.0, -6.5)))
    assert r["status"] == LE.ABSTAINED and LE.A_PROJ in r["reasons"], r["reasons"]


# ============================================================== flights, rallies, purity
def test_10_only_rally_final_flights_can_land():
    w = SR.rally(contacts=NEAR_END, landing_m=(4.6, 11.6))
    recs, block = landings(w)
    for f in (12, 36, 60):
        assert recs[f]["status"] == LE.NOT_APPLICABLE
        assert recs[f]["reasons"] == [LE.N_NEXT]
    assert block["summary"]["rally_end_source"] == "CONTACT_GAP"
    # with rally records, the last contact of each rally is the final one
    rallies = [{"sequence": [{"frame": 12}, {"frame": 36}]},
               {"sequence": [{"frame": 60}, {"frame": 84}]}]
    recs, block = landings(w, rallies=rallies)
    assert block["summary"]["rally_end_source"] == "RALLY_RECORDS"
    assert recs[36]["status"] != LE.NOT_APPLICABLE and recs[84]["status"] == LE.ESTIMATED
    assert recs[12]["status"] == LE.NOT_APPLICABLE
    assert block["metrics"]["landing_error_m"] == "NOT_MEASURED"


def test_11_the_estimate_is_pure_and_deterministic():
    w = SR.rally(contacts=NEAR_END, landing_m=(4.6, 11.6))
    before = json.dumps(w["records"], sort_keys=True)
    a, _ = landings(copy.deepcopy(w))
    b, _ = landings(copy.deepcopy(w))
    assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)
    landings(w)
    assert json.dumps(w["records"], sort_keys=True) == before, "the records were mutated"
    # interpolated points are never evidence: the same run with the settle frames interpolated
    # instead of observed cannot land
    traj = {"points": [{"frame": f, "segment": 0, "shot_id": 0, "x": 500.0,
                        "y": 300.0 + 10 * min(f, 20),
                        "status": ST.OBSERVED if f <= 20 else ST.INTERPOLATED}
                       for f in range(0, 40)]}
    from src.stroke.court_frame import CourtFrame
    court = CourtFrame("t", SR.SOUND_QUAD)
    r = LE.estimate(0, 39, traj, ST.index(traj), court, (1280, 720))
    assert r["status"] == LE.ABSTAINED and r["court_xy_m"] is None, r


def test_14_no_false_precision():
    """Metres to the centimetre, never the millimetre beside a decimetre-scale uncertainty; the
    uncertainty is rounded UP, so it is never shown smaller than measured."""
    for w in (SR.rally(contacts=NEAR_END, landing_m=(4.6, 11.6)),
              SR.rally(landing_m=(1.0, 1.4)),
              # a millimetre-precise truth: the estimate must still be reported to 0.01 m
              SR.rally(contacts=NEAR_END, landing_m=(3.137, 10.873), shuttle_half_px=5.0)):
        r = final(w)
        assert r["status"] == LE.ESTIMATED, r["reasons"]
        for v in r["court_xy_m"] + r["court_xy_m_near_origin"] + [r["uncertainty_m"]]:
            assert abs(v * 100 - round(v * 100)) < 1e-6, v
        assert r["uncertainty_m"] >= LE.PRECISION_M
        assert r["schema"] == LE.SCHEMA == "shuttle_landing_estimate/4"
    # rounded up: the reported uncertainty is not below the unrounded spread
    import src.contact_events.landing_estimate as mod
    real_ceil = mod.math.ceil
    seen = []

    class M:
        def __getattr__(self, k):
            return getattr(math, k)

        @staticmethod
        def ceil(v):
            seen.append(v)
            return real_ceil(v)
    mod.math = M()
    try:
        r = final(SR.rally(contacts=NEAR_END, landing_m=(3.137, 10.873), shuttle_half_px=5.0))
    finally:
        mod.math = math
    assert seen and r["uncertainty_m"] + 1e-9 >= seen[-1] * LE.PRECISION_M - 1e-9


def test_15_every_refusal_condition_has_its_own_reason():
    """One synthetic scenario per refusal reason; together they reach every reason there is."""
    from src.stroke.court_frame import CourtFrame
    seen = {}

    def note(rec, expect):
        assert rec["status"] == LE.ABSTAINED and expect in rec["reasons"], (expect, rec["reasons"])
        assert rec["court_xy_m"] is None and rec["uncertainty_m"] is None
        seen[expect] = True
    note(final(SR.rally(record_quad=SR.FLIPPED_QUAD)), LE.A_COURT)
    note(final(SR.rally(record_quad=[[x, y + 240.0] for x, y in SR.SOUND_QUAD])), LE.A_PLACEMENT)
    jump = SR.rally()
    for rec in jump["records"]:
        if 74 <= rec["frame_index"] and rec["shuttle"]:
            b = rec["shuttle"]["bbox"]
            rec["shuttle"]["bbox"] = [b[0] + 400, b[1], b[2] + 400, b[3]]
    note(final(jump), LE.A_JUMP)
    note(final(SR.rally(cut_at=74)), LE.A_CUT)
    note(final(SR.rally(shuttle_gaps=[(74, 84)])), LE.A_GAP)
    note(final(SR.rally(shuttle_off_after=61)), LE.A_FEW)
    note(final(SR.rally(landing_m=None, leave_frame=True)), LE.A_LEFT)
    note(final(SR.rally(contacts=NEAR_END, landing_m=(-1.79, 13.3))), LE.A_EDGE)
    note(final(SR.rally(landing_m=(3.0, 2.2))), LE.A_BODY)
    note(final(SR.rally(landing_m=(3.0, -6.5))), LE.A_PROJ)
    note(final(SR.rally(landing_m=(4.6, 11.6))), LE.A_OWN_HALF)
    w = SR.rally(contacts=NEAR_END, landing_m=(4.6, 11.6))
    recs, _ = landings(dict(w, contacts=w["contacts"][:3]))
    note(recs[60], LE.A_REVERSAL)
    traj = {"points": [{"frame": f, "segment": 0, "shot_id": 0, "x": 500.0, "y": 300.0 + 4 * f,
                        "status": ST.OBSERVED} for f in range(0, 40)]}
    court = CourtFrame("t", SR.SOUND_QUAD)
    idx = ST.index(traj)
    note(LE.estimate(0, 39, traj, idx, court, (1280, 720)), LE.A_NO_END)    # still descending
    note(LE.estimate(500, 520, traj, idx, court, (1280, 720)), LE.A_OUTSIDE)
    note(LE.estimate(0, 39, traj, idx, court, None), LE.A_FRAME)
    every = {v for k, v in vars(LE).items() if k.startswith("A_") and isinstance(v, str)}
    assert set(seen) == every, sorted(every - set(seen))


def _jittered(world, px):
    """The same world with every frame's court moved by up to `px` (alternating), the shape a noisy
    per-frame court takes. The picture does not change, so the landing's truth does not either."""
    w = copy.deepcopy(world)
    for rec in w["records"]:
        d = px if rec["frame_index"] % 2 else -px
        quad = [[x + d, y + d] for x, y in w["quad"]]
        rec["court"]["homography_image_to_court"] = SR.image_to_court_h(quad)
    return w


def test_16_a_court_that_moves_within_the_shot_widens_the_uncertainty():
    w = SR.rally(contacts=NEAR_END, landing_m=(5.2, 11.0))
    still = final(w, discipline="DOUBLES")
    assert still["court_spread_px"] == 0.0 and still["line_call"]["call"] == "IN", still["line_call"]
    moved = final(_jittered(w, 15.0), discipline="DOUBLES")
    assert moved["status"] == LE.ESTIMATED, moved["reasons"]
    assert moved["court_spread_px"] > 15.0 and moved["sigma_px"] > still["sigma_px"]
    assert moved["detection_sigma_px"] == still["detection_sigma_px"]
    assert moved["uncertainty_m"] > 3 * still["uncertainty_m"], (moved["uncertainty_m"],
                                                                  still["uncertainty_m"])
    # the same point, now within the wider uncertainty of the line: no IN is claimed
    assert moved["line_call"]["call"] == "UNCERTAIN", moved["line_call"]
    # what it does not cover is stated, because a consistently misplaced court does not move
    assert still["uncertainty_excludes"] == moved["uncertainty_excludes"] == \
        "SYSTEMATIC_COURT_CALIBRATION_ERROR"
    # frames with no usable court are not counted as agreement or as movement
    assert LE.court_spread_px({}, {"first_frame": 0, "last_frame": 5}, None, (1280, 720)) == 0.0
    assert LE.court_spread_px({}, None, object(), (1280, 720)) == 0.0


def test_17_known_landings_in_and_out_of_court_end_to_end():
    """Through the real entry, one known point per case, in both halves."""
    far = ((12, 2), (36, 1), (60, 2))
    for contacts, land, disc, call in (
            (NEAR_END, (3.05, 10.0), "SINGLES", "IN"),         # middle of the near half
            (far, (3.05, 3.0), "SINGLES", "IN"),               # middle of the far half
            (NEAR_END, (3.05, 14.2), "SINGLES", "OUT"),        # past the near baseline
            (far, (3.05, -1.2), "DOUBLES", "OUT"),             # past the far baseline
            (NEAR_END, (6.6, 9.0), "DOUBLES", "OUT")):         # past the doubles sideline
        w = SR.rally(contacts=contacts, landing_m=land)
        r = final(w, discipline=disc)
        assert r["status"] == LE.ESTIMATED, (land, r["reasons"])
        assert _err(r, w) < 0.1, (land, r["court_xy_m"])
        assert r["line_call"]["call"] == call, (land, r["line_call"])
        assert r["line_call"]["discipline_assumed"] == disc
    # an orientation error is not a landing: a court turned round for the whole shot gives none
    for quad in (SR.ROTATED_QUAD, SR.MIRRORED_QUAD):
        r = final(SR.rally(contacts=NEAR_END, landing_m=(3.05, 10.0), record_quad=quad))
        assert r["status"] == LE.ABSTAINED and r["reasons"] == [LE.A_COURT], r["reasons"]
        assert r["court_xy_m"] is None and r["line_call"] is None


def _shaken(world, px, seed):
    """The same world with independent detection noise of up to `px` on the shuttle's position."""
    rng = random.Random(seed)
    w = copy.deepcopy(world)
    for rec in w["records"]:
        if rec.get("shuttle"):
            dx, dy = rng.uniform(-px, px), rng.uniform(-px, px)
            b = rec["shuttle"]["bbox"]
            rec["shuttle"]["bbox"] = [b[0] + dx, b[1] + dy, b[2] + dx, b[3] + dy]
    return w


def test_18_detection_jitter_is_not_taken_for_a_bounce():
    """The shuttle's jitter on the way down can look like a small rebound. Taking it for one puts
    the landing metres from the floor point, so with noise the rule abstains or lands where it fell."""
    w = SR.rally(contacts=NEAR_END, landing_m=(3.0, 10.5))
    false_bounce = 0
    for seed in range(40):
        noisy = _shaken(w, 6.0, seed)
        r = final(noisy)
        assert r["trajectory"]["track_noise_px"] > 1.0, r["trajectory"]
        if r["status"] == LE.ESTIMATED and _err(r, noisy) > 1.0:
            false_bounce += 1
    assert false_bounce == 0, false_bounce
    # a slow descent is where jitter can mimic a rebound: without the noise test about 1 track in 6
    # "bounces" at this noise, with it about 1 in 200
    from src.stroke.court_frame import CourtFrame
    court = CourtFrame("t", SR.SOUND_QUAD)
    bounces = 0
    for seed in range(200):
        rng = random.Random(seed)
        traj = {"points": [{"frame": f, "segment": 0, "shot_id": 0,
                            "x": 640.0 + rng.uniform(-1.0, 1.0),
                            "y": 300.0 + 1.5 * f + rng.uniform(-6.0, 6.0),
                            "status": ST.OBSERVED} for f in range(60)]}
        r = LE.estimate(0, 59, traj, ST.index(traj), court, (1280, 720))
        bounces += r["termination"] == "BOUNCE"
    assert bounces <= 3, bounces
    # a clean track's noise is nil, so a real rebound is still a bounce
    clean = final(SR.rally(contacts=NEAR_END, landing_m=(3.0, 11.6), bounce=True))
    assert clean["status"] == LE.ESTIMATED and clean["termination"] == "BOUNCE", clean["reasons"]
    assert clean["trajectory"]["track_noise_px"] < 1.0
    # the estimator: known noise, and too little track to say
    rng = random.Random(1)
    run = [{"frame": f, "y": 100.0 + 2.0 * f + rng.gauss(0.0, 5.0)} for f in range(400)]
    assert 4.0 < LE.track_noise_px(run) < 6.0, LE.track_noise_px(run)
    assert LE.track_noise_px(run[:4]) == 0.0
    # frames that are not consecutive say nothing about the jitter
    assert LE.track_noise_px([{"frame": f * 3, "y": float(f % 2) * 50} for f in range(20)]) == 0.0


def test_12_the_regression_runner_lists_this_module():
    runner = open(os.path.join(ROOT, "scripts", "contact_stroke_tests.py"),
                  encoding="utf-8").read()
    assert '"tests/test_landing_estimate.py"' in runner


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
