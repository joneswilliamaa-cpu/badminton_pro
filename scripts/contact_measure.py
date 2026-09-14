"""
STEP 4 / STEP 7 for MULTI_FRAME_CONTACT_CANDIDATE_DETECTION: measure the real data BEFORE
defining any threshold, then select thresholds by rules declared in this file.

WHY THIS SCRIPT EXISTS, AND WHAT IT REFUSES TO DO
    Every number this layer uses has to come from a measured distribution on this footage.
    So the selection RULES below are written down first, in code, and the values they produce
    are whatever the data says - including when that is inconvenient. The rules are declared
    before any percentile is read, and the output records the rule text next to the value it
    produced so the provenance cannot be lost.

    It CANNOT measure contact accuracy. There is no contact/hit ground truth in this
    repository, so precision, recall, F1 and AP are not computed and not reported. What is
    measurable here is the SHAPE OF THE DATA and the BEHAVIOUR OF THE GENERATOR: displacement,
    speed, direction change, detection gaps, shuttle-racket distance, containment, relative
    motion, candidate frequency and candidate spacing.

LEAKAGE CONTROL
    Clips are split DEVELOPMENT / VALIDATION / FROZEN TEST, clip-disjoint, and the split is
    declared below before anything is measured. Selection reads DEVELOPMENT only. VALIDATION
    is reported for stability, never for selection. The FROZEN TEST is not touched by this
    script at all - `scripts/eval_contact_detection.py --frozen` opens it exactly once, after
    the lock is written.

    Because there are no contact labels, "validation" can only check that the measured
    distributions and the candidate rate are STABLE across unseen clips. It cannot check that
    a candidate is correct, and this script says so in its own output.

    python scripts/contact_measure.py
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
from typing import Dict, List, Optional, Sequence

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from src.components.contact_detection import (ContactDetector,          # noqa: E402
                                              POLICY_VERSION,
                                              CONTACT_EVENT_STATUSES,
                                              CONTACT_POSITIVE_STATUSES,
                                              _side_steps, Observation,
                                              extract_window_features)
from src.components.shuttle_validity import (centre, containment, diag,   # noqa: E402
                                             gap_to_box, match_racket, valid_box)

CAPTURE = os.path.join(HERE, "outputs", "shuttle_association", "capture")
OUT_DIR = os.path.join(HERE, "outputs", "contact_detection", "measurement")
MODEL_PATH = os.path.join(HERE, "CONTACT_DETECTION_MODEL.json")

# ============================================================ THE SPLIT, DECLARED FIRST
# Clip-disjoint, and balanced so that EVERY split contains both broadcast 1080p and 720p
# footage. That balance is not cosmetic: every quantity the policy reads is normalised by a
# racket diagonal, a frame diagonal or is an angle, and a split with only one resolution
# would make it impossible to tell a working normalisation from a lucky one.
SPLIT = {
    "development": ["video2_edwin", "video1_kff"],
    "validation": ["video4_allindia", "video3_usopen"],
    "frozen_test": ["video5_lindan", "video21_amateur", "night_portrait"],
}

# ==================================================== THE SELECTION RULES, DECLARED FIRST
# Each rule names the quantity, the statistic, the split it is computed on and its bounds.
# No rule consults a contact label, because none exists. No rule consults the frozen test.
RULES = {
    "pre_frames/post_frames": {
        "rule": "smallest window w in [2, 8] such that at least 80% of DEVELOPMENT shuttle "
                "detections have at least one further shuttle detection within w processed "
                "frames on BOTH sides; the brief's design target of 3 is preferred when it "
                "qualifies",
        "split": "development",
        "why": "the window has to be wide enough that an ordinary detector miss does not "
               "destroy a side, and no wider - every extra frame smears the event timing "
               "and increases latency",
    },
    "max_gap_frames": {
        "rule": "p90 of the number of MISSING processed frames between consecutive shuttle "
                "detections on DEVELOPMENT, floored, clamped to [0, 5]",
        "split": "development",
        "why": "this is a TOLERANCE, so it needs an upper percentile: 'how wide a gap must "
               "be admitted to keep 90% of consecutive detection pairs usable as a velocity "
               "estimate'",
        "respecified_once": {
            "original_rule": "p75, chosen to mirror the shipped shuttle temporal filter's "
                             "own gap parameter",
            "original_result": 0,
            "why_respecified": "p75 of the measured gap distribution is 0 on every clip - "
                               "shuttle detections are usually adjacent - so the p75 rule "
                               "produced a tolerance of ZERO, under which any single "
                               "detector miss destroys a trajectory side. Measured "
                               "consequence: trajectory evidence was available on only "
                               "23.4% and 15.9% of development windows. p75 describes the "
                               "TYPICAL gap; a tolerance needs the tail. The statistic was "
                               "changed once, the change is recorded here, and no contact "
                               "label was consulted because none exists.",
            "iterations": 1,
        },
    },
    "proximity.threshold": {
        "rule": "p25 of gap_over_racket_diagonal over ALL DEVELOPMENT windows that contain "
                "any racket detection - 'the closest quarter of measured shuttle-racket "
                "configurations' - rounded to 3 dp and clamped to [0, 5]",
        "split": "development",
        "why": "a contact candidate requires the shuttle to be in the racket's immediate "
               "neighbourhood, and on this footage 'immediate neighbourhood' is defined by "
               "the closest quartile of the configurations the detectors actually produce. "
               "The racket diagonal is the only scale-free unit available at the racket, so "
               "the same number means the same thing on 720p and 1080p.",
        "respecified_once": {
            "original_rule": "p90 of gap_over_racket_diagonal over the subpopulation with "
                             "NON-ZERO containment in a racket box",
            "original_result": 0.004,
            "why_respecified": "the rule was degenerate BY CONSTRUCTION. Its reference "
                               "population - windows whose shuttle box already overlaps a "
                               "racket box - is a strict SUBSET of the population the "
                               "threshold is meant to select, so it could only ever return "
                               "the gap of already-overlapping boxes. Measured: a shuttle "
                               "box is roughly 10x smaller than a racket box, so partial "
                               "overlap with the shuttle CENTRE outside the racket box is "
                               "rare, and p90 of that population is 0.004 racket diagonals "
                               "- effectively 'the centre is inside the racket'. That is "
                               "the same geometry the known racket-head confounder produces, "
                               "so the trigger would have admitted almost exclusively the "
                               "confounder population. The reference was widened to all "
                               "near-racket windows and the statistic changed from an upper "
                               "to a lower quartile, which is what a proximity TOLERANCE "
                               "needs. No contact label was consulted, because none exists.",
            "iterations": 1,
        },
    },
    "trajectory.direction_change_threshold": {
        "rule": "p95 of direction_change_deg over ALL measurable DEVELOPMENT windows, "
                "regardless of proximity, rounded to 1 dp",
        "split": "development",
        "why": "a candidate must be UNUSUAL against ordinary shuttle flight on this "
               "footage. Taking the percentile over all windows rather than over near-racket "
               "windows keeps the reference distribution independent of the trigger it is "
               "combined with",
    },
    "trajectory.speed_change_threshold": {
        "rule": "p95 of speed_change_symmetric = |post-pre|/(post+pre) over ALL measurable "
                "DEVELOPMENT windows, rounded to 3 dp",
        "split": "development",
        "why": "same reasoning as the direction threshold, and the symmetric form is used "
               "because a drop shot slows the shuttle while a clear speeds it up - a "
               "candidate layer must be agnostic to which",
    },
    "confounder_guard.containment_min": {
        "rule": "p75 of containment over the DEVELOPMENT subpopulation with containment > 0, "
                "rounded to 3 dp",
        "split": "development",
        "why": "the guard must only fire where the geometry is actually the known "
               "racket-head signature, which is high containment - not merely nearby",
    },
    "confounder_guard.max_relative_motion_norm": {
        "rule": "p10 of relative_motion_over_window_norm over DEVELOPMENT windows whose "
                "containment >= the selected containment_min, rounded to 3 dp",
        "split": "development",
        "why": "'the most glued tenth' of high-containment detections. A detection that "
               "holds its position ON a racket across the whole window is not behaving like "
               "a shuttle, and p10 keeps the guard narrow so it cannot become a general "
               "rejector",
    },
    "dedup.window_frames": {
        "rule": "pre_frames + post_frames - the largest spacing at which two candidate "
                "windows still SHARE an observation - verified against the measured spacing "
                "distribution on DEVELOPMENT",
        "split": "development (verification)",
        "why": "two candidate windows can only be reports of the same physical event if "
               "their windows overlap; beyond that they share no observation and are, by "
               "construction, evidence about different frames. So the window is DERIVED from "
               "the measured window size rather than picked, and the measurement's job is to "
               "confirm that intra-incident spacings really do fall at or below it",
        "respecified_once": {
            "original_rule": "p90 of the spacing between consecutive candidate windows, "
                             "clamped to [1, 30]",
            "original_result": 30,
            "why_respecified": "the measured spacing distribution is strongly BIMODAL - "
                               "p25 = 1, p50 = 4, p75 = 50.5, p90 = 223.5 frames - because "
                               "it pools intra-incident spacing with the long quiet "
                               "intervals BETWEEN incidents. A high percentile of a pooled "
                               "bimodal distribution therefore lands in the wrong mode and "
                               "produced a 30-frame (1 s) window that would merge distinct "
                               "contacts, which the brief explicitly forbids. The "
                               "replacement is structural and is checked against the same "
                               "measurement.",
            "iterations": 1,
        },
    },
    "dedup.max_group_frames": {
        "rule": "p99 of grouped-run length in frames on DEVELOPMENT at the selected dedup "
                "window, doubled as headroom, clamped to [8, 256]",
        "split": "development",
        "why": "a memory bound AND a semantic one - a run longer than this is not one "
               "contact - and it directly sets the worst-case emission latency, so it is "
               "measured rather than guessed",
    },
}


# --------------------------------------------------------------------------- corpus io
def load_clip(name: str) -> List[dict]:
    path = os.path.join(CAPTURE, f"{name}.jsonl")
    out = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                out.append(json.loads(line))
    return out


def load_manifest() -> dict:
    with open(os.path.join(CAPTURE, "manifest.json"), encoding="utf-8") as f:
        return json.load(f)


def pct(values: Sequence[float], qs=(0, 5, 10, 25, 50, 75, 90, 95, 99, 100)) -> dict:
    a = np.asarray([v for v in values if v is not None and math.isfinite(float(v))],
                   dtype=float)
    if not a.size:
        return {"n": 0}
    out = {"n": int(a.size), "mean": round(float(a.mean()), 4)}
    for q in qs:
        out[f"p{q}"] = round(float(np.percentile(a, q)), 4)
    return out


# ================================================================== raw sequence measures
def clip_observations(records: Sequence[dict], frame_wh) -> List[Observation]:
    """
    The capture JSONL replayed as the exact Observation stream production would build.

    Read-only, and it reads only PRODUCTION fields - `shuttle`, `rackets`, `diagnostics`,
    `shot`. The capture was made with `racket_association.enabled` overridden to true (see
    its own manifest); that override is deliberately NOT consumed here, so the measurement
    describes the shipped configuration.
    """
    from src.components.contact_detection import classify_observation
    obs = []
    last_fi = last_ts = None
    for rec in records:
        fi, ts = int(rec["frame_index"]), float(rec["timestamp_seconds"])
        seq_ok = (last_fi is None or (fi > last_fi and ts > last_ts))
        state = classify_observation(
            rec.get("shuttle"),
            (rec.get("diagnostics") or {}).get("shuttle_status", "ok"),
            False, seq_ok)
        boxes = tuple(tuple(float(v) for v in d["bbox"])
                      for d in (rec.get("rackets") or [])
                      if isinstance(d, dict) and valid_box(d.get("bbox")))
        sb = sconf = None
        if state == "DETECTED":
            sb = tuple(float(v) for v in rec["shuttle"]["bbox"])
            c = rec["shuttle"].get("confidence")
            sconf = float(c) if c is not None else None
        obs.append(Observation(frame_index=fi, timestamp=ts, state=state,
                               shuttle_bbox=sb, shuttle_confidence=sconf,
                               racket_bboxes=boxes,
                               shot_id=(rec.get("shot") or {}).get("shot_id", 0)))
        last_fi, last_ts = fi, ts
    return obs


def measure_sequence(obs: Sequence[Observation], frame_wh) -> dict:
    """
    Measurements 1, 2, 5, 6, 7 of STEP 4, taken straight off the observation stream and
    INDEPENDENT of any window size or threshold.

    Gaps are counted in PROCESSED OBSERVATIONS, not frame-index deltas, so the numbers are
    correct under `runtime.stride > 1`.
    """
    fdiag = math.hypot(float(frame_wh[0]), float(frame_wh[1]))
    disp_px, disp_norm, gaps, speeds_pps = [], [], [], []
    gaps_px, gaps_racket, gaps_frame, conts, ious_area = [], [], [], [], []
    n_det = n_frames = 0
    det_positions = [i for i, o in enumerate(obs) if o.usable]

    for a, b in zip(det_positions, det_positions[1:]):
        steps = b - a
        gaps.append(steps - 1)
        ca, cb = centre(obs[a].shuttle_bbox), centre(obs[b].shuttle_bbox)
        d = math.hypot(cb[0] - ca[0], cb[1] - ca[1])
        disp_px.append(d / steps)
        disp_norm.append((d / steps) / fdiag)
        dt = obs[b].timestamp - obs[a].timestamp
        if dt > 1e-9:
            speeds_pps.append(d / dt)

    for i, o in enumerate(obs):
        n_frames += 1
        if not o.usable:
            continue
        n_det += 1
        if not o.racket_bboxes:
            continue
        sc = centre(o.shuttle_bbox)
        best = None
        for rb in o.racket_bboxes:
            rd = diag(rb)
            if rd <= 0:
                continue
            g = gap_to_box(sc, rb)
            key = g / rd
            if best is None or key < best[0]:
                best = (key, g, rd, containment(o.shuttle_bbox, rb))
        if best is None:
            continue
        key, g, rd, cont = best
        gaps_px.append(g)
        gaps_racket.append(key)
        gaps_frame.append(g / fdiag)
        conts.append(cont)

    return {
        "frames": n_frames,
        "shuttle_detections": n_det,
        "detection_rate": round(n_det / max(n_frames, 1), 4),
        "frame_diagonal_px": round(fdiag, 2),
        "displacement_px_per_frame": pct(disp_px),
        "displacement_over_frame_diagonal": pct(disp_norm),
        "speed_px_per_second": pct(speeds_pps),
        "detection_gap_missing_frames": pct(gaps),
        "shuttle_racket_gap_px": pct(gaps_px),
        "shuttle_racket_gap_over_racket_diagonal": pct(gaps_racket),
        "shuttle_racket_gap_over_frame_diagonal": pct(gaps_frame),
        "containment_in_racket": pct(conts),
        "containment_positive_count": int(sum(1 for c in conts if c > 0.0)),
        "containment_positive_share_of_detections": round(
            sum(1 for c in conts if c > 0.0) / max(n_det, 1), 4),
        "centre_inside_racket_count": int(sum(1 for g in gaps_racket if g == 0.0)),
    }


def measure_windows(obs: Sequence[Observation], frame_wh, pre: int, post: int,
                    max_gap: int, proximity_window: int) -> dict:
    """
    Measurements 3, 4 and the confounder-guard inputs, over every window the generator would
    actually evaluate. Threshold-free: it records what the features ARE, not what they pass.
    """
    dirs, spd_sym, spd_ratio, rel_motion = [], [], [], []
    gaps_racket, conts = [], []
    cont_positive = []
    # PAIRED (gap, containment) per window. Kept as pairs rather than two independent lists
    # because RULE C needs the gaps OF the overlapping population, and reconstructing
    # containment from the gap would make the rule circular - which it silently was in the
    # first version of this harness, collapsing the population to gap == 0 and producing a
    # proximity threshold of exactly 0.0.
    gap_cont_pairs = []
    need = pre + 1 + post
    n_windows = n_traj = n_prox = n_relmot = 0
    near_zero_steps = 0
    step_count = 0
    for start in range(0, max(0, len(obs) - need + 1)):
        win = list(obs[start:start + need])
        # a window may never straddle a shot boundary: across a cut the camera changed
        if len({o.shot_id for o in win}) != 1:
            continue
        n_windows += 1
        f = extract_window_features(win, pre, frame_wh, pre, post, max_gap,
                                    proximity_window)
        if f.trajectory_available:
            n_traj += 1
            if f.direction_change_deg is not None:
                dirs.append(f.direction_change_deg)
            if f.speed_change_symmetric is not None:
                spd_sym.append(f.speed_change_symmetric)
            if f.speed_change_ratio is not None:
                spd_ratio.append(f.speed_change_ratio)
        if f.speed_pre_px_per_frame is not None:
            step_count += 1
            if (f.speed_pre_px_per_frame < 0.5
                    and (f.speed_post_px_per_frame or 0.0) < 0.5):
                near_zero_steps += 1
        if f.proximity_available:
            n_prox += 1
            gaps_racket.append(f.gap_over_racket_diagonal)
            conts.append(f.containment)
            gap_cont_pairs.append((f.gap_over_racket_diagonal, f.containment))
            if f.containment is not None and f.containment > 0.0:
                cont_positive.append(f.containment)
        if f.relative_motion_available:
            n_relmot += 1
            rel_motion.append(f.relative_motion_over_window_norm)
    return {
        "near_stationary_windows": near_zero_steps,
        "measurable_speed_windows": step_count,
        "near_stationary_share": round(near_zero_steps / max(step_count, 1), 4),
        "windows_evaluated": n_windows,
        "windows_with_trajectory": n_traj,
        "windows_with_proximity": n_prox,
        "windows_with_relative_motion": n_relmot,
        "trajectory_availability": round(n_traj / max(n_windows, 1), 4),
        "direction_change_deg": pct(dirs),
        "speed_change_symmetric": pct(spd_sym),
        "speed_change_ratio": pct(spd_ratio),
        "window_gap_over_racket_diagonal": pct(gaps_racket),
        "window_containment": pct(conts),
        "window_containment_positive": pct(cont_positive),
        "relative_motion_over_window_norm": pct(rel_motion),
        "_pools": {"direction_change_deg": dirs, "speed_change_symmetric": spd_sym,
                   "gap_over_racket_diagonal": gaps_racket,
                   "containment_positive": cont_positive,
                   "gap_containment_pairs": gap_cont_pairs},
    }


def measure_relative_motion_at_containment(obs: Sequence[Observation], frame_wh, pre: int,
                                           post: int, max_gap: int, proximity_window: int,
                                           containment_min: float) -> List[float]:
    """Relative motion restricted to HIGH-containment windows - the guard's own population."""
    out = []
    need = pre + 1 + post
    for start in range(0, max(0, len(obs) - need + 1)):
        win = list(obs[start:start + need])
        if len({o.shot_id for o in win}) != 1:
            continue
        f = extract_window_features(win, pre, frame_wh, pre, post, max_gap,
                                    proximity_window)
        if (f.relative_motion_available and f.containment is not None
                and f.containment >= containment_min):
            out.append(f.relative_motion_over_window_norm)
    return out


def measure_two_sided_observability(obs: Sequence[Observation], max_w: int = 8) -> dict:
    """
    RULE A's input: for each window size w, the share of shuttle detections that have at
    least one further detection within w processed frames on BOTH sides.

    This is what decides how wide the window has to be. It is a property of the DETECTOR's
    continuity and nothing else - no threshold, no trajectory, no racket.
    """
    det = [i for i, o in enumerate(obs) if o.usable]
    det_set = set(det)
    n = len(obs)
    out = {}
    for w in range(1, max_w + 1):
        ok = 0
        for i in det:
            back = any((i - k) in det_set for k in range(1, w + 1) if i - k >= 0)
            fwd = any((i + k) in det_set for k in range(1, w + 1) if i + k < n)
            if back and fwd:
                ok += 1
        out[str(w)] = {"detections": len(det), "two_sided": ok,
                       "share": round(ok / max(len(det), 1), 4)}
    return out


# ============================================================= candidate rate + spacing
def run_generator(obs: Sequence[Observation], frame_wh, cfg: dict, video_id: str) -> dict:
    """
    Replay a clip through the REAL `ContactDetector` - the same class production uses, with
    the same policy object. Nothing here reimplements the rule.
    """
    det = ContactDetector(cfg, video_id=video_id, frame_wh=frame_wh)
    published = []
    candidate_window_frames = []
    prev_shot = None
    for o in obs:
        is_cut = prev_shot is not None and o.shot_id != prev_shot
        prev_shot = o.shot_id
        rec = det.observe(frame_index=o.frame_index, timestamp=o.timestamp,
                          shuttle=(None if o.shuttle_bbox is None else
                                   {"bbox": list(o.shuttle_bbox),
                                    "confidence": o.shuttle_confidence}),
                          rackets=[{"bbox": list(b), "confidence": 0.5}
                                   for b in o.racket_bboxes],
                          shuttle_status=("failed" if o.state == "COMPONENT_FAILED"
                                          else "ok"),
                          shot_id=o.shot_id, is_shot_boundary=bool(is_cut))
        if rec["status"] != "NONE":
            published.append(rec)
    flushed = det.flush()
    st = det.stats()
    # spacing between consecutive CANDIDATE WINDOWS (pre-deduplication), which is what RULE F
    # needs: the window statuses are counted by the detector, but their frame indices are
    # not published, so they are recomputed here from the same features.
    return {"stats": st, "published": published, "flushed": flushed}


def candidate_window_frames(obs: Sequence[Observation], frame_wh, cfg: dict) -> List[int]:
    """
    The frame index of every window the policy would call a candidate, BEFORE grouping.

    RULE F needs the spacing of these, and the detector deliberately does not publish
    per-window frame indices (it publishes de-duplicated events), so they are recomputed here
    through the SAME policy object rather than a copy of the rule.
    """
    from src.components.contact_detection import ContactPolicy
    pol = ContactPolicy(cfg)
    pre, post = int(pol.pre_frames), int(pol.post_frames)
    need = pre + 1 + post
    out = []
    for start in range(0, max(0, len(obs) - need + 1)):
        win = list(obs[start:start + need])
        if len({o.shot_id for o in win}) != 1:
            continue
        f = extract_window_features(win, pre, frame_wh, pre, post,
                                    int(pol.max_gap_frames),
                                    int(pol.proximity_window_frames))
        status, _reasons, _score = pol.decide(f)
        if status in CONTACT_EVENT_STATUSES:
            out.append(int(win[pre].frame_index))
    return out


def group_runs(frames: Sequence[int], window: int) -> List[List[int]]:
    runs: List[List[int]] = []
    for fi in frames:
        if runs and (fi - runs[-1][-1]) <= window:
            runs[-1].append(fi)
        else:
            runs.append([fi])
    return runs


# ======================================================================= the measurement
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", default=OUT_DIR)
    ap.add_argument("--write-model", action="store_true",
                    help="write CONTACT_DETECTION_MODEL.json (the selection lock)")
    a = ap.parse_args()
    os.makedirs(a.out_dir, exist_ok=True)

    man = load_manifest()["per_clip"]
    clips = {}
    for split, names in SPLIT.items():
        for name in names:
            recs = load_clip(name)
            wh = (man[name]["width"], man[name]["height"])
            clips[name] = {"split": split, "records": recs, "frame_wh": wh,
                           "fps": man[name]["fps"],
                           "description": man[name]["description"],
                           "obs": clip_observations(recs, wh)}

    report = {
        "what_this_measures": "the shape of the real data and the behaviour of the candidate "
                              "generator, on the production configuration's own output",
        "what_this_cannot_measure": "contact accuracy. There is no contact/hit ground truth "
                                    "in this repository, so precision, recall, F1 and AP "
                                    "are NOT computed and NOT reported",
        "contact_accuracy": "NOT_MEASURED",
        "policy_version": POLICY_VERSION,
        "split": SPLIT,
        "split_is_clip_disjoint": True,
        "selection_rules_declared_before_measurement": RULES,
        "frozen_test_touched_by_this_script": False,
        "clips": {},
    }

    # ---- 1. raw sequence measures, per clip
    for name, c in clips.items():
        report["clips"][name] = {
            "split": c["split"], "description": c["description"],
            "width": c["frame_wh"][0], "height": c["frame_wh"][1], "fps": c["fps"],
            "resolution_class": _resolution_class(c["frame_wh"]),
            "sequence": measure_sequence(c["obs"], c["frame_wh"]),
            "two_sided_observability": measure_two_sided_observability(c["obs"]),
        }

    dev = [n for n, c in clips.items() if c["split"] == "development"]
    val = [n for n, c in clips.items() if c["split"] == "validation"]

    # ---- 2. RULE A: the window
    chosen_w, obs_table = _select_window(clips, dev)
    report["rule_A_window"] = {
        "rule": RULES["pre_frames/post_frames"]["rule"],
        "development_two_sided_observability": obs_table,
        "selected_pre_frames": chosen_w, "selected_post_frames": chosen_w,
        "design_target_was_3": True,
        "selected_equals_design_target": chosen_w == 3,
    }

    # ---- 3. RULE B: max_gap_frames
    dev_gaps = []
    for n in dev:
        o = clips[n]["obs"]
        det = [i for i, x in enumerate(o) if x.usable]
        dev_gaps.extend((b - a - 1) for a, b in zip(det, det[1:]))
    arr = np.asarray(dev_gaps, float)
    p75 = float(np.percentile(arr, 75)) if dev_gaps else 0.0
    p90 = float(np.percentile(arr, 90)) if dev_gaps else 0.0
    max_gap = int(max(0, min(5, math.floor(p90))))
    report["rule_B_max_gap"] = {
        "rule": RULES["max_gap_frames"]["rule"],
        "respecified_once": RULES["max_gap_frames"]["respecified_once"],
        "development_gap_distribution": pct(dev_gaps),
        "p75_raw_the_rejected_original_statistic": round(p75, 4),
        "p90_raw": round(p90, 4),
        "selected_max_gap_frames": max_gap,
    }

    # ---- 4. window-level distributions with the selected window, per clip
    pools: Dict[str, Dict[str, List[float]]] = {}
    for name, c in clips.items():
        w = measure_windows(c["obs"], c["frame_wh"], chosen_w, chosen_w, max_gap, 1)
        pools[name] = w.pop("_pools")
        report["clips"][name]["windows"] = w

    def dev_pool(key: str) -> List[float]:
        out: List[float] = []
        for n in dev:
            out.extend(pools[n][key])
        return out

    # ---- 5. RULE C: the proximity trigger
    cont_pos_gaps, all_gaps = [], []
    for n in dev:
        for g, cont in pools[n]["gap_containment_pairs"]:
            if g is None:
                continue
            all_gaps.append(g)
            if cont is not None and cont > 0.0:
                cont_pos_gaps.append(g)
    prox_thr = _clamped_percentile(all_gaps, 25, 0.0, 5.0, 3)
    rejected_prox = _clamped_percentile(cont_pos_gaps, 90, 0.0, 5.0, 3)
    report["rule_C_proximity"] = {
        "rule": RULES["proximity.threshold"]["rule"],
        "respecified_once": RULES["proximity.threshold"]["respecified_once"],
        "development_all_near_racket_windows": pct(all_gaps),
        "development_overlapping_population_the_rejected_reference": pct(cont_pos_gaps),
        "rejected_original_result": rejected_prox,
        "overlapping_share_of_near_racket_windows": round(
            len(cont_pos_gaps) / max(len(all_gaps), 1), 4),
        "selected_proximity_threshold_racket_diagonals": prox_thr,
        "share_of_near_racket_windows_admitted": round(
            sum(1 for g in all_gaps if g <= prox_thr) / max(len(all_gaps), 1), 4),
        "note": "gap and containment are carried through as PAIRS from the feature "
                "extractor. An earlier version of this harness reconstructed containment "
                "from the gap, which made the reference population exactly the gap == 0 set; "
                "that circularity is gone and the rejected reference is reported above so "
                "the respecification stays auditable.",
    }

    # ---- 6. RULES D + E: the trajectory thresholds
    dirs = dev_pool("direction_change_deg")
    spds = dev_pool("speed_change_symmetric")
    dir_thr = _clamped_percentile(dirs, 95, 0.0, 180.0, 1)
    spd_thr = _clamped_percentile(spds, 95, 0.0, 1.0, 3)
    report["rule_D_direction"] = {
        "rule": RULES["trajectory.direction_change_threshold"]["rule"],
        "development_distribution": pct(dirs),
        "selected_direction_change_threshold_deg": dir_thr,
    }
    report["rule_E_speed"] = {
        "rule": RULES["trajectory.speed_change_threshold"]["rule"],
        "development_distribution": pct(spds),
        "selected_speed_change_threshold": spd_thr,
    }

    # ---- 7. RULE H: the confounder guard
    cont_pos = dev_pool("containment_positive")
    cont_min = _clamped_percentile(cont_pos, 75, 0.0, 1.0, 3)
    rel_high = []
    for n in dev:
        rel_high.extend(measure_relative_motion_at_containment(
            clips[n]["obs"], clips[n]["frame_wh"], chosen_w, chosen_w, max_gap, 1,
            cont_min))
    rel_max = _clamped_percentile(rel_high, 10, 0.0, 100.0, 3)
    report["rule_H_confounder_guard"] = {
        "containment_rule": RULES["confounder_guard.containment_min"]["rule"],
        "relative_motion_rule": RULES["confounder_guard.max_relative_motion_norm"]["rule"],
        "development_containment_positive": pct(cont_pos),
        "selected_containment_min": cont_min,
        "development_relative_motion_at_high_containment": pct(rel_high),
        "selected_max_relative_motion_norm": rel_max,
    }

    # ---- 8. RULE F + G: de-duplication, measured on the generator's own output
    partial = {
        "enabled": True, "mode": "experimental", "action": "observe",
        "policy_version": POLICY_VERSION,
        "pre_frames": chosen_w, "post_frames": chosen_w, "max_gap_frames": max_gap,
        "reset_gap_frames": 30, "proximity_window_frames": 1,
        "direction_change_threshold": dir_thr, "speed_change_threshold": spd_thr,
        "proximity_threshold": prox_thr,
        # a placeholder ONLY for measuring spacing; the measured value replaces it below and
        # the spacing measurement does not depend on it
        "dedup_window_frames": 1, "max_group_frames": 100000,
        "use_confounder_guard": True, "confounder_containment_min": cont_min,
        "confounder_max_relative_motion_norm": rel_max,
    }
    dev_cand: Dict[str, List[int]] = {}
    spacing: List[int] = []
    for n in dev:
        frames = candidate_window_frames(clips[n]["obs"], clips[n]["frame_wh"], partial)
        dev_cand[n] = frames
        spacing.extend(b - a for a, b in zip(frames, frames[1:]))
    # STRUCTURAL: the largest spacing at which two candidate windows still share an
    # observation. Verified, not assumed - the share of measured spacings at or below it is
    # reported next to it, and the spacing distribution's bimodality is what makes a
    # percentile rule the wrong tool here.
    dedup_w = chosen_w + chosen_w
    at_or_below = sum(1 for s in spacing if s <= dedup_w)
    runs_len = []
    for n in dev:
        for run in group_runs(dev_cand[n], dedup_w):
            runs_len.append(run[-1] - run[0] + 1)
    cap = int(max(8, min(256, math.ceil(
        2 * (float(np.percentile(np.asarray(runs_len, float), 99)) if runs_len else 4)))))
    report["rule_F_dedup"] = {
        "rule": RULES["dedup.window_frames"]["rule"],
        "respecified_once": RULES["dedup.window_frames"]["respecified_once"],
        "development_candidate_window_spacing_frames": pct(spacing),
        "development_candidate_windows_per_clip": {n: len(v) for n, v in dev_cand.items()},
        "selected_dedup_window_frames": dedup_w,
        "derivation": f"pre_frames {chosen_w} + post_frames {chosen_w}",
        "measured_spacings_at_or_below_the_window": at_or_below,
        "measured_spacings_total": len(spacing),
        "share_at_or_below": round(at_or_below / max(len(spacing), 1), 4),
        "verification_note": "the spacing distribution is bimodal: a run of candidate "
                             "windows reporting ONE incident spaces at 1-4 frames, while "
                             "distinct incidents are separated by tens to hundreds of "
                             "frames. The structural window sits between the two modes, "
                             "which is what the share above checks.",
    }
    report["rule_G_group_cap"] = {
        "rule": RULES["dedup.max_group_frames"]["rule"],
        "development_group_run_length_frames": pct(runs_len),
        "development_groups": len(runs_len),
        "selected_max_group_frames": cap,
    }

    selected = dict(partial)
    selected["dedup_window_frames"] = dedup_w
    selected["max_group_frames"] = cap

    # ---- 9. candidate frequency, per clip, at the selected operating point
    for name, c in clips.items():
        if c["split"] == "frozen_test":
            report["clips"][name]["generator"] = "NOT_RUN_FROZEN_TEST_RESERVED"
            continue
        got = run_generator(c["obs"], c["frame_wh"], selected, name)
        st = got["stats"]
        minutes = len(c["obs"]) / max(float(c["fps"]), 1e-9) / 60.0
        report["clips"][name]["generator"] = {
            "frames": st["frames_seen"],
            "minutes": round(minutes, 3),
            "windows_evaluated": st["windows_evaluated"],
            "window_status_counts": st["window_status_counts"],
            "events_emitted": st["events_emitted"],
            "published_status_counts": st["published_status_counts"],
            "events_per_minute": round(st["events_emitted"] / max(minutes, 1e-9), 3),
            "positive_events": sum(v for k, v in st["published_status_counts"].items()
                                   if k in CONTACT_POSITIVE_STATUSES),
            "flushed_events": len(got["flushed"]),
            "groups_dropped_on_reset": st["groups_dropped_on_reset"],
            "groups_truncated": st["groups_truncated"],
            "max_observed_latency_frames": st["max_observed_latency_frames"],
            "starved_terms": st["starved_terms"],
            "terms_reached": st["terms_reached"],
            "evidence_available": st["evidence_available"],
            "duplicate_event_ids": _duplicate_ids(got["published"]),
            "event_frames": [r["frame_index"] for r in got["published"]],
        }

    # ---- 10. stability across the split, and across resolution. This is the ONLY thing
    # validation can check without labels, and the report says so.
    report["stability"] = _stability(report, dev, val)
    report["selected_operating_point"] = selected
    report["what_validation_checked"] = (
        "that the measured distributions and the candidate rate are STABLE on unseen clips. "
        "It did NOT check that a candidate is correct - there are no contact labels, so "
        "correctness is unmeasurable on any split")

    path = os.path.join(a.out_dir, "step4_distributions.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=1)
    print(f"-> {path}")

    _print_summary(report, selected)

    if a.write_model:
        _write_model(report, selected)
    return 0


def _resolution_class(wh) -> str:
    w, h = int(wh[0]), int(wh[1])
    if h > w:
        return "portrait"
    return "1080p" if h >= 1000 else "720p"


def _clamped_percentile(values, q, lo, hi, ndigits) -> float:
    a = np.asarray([v for v in values if v is not None and math.isfinite(float(v))],
                   dtype=float)
    if not a.size:
        return round(float(lo), ndigits) if ndigits else float(lo)
    v = float(np.percentile(a, q))
    v = max(float(lo), min(float(hi), v))
    return round(v, ndigits) if ndigits else float(round(v))


def _select_window(clips, dev) -> tuple:
    table = {}
    for w in range(1, 9):
        det = ok = 0
        for n in dev:
            t = measure_two_sided_observability(clips[n]["obs"], max_w=8)[str(w)]
            det += t["detections"]
            ok += t["two_sided"]
        table[str(w)] = {"detections": det, "two_sided": ok,
                         "share": round(ok / max(det, 1), 4)}
    qualifying = [int(w) for w, v in table.items() if v["share"] >= 0.80]
    if not qualifying:
        # nothing reaches the bar: take the widest measured window and say so
        return 8, table
    if 3 in qualifying:
        return 3, table
    return min(qualifying), table


def _duplicate_ids(published) -> int:
    ids = [r["event_id"] for r in published if r.get("event_id")]
    return len(ids) - len(set(ids))


def _stability(report, dev, val) -> dict:
    def gather(names, path):
        out = []
        for n in names:
            node = report["clips"][n]
            for key in path:
                node = node.get(key, {}) if isinstance(node, dict) else {}
            if isinstance(node, (int, float)):
                out.append(float(node))
        return out

    def block(path, label):
        d = gather(dev, path)
        v = gather(val, path)
        return {"label": label,
                "development": [round(x, 4) for x in d],
                "validation": [round(x, 4) for x in v]}

    return {
        "direction_change_p95": block(["windows", "direction_change_deg", "p95"],
                                      "p95 direction change (deg)"),
        "speed_change_p95": block(["windows", "speed_change_symmetric", "p95"],
                                  "p95 symmetric speed change"),
        "gap_over_racket_diagonal_p50": block(
            ["sequence", "shuttle_racket_gap_over_racket_diagonal", "p50"],
            "median shuttle-racket gap in racket diagonals"),
        "detection_rate": block(["sequence", "detection_rate"], "shuttle detection rate"),
        "events_per_minute": block(["generator", "events_per_minute"],
                                   "contact events per minute"),
        "note": "scale-free quantities are compared across resolutions on purpose: if the "
                "normalisation works, the p95s should be of the same order on 720p and "
                "1080p clips. Raw pixel quantities are NOT compared, because they should "
                "differ",
    }


def _print_summary(report, selected) -> None:
    print("\nSELECTED OPERATING POINT (from measured DEVELOPMENT distributions only)")
    for k in ("pre_frames", "post_frames", "max_gap_frames", "proximity_threshold",
              "direction_change_threshold", "speed_change_threshold",
              "confounder_containment_min", "confounder_max_relative_motion_norm",
              "dedup_window_frames", "max_group_frames"):
        print(f"  {k:<38} {selected[k]}")
    print("\nCANDIDATE RATE")
    print(f"  {'clip':<18}{'split':<13}{'res':<10}{'frames':>8}{'windows':>9}"
          f"{'events':>8}{'pos':>6}{'ev/min':>9}")
    for name, c in report["clips"].items():
        g = c.get("generator")
        if not isinstance(g, dict):
            print(f"  {name:<18}{c['split']:<13}{c['resolution_class']:<10}"
                  f"{'':>8}{'':>9}{'RESERVED':>8}")
            continue
        print(f"  {name:<18}{c['split']:<13}{c['resolution_class']:<10}"
              f"{g['frames']:>8}{g['windows_evaluated']:>9}{g['events_emitted']:>8}"
              f"{g['positive_events']:>6}{g['events_per_minute']:>9.2f}")
    print("\nCONTACT_ACCURACY = NOT_MEASURED (no contact ground truth exists)")


def _write_model(report, selected) -> None:
    """
    The decision lock. Written BEFORE the frozen test is opened, and it says so.

    The values live HERE and not in `config/unified_pipeline.yaml`, so a production run
    cannot reach a number that was never validated against a contact label - because no
    contact label exists to validate it against.
    """
    doc = {
        "component": "MULTI_FRAME_CONTACT_CANDIDATE_DETECTION",
        "policy_version": POLICY_VERSION,
        "locked": True,
        "locked_before_frozen_test_was_read": True,
        "frozen_test_never_used_for_selection": True,
        "selection_split": "development (clip-disjoint)",
        "validation_split_role": "stability reporting only, never selection",
        "these_values_are_NOT_in_the_production_config": True,
        "shipped_state": {"enabled": False, "mode": "experimental", "action": "observe",
                          "every_calibrated_value_in_config": None},
        "contact_accuracy": "NOT_MEASURED",
        "contact_candidate_generation": "MEASURED",
        "contact_classification": "NOT_MEASURED",
        "why_not_measured": "there is no contact/hit ground truth in this repository. Every "
                            "existing label set answers a different question (association "
                            "correctness, REAL_SHUTTLE vs RACKET_CONFOUNDER, player "
                            "identity, keypoints). No precision, recall, F1 or AP for "
                            "contact is claimed.",
        "split": SPLIT,
        "selection_rules": RULES,
        "selected_config": selected,
        "provenance": {
            "pre_frames": report["rule_A_window"],
            "post_frames": report["rule_A_window"],
            "max_gap_frames": report["rule_B_max_gap"],
            "proximity_threshold": report["rule_C_proximity"],
            "direction_change_threshold": report["rule_D_direction"],
            "speed_change_threshold": report["rule_E_speed"],
            "confounder_guard": report["rule_H_confounder_guard"],
            "dedup_window_frames": report["rule_F_dedup"],
            "max_group_frames": report["rule_G_group_cap"],
        },
        "promotion_criteria": _promotion_criteria(),
        "promotion_decision": "PENDING - see MULTI_FRAME_CONTACT_IMPLEMENTATION_REPORT.md",
    }
    with open(MODEL_PATH, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1)
    print(f"-> {MODEL_PATH}")


def _promotion_criteria() -> dict:
    """
    PREDECLARED, before the frozen test is opened. Each criterion names what would have to be
    true, and several of them CANNOT be evaluated without contact labels - which is itself the
    finding, and is why they are written down rather than quietly dropped.
    """
    return {
        "measurable_now": {
            "disabled_output_byte_identical": "a run with the config block absent and a run "
                                              "with enabled:false must be byte-identical",
            "no_skipped_or_duplicate_frames": "record count and frame indices unchanged",
            "no_nan_or_infinity": "every published record passes assert_no_nan",
            "bounded_memory": "container occupancy and RSS drift flat over 54,000 frames",
            "deterministic_event_ids": "same clip twice gives the same ids",
            "duplicate_event_rate": "zero duplicate event_ids, and no two events sharing a "
                                    "grouped frame",
            "latency_bounded": "observed latency <= the declared bound on every clip",
            "acceptable_cost": "contact stage under 1 ms/frame and 0 MB additional VRAM",
            "no_regression": "the frozen association baseline stays IDENTICAL",
            "candidate_coverage": "a non-zero candidate rate on unseen clips, and a rate "
                                  "that does not differ by more than an order of magnitude "
                                  "across clips",
        },
        "NOT_measurable_without_contact_labels": {
            "contact_precision": "requires CONTACT / NO_CONTACT labels",
            "contact_recall": "requires an enumeration of true contacts",
            "contact_f1": "requires both of the above",
            "false_event_rate_per_minute": "the EVENT rate is measurable; whether an event "
                                           "is false is not",
            "event_timing_error": "requires a labelled contact frame to measure against",
            "unseen_clip_correctness": "requires labels on the unseen clips",
        },
        "promotion_rule": "the feature may NOT be enabled while any criterion in "
                          "'NOT_measurable_without_contact_labels' is unmeasured. Passing "
                          "every measurable criterion establishes that the layer is SAFE "
                          "and BOUNDED, which is a different claim from CORRECT.",
    }


if __name__ == "__main__":
    sys.exit(main())
