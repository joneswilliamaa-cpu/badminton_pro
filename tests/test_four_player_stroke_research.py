"""
Four-player stroke research inference - src/stroke_doubles/research_inference.py,
research_features.py and research_rules.py: pose + racket + shuttle -> contact, hitter and
stroke as separate UNVERIFIED research predictions, disabled.

    python tests/test_four_player_stroke_research.py      (or pytest)

Synthetic only: invented four-player rallies built in memory. No dataset, label file or video
is read, and nothing is written. These tests prove the component extracts, refuses, abstains
and reports correctly - never that any stroke is recognised. Nothing here is accuracy evidence.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.stroke_doubles import research_features as RF                     # noqa: E402
from src.stroke_doubles import research_inference as RI                    # noqa: E402
from src.stroke_doubles import research_rules as RR                        # noqa: E402

_PASSED, _FAILED = [], []
GOOD = [[380.0, 320.0], [900.0, 320.0], [1070.0, 680.0], [210.0, 680.0]]
FPS = 30.0
DOUBLES = {"fps": FPS, "width": 1280, "height": 720, "match_format": "DOUBLES"}
NAME = "Jane Q Player-Match-Final"
C = 48
H = 190.0                                                     # the near hitter's box height
FRONT = (400, 310, 480, 500)                                  # feet y 500 -> depth ~0.24
MID = (400, 370, 480, 560)                                    # feet y 560 -> depth ~0.54
REAR = (400, 450, 480, 640)                                   # feet y 640 -> depth ~0.86
OTHERS = {1: (500, 250, 560, 400), 2: (700, 250, 760, 400), 4: (800, 450, 880, 640)}
HEIGHT_Y = {"OVERHEAD": 0.02, "MID": 0.25, "UNDERHAND": 0.55}  # wrist y as a fraction of h
ON = {**RI.DEFAULTS, "enabled": True}
VIDEO_EXT = (".mp4", ".mov", ".avi", ".mkv", ".m4v", ".webm", ".mts")


# ==================================================================== fixtures
def _hom(quad):
    from src.components.player_performance import COURT_LENGTH_M, COURT_WIDTH_M
    from src.stroke.court_frame import _homography
    return _homography(quad, [[0.0, 0.0], [COURT_WIDTH_M, 0.0],
                              [COURT_WIDTH_M, COURT_LENGTH_M], [0.0, COURT_LENGTH_M]]).tolist()


def _player(tid, box, wrist=None, prov="detected", pose=True, conf=None):
    """An anatomically placed COCO-17 pose (ankles on the box's bottom edge). `conf`:
    {keypoint index: confidence} overrides, for occlusion."""
    x1, y1, x2, y2 = box
    w, h, cx = x2 - x1, y2 - y1, (x1 + x2) / 2.0
    pts = [(cx, y1 + 0.08 * h), (cx - 0.05 * w, y1 + 0.06 * h), (cx + 0.05 * w, y1 + 0.06 * h),
           (cx - 0.1 * w, y1 + 0.07 * h), (cx + 0.1 * w, y1 + 0.07 * h),
           (cx - 0.25 * w, y1 + 0.2 * h), (cx + 0.25 * w, y1 + 0.2 * h),
           (cx - 0.35 * w, y1 + 0.35 * h), (cx + 0.35 * w, y1 + 0.35 * h),
           (cx - 0.4 * w, y1 + 0.5 * h), (cx + 0.4 * w, y1 + 0.5 * h),
           (cx - 0.15 * w, y1 + 0.55 * h), (cx + 0.15 * w, y1 + 0.55 * h),
           (cx - 0.15 * w, y1 + 0.78 * h), (cx + 0.15 * w, y1 + 0.78 * h),
           (cx - 0.15 * w, float(y2)), (cx + 0.15 * w, float(y2))]
    kps = [{"x": float(x), "y": float(y), "confidence": 0.9} for x, y in pts]
    if wrist is not None:
        kps[10] = {"x": float(wrist[0]), "y": float(wrist[1]), "confidence": 0.9}
    for i, c in (conf or {}).items():
        kps[i] = {**kps[i], "confidence": c}
    return {"local_track_id": tid, "bbox": [x1, y1, x2, y2], "confidence": 0.9,
            "provenance": prov, "is_player": True, "foot_image_xy": [cx, y2],
            "track_age_frames": 100, "frames_since_real_detection": 0, "frames_since_seen": 0,
            "confirmed": True,
            "identity": {"identity_source": "TRACK_CONTINUITY", "identity_status": "ACTIVE",
                         "identity_score": None, "stable_player_id": NAME + "_player_01"},
            "pose": {"status": "HIGH", "keypoints": kps} if pose else
            {"status": "MISSING", "keypoints": []}}


def contact_point(box=FRONT, height="UNDERHAND"):
    x1, y1, x2, y2 = box
    return ((x1 + x2) / 2.0 + 0.4 * (x2 - x1), y1 + HEIGHT_Y[height] * (y2 - y1))


def scene(n=90, contact=C, hitter=3, box=FRONT, height="UNDERHAND", swing=(6.0, -8.0),
          pre=(0.0, 12.0), post=(0.0, -60.0), shuttle_span=8, shuttle=None,
          racket=(0.0, 30.0), rackets=None, rally=None, t=None, others=None, tid_of=None,
          box_of=None, prov=None, pose=None, conf=None, extra=None, valid=True,
          frame_index=None, shot=None):
    """One synthetic four-player rally. The hitter's right wrist sweeps smoothly through the
    contact point at `swing` px/frame (held still beyond 6 frames); the shuttle arrives with
    velocity `pre` and leaves with `post` (px/frame), observed within `shuttle_span` frames
    of the contact. `racket`: the racket centre's offset from the wrist (None: no racket).
    Overrides: shuttle(f) -> True/False/dict; rackets(f) -> list; rally(f) -> dict;
    tid_of(tid, f); box_of(tid, f); prov(tid, f); pose(tid, f); conf(tid, f) -> {i: c};
    extra(f) -> more player rows; frame_index(f) -> the index written into the record."""
    boxes = {**(OTHERS if others is None else others), hitter: box}
    cpx, cpy = contact_point(box, height)
    out = []
    for f in range(n):
        k = max(-6, min(6, f - contact))
        wrist = (cpx + swing[0] * k, cpy + swing[1] * k)
        ps = []
        for tid, b in sorted(boxes.items()):
            bb = (box_of(tid, f) if box_of else None) or b
            pv = prov(tid, f) if prov else "detected"
            ps.append(_player((tid_of(tid, f) if tid_of else None) or tid, bb,
                              wrist=wrist if tid == hitter else None, prov=pv,
                              # a Kalman-predicted box carries no measured pose
                              pose=(pose(tid, f) if pose else True) and pv != "predicted",
                              conf=conf(tid, f) if conf else None))
        ps += list(extra(f)) if extra else []
        d = f - contact
        sx, sy = (cpx + 5 + (pre[0] * d if d < 0 else post[0] * d),
                  cpy - 5 + (pre[1] * d if d < 0 else post[1] * d))
        s = shuttle(f) if shuttle else abs(d) <= shuttle_span
        sh = s if isinstance(s, dict) else (
            {"bbox": [sx - 3, sy - 3, sx + 3, sy + 3], "confidence": 0.9} if s else None)
        if rackets is not None:
            rk = rackets(f)
        elif racket is not None:
            rx, ry = wrist[0] + racket[0], wrist[1] + racket[1]
            rk = [{"bbox": [rx - 15, ry - 25, rx + 15, ry + 25], "confidence": 0.7}]
        else:
            rk = []
        rec = {"frame_index": frame_index(f) if frame_index else f, "video_id": NAME,
               "shot": {"shot_id": shot(f) if shot else 0, "is_boundary": False,
                        "is_dissolve": False},
               "court": ({"valid": True, "homography_image_to_court": _hom(GOOD)} if valid
                         else {"valid": False, "homography_image_to_court": None}),
               "players": ps, "rackets": rk, "shuttle": sh}
        ts = f / FPS if t is None else t(f)
        if ts is not None:
            rec["timestamp_seconds"] = ts
        r = rally(f) if rally else None
        if r is not None:
            rec["experimental_analytics"] = {"rally": r}
        out.append(rec)
    return out


def hit(frame=C, side="bottom", status="CONTACT_CANDIDATE", **kw):
    return {"event_id": "c%d" % frame, "frame_index": frame, "status": status, "side": side,
            "timestamp_seconds": frame / FPS, **kw}


def rally_at(start, rid="r1", status="RALLY_CANDIDATE", start_status="START_OBSERVED"):
    def f(frame):
        if frame < start:
            return None
        return {"rally_id": rid, "sequence": 1, "status": status,
                "validation_status": "NOT_VALIDATED",
                "start": {"frame": start, "timestamp_sec": start / FPS, "status": start_status},
                "end": {"frame": None, "timestamp_sec": None, "status": "ONGOING"}}
    return f


def run(frames=None, contacts=None, video=DOUBLES, config=None, **kw):
    cfg = {**ON, **(config or {})}
    return RI.FourPlayerStrokeResearch(config=cfg).run(
        frames if frames is not None else scene(), contacts if contacts is not None
        else [hit()], video, **kw)


def one(frames=None, **kw):
    res = run(frames, **kw)
    assert res["status"] == RI.OK and len(res["events"]) == 1, (res["status"], res["reasons"])
    return res["events"][0]


def S(e, name):
    return e["features"]["signals"][name]


def abstains(e, *reasons):
    st = e["stroke"]
    assert st["status"] == RR.ABSTAIN and st["label"] is None and st["support"] is None, st
    for r in reasons:
        assert r in st["abstain_reasons"], (r, st["abstain_reasons"])
    return st


def classified(e, label):
    st = e["stroke"]
    assert st["status"] == RR.CLASSIFIED and st["label"] == label, \
        (st["status"], st["label"], st["abstain_reasons"], st.get("candidates"))
    assert st["support"]["calibrated"] is False and st["support"]["is_probability"] is False
    assert 0 < st["support"]["value"] <= 1
    return st


def _sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def _signal_invariant(e):
    """No signal carries a value unless MEASURED; every state is declared."""
    for n, s in e["features"]["signals"].items():
        assert s["state"] in RF.STATES, (n, s)
        if s["state"] != RF.MEASURED:
            assert s["value"] is None, (n, s)
            assert s.get("reason"), (n, s)


# The rally serve context FALSE: an earlier supported contact of the same rally candidate.
SERVE_FALSE = {"value": RR.SERVE_FALSE}


# ==================================================================== 1. disabled by default
def test_01_disabled_by_default_and_reads_nothing():
    cfg = json.load(open(RI.CONFIG_PATH, encoding="utf-8"))
    assert cfg["schema"] == RI.CONFIG_SCHEMA and cfg["enabled"] is False
    assert cfg["production_routing"] == "NONE"
    loaded = RI.load_config()
    assert loaded["enabled"] is False and loaded["config_problems"] == [], loaded
    # a loaded config can be passed back in; switching it on is the only change needed
    again = RI.FourPlayerStrokeResearch(config={**loaded, "enabled": True})
    assert again.cfg["enabled"] is True and again.cfg["config_problems"] == []
    # the shipped thresholds are the declared defaults, visible and unchanged
    assert cfg["features"] == RF.DEFAULT_CONFIG and cfg["rules"] == RR.DEFAULT_CONFIG

    class Unreadable:
        def __iter__(self):
            raise AssertionError("a disabled component read its input")
    shipped = RI.FourPlayerStrokeResearch()
    res = shipped.run(Unreadable(), Unreadable(), DOUBLES)
    assert res["status"] == RI.DISABLED and res["events"] == [] and res["validated"] is False
    h = shipped.health_check()
    assert h["enabled"] is False and h["status"] == "NOT_OPERATIONAL"
    assert h["accuracy"] == RI.NOT_EVALUATED and h["production_routing"] == "NONE"
    assert h["temporal_model"]["state"] == "TRAINING_BLOCKED"
    # an unreadable or inconsistent config is disabled, with the reason
    with tempfile.TemporaryDirectory() as d:
        for text, code in (("{not json", "CONFIG_UNREADABLE:JSONDecodeError"),
                           ("[]", "CONFIG_UNREADABLE:ValueError"),
                           ('{"enabled": "yes"}', "ENABLED_NOT_A_BOOLEAN"),
                           ('{"enabled": true, "surprise": 1}', "UNKNOWN_SETTING:surprise"),
                           ('{"enabled": true, "labels": ["smash", "push"]}',
                            "LABELS_NOT_A_SUBSET_OF_THE_DRAFT_TAXONOMY"),
                           ('{"enabled": true, "labels": []}',
                            "LABELS_NOT_A_SUBSET_OF_THE_DRAFT_TAXONOMY"),
                           ('{"enabled": true, "rules": {"fast_min_shuttle_speed_bh_per_s": 1}}',
                            "RULE_SETTINGS_INCONSISTENT:speed_bands"),
                           ('{"enabled": true, "rules": {"abstain_when_contact_contradicted": 1}}',
                            "RULE_SETTING_NOT_A_BOOLEAN:abstain_when_contact_contradicted"),
                           ('{"enabled": true, "features": {"half_window_s": 0}}',
                            "FEATURE_SETTING_NOT_POSITIVE:half_window_s"),
                           ('{"enabled": true, "features": {"min_shuttle_points_each_side": 1}}',
                            "FEATURE_SETTING_TOO_SMALL:min_shuttle_points_each_side"),
                           ('{"enabled": true, "features": {"nope": 1}}',
                            "UNKNOWN_FEATURE_SETTING:nope"),
                           ('{"enabled": true, "schema": "other/1"}', "CONFIG_SCHEMA_MISMATCH")):
            p = os.path.join(d, "c.json")
            open(p, "w", encoding="utf-8").write(text)
            c = RI.load_config(p)
            assert c["enabled"] is False and code in c["config_problems"], (text, c)
            assert RI.FourPlayerStrokeResearch(config_path=p).run(
                Unreadable(), Unreadable(), DOUBLES)["status"] == RI.DISABLED
        assert RI.load_config(os.path.join(d, "absent.json"))["enabled"] is False
    # an invalid video or an unestablished format is refused before anything is built
    for bad, code in (({**DOUBLES, "fps": 0}, "INVALID_FPS"),
                      ({**DOUBLES, "match_format": "UNKNOWN_FORMAT"},
                       "MATCH_FORMAT_NOT_ESTABLISHED_FAIL_CLOSED")):
        r = run(video=bad)
        assert r["status"] == RI.INSUFFICIENT_INPUT and code in r["reasons"], r


# ==================================================================== 2. features
def test_02_feature_extraction_on_a_clean_four_player_hit():
    e = one()
    _signal_invariant(e)
    assert e["schema"] == RI.EVENT_SCHEMA and e["label"] == "UNVERIFIED_RESEARCH_OUTPUT"
    assert e["validated"] is False and e["research_only"] is True
    assert e["hitter"]["status"] == RR.H_CANDIDATE and e["hitter"]["track_id"] == 3
    assert e["hitter"]["players_in_window"] == 4 and e["hitter"]["court_half"] == "NEAR"
    assert e["hitter"]["four_player_capacity_exceeded"] is False
    f = e["features"]
    assert f["window"]["available"] and f["window"]["frames"] == [C - 15, C + 15]
    assert f["hitter"]["striking_wrist"] == "right_wrist" and f["hitter"]["pose_frame"] == C
    assert abs(f["hitter"]["box_height_px"] - H) < 1e-6
    # pose: underhand contact, body-relative, side-agnostic
    assert S(e, "pose.visible_keypoints")["value"] == 17
    hgt = S(e, "pose.striking_wrist_height_bh")["value"]
    assert abs(hgt - (0.2 - HEIGHT_Y["UNDERHAND"])) < 1e-3, hgt
    assert S(e, "pose.striking_elbow_angle_deg")["state"] == RF.MEASURED
    assert S(e, "pose.trunk_lean_deg")["value"] == 0.0
    sw = S(e, "pose.wrist_peak_speed_bh_per_s")["value"]
    assert abs(sw - 10 * FPS / H) < 1e-2, sw
    assert S(e, "pose.striking_wrist_vertical_velocity_bh_per_s")["value"] > 0   # rising
    # court: feet through the validated shot court
    assert S(e, "court.half")["value"] == "NEAR"
    assert 0.15 < S(e, "court.depth_from_net")["value"] < 0.33
    assert S(e, "court.depth_from_net")["net_y_source"] == "UNIT_COURT_MIDLINE"
    assert S(e, "player.feet_speed_pre_contact_bh_per_s")["value"] == 0.0
    # racket: linked to the hitter's wrist; orientation is not measurable
    assert S(e, "racket.link_at_contact")["value"] == RF.LINKED
    off = S(e, "racket.head_offset_at_contact_bh")["value"]
    assert abs(off[0]) < 1e-6 and abs(off[1] - 30 / H) < 1e-3, off
    assert S(e, "racket.detection_confidence_at_contact")["calibrated"] is False
    assert S(e, "racket.orientation")["state"] == RF.UNAVAILABLE
    assert S(e, "racket.linked_frames")["value"] == 31
    assert abs(S(e, "racket.peak_speed_bh_per_s")["value"] - 10 * FPS / H) < 1e-2
    assert S(e, "racket.peak_acceleration_bh_per_s2")["state"] == RF.MEASURED
    # shuttle: observed only, both sides of the contact
    assert S(e, "shuttle.status_at_contact")["value"] == "OBSERVED"
    assert S(e, "shuttle.observed_pre_frames")["value"] == 8
    assert S(e, "shuttle.observed_post_frames")["value"] == 8
    assert abs(S(e, "shuttle.post_speed_bh_per_s")["value"] - 60 * FPS / H) < 1e-2
    assert abs(S(e, "shuttle.pre_speed_bh_per_s")["value"] - 12 * FPS / H) < 1e-2
    assert S(e, "shuttle.post_speed_bh_per_s")["perspective_confounded"] is True
    assert abs(S(e, "shuttle.direction_change_deg")["value"] - 180.0) < 1e-6
    assert S(e, "shuttle.post_image_direction_deg")["rule_use"] == \
        "NOT_USED_PERSPECTIVE_CONFOUNDED"
    # contact: the existing event, supported by the observed turn
    assert e["contact"]["frame_index"] == C and e["contact"]["trajectory_support"] == \
        RR.SUPPORTED and e["contact"]["validated"] is False
    assert S(e, "contact.racket_shuttle_distance_bh")["state"] == RF.MEASURED
    assert S(e, "contact.wrist_shuttle_reach_ratio")["state"] == RF.MEASURED
    assert f["flags"] == [] and e["missing_signals"] == [
        {"signal": "racket.orientation", "state": RF.UNAVAILABLE,
         "reason": "AXIS_ALIGNED_BOX_HAS_NO_ORIENTATION"}]
    # a far-court hitter of the four is handled the same way
    far = one(scene(hitter=2, box=(700, 250, 760, 400), post=(0.0, 40.0), pre=(0.0, -12.0)),
              contacts=[hit(side="top")])
    assert far["hitter"]["track_id"] == 2 and far["hitter"]["court_half"] == "FAR"
    assert S(far, "court.half")["value"] == "FAR"


# ==================================================================== 3. baseline outputs
def test_03_baseline_predictions_end_to_end():
    # no rally context -> serve UNKNOWN: an underhand stroke is never asserted
    e = one()
    assert e["serve_context"]["value"] == RR.SERVE_UNKNOWN
    st = abstains(e, RR.A_AMBIGUOUS)
    assert st["candidates"] == ["lift", "serve"] and st["not_ruled_out"] == ["serve"]
    # overhead from mid court, slow -> drop
    drop = one(scene(box=MID, height="OVERHEAD", post=(0.0, -20.0), racket=(0.0, -30.0)))
    classified(drop, "drop")
    assert drop["stroke"]["rules"]["serve"]["verdict"] == "EXCLUDED"     # overhead is no serve
    assert set(drop["supporting_signals"]["stroke"][0]) == {"signal", "band", "value"}
    # overhead, fast -> smash and clear cannot be told apart: AMBIGUOUS by design
    fast = one(scene(box=REAR, height="OVERHEAD", post=(0.0, -120.0), racket=(0.0, -30.0)))
    st = abstains(fast, RR.A_AMBIGUOUS)
    assert st["candidates"] == ["smash", "clear"] or st["candidates"] == ["clear", "smash"]
    # front court, underhand, slow, gentle -> net shot ... unless serve is not ruled out
    net = one(scene(box=FRONT, height="UNDERHAND", post=(0.0, -6.0)))
    assert abstains(net, RR.A_AMBIGUOUS)["candidates"] == ["net_shot", "serve"]
    # an overhead, fast stroke from the front court matches no draft label (a net kill?)
    kill = one(scene(box=FRONT, height="OVERHEAD", post=(0.0, -120.0), racket=(0.0, -30.0)))
    st = abstains(kill, RR.A_NO_RULE, "POSSIBLY_OUTSIDE_THE_DRAFT_TAXONOMY")
    assert st["rules"]["smash"]["verdict"] == "EXCLUDED"
    # every event keeps the three predictions apart
    for ev in (e, drop, fast, net, kill):
        assert set(ev) >= {"contact", "hitter", "stroke"}
        assert ev["uncertainty"]["calibrated"] is False
        assert ev["uncertainty"]["kind"] == "HEURISTIC_NOT_A_PROBABILITY"
        assert "THRESHOLDS_DECLARED_NOT_FITTED" in ev["uncertainty"]["sources"]
        _signal_invariant(ev)


# ==================================================================== 4. missing detections
def test_04_missing_detections():
    # no racket at all: racket signals MISSING, the decision does not move
    with_r = one(scene(box=MID, height="OVERHEAD", post=(0.0, -20.0), racket=(0.0, -30.0)))
    no_r = one(scene(box=MID, height="OVERHEAD", post=(0.0, -20.0), racket=None))
    assert S(no_r, "racket.link_at_contact")["reason"] == "NO_RACKET_DETECTION"
    assert S(no_r, "contact.racket_shuttle_distance_bh")["state"] == RF.MISSING
    classified(no_r, "drop")
    a, b = with_r["stroke"]["rules"]["drop"], no_r["stroke"]["rules"]["drop"]
    assert a["evaluable"] == b["evaluable"] + 1 and a["satisfied"] == b["satisfied"] + 1
    rk = [c for c in b["conditions"] if c["band"] == "racket_head"][0]
    assert rk["state"] == "NOT_EVALUABLE" and rk["observed"] is None
    assert "RACKET_LINK_NOT_VALIDATED" not in no_r["uncertainty"]["sources"]
    # no shuttle at all: no hitter (the attribution needs an observed shuttle), no stroke
    blind = one(scene(shuttle=lambda f: False))
    assert blind["contact"]["trajectory_support"] == RR.UNCERTAIN
    assert blind["hitter"]["status"] == RR.H_UNKNOWN
    assert "NO_OBSERVED_SHUTTLE_NEAR_CONTACT" in blind["hitter"]["reasons"]
    abstains(blind, RR.A_HITTER)
    assert S(blind, "shuttle.post_speed_px_per_s")["state"] == RF.MISSING
    # the shuttle seen only up to the contact: no post-contact speed -> insufficient
    pre_only = one(scene(box=MID, height="OVERHEAD", shuttle=lambda f: C - 8 <= f <= C,
                         racket=(0.0, -30.0)))
    assert pre_only["hitter"]["status"] == RR.H_CANDIDATE
    assert S(pre_only, "shuttle.post_speed_bh_per_s")["state"] == RF.MISSING
    assert pre_only["contact"]["trajectory_support"] == RR.UNCERTAIN
    st = abstains(pre_only, RR.A_INSUFFICIENT)
    assert "shuttle.post_speed_bh_per_s" in st["missing_for_a_decision"]
    # a detection every other frame: the gaps are interpolated, never counted as observations
    sparse = one(scene(box=MID, height="OVERHEAD", post=(0.0, -20.0), racket=(0.0, -30.0),
                       shuttle=lambda f: abs(f - C) <= 8 and (f - C) % 2 == 0))
    assert S(sparse, "shuttle.observed_pre_frames")["value"] == 4
    assert S(sparse, "shuttle.observed_post_frames")["value"] == 4
    assert abs(S(sparse, "shuttle.post_speed_bh_per_s")["value"] - 20 * FPS / H) < 1e-2
    # the hitter's boxes Kalman-predicted around the contact: no measured pose there
    pred = one(scene(prov=lambda tid, f: "predicted" if tid == 3 and abs(f - C) <= 3
                     else "detected"))
    assert pred["hitter"]["status"] == RR.H_UNKNOWN          # no wrist at the shuttle frames
    abstains(pred, RR.A_HITTER)
    # a predicted box never yields keypoints, even if a row carries some; a signal never
    # carries a value it was not measured with
    assert RF.visible_keypoints(_player(3, MID, prov="predicted"), 0.3) == {}
    assert len(RF.visible_keypoints(_player(3, MID), 0.3)) == 17
    # a `recovered` row (the tracker's low-confidence match of a REAL detection) is measured;
    # treating it as missing would discard observed evidence (2026-10-22 upstream audit)
    assert len(RF.visible_keypoints(_player(3, MID, prov="recovered"), 0.3)) == 17
    assert RF.MEASURED_PROVENANCE == ("detected", "recovered")
    rec = one(scene(prov=lambda tid, f: "recovered" if tid == 3 else "detected"))
    assert rec["hitter"]["status"] == RR.H_CANDIDATE
    assert rec["features"]["hitter"]["pose_frame"] == C
    assert S(rec, "racket.linked_frames")["value"] == 31
    assert S(rec, "pose.striking_wrist_height_bh")["state"] == RF.MEASURED
    for state in (RF.MISSING, RF.AMBIGUOUS, RF.UNAVAILABLE):
        assert RF.signal(state, 5.0, reason="X")["value"] is None
    # a hitter with no measured pose at all: every pose signal is MISSING, never filled
    nopose = RF.extract(*_ctx_hit(scene(pose=lambda tid, f: tid != 3)),
                        attribution={"attribution": "TRACK", "track_id": 3})
    for n, s in nopose["signals"].items():
        if n.startswith("pose."):
            assert s["state"] == RF.MISSING and s["value"] is None, (n, s)


def _ctx_hit(frames, frame=C):
    from src.stroke_doubles import pipeline as P
    pipe = P.DoublesStrokePipeline(config=dict(P.DEFAULTS), backend=None)
    ctx = pipe.build_context(frames, DOUBLES)
    h = pipe.detect_candidate_hit([hit(frame)], ctx.video_id, fps=FPS)["hits"][0]
    return ctx, h


# ==================================================================== 5. occlusion
def test_05_occlusion():
    # the hitter's wrists invisible (confidence below 0.3) at every frame: no hitter
    # (the far player's wrist is then nearest the shuttle, on the wrong half: still unknown)
    hidden = one(scene(conf=lambda tid, f: {9: 0.1, 10: 0.1} if tid == 3 else None))
    assert hidden["hitter"]["status"] == RR.H_UNKNOWN and hidden["hitter"]["track_id"] is None
    row = [p for p in hidden["hitter"]["players_considered"] if p["track_id"] == 3][0]
    assert row["why_not"] == "NO_WRIST_AT_SHUTTLE_FRAMES" and row["reach_ratio"] is None
    assert "SIDE_CONFLICT" in hidden["hitter"]["reasons"]
    abstains(hidden, RR.A_HITTER)
    # shoulders hidden: the hitter is known, the contact height is not -> insufficient
    nosh = one(scene(conf=lambda tid, f: {5: 0.1, 6: 0.1} if tid == 3 else None))
    assert nosh["hitter"]["status"] == RR.H_CANDIDATE
    assert S(nosh, "pose.striking_wrist_height_bh")["reason"] == "NO_VISIBLE_SHOULDER"
    st = abstains(nosh, RR.A_INSUFFICIENT)
    assert "pose.striking_wrist_height_bh" in st["missing_for_a_decision"]
    # the striking arm's elbow hidden: elbow angle MISSING, the height still measured
    noel = one(scene(conf=lambda tid, f: {8: 0.1} if tid == 3 else None))
    assert S(noel, "pose.striking_elbow_angle_deg")["reason"] == "ARM_CHAIN_NOT_VISIBLE"
    assert S(noel, "pose.striking_wrist_height_bh")["state"] == RF.MEASURED
    # the partner's box overlapping the hitter at the contact: occlusion -> no hitter
    over = one(scene(box_of=lambda tid, f: (420, 330, 500, 520) if tid == 4 and
                     abs(f - C) <= 1 else None))
    assert over["hitter"]["status"] == RR.H_UNKNOWN
    assert "OCCLUSION_OR_OVERLAP_AT_CONTACT" in over["hitter"]["reasons"]
    abstains(over, RR.A_HITTER)
    for ev in (hidden, nosh, noel, over):
        _signal_invariant(ev)


# ==================================================================== 6. frame-index errors
def test_06_frame_index_errors():
    base = scene()
    # a duplicated frame index inside the window: reported, never repaired; stroke abstains
    dup = base + [dict(base[C + 3])]
    e = one(dup)
    audit = run(dup)["frame_audit"]
    assert audit["duplicate_frame_index"] == [C + 3] and audit["clean"] is False
    assert e["features"]["bad_frames_in_window"] == [C + 3]
    assert "FRAME_INDEX_ERROR_IN_WINDOW" in e["contact"]["reasons"]
    abstains(e, RR.A_FRAMES)
    # the same duplicate outside the window changes nothing for this contact
    far = one(base + [dict(base[2])])
    assert far["features"]["bad_frames_in_window"] == [] and \
        far["stroke"]["abstain_reasons"] == one()["stroke"]["abstain_reasons"]
    # non-integer and negative indices are counted and never placed in a window
    junk = base + [{**base[0], "frame_index": "48"}, {**base[0], "frame_index": True},
                   {**base[0], "frame_index": -4}]
    r = run(junk)
    assert r["frame_audit"]["non_integer_frame_index"] == 2
    assert r["frame_audit"]["negative_frame_index"] == [-4]
    assert r["events"][0]["stroke"]["abstain_reasons"] == one()["stroke"]["abstain_reasons"]
    # a timestamp that goes backwards marks its frame
    back = scene(t=lambda f: (f - 2) / FPS if f == C + 2 else f / FPS)
    rb = run(back)
    assert C + 2 in rb["frame_audit"]["non_increasing_timestamp_frames"]
    abstains(rb["events"][0], RR.A_FRAMES)
    # the contact frame missing from the records: outside any run, nothing is assumed
    gap = [r for r in base if r["frame_index"] != C]
    g = one(gap)
    assert "CONTACT_FRAME_NOT_IN_RECORDS" in g["features"]["flags"]
    assert g["hitter"]["status"] == RR.H_UNKNOWN
    assert "CONTACT_OUTSIDE_A_CONTIGUOUS_RUN" in g["hitter"]["reasons"]
    abstains(g, RR.A_HITTER)
    # a camera cut 5 frames before the contact: the window never reaches across it
    cut = one(scene(shot=lambda f: 0 if f < C - 5 else 1))
    w = cut["features"]["window"]
    assert w["frames"] == [C - 5, C + 15] and w["clipped"]["start"] == "CAMERA_CUT"
    assert w["requested"] == [C - 15, C + 15] and w["run"]["first_frame"] == C - 5
    assert S(cut, "shuttle.observed_pre_frames")["value"] == 5
    # an anchor without an integer frame is skipped and reported, never guessed
    sk = run(contacts=[hit(), {"event_id": "x", "frame_index": "48", "status":
                               "CONTACT_CANDIDATE"}])
    assert len(sk["events"]) == 1 and sk["skipped"][0]["reason"] == "NO_INTEGER_FRAME"


# ==================================================================== 7. player-ID switches
def test_07_player_id_switches():
    # the hitter's box jumps to an empty place one frame after the contact (a jump onto the
    # partner's box would instead be an overlap, which the attribution refuses outright)
    empty = (600, 450, 680, 640)
    jump = one(scene(box_of=lambda tid, f: empty if tid == 3 and f > C else None))
    hf = jump["features"]["hitter"]
    assert hf["jump_frames"] == [C + 1] and hf["identity_at_contact"] == RF.AMBIGUOUS
    assert "TRACK_JUMP_POSSIBLE_ID_SWITCH" in jump["features"]["flags"]
    assert jump["hitter"]["status"] == RR.H_UNCERTAIN
    assert RR.A_HITTER_TRACK in jump["hitter"]["reasons"]
    abstains(jump, RR.A_HITTER_TRACK)
    # a jump far from the contact: evidence limited to the continuous part, decision kept
    late = one(scene(box_of=lambda tid, f: empty if tid == 3 and f > C + 10 else None))
    assert late["features"]["hitter"]["continuous_segment"] == [C - 15, C + 10]
    assert late["hitter"]["status"] == RR.H_CANDIDATE
    assert "EVIDENCE_LIMITED_TO_THE_CONTINUOUS_PART" in late["features"]["flags"]
    assert late["stroke"]["abstain_reasons"] == one()["stroke"]["abstain_reasons"]
    # the tracker hands the hitter a NEW id after the contact: the old id's rows end there;
    # the new id is never joined to it
    renum = one(scene(tid_of=lambda tid, f: 7 if tid == 3 and f > C + 4 else None))
    assert renum["hitter"]["track_id"] == 3
    assert "TRACK_ENDS_INSIDE_WINDOW" in renum["features"]["flags"]
    assert renum["features"]["hitter"]["continuous_segment"] == [C - 15, C + 15]
    assert S(renum, "racket.linked_frames")["value"] == 20         # C-15 .. C+4 only
    # two rows carrying the hitter's id at the contact: the identity there is ambiguous
    twin = one(scene(extra=lambda f: [_player(3, empty)] if f == C else []))
    assert twin["features"]["hitter"]["duplicate_frames"] == [C]
    assert twin["features"]["hitter"]["identity_at_contact"] == RF.AMBIGUOUS
    assert twin["hitter"]["status"] == RR.H_UNCERTAIN
    abstains(twin, RR.A_HITTER_TRACK)
    # pose evidence never comes from the duplicated frame
    assert twin["features"]["hitter"]["pose_frame"] is None
    for ev in (jump, late, renum, twin):
        _signal_invariant(ev)


# ==================================================================== 8. implausible paths
def test_08_implausible_trajectories():
    kw = dict(box=MID, height="OVERHEAD", racket=(0.0, -30.0))
    # an image speed above the declared bound is AMBIGUOUS, never used as evidence
    e = one(scene(post=(0.0, -120.0), **kw),
            config={"features": {"implausible_shuttle_speed_bh_per_s": 15.0}})
    s = S(e, "shuttle.post_speed_bh_per_s")
    assert s["state"] == RF.AMBIGUOUS and s["value"] is None and "IMPLAUSIBLE" in s["reason"]
    assert S(e, "shuttle.post_speed_px_per_s")["state"] == RF.MEASURED
    assert abstains(e, RR.A_INSUFFICIENT)["missing_for_a_decision"] == \
        ["shuttle.post_speed_bh_per_s"]
    # a low-confidence outlier is rejected by the trajectory and never counted
    def outlier(f):
        if f == C + 2:
            return {"bbox": [1100, 60, 1106, 66], "confidence": 0.3}
        return abs(f - C) <= 8
    o = one(scene(post=(0.0, -20.0), shuttle=outlier, **kw))
    assert S(o, "shuttle.rejected_jump_frames")["value"] == 1
    assert S(o, "shuttle.observed_post_frames")["value"] == 7
    classified(o, "drop")
    # a confident teleport right after the contact starts a new fragment: no velocity spans it
    def teleport(f):
        if C < f <= C + 8:
            return {"bbox": [1100 + f, 60, 1106 + f, 66], "confidence": 0.95}
        return abs(f - C) <= 8
    tp = one(scene(post=(0.0, -20.0), shuttle=teleport, **kw))
    assert S(tp, "shuttle.fragment_break_in_window")["value"] is True
    assert S(tp, "shuttle.post_speed_bh_per_s")["state"] == RF.MISSING
    # the same before the contact: the approach is measured on the contact's own fragment only
    def early(f):
        if C - 8 <= f <= C - 2:                  # only C-1 and C remain on the contact's side
            return {"bbox": [1100 + f, 60, 1106 + f, 66], "confidence": 0.95}
        return abs(f - C) <= 8
    ea = one(scene(post=(0.0, -20.0), shuttle=early, **kw))
    assert S(ea, "shuttle.fragment_break_in_window")["value"] is True
    assert abs(S(ea, "shuttle.direction_change_deg")["value"] - 180.0) < 1e-6
    assert abs(S(ea, "shuttle.pre_speed_bh_per_s")["value"] - 12 * FPS / H) < 1e-2


# ==================================================================== 9. uncertain contact
def test_09_uncertain_contact():
    kw = dict(box=MID, height="OVERHEAD", racket=(0.0, -30.0))
    # observed both sides, no turn: the trajectory contradicts the contact
    straight = one(scene(pre=(0.0, -20.0), post=(0.0, -20.0), **kw))
    assert straight["contact"]["trajectory_support"] == RR.CONTRADICTED
    assert straight["contact"]["uncertain"] is True
    abstains(straight, RR.A_CONTACT)
    # configurable: with the gate off, the stroke rules run on the same evidence
    lenient = one(scene(pre=(0.0, -20.0), post=(0.0, -20.0), **kw),
                  config={"rules": {"abstain_when_contact_contradicted": False}})
    classified(lenient, "drop")
    assert "CONTACT_UNCERTAIN:CONTRADICTED" in lenient["uncertainty"]["sources"]
    # the shuttle seen on one side only: the contact cannot be checked
    one_side = one(scene(shuttle=lambda f: C <= f <= C + 8, post=(0.0, -20.0), **kw))
    assert one_side["contact"]["trajectory_support"] == RR.UNCERTAIN
    assert any(r.startswith("TRAJECTORY_CANNOT_CHECK") for r in one_side["contact"]["reasons"])
    # a served (unverified) contact is always uncertain, and says why
    served = one(scene(post=(0.0, -20.0), **kw), contacts=[{"frame": C}])
    assert served["contact"]["source_status"] == "SERVED_UNVERIFIED"
    assert served["contact"]["uncertain"] is True
    assert "SERVED_CONTACT_NOT_VERIFIED" in served["contact"]["reasons"]
    # contact never moves: two anchors within the event tolerance are one hit, reported
    two = run(scene(post=(0.0, -20.0), **kw), contacts=[hit(), hit(C + 2)])
    assert [e["frame_index"] for e in two["events"]] == [C]
    assert two["skipped"][0]["reason"].startswith("WITHIN_EVENT_TOLERANCE")


# ==================================================================== 10. never evidence
def test_10_absent_racket_or_shuttle_never_becomes_evidence():
    kw = dict(box=MID, height="OVERHEAD", post=(0.0, -20.0))
    w = contact_point(MID, "OVERHEAD")
    # a racket beyond reach is not the hitter's
    far = one(scene(rackets=lambda f: [{"bbox": [w[0] - 215, w[1] + 75, w[0] - 185,
                                                 w[1] + 125], "confidence": 0.9}], **kw))
    assert S(far, "racket.link_at_contact")["reason"] == "NO_RACKET_WITHIN_REACH"
    # a racket nearer another player's wrist is that player's, even within the hitter's reach
    # (player 1's left wrist is at (506, 325); the hitter's striking wrist ~56 px away)
    near_p = one(scene(rackets=lambda f: [{"bbox": [491, 305, 521, 355], "confidence": 0.9}],
                       **kw))
    assert near_p["hitter"]["status"] == RR.H_CANDIDATE
    assert S(near_p, "racket.link_at_contact")["reason"] == "RACKETS_NEARER_TO_ANOTHER_PLAYER"
    # two rackets in reach with no margin: AMBIGUOUS, not chosen
    def two(f):
        k = max(-6, min(6, f - C))
        x, y = w[0] + 6 * k, w[1] - 8 * k
        return [{"bbox": [x - 15, y - 55, x + 15, y - 5], "confidence": 0.8},
                {"bbox": [x - 55, y - 50, x - 25, y], "confidence": 0.8}]
    amb = one(scene(rackets=two, **kw))
    assert S(amb, "racket.link_at_contact")["state"] == RF.AMBIGUOUS
    assert S(amb, "racket.head_offset_at_contact_bh")["value"] is None
    n_amb = S(amb, "racket.ambiguous_frames")["value"]
    assert n_amb >= 13 and n_amb + S(amb, "racket.linked_frames")["value"] + \
        S(amb, "racket.missing_frames")["value"] == 31
    # one racket seen as two overlapping boxes (no NMS) is one racket
    def dup(f):
        k = max(-6, min(6, f - C))
        x, y = w[0] + 6 * k, w[1] - 8 * k - 30
        return [{"bbox": [x - 15, y - 25, x + 15, y + 25], "confidence": 0.7},
                {"bbox": [x - 14, y - 24, x + 16, y + 26], "confidence": 0.6}]
    d = one(scene(rackets=dup, **kw))
    assert S(d, "racket.link_at_contact")["value"] == RF.LINKED
    links = RF._link({"rackets": dup(C), "players": []},
                     _player(3, MID, wrist=w), 3, H, RF.DEFAULT_CONFIG)
    assert links["accounting"]["duplicates_merged"] == 1 and links["racket_index"] == 0
    # malformed racket rows are refused, never repaired
    bad = RF.rackets_of({"rackets": [{"bbox": [1, 2, 3]}, {"bbox": [5, 5, 1, 1],
                                                           "confidence": 0.9},
                                     {"bbox": [0, 0, 9, 9], "confidence": float("nan")}]},
                        RF.DEFAULT_CONFIG)
    assert bad[0] == [] and bad[1]["invalid"] == 3
    # an INTERPOLATED shuttle at the contact is not evidence there
    gapped = one(scene(shuttle=lambda f: abs(f - C) <= 8 and f != C, **kw))
    assert S(gapped, "shuttle.status_at_contact")["value"] == "INTERPOLATED"
    assert S(gapped, "shuttle.status_at_contact")["evidence"] is False
    off = S(gapped, "contact.racket_shuttle_distance_bh")
    assert off["state"] != RF.MEASURED or off["frame_offset"] != 0
    # a confidence floor changes what counts, it never adds a racket
    floor = one(scene(**kw, racket=(0.0, -30.0)),
                config={"features": {"racket_min_confidence": 0.8}})
    assert S(floor, "racket.link_at_contact")["reason"] == "NO_RACKET_DETECTION"
    for ev in (far, near_p, amb, d, gapped, floor):
        _signal_invariant(ev)


# ==================================================================== 11. provenance
def test_11_timestamps_and_ids_keep_their_provenance():
    # the records' own timestamps (offset and slightly slow) are used, never index / fps
    t = (lambda f: 100.0 + f * 1.001 / FPS)
    ids = {1: 11, 2: 12, 3: 13, 4: 14}
    e = one(scene(t=t, tid_of=lambda tid, f: ids[tid]),
            contacts=[hit(timestamp_seconds=7.5)])
    assert abs(e["timestamp_s"] - t(C)) < 1e-6 and abs(e["contact"]["timestamp_s"] - t(C)) < 1e-6
    assert e["provenance"]["contact_time_s_from_event"] == 7.5
    assert abs(S(e, "contact.time_disagreement_s")["value"] - (7.5 - t(C))) < 1e-5
    assert e["provenance"]["timebase"] is not None
    assert e["provenance"]["frame_index"] == "RECORD_FRAME_INDEX_0_BASED_PRESENTATION_ORDER"
    # tracker ids are carried unchanged and are never called persons
    assert e["hitter"]["track_id"] == 13 and e["features"]["hitter"]["track_id"] == 13
    assert e["hitter"]["track_id_space"] == "LOCAL_TRACKER_ID_NOT_A_PERSON"
    assert {p["track_id"] for p in e["hitter"]["players_considered"]} == {11, 12, 13, 14}
    assert e["provenance"]["contact_event_id"] == "c%d" % C
    assert e["event_id"].startswith("ce_") and e["match_ref"].startswith("vid_")
    assert e["versions"]["research"] == RI.VERSION and e["versions"]["rules"] == RR.VERSION
    assert e["versions"]["features"] == RF.VERSION and "attribution_layer" in e["versions"]
    assert e["versions"]["feature_config"] == RF.fingerprint(RF.DEFAULT_CONFIG)
    # without record timestamps the interval source is reported
    nots = one(scene(t=lambda f: None))
    assert "SOME_INTERVALS_FROM_FRAMES_OVER_FPS" in nots["features"]["flags"]
    # no player name or identity string from the records reaches a result
    text = json.dumps(run(scene(t=t)), allow_nan=False)
    assert NAME not in text and "player_01" not in text and "stable_player_id" not in text


# ==================================================================== 12. serve context
def test_12_serve_context_is_symmetric():
    kw = dict(box=FRONT, height="UNDERHAND", post=(0.0, -6.0))
    # an observed rally start 10 frames before the first contact, inside the run -> TRUE
    sv = one(scene(rally=rally_at(C - 10), **kw))
    assert sv["serve_context"]["value"] == RR.SERVE_TRUE
    assert sv["serve_context"]["validated"] is False
    classified(sv, "serve")
    assert sv["stroke"]["rules"]["net_shot"]["verdict"] == "NOT_SCORED"
    assert "RALLY_SEGMENTATION_NOT_VALIDATED" in sv["uncertainty"]["sources"]
    # an overhead contact in serve context fits no rule
    oh = one(scene(rally=rally_at(C - 10), box=MID, height="OVERHEAD", post=(0.0, -20.0)))
    abstains(oh, RR.A_NO_RULE, "SERVE_CONTEXT_TRUE_BUT_SERVE_RULE_FAILED")
    # a rally "starting" at the run's first frame may have begun before the records
    at0 = one(scene(rally=rally_at(0), **kw))
    assert at0["serve_context"]["value"] == RR.SERVE_UNKNOWN
    assert at0["serve_context"]["reasons"] == ["RALLY_STARTS_AT_A_RUN_START:START"]
    # too long after the start (configurable): earlier contacts may have been missed
    late = one(scene(rally=rally_at(5), **kw),
               config={"rules": {"serve_max_delay_from_rally_start_s": 1.0}})
    assert late["serve_context"]["value"] == RR.SERVE_UNKNOWN
    assert late["serve_context"]["reasons"][0].startswith("FIRST_DETECTED_CONTACT_1.43S")
    assert one(scene(rally=rally_at(5), **kw))["serve_context"]["value"] == RR.SERVE_TRUE
    # a start that is only a candidate, or no rally at all -> UNKNOWN
    cand = one(scene(rally=rally_at(C - 10, start_status="START_CANDIDATE"), **kw))
    assert cand["serve_context"]["reasons"] == ["RALLY_START_NOT_OBSERVED"]
    assert one(scene(**kw))["serve_context"]["reasons"] == ["NO_RALLY_CANDIDATE_AT_CONTACT"]
    # FALSE needs a trajectory-SUPPORTED contact of the same rally shortly before
    ctx, h = _ctx_hit(scene(rally=rally_at(C - 30), **kw))
    rules = RR.DEFAULT_CONFIG
    sup = [{"frame": C - 20, "rally_id": "r1", "trajectory_support": RR.SUPPORTED}]
    assert RI.serve_context(ctx, h, sup, rules)["value"] == RR.SERVE_FALSE
    unsup = [{"frame": C - 20, "rally_id": "r1", "trajectory_support": RR.UNCERTAIN}]
    assert RI.serve_context(ctx, h, unsup, rules)["value"] == RR.SERVE_UNKNOWN
    other = [{"frame": C - 20, "rally_id": "r0", "trajectory_support": RR.SUPPORTED}]
    assert RI.serve_context(ctx, h, other, rules)["value"] != RR.SERVE_FALSE
    long_ago = {**rules, "serve_excluded_if_previous_contact_within_s": 0.5}
    assert RI.serve_context(ctx, h, sup, long_ago)["value"] == RR.SERVE_UNKNOWN
    # with serve FALSE the same net shot is classified
    f = RF.extract(ctx, h, RI.FourPlayerStrokeResearch(config=ON).pipeline()
                   .attribute_hitter(h, ctx))
    hitter = RR.predict_hitter({"attribution": "TRACK", "track_id": 3}, f)
    st = RR.classify_stroke(f, hitter, RR.predict_contact(f), RR.SERVE_FALSE)
    assert st["status"] == RR.CLASSIFIED and st["label"] == "net_shot", st["abstain_reasons"]
    assert st["rules"]["serve"]["verdict"] == "EXCLUDED"


# ==================================================================== 13. ground truth
def _gt(items, **kw):
    return {"schema": RI.GROUND_TRUTH_SCHEMA, "labelling": "BLIND_TWO_PASS_ADJUDICATED",
            "independent_of_this_baseline": True, "video_sha256": "a" * 64,
            "match_ref": kw.pop("match_ref", None), "items": items, **kw}


def _item(**kw):
    return {"frame": C, "track_id": 3, "stroke": "drop", "origin": "MANUAL",
            "adjudication": "CONFIRMED_AGREEMENT", "ai_suggestions_shown": False, **kw}


def test_13_reference_labels_are_not_ground_truth_and_nothing_is_invented():
    res = run(scene(box=MID, height="OVERHEAD", post=(0.0, -20.0), racket=(0.0, -30.0)))
    ev = res["evaluation"]
    for k in ("contact_accuracy", "hitter_attribution", "stroke_classification"):
        assert ev[k]["status"] == RI.NOT_EVALUATED and ev[k]["value"] is None
        assert ev[k]["reasons"] == ["NO_ELIGIBLE_GROUND_TRUTH"]
    events, ref = res["events"], res["match_ref"]
    yes = (lambda sha: True)
    # rights must be checked by the caller's gate; absent or failing -> NOT_EVALUATED
    for rc, code in ((None, "RIGHTS_NOT_VERIFIED:NO_RIGHTS_CHECK_SUPPLIED"),
                     (lambda sha: False, "RIGHTS_CHECK_DID_NOT_PASS"),
                     (lambda sha: 1 / 0, "RIGHTS_CHECK_FAILED:ZeroDivisionError")):
        out = RI.evaluate(events, _gt([_item()], match_ref=ref), fps=FPS, rights_check=rc)
        assert out["contact_accuracy"]["status"] == RI.NOT_EVALUATED
        assert code in out["contact_accuracy"]["reasons"], out
    # reference-derived, AI-proposed or unadjudicated items never count
    refs = [_item(origin="REFERENCE_SUGGESTED"), _item(source="BFMD"),
            _item(source_refs=["shuttleset:rally_3"]), _item(reference_refs=[{"x": 1}]),
            _item(origin="AI_PROPOSED"), _item(adjudication="UNRESOLVED_DISAGREEMENT"),
            _item(ai_suggestions_shown=True), _item(frame="48")]
    out = RI.evaluate(events, _gt(refs, match_ref=ref), fps=FPS, rights_check=yes)
    assert out["contact_accuracy"]["reasons"] == ["EMPTY_DENOMINATOR_AFTER_ELIGIBILITY"]
    assert len(out["excluded_items"]) == len(refs)
    assert all(any(p.startswith("REFERENCE_LABELS_ARE_NOT_GROUND_TRUTH") for p in x["problems"])
               for x in out["excluded_items"][:4])
    assert RI.item_problems(_item()) == []
    assert RI.item_problems(_item(origin="IMPORTED_CSV")) == ["ORIGIN_NOT_MANUAL:IMPORTED_CSV"]
    # ground truth for another video, an unblinded process, or no independence -> refused
    for gt, code in ((_gt([_item()], match_ref="vid_other"), "GROUND_TRUTH_IS_FOR_ANOTHER_VIDEO"),
                     (_gt([_item()], match_ref=ref, labelling="SINGLE_PASS"),
                      "NOT_BLIND_TWO_PASS_ADJUDICATED"),
                     (_gt([_item()], match_ref=ref, independent_of_this_baseline=False),
                      "INDEPENDENCE_FROM_THIS_BASELINE_NOT_DECLARED"),
                     ({"items": []}, "GROUND_TRUTH_SCHEMA_MISMATCH")):
        out = RI.evaluate(events, gt, fps=FPS, rights_check=yes)
        assert code in out["hitter_attribution"]["reasons"], (code, out)
    # the INTERFACE on synthetic data: with an eligible document the metrics run, each kept
    # apart, and stroke stays NOT_EVALUATED under the draft taxonomy. Plumbing only.
    ok = RI.evaluate(events, _gt([_item()], match_ref=ref), fps=FPS, rights_check=yes)
    assert ok["contact_accuracy"]["status"] == RI.EVALUATED
    assert ok["contact_accuracy"]["hit_detection"]["tp"] == 1
    assert ok["hitter_attribution"]["status"] == RI.EVALUATED
    assert ok["hitter_attribution"]["correct"] == 1
    assert ok["stroke_classification"]["reasons"] == ["TAXONOMY_NOT_APPROVED"]
    synthetic_tax = {"status": "APPROVED", "labels": list(RR.DRAFT_LABELS),
                     "note": "SYNTHETIC test fixture, not an owner taxonomy"}
    ok2 = RI.evaluate(events, _gt([_item()], match_ref=ref, taxonomy=synthetic_tax), fps=FPS,
                      rights_check=yes)
    assert ok2["stroke_classification"]["status"] == RI.EVALUATED
    assert ok2["stroke_classification"]["classification"]["n_scored"] == 1
    nohit = RI.evaluate(events, _gt([_item(track_id=None)], match_ref=ref), fps=FPS,
                        rights_check=yes)
    assert nohit["hitter_attribution"]["reasons"] == ["NO_HITTER_GROUND_TRUTH"]
    rows = RI.to_metric_rows(events)
    assert rows[0]["classification_status"] == "classified" and rows[0]["stroke_label"] == "drop"
    assert rows[0]["hitter_attribution_status"] == "candidate"
    # an unknown or uncertain hitter is never counted as attributed
    blind = run(scene(shuttle=lambda f: False))["events"]
    jumpy = run(scene(box_of=lambda tid, f: (600, 450, 680, 640) if tid == 3 and f > C
                      else None))["events"]
    assert jumpy[0]["hitter"]["status"] == RR.H_UNCERTAIN
    for r in RI.to_metric_rows(blind + jumpy):
        assert r["hitter_attribution_status"] == "unknown"
        assert r["classification_status"] == "abstained" and r["stroke_label"] is None


# ==================================================================== 14. nothing read/written
def _protected():
    sys.path.insert(0, os.path.join(ROOT, "tests"))
    import test_four_player_stroke_adapter as T9
    return list(T9.PROTECTED)


def _state():
    from src.contact_events import release_gates as RG
    from src.contact_events import rollout as RO
    files = _protected() + ["config/four_player_stroke_research.json",
                            "config/doubles_stroke_classification.json",
                            "config/stroke_classification.json",
                            "config/doubles_stroke_taxonomy.draft.json"]
    return {"hashes": {p: _sha(os.path.join(ROOT, p)) for p in files},
            "rollout": RO.state()["state"], "release": RG.evaluate()["release_state"]}


def test_14_no_video_or_label_file_is_read_and_nothing_is_written():
    before = _state()
    assert before["rollout"] == "LEGACY_ALL_OFF" and before["release"] == "INTEGRATED_DISABLED"
    root = os.path.normcase(os.path.abspath(ROOT))
    tmp = os.path.normcase(os.path.abspath(tempfile.gettempdir()))
    seen, opened, armed = [], [], [True]
    blocked_dirs = [os.path.normcase(os.path.join(ROOT, d)) for d in (
        "badminton_dataset", "external_datasets", "uploads", "outputs")]

    def hook(event, args):
        if not armed[0]:
            return
        if event == "open" and args and isinstance(args[0], (str, bytes, os.PathLike)):
            path = os.fsdecode(args[0]) if isinstance(args[0], bytes) else os.fspath(args[0])
            full = os.path.normcase(os.path.abspath(path))
            mode, flags = (args[1] if len(args) > 1 else None), (args[2] if len(args) > 2
                                                                  else 0)
            writing = (isinstance(mode, str) and any(c in mode for c in "wax+")) or \
                bool(isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR |
                                                         os.O_APPEND | os.O_CREAT))
            if full.endswith(VIDEO_EXT) or any(full.startswith(b) for b in blocked_dirs):
                opened.append(full)
            if writing and full.startswith(root) and not full.startswith(tmp):
                seen.append((event, full))
        elif event in ("os.rename", "os.remove", "os.rmdir", "os.mkdir", "shutil.rmtree",
                       "shutil.move", "shutil.copyfile") and args:
            full = os.path.normcase(os.path.abspath(os.fspath(args[0])))
            if full.startswith(root) and not full.startswith(tmp):
                seen.append((event, full))
        elif event == "socket.connect":
            seen.append((event, "network"))
    frames = scene(box=MID, height="OVERHEAD", post=(0.0, -20.0), racket=(0.0, -30.0))
    for r in frames:                       # a path in the records is never followed
        r["video_path"] = os.path.join(ROOT, "uploads", "restricted_example.mp4")
    sys.addaudithook(hook)
    try:
        res = run(frames, config={"include_tensor": True})
        RI.FourPlayerStrokeResearch().run(frames, [hit()], DOUBLES)
        RI.FourPlayerStrokeResearch(config=ON).health_check()
        RI.evaluate(res["events"], None, fps=FPS)
    finally:
        armed[0] = False                     # an audit hook cannot be removed; it is disarmed
    assert seen == [], seen[:5]
    assert opened == [], opened[:5]
    assert res["status"] == RI.OK
    assert _state() == before, "a protected file, flag or release state changed"
    # importing the component loads no model framework, video reader or dashboard code
    code = ("import sys; sys.path.insert(0, %r); "
            "import src.stroke_doubles.research_inference as R; "
            "print(sorted(m for m in ('torch', 'streamlit', 'cv2', 'av') if m in sys.modules))"
            % ROOT)
    r = subprocess.run([sys.executable, "-X", "utf8", "-c", code], capture_output=True,
                       text=True, cwd=ROOT, env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    assert r.returncode == 0 and r.stdout.strip() == "[]", (r.stdout, r.stderr[-400:])


# ==================================================================== 15. isolation
def test_15_isolated_from_production():
    uses = re.compile(r"\bresearch_(inference|features|rules)\b|"
                      r"four_player_stroke_research\.json")
    assert uses.search("from src.stroke_doubles import research_inference as RI")
    assert not uses.search('NEW = ["tests/test_four_player_stroke_research.py"]')
    own = {os.path.normpath(p) for p in ("config/four_player_stroke_research.json",
                                         "tests/test_four_player_stroke_research.py",
                                         # the read-only upstream evidence audit reuses the
                                         # racket link and the measured-provenance rule
                                         "scripts/upstream_evidence_audit.py",
                                         "tests/test_upstream_evidence_audit.py",
                                         # asserts this component's flag stays off
                                         "tests/test_court_side_attribution.py",
                                         "tests/test_court_side_validation.py")}
    hits = []
    # the folders are DISCOVERED (tests/repo_layout.py): every top-level code folder, named by
    # none, so a folder added later is scanned too - plus `tests`, which this scan always covered
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import repo_layout as RL
    tops = RL.code_tops()
    RL.check_coverage(tops)
    for top in tops + ["tests"]:
        for dp, dn, fn in os.walk(os.path.join(ROOT, top)):
            dn[:] = [d for d in dn if d not in ("__pycache__", "stroke_doubles")]
            for f in fn:
                rel = os.path.normpath(os.path.relpath(os.path.join(dp, f), ROOT))
                if f.endswith((".py", ".yaml", ".yml", ".json")) and rel not in own and \
                        uses.search(open(os.path.join(dp, f), encoding="utf-8",
                                         errors="ignore").read()):
                    hits.append(rel)
    for f in ("pipeline.py", "run_dashboard.py", "run_coach_dashboard.py"):
        p = os.path.join(ROOT, f)
        if os.path.isfile(p) and uses.search(open(p, encoding="utf-8", errors="ignore").read()):
            hits.append(f)
    assert hits == [], hits
    # inside the package, only the research modules use each other
    pkg = os.path.dirname(os.path.abspath(RI.__file__))
    mine = {"research_inference.py", "research_features.py", "research_rules.py",
            # 2026-10-23: the court-side candidate reuses the track-continuity check
            "research_court_side_attribution.py",
            # 2026-10-23: the frozen validation protocol hashes research_features.py
            "court_side_validation.py"}
    inside = [f for f in os.listdir(pkg) if f.endswith(".py") and f not in mine and
              uses.search(open(os.path.join(pkg, f), encoding="utf-8").read())]
    assert inside == [], inside
    # no network, training, model-saving or process code, and no weights beside them
    banned = re.compile(r"\b(tensorflow|keras|torch|requests|urllib|http\.client|socket|gdown|"
                        r"download|subprocess|\.backward\(|optim\.|\.fit\(|\.train\(\)|"
                        r"state_dict|cv2|import av)")
    for f in sorted(mine):
        m = banned.search(open(os.path.join(pkg, f), encoding="utf-8").read())
        assert m is None, (f, m.group(0))
    assert not [f for f in os.listdir(pkg) if f.endswith((".pt", ".pth", ".h5", ".ckpt",
                                                          ".bin", ".onnx", ".safetensors"))]
    runner = open(os.path.join(ROOT, "scripts", "contact_stroke_tests.py"),
                  encoding="utf-8").read()
    assert '"tests/test_four_player_stroke_research.py"' in runner
    # the rule labels are exactly the shared draft taxonomy's, it is still a draft, and the
    # research config names it as its source (since 2026-10-25 a project file owned by neither
    # the research rules nor the annotation app)
    shared = "config/doubles_stroke_taxonomy.draft.json"
    tax = json.load(open(os.path.join(ROOT, shared), encoding="utf-8"))
    assert json.load(open(os.path.join(ROOT, "config", "four_player_stroke_research.json"),
                          encoding="utf-8"))["taxonomy_source"] == shared
    assert tuple(tax["labels"]) == RR.DRAFT_LABELS == tuple(RR.RULES)
    assert tax["status"] == RR.TAXONOMY_STATUS == "DRAFT_NOT_APPROVED"
    for st in ("unknown", "push", "rush", "block", "net_kill"):
        assert st not in RR.RULES


# ==================================================================== 16. model-ready
def test_16_model_ready_interface_without_a_model():
    e = one(scene(racket=None), config={"include_tensor": True})
    tz = e["features"]["tensor"]
    assert tz["schema"] == RF.TENSOR_SCHEMA and tz["shape"] == [31, len(RF.CHANNELS)]
    assert tz["channels"] == list(RF.CHANNELS) == RF.TEMPORAL_INPUT_SPEC["channels"]
    assert tz["frames"] == list(range(C - 15, C + 16))
    ci = {c: i for i, c in enumerate(RF.CHANNELS)}
    for vals, mask in zip(tz["values"], tz["mask"]):
        for v, m in zip(vals, mask):
            assert (v is None) == (m == 0)                 # masked is None, never zero-filled
        assert mask[ci["racket.dx"]] == 0                  # no racket -> never a value
    row = tz["values"][15]
    assert row[ci["t_rel_s"]] == 0.0 and row[ci["hitter.present"]] == 1.0
    assert tz["mask"][15][ci["shuttle.dx"]] == 1 and tz["mask"][0][ci["shuttle.dx"]] == 0
    import numpy as np
    vals, mask = RF.as_arrays(tz)
    assert vals.shape == mask.shape == (31, len(RF.CHANNELS))
    assert bool(np.all(np.isnan(vals[mask == 0]))) and not np.isnan(vals[mask == 1]).any()
    m = RF.ResearchTemporalModel()
    assert m.weights is None and m.training_status()["state"] == "TRAINING_BLOCKED"
    p = m.predict(tz)
    assert p["status"] == "MODEL_NOT_AVAILABLE" and p["label"] is None and p["scores"] is None
    assert "INPUT_DOES_NOT_MATCH_TEMPORAL_INPUT_SPEC" in m.predict({})["reasons"]
    for name in ("fit", "train", "learn", "save", "load_state"):
        assert not hasattr(m, name), name
    # the tensor is off by default, and a hitter-less contact has no hitter channels
    assert "tensor" not in one()["features"]
    blind = one(scene(shuttle=lambda f: False), config={"include_tensor": True})
    assert all(r[ci["hitter.present"]] is None for r in blind["features"]["tensor"]["values"])


# ==================================================================== 17. the rule table
def _features(height=None, depth=None, speed=None, swing=None, racket_dy=None, feet=None,
              flags=(), window=True):
    """A minimal feature record: a MEASURED signal per given value, MISSING otherwise."""
    def s(v):
        return RF.signal(RF.MEASURED, v) if v is not None else \
            RF.signal(RF.MISSING, reason="NOT_IN_FIXTURE")
    sig = {"pose.striking_wrist_height_bh": s(height), "court.depth_from_net": s(depth),
           "shuttle.post_speed_bh_per_s": s(speed), "pose.wrist_peak_speed_bh_per_s": s(swing),
           "racket.head_offset_at_contact_bh": s(None if racket_dy is None else [0.0,
                                                                                racket_dy]),
           "player.feet_speed_pre_contact_bh_per_s": s(feet),
           "shuttle.direction_change_deg": s(170.0),
           "shuttle.max_turn_near_contact_deg": s(None),
           "contact.racket_shuttle_distance_bh": s(None),
           "contact.wrist_shuttle_reach_ratio": s(0.1),
           "contact.source_status": s("CONTACT_CANDIDATE"), "contact.time_s": s(1.6)}
    return {"frame_index": C, "flags": list(flags), "window": {"available": window},
            "signals": sig, "hitter": {"identity_at_contact": RF.MEASURED}}


def _decide(serve=RR.SERVE_FALSE, cfg=None, **kw):
    f = _features(**kw)
    hitter = RR.predict_hitter({"attribution": "TRACK", "track_id": 3}, f)
    return RR.classify_stroke(f, hitter, RR.predict_contact(f, cfg), serve, cfg)


def test_17_rule_table_and_configurable_thresholds():
    cases = [
        (dict(height=0.3, depth=0.8, speed=20.0), RR.ABSTAIN, {"smash", "clear"}),
        (dict(height=0.3, depth=0.8, speed=10.0), RR.ABSTAIN, {"clear", "drop"}),
        (dict(height=0.3, depth=0.8, speed=3.0), RR.CLASSIFIED, {"drop"}),
        (dict(height=0.3, speed=3.0), RR.CLASSIFIED, {"drop"}),           # no court: allowed
        (dict(height=0.3, depth=0.1, speed=20.0), RR.ABSTAIN, set()),     # net kill: no label
        (dict(height=0.0, speed=20.0), RR.CLASSIFIED, {"drive"}),
        (dict(height=-0.4, depth=0.5, speed=10.0), RR.CLASSIFIED, {"lift"}),
        (dict(height=-0.4, depth=0.9, speed=10.0), RR.ABSTAIN, set()),    # rear underhand
        (dict(height=-0.4, depth=0.1, speed=3.0), RR.CLASSIFIED, {"net_shot"}),
        (dict(height=-0.4, speed=3.0), RR.ABSTAIN, {"net_shot"}),         # no court: undecided
        (dict(height=0.3), RR.ABSTAIN, {"smash", "clear", "drop"}),      # no speed: undecided
        (dict(speed=10.0), RR.ABSTAIN, {"clear", "drop", "drive", "lift"}),   # smash: not FAST
    ]
    for kw, status, labels in cases:
        st = _decide(**kw)
        got = {st["label"]} if st["status"] == RR.CLASSIFIED else \
            set(st.get("candidates") or []) | set(st.get("not_ruled_out") or [])
        assert st["status"] == status and got == labels, (kw, st["status"], got,
                                                          st["abstain_reasons"])
    assert _decide(height=0.3, speed=3.0)["support"]["evaluable"] == 2
    assert _decide(height=0.3, depth=0.1, speed=20.0)["abstain_reasons"][0] == RR.A_NO_RULE
    assert _decide(height=-0.4, speed=3.0)["abstain_reasons"] == [RR.A_INSUFFICIENT]
    assert _decide(height=-0.4, speed=3.0)["missing_for_a_decision"] == ["court.depth_from_net"]
    # serve gating, both directions
    assert _decide(serve=RR.SERVE_TRUE, height=-0.4, depth=0.2, speed=3.0, feet=0.0)["label"] \
        == "serve"
    unk = _decide(serve=RR.SERVE_UNKNOWN, height=0.0, speed=20.0)
    assert unk["status"] == RR.ABSTAIN and unk["candidates"] == ["drive", "serve"]
    assert _decide(serve=RR.SERVE_UNKNOWN, height=0.3, depth=0.8, speed=3.0)["label"] == "drop"
    # support counts SUPPORT conditions; it is a fraction, never a probability
    full = _decide(height=0.3, depth=0.8, speed=3.0, racket_dy=-0.2)
    weak = _decide(height=0.3, depth=0.8, speed=3.0, racket_dy=0.2)
    assert full["support"]["value"] == 1.0 and weak["support"]["value"] == 0.75
    assert weak["label"] == "drop"                         # SUPPORT never excludes
    # thresholds are configurable and change the bands, nothing else
    cfg = {"fast_min_shuttle_speed_bh_per_s": 25.0}
    assert set(_decide(height=0.3, depth=0.8, speed=20.0, cfg=cfg)["candidates"]) == \
        {"clear", "drop"}
    tie = _decide(height=0.3, depth=0.8, speed=10.0, racket_dy=-0.2,
                  cfg={"tie_break_min_support_margin": 0.5})
    assert tie["status"] == RR.ABSTAIN                     # equal support: still a tie
    # gates come before rules, each with its own reason
    assert _decide(flags=["FRAME_INDEX_ERROR_IN_WINDOW"], height=0.3, speed=3.0)[
        "abstain_reasons"] == [RR.A_FRAMES]
    assert _decide(window=False, height=0.3, speed=3.0)["abstain_reasons"] == [RR.A_WINDOW]
    f = _features(height=0.3, speed=3.0)
    unknown = RR.predict_hitter({"attribution": "UNKNOWN", "unknown_reasons": ["X"]}, f)
    st = RR.classify_stroke(f, unknown, RR.predict_contact(f), RR.SERVE_FALSE)
    assert st["abstain_reasons"] == [RR.A_HITTER] and st["rules"] is None
    for kw, _, _ in cases:
        st = _decide(**kw)
        assert set(st["abstain_reasons"]) <= set(RR.ABSTAIN_REASONS) | {
            "POSSIBLY_OUTSIDE_THE_DRAFT_TAXONOMY", "SERVE_CONTEXT_TRUE_BUT_SERVE_RULE_FAILED"}


# ==================================================================== 18. deterministic
def test_18_deterministic_serialisable_and_no_state_between_videos():
    a = scene(box=MID, height="OVERHEAD", post=(0.0, -20.0), racket=(0.0, -30.0))
    b = scene()
    comp = RI.FourPlayerStrokeResearch(config={**ON, "include_tensor": True})
    first = [comp.run(v, [hit()], DOUBLES) for v in (a, b, a)]
    again = [RI.FourPlayerStrokeResearch(config={**ON, "include_tensor": True}).run(
        v, [hit()], DOUBLES) for v in (b, a)]
    assert first[0] == first[2] == again[1] and first[1] == again[0]
    assert json.dumps(first[0], sort_keys=True, allow_nan=False) == \
        json.dumps(again[1], sort_keys=True, allow_nan=False)
    assert first[0]["counts"] == {"CLASSIFIED:drop": 1}
    assert first[1]["counts"] == {"ABSTAIN:AMBIGUOUS": 1}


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
