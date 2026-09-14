"""
STEP 1 - audit the CURRENT identity state, before anything new is built.

    python scripts/identity_audit.py

WHAT THIS IS AND IS NOT
    It is a measurement of the system as it stands today: how often tracks fragment, how
    long predicted-only tracks live, what the temporal gap distribution actually looks
    like, and how the shipped continuity classifier scores against the frozen 56-episode
    ground truth. It is not a proposal and it changes nothing.

WHY IT READS STORED ARTEFACTS RATHER THAN RE-RUNNING THE PIPELINE
    The 56-episode ground truth was labelled against ONE specific set of tracker outputs -
    11 segments, 46,050 frames, stored per frame in
    `outputs/identity_ground_truth/candidates/segments/`. Re-running the tracker would
    produce different track ids and the labels would no longer refer to anything. The
    stored frames, tracker events and lifecycle records ARE the object under audit.

THE LABELS ARE NOT TOUCHED
    `ground_truth_identity_continuity.json` is read-only here. The question it answers
    stays exactly "are the old track and the new track the same physical player?", and
    nothing in this file re-labels, re-weights or drops an episode to make a number move.
"""
from __future__ import annotations

import collections
import glob
import json
import math
import os
import sys
from typing import Dict, List

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

GT_DIR = os.path.join(HERE, "outputs", "identity_ground_truth")
LABELS = os.path.join(GT_DIR, "labels", "ground_truth_identity_continuity.json")
CANDIDATES = os.path.join(GT_DIR, "candidates", "all_candidate_pairs.json")
ANALYSIS = os.path.join(GT_DIR, "candidates", "analysis")
SEGMENTS = os.path.join(GT_DIR, "candidates", "segments")
OUT = os.path.join(HERE, "outputs", "identity")

SAME = "SAME_PLAYER"
DIFF = "DIFFERENT_PLAYER"
UNC = "UNCERTAIN"


def load_ground_truth() -> dict:
    with open(LABELS, encoding="utf-8") as f:
        d = json.load(f)
    if not d.get("frozen"):
        raise SystemExit("the ground-truth file is not marked frozen; refusing to audit "
                         "against a moving target")
    return d


def load_candidates() -> dict:
    with open(CANDIDATES, encoding="utf-8") as f:
        return json.load(f)


def joined() -> List[dict]:
    """
    One row per labelled episode: the frozen label plus the measured geometry.

    The join is on `episode_id`, and an episode present in one file and not the other is
    reported rather than dropped silently - a shrinking denominator is how an evaluation
    quietly stops meaning what it says.
    """
    gt = load_ground_truth()
    cand = load_candidates()
    # The two files number their episodes independently - the labels use `episode_001`,
    # the candidate pool uses `video1_s180_ep001` - so the join is on the natural key of
    # the thing being labelled: which pair of tracks, in which segment. That key is what
    # the reviewer actually looked at.
    geo = {(e["segment_id"], e["old_track_id"], e["new_track_id"]): e
           for e in cand["episodes"]}
    rows, missing = [], []
    for ep in gt["episodes"]:
        key = (ep["segment_id"], ep["old_track_id"], ep["new_track_id"])
        g = geo.get(key)
        if g is None:
            missing.append(ep["episode_id"])
            continue
        if g["gap_frames"] != ep["gap_frames"]:
            raise SystemExit(f"{ep['episode_id']} joined to a candidate with a different "
                             f"gap ({g['gap_frames']} vs {ep['gap_frames']}) - the join "
                             f"key is not identifying the same episode")
        rows.append({**ep, "geometry": g["geometry"], "strata": g["strata"],
                     "candidate_episode_id": g["episode_id"]})
    if missing:
        print(f"WARNING: {len(missing)} labelled episodes have no stored geometry: "
              f"{missing[:5]}", flush=True)
    return rows


def describe(vals, name) -> dict:
    v = np.array([x for x in vals if x is not None and np.isfinite(x)], float)
    if not v.size:
        return {"feature": name, "n": 0}
    return {"feature": name, "n": int(v.size),
            "mean": round(float(v.mean()), 3),
            "min": round(float(v.min()), 3), "max": round(float(v.max()), 3),
            **{f"p{q}": round(float(np.percentile(v, q)), 3)
               for q in (5, 25, 50, 75, 95)}}


# ------------------------------------------------------------------ tracker health
def tracker_health() -> dict:
    """
    Fragmentation, switches, replacements, tentative tracks, predicted-only lifetime -
    recomputed from the stored per-segment analyses rather than taken from any summary.
    """
    per_segment, totals = [], collections.Counter()
    pred_only_life, frag_gaps, track_durations = [], [], []
    term = collections.Counter()
    tail_src = collections.Counter()
    for path in sorted(glob.glob(os.path.join(ANALYSIS, "*_analysis.json"))):
        with open(path, encoding="utf-8") as f:
            a = json.load(f)
        meta = a["meta"]
        recs = a["lifecycle_records"]
        ev = collections.Counter(e["event"] for e in a["tracker_events"])
        frames = int(meta["frames_processed"])
        fps = float(meta["fps"])
        shots = len(a["shot_boundaries"]) + 1
        # A track whose observations were NEVER a real detection lived on prediction alone.
        pure_pred = [r for r in recs if r["n_high_confidence"] == 0 and r["n_recovered"] == 0]
        for r in pure_pred:
            pred_only_life.append(r["duration_frames"])
        for r in recs:
            track_durations.append(r["duration_frames"])
            term[r.get("termination_reason") or "UNKNOWN"] += 1
            tail_src[r["last_detection_source"]] += 1
        frag = [e for e in a["events"] if e["classification"] == "TRACK_FRAGMENTATION"]
        for e in frag:
            g = e.get("evidence", {}).get("temporal_gap_frames")
            if g is not None:
                frag_gaps.append(g)
        row = {
            "segment": a["tag"],
            "frames": frames, "fps": round(fps, 3),
            "minutes": round(frames / fps / 60.0, 2),
            "shots": shots,
            "shot_boundaries": len(a["shot_boundaries"]),
            "dissolves": len(a["dissolves"]),
            "lifecycle_records": len(recs),
            "player_tracks": sum(1 for r in recs if r["was_player"]),
            "tracks_created": int(ev.get("track_created", 0)),
            "tracks_confirmed": int(ev.get("track_confirmed", 0)),
            "tracks_lost": int(ev.get("track_lost", 0)),
            "tracks_recovered": int(ev.get("track_recovered", 0)),
            "tracks_removed": int(ev.get("track_removed", 0)),
            # A track created but never confirmed stayed TENTATIVE for its whole life.
            "tentative_never_confirmed": max(int(ev.get("track_created", 0))
                                             - int(ev.get("track_confirmed", 0)), 0),
            "predicted_only_tracks": len(pure_pred),
            "court_invalid_frames": int(ev.get("court_invalid", 0)),
            "court_invalid_share": round(int(ev.get("court_invalid", 0))
                                         / max(frames, 1), 4),
            "candidate_pairs": len(a["candidate_pairs"]),
            "classified_fragmentation": len(frag),
            "classified_true_id_switch": sum(
                1 for e in a["events"] if e["classification"] == "TRUE_ID_SWITCH"),
            "classified_ambiguous": sum(
                1 for e in a["events"] if e["classification"] == "AMBIGUOUS"),
            "recovery_events": meta.get("n_recovery_events"),
            "recovery_rejections": meta.get("n_recovery_rejections"),
        }
        row["fragmentation_per_minute"] = round(
            row["classified_fragmentation"] / max(row["minutes"], 1e-9), 3)
        row["new_tracks_per_minute"] = round(
            row["tracks_created"] / max(row["minutes"], 1e-9), 3)
        per_segment.append(row)
        for k, v in row.items():
            if isinstance(v, (int, float)) and k not in ("fps", "minutes"):
                totals[k] += v

    return {
        "per_segment": per_segment,
        "pooled": {
            "segments": len(per_segment),
            "frames": int(totals["frames"]),
            "minutes": round(sum(r["minutes"] for r in per_segment), 2),
            "tracks_created": int(totals["tracks_created"]),
            "tracks_confirmed": int(totals["tracks_confirmed"]),
            "tentative_never_confirmed": int(totals["tentative_never_confirmed"]),
            "tracks_lost": int(totals["tracks_lost"]),
            "tracks_recovered": int(totals["tracks_recovered"]),
            "tracks_removed": int(totals["tracks_removed"]),
            "predicted_only_tracks": int(totals["predicted_only_tracks"]),
            "shot_boundaries": int(totals["shot_boundaries"]),
            "dissolves": int(totals["dissolves"]),
            "candidate_pairs": int(totals["candidate_pairs"]),
            "classified_fragmentation": int(totals["classified_fragmentation"]),
            "classified_true_id_switch": int(totals["classified_true_id_switch"]),
            "classified_ambiguous": int(totals["classified_ambiguous"]),
            "court_invalid_share": round(int(totals["court_invalid_frames"])
                                         / max(int(totals["frames"]), 1), 4),
            "new_tracks_per_minute": round(
                int(totals["tracks_created"])
                / max(sum(r["minutes"] for r in per_segment), 1e-9), 3),
        },
        "distributions": {
            "track_duration_frames": describe(track_durations, "track_duration_frames"),
            "predicted_only_track_lifetime_frames": describe(
                pred_only_life, "predicted_only_track_lifetime_frames"),
            "classified_fragmentation_gap_frames": describe(
                frag_gaps, "classified_fragmentation_gap_frames"),
        },
        "termination_reasons": {k: int(v) for k, v in term.most_common()},
        "detection_source_at_track_end": {k: int(v) for k, v in tail_src.most_common()},
    }


# ------------------------------------------------------------- per-frame conditions
def frame_conditions() -> dict:
    """Box sizes, simultaneous player counts and court validity, from the stored frames."""
    heights, widths, counts, court_valid = [], [], [], 0
    n_frames = 0
    by_source = collections.Counter()
    per_video_counts = collections.defaultdict(collections.Counter)
    for path in sorted(glob.glob(os.path.join(SEGMENTS, "*_frames.json"))):
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        vid = os.path.basename(path).split("_")[0]
        for fr in d["frames"]:
            n_frames += 1
            court_valid += bool(fr["court_valid"])
            ps = fr["players"]
            counts.append(len(ps))
            per_video_counts[vid][len(ps)] += 1
            for p in ps:
                x1, y1, x2, y2 = p["bbox_xyxy"]
                heights.append(y2 - y1)
                widths.append(x2 - x1)
                by_source[p["detection_source"]] += 1
    return {
        "frames": n_frames,
        "court_valid_frames": court_valid,
        "court_valid_share": round(court_valid / max(n_frames, 1), 4),
        "player_box_height_px": describe(heights, "player_box_height_px"),
        "player_box_width_px": describe(widths, "player_box_width_px"),
        "simultaneous_players": {
            **describe(counts, "simultaneous_players"),
            "histogram": {str(k): int(v)
                          for k, v in sorted(collections.Counter(counts).items())},
        },
        "per_video_player_count_histogram": {
            v: {str(k): int(c) for k, c in sorted(h.items())}
            for v, h in sorted(per_video_counts.items())},
        "observation_provenance": {k: int(v) for k, v in by_source.most_common()},
    }


# --------------------------------------------------------- the labelled episode set
def episode_audit(rows) -> dict:
    by_label = collections.Counter(r["final_label"] for r in rows)
    out = {"n_episodes": len(rows), "label_counts": {k: int(v)
                                                     for k, v in by_label.items()}}

    def sub(label):
        return [r for r in rows if r["final_label"] == label]

    # ---- THE distribution the whole temporal model depends on
    out["temporal_gap_frames"] = {
        lab: describe([r["gap_frames"] for r in sub(lab)], f"gap_{lab}")
        for lab in (SAME, DIFF, UNC)}
    out["temporal_gap_histogram"] = {
        lab: {k: int(v) for k, v in sorted(collections.Counter(
            _gap_bin(r["gap_frames"]) for r in sub(lab)).items())}
        for lab in (SAME, DIFF, UNC)}

    g = lambda r, k: r["geometry"].get(k)                              # noqa: E731
    for key, name in (("prediction_distance_h", "prediction_distance_player_heights"),
                      ("prediction_distance_px", "prediction_distance_px"),
                      ("court_distance_m", "court_distance_m"),
                      ("bbox_height_ratio", "bbox_height_ratio"),
                      ("motion_cosine", "motion_cosine"),
                      ("nearest_other_player_h", "nearest_other_player_heights"),
                      ("n_players_at_birth", "n_players_at_birth")):
        out[name] = {lab: describe([g(r, key) for r in sub(lab)], f"{name}_{lab}")
                     for lab in (SAME, DIFF)}

    out["court_valid_both_ends"] = {
        lab: {"yes": sum(1 for r in sub(lab) if g(r, "court_valid_both_ends")),
              "no": sum(1 for r in sub(lab) if not g(r, "court_valid_both_ends"))}
        for lab in (SAME, DIFF, UNC)}
    out["old_track_termination_source"] = {
        lab: dict(collections.Counter(g(r, "old_termination_source") for r in sub(lab)))
        for lab in (SAME, DIFF)}
    out["strata_by_label"] = {
        s: {lab: dict(collections.Counter(r["strata"][s] for r in sub(lab)))
            for lab in (SAME, DIFF)}
        for s in rows[0]["strata"]}
    out["by_video"] = {
        v: dict(collections.Counter(r["final_label"] for r in rows if r["video_id"] == v))
        for v in sorted({r["video_id"] for r in rows})}
    out["by_segment"] = {
        s: dict(collections.Counter(r["final_label"] for r in rows
                                    if r["segment_id"] == s))
        for s in sorted({r["segment_id"] for r in rows})}
    out["secondary_evidence_counts"] = {
        lab: dict(collections.Counter(
            e for r in sub(lab) for e in (r.get("secondary_evidence") or [])))
        for lab in (SAME, DIFF, UNC)}
    return out


def _gap_bin(g):
    for lo, hi in ((0, 5), (6, 15), (16, 30), (31, 60), (61, 120)):
        if lo <= g <= hi:
            return f"{lo}-{hi}"
    return "121+"


# ------------------------------------------------- the shipped classifier's baseline
def shipped_baseline(rows) -> dict:
    """
    Re-derive the shipped classifier's score against the frozen labels.

    Read from the stored evaluation rather than re-run, because the classifier's inputs
    are the same stored analyses and re-running would only reproduce them - but the
    numbers are recomputed from the confusion matrix here so the report never quotes a
    summary it did not itself check.
    """
    p = os.path.join(GT_DIR, "evaluation", "confusion_matrix.json")
    with open(p, encoding="utf-8") as f:
        cm = json.load(f)["matrix"]

    def prf(label):
        tp = cm[label][label]
        fn = sum(v for k, v in cm[label].items() if k != label and k != "AMBIGUOUS")
        fp = sum(cm[o][label] for o in cm if o != label and label in cm[o])
        prec = tp / (tp + fp) if (tp + fp) else None
        rec = tp / (tp + fn) if (tp + fn) else None
        f1 = (2 * prec * rec / (prec + rec)) if (prec and rec) else 0.0
        return {"tp": tp, "fp": fp, "fn": fn,
                "precision": None if prec is None else round(prec, 4),
                "recall": None if rec is None else round(rec, 4),
                "f1": round(f1, 4)}

    scored = sum(cm[r][c] for r in (SAME, DIFF) for c in cm[r])
    correct = cm[SAME][SAME] + cm[DIFF][DIFF]
    amb = sum(cm[r].get("AMBIGUOUS", 0) for r in cm)
    return {
        "source": "outputs/identity_ground_truth/evaluation/confusion_matrix.json",
        "confusion_matrix": cm,
        SAME: prf(SAME),
        DIFF: prf(DIFF),
        "accuracy_over_labelled_excluding_uncertain": round(correct / max(scored, 1), 4),
        "ambiguous_rate": round(amb / max(sum(sum(v.values()) for v in cm.values()), 1), 4),
        "false_merge_count": cm[DIFF][SAME],
        "false_split_count": cm[SAME][DIFF],
        "headline": (f"SAME_PLAYER recall {prf(SAME)['recall']} - the classifier detects "
                     f"{cm[SAME][SAME]} of {sum(cm[SAME].values())} real continuations"),
    }


# ---------------------------------------------- why the temporal term cannot fire
def temporal_defect(rows, max_lost_frames=30) -> dict:
    """
    Quantify the structural defect, on this data, rather than restating it.

    `temporal_score = exp(-(gap-1) / (max_lost_frames/2))` is evaluated at each labelled
    episode's actual gap. The point is not that the constant is badly chosen - it is that
    a fragmentation episode can only EXIST when the gap exceeded what the tracker could
    bridge, so a prior anchored to that same window is dead for every episode the
    analysis exists to find.
    """
    tau = max(max_lost_frames / 2.0, 1.0)
    out = {}
    for lab in (SAME, DIFF):
        sc = [math.exp(-max(r["gap_frames"] - 1, 0) / tau)
              for r in rows if r["final_label"] == lab]
        gaps = [r["gap_frames"] for r in rows if r["final_label"] == lab]
        out[lab] = {
            "n": len(sc),
            "temporal_score": describe(sc, f"temporal_score_{lab}"),
            "gaps_beyond_tracker_window": sum(1 for g in gaps if g > max_lost_frames),
            "share_beyond_tracker_window": round(
                sum(1 for g in gaps if g > max_lost_frames) / max(len(gaps), 1), 4),
        }
    return {
        "formula": "exp(-(gap - 1) / (tracker.max_lost_frames / 2))",
        "tracker_max_lost_frames": max_lost_frames,
        "tau": tau,
        "by_label": out,
        "diagnosis": (
            "the temporal prior is anchored to the TRACK SURVIVAL window, but a "
            "continuation episode exists only because the gap EXCEEDED that window - "
            "otherwise the tracker would have re-associated and no new id would have "
            "been born. The two windows are different quantities and must be configured "
            "independently."),
    }


# ------------------------------------------------------------ separability of signals
def signal_separability(rows) -> dict:
    """
    ROC-AUC of every single geometric signal for SAME vs DIFFERENT, as it stands today.

    This is the honest starting point for STEP 2: it says which evidence already carries
    information and which does not, before anything is added.
    """
    same = [r for r in rows if r["final_label"] == SAME]
    diff = [r for r in rows if r["final_label"] == DIFF]

    def auc(key, higher_is_same, transform=None):
        def val(r):
            v = r["gap_frames"] if key == "gap_frames" else r["geometry"].get(key)
            if v is None or (isinstance(v, float) and not math.isfinite(v)):
                return None
            return transform(v) if transform else v
        a = [val(r) for r in same]
        b = [val(r) for r in diff]
        a = [x for x in a if x is not None]
        b = [x for x in b if x is not None]
        if len(a) < 3 or len(b) < 3:
            return {"signal": key, "n_same": len(a), "n_diff": len(b), "auc": None,
                    "note": "too few evaluable episodes"}
        wins = sum(1 for x in a for y in b if (x > y) == higher_is_same)
        ties = sum(1 for x in a for y in b if x == y)
        val_auc = (wins + 0.5 * ties) / (len(a) * len(b))
        return {"signal": key, "n_same": len(a), "n_diff": len(b),
                "auc": round(float(val_auc), 4),
                "same_median": round(float(np.median(a)), 4),
                "diff_median": round(float(np.median(b)), 4),
                "evaluable_share": round((len(a) + len(b)) / max(len(same) + len(diff), 1),
                                         4)}

    rows_out = [
        auc("gap_frames", higher_is_same=False),
        auc("prediction_distance_h", higher_is_same=False),
        auc("prediction_distance_px", higher_is_same=False),
        auc("court_distance_m", higher_is_same=False),
        auc("bbox_height_ratio", higher_is_same=True, transform=lambda v: -abs(math.log(max(v, 1e-6)))),
        auc("motion_cosine", higher_is_same=True),
        auc("nearest_other_player_h", higher_is_same=True),
        auc("n_players_at_birth", higher_is_same=False),
    ]
    return {"note": "AUC 0.5 is chance; the sign convention is applied so >0.5 always "
                    "means the signal supports SAME_PLAYER in the stated direction",
            "signals": sorted(rows_out, key=lambda r: -(r["auc"] or 0))}


def main():
    os.makedirs(OUT, exist_ok=True)
    rows = joined()
    gt = load_ground_truth()

    doc = {
        "question": gt["question"],
        "ground_truth": {
            "file": os.path.relpath(LABELS, HERE).replace("\\", "/"),
            "frozen": True,
            "episodes": gt["n_episodes"],
            "counts": gt["counts"],
            "double_reviewed": gt["n_double_reviewed"],
            "pass_disagreements": gt["n_pass_disagreements"],
            "labels_modified_by_this_audit": False,
        },
        "tracker_health": tracker_health(),
        "frame_conditions": frame_conditions(),
        "episode_audit": episode_audit(rows),
        "shipped_classifier_baseline": shipped_baseline(rows),
        "temporal_model_defect": temporal_defect(rows),
        "signal_separability": signal_separability(rows),
    }
    p = os.path.join(OUT, "audit.json")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1)

    th, fc = doc["tracker_health"]["pooled"], doc["frame_conditions"]
    b = doc["shipped_classifier_baseline"]
    print(f"\n=== TRACKER HEALTH ({th['segments']} segments, {th['frames']} frames, "
          f"{th['minutes']} min)")
    print(f"  tracks created {th['tracks_created']}  confirmed {th['tracks_confirmed']}  "
          f"never confirmed {th['tentative_never_confirmed']}")
    print(f"  lost {th['tracks_lost']}  recovered {th['tracks_recovered']}  "
          f"removed {th['tracks_removed']}  predicted-only {th['predicted_only_tracks']}")
    print(f"  new tracks/min {th['new_tracks_per_minute']}  shot boundaries "
          f"{th['shot_boundaries']} ({th['dissolves']} dissolves)")
    print(f"  court invalid share {th['court_invalid_share']}  "
          f"(frames: court valid {fc['court_valid_share']})")
    print(f"  candidate pairs {th['candidate_pairs']}  classified fragmentation "
          f"{th['classified_fragmentation']}  true switches "
          f"{th['classified_true_id_switch']}  ambiguous {th['classified_ambiguous']}")
    print(f"\n=== SHIPPED CLASSIFIER vs FROZEN LABELS")
    print(f"  {b['headline']}")
    for lab in (SAME, DIFF):
        r = b[lab]
        print(f"  {lab:17s} P {r['precision']}  R {r['recall']}  F1 {r['f1']}")
    print(f"  false merges {b['false_merge_count']}  false splits "
          f"{b['false_split_count']}  ambiguous rate {b['ambiguous_rate']}")
    print(f"\n=== TEMPORAL GAPS (the model's input)")
    for lab in (SAME, DIFF):
        d = doc["episode_audit"]["temporal_gap_frames"][lab]
        t = doc["temporal_model_defect"]["by_label"][lab]
        print(f"  {lab:17s} n={d['n']:2d}  median {d['p50']:6.1f}  p95 {d['p95']:6.1f}  "
              f"beyond tracker window {t['share_beyond_tracker_window']:.0%}  "
              f"temporal_score median {t['temporal_score']['p50']}")
    print(f"\n=== SIGNAL SEPARABILITY (AUC, 0.5 = chance)")
    for s in doc["signal_separability"]["signals"]:
        print(f"  {s['signal']:28s} AUC {s['auc']}  "
              f"(same n={s['n_same']}, diff n={s['n_diff']})")
    print(f"\n-> {p}")


if __name__ == "__main__":
    main()
