"""
STEP 8 - unseen-video evaluation by reproducible manual audit.

WHY THERE IS NO mAP HERE
    These videos have no ground truth. Computing mAP against detections would be
    circular, and computing it against a hand-drawn "reference" invented for the purpose
    would be worse. So this produces an AUDITABLE SAMPLE: frames chosen by a fixed rule,
    every detection cropped and laid out, and a human verdict recorded per detection.

SAMPLING IS DETERMINISTIC AND DECLARED
    `sample_frames` is a seeded, uniform stride across the whole timeline. It does not
    look at the detections, so it cannot prefer frames where the model did well or badly.
    The seed and stride are written into the output. A second run reproduces the sample
    exactly - pinned by test.

WHAT A VERDICT MEANS
    TP        the box is on the object it claims
    FP        the box is not on that object
    UNCERTAIN the image does not settle it (too small, too blurred, ambiguous)
    Recall is NOT claimed from this sample unless the object is clearly visible and
    undetected, which for a 7px shuttle on night footage is frequently undecidable. Those
    are recorded as UNCERTAIN rather than guessed.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

import cv2
import numpy as np
import torch

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from pipeline import as_list, nms, tile_origins, unpack           # noqa: E402
from src.components.rfdetr_backend import load_rfdetr             # noqa: E402
from src.config_validation import resolve_threshold              # noqa: E402


def production_thresholds():
    """Read the AUTHORITATIVE production thresholds. Never hard-code them here: a
    benchmark that pins a stale value silently stops measuring production."""
    import yaml
    with open(os.path.join(HERE, "config", "unified_pipeline.yaml"),
              encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    return (resolve_threshold(cfg, "racket")[0], resolve_threshold(cfg, "shuttle")[0])

OUT = os.path.join(HERE, "outputs", "racket_shuttle_validation", "unseen")
NET, TILE, OVERLAP = 640, 256, 64
AXIS = tile_origins(NET, TILE, OVERLAP)
ORIGINS = [(ox, oy) for oy in AXIS for ox in AXIS]

VIDEOS = {
    # tag: (path, condition, why it is unseen)
    "pixel6_night": (r"C:\Users\Welcome\Downloads\Pixel 6 Night video test Badminton Gameplay.mp4",
                     "outdoor night, handheld, portrait 720x1280",
                     "not present in any detector training corpus; never used in a "
                     "previous report"),
    "edwin_indoor": (r"C:\Users\Welcome\Desktop\EDWIN JOY _ KERALA STATE SENIOR RANKING BADMINTON 2026.mp4",
                     "indoor tournament, static camera, 1280x720",
                     "IN-DOMAIN CONTROL - this venue style matches the training corpus; "
                     "included so the unseen numbers have a reference, NOT as an unseen "
                     "result"),
}


def sample_frames(n_total: int, n_want: int, seed: int = 7):
    """
    Deterministic uniform sample across the whole timeline.

    Uniform stride with a seeded offset inside the first stride: spreads the sample over
    the clip (so one rally cannot dominate) while still being reproducible. Returns
    sorted frame indices.
    """
    if n_want >= n_total:
        return list(range(n_total))
    stride = n_total / float(n_want)
    rng = np.random.RandomState(seed)
    off = float(rng.uniform(0, stride))
    idx = sorted({min(n_total - 1, int(off + i * stride)) for i in range(n_want)})
    # a collision at the tail can leave one short; top up deterministically
    i = 0
    while len(idx) < n_want and i < n_total:
        if i not in idx:
            idx.append(i)
            idx.sort()
        i += 1
    return idx[:n_want]


def detect(frames_bgr, racket_thr=None, shuttle_thr=None):
    pr, ps = production_thresholds()
    racket_thr = pr if racket_thr is None else racket_thr
    shuttle_thr = ps if shuttle_thr is None else shuttle_thr
    rk = load_rfdetr(os.path.join(HERE, "runs/racket_medium_1152/checkpoint_best_total.pth"),
                     1152, 20, True, 1)
    sh = load_rfdetr(os.path.join(HERE, "runs/shuttle_medium_1024/checkpoint_best_total.pth"),
                     1024, 10, True, len(ORIGINS))
    out = []
    with torch.inference_mode():
        for fr in frames_bgr:
            H, W = fr.shape[:2]
            small = cv2.cvtColor(cv2.resize(fr, (NET, NET), interpolation=cv2.INTER_AREA),
                                 cv2.COLOR_BGR2RGB)
            d = as_list(rk.predict([small], threshold=racket_thr))
            rb, rs = unpack(d[0]) if d else ([], [])
            dets = as_list(sh.predict([small[oy:oy + TILE, ox:ox + TILE]
                                       for ox, oy in ORIGINS], threshold=shuttle_thr))
            bb, ss = [], []
            for k, (ox, oy) in enumerate(ORIGINS):
                if k >= len(dets):
                    break
                b, s = unpack(dets[k])
                for (x1, y1, x2, y2), c in zip(b, s):
                    bb.append([x1 + ox, y1 + oy, x2 + ox, y2 + oy]); ss.append(float(c))
            keep = nms(bb, ss, 0.45)
            sx, sy = W / NET, H / NET
            out.append({
                "rackets": [{"box": [x1 * sx, y1 * sy, x2 * sx, y2 * sy],
                             "score": float(c)} for (x1, y1, x2, y2), c in zip(rb, rs)],
                "shuttles": [{"box": [bb[k][0] * sx, bb[k][1] * sy,
                                      bb[k][2] * sx, bb[k][3] * sy],
                              "score": ss[k]} for k in keep]})
    del rk, sh
    torch.cuda.empty_cache()
    return out


def sheet(frames, idx, dets, kind, path, per_sheet=12):
    """One contact sheet of every detection of `kind`, cropped, in frame order."""
    items = []
    for fi, (f, d) in enumerate(zip(frames, dets)):
        for j, o in enumerate(d[kind]):
            items.append((idx[fi], j, o, f))
    made = 0
    for page in range(0, len(items), per_sheet):
        chunk = items[page:page + per_sheet]
        tiles = []
        for fnum, j, o, img in chunk:
            b = o["box"]
            cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
            half = max(70, (b[2] - b[0]), (b[3] - b[1])) * 2.0
            x1 = int(max(0, cx - half)); y1 = int(max(0, cy - half))
            x2 = int(min(img.shape[1], cx + half)); y2 = int(min(img.shape[0], cy + half))
            crop = img[y1:y2, x1:x2].copy()
            if crop.size == 0:
                continue
            cv2.rectangle(crop, (int(b[0] - x1), int(b[1] - y1)),
                          (int(b[2] - x1), int(b[3] - y1)), (60, 60, 255), 2)
            crop = cv2.resize(crop, (260, 260))
            cv2.rectangle(crop, (0, 0), (260, 18), (0, 0, 0), -1)
            cv2.putText(crop, f"f{fnum} #{j} {o['score']:.2f}", (4, 13),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 255), 1, cv2.LINE_AA)
            tiles.append(crop)
        if not tiles:
            continue
        cols = 4
        rows = (len(tiles) + cols - 1) // cols
        s = np.zeros((260 * rows + 24, 260 * cols, 3), np.uint8)
        cv2.putText(s, f"{kind}  page {page//per_sheet + 1}  (n={len(items)} total)",
                    (6, 17), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (220, 230, 255), 1,
                    cv2.LINE_AA)
        for i, t in enumerate(tiles):
            y = 24 + 260 * (i // cols); x = 260 * (i % cols)
            s[y:y + 260, x:x + 260] = t
        cv2.imwrite(path.replace(".jpg", f"_p{page//per_sheet + 1}.jpg"), s,
                    [cv2.IMWRITE_JPEG_QUALITY, 90])
        made += 1
    return made, len(items)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", required=True, choices=list(VIDEOS))
    ap.add_argument("--n", type=int, default=24)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--start", type=float, default=0.0)
    ap.add_argument("--seconds", type=float, default=0.0)
    a = ap.parse_args()

    path, condition, why = VIDEOS[a.tag]
    os.makedirs(os.path.join(OUT, "contact_sheets"), exist_ok=True)
    cap = cv2.VideoCapture(path)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    first = int(a.start * fps)
    span = int(a.seconds * fps) if a.seconds > 0 else total - first
    picks = [first + i for i in sample_frames(span, a.n, a.seed)]

    frames = []
    for f in picks:
        cap.set(cv2.CAP_PROP_POS_FRAMES, f)
        ok, img = cap.read()
        frames.append(img if ok else None)
    cap.release()
    keep = [(f, im) for f, im in zip(picks, frames) if im is not None]
    picks = [f for f, _ in keep]
    frames = [im for _, im in keep]

    dets = detect(frames)
    n_r = sum(len(d["rackets"]) for d in dets)
    n_s = sum(len(d["shuttles"]) for d in dets)
    base = os.path.join(OUT, "contact_sheets", a.tag)
    pr, _ = sheet(frames, picks, dets, "rackets", base + "_racket.jpg")
    ps, _ = sheet(frames, picks, dets, "shuttles", base + "_shuttle.jpg")

    doc = {
        "tag": a.tag, "video": path, "condition": condition,
        "independence": why,
        "sampling": {"method": "seeded uniform stride across the timeline",
                     "seed": a.seed, "n_requested": a.n, "n_used": len(picks),
                     "start_sec": a.start, "seconds": a.seconds,
                     "frame_indices": picks,
                     "reproducible": "sample_frames(span, n, seed) - pinned by test"},
        "thresholds": dict(zip(("racket", "shuttle"), production_thresholds())),
        "detections": {"racket": n_r, "shuttle": n_s,
                       "racket_per_frame": round(n_r / max(len(picks), 1), 3),
                       "shuttle_per_frame": round(n_s / max(len(picks), 1), 3)},
        "per_frame": [{"frame_index": f,
                       "rackets": [{"box": [round(v, 1) for v in o["box"]],
                                    "score": round(o["score"], 4)} for o in d["rackets"]],
                       "shuttles": [{"box": [round(v, 1) for v in o["box"]],
                                     "score": round(o["score"], 4)}
                                    for o in d["shuttles"]]}
                      for f, d in zip(picks, dets)],
        "manual_verdicts": "TO BE FILLED BY REVIEW - see manual_audit.json",
        "contact_sheets": {"racket_pages": pr, "shuttle_pages": ps},
    }
    p = os.path.join(OUT, f"detections_{a.tag}.json")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1)
    print(f"{a.tag}: {len(picks)} frames sampled (seed {a.seed})")
    print(f"  racket detections  {n_r}  ({doc['detections']['racket_per_frame']}/frame)")
    print(f"  shuttle detections {n_s}  ({doc['detections']['shuttle_per_frame']}/frame)")
    print(f"  sheets -> {base}_*.jpg   json -> {p}")


if __name__ == "__main__":
    main()
