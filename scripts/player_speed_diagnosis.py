"""
ROOT-CAUSE DIAGNOSIS of impossible player speeds (hardening Phase 11). Read-only.

    python scripts/player_speed_diagnosis.py                      # the default clip set
    python scripts/player_speed_diagnosis.py upload_85833c4c32

Re-derives every court-speed sample exactly the way PlayerPerformanceAnalytics does
(src/components/player_performance.py::_observe_court: consecutive REAL observations of one
track, court.valid, record court_position, same shot id, gap <= max_displacement_gap_frames)
and classifies each sample faster than the human sprint record by the FIRST cause that
explains it, in this order (each test is a measurement, not a guess):

    TIMESTAMP_FPS      dt <= 0, or dt disagrees with frame_gap / fps by more than half a frame
    TRACKER_JUMP       the image foot point moved > 0.9 box heights in <= 2 frames (the box
                       landed on another person - identity switch / hijack)
    HOMOGRAPHY_JUMP    projecting the SAME image point through the two frames' homographies
                       differs by more than the observed displacement's half: the court fit
                       moved, the player did not
    INVALID_COURT      either position lies > 2 m outside the court: the projection placed a
                       person where no player stands (non-floor foot point, wrong fit)
    PROJECTION_SCALE   the local projection scale (metres per pixel at the foot point) is > 4x
                       the clip median: a few pixels near the horizon become metres
    JITTER             image movement < 0.10 box heights: detector/pose foot-point noise at a
                       1-frame time base
    UNEXPLAINED        none of the above
Camera cuts the shot detector missed are covered by the identity layer's pixel cut detection:
`--video` adds PIXEL_CUT before TRACKER_JUMP (decodes the video once).
"""
from __future__ import annotations

import collections
import json
import math
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.identity import player_identity as PI                    # noqa: E402
from src.identity import player_identity_io as IO                 # noqa: E402

HUMAN = 12.42
OUT = os.path.join(ROOT, "outputs", "player_identity_benchmark", "speed_diagnosis.json")
DEFAULT = ["upload_85833c4c32", "upload_acde4ff912", "upload_0e46ae10d1",
           "perception:heldout_compilation_560", "perception:heldout_ashith_1000"]


def source(name):
    if name.startswith("perception:"):
        n = name.split(":", 1)[1]
        base = os.path.join(ROOT, "outputs", "player_identity_benchmark", "perception", n)
        meta = json.load(open(base + ".meta.json", encoding="utf-8"))
        v = meta["video"] if os.path.isabs(meta["video"]) else os.path.join(ROOT, meta["video"])
        return base + ".jsonl", v
    a = json.load(open(os.path.join(ROOT, "outputs", "analysis", f"{name}.json"),
                       encoding="utf-8"))
    return a["jsonl"], a["video"]


def local_scale(H, pt):
    """Metres of court per image pixel at `pt` (mean of the x/y finite differences)."""
    p0 = PI.project(H, pt)
    px = PI.project(H, (pt[0] + 1.0, pt[1]))
    py = PI.project(H, (pt[0], pt[1] + 1.0))
    if p0 is None or px is None or py is None:
        return None
    return (math.dist(p0, px) + math.dist(p0, py)) / 2.0


def diagnose(name, with_video=False, max_gap=None):
    jsonl, video = source(name)
    from src.components.player_performance import AnalyticsPolicy
    gap_max = max_gap or max(1, int(AnalyticsPolicy().max_displacement_gap_frames))
    fps = IO.cap_fps(video)
    prev = {}
    samples = []
    scales = []
    for rec in IO.iter_jsonl(jsonl):
        f = rec["frame_index"]
        ts = rec.get("timestamp_seconds")
        court = rec.get("court") or {}
        valid = bool(court.get("valid"))
        H = court.get("homography_image_to_court") if valid else None
        shot = (rec.get("shot") or {}).get("shot_id")
        for p in rec.get("players") or []:
            tid = p.get("local_track_id")
            real = p.get("provenance") in ("detected", "recovered")
            cp = p.get("court_position")
            pt = p.get("foot_image_xy")
            bb = p.get("bbox")
            if not (real and valid and isinstance(cp, dict) and cp.get("x") is not None
                    and cp.get("y") is not None and pt and bb):
                continue
            cur = {"f": f, "t": ts, "c": (float(cp["x"]), float(cp["y"])), "pt": tuple(pt),
                   "h": max(1.0, bb[3] - bb[1]), "H": H, "shot": shot}
            if H is not None:
                s = local_scale(H, pt)
                if s is not None:
                    scales.append(s)
                    cur["scale"] = s
            pv = prev.get(tid)
            prev[tid] = cur
            if pv is None or (shot is not None and pv["shot"] is not None
                              and shot != pv["shot"]):
                continue
            g = f - pv["f"]
            if g <= 0 or g > gap_max:
                continue
            dt = (ts - pv["t"]) if (ts is not None and pv["t"] is not None) else None
            d = math.dist(cur["c"], pv["c"])
            v = d / dt if dt and dt > 0 else float("inf")
            samples.append({"track": tid, "frame": f, "gap": g, "dt": dt, "d": d, "v": v,
                            "prev": pv, "cur": cur})
    med_scale = float(np.median(scales)) if scales else None
    cuts = set()
    if with_video:
        _e, info = IO.embed_video(video, {}, None, frame_range=(0, 10 ** 9), detect_cuts=True)
        cuts = set(info.get("scene_cuts") or [])
    out = collections.Counter()
    worst = []
    for s in samples:
        if s["v"] <= HUMAN:
            continue
        pv, cur = s["prev"], s["cur"]
        jump = math.dist(pv["pt"], cur["pt"]) / ((pv["h"] + cur["h"]) / 2.0)
        cause = "UNEXPLAINED"
        if s["dt"] is None or s["dt"] <= 0 or abs(s["dt"] - s["gap"] / fps) > 0.5 / fps:
            cause = "TIMESTAMP_FPS"
        elif cuts and any(pv["f"] < c <= cur["f"] for c in cuts):
            cause = "PIXEL_CUT"
        elif jump > 0.9 and s["gap"] <= 2:
            cause = "TRACKER_JUMP"
        else:
            hj = None
            if pv["H"] is not None and cur["H"] is not None:
                a = PI.project(pv["H"], cur["pt"])
                b = PI.project(cur["H"], cur["pt"])
                if a is not None and b is not None:
                    hj = math.dist(a, b)
            off = any(not (-2.0 <= c[0] <= PI.COURT_W + 2.0 and -2.0 <= c[1] <= PI.COURT_L + 2.0)
                      for c in (pv["c"], cur["c"]))
            sc = max(pv.get("scale") or 0.0, cur.get("scale") or 0.0)
            if hj is not None and hj > 0.5 * s["d"]:
                cause = "HOMOGRAPHY_JUMP"
            elif off:
                cause = "INVALID_COURT"
            elif med_scale and sc > 4.0 * med_scale:
                cause = "PROJECTION_SCALE"
            elif jump < 0.10:
                cause = "JITTER"
        out[cause] += 1
        worst.append((s["v"], cause, s["track"], s["frame"], round(s["d"], 3),
                      round(jump, 3)))
    worst.sort(reverse=True)
    vs = [s["v"] for s in samples if math.isfinite(s["v"])]
    return {"clip": name, "fps": fps, "max_displacement_gap_frames": gap_max,
            "court_speed_samples": len(samples),
            "above_human_sprint_record": int(sum(1 for v in vs if v > HUMAN)),
            "fraction_above": round(sum(1 for v in vs if v > HUMAN) / len(vs), 4) if vs else None,
            "max_speed_mps": round(max(vs), 1) if vs else None,
            "median_speed_mps": round(float(np.median(vs)), 3) if vs else None,
            "causes": dict(out), "median_metres_per_pixel": med_scale,
            "worst_20": [{"speed_mps": round(v, 1), "cause": c, "track": t, "frame": f,
                          "displacement_m": d, "image_jump_box_heights": j}
                         for v, c, t, f, d, j in worst[:20]]}


def main():
    names = sys.argv[1:] or DEFAULT
    with_video = "--video" in names
    names = [n for n in names if n != "--video"]
    res = {n: diagnose(n, with_video) for n in names}
    for n, r in res.items():
        print(n, r["court_speed_samples"], "samples;", r["above_human_sprint_record"],
              "above 12.42 m/s; max", r["max_speed_mps"], "; causes", r["causes"])
    json.dump(res, open(OUT, "w"), indent=1)
    print("written", OUT)


if __name__ == "__main__":
    main()
