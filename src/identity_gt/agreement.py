"""
Agreement between the two locked primary reviews, and the disagreements an adjudicator settles
(brief sections 14-16). Pure functions: the same locked submissions always give the same report,
the same disagreement ids and the same order.

Unit of comparison: the tracker segment's REAL observation frames (frames with a tracker box).
Each reviewer's identity segments partition the segment, so every observation frame has exactly
one label from each.

Names. PLAYER_n is each reviewer's own name for a person, so A's PLAYER_1 may be B's PLAYER_2.
The A->B correspondence is the one-to-one mapping that maximises co-labelled observation frames
(Hungarian assignment over the PLAYER x PLAYER co-occurrence matrix). Reported separately:
    exact agreement      raw labels equal (and uncertainty equal)
    semantic agreement   labels equal after mapping B's names onto A's
A frame where only the names differ is a SAME_PERSON_DIFFERENT_LABEL disagreement: it still goes
to the adjudicator, who confirms the person; the mapping is never applied silently.

Kappa (Cohen) is computed only where its assumptions hold, decided before any data:
    unit        one tracker segment (frames inside a segment are not independent decisions)
    minimum     KAPPA_MIN_UNITS units
    categories  at least two observed; expected agreement < 1
Otherwise the metric is reported NOT_COMPUTED with the reason.
"""
from __future__ import annotations

import bisect
import itertools
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from src.identity_gt import schema as S

KAPPA_MIN_UNITS = 20
BOUNDARY_TOLERANCE_S = 0.5
AGREEMENT_VERSION = "identity_gt_agreement/1"


# ------------------------------------------------------------------------------- lookups
def lookup(segments: Sequence[Dict[str, Any]]) -> Callable[[int], Tuple[Optional[str],
                                                                          Optional[str],
                                                                          Optional[Dict]]]:
    segs = sorted(segments, key=lambda s: s["frame_start"])
    starts = [s["frame_start"] for s in segs]

    def at(frame: int):
        i = bisect.bisect_right(starts, frame) - 1
        if i < 0 or frame > segs[i]["frame_end"]:
            return None, None, None
        s = segs[i]
        return s["semantic_identity"], s["uncertainty"], s

    return at


def observation_frames(item: Dict[str, Any]) -> List[int]:
    return [int(o[0]) for o in item["observations"]]


def bbox_at(item: Dict[str, Any], frame: int) -> Optional[List[int]]:
    for o in item["observations"]:
        if int(o[0]) == frame:
            return [int(v) for v in o[1:5]]
    return None


# ------------------------------------------------------------------------------- mapping
def label_mapping(counts: Dict[Tuple[str, str], int]) -> Dict[str, str]:
    """{B's PLAYER label: A's PLAYER label}, one-to-one, maximising co-labelled frames.
    Pairs with zero co-occurrence are never mapped."""
    a_labels = sorted({a for a, _ in counts}, key=S.player_number)
    b_labels = sorted({b for _, b in counts}, key=S.player_number)
    if not a_labels or not b_labels:
        return {}
    matrix = [[counts.get((a, b), 0) for b in b_labels] for a in a_labels]
    pairs: List[Tuple[int, int]]
    try:
        import numpy as np
        from scipy.optimize import linear_sum_assignment
        r, c = linear_sum_assignment(-np.asarray(matrix, dtype=float))
        pairs = list(zip(r.tolist(), c.tolist()))
    except ImportError:                                    # small exact fallback
        if min(len(a_labels), len(b_labels)) > 8:
            raise
        best, pairs = -1, []
        if len(a_labels) <= len(b_labels):
            for perm in itertools.permutations(range(len(b_labels)), len(a_labels)):
                v = sum(matrix[i][j] for i, j in enumerate(perm))
                if v > best:
                    best, pairs = v, list(enumerate(perm))
        else:
            for perm in itertools.permutations(range(len(a_labels)), len(b_labels)):
                v = sum(matrix[i][j] for j, i in enumerate(perm))
                if v > best:
                    best, pairs = v, [(i, j) for j, i in enumerate(perm)]
    return {b_labels[j]: a_labels[i] for i, j in pairs if matrix[i][j] > 0}


def mapped(label: Optional[str], b_to_a: Dict[str, str]) -> Optional[str]:
    """B's label in A's naming. An unmapped PLAYER label stays distinct from every A label."""
    if label is None or not S.is_player(label):
        return label
    return b_to_a.get(label, f"B:{label}")


# ---------------------------------------------------------------------- change intervals
def change_intervals(segments: Sequence[Dict[str, Any]]) -> List[Tuple[float, float]]:
    """Where one reviewer says the person changes inside a tracker segment: between two
    consecutive non-TRANSITION identity segments with different labels; a TRANSITION span
    between them is part of the interval."""
    core = [(s["semantic_identity"], s["frame_start"], s["frame_end"])
            for s in sorted(segments, key=lambda s: s["frame_start"])
            if s["semantic_identity"] != S.TRANSITION]
    return [(e1 + 0.5, a2 - 0.5) for (l1, _, e1), (l2, a2, _) in zip(core, core[1:])
            if l1 != l2]


def _overlap(lo1: float, hi1: float, lo2: float, hi2: float) -> bool:
    return lo1 <= hi2 and lo2 <= hi1


def changes_match(ca: Sequence[Tuple[float, float]], cb: Sequence[Tuple[float, float]],
                  tol: float) -> bool:
    if len(ca) != len(cb):
        return False
    return all(_overlap(a[0] - tol, a[1] + tol, b[0] - tol, b[1] + tol)
               for a, b in zip(ca, cb))


# -------------------------------------------------------------------------------- kappa
def cohen_kappa(pairs: Sequence[Tuple[Any, Any]], min_units: int = KAPPA_MIN_UNITS
                ) -> Dict[str, Any]:
    n = len(pairs)
    if n < min_units:
        return {"status": "NOT_COMPUTED", "units": n,
                "reason": f"{n} units, fewer than the pre-declared minimum of {min_units}"}
    cats = sorted({str(a) for a, _ in pairs} | {str(b) for _, b in pairs})
    if len(cats) < 2:
        return {"status": "NOT_COMPUTED", "units": n,
                "reason": "only one category observed: chance agreement is 1 and kappa is "
                          "undefined"}
    po = sum(1 for a, b in pairs if str(a) == str(b)) / n
    pe = sum((sum(1 for a, _ in pairs if str(a) == c) / n) *
             (sum(1 for _, b in pairs if str(b) == c) / n) for c in cats)
    if pe >= 1.0:
        return {"status": "NOT_COMPUTED", "units": n,
                "reason": "expected agreement is 1: kappa is undefined"}
    return {"status": "COMPUTED", "units": n, "categories": cats,
            "observed_agreement": round(po, 6), "expected_agreement": round(pe, 6),
            "kappa": round((po - pe) / (1.0 - pe), 6)}


def _rate(k: int, n: int) -> Optional[float]:
    return round(k / n, 6) if n else None


# ---------------------------------------------------------------------------- classify
def classify(la: str, lb: str, lbm: str, near_change: bool, boundaries_match: bool) -> str:
    if S.is_player(la) and S.is_player(lb) and la == lbm:
        return S.SAME_PERSON_DIFFERENT_LABEL
    if near_change:
        return (S.TEMPORAL_BOUNDARY_DISAGREEMENT if boundaries_match
                else S.TRANSITION_BOUNDARY_DISAGREEMENT)
    if S.is_player(la) and S.is_player(lb):
        return S.DIFFERENT_PERSON
    kinds = {("PLAYER" if S.is_player(x) else x) for x in (la, lb)}
    if kinds == {S.UNKNOWN, "PLAYER"}:
        return S.UNKNOWN_VS_PLAYER
    if kinds == {S.OFF_COURT, "PLAYER"}:
        return S.OFF_COURT_VS_PLAYER
    if S.UNKNOWN in (la, lb):
        return S.INSUFFICIENT_EVIDENCE
    return S.OTHER


def disagreement_id(session_id: str, item_id: str, start: int, end: int, la: str,
                    lb: str) -> str:
    return "d_" + S.sha256_text(f"{session_id}|{item_id}|{start}|{end}|{la}|{lb}")[:20]


# ------------------------------------------------------------------------------- compute
def compute(session_id: str, video: Dict[str, Any],
            a_latest: Dict[str, List[Dict[str, Any]]],
            b_latest: Dict[str, List[Dict[str, Any]]]) -> Dict[str, Any]:
    """The agreement report and the ordered disagreement list for one session (one video)."""
    fps = float(video["fps"])
    tol = BOUNDARY_TOLERANCE_S * fps
    items = video["items"]
    both = [it for it in items if it["item_id"] in a_latest and it["item_id"] in b_latest]
    missing = {"reviewer_a": sorted(it["item_id"] for it in items
                                    if it["item_id"] not in a_latest),
               "reviewer_b": sorted(it["item_id"] for it in items
                                    if it["item_id"] not in b_latest)}

    # 1. the name mapping, from co-labelled observation frames over the whole video
    counts: Dict[Tuple[str, str], int] = {}
    for it in both:
        fa, fb = lookup(a_latest[it["item_id"]]), lookup(b_latest[it["item_id"]])
        for f in observation_frames(it):
            la, lb = fa(f)[0], fb(f)[0]
            if S.is_player(la) and S.is_player(lb):
                counts[(la, lb)] = counts.get((la, lb), 0) + 1
    b_to_a = label_mapping(counts)

    # 2. frame and segment metrics, and disagreement regions
    n = exact = sem = unc = off = 0
    trans_items = trans_agree = 0
    item_label_pairs, item_unc_pairs, item_off_pairs = [], [], []
    disagreements: List[Dict[str, Any]] = []
    for it in both:
        sa, sb = a_latest[it["item_id"]], b_latest[it["item_id"]]
        fa, fb = lookup(sa), lookup(sb)
        ca, cb = change_intervals(sa), change_intervals(sb)
        match = changes_match(ca, cb, tol)
        trans_items += 1
        trans_agree += int(match)
        if len(sa) == 1 and len(sb) == 1:
            item_label_pairs.append((sa[0]["semantic_identity"],
                                     mapped(sb[0]["semantic_identity"], b_to_a)))
        item_unc_pairs.append((any(s["uncertainty"] == S.UNSURE for s in sa),
                               any(s["uncertainty"] == S.UNSURE for s in sb)))
        item_off_pairs.append((any(s["semantic_identity"] == S.OFF_COURT for s in sa),
                               any(s["semantic_identity"] == S.OFF_COURT for s in sb)))
        region: Optional[Dict[str, Any]] = None
        regions: List[Dict[str, Any]] = []
        for f in observation_frames(it):
            la, ua, ra = fa(f)
            lb, ub, rb = fb(f)
            n += 1
            lbm = mapped(lb, b_to_a)
            exact += int(la == lb and ua == ub)
            sem += int(la == lbm)
            unc += int(ua == ub)
            off += int((la == S.OFF_COURT) == (lb == S.OFF_COURT))
            if la != lb:
                if region is not None and region["la"] == la and region["lb"] == lb:
                    region["frames"].append(f)
                    region["ua"].add(ua)
                    region["ub"].add(ub)
                    region["sa"].add(ra["submission_id"])
                    region["sb"].add(rb["submission_id"])
                else:
                    region = {"la": la, "lb": lb, "lbm": lbm, "frames": [f], "ua": {ua},
                              "ub": {ub}, "sa": {ra["submission_id"]},
                              "sb": {rb["submission_id"]},
                              "na": ra.get("note") or "", "nb": rb.get("note") or ""}
                    regions.append(region)
            else:
                region = None
        for r in regions:
            rs, re_ = r["frames"][0], r["frames"][-1]
            near = any(_overlap(rs - tol, re_ + tol, lo, hi) for lo, hi in ca + cb)
            kind = classify(r["la"], r["lb"], r["lbm"], near, match and bool(ca))
            pick = sorted({r["frames"][0], r["frames"][len(r["frames"]) // 2],
                           r["frames"][-1]})
            disagreements.append({
                "disagreement_id": disagreement_id(session_id, it["item_id"], rs, re_,
                                                   r["la"], r["lb"]),
                "item_id": it["item_id"], "track_segment_id": it["track_segment_id"],
                "track_id": it["track_id"], "type": kind,
                "frame_start": rs, "frame_end": re_, "observation_count": len(r["frames"]),
                "reviewer_a": {"label": r["la"], "uncertainty": sorted(r["ua"]),
                               "submission_ids": sorted(r["sa"]), "note": r["na"]},
                "reviewer_b": {"label": r["lb"], "label_in_reviewer_a_naming": r["lbm"],
                               "uncertainty": sorted(r["ub"]),
                               "submission_ids": sorted(r["sb"]), "note": r["nb"]},
                "frames": [{"frame": f, "timestamp_s": round(f / fps, 3),
                            "bbox": bbox_at(it, f)} for f in pick]})
    for i, d in enumerate(disagreements):
        d["ordinal"] = i

    by_type: Dict[str, Dict[str, int]] = {t: {"count": 0, "observation_frames": 0}
                                          for t in S.DISAGREEMENT_TYPES}
    for d in disagreements:
        by_type[d["type"]]["count"] += 1
        by_type[d["type"]]["observation_frames"] += d["observation_count"]

    frame_note = ("observation frames of one tracker segment are consecutive and not "
                  "independent decisions: this is a frame-weighted proportion, not a sample "
                  "statistic, and no kappa is computed at frame level")

    def frame_metric(k: int) -> Dict[str, Any]:
        return {"unit": "observation frame", "sample_count": n, "agreement_count": k,
                "disagreement_count": n - k, "agreement": _rate(k, n),
                "kappa": {"status": "NOT_COMPUTED", "reason": "frame-level units are "
                          "autocorrelated; see segment-level kappa"},
                "limitations": frame_note}

    sem_kappa = cohen_kappa(item_label_pairs)
    if sem_kappa["status"] == "COMPUTED":
        sem_kappa["limitations"] = (
            "units are tracker segments both reviewers answered with ONE identity segment; "
            "segments of the same people recur, so units are not fully independent; the name "
            "mapping is chosen to maximise agreement, so this kappa is an upper bound")
    report = {
        "agreement_version": AGREEMENT_VERSION,
        "session_id": session_id, "video_id": video["video_id"],
        "items_in_manifest": len(items), "items_annotated_by_both": len(both),
        "items_missing": missing,
        "boundary_tolerance_frames": round(tol, 3),
        "name_mapping": {
            "method": "one-to-one Hungarian assignment maximising co-labelled observation "
                      "frames (PLAYER labels only)",
            "reviewer_b_to_reviewer_a": dict(sorted(b_to_a.items())),
            "co_occurrence": [[a, b, c] for (a, b), c in sorted(counts.items())]},
        "metrics": {
            "exact_agreement": frame_metric(exact),
            "semantic_identity_agreement": dict(frame_metric(sem), segment_level_kappa=sem_kappa),
            "uncertainty_agreement": dict(
                frame_metric(unc),
                segment_level_kappa=cohen_kappa(item_unc_pairs),
                segment_level_unit="tracker segment: UNSURE anywhere in the answer"),
            "off_court_agreement": dict(
                frame_metric(off),
                segment_level_kappa=cohen_kappa(item_off_pairs),
                segment_level_unit="tracker segment: OFF_COURT anywhere in the answer"),
            "transition_boundary_agreement": {
                "unit": "tracker segment", "sample_count": trans_items,
                "agreement_count": trans_agree, "disagreement_count": trans_items - trans_agree,
                "agreement": _rate(trans_agree, trans_items),
                "rule": f"same number of person changes, each pair within "
                        f"{BOUNDARY_TOLERANCE_S} s",
                "kappa": {"status": "NOT_COMPUTED",
                          "reason": "boundary placement is not a categorical rating"}},
        },
        "disagreements": {"count": len(disagreements),
                          "observation_frames": sum(d["observation_count"]
                                                    for d in disagreements),
                          "by_type": by_type},
    }
    return {"report": report, "disagreements": disagreements, "b_to_a": b_to_a}
