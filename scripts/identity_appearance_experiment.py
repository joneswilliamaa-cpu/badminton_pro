"""
STEP 5 - does appearance evidence measurably help identity continuity?

    python scripts/identity_appearance_experiment.py

    This is an EXPERIMENT. Nothing here promotes anything. Its output is the evidence on
    which `identity.appearance.mode` is decided, and "no" is a perfectly good answer that
    saves a second network in the per-frame path.

PROTOCOL
    For every labelled episode:
      1. take the LAST reliable observations of the old track and the FIRST reliable
         observations of the new track - never a single crop on either side;
      2. read those exact source frames back out of the video and cut the torso band;
      3. embed and aggregate each side into one vector;
      4. record the cosine similarity.
    Then measure how well that similarity separates SAME_PLAYER from DIFFERENT_PLAYER,
    and - the question that actually decides promotion - whether ADDING it to the
    calibrated geometric model improves development performance.

    Reliability follows the same rule the profiles use: predicted-only observations are
    excluded, because the detector did not see that player on that frame and a crop of a
    Kalman box is a crop of wherever the box happened to land.

TWO BACKENDS, COMPARED AGAINST EACH OTHER
    An HSV torso histogram (free) and an ImageNet ResNet-50 embedding (a real cost, and
    explicitly NOT a trained person-ReID model). If the free one is not beaten, the
    expensive one has not earned its place.

THE FROZEN TEST VIDEO IS NOT USED FOR ANY DECISION.
    Similarities are computed for all episodes so the distributions can be reported, but
    the operating point and the promote/reject verdict come from DEVELOPMENT only, and
    `--decide-on` refuses anything else.
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import sys

import math
from typing import Optional

import cv2
import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from scripts.calibrate_identity import (DEV_VIDEOS, TEST_VIDEO, evaluate,  # noqa: E402
                                        features_of, loso)
from scripts.identity_audit import joined                                  # noqa: E402
from src.identity.appearance import (AppearanceEmbedder, EXPERIMENTAL,     # noqa: E402
                                     HSV_HISTOGRAM, RESNET50_IMAGENET,
                                     cosine, torso_crop)

OUT = os.path.join(HERE, "outputs", "identity")
SEGMENTS = os.path.join(HERE, "outputs", "identity_ground_truth", "candidates", "segments")
ANALYSIS = os.path.join(HERE, "outputs", "identity_ground_truth", "candidates", "analysis")
SAME, DIFF, UNC = "SAME_PLAYER", "DIFFERENT_PLAYER", "UNCERTAIN"
N_OBS = 8                      # reliable observations aggregated per side


def segment_meta(tag) -> dict:
    with open(os.path.join(ANALYSIS, f"{tag}_analysis.json"), encoding="utf-8") as f:
        return json.load(f)["meta"]


def segment_frames(tag) -> list:
    with open(os.path.join(SEGMENTS, f"{tag}_frames.json"), encoding="utf-8") as f:
        return json.load(f)["frames"]


def reliable_observations(frames, track_id, side, n=N_OBS) -> list:
    """
    The last (or first) `n` observations of a track that carry real detector evidence.

    A `predicted` observation is excluded: the box is a Kalman extrapolation, so a crop
    of it is a crop of empty court as often as of the player.
    """
    hits = []
    for fr in frames:
        for p in fr["players"]:
            if int(p["track_id"]) != int(track_id):
                continue
            if p["detection_source"] == "predicted":
                continue
            if p.get("status") != "confirmed":
                continue
            hits.append({"frame_index": int(fr["frame_index"]),
                         "bbox": [float(v) for v in p["bbox_xyxy"]],
                         "confidence": float(p.get("detector_confidence") or 0.0),
                         "source": p["detection_source"]})
    return hits[-n:] if side == "old" else hits[:n]


def read_frames(video_path, wanted) -> dict:
    """
    Pull the exact source frames out of the video, sequentially.

    Sequential decode with `grab()` between wanted indices rather than per-frame seeking:
    seeking into inter-coded H.264 is approximate, and an approximate frame would silently
    put a different instant's crop under the label.
    """
    wanted = sorted(set(int(w) for w in wanted))
    out = {}
    if not wanted:
        return out
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        return out
    cap.set(cv2.CAP_PROP_POS_FRAMES, max(wanted[0] - 1, 0))
    pos = int(cap.get(cv2.CAP_PROP_POS_FRAMES))
    target = set(wanted)
    last = wanted[-1]
    while pos <= last:
        if pos in target:
            ok, img = cap.read()
            if ok:
                out[pos] = img
        else:
            ok = cap.grab()
        if not ok:
            break
        pos += 1
    cap.release()
    return out


def episode_similarity(rows, embedder) -> list:
    """One similarity per episode, plus the evidence about how it was obtained."""
    by_segment = collections.defaultdict(list)
    for r in rows:
        by_segment[r["segment_id"]].append(r)

    results = []
    for tag, eps in sorted(by_segment.items()):
        meta = segment_meta(tag)
        frames = segment_frames(tag)
        obs = {}
        wanted = set()
        for r in eps:
            o = reliable_observations(frames, r["old_track_id"], "old")
            n = reliable_observations(frames, r["new_track_id"], "new")
            obs[r["episode_id"]] = (o, n)
            wanted.update(x["frame_index"] for x in o + n)
        print(f"  {tag}: {len(eps)} episodes, {len(wanted)} frames to read", flush=True)
        imgs = read_frames(meta["video"], wanted)

        for r in eps:
            o, n = obs[r["episode_id"]]

            def embed(side):
                crops, quals = [], []
                for x in side:
                    img = imgs.get(x["frame_index"])
                    if img is None:
                        continue
                    c = torso_crop(img, x["bbox"])
                    if c is None:
                        continue
                    crops.append(c)
                    quals.append(max(x["confidence"], 1e-3))
                if not crops:
                    return None, None, 0, 0
                embs = embedder.extract(crops)
                v, var, used = embedder.aggregate(embs, quals)
                return v, var, used, len(crops)

            vo, var_o, used_o, n_o = embed(o)
            vn, var_n, used_n, n_n = embed(n)
            sim = cosine(vo, vn)
            results.append({
                "episode_id": r["episode_id"], "video_id": r["video_id"],
                "segment_id": r["segment_id"], "label": r["final_label"],
                "gap_frames": r["gap_frames"],
                "similarity": None if sim is None else round(sim, 5),
                "old_observations_available": len(o), "old_crops_used": used_o,
                "new_observations_available": len(n), "new_crops_used": used_n,
                "old_appearance_variance": var_o, "new_appearance_variance": var_n,
                "court_valid_both_ends": r["geometry"].get("court_valid_both_ends"),
                "old_box_height": (round(r["geometry"]["old_end_bbox"][3]
                                         - r["geometry"]["old_end_bbox"][1], 1)
                                   if r["geometry"].get("old_end_bbox") else None),
                "unavailable_reason": (None if sim is not None else
                                       "no usable crop on one or both sides"),
            })
    return results


# ------------------------------------------------------------------------ metrics
def roc_pr(sims, labels) -> dict:
    """ROC-AUC and PR-AUC for 'higher similarity means SAME_PLAYER'."""
    from sklearn.metrics import average_precision_score, roc_auc_score
    x = np.array(sims, float)
    y = np.array([1 if l == SAME else 0 for l in labels], int)
    m = np.isfinite(x)
    x, y = x[m], y[m]
    if len(set(y.tolist())) < 2 or x.size < 6:
        return {"n": int(x.size), "roc_auc": None, "pr_auc": None,
                "note": "too few evaluable episodes or only one class present"}
    return {"n": int(x.size), "n_same": int(y.sum()), "n_diff": int((1 - y).sum()),
            "roc_auc": round(float(roc_auc_score(y, x)), 4),
            "pr_auc": round(float(average_precision_score(y, x)), 4),
            "same_median": round(float(np.median(x[y == 1])), 4),
            "diff_median": round(float(np.median(x[y == 0])), 4),
            "same_range": [round(float(x[y == 1].min()), 4),
                           round(float(x[y == 1].max()), 4)],
            "diff_range": [round(float(x[y == 0].min()), 4),
                           round(float(x[y == 0].max()), 4)]}


def overlap(sims, labels) -> dict:
    """How much of the two distributions actually overlap - the number that decides
    whether a threshold can exist at all."""
    s = np.array([v for v, l in zip(sims, labels) if l == SAME and v is not None], float)
    d = np.array([v for v, l in zip(sims, labels) if l == DIFF and v is not None], float)
    if s.size < 2 or d.size < 2:
        return {"note": "too few episodes"}
    lo, hi = max(s.min(), d.min()), min(s.max(), d.max())
    return {"same_n": int(s.size), "diff_n": int(d.size),
            "overlap_interval": [round(float(lo), 4), round(float(hi), 4)],
            "share_of_same_inside_overlap": round(
                float(((s >= lo) & (s <= hi)).mean()), 4),
            "share_of_different_inside_overlap": round(
                float(((d >= lo) & (d <= hi)).mean()), 4),
            "separable": bool(lo > hi)}


def best_operating_point(sims, labels) -> dict:
    """Best F1 threshold on the supplied (DEVELOPMENT) episodes only."""
    pairs = [(v, l) for v, l in zip(sims, labels) if v is not None and l in (SAME, DIFF)]
    if not pairs:
        return {"note": "no evaluable episodes"}
    best = None
    for thr in sorted({round(v, 3) for v, _ in pairs}):
        tp = sum(1 for v, l in pairs if v >= thr and l == SAME)
        fp = sum(1 for v, l in pairs if v >= thr and l == DIFF)
        fn = sum(1 for v, l in pairs if v < thr and l == SAME)
        p = tp / (tp + fp) if (tp + fp) else 0.0
        r = tp / (tp + fn) if (tp + fn) else 0.0
        f1 = 2 * p * r / (p + r) if (p + r) else 0.0
        row = {"threshold": thr, "precision": round(p, 4), "recall": round(r, 4),
               "f1": round(f1, 4), "false_merges": fp}
        if best is None or row["f1"] > best["f1"]:
            best = row
    return best


def bootstrap_auc(sims, labels, episodes, n_boot=2000, seed=20260824) -> list:
    """Percentile CI on ROC-AUC, resampling EPISODES - the independent unit here."""
    from sklearn.metrics import roc_auc_score
    x = np.array(sims, float)
    y = np.array([1 if l == SAME else 0 for l in labels], int)
    m = np.isfinite(x)
    x, y = x[m], y[m]
    if x.size < 8 or len(set(y.tolist())) < 2:
        return [None, None]
    rng = np.random.default_rng(seed)
    vals = []
    for _ in range(n_boot):
        idx = rng.integers(0, x.size, x.size)
        if len(set(y[idx].tolist())) < 2:
            continue
        vals.append(roc_auc_score(y[idx], x[idx]))
    if not vals:
        return [None, None]
    return [round(float(np.percentile(vals, 2.5)), 4),
            round(float(np.percentile(vals, 97.5)), 4)]


def stratified(rows) -> dict:
    def block(sel, name):
        sub = [r for r in rows if sel(r) and r["similarity"] is not None]
        return {"stratum": name, **roc_pr([r["similarity"] for r in sub],
                                          [r["label"] for r in sub])}
    return {
        "short_gap_le_30": block(lambda r: r["gap_frames"] <= 30, "gap<=30"),
        "long_gap_gt_30": block(lambda r: r["gap_frames"] > 30, "gap>30"),
        "large_boxes": block(lambda r: (r["old_box_height"] or 0) >= 250,
                             "old box height >= 250 px"),
        "small_boxes": block(lambda r: 0 < (r["old_box_height"] or 0) < 250,
                             "old box height < 250 px"),
        "court_valid_both_ends": block(lambda r: r["court_valid_both_ends"],
                                       "court valid both ends"),
        "court_unavailable": block(lambda r: not r["court_valid_both_ends"],
                                   "court unavailable"),
        "note": "near/far side and uniform similarity are NOT separable strata in this "
                "corpus: there is no per-player uniform annotation, and the near/far "
                "labels derived from the court model failed a perspective sanity check "
                "in the pose task. Reported as NOT_MEASURED rather than guessed.",
    }


# ---------------------------------------------- does it help the calibrated model?
def calibrate_similarity(sims, labels) -> Optional[dict]:
    """
    Map raw cosine similarity onto a decision score, fitted on DEVELOPMENT.

    WHY THIS IS NECESSARY AND NOT A THUMB ON THE SCALE. The other evidence components are
    exponential decays that span [0, 1] and cross the decision threshold in the middle of
    their range. Raw cosine similarities here live in a narrow band near 0.8, so dropping
    one into the same weighted mean would push every combined score above any threshold
    chosen for a decay - which is a statement about incompatible scales, not about whether
    appearance carries identity information. A one-dimensional logistic puts it on a
    comparable footing using two parameters fitted on development only.
    """
    from sklearn.linear_model import LogisticRegression
    x = np.array([[v] for v, l in zip(sims, labels)
                  if v is not None and l in (SAME, DIFF)], float)
    y = np.array([1 if l == SAME else 0 for v, l in zip(sims, labels)
                  if v is not None and l in (SAME, DIFF)], int)
    if x.shape[0] < 8 or len(set(y.tolist())) < 2:
        return None
    lr = LogisticRegression(C=1.0).fit(x, y)
    return {"coef": float(lr.coef_[0][0]), "intercept": float(lr.intercept_[0]),
            "fitted_on": "development episodes only", "n": int(x.shape[0])}


def apply_calibration(sim, cal) -> Optional[float]:
    if sim is None or cal is None:
        return None
    z = cal["coef"] * float(sim) + cal["intercept"]
    return float(1.0 / (1.0 + math.exp(-max(min(z, 60.0), -60.0))))


# Profiles that USE appearance. Compared against the geometry-only profiles on equal
# terms - same sweep, same folds, same selection rule.
APPEARANCE_PROFILES = {
    "APPEARANCE_ONLY": {"appearance": 1.0},
    "COURT_PLUS_APPEARANCE": {"court_position": 1.0, "appearance": 1.0},
    "COURT_MAJOR_APPEARANCE_MINOR": {"court_position": 1.0, "appearance": 0.35},
    "APPEARANCE_PLUS_SPATIAL": {"appearance": 1.0, "spatial": 0.5},
    "ALL_EVIDENCE": {"court_position": 1.0, "appearance": 1.0, "spatial": 0.5,
                     "temporal": 0.25},
}


def incremental_value(rows, sims_by_episode, cal) -> dict:
    """
    THE question that decides promotion, asked fairly.

    Not "does bolting appearance onto the selected model help" - that model was selected
    without it, and its threshold was chosen for a court-only score. Instead: re-run the
    ENTIRE selection sweep with appearance-bearing profiles added, under the same rule
    and the same leave-one-segment-out folds, and ask whether the best configuration that
    USES appearance beats the best one that does not.

    If a second network cannot win its place under the same rules the free evidence had
    to satisfy, it has not earned the VRAM.
    """
    import scripts.calibrate_identity as CAL
    enriched = []
    for r in rows:
        rr = dict(r)
        rr["_appearance"] = apply_calibration(sims_by_episode.get(r["episode_id"]), cal)
        enriched.append(rr)

    orig = CAL.features_of

    def patched(row):
        f = orig(row)
        f["appearance_similarity"] = row.get("_appearance")
        return f

    temporal = CAL.temporal_model_from_gaps(enriched)

    def sweep(profiles):
        best = None
        for name, weights in profiles.items():
            for ct in CAL.KERNEL_GRID["court_tau_m"]:
                for pt in CAL.KERNEL_GRID["position_tau_h"]:
                    kern = {"court_tau_m": ct, "position_tau_h": pt,
                            "scale_tau_log": 0.35}
                    for thr in CAL.THRESHOLDS:
                        for mg in CAL.MARGINS:
                            m = CAL.build_model(temporal, kern, weights, thr, mg)
                            res = loso(enriched, m)
                            if not CAL.feasible(res, CAL.SELECTION_RULE):
                                continue
                            row = {"profile": name, "kernels": kern, "threshold": thr,
                                   "margin": mg,
                                   "same": res[SAME], "diff": res[DIFF],
                                   "false_merges": res["false_merges"],
                                   "no_decision_rate": res["no_decision_rate"]}
                            if best is None or (row["same"]["f1"] or 0) > (
                                    best["same"]["f1"] or 0):
                                best = row
        return best

    CAL.features_of = patched
    try:
        without = sweep(CAL.WEIGHT_PROFILES)
        with_app = sweep({**CAL.WEIGHT_PROFILES, **APPEARANCE_PROFILES})
    finally:
        CAL.features_of = orig

    uses_app = bool(with_app and any(
        v > 0 for k, v in {**CAL.WEIGHT_PROFILES,
                           **APPEARANCE_PROFILES}[with_app["profile"]].items()
        if k == "appearance"))
    d_f1 = round((with_app["same"]["f1"] or 0) - (without["same"]["f1"] or 0), 4) \
        if (with_app and without) else None
    return {
        "calibration": cal,
        "best_without_appearance": without,
        "best_with_appearance_available": with_app,
        "winner_uses_appearance": uses_app,
        "delta_same_f1": d_f1,
        "delta_false_merges": (with_app["false_merges"] - without["false_merges"]
                               if (with_app and without) else None),
        "delta_no_decision_rate": (round((with_app["no_decision_rate"] or 0)
                                         - (without["no_decision_rate"] or 0), 4)
                                   if (with_app and without) else None),
        "reading": ("appearance wins a place in the best configuration"
                    if uses_app and (d_f1 or 0) > 0 else
                    "the best configuration with appearance available is no better than "
                    "the best without it, so appearance has not earned its cost"),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--backends", nargs="*", default=[HSV_HISTOGRAM, RESNET50_IMAGENET])
    ap.add_argument("--decide-on", default="development", choices=["development"])
    a = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)

    rows = joined()
    with open(os.path.join(HERE, "identity_model.json"), encoding="utf-8") as f:
        model = json.load(f)

    doc = {
        "protocol": {
            "observations_per_side": N_OBS,
            "reliability_rule": "confirmed observations with real detector evidence; "
                                "predicted-only observations excluded",
            "crop": "torso band, 15%-60% of box height",
            "aggregation": "quality-weighted mean of L2-normalised embeddings, weighted "
                           "by detector confidence",
            "decision_split": "DEVELOPMENT (video1 + video2) only",
            "frozen_test_video": TEST_VIDEO,
        },
        "backends": {},
    }

    for backend in a.backends:
        print(f"\n=== backend {backend}", flush=True)
        emb = AppearanceEmbedder(mode=EXPERIMENTAL, backend=backend,
                                 device="cuda" if backend == RESNET50_IMAGENET else "cpu")
        res = episode_similarity(rows, emb)
        sims_by_ep = {r["episode_id"]: r["similarity"] for r in res}

        dev = [r for r in res if r["video_id"] in DEV_VIDEOS and r["label"] in (SAME, DIFF)]
        allr = [r for r in res if r["label"] in (SAME, DIFF)]
        dev_rows = [r for r in rows if r["video_id"] in DEV_VIDEOS]

        dev_sims = [r["similarity"] for r in dev]
        dev_labs = [r["label"] for r in dev]
        op = best_operating_point(dev_sims, dev_labs)
        cal = calibrate_similarity(dev_sims, dev_labs)
        inc = incremental_value(dev_rows, sims_by_ep, cal)

        entry = {
            "meta": emb.meta(),
            "episodes_scored": len(res),
            "similarity_unavailable": sum(1 for r in res if r["similarity"] is None),
            "development": {
                "roc_pr": roc_pr(dev_sims, dev_labs),
                "roc_auc_ci95_by_episode": bootstrap_auc(
                    dev_sims, dev_labs, [r["episode_id"] for r in dev]),
                "distribution_overlap": overlap(dev_sims, dev_labs),
                "best_operating_point": op,
            },
            "all_episodes_reported_not_used_for_decisions": {
                "roc_pr": roc_pr([r["similarity"] for r in allr],
                                 [r["label"] for r in allr]),
            },
            "stratified_development": stratified(dev),
            "incremental_value_by_full_reselection": inc,
            "per_episode": res,
        }
        doc["backends"][backend] = entry

        d = entry["development"]["roc_pr"]
        print(f"  DEV ROC-AUC {d.get('roc_auc')}  PR-AUC {d.get('pr_auc')}  "
              f"CI {entry['development']['roc_auc_ci95_by_episode']}", flush=True)
        print(f"  medians: SAME {d.get('same_median')}  DIFF {d.get('diff_median')}",
              flush=True)
        print(f"  best dev operating point (appearance alone): {json.dumps(op)}",
              flush=True)
        bw, ba = inc["best_without_appearance"], inc["best_with_appearance_available"]
        print(f"  re-selection WITHOUT appearance: {bw['profile']} "
              f"SAME F1 {bw['same']['f1']} fm {bw['false_merges']} "
              f"nodec {bw['no_decision_rate']}", flush=True)
        print(f"  re-selection WITH appearance:    {ba['profile']} "
              f"SAME F1 {ba['same']['f1']} fm {ba['false_merges']} "
              f"nodec {ba['no_decision_rate']}", flush=True)
        print(f"  winner uses appearance: {inc['winner_uses_appearance']}  "
              f"dSAME_F1 {inc['delta_same_f1']:+}", flush=True)

    # ---- the verdict, from DEVELOPMENT only
    verdicts = {}
    for backend, e in doc["backends"].items():
        auc = e["development"]["roc_pr"].get("roc_auc")
        ci = e["development"]["roc_auc_ci95_by_episode"]
        inc = e["incremental_value_by_full_reselection"]
        helps = bool(inc["winner_uses_appearance"] and (inc["delta_same_f1"] or 0) > 0
                     and (inc["delta_false_merges"] or 0) <= 0)
        informative = auc is not None and ci[0] is not None and ci[0] > 0.5
        verdicts[backend] = {
            "roc_auc": auc, "roc_auc_ci95": ci,
            "separates_better_than_chance_at_95pct": bool(informative),
            "winner_uses_appearance": inc["winner_uses_appearance"],
            "delta_same_f1_after_full_reselection": inc["delta_same_f1"],
            "delta_false_merges": inc["delta_false_merges"],
            "delta_no_decision_rate": inc["delta_no_decision_rate"],
            "improves_the_selected_model": helps,
            "verdict": ("PROMOTE" if (informative and helps) else "DO_NOT_PROMOTE"),
            "note": ("appearance is INFORMATIVE in isolation but does not improve the "
                     "selected decision" if informative and not helps else None),
        }
    doc["verdicts"] = verdicts
    doc["decision"] = ("PROMOTE" if any(v["verdict"] == "PROMOTE"
                                        for v in verdicts.values())
                       else "DO_NOT_PROMOTE")
    p = os.path.join(OUT, "appearance_experiment.json")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1)
    print(f"\nVERDICTS: {json.dumps(verdicts, indent=1)}")
    print(f"DECISION: {doc['decision']}\n-> {p}")


if __name__ == "__main__":
    main()
