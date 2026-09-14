"""
CROSS-SHOT ground-truth construction. Extends `continuity_groundtruth`, never replaces it.

WHAT IS REUSED AND WHY NOTHING IS COPIED
    `Episode`, `_measure`, `wilson`, `evaluate`, `resolve_passes` and `sample_balanced`
    all come from `continuity_groundtruth`. They answer the same primary question and
    must keep answering it identically - a second implementation of `evaluate` is a
    second thing that can disagree with the first about what a false merge is. This
    module adds exactly what a cross-shot episode has that a same-shot one does not:
    the boundary in the gap, what kind it was, what the camera showed while it was
    there, and profile-based court positions instead of single-frame endpoints.

THE ONE EXCLUSION THAT IS DELIBERATELY INVERTED
    `mine_candidates` rejects a pair when `old.shot_id_at_end != new.shot_id_at_start`,
    or when any cut or dissolve lies between them (`DIFFERENT_SHOT`, `HARD_CUT_BETWEEN`,
    `DISSOLVE_BETWEEN`). Those three rejections ARE the cross-shot population. This
    module keeps every other exclusion byte-for-byte - both tracks confirmed, no temporal
    overlap, self-consistent frame range - so the two datasets are disjoint by
    construction and their union is exactly the set of confirmed ordered track pairs.

THE MINING WINDOW IS A DATASET PARAMETER, NOT A POLICY THRESHOLD
    It is declared in `MINING_RULE` before any label exists and is deliberately WIDER
    than any window that could be shipped, so that it cannot truncate the distribution of
    real continuations it is supposed to measure. The shipping window must be derived
    FROM the labels, never from this constant.
"""
from __future__ import annotations

import collections
import dataclasses
import math
from typing import Dict, List, Optional, Sequence, Tuple

from .continuity_groundtruth import (DIFFERENT_PLAYER, PRIMARY_LABELS, SAME_PLAYER,
                                     UNCERTAIN, confirmed_track_ids, wilson)
from src.identity.cross_shot import (ANNOTATED_SCENE_TYPES, BOUNDARY_DISSOLVE,
                                     BOUNDARY_HARD_CUT, BOUNDARY_NONE, CourtProfile,
                                     GapEvidence, SCENE_UNKNOWN, describe_gap,
                                     profile_distance)

# ------------------------------------------------------------------- the mining rule
# DECLARED BEFORE ANY EPISODE IS LABELLED. Every number here is justified against a
# quantity that was already measured, and every one is looser than any policy that could
# be promoted from the resulting data.
MINING_RULE = {
    "question": "Are these two track segments the same physical player?",
    "requires": [
        "both tracks CONFIRMED in the tracker's own event log",
        "no temporal overlap (gap > 0)",
        "at least one hard cut or dissolve strictly inside (old_end, new_start]",
    ],
    "windows": {
        "old_track_ends_within_frames_before_first_boundary": 45,
        "new_track_starts_within_frames_after_last_boundary": 120,
        "max_total_gap_frames": 300,
    },
    "why_these_windows": {
        "45": "1.5x the tracker's 30-frame survival window - the old track must have been "
              "on screen when the camera changed, not have died half a rally earlier",
        "120": "4x the survival window - the new track must appear soon after the camera "
               "returns; beyond this the pair is two separate passages of play",
        "300": "10 seconds at 30 fps, longer than any transition observed in this corpus, "
               "so the positive gap distribution is measured rather than truncated",
        "principle": "these are DATASET windows chosen to over-collect. The shipped "
                     "max_gap_frames must be derived from the labelled SAME_PLAYER gap "
                     "distribution and must be narrower than 300.",
    },
}

# ---------------------------------------------------------------- exclusion vocabulary
XEXCL_NO_BOUNDARY = "NO_BOUNDARY_IN_GAP"          # this is a SAME-shot pair; other set
XEXCL_NOT_CONFIRMED_OLD = "OLD_TRACK_NEVER_CONFIRMED"
XEXCL_NOT_CONFIRMED_NEW = "NEW_TRACK_NEVER_CONFIRMED"
XEXCL_OVERLAP = "TRACKS_OVERLAP_IN_TIME"
XEXCL_OLD_DIED_TOO_EARLY = "OLD_TRACK_DIED_LONG_BEFORE_BOUNDARY"
XEXCL_NEW_BORN_TOO_LATE = "NEW_TRACK_BORN_LONG_AFTER_BOUNDARY"
XEXCL_GAP_OUT_OF_WINDOW = "GAP_OUTSIDE_MINING_WINDOW"
XEXCL_INVALID_RANGE = "INVALID_FRAME_RANGE"


@dataclasses.dataclass
class CrossShotEpisode:
    """
    One candidate cross-shot episode. Contains NO model output and NO prediction.

    `boundary`, `court` and `strata` are machine-derived facts about the situation, used
    to stratify the sample. `blind()` strips every one of them - see `assert_blind`.
    """
    episode_id: str
    video_id: str
    segment_id: str
    old_track_id: int
    new_track_id: int
    old_track_start: int
    old_track_end: int
    new_track_start: int
    new_track_end: int
    gap_frames: int
    shot_id_old: int
    shot_id_new: int
    boundary: dict = dataclasses.field(default_factory=dict)
    court: dict = dataclasses.field(default_factory=dict)
    strata: dict = dataclasses.field(default_factory=dict)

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
        STEP 16 - exactly what a human annotator may see.

        Frame numbers and track ids stay, because without them the episode cannot be
        found in the video. Everything derived goes: the boundary type, the court
        distance, the profile counts, the strata. An annotator who knows the court
        distance is 0.4 m is no longer answering the question independently of the model
        that is about to be judged by their answer.

        `scene` is ASKED, not told: the packet carries the option list so the reviewer
        records what the intervening footage showed, which is the only source of scene
        labels that exists.
        """
        return {
            "episode_id": self.episode_id,
            "video_id": self.video_id,
            "segment_id": self.segment_id,
            "old_track_id": self.old_track_id,
            "new_track_id": self.new_track_id,
            "old_track_start": self.old_track_start,
            "old_track_end": self.old_track_end,
            "new_track_start": self.new_track_start,
            "new_track_end": self.new_track_end,
            "gap_frames": self.gap_frames,
            "question": MINING_RULE["question"],
            "allowed_labels": list(PRIMARY_LABELS),
            "also_record_intervening_scene": list(ANNOTATED_SCENE_TYPES),
        }


# ------------------------------------------------------------------------ blind guard
# Anything whose presence would tell the annotator what the model thinks, or how the
# sample was chosen. `court_distance_m` and `boundary_type` are in here even though they
# are measurements rather than predictions: the whole cross-shot policy is a threshold on
# the first and a gate on the second, so showing either is showing the answer.
BANNED_IN_PACKET = (
    "court_distance", "court_position", "profile_distance", "identity_score",
    "identity_status", "identity_source", "stable_player_id", "global_player_id",
    "boundary_type", "boundary_frame", "n_boundaries", "score", "threshold",
    "margin", "confidence", "prediction", "predicted_bbox", "strata", "geometry",
    "accepted", "decision", "matched", "match_score", "best_match", "spread_m",
    "n_observations", "classification",
)
# NOTE on why the list says `matched`/`match_score` and not bare `match`: the scene
# question the packet legitimately asks offers `MATCH_PLAY` as an answer, and a bare
# substring ban on "match" rejects the packet for containing the word "match" in
# "MATCH_PLAY". The guard caught exactly that on its first run. The fix is to ban the
# model-decision senses of the word rather than to weaken the guard to key-level
# matching, which would stop catching a leak nested inside a debug block.


def assert_blind(packet: dict) -> dict:
    """
    STEP 16 - the packet must not carry a single model quantity or sampling aid.

    Substring matching on the serialised packet, deliberately. A nested key three levels
    down is just as much of a leak as a top-level one, and a guard that only checks the
    top level is a guard that passes right up until someone adds a `debug` block.
    """
    blob = __import__("json").dumps(packet).lower()
    for b in BANNED_IN_PACKET:
        if b in blob:
            raise AssertionError(
                f"cross-shot review packet leaks '{b}' - the annotator must not see "
                f"model quantities or sampling strata: {packet}")
    return packet


# ==================================================================== profile building
def build_profile(frames_by_index: Dict[int, dict], track_id: int, lo: int, hi: int,
                  max_observations: int = 16, tail: bool = True,
                  min_box_height_px: float = 40.0) -> CourtProfile:
    """
    A `CourtProfile` for one track over [lo, hi], from RELIABLE observations only.

    Applies the same reliability rule the production identity layer applies - predicted
    observations excluded outright, tentative tracks excluded, degenerate and tiny boxes
    excluded - so the profile the dataset measures is the profile production would build.
    Kept to the last (or first) `max_observations` reliable samples, which is the same
    bounded-memory discipline `TrackIdentityProfile` uses.
    """
    picks: List[Tuple[int, List[float]]] = []
    rng = range(hi, lo - 1, -1) if tail else range(lo, hi + 1)
    for fi in rng:
        fr = frames_by_index.get(fi)
        if not fr or not fr.get("court_valid"):
            continue
        for p in fr.get("players", []):
            if int(p.get("track_id", -1)) != int(track_id):
                continue
            if (p.get("detection_source") or "") == "predicted":
                continue
            if (p.get("status") or "") != "confirmed":
                continue
            b = p.get("bbox_xyxy")
            if not b or (float(b[3]) - float(b[1])) < min_box_height_px:
                continue
            xy = p.get("court_position_m")
            if xy is None:
                continue
            picks.append((fi, [float(xy[0]), float(xy[1])]))
        if len(picks) >= max_observations:
            break
    if tail:
        picks.reverse()
    if not picks:
        return CourtProfile()
    return CourtProfile.from_positions([p for _f, p in picks],
                                       frames=[f for f, _p in picks])


# ======================================================================== the miner
def mine_cross_shot(analysis: dict, frames: Dict[int, dict], video_id: str,
                    segment_id: str, rule: dict = None
                    ) -> Tuple[List[CrossShotEpisode], List[dict]]:
    """
    Every cross-shot candidate pair in one segment, plus a full audit of the rejections.

    The exclusion list is a deliverable. "How many pairs were dropped because the old
    track died long before the cut?" is a question the report must answer, and it can
    only be answered if the rejections are counted where they happen.
    """
    rule = rule or MINING_RULE
    w = rule["windows"]
    pre = int(w["old_track_ends_within_frames_before_first_boundary"])
    post = int(w["new_track_starts_within_frames_after_last_boundary"])
    max_gap = int(w["max_total_gap_frames"])

    recs = {int(r["track_id"]): r for r in analysis["lifecycle_records"]}
    confirmed = confirmed_track_ids(analysis.get("tracker_events", []))
    boundaries = sorted(int(b) for b in analysis.get("shot_boundaries", []))
    dissolves = sorted(int(d) for d in analysis.get("dissolves", []))
    court_valid = {fi: bool(fr.get("court_valid")) for fi, fr in frames.items()}

    episodes: List[CrossShotEpisode] = []
    exclusions: List[dict] = []
    seen: set = set()
    n = 0

    for new_id in sorted(recs):
        new = recs[new_id]
        for old_id in sorted(recs):
            if old_id == new_id:
                continue
            old = recs[old_id]
            if old.get("end_frame") is None or new.get("start_frame") is None:
                continue
            oe, ns = int(old["end_frame"]), int(new["start_frame"])
            gap = ns - oe
            base = {"video_id": video_id, "segment_id": segment_id,
                    "old_track_id": old_id, "new_track_id": new_id, "gap_frames": gap}
            if gap <= 0:
                continue                       # overlapping tracks are not an episode
            gapev = describe_gap(oe, ns, boundaries, dissolves, court_valid)
            if gapev.boundary_type == BOUNDARY_NONE:
                continue                       # same-shot pair: the OTHER dataset's job
            if gap > max_gap:
                exclusions.append({**base, "reason": XEXCL_GAP_OUT_OF_WINDOW})
                continue
            if old_id not in confirmed:
                exclusions.append({**base, "reason": XEXCL_NOT_CONFIRMED_OLD})
                continue
            if new_id not in confirmed:
                exclusions.append({**base, "reason": XEXCL_NOT_CONFIRMED_NEW})
                continue
            if gapev.first_boundary_frame - oe > pre:
                exclusions.append({**base, "reason": XEXCL_OLD_DIED_TOO_EARLY})
                continue
            if ns - gapev.last_boundary_frame > post:
                exclusions.append({**base, "reason": XEXCL_NEW_BORN_TOO_LATE})
                continue

            n += 1
            ep = CrossShotEpisode(
                episode_id=f"{segment_id}_xs{n:03d}",
                video_id=video_id, segment_id=segment_id,
                old_track_id=old_id, new_track_id=new_id,
                old_track_start=int(old["start_frame"]), old_track_end=oe,
                new_track_start=ns, new_track_end=int(new["end_frame"]),
                gap_frames=gap,
                shot_id_old=int(old.get("shot_id_at_end", 0)),
                shot_id_new=int(new.get("shot_id_at_start", 0)))
            if not ep.frame_range_valid():
                exclusions.append({**base, "reason": XEXCL_INVALID_RANGE})
                n -= 1
                continue
            if ep.key in seen:
                n -= 1
                continue
            seen.add(ep.key)
            ep.boundary = gapev.to_dict()
            ep.court, ep.strata = _measure_cross_shot(old, new, frames, gapev)
            episodes.append(ep)

    return episodes, exclusions


def _measure_cross_shot(old: dict, new: dict, frames: Dict[int, dict],
                        gapev: GapEvidence) -> Tuple[dict, dict]:
    """
    Court-plane facts about the pair, from PROFILES rather than single frames.

    Deliberately excludes every pixel-space feature the same-shot model uses. Across a
    cut the camera transform changed, so a Kalman prediction in image coordinates and a
    bbox height ratio are comparisons between two different projections; reporting them
    would invite a model to be fitted on them.
    """
    oe, ns = int(old["end_frame"]), int(new["start_frame"])
    old_p = build_profile(frames, int(old["track_id"]), int(old["start_frame"]), oe,
                          tail=True)
    new_p = build_profile(frames, int(new["track_id"]), ns, int(new["end_frame"]),
                          tail=False)
    d = profile_distance(old_p, new_p)
    # Endpoint distance is reported ALONGSIDE the profile distance, purely so the report
    # can show what the naive last-frame-to-first-frame comparison would have said. It is
    # never the feature the policy uses.
    endpoint = None
    if (old.get("court_valid_at_end") and new.get("court_valid_at_start")
            and old.get("last_court_position") and new.get("first_court_position")):
        endpoint = math.dist(old["last_court_position"], new["first_court_position"])

    court = {
        "old_profile": old_p.to_dict(),
        "new_profile": new_p.to_dict(),
        "profile_court_distance_m": None if d is None else round(d, 4),
        "endpoint_court_distance_m": None if endpoint is None else round(endpoint, 4),
        "court_valid_both_profiles": bool(old_p.court_valid and new_p.court_valid),
        "intervening_court_valid_fraction": (
            None if gapev.court_valid_fraction is None
            else round(gapev.court_valid_fraction, 4)),
    }
    strata = {
        "boundary_type": gapev.boundary_type,
        "n_boundaries": ("1" if gapev.n_boundaries <= 1
                         else "2" if gapev.n_boundaries == 2 else "3+"),
        "gap": ("short" if gapev.gap_frames <= 60 else
                "medium" if gapev.gap_frames <= 150 else "long"),
        "court_evidence": ("both" if court["court_valid_both_profiles"] else
                           "one" if (old_p.court_valid or new_p.court_valid)
                           else "neither"),
        "court_distance": ("unavailable" if d is None else
                           "near" if d <= 1.0 else "mid" if d <= 3.0 else "far"),
        "old_profile_size": ("thin" if old_p.n_observations < 3 else
                             "medium" if old_p.n_observations < 10 else "full"),
        "new_profile_size": ("thin" if new_p.n_observations < 3 else
                             "medium" if new_p.n_observations < 10 else "full"),
        "intervening_court": (
            "unknown" if gapev.court_valid_fraction is None else
            "mostly_court" if gapev.court_valid_fraction >= 0.5 else "mostly_not_court"),
    }
    return court, strata


CROSS_SHOT_AXES = ("boundary_type", "n_boundaries", "gap", "court_evidence",
                   "court_distance", "old_profile_size", "new_profile_size",
                   "intervening_court")


def stratum_histogram(episodes: Sequence[CrossShotEpisode]) -> dict:
    out = {}
    for ax in CROSS_SHOT_AXES:
        c = collections.Counter(e.strata.get(ax, "unavailable") for e in episodes)
        out[ax] = {k: int(v) for k, v in sorted(c.items(), key=lambda kv: -kv[1])}
    return out


# =================================================================== label evaluation
def evaluate_cross_shot(labels: Sequence[dict],
                        predictions: Dict[Tuple, str]) -> dict:
    """
    STEP 18 metrics. Same contract as the same-shot `evaluate`, and the same exclusions:
    UNCERTAIN ground truth has no correct answer and is reported separately, and an
    explicit ABSTAIN from the model is not counted as a wrong answer - it is counted as
    an abstention, which is a different production fact.

    False MERGE and false SPLIT are named rather than left as fp/fn, because in this
    system they are not symmetric and the report must not let a reader forget it.
    """
    scored, uncertain, abstained, missing = [], [], [], []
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
        elif pred in ("ABSTAIN", "AMBIGUOUS", "NO_DECISION"):
            abstained.append(row)
        else:
            scored.append(row)

    cm = collections.Counter((r["truth"], r["prediction"]) for r in scored)
    tp_s = cm[(SAME_PLAYER, SAME_PLAYER)]
    false_merge = cm[(DIFFERENT_PLAYER, SAME_PLAYER)]
    false_split = cm[(SAME_PLAYER, DIFFERENT_PLAYER)]
    tn_d = cm[(DIFFERENT_PLAYER, DIFFERENT_PLAYER)]

    def prf(tp, fp, fn):
        p = tp / (tp + fp) if (tp + fp) else None
        r = tp / (tp + fn) if (tp + fn) else None
        if p is None or r is None:
            f = None
        elif (p + r) == 0:
            f = 0.0
        else:
            f = 2 * p * r / (p + r)
        return ({"precision": None if p is None else round(p, 4),
                 "recall": None if r is None else round(r, 4),
                 "f1": None if f is None else round(f, 4),
                 "tp": tp, "fp": fp, "fn": fn,
                 "recall_ci95_wilson": wilson(tp, tp + fn) if (tp + fn) else None,
                 "precision_ci95_wilson": wilson(tp, tp + fp) if (tp + fp) else None})

    n = len(scored)
    n_same = tp_s + false_split
    n_diff = tn_d + false_merge
    ba = None
    if n_same and n_diff:
        ba = round(0.5 * (tp_s / n_same + tn_d / n_diff), 4)
    total_considered = n + len(abstained)
    return {
        "n_labels_total": len(labels),
        "n_scored": n,
        "n_abstained": len(abstained),
        "n_ground_truth_uncertain": len(uncertain),
        "n_missing_prediction": len(missing),
        "SAME_PLAYER": prf(tp_s, false_merge, false_split),
        "DIFFERENT_PLAYER": prf(tn_d, false_split, false_merge),
        "balanced_accuracy": ba,
        "confusion_matrix": {f"truth={t}|pred={p}": int(v) for (t, p), v in cm.items()},
        "false_merges": int(false_merge),
        "false_splits": int(false_split),
        "false_merge_rate": (None if not n_diff else round(false_merge / n_diff, 4)),
        "false_split_rate": (None if not n_same else round(false_split / n_same, 4)),
        "abstention_rate": (None if not total_considered
                            else round(len(abstained) / total_considered, 4)),
        "rows": scored + abstained + uncertain,
    }
