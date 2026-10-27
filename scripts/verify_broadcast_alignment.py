"""
Verify that downloaded source videos actually correspond to their annotations, frame by frame.

    python scripts/verify_broadcast_alignment.py                  # every downloaded video
    python scripts/verify_broadcast_alignment.py --only yt_j7_cjmJDYNU

WHY THIS EXISTS
    SOURCE_VIDEO_MANIFEST.json recorded ShuttleSet's frame_num base as UNKNOWN. With the
    video in hand it is testable, and the test must be one that CAN fail.

THREE CHECKS PER VIDEO
    1. time consistency (every stroke). ShuttleSet carries a `time` column beside frame_num.
       If frame_num counts from the same origin at the measured fps, floor(frame_num/fps)
       equals `time` for (nearly) every stroke. Establishes fps and a shared origin, but not
       that the origin is THIS video's frame 0.

    2. spatial-temporal hit (sampled). ShuttleSet's player_location_x/y was verified by eye
       to be pixel coordinates of the upload. So on the annotated frame, the person detector
       should find someone standing at that point. A "hit" is a detected person whose feet
       (bbox bottom-centre) are within HIT_PX of the annotated location.

    3. two controls, because (2) alone is vacuous. With two players on a court, an arbitrary
       court point is sometimes near somebody. So the verdict requires:
         - TEMPORAL: the hit rate PEAKS at offset 0 and falls at +-1 s and +-2 s. A player
           moves ~60-100 px in a second, so a real alignment is sharply peaked.
         - SPATIAL:  the true location beats a location borrowed from a different stroke of
           the same match, by a clear margin.
       An origin error of even one second moves the peak off 0; a wrong video removes it.
"""
from __future__ import annotations

import argparse
import csv
import glob
import io
import json
import math
import os
import random
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

BROADCAST = os.path.join(ROOT, "data", "raw", "broadcast")
# Both roots. `raw/shuttleset/` holds ShuttleSet22 despite its name; ShuttleSet's own 44
# matches are in `raw/shuttleset_main/`. Eight matches exist in both with identical content.
SHUTTLESET_ROOTS = (
    os.path.join(ROOT, "badminton_dataset", "raw", "shuttleset_main"),
    os.path.join(ROOT, "badminton_dataset", "raw", "shuttleset"),
)
OUT = os.path.join(ROOT, "reports", "broadcast_alignment.json")

SAMPLE = 24          # strokes sampled per video for the detector test
OFFSETS = (-60, -30, 0, 30, 60)
HIT_PX = 60          # feet within this many pixels of the annotated point, at 1280x720
SEED = 17

PASS, FAIL, REVIEW = "FRAME_ALIGNMENT_PASS", "FRAME_ALIGNMENT_FAIL", "FRAME_ALIGNMENT_REVIEW"


def load_detector():
    import yaml
    from player_tracking.person_detector import PersonDetector
    with io.open(os.path.join(ROOT, "configs", "tracking.yaml"), encoding="utf-8") as fh:
        cfg = yaml.safe_load(fh)
    return PersonDetector(cfg, fp16=False, batch=8)


def annotations_for(match_id):
    """Every ShuttleSet/ShuttleSet22 set file for this match, wherever it lives."""
    files = []
    for root in SHUTTLESET_ROOTS:           # ShuttleSet first, so its copy is the one read
        files += sorted(glob.glob(os.path.join(root, "**", match_id, "set*.csv"),
                                  recursive=True))
    rows, sources = [], []
    for f in files:
        # the same match can exist in both datasets with identical content; read one copy
        key = os.path.basename(f)
        if key in sources:
            continue
        sources.append(key)
        with io.open(f, encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                r["_set"] = key
                rows.append(r)
    return rows, files


def as_int(v):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None


def as_float(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def seconds(t):
    try:
        h, m, s = (int(x) for x in str(t).split(":"))
        return h * 3600 + m * 60 + s
    except (ValueError, AttributeError):
        return None


def feet_distance(dets, x, y):
    best = math.inf
    for d in dets:
        x1, y1, x2, y2 = d.bbox_xyxy
        fx, fy = (x1 + x2) / 2.0, y2
        best = min(best, math.hypot(fx - x, fy - y))
    return best


def far_decoy(sorted_items, item, frame_of, min_gap=900):
    """
    The borrowed-location control must come from a DIFFERENT TIME. Taking the entry half a
    list away only means that if the list is ordered by frame. BFMD's boxes are ordered
    track by track, so half a list away was the OTHER player at about the SAME moment - and
    the detector, correctly, found that player there. The control was measuring 'is there a
    second player on court', which is always yes. So: order by frame, go half a match away,
    and insist on at least 30 s of separation. Applied identically to every dataset.
    """
    n = len(sorted_items)
    pos = sorted_items.index(item)
    target = frame_of(item)
    for step in range(n):
        cand = sorted_items[(pos + n // 2 + step) % n]
        if abs(frame_of(cand) - target) >= min_gap:
            return cand
    return None


def verify(video_dir, detector):
    import cv2
    dl = json.load(io.open(os.path.join(video_dir, "download_metadata.json"), encoding="utf-8"))
    match_id = dl["match_id"]
    video = os.path.join(video_dir, "source.mp4")
    cap = cv2.VideoCapture(video)
    if not cap.isOpened():
        return {"video_id": dl["video_id"], "match_id": match_id, "verdict": FAIL,
                "reason": "decoder could not open the file"}
    fps = cap.get(cv2.CAP_PROP_FPS)
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    W, H = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))

    rows, files = annotations_for(match_id)
    if not rows:
        return {"video_id": dl["video_id"], "match_id": match_id, "verdict": REVIEW,
                "reason": "no annotation file found for this match"}

    # ---- 1. time consistency over every stroke
    timed = [(as_int(r["frame_num"]), seconds(r.get("time"))) for r in rows]
    timed = [(f, t) for f, t in timed if f is not None and t is not None]
    consistent = sum(1 for f, t in timed if int(f / fps) == t) if fps else 0
    time_rate = consistent / len(timed) if timed else None
    frames = [f for f, _ in timed]
    in_range = all(0 <= f < n for f in frames) if frames else False

    # ---- coordinate space: annotated on this resolution, or a different one?
    xs = [as_float(r.get("player_location_x")) for r in rows]
    ys = [as_float(r.get("player_location_y")) for r in rows]
    xs = [v for v in xs if v is not None]
    ys = [v for v in ys if v is not None]
    coord_max = (max(xs) if xs else None, max(ys) if ys else None)
    scale = 1.0
    if xs and max(xs) > W * 1.05:
        # annotated on a larger frame (e.g. 1920x1080); scale into this file's pixels and
        # record it, rather than silently failing every spatial test
        scale = W / 1920.0

    # ---- 2/3. detector test with temporal and spatial controls
    usable = [r for r in rows if as_int(r["frame_num"]) is not None
              and as_float(r.get("player_location_x")) is not None
              and as_float(r.get("player_location_y")) is not None]
    rng = random.Random(SEED)
    sample = sorted(rng.sample(usable, min(SAMPLE, len(usable))),
                    key=lambda r: as_int(r["frame_num"]))
    by_frame = sorted(usable, key=lambda r: as_int(r["frame_num"]))
    decoy = [far_decoy(by_frame, r, lambda x: as_int(x["frame_num"])) for r in sample]

    requests = []
    for r in sample:
        base = as_int(r["frame_num"])
        for off in OFFSETS:
            fnum = base + off
            if 0 <= fnum < n:
                requests.append((fnum, r, off))

    frames_needed = sorted({fnum for fnum, _, _ in requests})
    dets_by_frame = {}
    batch, batch_idx = [], []
    for fnum in frames_needed:
        cap.set(cv2.CAP_PROP_POS_FRAMES, fnum)
        ok, fr = cap.read()
        if not ok:
            continue
        batch.append(detector.preprocess(fr))
        batch_idx.append(fnum)
        if len(batch) == 8:
            for k, d in zip(batch_idx, detector.detect_batch(batch, (W, H))):
                dets_by_frame[k] = d
            batch, batch_idx = [], []
    if batch:
        for k, d in zip(batch_idx, detector.detect_batch(batch, (W, H))):
            dets_by_frame[k] = d

    by_offset = {off: [0, 0] for off in OFFSETS}
    for fnum, r, off in requests:
        if fnum not in dets_by_frame:
            continue
        x = as_float(r["player_location_x"]) * scale
        y = as_float(r["player_location_y"]) * scale
        by_offset[off][1] += 1
        if feet_distance(dets_by_frame[fnum], x, y) <= HIT_PX:
            by_offset[off][0] += 1
    rate = {off: (h / t if t else None) for off, (h, t) in by_offset.items()}

    decoy_hits = decoy_total = 0
    for r, d in zip(sample, decoy):
        fnum = as_int(r["frame_num"])
        if d is not None and fnum in dets_by_frame:
            decoy_total += 1
            x = as_float(d["player_location_x"]) * scale
            y = as_float(d["player_location_y"]) * scale
            if feet_distance(dets_by_frame[fnum], x, y) <= HIT_PX:
                decoy_hits += 1
    decoy_rate = decoy_hits / decoy_total if decoy_total else None

    # ---- verdict
    r0 = rate.get(0)
    off_rates = [v for k, v in rate.items() if k != 0 and v is not None]
    peaked = r0 is not None and off_rates and r0 > max(off_rates)
    beats_decoy = r0 is not None and decoy_rate is not None and r0 - decoy_rate >= 0.30
    reasons = []
    if time_rate is None or time_rate < 0.98:
        reasons.append("time consistency %.3f < 0.98" % (time_rate or 0))
    if not in_range:
        reasons.append("an annotated frame lies outside the video")
    if r0 is None or r0 < 0.75:
        reasons.append("hit rate at the annotated frame %.2f < 0.75" % (r0 or 0))
    if not peaked:
        reasons.append("hit rate does not peak at offset 0")
    if not beats_decoy:
        reasons.append("true location does not beat the borrowed-location control by 0.30")

    if not reasons:
        verdict = PASS
    elif (r0 is not None and r0 < 0.40) or not in_range:
        verdict = FAIL
    else:
        verdict = REVIEW

    cap.release()
    return {
        "video_id": dl["video_id"], "match_id": match_id, "video_sha256": dl["sha256"],
        "measured_fps": round(fps, 4), "frame_count": n, "resolution": [W, H],
        "annotation_files": [os.path.relpath(f, ROOT).replace("\\", "/") for f in files],
        "strokes": len(rows),
        "time_consistency": round(time_rate, 4) if time_rate is not None else None,
        "time_consistent_strokes": consistent, "time_checked_strokes": len(timed),
        "frames_in_range": in_range,
        "max_frame_num": max(frames) if frames else None,
        "coordinate_max": coord_max, "coordinate_scale_applied": scale,
        "sampled_strokes": len(sample), "hit_px": HIT_PX,
        "hit_rate_by_offset_frames": {str(k): (round(v, 3) if v is not None else None)
                                      for k, v in rate.items()},
        "hit_rate_borrowed_location_control": (round(decoy_rate, 3)
                                               if decoy_rate is not None else None),
        "peaks_at_zero": bool(peaked),
        "beats_spatial_control": bool(beats_decoy),
        "verdict": verdict,
        "reasons": reasons,
    }


BFMD_ROOT = os.path.join(ROOT, "dataset", "BFMD_data")
VIDEO_REGISTRY = os.path.join(ROOT, "data", "production", "metadata", "video_registry.json")


def verify_bfmd(video_id, path, sha256, detector):
    """
    BFMD carries its own identity evidence. Its player_bbox tracks record the annotators'
    framesCount and duration, so the local file can be checked against the exact video the
    annotators opened - a frame-count match is far stronger than a similar title. The
    tracked boxes then feed the same spatial-temporal test, with the same two controls.
    """
    import cv2
    bbox_path = os.path.join(BFMD_ROOT, "annotations", "player_bbox", video_id + ".json")
    cap = cv2.VideoCapture(path)
    if not cap.isOpened():
        return {"video_id": video_id, "dataset": "BFMD", "verdict": FAIL,
                "reason": "decoder could not open the file"}
    fps = cap.get(cv2.CAP_PROP_FPS)
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    W, H = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    base = {"video_id": video_id, "dataset": "BFMD", "video_sha256": sha256,
            "measured_fps": round(fps, 4), "frame_count": n, "resolution": [W, H]}
    if not os.path.exists(bbox_path):
        cap.release()
        return dict(base, verdict=REVIEW, reasons=[
            "no player_bbox track for this video (BFMD ships tracks for the 12 singles "
            "matches only), so neither identity nor alignment can be verified here"])

    doc = json.load(io.open(bbox_path, encoding="utf-8"))
    tracks, annotated_count = [], None
    for ann in doc.get("annotations") or []:
        for res in ann.get("result") or []:
            v = res.get("value") or {}
            annotated_count = annotated_count or v.get("framesCount")
            seq = [k for k in (v.get("sequence") or []) if k.get("enabled", True)]
            if seq:
                tracks.append(seq)

    # identity: the annotators' framesCount against this file's
    count_match = annotated_count is not None and abs(int(annotated_count) - n) <= 2

    keys = [(k, ti) for ti, seq in enumerate(tracks) for k in seq]
    rng = random.Random(SEED)
    sample = sorted(rng.sample(keys, min(SAMPLE, len(keys))), key=lambda kt: kt[0]["frame"])
    keys_by_frame = sorted(keys, key=lambda kt: kt[0]["frame"])
    decoy = [far_decoy(keys_by_frame, kt, lambda x: x[0]["frame"]) for kt in sample]

    def feet(k):
        x = (k["x"] + k["width"] / 2.0) / 100.0 * W
        y = (k["y"] + k["height"]) / 100.0 * H
        return x, y

    requests = [(k["frame"] + off, k, off) for k, _ in sample for off in OFFSETS
                if 0 <= k["frame"] + off < n]
    dets = {}
    batch, idx = [], []
    for fnum in sorted({r[0] for r in requests}):
        cap.set(cv2.CAP_PROP_POS_FRAMES, fnum)
        ok, fr = cap.read()
        if not ok:
            continue
        batch.append(detector.preprocess(fr))
        idx.append(fnum)
        if len(batch) == 8:
            for k, d in zip(idx, detector.detect_batch(batch, (W, H))):
                dets[k] = d
            batch, idx = [], []
    if batch:
        for k, d in zip(idx, detector.detect_batch(batch, (W, H))):
            dets[k] = d
    cap.release()

    by_off = {o: [0, 0] for o in OFFSETS}
    for fnum, k, off in requests:
        if fnum in dets:
            by_off[off][1] += 1
            if feet_distance(dets[fnum], *feet(k)) <= HIT_PX:
                by_off[off][0] += 1
    rate = {o: (h / t if t else None) for o, (h, t) in by_off.items()}
    dh = dt = 0
    for (k, _), dk in zip(sample, decoy):
        if dk is None:
            continue
        d = dk[0]
        if k["frame"] in dets:
            dt += 1
            dh += feet_distance(dets[k["frame"]], *feet(d)) <= HIT_PX
    decoy_rate = dh / dt if dt else None

    r0 = rate.get(0)
    others = [v for o, v in rate.items() if o != 0 and v is not None]
    peaked = r0 is not None and bool(others) and r0 > max(others)
    beats = r0 is not None and decoy_rate is not None and r0 - decoy_rate >= 0.30
    reasons = []
    if not count_match:
        reasons.append("annotators' framesCount %s does not match this file's %d"
                       % (annotated_count, n))
    if r0 is None or r0 < 0.75:
        reasons.append("hit rate at the annotated frame %.2f < 0.75" % (r0 or 0))
    if not peaked:
        reasons.append("hit rate does not peak at offset 0")
    if not beats:
        reasons.append("true box does not beat the borrowed-box control by 0.30")
    verdict = PASS if not reasons else (FAIL if (not count_match or (r0 or 0) < 0.40)
                                        else REVIEW)
    return dict(base, annotated_frames_count=annotated_count,
                frame_count_matches_annotators=count_match,
                sampled_keyframes=len(sample), hit_px=HIT_PX,
                hit_rate_by_offset_frames={str(k): (round(v, 3) if v is not None else None)
                                           for k, v in rate.items()},
                hit_rate_borrowed_location_control=(round(decoy_rate, 3)
                                                    if decoy_rate is not None else None),
                peaks_at_zero=bool(peaked), beats_spatial_control=bool(beats),
                verdict=verdict, reasons=reasons)


BADMINTONDB_JSON = os.path.join(ROOT, "badminton_dataset", "raw", "badmintondb", "json")
# Pre-registered BEFORE the first run, so they cannot drift toward a result.
CUT_CORRELATION = 0.5      # consecutive-frame HSV histogram correlation below this = a cut
CUT_TOLERANCE = 5          # frames either side of the annotated switch time
CUT_RATE_MIN = 0.6
CUT_MARGIN = 0.30
CUT_CONTROL_SHIFT_S = 5.0


def badmintondb_annotation(match_id):
    for path in glob.glob(os.path.join(BADMINTONDB_JSON, "*.json")):
        stem = os.path.splitext(os.path.basename(path))[0]
        if stem.rsplit("-1080p", 1)[0] == match_id:
            return path, json.load(io.open(path, encoding="utf-8"))
    return None, None


def camera_switch_times(doc):
    """Every annotated camera change: the start and end of each non-normal view."""
    times = set()
    for point in doc.values():
        for s in (point.get("PointInfo") or {}).get("Rally") or []:
            cam = s.get("Camera")
            if isinstance(cam, dict):
                for k in ("AtBegin", "AtEnd"):
                    if isinstance(cam.get(k), (int, float)):
                        times.add(round(float(cam[k]), 2))
    return sorted(times)


def cut_near(cap, frame, fps_tol):
    """Is there a hard cut within +-tolerance frames of `frame`?"""
    import cv2
    start = max(0, frame - CUT_TOLERANCE - 1)
    cap.set(cv2.CAP_PROP_POS_FRAMES, start)
    prev = None
    for _ in range(2 * CUT_TOLERANCE + 2):
        ok, fr = cap.read()
        if not ok:
            return False
        hsv = cv2.cvtColor(cv2.resize(fr, (160, 90)), cv2.COLOR_BGR2HSV)
        hist = cv2.calcHist([hsv], [0, 1], None, [32, 32], [0, 180, 0, 256])
        cv2.normalize(hist, hist)
        if prev is not None and cv2.compareHist(prev, hist, cv2.HISTCMP_CORREL) < \
                CUT_CORRELATION:
            return True
        prev = hist
    return False


def verify_badmintondb(video_dir):
    """
    BadmintonDB carries no pixel coordinates, so the detector test cannot run. It does
    annotate CAMERA SWITCHES, and a switch is a broadcast cut - visible in the pixels. If the
    video's time origin matches the annotators', annotated switch times land on real cuts;
    shifted by a few seconds, they do not. Same discipline as the other tests: a control
    that must lose.
    """
    import cv2
    dl = json.load(io.open(os.path.join(video_dir, "download_metadata.json"), encoding="utf-8"))
    path, doc = badmintondb_annotation(dl["match_id"])
    cap = cv2.VideoCapture(os.path.join(video_dir, "source.mp4"))
    fps = cap.get(cv2.CAP_PROP_FPS)
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    W, H = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    base = {"video_id": dl["video_id"], "match_id": dl["match_id"], "dataset": "BadmintonDB",
            "video_sha256": dl["sha256"], "measured_fps": round(fps, 4), "frame_count": n,
            "resolution": [W, H]}
    if doc is None:
        cap.release()
        return dict(base, verdict=REVIEW, reasons=["no annotation file matched this video"])

    stroke_times = [s.get("StrokeBegin") for p in doc.values()
                    for s in (p.get("PointInfo") or {}).get("Rally") or []
                    if isinstance(s.get("StrokeBegin"), (int, float))]
    duration = n / fps if fps else 0
    in_range = bool(stroke_times) and all(0 <= t < duration for t in stroke_times)

    switches = camera_switch_times(doc)
    hits = total = ctrl_hits = ctrl_total = 0
    for t in switches:
        f = int(round(t * fps))
        if 0 <= f < n:
            total += 1
            hits += cut_near(cap, f, CUT_TOLERANCE)
        for shift in (-CUT_CONTROL_SHIFT_S, CUT_CONTROL_SHIFT_S):
            fc = int(round((t + shift) * fps))
            if 0 <= fc < n:
                ctrl_total += 1
                ctrl_hits += cut_near(cap, fc, CUT_TOLERANCE)
    cap.release()
    rate = hits / total if total else None
    ctrl = ctrl_hits / ctrl_total if ctrl_total else None

    reasons = []
    if not in_range:
        reasons.append("an annotated stroke time lies outside the video")
    if total < 5:
        reasons.append("only %d annotated camera switches - too few to test" % total)
    if rate is None or rate < CUT_RATE_MIN:
        reasons.append("cut rate at annotated switches %.2f < %.2f" % (rate or 0, CUT_RATE_MIN))
    if rate is None or ctrl is None or rate - ctrl < CUT_MARGIN:
        reasons.append("annotated switches do not beat the +-%.0f s control by %.2f"
                       % (CUT_CONTROL_SHIFT_S, CUT_MARGIN))
    verdict = PASS if not reasons else (FAIL if not in_range else REVIEW)
    return dict(base, annotation_file=os.path.relpath(path, ROOT).replace("\\", "/"),
                strokes=len(stroke_times), stroke_times_in_range=in_range,
                camera_switches_tested=total,
                cut_rate_at_annotated_switch=round(rate, 3) if rate is not None else None,
                cut_rate_shifted_control=round(ctrl, 3) if ctrl is not None else None,
                test="camera-switch cut coincidence (no pixel coordinates in this dataset)",
                verdict=verdict, reasons=reasons)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default=None)
    ap.add_argument("--bfmd", action="store_true", help="verify the local BFMD videos")
    ap.add_argument("--badmintondb", action="store_true", help="verify BadmintonDB downloads")
    args = ap.parse_args()

    if args.badmintondb:
        out = os.path.join(ROOT, "reports", "badmintondb_alignment.json")
        dirs = sorted(d for d in glob.glob(os.path.join(BROADCAST, "BadmintonDB", "yt_*"))
                      if os.path.exists(os.path.join(d, "download_metadata.json")))
        results = []
        for i, d in enumerate(dirs, 1):
            res = verify_badmintondb(d)
            results.append(res)
            print("[%d/%d] %-24s switches=%s cut@0=%s control=%s in_range=%s  %s"
                  % (i, len(dirs), res["verdict"], res.get("camera_switches_tested"),
                     res.get("cut_rate_at_annotated_switch"),
                     res.get("cut_rate_shifted_control"), res.get("stroke_times_in_range"),
                     res["match_id"][:40]))
            sys.stdout.flush()
        counts = {}
        for r in results:
            counts[r["verdict"]] = counts.get(r["verdict"], 0) + 1
        io.open(out, "w", encoding="utf-8").write(json.dumps(
            {"pre_registered": {"cut_correlation": CUT_CORRELATION,
                                "tolerance_frames": CUT_TOLERANCE,
                                "cut_rate_min": CUT_RATE_MIN, "margin": CUT_MARGIN,
                                "control_shift_s": CUT_CONTROL_SHIFT_S},
             "verdict_counts": counts, "videos": results}, ensure_ascii=False, indent=1))
        print("\nverdicts:", json.dumps(counts))
        return

    if args.bfmd:
        detector = load_detector()
        reg = json.load(io.open(VIDEO_REGISTRY, encoding="utf-8"))
        out = os.path.join(ROOT, "reports", "bfmd_alignment.json")
        results = []
        for i, v in enumerate(reg, 1):
            res = verify_bfmd(v["video_id"], os.path.join(ROOT, v["path"]), v["sha256"],
                              detector)
            results.append(res)
            rates = res.get("hit_rate_by_offset_frames", {})
            print("[%d/%d] %-24s count_ok=%s hit@0=%s +-30=%s/%s decoy=%s  %s"
                  % (i, len(reg), res["verdict"], res.get("frame_count_matches_annotators"),
                     rates.get("0"), rates.get("-30"), rates.get("30"),
                     res.get("hit_rate_borrowed_location_control"), v["video_id"][:40]))
            sys.stdout.flush()
        counts = {}
        for r in results:
            counts[r["verdict"]] = counts.get(r["verdict"], 0) + 1
        io.open(out, "w", encoding="utf-8").write(json.dumps(
            {"verdict_counts": counts, "videos": results}, ensure_ascii=False, indent=1))
        print("\nverdicts:", json.dumps(counts))
        return

    dirs = sorted(d for d in glob.glob(os.path.join(BROADCAST, "ShuttleSet", "yt_*"))
                  if os.path.exists(os.path.join(d, "source.mp4"))
                  and os.path.exists(os.path.join(d, "download_metadata.json")))
    if args.only:
        dirs = [d for d in dirs if os.path.basename(d) == args.only]

    # Incremental: a video is skipped only when it was verified against the SAME bytes. A
    # re-download that changed the file changes its sha256 and is verified afresh.
    prior = {}
    if os.path.exists(OUT):
        prior = {v["video_id"]: v for v in json.load(io.open(OUT, encoding="utf-8"))["videos"]}

    detector = load_detector()
    results = dict(prior)
    for i, d in enumerate(dirs, 1):
        dl = json.load(io.open(os.path.join(d, "download_metadata.json"), encoding="utf-8"))
        done = prior.get(dl["video_id"])
        if done and done.get("video_sha256") == dl["sha256"] and not args.only:
            continue
        res = verify(d, detector)
        results[res["video_id"]] = res
        rates = res.get("hit_rate_by_offset_frames", {})
        print("[%d/%d] %-24s %-24s t=%s  hit@0=%s  +-30=%s/%s  decoy=%s"
              % (i, len(dirs), res["video_id"], res["verdict"],
                 res.get("time_consistency"), rates.get("0"), rates.get("-30"),
                 rates.get("30"), res.get("hit_rate_borrowed_location_control")))
        sys.stdout.flush()

    vids = sorted(results.values(), key=lambda v: v["video_id"])
    counts = {}
    for v in vids:
        counts[v["verdict"]] = counts.get(v["verdict"], 0) + 1
    doc = {
        "method": __doc__.strip().splitlines()[0],
        "thresholds": {"time_consistency_min": 0.98, "hit_rate_at_zero_min": 0.75,
                       "must_peak_at_zero": True, "must_beat_borrowed_location_by": 0.30,
                       "hit_px_at_1280x720": HIT_PX, "sample_per_video": SAMPLE,
                       "offsets_frames": list(OFFSETS)},
        "verdict_counts": counts,
        "videos": vids,
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    io.open(OUT, "w", encoding="utf-8").write(json.dumps(doc, ensure_ascii=False, indent=1))
    print("\nverdicts:", json.dumps(counts))


if __name__ == "__main__":
    main()
