"""
Ground-truth construction and evaluation for identity continuity.

WHY THIS MODULE EXISTS
    The previous validation asked the wrong question. It reused seven events from the
    detection-recovery audit, whose question was "did recovery INTRODUCE this ID switch?".
    An event present in both the baseline and the recovery run was labelled false there -
    correctly, for that question - but that says nothing about whether the two tracks
    belong to the same person. Two of the seven labels are therefore unusable here, and
    two more named track ids (10 and 17) that never existed as confirmed tracks at all.

    This module answers exactly one question per episode:

        ARE THE OLD TRACK AND THE NEW TRACK THE SAME PHYSICAL PLAYER?

SEPARATION OF GROUND TRUTH FROM MODEL OUTPUT
    Nothing in an Episode carries a fragmentation score, a classifier verdict, a
    threshold or a model confidence. `Episode.blind()` is what the review packet and the
    labelling tool see, and it is asserted score-free by test. The classifier's
    predictions are joined on only after the labels are frozen (`evaluate`).

    The stratification fields ARE derived from tracker state - temporal gap, Kalman
    prediction distance, court distance, scale ratio, neighbour proximity. That is
    deliberate: they are used by the MACHINE to choose a difficult, balanced sample, and
    they are geometric facts about the tracks rather than the classifier's opinion of
    them. `blind()` still strips the derived strata so the human never sees which bucket
    a case was drawn from.

WHAT THIS MODULE DOES NOT DO
    It does not merge tracks, rewrite ids, change thresholds or touch the classifier.
    Evaluation is read-only with respect to every production component.
"""
from __future__ import annotations

import collections
import dataclasses
import math
from typing import Dict, List, Optional, Tuple

import numpy as np

# ------------------------------------------------------------------ label vocabulary
SAME_PLAYER = "SAME_PLAYER"
DIFFERENT_PLAYER = "DIFFERENT_PLAYER"
UNCERTAIN = "UNCERTAIN"
PRIMARY_LABELS = (SAME_PLAYER, DIFFERENT_PLAYER, UNCERTAIN)

REASON_SAME = ("continuous_motion", "position_continuity", "movement_trajectory",
               "visual_appearance", "court_continuity", "other")
REASON_DIFFERENT = ("clearly_different_court_position", "different_appearance",
                    "different_movement", "simultaneous_appearance_of_both", "other")
REASON_UNCERTAIN = ("occlusion", "poor_visibility", "camera_motion", "ambiguous_players",
                    "insufficient_evidence")

# ------------------------------------------------------------------ error taxonomy
ERROR_CAUSES = (
    "PREDICTION_DISTANCE_FAILURE", "MOTION_MODEL_FAILURE", "COURT_MAPPING_ERROR",
    "SIMILAR_SCALE_PLAYERS", "PLAYER_CROSSING", "OCCLUSION", "LONG_GAP", "SHORT_GAP",
    "CAMERA_MOTION", "INSUFFICIENT_VISUAL_EVIDENCE", "THRESHOLD_ERROR", "OTHER")

# ------------------------------------------------------------------ exclusion reasons
EXCL_NOT_CONFIRMED_OLD = "OLD_TRACK_NEVER_CONFIRMED"
EXCL_NOT_CONFIRMED_NEW = "NEW_TRACK_NEVER_CONFIRMED"
EXCL_NO_LIFECYCLE = "NO_LIFECYCLE_RECORD"
EXCL_DIFFERENT_SHOT = "DIFFERENT_SHOT"
EXCL_HARD_CUT_BETWEEN = "HARD_CUT_BETWEEN"
EXCL_DISSOLVE_BETWEEN = "DISSOLVE_BETWEEN"
EXCL_GAP_OUT_OF_WINDOW = "GAP_OUTSIDE_WINDOW"
EXCL_INVALID_RANGE = "INVALID_FRAME_RANGE"


def _centre(b):
    return ((b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0)


def _height(b):
    return max(b[3] - b[1], 1e-6)


def _iou(a, b):
    x1, y1 = max(a[0], b[0]), max(a[1], b[1])
    x2, y2 = min(a[2], b[2]), min(a[3], b[3])
    w, h = max(0.0, x2 - x1), max(0.0, y2 - y1)
    inter = w * h
    ua = ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter)
    return inter / ua if ua > 0 else 0.0


# ====================================================================== STEP 1
@dataclasses.dataclass
class Episode:
    """
    One candidate identity-continuity episode. Contains NO model output.

    `strata` and `geometry` are machine-only sampling aids; `blind()` removes them.
    """
    episode_id: str
    video_id: str
    segment_id: str
    shot_id: int
    old_track_id: int
    new_track_id: int
    old_track_start: int
    old_track_end: int
    new_track_start: int
    new_track_end: int
    gap_frames: int
    strata: dict = dataclasses.field(default_factory=dict)
    geometry: dict = dataclasses.field(default_factory=dict)

    @property
    def key(self) -> Tuple[str, str, int, int]:
        return (self.video_id, self.segment_id, self.old_track_id, self.new_track_id)

    def frame_range_valid(self) -> bool:
        return (0 <= self.old_track_start <= self.old_track_end
                and 0 <= self.new_track_start <= self.new_track_end
                and self.new_track_start > self.old_track_end
                and self.gap_frames == self.new_track_start - self.old_track_end
                and self.gap_frames > 0)

    def to_dict(self) -> dict:
        return dataclasses.asdict(self)

    def blind(self) -> dict:
        """
        STEP 8 - exactly what the human annotator is allowed to see.

        Frame numbers and track ids are needed to find the episode in the video; the
        strata and every derived geometric quantity are withheld so that the sample
        design cannot bias the verdict, and no classifier field exists here at all.
        """
        return {
            "episode_id": self.episode_id,
            "video_id": self.video_id,
            "segment_id": self.segment_id,
            "shot_id": self.shot_id,
            "old_track_id": self.old_track_id,
            "new_track_id": self.new_track_id,
            "old_track_start": self.old_track_start,
            "old_track_end": self.old_track_end,
            "new_track_start": self.new_track_start,
            "new_track_end": self.new_track_end,
            "gap_frames": self.gap_frames,
            "question": "Are the old track and the new track the same physical player?",
            "allowed_labels": list(PRIMARY_LABELS),
        }


def confirmed_track_ids(tracker_events) -> set:
    """
    The tracker's own record of which ids reached CONFIRMED.

    Deliberately taken from the event log rather than inferred from lifecycle records.
    The analyzer only observes CONFIRMED/LOST tracks, so lifecycle membership already
    implies confirmation - but that is an invariant of another module, and the whole
    reason this dataset exists is that an unverified invariant produced two bogus ground
    truth rows last time. Two independent sources must agree.
    """
    return {int(e["track_id"]) for e in tracker_events
            if e.get("event") == "track_confirmed" and e.get("track_id") is not None}


def build_frame_index(records) -> Dict[int, list]:
    """frame_index -> [{track_id, bbox_xyxy, detection_source, ...}] for packet drawing."""
    return {int(f["frame_index"]): f.get("players", []) for f in records}


def mine_candidates(analysis, tracker_events, analyzer, records, video_id, segment_id,
                    max_gap_frames: int) -> Tuple[List[Episode], List[dict]]:
    """
    STEP 1 - every (old, new) pair that is a VALID candidate episode, plus a full audit
    trail of every pair that was rejected and why.

    The exclusion list is a deliverable, not debug output: "TENTATIVE tracks excluded"
    is a number the report has to state, and it can only be stated if the rejections are
    counted at the moment they happen.
    """
    confirmed = confirmed_track_ids(tracker_events)
    recs = {int(r["track_id"]): r for r in analysis["lifecycle_records"]}
    boundaries = set(int(b) for b in analysis.get("shot_boundaries", []))
    dissolves = set(int(d) for d in analysis.get("dissolves", []))
    frames = build_frame_index(records)

    episodes: List[Episode] = []
    exclusions: List[dict] = []
    seen: set = set()
    n = 0

    ids = sorted(recs)
    for new_id in ids:
        new = recs[new_id]
        for old_id in ids:
            if old_id == new_id:
                continue
            old = recs[old_id]
            if old.get("end_frame") is None or new.get("start_frame") is None:
                continue
            gap = int(new["start_frame"]) - int(old["end_frame"])
            if gap <= 0:
                continue                       # tracks overlapped in time: not an episode
            base = {"video_id": video_id, "segment_id": segment_id,
                    "old_track_id": old_id, "new_track_id": new_id, "gap_frames": gap}

            if gap > max_gap_frames:
                exclusions.append({**base, "reason": EXCL_GAP_OUT_OF_WINDOW})
                continue
            if old_id not in confirmed:
                exclusions.append({**base, "reason": EXCL_NOT_CONFIRMED_OLD})
                continue
            if new_id not in confirmed:
                exclusions.append({**base, "reason": EXCL_NOT_CONFIRMED_NEW})
                continue
            if int(old["shot_id_at_end"]) != int(new["shot_id_at_start"]):
                exclusions.append({**base, "reason": EXCL_DIFFERENT_SHOT})
                continue
            span = range(int(old["end_frame"]), int(new["start_frame"]) + 1)
            if any(f in dissolves for f in span):
                exclusions.append({**base, "reason": EXCL_DISSOLVE_BETWEEN})
                continue
            if any(f in boundaries for f in span):
                exclusions.append({**base, "reason": EXCL_HARD_CUT_BETWEEN})
                continue

            n += 1
            ep = Episode(
                episode_id=f"{segment_id}_ep{n:03d}",
                video_id=video_id, segment_id=segment_id,
                shot_id=int(old["shot_id_at_end"]),
                old_track_id=old_id, new_track_id=new_id,
                old_track_start=int(old["start_frame"]),
                old_track_end=int(old["end_frame"]),
                new_track_start=int(new["start_frame"]),
                new_track_end=int(new["end_frame"]),
                gap_frames=gap)
            if not ep.frame_range_valid():
                exclusions.append({**base, "reason": EXCL_INVALID_RANGE})
                n -= 1
                continue
            if ep.key in seen:                 # STEP 14.9 - duplicates cannot enter
                n -= 1
                continue
            seen.add(ep.key)
            ep.geometry, ep.strata = _measure(old, new, analyzer, frames)
            episodes.append(ep)

    return episodes, exclusions


# ====================================================================== STEP 3
def _bucket(v, edges, names, default="unavailable"):
    if v is None:
        return default
    for e, nm in zip(edges, names):
        if v <= e:
            return nm
    return names[-1]


def _measure(old, new, analyzer, frames) -> Tuple[dict, dict]:
    """
    Geometric facts about the pair, and the strata derived from them.

    Uses the analyzer's OWN Kalman forward prediction rather than a second motion model,
    so the difficulty buckets describe the situation the classifier actually faces.
    """
    gap = int(new["start_frame"]) - int(old["end_frame"])
    g: dict = {"gap_frames": gap}

    # -- Kalman prediction distance, normalised by predicted player height
    pred = None
    rec = analyzer.records.get(int(old["track_id"])) if analyzer else None
    if rec is not None:
        pred, _ = analyzer.predict_forward(rec, gap)
    nb = new.get("start_bbox")
    dist_px = dist_h = None
    if pred and nb:
        dist_px = math.dist(_centre(pred), _centre(nb))
        dist_h = dist_px / _height(pred)
    g["predicted_bbox"] = None if not pred else [round(v, 1) for v in pred]
    g["prediction_distance_px"] = None if dist_px is None else round(dist_px, 2)
    g["prediction_distance_h"] = None if dist_h is None else round(dist_h, 3)

    # -- court distance, only when BOTH ends validated. A stale homography is not evidence.
    court_d = None
    if (old.get("court_valid_at_end") and new.get("court_valid_at_start")
            and old.get("last_court_position") and new.get("first_court_position")):
        court_d = math.dist(old["last_court_position"], new["first_court_position"])
    g["court_distance_m"] = None if court_d is None else round(court_d, 3)
    g["court_valid_both_ends"] = court_d is not None

    # -- motion agreement (direction of last court velocity vs observed displacement)
    motion = None
    if (old.get("last_velocity") and old.get("last_court_position")
            and new.get("first_court_position") and old.get("court_valid_at_end")
            and new.get("court_valid_at_start")):
        v = np.array(old["last_velocity"], float)
        disp = (np.array(new["first_court_position"], float)
                - np.array(old["last_court_position"], float))
        if np.linalg.norm(v) > 0.2 and np.linalg.norm(disp) > 1e-3:
            motion = float(np.dot(v, disp)
                           / (np.linalg.norm(v) * np.linalg.norm(disp)))
    g["motion_cosine"] = None if motion is None else round(motion, 3)

    # -- apparent scale change
    ratio = None
    if old.get("end_bbox") and new.get("start_bbox"):
        ratio = _height(new["start_bbox"]) / _height(old["end_bbox"])
    g["bbox_height_ratio"] = None if ratio is None else round(float(ratio), 3)

    # -- neighbour proximity at the moment the new track is born
    prox_h, prox_iou = None, 0.0
    born = frames.get(int(new["start_frame"]), [])
    if nb:
        for p in born:
            if int(p["track_id"]) == int(new["track_id"]):
                continue
            b = p["bbox_xyxy"]
            d = math.dist(_centre(b), _centre(nb)) / _height(nb)
            prox_h = d if prox_h is None else min(prox_h, d)
            prox_iou = max(prox_iou, _iou(b, nb))
    g["nearest_other_player_h"] = None if prox_h is None else round(prox_h, 3)
    g["nearest_other_player_iou"] = round(prox_iou, 3)
    g["n_players_at_birth"] = len(born)

    # -- did the old track's LAST box and the new track's FIRST box look alike in size?
    g["old_end_bbox"] = [round(v, 1) for v in old["end_bbox"]] if old.get("end_bbox") else None
    g["new_start_bbox"] = [round(v, 1) for v in nb] if nb else None
    g["old_termination_source"] = old.get("last_detection_source")
    g["new_birth_source"] = new.get("first_detection_source")

    strata = {
        "temporal_gap": _bucket(gap, [5, 15, 30], ["0-5", "6-15", "16-30", "31+"]),
        "prediction_distance": _bucket(
            dist_h, [0.5, 1.0, 2.0], ["very_close", "close", "medium", "far"]),
        "court_distance": _bucket(
            court_d, [1.0, 3.0], ["near", "mid", "far"]),
        "motion_similarity": _bucket(
            None if motion is None else -motion, [-0.5, 0.2],
            ["high", "medium", "low"]),
        "scale_change": _bucket(
            None if ratio is None else abs(math.log(max(ratio, 1e-6))),
            [0.14, 0.41], ["small", "medium", "large"]),
        "player_proximity": ("overlapping" if prox_iou > 0.10
                             else _bucket(prox_h, [2.0], ["near", "isolated"])),
    }
    return g, strata


# ====================================================================== STEP 2
STRATUM_AXES = ("temporal_gap", "prediction_distance", "court_distance",
                "motion_similarity", "scale_change", "player_proximity")


def stratum_histogram(episodes) -> dict:
    out = {}
    for ax in STRATUM_AXES:
        c = collections.Counter(e.strata.get(ax, "unavailable") for e in episodes)
        out[ax] = {k: int(v) for k, v in sorted(c.items(), key=lambda kv: -kv[1])}
    return out


def sample_balanced(episodes: List[Episode], target: int, seed: int = 20260821
                    ) -> Tuple[List[Episode], dict]:
    """
    STEP 2/3 - a difficult, spread sample rather than a random one.

    Round-robins over every (axis, bucket) cell, taking the least-represented cell first,
    so rare-but-hard buckets (far prediction distance, overlapping players, 31+ frame
    gaps) are guaranteed representation instead of being drowned out by the many easy
    isolated cases. If a bucket simply does not exist in the source data it stays empty;
    nothing is fabricated to make the table look balanced.
    """
    if target >= len(episodes):
        return list(episodes), {"note": "target >= population, all episodes taken",
                                "population": len(episodes)}
    rng = np.random.RandomState(seed)
    order = list(rng.permutation(len(episodes)))
    pool = [episodes[i] for i in order]

    cells: Dict[Tuple[str, str], List[Episode]] = collections.defaultdict(list)
    for e in pool:
        for ax in STRATUM_AXES:
            cells[(ax, e.strata.get(ax, "unavailable"))].append(e)

    chosen: List[Episode] = []
    taken: set = set()
    counts: collections.Counter = collections.Counter()
    # rarest cells first, so scarce difficulty is spent before abundant easiness
    keys = sorted(cells, key=lambda k: len(cells[k]))
    while len(chosen) < target:
        progressed = False
        for k in keys:
            if len(chosen) >= target:
                break
            for e in cells[k]:
                if e.key in taken:
                    continue
                taken.add(e.key)
                chosen.append(e)
                counts[k] += 1
                progressed = True
                break
        if not progressed:
            break
    return chosen, {"population": len(episodes), "sampled": len(chosen),
                    "seed": int(seed),
                    "cells_touched": len({k for k, v in counts.items() if v})}


# ====================================================================== STEP 9
def _prf(tp, fp, fn):
    p = tp / (tp + fp) if (tp + fp) else None
    r = tp / (tp + fn) if (tp + fn) else None
    f = (2 * p * r / (p + r)) if (p and r) else (0.0 if (p is not None
                                                        and r is not None) else None)
    return (None if p is None else round(p, 4),
            None if r is None else round(r, 4),
            None if f is None else round(f, 4))


def wilson(k, n, z=1.96):
    """Wilson score interval - honest at the tiny n this dataset will have."""
    if not n:
        return None
    ph = k / n
    d = 1 + z * z / n
    c = (ph + z * z / (2 * n)) / d
    half = z * math.sqrt(ph * (1 - ph) / n + z * z / (4 * n * n)) / d
    return [round(max(0.0, c - half), 4), round(min(1.0, c + half), 4)]


def evaluate(labels: List[dict], predictions: Dict[Tuple, str]) -> dict:
    """
    STEP 9 - join FROZEN labels to classifier predictions.

    UNCERTAIN ground truth is excluded from precision and recall (it has no correct
    answer to be right about) and reported separately. Classifier AMBIGUOUS is likewise
    held out of the two-class scores and reported as its own rate, because a system that
    says "I do not know" is doing something different from one that is wrong.
    """
    scored, uncertain, ambiguous, missing = [], [], [], []
    for L in labels:
        if L.get("review_status") != "CONFIRMED":
            continue
        key = (L["video_id"], L["segment_id"], L["old_track_id"], L["new_track_id"])
        pred = predictions.get(key)
        if pred is None:
            missing.append(L["episode_id"])
            continue
        row = {"episode_id": L["episode_id"], "truth": L["final_label"],
               "prediction": pred}
        if L["final_label"] == UNCERTAIN:
            uncertain.append(row)
        elif pred == "AMBIGUOUS":
            ambiguous.append(row)
        else:
            scored.append(row)

    cm = collections.Counter((r["truth"], r["prediction"]) for r in scored)
    tp_s = cm[(SAME_PLAYER, SAME_PLAYER)]
    fp_s = cm[(DIFFERENT_PLAYER, SAME_PLAYER)]
    fn_s = cm[(SAME_PLAYER, DIFFERENT_PLAYER)]
    tp_d = cm[(DIFFERENT_PLAYER, DIFFERENT_PLAYER)]
    fp_d = cm[(SAME_PLAYER, DIFFERENT_PLAYER)]
    fn_d = cm[(DIFFERENT_PLAYER, SAME_PLAYER)]
    ps, rs, fs = _prf(tp_s, fp_s, fn_s)
    pd_, rd, fd = _prf(tp_d, fp_d, fn_d)
    n = len(scored)
    correct = tp_s + tp_d
    return {
        "n_labels_total": len(labels),
        "n_scored": n,
        "n_excluded_ground_truth_uncertain": len(uncertain),
        "n_excluded_classifier_ambiguous": len(ambiguous),
        "n_missing_prediction": len(missing),
        "missing_prediction_episodes": missing,
        "accuracy": None if not n else round(correct / n, 4),
        "accuracy_ci95": wilson(correct, n),
        "same_player": {"precision": ps, "recall": rs, "f1": fs,
                        "tp": tp_s, "fp": fp_s, "fn": fn_s,
                        "precision_ci95": wilson(tp_s, tp_s + fp_s) if (tp_s + fp_s) else None,
                        "recall_ci95": wilson(tp_s, tp_s + fn_s) if (tp_s + fn_s) else None},
        "different_player": {"precision": pd_, "recall": rd, "f1": fd,
                             "tp": tp_d, "fp": fp_d, "fn": fn_d,
                             "precision_ci95": wilson(tp_d, tp_d + fp_d) if (tp_d + fp_d) else None,
                             "recall_ci95": wilson(tp_d, tp_d + fn_d) if (tp_d + fn_d) else None},
        "confusion_matrix": {f"truth={t}|pred={p}": int(v) for (t, p), v in cm.items()},
        "ambiguous_rate": None if not labels else round(len(ambiguous) / len(labels), 4),
        "ground_truth_uncertain_rate": (None if not labels
                                        else round(len(uncertain) / len(labels), 4)),
        "rows": scored + ambiguous + uncertain,
    }


def per_stratum(labels, predictions, episodes_by_key, axes=STRATUM_AXES) -> dict:
    out = {}
    for ax in axes:
        buckets = collections.defaultdict(list)
        for L in labels:
            key = (L["video_id"], L["segment_id"], L["old_track_id"], L["new_track_id"])
            ep = episodes_by_key.get(key)
            if ep is None:
                continue
            buckets[ep.strata.get(ax, "unavailable")].append(L)
        out[ax] = {}
        for b, rows in sorted(buckets.items()):
            m = evaluate(rows, predictions)
            out[ax][b] = {"n": m["n_scored"], "accuracy": m["accuracy"],
                          "same_player_f1": m["same_player"]["f1"],
                          "different_player_f1": m["different_player"]["f1"],
                          "uncertain": m["n_excluded_ground_truth_uncertain"],
                          "ambiguous": m["n_excluded_classifier_ambiguous"]}
    return out


# ====================================================================== STEP 10
def classify_error(truth, pred, ep: Episode) -> str:
    """
    Attribute ONE cause per classifier error, from measured geometry only.

    Ordered most-specific first. Nothing here reads the classifier's score: the question
    is which property of the situation the geometric evidence failed on.
    """
    g, s = ep.geometry, ep.strata
    if truth == SAME_PLAYER and pred == DIFFERENT_PLAYER:
        # missed a real continuation
        if s["prediction_distance"] == "far":
            return "PREDICTION_DISTANCE_FAILURE"
        if s["temporal_gap"] == "31+":
            return "LONG_GAP"
        if s["scale_change"] == "large":
            return "SIMILAR_SCALE_PLAYERS"
        if g.get("motion_cosine") is not None and g["motion_cosine"] < 0:
            return "MOTION_MODEL_FAILURE"
        if not g.get("court_valid_both_ends"):
            return "COURT_MAPPING_ERROR"
        return "THRESHOLD_ERROR"
    if truth == DIFFERENT_PLAYER and pred == SAME_PLAYER:
        # invented a continuation between two people
        if s["player_proximity"] == "overlapping":
            return "PLAYER_CROSSING"
        if s["player_proximity"] == "near":
            return "OCCLUSION"
        if s["scale_change"] == "small" and s["prediction_distance"] in (
                "very_close", "close"):
            return "SIMILAR_SCALE_PLAYERS"
        if g.get("court_valid_both_ends") and (g.get("court_distance_m") or 0) > 2.0:
            return "COURT_MAPPING_ERROR"
        if s["temporal_gap"] == "0-5":
            return "SHORT_GAP"
        return "THRESHOLD_ERROR"
    return "OTHER"


def error_analysis(eval_doc, episodes_by_key, labels_by_episode) -> dict:
    errors = []
    for r in eval_doc["rows"]:
        if r["truth"] == UNCERTAIN or r["prediction"] == "AMBIGUOUS":
            continue
        if r["truth"] == r["prediction"]:
            continue
        L = labels_by_episode[r["episode_id"]]
        key = (L["video_id"], L["segment_id"], L["old_track_id"], L["new_track_id"])
        ep = episodes_by_key[key]
        cause = classify_error(r["truth"], r["prediction"], ep)
        errors.append({
            "episode_id": r["episode_id"], "video_id": ep.video_id,
            "old_track_id": ep.old_track_id, "new_track_id": ep.new_track_id,
            "truth": r["truth"], "prediction": r["prediction"], "cause": cause,
            "direction": ("FALSE_MERGE" if r["truth"] == DIFFERENT_PLAYER
                          else "MISSED_CONTINUATION"),
            "strata": ep.strata,
            "geometry": {k: ep.geometry.get(k) for k in
                         ("gap_frames", "prediction_distance_px",
                          "prediction_distance_h", "court_distance_m",
                          "bbox_height_ratio", "nearest_other_player_h",
                          "nearest_other_player_iou")},
            "resolvable_by_geometry": cause not in (
                "SIMILAR_SCALE_PLAYERS", "PLAYER_CROSSING", "OCCLUSION",
                "INSUFFICIENT_VISUAL_EVIDENCE"),
        })
    c = collections.Counter(e["cause"] for e in errors)
    d = collections.Counter(e["direction"] for e in errors)
    return {"n_errors": len(errors),
            "cause_counts": {k: int(v) for k, v in c.most_common()},
            "direction_counts": {k: int(v) for k, v in d.most_common()},
            "n_resolvable_by_geometry": sum(1 for e in errors
                                            if e["resolvable_by_geometry"]),
            "n_needing_appearance": sum(1 for e in errors
                                        if not e["resolvable_by_geometry"]),
            "errors": errors}


# ====================================================================== STEP 11
def separation(labels, scores_by_key, component: str) -> dict:
    """Distribution of one score component under each frozen label."""
    groups = collections.defaultdict(list)
    for L in labels:
        key = (L["video_id"], L["segment_id"], L["old_track_id"], L["new_track_id"])
        s = scores_by_key.get(key)
        if s is None or component not in s:
            continue
        groups[L["final_label"]].append(float(s[component]))
    out = {}
    for k, v in groups.items():
        a = np.array(v, float)
        out[k] = {"n": len(v), "min": round(float(a.min()), 4),
                  "p25": round(float(np.percentile(a, 25)), 4),
                  "median": round(float(np.median(a)), 4),
                  "p75": round(float(np.percentile(a, 75)), 4),
                  "max": round(float(a.max()), 4),
                  "mean": round(float(a.mean()), 4)}
    same = np.array(groups.get(SAME_PLAYER, []), float)
    diff = np.array(groups.get(DIFFERENT_PLAYER, []), float)
    out["separable"] = bool(len(same) and len(diff) and same.min() > diff.max())
    out["overlap"] = None
    if len(same) and len(diff):
        out["overlap"] = {"same_min": round(float(same.min()), 4),
                          "different_max": round(float(diff.max()), 4),
                          "gap": round(float(same.min() - diff.max()), 4)}
        # AUC via Mann-Whitney: threshold-free measure of whether the component ranks
        # SAME above DIFFERENT at all. 0.5 means the component carries no information.
        wins = sum(1.0 if s > d else 0.5 if s == d else 0.0
                   for s in same for d in diff)
        out["auc"] = round(wins / (len(same) * len(diff)), 4)
    return out


def sweep_threshold(labels, scores_by_key, component="fragmentation_score") -> dict:
    """
    Which cut on this component maximises F1, and does the shipped threshold sit there?

    Reported with leave-one-out cross-validation: with a few dozen episodes, the best
    in-sample threshold is optimistic almost by construction, and the LOO number is the
    only one worth quoting.
    """
    pts = []
    for L in labels:
        if L["final_label"] == UNCERTAIN:
            continue
        key = (L["video_id"], L["segment_id"], L["old_track_id"], L["new_track_id"])
        s = scores_by_key.get(key)
        if s is None or component not in s:
            continue
        pts.append((float(s[component]), L["final_label"]))
    if not pts:
        return {"n": 0, "note": "no scored episodes"}

    def f1_at(thr, data):
        tp = sum(1 for v, y in data if v >= thr and y == SAME_PLAYER)
        fp = sum(1 for v, y in data if v >= thr and y == DIFFERENT_PLAYER)
        fn = sum(1 for v, y in data if v < thr and y == SAME_PLAYER)
        return 0.0 if not tp else 2 * tp / (2 * tp + fp + fn)

    # Candidate cuts are MIDPOINTS between adjacent distinct scores, never observed
    # scores themselves. With `>= thr` a threshold placed exactly on an observed value
    # classifies that point as SAME, so in leave-one-out the cut can collapse onto the
    # held-out point and misclassify it by construction - an artefact of the sweep, not
    # a property of the data. Midpoints keep every cut strictly between two observations.
    def cuts(data):
        vals = sorted({round(v, 6) for v, _ in data})
        mids = [(a + b) / 2.0 for a, b in zip(vals, vals[1:])]
        return [vals[0] - 1e-6] + mids + [vals[-1] + 1e-6] if vals else [0.0]

    cands = cuts(pts)
    best = max(cands, key=lambda t: f1_at(t, pts))

    loo = []
    for i in range(len(pts)):
        train = pts[:i] + pts[i + 1:]
        tc = cuts(train)
        t = max(tc, key=lambda t_: f1_at(t_, train))
        v, y = pts[i]
        loo.append(((v >= t) == (y == SAME_PLAYER)))
    return {"n": len(pts),
            "n_same": sum(1 for _, y in pts if y == SAME_PLAYER),
            "n_different": sum(1 for _, y in pts if y == DIFFERENT_PLAYER),
            "best_in_sample_threshold": round(best, 4),
            "best_in_sample_f1": round(f1_at(best, pts), 4),
            "leave_one_out_accuracy": round(sum(loo) / len(loo), 4),
            "leave_one_out_accuracy_ci95": wilson(sum(loo), len(loo)),
            "scores_same": sorted(round(v, 4) for v, y in pts if y == SAME_PLAYER),
            "scores_different": sorted(round(v, 4) for v, y in pts
                                       if y == DIFFERENT_PLAYER)}


# ====================================================================== STEP 12
def reid_decision(eval_doc, err_doc, n_scored_min: int = 20) -> dict:
    """
    STEP 12 - decided from the measured failure modes, never from "appearance could help".

    The gate has a precondition the framework itself implies but does not state: a
    decision needs enough scored episodes to be a measurement. Below that the honest
    answer is that the question is still open, and saying so is not a hedge - claiming
    otherwise from a handful of cases is exactly what invalidated the previous round.
    """
    n = eval_doc["n_scored"]
    if n < n_scored_min:
        return {"decision": "MAY BE NEEDED",
                "reason": f"only {n} episodes could be scored, below the {n_scored_min} "
                          "needed for the decision gate to mean anything",
                "measured": {"n_scored": n}}
    need_app = err_doc["n_needing_appearance"]
    n_err = err_doc["n_errors"]
    acc = eval_doc["accuracy"] or 0.0
    same_f1 = eval_doc["same_player"]["f1"]
    both_ok = acc >= 0.90 and (same_f1 is None or same_f1 >= 0.80)
    measured = {"n_scored": n, "accuracy": acc, "same_player_f1": same_f1,
                "n_errors": n_err, "n_needing_appearance": need_app,
                "n_resolvable_by_geometry": err_doc["n_resolvable_by_geometry"]}
    if both_ok and n_err == 0:
        return {"decision": "NOT NEEDED",
                "reason": "geometry and motion continuity classified every scored "
                          f"episode correctly (accuracy {acc}, n={n})",
                "measured": measured}
    if both_ok:
        return {"decision": "NOT NEEDED",
                "reason": f"geometry and motion reach accuracy {acc} with "
                          f"SAME_PLAYER F1 {same_f1} over {n} episodes; the residual "
                          f"{n_err} errors do not breach the acceptance bar",
                "measured": measured}
    if n_err and need_app >= max(1, math.ceil(0.5 * n_err)):
        return {"decision": "JUSTIFIED FOR TESTING",
                "reason": f"{need_app} of {n_err} validated errors are spatially close, "
                          "similar-scale or crossing cases that position, motion, scale, "
                          "court geometry and temporal continuity cannot separate",
                "measured": measured}
    if need_app:
        return {"decision": "MAY BE NEEDED",
                "reason": f"{need_app} of {n_err} errors are appearance-limited; the "
                          "majority remain geometric and should be addressed first",
                "measured": measured}
    return {"decision": "NOT NEEDED",
            "reason": f"all {n_err} validated errors are attributable to geometric or "
                      "threshold causes that appearance would not fix",
            "measured": measured}


# ====================================================================== STEP 6
def resolve_passes(pass1: str, pass2: str) -> Tuple[str, str, bool]:
    """
    Two-pass reconciliation. Disagreement resolves to UNCERTAIN - never to whatever the
    classifier said, which is the one resolution that would silently manufacture
    agreement with the thing under test.

    Returns (final_label, review_status, passes_agreed). The episode is CONFIRMED as
    REVIEWED either way; `passes_agreed` is what records whether the two passes actually
    concurred, so a disagreement stays visible in the dataset instead of being laundered
    into a clean UNCERTAIN.
    """
    if pass1 == pass2:
        return pass1, "CONFIRMED", True
    return UNCERTAIN, "CONFIRMED", False
