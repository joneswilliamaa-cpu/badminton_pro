"""
DEVELOPMENT-ONLY calibration of the persistent player identity layer.

Uses ONLY the development videos of the frozen identity corpus (video1 KFF broadcast doubles,
video2 Kerala fixed-camera doubles) - the same development/test split the shipped
`StableIdentityManager` was selected on. video4, video5 and the dashboard reproduction video
are never read here, so they stay a held-out test.

    python scripts/player_identity_calibrate.py embed      # cache dev appearance embeddings
    python scripts/player_identity_calibrate.py null       # appearance split threshold
    python scripts/player_identity_calibrate.py search     # association grid, configs A-D

PRE-DECLARED SELECTION RULE (written before the search ran)
    For each signal configuration, among grid points with ZERO false merges on the dev
    DIFFERENT_PLAYER episodes, pick the highest dev SAME_PLAYER recall; ties -> the higher
    minimum confidence, then the larger margin (the more conservative point). UNCERTAIN
    episodes are excluded from scoring. A false merge is worse than a false split.
"""
from __future__ import annotations

import copy
import itertools
import json
import os
import sys
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.identity import player_identity as PI                    # noqa: E402
from src.identity import player_identity_io as IO                 # noqa: E402

OUT = os.path.join(ROOT, "outputs", "player_identity_benchmark")
CACHE = os.path.join(OUT, "cache")
DEV_TAGS = ("video1_s180", "video1_s420", "video1_s600",
            "video2_s300", "video2_s540", "video2_s700")
GT = os.path.join(ROOT, "outputs", "identity_ground_truth", "labels",
                  "ground_truth_identity_continuity.json")

# The four signal configurations of the ablation (brief section 36).
ABLATIONS = {
    "A_motion": {"appearance": False, "pose": False,
                 "stitching": {"motion_space": "image"},
                 "association": {"court_weight": 0.0, "history_weight": 0.0,
                                 "motion_weight": 1.0, "pose_weight": 0.0,
                                 "appearance_weight": 0.0}},
    "B_motion_court": {"appearance": False, "pose": False},
    "C_motion_court_pose": {"appearance": False, "pose": True},
    "D_motion_court_pose_appearance": {"appearance": True, "pose": True},
}


def deep(a, b):
    out = copy.deepcopy(a)
    for k, v in b.items():
        out[k] = deep(out.get(k, {}), v) if isinstance(v, dict) else v
    return out


def cache_path(tag):
    return os.path.join(CACHE, f"{tag}_appearance.npz")


def load_manager(tag, with_appearance=True):
    m, meta = IO.manager_from_segment(tag, {"appearance": True})
    if os.path.exists(cache_path(tag)):
        z = np.load(cache_path(tag))
        if with_appearance:
            embs = {(int(f), int(t)): e for f, t, e in zip(z["frames"], z["tracks"], z["embs"])}
            m.attach_appearance(embs)
        # pixel scene cuts are video evidence, held constant across every configuration
        m.add_scene_cuts([int(x) for x in z["scene_cuts"]])
    return m, meta


def cmd_embed(tags=DEV_TAGS):
    os.makedirs(CACHE, exist_ok=True)
    for tag in tags:
        if os.path.exists(cache_path(tag)):
            print(tag, "cached")
            continue
        m, meta = IO.manager_from_segment(tag, {"appearance": True})
        t0 = time.time()
        info = IO.add_appearance(m, meta.get("video"))
        keys, embs = [], []
        for tid, obs in m.tracks.items():
            for o in obs:
                if o.app is not None:
                    keys.append((o.frame, tid))
                    embs.append(o.app)
        np.savez_compressed(cache_path(tag), frames=np.array([k[0] for k in keys]),
                            tracks=np.array([k[1] for k in keys]),
                            embs=np.array(embs, np.float32),
                            scene_cuts=np.array(info.get("scene_cuts") or [], np.int64))
        print(tag, len(embs), "embeddings", "cuts", info.get("scene_cuts"),
              "%.1fs" % (time.time() - t0),
              {k: info.get(k) for k in ("frames_decoded", "crops_requested", "crops_embedded",
                                         "decode_seconds", "embed_seconds")})


def episodes(tags):
    gt = json.load(open(GT, encoding="utf-8"))["episodes"]
    vids = {t.split("_")[0] for t in tags}
    return [e for e in gt if e["video_id"] in vids]


def predict_episode(doc, ep):
    """SAME iff the old track's last segment and the new track's first segment share a
    non-null player id."""
    tm = doc["track_map"]
    old = [m for m in tm if m["track_id"] == ep["old_track_id"]
           and m["start_frame"] <= ep["old_track_end_frame"]]
    new = [m for m in tm if m["track_id"] == ep["new_track_id"]
           and m["end_frame"] >= ep["new_track_start_frame"]]
    if not old or not new:
        return "DIFFERENT_PLAYER", None, None
    o = max(old, key=lambda m: m["start_frame"])
    n = min(new, key=lambda m: m["start_frame"])
    same = o["player_id"] is not None and o["player_id"] == n["player_id"]
    return ("SAME_PLAYER" if same else "DIFFERENT_PLAYER"), o, n


def episode_scores(docs, eps):
    tp = fp = fn = tn = 0
    rows = []
    for ep in eps:
        doc = docs.get(ep["segment_id"])
        if doc is None or ep["final_label"] == "UNCERTAIN":
            continue
        pred, o, n = predict_episode(doc, ep)
        gt = ep["final_label"]
        tp += pred == gt == "SAME_PLAYER"
        fp += pred == "SAME_PLAYER" and gt == "DIFFERENT_PLAYER"
        fn += pred == "DIFFERENT_PLAYER" and gt == "SAME_PLAYER"
        tn += pred == gt == "DIFFERENT_PLAYER"
        rows.append({"episode": ep["episode_id"], "gt": gt, "pred": pred,
                     "old": o and o["segment_id"], "new": n and n["segment_id"],
                     "new_reason": n and n["association_reason"]})
    return {"tp": tp, "fp": fp, "fn": fn, "tn": tn,
            "same_recall": tp / (tp + fn) if tp + fn else None,
            "same_precision": tp / (tp + fp) if tp + fp else None,
            "false_merges": fp}, rows


def cmd_null():
    """Within-track adjacent-window appearance similarity (the no-change null) vs the
    similarity across DIFFERENT_PLAYER episodes. Dev only."""
    null, diff, same = [], [], []
    eps = episodes(DEV_TAGS)
    for tag in DEV_TAGS:
        m, meta = load_manager(tag)
        fps = m.fps
        stride = max(1, int(round(0.2 * fps)))
        win = max(2, int(round(1.2 * fps / stride)))
        for tid, obs in m.tracks.items():
            es = [o.app for o in obs if o.app is not None]
            for k in range(win, len(es) - win + 1, max(1, win // 2)):
                a = PI._mean_unit(es[k - win:k])
                b = PI._mean_unit(es[k:k + win])
                null.append(PI._cos01(a, b))
        by = {tid: obs for tid, obs in m.tracks.items()}
        for ep in eps:
            if ep["segment_id"] != tag or ep["final_label"] == "UNCERTAIN":
                continue
            a = [o.app for o in by.get(ep["old_track_id"], []) if o.app is not None][-win:]
            b = [o.app for o in by.get(ep["new_track_id"], []) if o.app is not None][:win]
            if a and b:
                s = PI._cos01(PI._mean_unit(a), PI._mean_unit(b))
                (same if ep["final_label"] == "SAME_PLAYER" else diff).append(s)
    null, diff, same = (np.array([x for x in v if x is not None]) for v in (null, diff, same))
    q = {f"p{p}": round(float(np.percentile(null, p)), 4) for p in (0.1, 0.5, 1, 5, 50)}
    res = {"null_windows": len(null), "null_quantiles": q,
           "different_episode_similarity": sorted(round(float(x), 4) for x in diff),
           "same_episode_similarity": sorted(round(float(x), 4) for x in same)}
    os.makedirs(OUT, exist_ok=True)
    json.dump(res, open(os.path.join(OUT, "dev_appearance_null.json"), "w"), indent=1)
    print(json.dumps(res, indent=1))


def cmd_search():
    eps = episodes(DEV_TAGS)
    managers = {tag: load_manager(tag)[0] for tag in DEV_TAGS}
    null = json.load(open(os.path.join(OUT, "dev_appearance_null.json")))
    grid = {
        "min_identity_confidence": [0.45, 0.55, 0.65, 0.75],
        "ambiguity_margin": [0.05, 0.10, 0.20],
        "max_gap_seconds": [5.0, 10.0],
        "history_weight": [0.0, 0.5],
        "appearance_weight": [1.0, 2.0],
    }
    results = {}
    t0 = time.time()
    for name, ab in ABLATIONS.items():
        rows = []
        for mic, mar, gap, hw, aw in itertools.product(*grid.values()):
            if not ab["appearance"] and aw != 1.0:
                continue
            if name == "A_motion" and hw != 0.0:
                continue
            cfg = deep(ab, {"decision": {"min_identity_confidence": mic, "ambiguity_margin": mar},
                            "stitching": {"max_gap_seconds": gap},
                            "association": ({"history_weight": hw, "appearance_weight": aw}
                                            if name != "A_motion" else {})})
            docs = {}
            for tag, m in managers.items():
                docs[tag] = m.fork(cfg).finalize()
            sc, _ = episode_scores(docs, eps)
            parts = sum(d["stats"]["participants"] for d in docs.values())
            rows.append({"params": {"min_identity_confidence": mic, "ambiguity_margin": mar,
                                    "max_gap_seconds": gap, "history_weight": hw,
                                    "appearance_weight": aw},
                         **sc, "participants_total": parts})
        safe = [r for r in rows if r["false_merges"] == 0]
        safe.sort(key=lambda r: (-(r["same_recall"] or 0), -r["params"]["min_identity_confidence"],
                                 -r["params"]["ambiguity_margin"], r["participants_total"]))
        results[name] = {"grid_points": len(rows), "zero_false_merge_points": len(safe),
                         "selected": safe[0] if safe else None,
                         "best_any": max(rows, key=lambda r: (r["same_recall"] or 0,
                                                              -r["false_merges"]))}
        sel = results[name]["selected"]
        print(name, "points", len(rows), "safe", len(safe), "selected",
              sel and (sel["params"], sel["tp"], sel["fn"], sel["fp"], sel["participants_total"]),
              "%.0fs" % (time.time() - t0))
    results["selection_rule"] = __doc__.split("PRE-DECLARED SELECTION RULE")[1].strip()
    results["dev_episodes"] = {"total": len(eps),
                               "scored": sum(e["final_label"] != "UNCERTAIN" for e in eps)}
    json.dump(results, open(os.path.join(OUT, "dev_selection.json"), "w"), indent=1)


if __name__ == "__main__":
    {"embed": cmd_embed, "null": cmd_null, "search": cmd_search}[sys.argv[1]]()
