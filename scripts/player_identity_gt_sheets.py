"""
Contact sheets for labelling identity ground truth - built from TRACKER data only.

The sheets show each raw track's crops in time order (one every `--step` seconds, frame
number stamped on each) and nothing from the persistent identity layer: no player id, no
score, no tracklet split. That is what keeps the labels blind to the system they measure.
A crop whose box is more than half covered by another box gets a red frame, so the labeller
can see where a drift or a switch would be possible.

    python scripts/player_identity_gt_sheets.py --analysis upload_85833c4c32
    python scripts/player_identity_gt_sheets.py --segment video4_s40
    python scripts/player_identity_gt_sheets.py --perception heldout_ashith_1000 --encounters

`--perception NAME` reads outputs/player_identity_benchmark/perception/NAME.jsonl (+ .meta.json
for the video). `--encounters` also writes one sheet per ENCOUNTER: every interval in which two
real boxes overlap (coverage > 0.25 either way), with each track's crops 30 and 8 frames before
and after it at a size where shoes, shorts and knee supports are readable. A swap of same-kit
teammates happens at an encounter, and the v1 labels missed some exactly there (dev review
v1.1), so every encounter is looked at. The encounters come from the tracker boxes alone, not
from the identity layer.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from collections import defaultdict

import cv2
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.identity import player_identity as PI                    # noqa: E402
from src.identity import player_identity_io as IO                 # noqa: E402

OUT = os.path.join(ROOT, "outputs", "player_identity_benchmark", "gt_sheets")


def tracks_of(args):
    if args.perception:
        base = os.path.join(ROOT, "outputs", "player_identity_benchmark", "perception",
                            args.perception)
        meta = json.load(open(base + ".meta.json", encoding="utf-8"))
        video = meta["video"] if os.path.isabs(meta["video"]) else os.path.join(ROOT, meta["video"])
        m = PI.PlayerIdentityManager({"appearance": False}, video_id=args.perception,
                                     fps=IO.cap_fps(video))
        for rec in IO.iter_jsonl(base + ".jsonl"):
            m.update(rec)
        return args.perception, video, m
    if args.analysis:
        a = json.load(open(os.path.join(ROOT, "outputs", "analysis", f"{args.analysis}.json"),
                           encoding="utf-8"))
        m = PI.PlayerIdentityManager({"appearance": False}, video_id=args.analysis, fps=30.0)
        for rec in IO.iter_jsonl(a["jsonl"]):
            m.update(rec)
        return args.analysis, a["video"], m
    m, meta = IO.manager_from_segment(args.segment, {"appearance": False})
    return args.segment, meta["video"], m


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--analysis")
    ap.add_argument("--segment")
    ap.add_argument("--perception")
    ap.add_argument("--encounters", action="store_true")
    ap.add_argument("--tile", type=int, default=64, help="tile width (height = 2x)")
    ap.add_argument("--step", type=float, default=0.5)
    ap.add_argument("--per-row", type=int, default=20)
    a = ap.parse_args()
    name, video, m = tracks_of(a)
    out_dir = os.path.join(OUT, name)
    os.makedirs(out_dir, exist_ok=True)
    stride = max(1, int(round(a.step * m.fps)))
    by_frame = defaultdict(list)
    for tid, obs in m.tracks.items():
        for o in obs:
            by_frame[o.frame].append((tid, o))
    want = defaultdict(list)                       # frame -> [(tid, obs)]
    for tid, obs in m.tracks.items():
        last = None
        for o in obs:
            if last is None or o.frame - last >= stride or o is obs[-1]:
                want[o.frame].append((tid, o))
                last = o.frame
    crops = defaultdict(list)                      # tid -> [(frame, img, occluded, real)]
    cap = cv2.VideoCapture(video)
    frames = sorted(want)
    cap.set(cv2.CAP_PROP_POS_FRAMES, frames[0])
    idx, wanted = frames[0], set(frames)
    while idx <= frames[-1]:
        ok, img = cap.read()
        if not ok:
            break
        if idx in wanted:
            for tid, o in want[idx]:
                x1, y1, x2, y2 = [int(v) for v in o.bbox]
                h, w = img.shape[:2]
                c = img[max(0, y1):min(h, y2), max(0, x1):min(w, x2)]
                if c.size == 0:
                    continue
                occ = max([PI._coverage(o.bbox, o2.bbox) for t2, o2 in by_frame[idx]
                           if t2 != tid] or [0.0]) > 0.5
                crops[tid].append((idx, c, occ, o.real))
        idx += 1
    index = []
    for tid, items in sorted(crops.items()):
        tiles = []
        for f, c, occ, real in items:
            tw = a.tile
            t = cv2.resize(c, (tw, 2 * tw))
            if occ:
                cv2.rectangle(t, (0, 0), (tw - 1, 2 * tw - 1), (0, 0, 255), 3)
            if not real:
                cv2.rectangle(t, (0, 0), (tw - 1, 2 * tw - 1), (255, 255, 0), 1)
            cv2.putText(t, str(f), (1, 2 * tw - 3), cv2.FONT_HERSHEY_SIMPLEX, 0.33,
                        (0, 255, 255), 1)
            tiles.append(t)
        rows = []
        for i in range(0, len(tiles), a.per_row):
            r = tiles[i:i + a.per_row]
            r += [np.zeros_like(tiles[0])] * (a.per_row - len(r))
            rows.append(np.hstack(r))
        sheet = np.vstack(rows)
        head = np.zeros((22, sheet.shape[1], 3), np.uint8)
        obs = m.tracks[tid]
        cv2.putText(head, "T%d  frames %d-%d  (%.1fs)" % (tid, obs[0].frame, obs[-1].frame,
                                                          (obs[-1].frame - obs[0].frame) / m.fps),
                    (4, 16), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)
        path = os.path.join(out_dir, "T%03d.jpg" % tid)
        cv2.imwrite(path, np.vstack([head, sheet]))
        index.append({"track_id": tid, "first_frame": obs[0].frame, "last_frame": obs[-1].frame,
                      "crops": len(tiles), "sheet": os.path.relpath(path, ROOT)})
    json.dump(index, open(os.path.join(out_dir, "index.json"), "w"), indent=1)
    print(name, len(index), "tracks ->", out_dir)
    if a.encounters:
        encounter_sheets(m, video, out_dir, by_frame)


def encounters(m, by_frame, cover=0.25, join=8):
    """(ta, tb, f0, f1) for every interval where two REAL boxes overlap - tracker data only."""
    hits = defaultdict(list)
    for f, items in by_frame.items():
        real = [(t, o) for t, o in items if o.real]
        for i in range(len(real)):
            for j in range(i + 1, len(real)):
                (ta, oa), (tb, ob) = real[i], real[j]
                if max(PI._coverage(oa.bbox, ob.bbox), PI._coverage(ob.bbox, oa.bbox)) > cover:
                    hits[(min(ta, tb), max(ta, tb))].append(f)
    out = []
    for (ta, tb), fs in hits.items():
        fs.sort()
        run = [fs[0]]
        for f in fs[1:]:
            if f - run[-1] <= join:
                run.append(f)
            else:
                out.append((ta, tb, run[0], run[-1]))
                run = [f]
        out.append((ta, tb, run[0], run[-1]))
    return sorted(out, key=lambda e: e[2])


def boundary_events(m, by_frame, video):
    """Every frame where a track's person CAN change: encounters (two tracks), scene cuts the
    track crosses and image jumps > 0.9 box heights in <= 2 frames (one track each). Labels
    are then read per interval between consecutive events of a track."""
    ev = [("ENC", ta, tb, f0, f1) for ta, tb, f0, f1 in encounters(m, by_frame)]
    _e, info = IO.embed_video(video, {}, None, frame_range=(min(m.frame_info),
                                                            max(m.frame_info)),
                              detect_cuts=True)
    cuts = sorted(set(m.boundaries) | set(info.get("scene_cuts") or []))
    for c in cuts:
        for tid, obs in m.tracks.items():
            if any(o.frame < c for o in obs if o.real) and any(o.frame >= c for o in obs
                                                               if o.real):
                ev.append(("CUT", tid, None, c - 1, c))
    import math
    for tid, obs in m.tracks.items():
        for x, y in zip(obs, obs[1:]):
            if x.real and y.real and y.frame - x.frame <= 2:
                j = math.hypot(y.foot_img[0] - x.foot_img[0], y.foot_img[1] - x.foot_img[1])
                if j / ((x.h + y.h) / 2.0) > 0.9:
                    ev.append(("JUMP", tid, None, x.frame, y.frame))
    return sorted(ev, key=lambda e: (e[3], e[1])), cuts


def encounter_sheets(m, video, out_dir, by_frame):
    events, cuts = boundary_events(m, by_frame, video)
    encs = [(ta, tb, f0, f1) for _k, ta, tb, f0, f1 in events]
    edir = os.path.join(out_dir, "encounters")
    os.makedirs(edir, exist_ok=True)
    want = defaultdict(set)
    for ta, tb, f0, f1 in encs:
        for f in (f0 - 30, f0 - 8, f1 + 8, f1 + 30):
            want[f].update((ta, tb))
    boxes = {}
    for f in want:
        for tid, o in by_frame.get(f, []):
            boxes[(f, tid)] = o
    imgs = {}
    cap = cv2.VideoCapture(video)
    for f in sorted(want):
        cap.set(cv2.CAP_PROP_POS_FRAMES, f)
        ok, img = cap.read()
        if ok:
            imgs[f] = img
    index = []
    for k, (ta, tb, f0, f1) in enumerate(encs):
        cols = []
        for f in (f0 - 30, f0 - 8, f1 + 8, f1 + 30):
            tiles = []
            for t in [x for x in (ta, tb) if x is not None]:
                o = boxes.get((f, t))
                if o is None or f not in imgs:
                    tiles.append(np.zeros((300, 150, 3), np.uint8))
                    continue
                x1, y1, x2, y2 = [int(v) for v in o.bbox]
                h, w = imgs[f].shape[:2]
                c = imgs[f][max(0, y1):min(h, y2), max(0, x1):min(w, x2)]
                if c.size == 0:
                    tiles.append(np.zeros((300, 150, 3), np.uint8))
                    continue
                c = cv2.resize(c, (150, 300), interpolation=cv2.INTER_CUBIC)
                cv2.putText(c, "T%d f%d %s" % (t, f, "det" if o.real else "pred"), (2, 13),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.42, (0, 255, 255), 1)
                tiles.append(c)
            cols.append(np.vstack(tiles))
        sheet = np.hstack(cols)
        head = np.zeros((22, sheet.shape[1], 3), np.uint8)
        kind = events[k][0]
        cv2.putText(head, "X%03d %s T%s/T%s %d-%d | before | before | after | after"
                    % (k + 1, kind, ta, tb, f0, f1), (4, 15), cv2.FONT_HERSHEY_SIMPLEX, 0.45,
                    (255, 255, 255), 1)
        path = os.path.join(edir, "X%03d_%s_T%s_T%s.jpg" % (k + 1, kind, ta, tb))
        cv2.imwrite(path, np.vstack([head, sheet]))
        index.append({"event": "X%03d" % (k + 1), "kind": kind,
                      "tracks": [t for t in (ta, tb) if t is not None],
                      "frames": [f0, f1], "sheet": os.path.relpath(path, ROOT)})
    json.dump({"scene_cuts": cuts, "events": index},
              open(os.path.join(edir, "index.json"), "w"), indent=1)
    print(len(index), "boundary-event sheets ->", edir, "cuts", cuts)


if __name__ == "__main__":
    main()
