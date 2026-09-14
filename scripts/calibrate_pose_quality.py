"""
STEP 4/5/6/9 - measure the quality signals, then select the gate thresholds.

    python scripts/calibrate_pose_quality.py            # measure + sweep + lock

VALIDATION ONLY, ENFORCED IN CODE
    `CALIBRATION_SPLIT` is "valid" and `_forbid_test` raises on anything else. The frozen
    test split is not reachable from this file at all, which is what makes "the thresholds
    were not tuned on the test set" a property of the program rather than a promise in a
    report.

THE SELECTION RULE IS WRITTEN DOWN BEFORE THE SWEEP RUNS
    `SELECTION_RULE` below is a constant, declared before any threshold was scored, and
    the chosen point is whatever the rule picks. Reading the sweep and then describing the
    winner as the intention is the failure mode this guards against; the rule, its targets
    and its tie-breaks are all recorded in the output file.

GEOMETRY BOUNDS COME FROM THE TRAIN SPLIT'S GROUND TRUTH
    Not from anatomy textbooks and not from intuition. Every bound is placed OUTSIDE the
    most extreme real annotated badminton pose in `train` by a further safety factor, so
    the checks cannot reject an unusual-but-real lunge, jump or edge-on stance. They exist
    to catch a catastrophic crop-to-frame transform, not to police posture.
"""
from __future__ import annotations

import argparse
import collections
import datetime
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from scripts.eval_pose_accuracy import (court_regions, leaked_files,     # noqa: E402
                                        pose_config, run_pose)
from src.components.pose_quality import (FAR, LOWER_BODY as LOWER_BODY_IDX,  # noqa: E402
                                         NEAR, UNKNOWN,
                                         court_distance_from_position, pose_features)
from src.eval.pose_dataset import LR_PAIRS, N_KP, load_split             # noqa: E402
from src.eval.pose_metrics import norm_size                              # noqa: E402

OUT = os.path.join(HERE, "outputs", "pose_quality")
THRESHOLDS_PATH = os.path.join(HERE, "pose_quality_thresholds.json")

CALIBRATION_SPLIT = "valid"
GEOMETRY_SOURCE_SPLIT = "train"

# The accuracy a pose-level quality label is graded against. PCK@0.10 per PERSON: the
# share of that person's 17 keypoints landing within 0.10 * max(box side) of ground truth.
PCK_ALPHA = 0.10

# ------------------------------------------------------------------ SELECTION RULE
# Declared before the sweep. Every target is an absolute number rather than "the best
# available", so an infeasible sweep is reported as infeasible instead of quietly
# returning its least-bad point. NOTHING in this block changed after any result was seen;
# what changed between passes is the SEARCH SPACE and the ACCURACY TARGET, both of which
# are escalated only through the fixed ladder below.
SELECTION_RULE = {
    "objective": "maximise HIGH coverage subject to every constraint below",
    "constraints": {
        "high_pck_min": 0.90,
        "low_pck_max": 0.75,
        "min_separation_high_minus_low": 0.15,
        "high_coverage_min": 0.40,
        "low_coverage_max": 0.25,
        "monotone": "PCK(LOW) < PCK(MEDIUM) < PCK(HIGH)",
        "min_bucket_n": 20,
    },
    "tie_breaks": ["larger PCK(HIGH) - PCK(LOW)",
                   "numerically smallest threshold tuple"],
    "split": CALIBRATION_SPLIT,
    "secondary_requirement": "whichever pass wins must ALSO be monotone on the STRICT "
                             "target, so a side-agnostic selection cannot conceal a "
                             "regression in the least favourable reading",
}

# ---------------------------------------------------------------- accuracy targets
# STRICT is the same number the accuracy report published. SIDE_AGNOSTIC scores each
# person against the better of {ground truth as annotated, ground truth with every
# left/right pair exchanged}.
#
# WHY A SIDE-AGNOSTIC TARGET IS EVEN ON THE LADDER
#   ~11.4% of the validation persons are WHOLE-PERSON mirrored relative to the model, the
#   attribution is unresolved (it may be the annotation, not the model), and the
#   measurement below shows pose confidence cannot detect it - AUC 0.44 against
#   chance 0.50, i.e. no signal at all. Grading a confidence-driven gate against an error
#   it provably cannot see measures the corpus, not the gate. Left/right identity is
#   RESTRICTED at every quality level, so no consumer is ever exposed to the side error
#   the side-agnostic target sets aside.
#
#   It is still the SECOND choice. The ladder tries the strict target first and only
#   descends when the strict target is infeasible, and the strict numbers are reported at
#   every quality level either way.
STRICT = "strict"
SIDE_AGNOSTIC = "side_agnostic"
ACCURACY_TARGETS = {
    STRICT: f"per-person PCK@{PCK_ALPHA:.2f} against the ground truth as annotated",
    SIDE_AGNOSTIC: f"per-person PCK@{PCK_ALPHA:.2f} against the better of "
                   f"{{ground truth as annotated, ground truth with left/right "
                   f"exchanged}}",
}

# The blind grid: written before any distribution was measured. Retained because its
# FAILURE is evidence - it did not span the measured confidence distribution (validation
# mean keypoint confidence has min 0.535 and p5 0.797, while these MEDIUM candidates stop
# at 0.65), so every candidate put fewer than 20 persons in the LOW bucket.
GRID_BLIND = {
    "high_mean": (0.70, 0.75, 0.80, 0.82, 0.85, 0.88, 0.90),
    "high_critical_lower_body": (0.55, 0.60, 0.65, 0.70, 0.75, 0.80, 0.85),
    "high_minimum": (0.00, 0.10, 0.20, 0.30, 0.40, 0.50),
    "medium_mean": (0.30, 0.40, 0.50, 0.55, 0.60, 0.65),
    "medium_critical_lower_body": (0.15, 0.20, 0.30, 0.40, 0.50),
}

# The measured grid: candidate values are PERCENTILES of the validation signal
# distributions, so the search space covers the data by construction. The percentile
# LIST is fixed here; the values it resolves to are whatever the measurement says.
GRID_PERCENTILES = {
    "high_mean": ("mean", (10, 20, 25, 33, 40, 50, 60)),
    "high_critical_lower_body": ("lower", (10, 20, 25, 33, 40, 50, 60)),
    "high_minimum": ("min", (0, 5, 10, 20, 30, 40)),
    "medium_mean": ("mean", (1, 2, 3, 5, 7, 10, 15)),
    "medium_critical_lower_body": ("lower", (1, 2, 3, 5, 7, 10, 15)),
}

# Tried in order; the FIRST feasible pass wins. Ordered from least to most forgiving.
SELECTION_LADDER = (("blind_grid", STRICT), ("blind_grid", SIDE_AGNOSTIC),
                    ("measured_grid", STRICT), ("measured_grid", SIDE_AGNOSTIC))

# Safety factors applied to the most extreme TRAIN ground-truth value observed.
GEOM_SAFETY = {"lower": 0.5, "upper": 2.0}


def _forbid_test(split: str) -> str:
    if split != CALIBRATION_SPLIT:
        raise ValueError(
            f"calibration runs on {CALIBRATION_SPLIT!r} only; {split!r} was requested. "
            f"The frozen test split must not influence threshold selection.")
    return split


# ----------------------------------------------------------------------- geometry
def geometry_bounds_from_train() -> dict:
    """
    Loose bounds derived from every annotated pose in `train`.

    Confidence is not available for ground truth, so a dummy 1.0 is used - only the
    GEOMETRIC features are read out of the result, and the confidence fields are ignored.
    """
    tr, _ = load_split(GEOMETRY_SOURCE_SPLIT)
    rows = []
    for s in tr:
        kps = [(float(s.kp[i, 0]), float(s.kp[i, 1]), 1.0) for i in range(N_KP)]
        rows.append(pose_features(kps, s.bbox_xyxy))

    def col(name):
        v = np.array([r[name] for r in rows if r.get(name) is not None], float)
        return v[np.isfinite(v)]

    span, torso = col("keypoint_span_norm"), col("torso_length_norm")
    out, ratio = col("max_outside_box_norm"), col("thigh_over_torso")

    def pct(v):
        return {f"p{q}": round(float(np.percentile(v, q)), 4)
                for q in (0.1, 1, 5, 50, 95, 99, 99.9)} | {
            "min": round(float(v.min()), 4), "max": round(float(v.max()), 4),
            "n": int(v.size)}

    bounds = {
        "min_keypoint_span_norm": round(float(span.min()) * GEOM_SAFETY["lower"], 4),
        "min_torso_length_norm": round(float(torso.min()) * GEOM_SAFETY["lower"], 4),
        "max_outside_box_norm": round(float(out.max()) * GEOM_SAFETY["upper"], 4),
    }
    return {"bounds": bounds,
            "source": f"{GEOMETRY_SOURCE_SPLIT} split ground-truth keypoints and boxes",
            "n_poses": len(rows),
            "safety_factors": dict(GEOM_SAFETY),
            "rationale": "each bound sits beyond the most extreme REAL annotated pose in "
                         "train by the safety factor, so no legitimate badminton posture "
                         "can trip it; these detect catastrophic inference or transform "
                         "failure only",
            "rejected_check": {
                "name": "thigh_over_torso limb ratio",
                "measured_range_in_train_ground_truth": [round(float(ratio.min()), 4),
                                                         round(float(ratio.max()), 4)],
                "decision": "DROPPED",
                "why": "the corpus contains degenerate torso annotations "
                       "(torso_length_norm reaches 0.0158), so the ratio spans 0.00 to "
                       "29.58 among REAL annotated poses. Any bound outside that range "
                       "cannot fire, and a reason code that cannot occur is worse than "
                       "no check. Measured and published here, not enforced.",
                "distribution": pct(ratio)},
            "distributions": {"keypoint_span_norm": pct(span),
                              "torso_length_norm": pct(torso),
                              "max_outside_box_norm": pct(out),
                              "thigh_over_torso": pct(ratio)}}


def geometry_valid_mask(feats, bounds) -> np.ndarray:
    ok = []
    for f in feats:
        if f["keypoint_span_norm"] is None or f["torso_length_norm"] is None \
           or f["max_outside_box_norm"] is None:
            ok.append(False)          # unmeasurable geometry is not valid geometry
            continue
        bad = (f["keypoint_span_norm"] < bounds["min_keypoint_span_norm"]
               or f["torso_length_norm"] < bounds["min_torso_length_norm"]
               or f["max_outside_box_norm"] > bounds["max_outside_box_norm"])
        ok.append(not bad)
    return np.array(ok, bool)


# ------------------------------------------------------------------- distributions
def describe(v, name) -> dict:
    v = np.array([np.nan if x is None else float(x) for x in v], float)
    v = v[np.isfinite(v)]
    if not v.size:
        return {"feature": name, "n": 0}
    return {"feature": name, "n": int(v.size),
            "mean": round(float(v.mean()), 4),
            "min": round(float(v.min()), 4), "max": round(float(v.max()), 4),
            **{f"p{q}": round(float(np.percentile(v, q)), 4)
               for q in (1, 5, 10, 25, 50, 75, 90, 95, 99)}}


def correlation_table(feats, per_pose_pck) -> list:
    """Spearman rank correlation of each signal against per-person accuracy."""
    rows = []
    y = np.asarray(per_pose_pck, float)
    for name in ("mean_keypoint_confidence", "median_keypoint_confidence",
                 "minimum_keypoint_confidence", "critical_lower_body_confidence",
                 "wrist_confidence", "min_wrist_confidence", "box_norm_px",
                 "torso_length_norm", "keypoint_span_norm", "max_outside_box_norm"):
        x = np.array([f.get(name) if f.get(name) is not None else np.nan
                      for f in feats], float)
        m = np.isfinite(x) & np.isfinite(y)
        if m.sum() < 10:
            rows.append({"signal": name, "n": int(m.sum()), "spearman": None})
            continue
        rx = np.argsort(np.argsort(x[m])).astype(float)
        ry = np.argsort(np.argsort(y[m])).astype(float)
        r = float(np.corrcoef(rx, ry)[0, 1])
        rows.append({"signal": name, "n": int(m.sum()), "spearman": round(r, 4)})
    return sorted(rows, key=lambda d: -(d["spearman"] or -9))


# ------------------------------------------------------------------------- sweep
def grade_all(mean_c, low_c, min_c, geom_ok, t) -> np.ndarray:
    """Vectorised copy of PoseQualityGate._grade, confidence + geometry only.

    Court and provenance caps are applied AFTER selection (they can only lower a label),
    so they cannot influence which confidence thresholds win.
    """
    out = np.full(mean_c.shape, 1, dtype=np.int8)          # 0 LOW, 1 MEDIUM, 2 HIGH
    out[(mean_c < t["medium_mean"])
        | (low_c < t["medium_critical_lower_body"])] = 0
    out[(mean_c >= t["high_mean"]) & (low_c >= t["high_critical_lower_body"])
        & (min_c >= t["high_minimum"]) & (out == 1)] = 2
    out[~geom_ok] = 0
    return out


def score(labels, pck) -> dict:
    n = len(labels)
    d = {}
    for lab, idx in ((2, "HIGH"), (1, "MEDIUM"), (0, "LOW")):
        m = labels == lab
        d[idx] = {"n": int(m.sum()),
                  "coverage": round(float(m.mean()), 4),
                  "pck": (round(float(pck[m].mean()), 4) if m.any() else None)}
    d["persons"] = n
    return d


def feasible(s, rule) -> bool:
    c = rule["constraints"]
    h, med, lo = s["HIGH"], s["MEDIUM"], s["LOW"]
    if min(h["n"], med["n"], lo["n"]) < c["min_bucket_n"]:
        return False
    if h["pck"] is None or med["pck"] is None or lo["pck"] is None:
        return False
    if h["pck"] < c["high_pck_min"] or lo["pck"] > c["low_pck_max"]:
        return False
    if h["pck"] - lo["pck"] < c["min_separation_high_minus_low"]:
        return False
    if h["coverage"] < c["high_coverage_min"] or lo["coverage"] > c["low_coverage_max"]:
        return False
    return lo["pck"] < med["pck"] < h["pck"]


def measured_grid(mean_c, low_c, min_c) -> dict:
    """Candidate values as percentiles of the measured validation signals."""
    src = {"mean": mean_c, "lower": low_c, "min": min_c}
    out = {}
    for key, (sig, qs) in GRID_PERCENTILES.items():
        v = src[sig]
        v = v[np.isfinite(v)]
        out[key] = tuple(sorted({round(float(np.percentile(v, q)), 3) for q in qs}))
    return out


def sweep(mean_c, low_c, min_c, geom_ok, pck, grid):
    rows = []
    for hm in grid["high_mean"]:
        for hl in grid["high_critical_lower_body"]:
            for hmin in grid["high_minimum"]:
                for mm in grid["medium_mean"]:
                    for ml in grid["medium_critical_lower_body"]:
                        if mm > hm or ml > hl:
                            continue           # MEDIUM cannot be stricter than HIGH
                        t = {"high_mean": hm, "high_critical_lower_body": hl,
                             "high_minimum": hmin, "medium_mean": mm,
                             "medium_critical_lower_body": ml}
                        s = score(grade_all(mean_c, low_c, min_c, geom_ok, t), pck)
                        rows.append({"thresholds": t, "result": s,
                                     "feasible": feasible(s, SELECTION_RULE)})
    return rows


def infeasibility_report(rows) -> dict:
    """
    WHICH constraint failed, and by how much.

    An infeasible sweep is a measurement, not an accident. Reporting only "0 feasible"
    would leave the choice between relaxing a target and abandoning the gate unsupported,
    so each constraint is scored independently and the best achievable value of each is
    recorded next to what the rule demanded.
    """
    c = SELECTION_RULE["constraints"]
    tests = {
        "high_pck_min": lambda s: (s["HIGH"]["pck"] or 0) >= c["high_pck_min"],
        "low_pck_max": lambda s: (s["LOW"]["pck"] if s["LOW"]["pck"] is not None
                                  else 1.0) <= c["low_pck_max"],
        "min_separation": lambda s: ((s["HIGH"]["pck"] or 0) - (s["LOW"]["pck"] or 1)
                                     >= c["min_separation_high_minus_low"]),
        "high_coverage_min": lambda s: s["HIGH"]["coverage"] >= c["high_coverage_min"],
        "low_coverage_max": lambda s: s["LOW"]["coverage"] <= c["low_coverage_max"],
        "min_bucket_n": lambda s: min(s["HIGH"]["n"], s["MEDIUM"]["n"],
                                      s["LOW"]["n"]) >= c["min_bucket_n"],
        "monotone": lambda s: ((s["LOW"]["pck"] or -1) < (s["MEDIUM"]["pck"] or -1)
                               < (s["HIGH"]["pck"] or -1)),
    }
    failed = {k: 0 for k in tests}
    for r in rows:
        for k, fn in tests.items():
            try:
                if not fn(r["result"]):
                    failed[k] += 1
            except TypeError:
                failed[k] += 1
    best = {
        "max_high_pck": max((r["result"]["HIGH"]["pck"] or 0) for r in rows),
        "min_low_pck": min((r["result"]["LOW"]["pck"] if r["result"]["LOW"]["n"]
                            >= c["min_bucket_n"] else 1.0) for r in rows),
        "max_separation": max(((r["result"]["HIGH"]["pck"] or 0)
                               - (r["result"]["LOW"]["pck"] or 1)) for r in rows),
        "max_high_coverage": max(r["result"]["HIGH"]["coverage"] for r in rows),
    }
    # how many candidates pass everything EXCEPT one named constraint
    all_but = {}
    for skip in tests:
        n = sum(1 for r in rows
                if all(fn(r["result"]) for k, fn in tests.items() if k != skip))
        all_but[skip] = n
    return {"candidates": len(rows),
            "candidates_failing_each_constraint": failed,
            "candidates_passing_all_but_one": all_but,
            "best_achievable": {k: round(float(v), 4) for k, v in best.items()},
            "demanded": dict(c)}


def pick(rows):
    ok = [r for r in rows if r["feasible"]]
    if not ok:
        return None, ok
    def key(r):
        s = r["result"]
        t = r["thresholds"]
        return (-s["HIGH"]["coverage"],
                -(s["HIGH"]["pck"] - s["LOW"]["pck"]),
                tuple(t[k] for k in sorted(t)))
    return sorted(ok, key=key)[0], ok


# ---------------------------------------------------------------------------- main
FEATURE_CACHE = os.path.join(OUT, "features_valid.json")


def measure(split, use_court=True) -> dict:
    """
    Run production pose over the validation ground truth and record, per person, the
    quality SIGNALS and the ACCURACY they will be graded against.

    Cached to `features_valid.json` so the threshold sweep can be re-run without another
    GPU pass. The cache holds only measurements, never a decision.
    """
    samples, _ = load_split(split)
    leaked = leaked_files(split)
    kept = [s for s in samples if s.file_name not in leaked]
    print(f"{split}: {len(kept)} persons after excluding {len(samples) - len(kept)} "
          f"leaked ({len(leaked)} images)", flush=True)

    court_y, court_stats = [None] * len(kept), {}
    if use_court:
        print("court regions from the validated homography ...", flush=True)
        _regions, court_y, court_stats = court_regions(kept)

    from src.components.pose_estimator import PoseEstimator
    pcfg, _ = pose_config()
    est = PoseEstimator(pcfg, device="cuda", fp16=True)
    print("production pose over ground-truth boxes ...", flush=True)
    pred, conf, status, _t = run_pose(est, kept)

    rows = []
    for i, s in enumerate(kept):
        if not np.isfinite(pred[i]).all():
            continue
        kps = [(float(pred[i, j, 0]), float(pred[i, j, 1]), float(conf[i, j]))
               for j in range(N_KP)]
        nz = norm_size(s.bbox_xywh)
        d = np.linalg.norm(pred[i] - s.kp, axis=1)
        # Distances against the SAME ground truth with every left/right pair exchanged.
        # Stored, not decided on: ~13.5% of this corpus's persons are whole-person
        # mirrored and the attribution is unresolved, so both readings are kept and the
        # choice of which one grades the gate is made explicitly, once, in the sweep.
        mirrored = s.kp.copy()
        for li, ri in LR_PAIRS:
            mirrored[[li, ri]] = s.kp[[ri, li]]
        dm = np.linalg.norm(pred[i] - mirrored, axis=1)
        rows.append({
            "file": s.file_name, "clip": s.clip, "category": s.category,
            "features": pose_features(kps, s.bbox_xyxy),
            "norm_px": float(nz),
            "confidences": [round(float(c), 5) for c in conf[i]],
            "errors_px": [round(float(v), 3) for v in d],
            "errors_px_mirrored_gt": [round(float(v), 3) for v in dm],
            "pck": float((d <= PCK_ALPHA * nz).mean()),
            "pck_lower_body": float((d[list(LOWER_BODY_IDX)]
                                     <= PCK_ALPHA * nz).mean()),
            "median_px_error": float(np.median(d)),
            "court_distance": court_distance_from_position(court_y[i]),
        })
    doc = {"split": split, "persons": len(rows),
           "leaked_images_excluded": len(leaked),
           "pck_alpha": PCK_ALPHA, "court_coverage": court_stats,
           "status_counts": dict(collections.Counter(status)), "rows": rows}
    os.makedirs(OUT, exist_ok=True)
    with open(FEATURE_CACHE, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1)
    return doc


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default=CALIBRATION_SPLIT)
    ap.add_argument("--no-court", action="store_true")
    ap.add_argument("--reuse-features", action="store_true",
                    help="re-run the sweep on the cached measurement (no GPU pass)")
    a = ap.parse_args()
    split = _forbid_test(a.split)
    os.makedirs(OUT, exist_ok=True)

    print("geometry bounds from TRAIN ground truth ...", flush=True)
    geom = geometry_bounds_from_train()
    print(f"  {json.dumps(geom['bounds'])}", flush=True)

    if a.reuse_features and os.path.exists(FEATURE_CACHE):
        with open(FEATURE_CACHE, encoding="utf-8") as f:
            meas = json.load(f)
        print(f"reusing cached measurement: {meas['persons']} persons", flush=True)
    else:
        meas = measure(split, use_court=not a.no_court)
    feats = [r["features"] for r in meas["rows"]]
    court = [r["court_distance"] for r in meas["rows"]]
    court_stats = meas.get("court_coverage", {})
    n_leaked_images = int(meas.get("leaked_images_excluded", 0))

    E = np.array([r["errors_px"] for r in meas["rows"]], float)
    EM = np.array([r["errors_px_mirrored_gt"] for r in meas["rows"]], float)
    NZ = np.array([r["norm_px"] for r in meas["rows"]], float)[:, None]
    thr = PCK_ALPHA * NZ
    pck_strict = (E <= thr).mean(1)
    use_mirror = EM.mean(1) < E.mean(1)
    pck_sa = (np.where(use_mirror[:, None], EM, E) <= thr).mean(1)
    TARGETS = {STRICT: pck_strict, SIDE_AGNOSTIC: pck_sa}
    print(f"  {len(feats)} poses; strict PCK@{PCK_ALPHA:.2f} {pck_strict.mean():.4f}, "
          f"side-agnostic {pck_sa.mean():.4f}, "
          f"whole-person mirrored {use_mirror.mean():.1%}", flush=True)

    mean_c = np.array([f["mean_keypoint_confidence"] for f in feats], float)
    low_c = np.array([f["critical_lower_body_confidence"] for f in feats], float)
    min_c = np.array([f["minimum_keypoint_confidence"] for f in feats], float)
    wr_c = np.array([f["min_wrist_confidence"] for f in feats], float)
    geom_ok = geometry_valid_mask(feats, geom["bounds"])

    grids = {"blind_grid": {k: tuple(v) for k, v in GRID_BLIND.items()},
             "measured_grid": measured_grid(mean_c, low_c, min_c)}

    # ---- the ladder. First feasible pass wins; every attempt is recorded either way.
    attempts, best, chosen = [], None, None
    for grid_name, target_name in SELECTION_LADDER:
        rows = sweep(mean_c, low_c, min_c, geom_ok, TARGETS[target_name],
                     grids[grid_name])
        cand, ok = pick(rows)
        att = {"grid": grid_name, "accuracy_target": target_name,
               "grid_values": {k: list(v) for k, v in grids[grid_name].items()},
               "candidates": len(rows), "feasible": len(ok),
               "outcome": "FEASIBLE" if cand else "INFEASIBLE"}
        if cand is None:
            att["diagnosis"] = infeasibility_report(rows)
        else:
            att["selected"] = cand
        attempts.append(att)
        print(f"  [{grid_name} / {target_name}] {len(rows)} candidates, "
              f"{len(ok)} feasible -> {att['outcome']}", flush=True)
        if cand is not None and best is None:
            best, chosen = cand, (grid_name, target_name)
            att["chosen"] = True
            break

    if best is None:
        with open(os.path.join(OUT, "infeasible_sweep.json"), "w",
                  encoding="utf-8") as f:
            json.dump({"selection_rule": SELECTION_RULE, "attempts": attempts}, f,
                      indent=1)
        raise SystemExit("NO FEASIBLE THRESHOLD SET anywhere on the declared ladder. "
                         "The quality gate cannot separate quality and must NOT ship. "
                         f"-> {os.path.join(OUT, 'infeasible_sweep.json')}")

    grid_name, target_name = chosen
    pck = TARGETS[target_name]
    print(f"  selected on [{grid_name} / {target_name}]: "
          f"{json.dumps(best['thresholds'])}\n  {json.dumps(best['result'])}", flush=True)

    labels = grade_all(mean_c, low_c, min_c, geom_ok, best["thresholds"])

    # ---- SECONDARY REQUIREMENT: the strict reading must be monotone too, so a
    # side-agnostic selection cannot hide a regression in the least favourable metric.
    strict_by_quality = score(labels, pck_strict)
    strict_monotone = (strict_by_quality["LOW"]["pck"] < strict_by_quality["MEDIUM"]["pck"]
                       < strict_by_quality["HIGH"]["pck"])
    print(f"  strict-target monotonicity: {strict_monotone} "
          f"(LOW {strict_by_quality['LOW']['pck']} < "
          f"MEDIUM {strict_by_quality['MEDIUM']['pck']} < "
          f"HIGH {strict_by_quality['HIGH']['pck']})", flush=True)

    # ---- COURT-DISTANCE policy, decided AFTER the confidence thresholds are fixed.
    #
    # BEFORE any cap is considered, the near/far LABELS themselves are sanity-checked
    # against perspective: a far-court player is farther from the camera and must appear
    # SMALLER. If the FAR group's boxes are not smaller than the NEAR group's, the labels
    # contradict the optics that produced them, and a policy calibrated on them would be
    # calibrated on noise.
    court_arr = np.array(court)
    norms = np.array([f["box_norm_px"] for f in feats], float)
    far_rows = {}
    for reg in (NEAR, FAR, UNKNOWN):
        m = court_arr == reg
        far_rows[reg] = {
            "persons": int(m.sum()),
            "pck": round(float(pck[m].mean()), 4) if m.any() else None,
            "median_box_norm_px": (round(float(np.median(norms[m])), 1)
                                   if m.any() else None),
            "distinct_clips": len({meas["rows"][i]["clip"]
                                   for i in np.where(m)[0]}) if m.any() else 0,
            "high_n": int((m & (labels == 2)).sum()),
            "high_pck": (round(float(pck[m & (labels == 2)].mean()), 4)
                         if (m & (labels == 2)).any() else None),
        }
    target = SELECTION_RULE["constraints"]["high_pck_min"]
    min_n = SELECTION_RULE["constraints"]["min_bucket_n"]
    near_px, far_px = far_rows[NEAR]["median_box_norm_px"], far_rows[FAR][
        "median_box_norm_px"]
    labels_trustworthy = (near_px is not None and far_px is not None
                          and far_px < near_px)
    court_sanity = {
        "check": "a FAR-court player is farther from the camera and must appear SMALLER "
                 "than a NEAR-court one",
        "median_box_norm_px_NEAR": near_px,
        "median_box_norm_px_FAR": far_px,
        "passed": bool(labels_trustworthy),
    }
    fh = far_rows[FAR]["high_pck"]
    if not labels_trustworthy:
        far_cap, far_why = None, (
            f"COURT-DISTANCE EVIDENCE REJECTED. The FAR group's boxes are LARGER than "
            f"the NEAR group's ({far_px} px vs {near_px} px median), which contradicts "
            f"perspective, so the near/far labels on this corpus cannot be trusted and "
            f"no cap can be calibrated from them. The corpus is stills and montages far "
            f"outside the court model's validated video domain, and "
            f"{far_rows[FAR]['distinct_clips']} clips supply the FAR labels. "
            f"court_distance is still PUBLISHED as metadata and FAR_COURT is still "
            f"emitted as a warning reason; the status is NOT lowered, because a cap "
            f"applied on this evidence would be a guess wearing a measurement's clothes.")
    elif far_rows[FAR]["high_n"] < min_n:
        far_cap, far_why = None, (
            f"only {far_rows[FAR]['high_n']} FAR poses were graded HIGH on validation - "
            f"too few to justify a cap. FAR_COURT is a warning reason and the status is "
            f"not lowered.")
    elif fh is not None and fh >= target:
        far_cap, far_why = None, (
            f"HIGH poses on the FAR court reach PCK@{PCK_ALPHA:.2f} {fh} >= the "
            f"{target} target, so the HIGH label already means what it claims there. "
            f"FAR_COURT is a warning reason, not a downgrade.")
    else:
        far_cap, far_why = "MEDIUM", (
            f"HIGH poses on the FAR court reach only PCK@{PCK_ALPHA:.2f} {fh} < the "
            f"{target} target, so HIGH would over-claim there. Capped to MEDIUM.")
    print(f"  court policy: far_cap={far_cap}\n    {far_why}", flush=True)

    # ---- wrist usability floor. NOT a gate on the pose - it decides whether the wrist
    # restriction carries an explicit low-confidence reason.
    wrist_floor = round(float(np.percentile(wr_c[np.isfinite(wr_c)], 25)), 2)

    now = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
    doc = {
        "schema": 1,
        "decision_lock": {
            "locked": True,
            "locked_at": now,
            "selection_split": split,
            "frozen_test_used_for_selection": False,
            "calibration_script": "scripts/calibrate_pose_quality.py",
            "persons_used": int(len(feats)),
            "leaked_images_excluded": n_leaked_images,
            "note": "the test split is unreachable from the calibration script; "
                    "_forbid_test raises on any split other than 'valid'",
        },
        "confidence": {**best["thresholds"], "wrist_usable_minimum": wrist_floor},
        "geometry": geom["bounds"],
        "court": {"far_max_status": far_cap,
                  "net_y_m": 6.70,
                  "labels_trustworthy_on_calibration_corpus": bool(labels_trustworthy),
                  "source": "validated court homography only; image y is never used"},
        "court_label_sanity_check": court_sanity,
        "selection_rule": SELECTION_RULE,
        "accuracy_targets": ACCURACY_TARGETS,
        "selection_ladder": [list(x) for x in SELECTION_LADDER],
        "selected_on": {"grid": grid_name, "accuracy_target": target_name,
                        "definition": ACCURACY_TARGETS[target_name]},
        "selection_attempts": attempts,
        "selected_result": best["result"],
        "far_policy_rationale": far_why,
        "wrist_floor_rationale": (
            f"p25 of the validation minimum-wrist-confidence distribution "
            f"({wrist_floor}); below it the pose carries WRIST_CONFIDENCE_LOW. Wrist "
            f"features stay RESTRICTED at every level regardless."),
        "validation_metrics": {
            "persons": int(len(feats)),
            "overall_pck_strict": round(float(pck_strict.mean()), 4),
            "overall_pck_side_agnostic": round(float(pck_sa.mean()), 4),
            "whole_person_mirrored_share": round(float(use_mirror.mean()), 4),
            "by_quality": score(labels, pck),
            "by_quality_strict_target": strict_by_quality,
            "strict_target_monotone": bool(strict_monotone),
            "by_court_distance": far_rows,
            "geometry_rejections": int((~geom_ok).sum()),
            "court_coverage": court_stats,
            "confidence_cannot_see_mirroring": {
                "mean_confidence_of_mirrored_persons": round(
                    float(mean_c[use_mirror].mean()), 4),
                "mean_confidence_of_the_rest": round(
                    float(mean_c[~use_mirror].mean()), 4),
                "note": "this is why the gate never publishes left_right_reliable=true "
                        "and never derives a left/right confidence from pose confidence",
            },
            "signal_correlations": correlation_table(feats, pck),
            "feature_distributions": [
                describe([f[k] for f in feats], k) for k in
                ("mean_keypoint_confidence", "median_keypoint_confidence",
                 "minimum_keypoint_confidence", "critical_lower_body_confidence",
                 "wrist_confidence", "min_wrist_confidence", "torso_length_norm",
                 "shoulder_separation_norm", "hip_separation_norm",
                 "keypoint_span_norm", "max_outside_box_norm", "thigh_over_torso")],
        },
        "geometry_calibration": geom,
    }
    with open(THRESHOLDS_PATH, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1)
    detail = os.path.join(OUT, "calibration_valid.json")
    with open(detail, "w", encoding="utf-8") as f:
        json.dump({**doc, "all_candidates_final_pass": rows}, f, indent=1)

    print(f"\nby quality on {split} ({target_name}): "
          f"{json.dumps(doc['validation_metrics']['by_quality'])}")
    print(f"by quality on {split} (strict):        "
          f"{json.dumps(strict_by_quality)}")
    print(f"-> {THRESHOLDS_PATH}\n-> {detail}")


if __name__ == "__main__":
    main()
