"""
PHASE 5A section 22 - does a candidate serve source contain a match the project already has?

    .venv313/Scripts/python.exe scripts/check_serve_source_leakage.py

THREE TESTS, CHEAPEST FIRST, EACH ONLY WHERE THE PREVIOUS ONE CANNOT SETTLE IT
    1. player pair     FineBadminton names each rally's two players. A pair that also appears in
                       ShuttleSet / ShuttleSet22 / BFMD / BadmintonDB is a CANDIDATE, not a
                       duplicate: the same two players meet many times.
    2. duration        the hosted video's frame count / fps is read from its mp4 header over
                       HTTP (range requests; the video is not downloaded) and compared with the
                       local copy of the matched broadcast.
    3. frames          where durations agree to within DURATION_TOLERANCE_S, frames at the same
                       timestamps are compared by a 64-bit average hash. Same broadcast only if
                       the median Hamming distance is <= HASH_MATCH_BITS.

    Thresholds are fixed here before any comparison was run.

OUTPUT
    reports/serve_source_leakage.json
"""
from __future__ import annotations

import datetime
import glob
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import cv2                                                               # noqa: E402
import numpy as np                                                       # noqa: E402

FB_ANN = os.path.join(ROOT, "badminton_dataset", "raw", "finebadminton", "annotations")
FB_URL = "https://huggingface.co/datasets/Moujuruo/Finebadminton-20K/resolve/main/videos/%s.mp4"
MANIFEST = os.path.join(ROOT, "data", "manifests", "production_stroke_manifest.jsonl")
BROADCAST = os.path.join(ROOT, "data", "raw", "broadcast")
BFMD_VIDEOS = os.path.join(ROOT, "dataset", "BFMD_data", "videos")
OUT = os.path.join(ROOT, "reports", "serve_source_leakage.json")

DURATION_TOLERANCE_S = 2.0
HASH_SAMPLES = 5
HASH_MATCH_BITS = 10


def tokens(name):
    n = str(name).lower().replace("-", " ")
    return frozenset(t for t in re.split(r"[\s_.,]+", n)
                     if len(t) >= 2 and "?" not in t and t.isascii())


def same_person(a, b):
    # FineBadminton writes non-ASCII letters as '?', so 'Line H?jmark Kj?rsfeldt' keeps only
    # {'line'}. A subset match is accepted and the pair is flagged as a candidate only.
    return bool(a) and bool(b) and (a <= b or b <= a)


def pair_match(p, q):
    a, b = tokens(p[0]), tokens(p[1])
    x, y = tokens(q[0]), tokens(q[1])
    return (same_person(a, x) and same_person(b, y)) or (same_person(a, y) and same_person(b, x))


def fb_players():
    out = {}
    for f in sorted(glob.glob(os.path.join(FB_ANN, "*.json"))):
        names = set()
        with io.open(f, encoding="utf-8") as fh:
            for r in json.load(fh):
                for p in r.get("playerList") or []:
                    names.add(p["name"])
        out[os.path.basename(f)[:4]] = sorted(names)
    return out


def other_matches():
    """(dataset, match) -> (players, local video path or None)."""
    out = {}
    with io.open(MANIFEST, encoding="utf-8") as fh:
        for line in fh:
            r = json.loads(line)
            pm = r.get("players_in_match")
            key = (r["dataset"], r.get("match_id") or r.get("video_id"))
            if pm and len(pm) == 2 and key not in out:
                out[key] = {"players": list(pm), "video_id": r.get("video_id"),
                            "video_sha256": r.get("video_sha256")}
    for (ds, m), d in out.items():
        d["local_video"] = local_video(ds, m, d["video_id"])
    return out


def local_video(dataset, match, video_id):
    if dataset == "BFMD":
        p = os.path.join(BFMD_VIDEOS, "%s.mp4" % match)
        return p if os.path.exists(p) else None
    if dataset in ("ShuttleSet", "BadmintonDB") and video_id:
        p = os.path.join(BROADCAST, dataset, video_id, "source.mp4")
        return p if os.path.exists(p) else None
    return None


def duration(src):
    cap = cv2.VideoCapture(src)
    if not cap.isOpened():
        return None
    fps, n = cap.get(cv2.CAP_PROP_FPS), cap.get(cv2.CAP_PROP_FRAME_COUNT)
    cap.release()
    if not fps or fps <= 0 or not n or n <= 0:
        return None
    return {"fps": round(fps, 3), "frames": int(n), "seconds": round(n / fps, 2)}


def ahash(frame):
    g = cv2.cvtColor(cv2.resize(frame, (8, 8), interpolation=cv2.INTER_AREA),
                     cv2.COLOR_BGR2GRAY).astype(np.float32)
    return (g > g.mean()).flatten()


def frame_at(src, seconds):
    cap = cv2.VideoCapture(src)
    cap.set(cv2.CAP_PROP_POS_MSEC, seconds * 1000.0)
    ok, fr = cap.read()
    cap.release()
    return fr if ok else None


def frames_agree(a, b, length_s):
    dists = []
    for k in range(1, HASH_SAMPLES + 1):
        t = length_s * k / (HASH_SAMPLES + 1)
        fa, fb = frame_at(a, t), frame_at(b, t)
        if fa is None or fb is None:
            continue
        dists.append(int((ahash(fa) != ahash(fb)).sum()))
    if not dists:
        return None, dists
    return float(np.median(dists)) <= HASH_MATCH_BITS, dists


ZEN_VIDEOS = os.path.join(ROOT, "badminton_dataset", "raw", "fine_badminton_zenodo", "extract",
                          "videos")
RIGHTS_REGISTRY = os.path.join(ROOT, "config", "stroke_video_rights_registry.json")


def corpus_videos():
    """Every full video the project holds, by path: broadcast downloads, BFMD, operator files."""
    paths = sorted(glob.glob(os.path.join(BROADCAST, "*", "yt_*", "source.mp4")))
    paths += sorted(glob.glob(os.path.join(ROOT, "dataset", "BFMD_data", "videos*", "*.mp4")))
    try:
        with io.open(RIGHTS_REGISTRY, encoding="utf-8") as fh:
            for v in json.load(fh).get("videos", []):
                ap = (v.get("file") or {}).get("absolute_path")
                if ap and os.path.exists(ap):
                    paths.append(ap)
    except (OSError, ValueError):
        pass
    return paths


def zenodo_vs_corpus():
    """
    Fine-Badminton (Zenodo) names its videos by free-text title, not structured players, so the
    check is name-free: every Zenodo video's duration against every held video, then frames
    where the durations agree. Same thresholds as above.
    """
    zen = sorted(glob.glob(os.path.join(ZEN_VIDEOS, "*.mp4")))
    if not zen:
        return {"status": "NOT_EXTRACTED"}
    corpus = [(p, duration(p)) for p in corpus_videos()]
    rows = []
    for z in zen:
        zd = duration(z)
        hits = [(p, d) for p, d in corpus
                if d and zd and abs(d["seconds"] - zd["seconds"]) <= DURATION_TOLERANCE_S]
        row = {"zenodo_video": os.path.basename(z), "duration": zd,
               "corpus_videos_compared": len(corpus), "duration_matches": []}
        for p, d in hits:
            same, dists = frames_agree(z, p, min(zd["seconds"], d["seconds"]))
            row["duration_matches"].append({"video": os.path.basename(os.path.dirname(p))
                                            if p.endswith("source.mp4") else os.path.basename(p),
                                            "duration": d, "frame_hash_distances": dists,
                                            "same_by_hash": same})
        row["verdict"] = ("SAME_BROADCAST" if any(m["same_by_hash"] and
                                                  m["duration"]["frames"] == zd["frames"]
                                                  for m in row["duration_matches"])
                          else "NO_DURATION_MATCH" if not hits else "DURATION_MATCH_ONLY")
        rows.append(row)
        print("  zenodo %-60s %s" % (os.path.basename(z)[:60], row["verdict"]), flush=True)
    return {"status": "CHECKED", "rows": rows,
            "corpus_videos": len(corpus)}


def main():
    fb = fb_players()
    others = other_matches()
    rows = []
    for vid, names in fb.items():
        if len(names) != 2:
            rows.append({"finebadminton_video": vid, "players": names,
                         "verdict": "NOT_CHECKED_PLAYER_COUNT_%d" % len(names)})
            continue
        cands = [(k, d) for k, d in others.items() if pair_match(names, d["players"])]
        if not cands:
            continue
        fdur = duration(FB_URL % vid)
        for (ds, m), d in cands:
            row = {"finebadminton_video": vid, "players": names, "dataset": ds, "match": m,
                   "other_players": d["players"], "finebadminton_duration": fdur}
            if not d["local_video"]:
                row["verdict"] = "UNRESOLVED_NO_LOCAL_VIDEO"
                rows.append(row)
                continue
            odur = duration(d["local_video"])
            row["other_duration"] = odur
            row["other_video"] = os.path.relpath(d["local_video"], ROOT).replace("\\", "/")
            if not fdur or not odur:
                row["verdict"] = "UNRESOLVED_DURATION_UNREADABLE"
            elif abs(fdur["seconds"] - odur["seconds"]) > DURATION_TOLERANCE_S:
                row["verdict"] = "DIFFERENT_VIDEO_SAME_PLAYERS"
                row["duration_delta_s"] = round(fdur["seconds"] - odur["seconds"], 2)
            else:
                row["duration_delta_s"] = round(fdur["seconds"] - odur["seconds"], 2)
                row["frame_count_equal"] = (fdur["frames"] == odur["frames"]
                                            and fdur["fps"] == odur["fps"])
                same, dists = frames_agree(FB_URL % vid, d["local_video"],
                                           min(fdur["seconds"], odur["seconds"]))
                row["frame_hash_distances"] = dists
                row["verdict"] = ("SAME_BROADCAST" if same else
                                  "DIFFERENT_VIDEO_SAME_DURATION" if same is False else
                                  "UNRESOLVED_FRAMES_UNREADABLE")
            rows.append(row)
            print("  %s %-12s %-60s %s" % (vid, ds, m[:60], row["verdict"]), flush=True)

    # NEGATIVE CONTROL. A frame test that never says "different" proves nothing. Each video
    # called SAME_BROADCAST is compared, at the same timestamps, with a DIFFERENT local
    # ShuttleSet broadcast. The control must fail the hash test for the verdicts to mean
    # anything; its outcome is recorded, never used to adjust HASH_MATCH_BITS.
    controls = []
    locals_ = sorted({(k[1], d["local_video"]) for k, d in others.items()
                      if k[0] == "ShuttleSet" and d["local_video"]})
    for row in [r for r in rows if r["verdict"] == "SAME_BROADCAST"]:
        decoy = next(((m, v) for m, v in locals_ if m != row["match"]), None)
        if decoy is None:
            continue
        dur = min(row["finebadminton_duration"]["seconds"],
                  (duration(decoy[1]) or {}).get("seconds", 0.0))
        same, dists = frames_agree(FB_URL % row["finebadminton_video"], decoy[1], dur)
        controls.append({"finebadminton_video": row["finebadminton_video"],
                         "decoy_match": decoy[0], "frame_hash_distances": dists,
                         "control_passed_as_same": same})
        print("  control %s vs %-50s distances %s same=%s"
              % (row["finebadminton_video"], decoy[0][:50], dists, same), flush=True)

    zen = zenodo_vs_corpus()

    doc = {
        "generated_by": "scripts/check_serve_source_leakage.py",
        "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "thresholds": {"duration_tolerance_s": DURATION_TOLERANCE_S,
                       "hash_samples": HASH_SAMPLES, "hash_match_bits": HASH_MATCH_BITS},
        "finebadminton_videos": len(fb),
        "compared_against": sorted({k[0] for k in others}),
        "rows": rows,
        "negative_controls": controls,
        "fine_badminton_zenodo": zen,
        # The pre-registered hash rule alone is NOT sufficient: a decoy can pass it. Recorded
        # as measured, and the threshold is not moved after the fact. SAME_BROADCAST also
        # requires the duration test, and every SAME row is checked for an identical frame
        # count; the separation actually observed is stated beside it.
        "hash_rule_alone_rejects_every_decoy": bool(controls) and not any(
            c["control_passed_as_same"] for c in controls),
        "separation": {
            "same_broadcast_max_distance": max(
                (x for r in rows if r["verdict"] == "SAME_BROADCAST"
                 for x in r.get("frame_hash_distances") or []), default=None),
            "decoy_min_median_distance": min(
                (float(np.median(c["frame_hash_distances"])) for c in controls
                 if c["frame_hash_distances"]), default=None),
            "same_broadcast_all_frame_counts_equal": all(
                r.get("frame_count_equal") for r in rows if r["verdict"] == "SAME_BROADCAST"),
        },
    }
    with io.open(OUT, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1)
    import collections
    print(collections.Counter(r["verdict"] for r in rows))


if __name__ == "__main__":
    main()
