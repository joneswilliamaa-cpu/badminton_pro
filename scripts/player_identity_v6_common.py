"""
Shared helpers of the V6 benchmarks: labelled keyframe crops of the development, validation and
regression clips (never the final test), with the conditions the brief asks to measure apart.

Each crop row: clip, frame, track_id, person, team, level, scene, h, sharpness, coverage,
facing, post_cut (<= 30 frames after a camera cut), and the crop bytes (upper / body).

PRINTED_NAMES are the names the model-made labels record as printed on the shirt; a person not
listed has no recorded printed text (a read of them can only be checked for naming SOMEONE ELSE).
"""
from __future__ import annotations

import bisect
import importlib.util
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.identity import player_identity_v6_crops as CR            # noqa: E402


def _load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, "scripts",
                                                                     f"{name}.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


B51 = _load("player_identity_v5_1_benchmark")
B5, VB, BENCH = B51.B5, B51.VB, B51.BENCH
LABELLED = ["upload_85833c4c32", "heldout_compilation_560", "heldout_ashith_1000",
            "video5_s0", "upload_acde4ff912", "upload_0e46ae10d1"]
# per clip: labelled person -> the text the labels record as printed on the shirt
PRINTED_NAMES = {
    "heldout_compilation_560": {"NAVEEN": "NAVEEN", "VISHWANATHAN": "VISHWANATHAN",
                                "SHETTY": "SHETTY"},
    "upload_85833c4c32": {"NAVEEN": "NAVEEN", "SHETTY": "SHETTY"},
    "heldout_ashith_1000": {"PONNAPPA": "PONNAPPA"},
    "video5_s0": {"LIN_DAN": "LIND"},
    "upload_0e46ae10d1": {"WHITE_CHEN": "CHENL"},
    "upload_acde4ff912": {},
}
BENCH_CROPS = {"stride_frames": 10, "min_height_px": 80, "max_occlusion": 0.5,
               "min_sharpness": 0.0, "jpeg_quality": 92}


def load_labelled(name, crop_cfg=None, reid=None):
    """(manager, crop rows, clip info). Crops via player_identity_v6_crops; labels from the
    frozen model-made ground truth."""
    meta = B5.CLIPS[name]
    m, info = VB.load_clip(name)
    video = B51.video_of(name)
    rep = CR.collect_identity_crops(m, video, dict(crop_cfg or BENCH_CROPS), reid=reid)
    gt = json.load(open(os.path.join(B5.GT_DIR, meta["gt"]), encoding="utf-8"))
    tab = BENCH.gt_table(gt, m)
    teams = {p: v.get("team") for p, v in gt["persons"].items()}
    cuts = sorted(e["frame"] for e in B5.cut_events(m))
    obs = {(o.frame, tid): o for tid, os_ in m.tracks.items() for o in os_}
    rows = []
    for (f, tid), c in m.identity_crops.items():
        lab = tab.get((f, tid))
        person, team, level, role = lab if lab else (None, None, None, None)
        k = bisect.bisect_right(cuts, f)
        rows.append({"clip": name, "frame": f, "track_id": tid, "person": person,
                     "team": team or (teams.get(person) if person else None), "level": level,
                     "role": role, "scene": k,
                     "post_cut": bool(k and f - cuts[k - 1] <= 30),
                     "h": c["h"], "sharpness": c["sharpness"], "coverage": c["coverage"],
                     "facing": c["facing"], "upper": c["upper"], "body": c["body"],
                     "obs": obs.get((f, tid))})
    return m, rows, {"crops": rep, "cuts": len(cuts), "teams": teams,
                     "printed": PRINTED_NAMES.get(name, {})}
