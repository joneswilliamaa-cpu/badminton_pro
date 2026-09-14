"""
Court detection on video â€” TASKS 10, 11, 12.

Runs the trained heatmap model over a clip and reports what a production system would
actually need: per-frame confidence, geometric validity, homography stability, temporal
jitter, and whether the camera moves enough to require recalibration.

No ground truth exists for an unseen clip, so NO accuracy number is produced. Every
figure here is either a self-consistency measure or a confidence, and the output is
labelled a QUALITATIVE evaluation.

Usage
    python court_video_infer.py VIDEO [--fold fold_test_on_DOUBLE] [--seconds 60]
                                [--stride 1] [--out-dir DIR] [--smooth median]
"""
from __future__ import annotations

import argparse
import json
import os
import time

import cv2
import numpy as np
import torch

import court_dataset as CD
import court_model as CM
import court_validate
from court_model import CourtHeatmapNet

HERE = os.path.dirname(os.path.abspath(__file__))
MEAN = np.array([0.485, 0.456, 0.406], np.float32)
STD = np.array([0.229, 0.224, 0.225], np.float32)
GOOD, BAD = (90, 255, 120), (60, 90, 255)

# Clip-acceptance thresholds, both derived from frames whose courts are VERIFIED
# correct — the LOSO held-out sets, where ground truth exists.
#
# CONF_FLOOR: the lowest per-frame median keypoint confidence over every held-out frame
# whose worst corner is within 20 px of ground truth — 0.324 across both folds
# (fold 1 min 0.507, fold 2 min 0.324). An earlier version used the 1st percentile of
# VALIDATION confidence (0.4438), which was wrong twice over: validation is same-clip
# and reads optimistically, and 0.4438 would reject fold 2's own correct test set,
# whose median confidence is 0.346. A threshold that rejects the data it was derived
# from is not a threshold.
CONF_FLOOR = 0.324

# A hard cut moves the whole image at once. Within a shot, measured drift on real
# clips is p95 <= 1.4 px and max 1.3 px on genuinely single-shot footage, while the
# cut in the Lin Dan highlights reel registered 531.7 px. Anything above 20 px is a
# scene change by any reasonable reading, and the gap between 1.4 and 531 means the
# exact value is not delicate.
CUT_SHIFT_PX = 20.0
MIN_SHOT_FRAMES = 15        # shorter than half a second is not a usable calibration unit

# A clip is judged on frames that CONTAIN a court. Highlights reels carry replays,
# close-ups and crowd shots with no court in them at all; averaging confidence over
# those drags the statistic down and rejects a clip whose court frames are fine. So
# frames are first filtered by geometry, and the confidence test applies to what
# survives. On both LOSO test sources the good-frame fraction was 98.7% and 100%.
MIN_VALID_FRACTION = 0.50


def load_model(bench, fold, device):
    ck = torch.load(os.path.join(bench, fold, "model", "best.pt"),
                    map_location=device, weights_only=True)
    m = CourtHeatmapNet(ck["arch"], pretrained=False).to(device)
    m.load_state_dict(ck["model"]); m.eval()
    return m, int(ck["size"]), ck


@torch.no_grad()
def run(model, frames, size, device, batch=8):
    out_pts, out_conf = [], []
    for i in range(0, len(frames), batch):
        chunk = frames[i:i + batch]
        xs = []
        for f in chunk:
            img = cv2.resize(cv2.cvtColor(f, cv2.COLOR_BGR2RGB), (size, size),
                             interpolation=cv2.INTER_LINEAR)
            xs.append(((img.astype(np.float32) / 255.0 - MEAN) / STD).transpose(2, 0, 1))
        x = torch.from_numpy(np.stack(xs)).to(device)
        with torch.autocast("cuda", dtype=torch.float16,
                            enabled=device.type == "cuda"):
            logits = model(x)
        c, cf = CM.decode(torch.sigmoid(logits.float()))
        H, W = chunk[0].shape[:2]
        for b in range(len(chunk)):
            out_pts.append(c[b] * [W / size, H / size])
            out_conf.append(cf[b])
    return np.array(out_pts), np.array(out_conf)


def homography(pts):
    Hm, _ = cv2.findHomography(CD.TEMPLATE_M.astype(np.float32),
                               np.asarray(pts, np.float32), method=0)
    return Hm


def project(Hm, pts_m):
    p = np.hstack([np.asarray(pts_m, float), np.ones((len(pts_m), 1))])
    q = (Hm @ p.T).T
    return q[:, :2] / q[:, 2:3]


def draw(frame, pts, conf, chk, Hm, note="", accepted=None):
    """`accepted` is the CLIP-level decision. It overrides the per-frame geometry for
    colour and label: a frame whose quad happens to be shaped plausibly must not be
    painted green while the clip as a whole is being sent to manual calibration."""
    d = frame.copy()
    ok = chk.ok if accepted is None else accepted
    col = GOOD if ok else BAD
    if Hm is not None:
        for a, b in CD.canonical_lines_m():
            q = project(Hm, np.array([a, b], float))
            if not np.all(np.isfinite(q)):
                continue
            A = tuple(np.round(q[0]).astype(int)); B = tuple(np.round(q[1]).astype(int))
            cv2.line(d, A, B, (15, 15, 15), 4, cv2.LINE_AA)
            cv2.line(d, A, B, col, 2, cv2.LINE_AA)
    p = np.round(pts).astype(int)
    for i in range(4):
        cv2.line(d, tuple(p[i]), tuple(p[(i + 1) % 4]), col, 2, cv2.LINE_AA)
    for i, c in enumerate(p):
        cv2.circle(d, tuple(c), 7, (15, 15, 15), -1, cv2.LINE_AA)
        cv2.circle(d, tuple(c), 5, col, -1, cv2.LINE_AA)
        cv2.putText(d, f"{i}:{CD.COURT_KEYPOINT_ORDER[i]} {conf[i]:.2f}",
                    (c[0] + 8, c[1] - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.45, col, 1,
                    cv2.LINE_AA)
    h, w = d.shape[:2]
    lines = [f"{'CALIBRATED' if ok else 'REJECTED'}   mean conf {conf.mean():.3f}",
             "frame geometry: " + court_validate.summary(chk)[:72]]
    if note:
        lines.append(note[:88])
    ov = d.copy()
    cv2.rectangle(ov, (0, h - 24 * len(lines) - 12), (w, h), (18, 18, 18), -1)
    d = cv2.addWeighted(ov, 0.72, d, 0.28, 0)
    for i, t in enumerate(lines):
        cv2.putText(d, t, (12, h - 24 * (len(lines) - i) + 6),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.55, col if i == 0 else (200, 200, 200),
                    1, cv2.LINE_AA)
    return d


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--bench", default=os.path.join(HERE, "outputs", "court_benchmark"))
    ap.add_argument("--fold", default="fold_test_on_DOUBLE")
    ap.add_argument("--compare-fold", default="fold_test_on_SINGLE",
                    help="second checkpoint, trained on the other source")
    ap.add_argument("--out-dir", default=os.path.join(
        HERE, "outputs", "court_production_validation", "video_tests"))
    ap.add_argument("--seconds", type=float, default=60.0)
    ap.add_argument("--start", type=float, default=0.0)
    ap.add_argument("--stride", type=int, default=1)
    ap.add_argument("--batch", type=int, default=8)
    ap.add_argument("--smooth-window", type=int, default=9)
    a = ap.parse_args()

    name = os.path.splitext(os.path.basename(a.video))[0][:60].replace(" ", "_")
    outdir = os.path.join(a.out_dir, name)
    os.makedirs(outdir, exist_ok=True)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

    cap = cv2.VideoCapture(a.video)
    if not cap.isOpened():
        raise SystemExit(f"cannot open {a.video}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    W = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)); H = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    cap.set(cv2.CAP_PROP_POS_FRAMES, int(a.start * fps))
    want = int(a.seconds * fps)
    frames = []
    for i in range(want):
        ok, f = cap.read()
        if not ok:
            break
        if i % a.stride == 0:
            frames.append(f)
    cap.release()
    n = len(frames)
    print(f"video {os.path.basename(a.video)}  {W}x{H} @ {fps:.1f}fps  "
          f"{n} frames ({n*a.stride/fps:.1f}s)\n")

    results = {}
    for tag, fold in (("primary", a.fold), ("cross_check", a.compare_fold)):
        if not fold:
            continue
        model, size, ck = load_model(a.bench, fold, device)
        t0 = time.perf_counter()
        pts, conf = run(model, frames, size, device, a.batch)
        el = time.perf_counter() - t0
        print(f"[{tag}] {fold} epoch {ck['epoch']}  {n/el:.1f} fps inference")

        chks = [court_validate.check(p, (W, H)) for p in pts]
        valid = np.array([c.ok for c in chks])
        # temporal jitter: frame-to-frame corner movement
        step = np.linalg.norm(np.diff(pts, axis=0), axis=2) if n > 1 else np.zeros((0, 4))
        # stability of the whole clip about its median court
        med = np.median(pts[valid], axis=0) if valid.any() else pts.mean(axis=0)
        dev = np.linalg.norm(pts - med, axis=2)
        results[tag] = {
            "fold": fold, "checkpoint_epoch": int(ck["epoch"]),
            "frames": n, "inference_fps": round(n / el, 1),
            "detections": int(n),
            "geometry_valid_frames": int(valid.sum()),
            "geometry_valid_pct": round(100.0 * valid.mean(), 2),
            "invalid_pct": round(100.0 * (1 - valid.mean()), 2),
            "mean_confidence": round(float(conf.mean()), 4),
            "min_confidence": round(float(conf.min()), 4),
            "median_confidence": round(float(np.median(conf)), 4),
            "per_keypoint_mean_confidence": {
                k: round(float(conf[:, i].mean()), 4)
                for i, k in enumerate(CD.COURT_KEYPOINT_ORDER)},
            "temporal_jitter_px": {
                "median_frame_to_frame": round(float(np.median(step)), 3) if len(step) else None,
                "p95_frame_to_frame": round(float(np.percentile(step, 95)), 3) if len(step) else None,
                "max_frame_to_frame": round(float(step.max()), 3) if len(step) else None},
            "deviation_from_clip_median_px": {
                "median": round(float(np.median(dev)), 3),
                "p95": round(float(np.percentile(dev, 95)), 3),
                "max": round(float(dev.max()), 3)},
            "median_court_px": med.round(2).tolist(),
            "median_court_geometry": court_validate.summary(
                court_validate.check(med, (W, H))),
        }
        results[tag]["_pts"] = pts
        results[tag]["_conf"] = conf
        results[tag]["_chks"] = chks
        results[tag]["_valid"] = valid
        r = results[tag]
        print(f"   geometry valid {r['geometry_valid_pct']:.1f}%   "
              f"mean conf {r['mean_confidence']:.3f}   "
              f"jitter median {r['temporal_jitter_px']['median_frame_to_frame']} px  "
              f"p95 {r['temporal_jitter_px']['p95_frame_to_frame']} px")
        print(f"   clip-median court: {r['median_court_geometry']}\n")
        del model
        torch.cuda.empty_cache()

    # agreement between the two independently-trained checkpoints
    if "primary" in results and "cross_check" in results:
        d = np.linalg.norm(results["primary"]["_pts"] -
                           results["cross_check"]["_pts"], axis=2)
        agree = {"median_px": round(float(np.median(d)), 2),
                 "p95_px": round(float(np.percentile(d, 95)), 2),
                 "max_px": round(float(d.max()), 2),
                 "note": "the two checkpoints were trained on DIFFERENT venues with no "
                         "shared frames, so agreement between them is weak independent "
                         "evidence â€” it is not accuracy"}
        print(f"cross-checkpoint agreement: median {agree['median_px']} px  "
              f"p95 {agree['p95_px']} px")
    else:
        agree = None

    # ---- camera motion, measured from the IMAGES, not from the model ---------
    # Inferring camera motion from predicted keypoints is circular: an unstable model
    # on a locked-off camera reads as violent panning. Phase correlation on the frames
    # themselves is independent of whether the court was found at all.
    shifts = []
    prev = None
    for f in frames:
        g = cv2.cvtColor(cv2.resize(f, (320, 180)), cv2.COLOR_BGR2GRAY).astype(np.float32)
        if prev is not None:
            (dx, dy), _ = cv2.phaseCorrelate(prev, g)
            shifts.append(np.hypot(dx, dy) * (W / 320.0))
        prev = g
    shifts = np.array(shifts) if shifts else np.zeros(1)
    cum = np.cumsum(shifts)

    # A percentile cannot see a cut. A highlights reel is static for 95% of its frames
    # and still changes camera three times; judging it on p95 alone reported "static"
    # and reused one calibration across a scene change, projecting a court from the
    # wrong shot. Cuts are therefore found explicitly, as isolated large shifts, and
    # each shot is calibrated on its own.
    cuts = [int(i) + 1 for i in np.where(shifts > CUT_SHIFT_PX)[0]]
    bounds = [0] + cuts + [n]
    shots = [(bounds[i], bounds[i + 1]) for i in range(len(bounds) - 1)
             if bounds[i + 1] - bounds[i] >= MIN_SHOT_FRAMES]
    if not shots:
        shots = [(0, n)]
    # drift within shots, ignoring the cut frames themselves
    within = np.concatenate([shifts[s:max(s, e - 1)] for s, e in shots]) \
        if len(shots) else shifts
    within = within if len(within) else shifts
    static = float(np.percentile(within, 95)) < 2.0
    motion = {
        "measured_by": "phase correlation between consecutive frames, independent of "
                       "the court model",
        "frame_to_frame_px_p50": round(float(np.median(shifts)), 3),
        "frame_to_frame_px_p95": round(float(np.percentile(shifts, 95)), 3),
        "frame_to_frame_px_max": round(float(shifts.max()), 3),
        "cumulative_drift_px": round(float(cum[-1]), 2),
        "cut_threshold_px": CUT_SHIFT_PX,
        "cuts_detected": len(cuts),
        "cut_frames": cuts[:50],
        "shots": [{"start": s, "end": e, "frames": e - s} for s, e in shots],
        "within_shot_px_p95": round(float(np.percentile(within, 95)), 3),
        "classification": ("static single shot" if static and len(shots) == 1 else
                           f"static camera, {len(shots)} shots" if static else
                           "moving (pan/tilt/zoom)"),
        "recalibration_required": (not static) or len(shots) > 1,
        "recalibrations_in_clip": max(len(shots) - 1, 0) if static else
                                  int((shifts > 2.0).sum()),
        "policy": "calibrate once per SHOT and reuse within it; a percentile over the "
                  "whole clip hides cuts, so shot boundaries are detected explicitly",
    }
    P = results["primary"]["_pts"]
    kp_step = (np.linalg.norm(np.diff(P, axis=0), axis=2).mean(axis=1)
               if n > 1 else np.zeros(1))
    motion["keypoint_movement_px_p95"] = round(float(np.percentile(kp_step, 95)), 2)
    motion["keypoint_movement_exceeds_camera_motion"] = bool(
        np.percentile(kp_step, 95) > 5 * max(np.percentile(shifts, 95), 0.1))
    print(f"camera: {motion['classification']}  "
          f"image shift p95 {motion['frame_to_frame_px_p95']} px  "
          f"keypoint movement p95 {motion['keypoint_movement_px_p95']} px")
    if motion["keypoint_movement_exceeds_camera_motion"]:
        print("   -> keypoints move far more than the image does: model instability, "
              "not camera motion")

    # temporal smoothing comparison
    pts = results["primary"]["_pts"]
    w = a.smooth_window
    smoothing = {}
    if n > w:
        ema, alpha = [pts[0]], 2.0 / (w + 1)
        for i in range(1, n):
            ema.append(alpha * pts[i] + (1 - alpha) * ema[-1])
        ema = np.array(ema)
        movmed = np.array([np.median(pts[max(0, i - w // 2):i + w // 2 + 1], axis=0)
                           for i in range(n)])
        for label, arr in (("raw", pts), ("ema", ema), ("moving_median", movmed)):
            s = np.linalg.norm(np.diff(arr, axis=0), axis=2)
            smoothing[label] = {"jitter_median_px": round(float(np.median(s)), 4),
                                "jitter_p95_px": round(float(np.percentile(s, 95)), 4)}
        smoothing["recommendation"] = (
            "clip-median (single court for the whole clip) â€” the camera is static, so "
            "any per-frame filter is solving a problem that does not exist"
            if static else "moving median, which rejects outlier frames without "
                           "lagging genuine camera motion the way EMA does")
        print("smoothing: " + "  ".join(
            f"{k} jitter p95 {v['jitter_p95_px']}" for k, v in smoothing.items()
            if isinstance(v, dict)))

    # ---- render ------------------------------------------------------------
    pr = results["primary"]
    # a frame counts only if it holds a court at all (geometry) AND the model is as
    # confident about it as it was on frames verified correct against ground truth
    frame_conf = np.median(pr["_conf"], axis=1)
    good = pr["_valid"] & (frame_conf >= CONF_FLOOR)

    # one calibration per shot, each judged on its own frames
    shot_cal = []
    for s, e in [(x["start"], x["end"]) for x in motion["shots"]]:
        g = good[s:e]
        if g.any():
            cal = np.median(pr["_pts"][s:e][g], axis=0)
            chk = court_validate.check(cal, (W, H))
            frac = float(g.mean())
        else:
            cal, chk, frac = None, court_validate.check(None, (W, H)), 0.0
        ok = bool(cal is not None and chk.ok and frac >= MIN_VALID_FRACTION)
        shot_cal.append({"start": s, "end": e, "frames": e - s,
                         "good_frame_fraction": round(frac, 4),
                         "geometry": court_validate.summary(chk),
                         "accepted": ok,
                         "court_px": None if cal is None else cal.round(2).tolist(),
                         "_cal": cal, "_chk": chk})
    n_ok = sum(1 for s in shot_cal if s["accepted"])
    print(f"\nshots: {len(shot_cal)}  calibrated {n_ok}  "
          f"fallback needed {len(shot_cal) - n_ok}")
    for i, s in enumerate(shot_cal):
        print(f"   shot {i} frames {s['start']}-{s['end']} "
              f"({s['frames']}): good {100*s['good_frame_fraction']:.1f}%  "
              f"{'ACCEPTED' if s['accepted'] else 'REJECTED'}  {s['geometry'][:60]}")

    med = (np.median(pr["_pts"][good], axis=0) if good.any()
           else np.array(pr["median_court_px"]))
    med_chk = court_validate.check(med, (W, H))

    # ---- clip-level acceptance ----------------------------------------------
    # The median of many bad predictions can itself be a plausible quad â€” on one clip
    # 1778 rejected frames produced a clip median that passed every geometric test.
    # A clip is therefore accepted only if the frames AGREE and are CONFIDENT and the
    # median is geometrically sound. Any one of the three alone is not evidence.
    good_frac = float(good.mean())
    geom_frac = float(pr["_valid"].mean())
    good_conf = float(np.median(frame_conf[good])) if good.any() else 0.0
    accept = {
        "median_quad_valid": bool(med_chk.ok),
        "geometry_valid_fraction": round(geom_frac, 4),
        "good_frame_fraction": round(good_frac, 4),
        "good_frame_fraction_required": MIN_VALID_FRACTION,
        "median_confidence_over_good_frames": round(good_conf, 4),
        "confidence_floor": CONF_FLOOR,
        "confidence_floor_origin": "lowest per-frame median keypoint confidence over "
                                   "LOSO held-out frames verified within 20 px of "
                                   "ground truth",
    }
    accept["accepted"] = bool(med_chk.ok and good_frac >= MIN_VALID_FRACTION)
    reasons = []
    if not med_chk.ok:
        reasons.append(f"clip-median quad rejected: {med_chk.reason}")
    if good_frac < MIN_VALID_FRACTION:
        reasons.append(
            f"only {100*good_frac:.1f}% of frames are both geometrically valid and "
            f"above the {CONF_FLOOR} confidence floor "
            f"(geometry alone: {100*geom_frac:.1f}%), need "
            f"{100*MIN_VALID_FRACTION:.0f}%")
    accept["reasons"] = reasons
    print(f"\nclip calibration: {'ACCEPTED' if accept['accepted'] else 'REJECTED'}")
    for r_ in reasons:
        print(f"   - {r_}")
    # per-frame lookup of which shot's calibration applies
    shot_of = np.zeros(n, dtype=int)
    for si, s in enumerate(shot_cal):
        shot_of[s["start"]:s["end"]] = si

    def render(idx, f):
        s = shot_cal[shot_of[idx]]
        if s["accepted"]:
            return draw(f, s["_cal"], pr["_conf"][idx], s["_chk"], homography(s["_cal"]),
                        f"shot {shot_of[idx]} calibration reused "
                        f"(frames {s['start']}-{s['end']})", True)
        return draw(f, pr["_pts"][idx], pr["_conf"][idx], pr["_chks"][idx], None,
                    f"manual calibration required: shot {shot_of[idx]} has only "
                    f"{100*s['good_frame_fraction']:.0f}% good frames", False)

    vw = cv2.VideoWriter(os.path.join(outdir, "annotated.mp4"),
                         cv2.VideoWriter_fourcc(*"mp4v"), fps / a.stride, (W, H))
    for i, f in enumerate(frames):
        vw.write(render(i, f))
    vw.release()
    marks = {"first": 0, "mid": n // 2, "last": n - 1}
    for si, s in enumerate(shot_cal):
        marks[f"shot{si}"] = (s["start"] + s["end"]) // 2
    for k, idx in marks.items():
        cv2.imwrite(os.path.join(outdir, f"frame_{k}.jpg"),
                    render(int(idx), frames[int(idx)]))

    doc = {"evaluation_type": "QUALITATIVE UNSEEN-VIDEO EVALUATION",
           "no_ground_truth": True,
           "warning": "no accuracy figure is reported: this clip has no annotations. "
                      "Confidence and self-consistency are not accuracy.",
           "video": os.path.abspath(a.video), "resolution": [W, H], "fps": fps,
           "frames_processed": n, "stride": a.stride,
           "court_template_m": {"width": CD.COURT_WIDTH_M,
                                "length": CD.COURT_LENGTH_M,
                                "origin": "net x left sideline"},
           "camera_motion": motion, "temporal_smoothing": smoothing,
           "cross_checkpoint_agreement": agree,
           "clip_acceptance": accept,
           "shot_calibrations": [{k: v for k, v in s.items()
                                  if not k.startswith("_")} for s in shot_cal],
           "shots_calibrated": n_ok, "shots_total": len(shot_cal),
           "manual_fallback_required": n_ok < len(shot_cal),
           "fallback_rate": round(1.0 - n_ok / max(len(shot_cal), 1), 4),
           "fallback_command": (
               f'.venv-gui\\Scripts\\python.exe calibrate.py "{a.video}" '
               f'--template half') if not accept["accepted"] else None,
           "runs": {k: {kk: vv for kk, vv in v.items() if not kk.startswith("_")}
                    for k, v in results.items()}}
    with open(os.path.join(outdir, "video_results.json"), "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1)
    print(f"\nmanual fallback required: {doc['manual_fallback_required']}")
    print(f"-> {os.path.join(outdir, 'annotated.mp4')}")
    print(f"-> {os.path.join(outdir, 'video_results.json')}")


if __name__ == "__main__":
    main()
