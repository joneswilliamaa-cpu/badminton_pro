"""
STEP 2 - record the shuttle-validity ground truth and measure signal discrimination.

    python scripts/write_shuttle_validity_labels.py

Writes
    outputs/shuttle_validity/labels/pass1.json
    outputs/shuttle_validity/evaluation/signal_discrimination.json

HOW THESE WERE PRODUCED
    ONE reviewer, from rendered sheets showing, per episode: the raw crop at t-4, t-2 and
    t, then the same crop with ONLY the amber shuttle box drawn, then the whole frame.

    THE RACKET BOXES ARE NEVER DRAWN. The reviewer's question is "what IS this object", and
    outlining a racket around it would answer that question for them - the single most
    contaminating thing the sheet could do. `assert_blind` additionally forbids every model
    quantity from the packet.

    THE PRECEDING FRAMES ARE SHOWN, and that is a deliberate, declared trade. A shuttle and
    a racket head are often indistinguishable in a single still at this resolution; motion
    is what a human can actually use. But relative motion is also the feature under test,
    so the labels and the signal are NOT independent. Section 6 of the report says so, and
    the consequence is that a good AUC here would be partly circular. A BAD AUC, by
    contrast, is trustworthy: if the human could separate them from motion and the feature
    still cannot, the feature has failed on its own terms.
"""
from __future__ import annotations

import collections
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

BASE = os.path.join(HERE, "outputs", "shuttle_validity")

REVIEW_PROTOCOL = {
    "reviewer_count": 1,
    "what_the_reviewer_saw": ["raw crop at t-4, t-2 and t (nearest-neighbour magnified)",
                              "the same crop at t with ONLY the shuttle box drawn",
                              "the whole frame with the shuttle box drawn"],
    "racket_boxes_shown": False,
    "why_not": "drawing a racket box around the object would answer the very question the "
               "reviewer is being asked",
    "preceding_frames_shown": True,
    "why_that_is_a_trade": "motion is often the only cue a human has at this resolution, "
                           "but relative motion is also the feature under test, so labels "
                           "and feature are not independent. A HIGH AUC would be partly "
                           "circular; a LOW one is trustworthy.",
    "inter_annotator_agreement": "NOT MEASURED - one reviewer.",
}

# (episode_id, label, note). Only episodes actually reviewed appear here; the rest are
# reported as UNLABELLED rather than guessed.
LABELS = [
    # ---------------------------------------------------- video2_edwin (development)
    ("sv_046", "REAL_SHUTTLE", "small pale blob distinct from the racket rim, at the strings"),
    ("sv_047", "RACKET_CONFOUNDER", "the yellow racket head mid-swing"),
    ("sv_048", "UNCERTAIN", "small bright sliver adjacent to a sweeping racket; cannot separate"),
    ("sv_049", "RACKET_CONFOUNDER", "lime racket frame held beside the player's head"),
    ("sv_050", "RACKET_CONFOUNDER", "same racket, same incident, 14 frames later"),
    ("sv_051", "RACKET_CONFOUNDER", "same racket beside the head"),
    ("sv_052", "RACKET_CONFOUNDER", "same racket beside the head"),
    ("sv_053", "RACKET_CONFOUNDER", "same racket beside the head"),
    ("sv_054", "RACKET_CONFOUNDER", "same racket beside the head"),
    ("sv_055", "REAL_SHUTTLE", "white shuttle above the net, moving across the three frames"),
    ("sv_056", "REAL_SHUTTLE", "white shuttle above the net, clearly translating"),
    ("sv_057", "REAL_SHUTTLE", "white shuttle in flight past the player's head"),
    ("sv_058", "REAL_SHUTTLE", "shuttle against the plain wall, unmistakable"),
    ("sv_059", "REAL_SHUTTLE", "motion-blurred shuttle streak against the wall"),
    ("sv_060", "REAL_SHUTTLE", "shuttle below the barrier, translating"),
    ("sv_061", "REAL_SHUTTLE", "shuttle on the court surface"),
    ("sv_062", "REAL_SHUTTLE", "shuttle on the court line"),
    ("sv_063", "RACKET_CONFOUNDER", "bright spot travelling with the racket head through all three frames"),
    ("sv_064", "REAL_SHUTTLE", "blurred shuttle above the net"),
    ("sv_065", "REAL_SHUTTLE", "motion-blurred shuttle against the barrier"),
    # ---------------------------------------------------- video5_lindan (frozen test)
    ("sv_101", "REAL_SHUTTLE", "shuttle appearing high against the barrier during a smash"),
    ("sv_102", "REAL_SHUTTLE", "shuttle in flight, translating across frames"),
    ("sv_103", "REAL_SHUTTLE", "shuttle descending past the barrier"),
    ("sv_104", "REAL_SHUTTLE", "shuttle above the racket at the top of a smash"),
    ("sv_105", "REAL_SHUTTLE", "shuttle in front of the sponsor banner, translating"),
    ("sv_106", "REAL_SHUTTLE", "shuttle over the net, translating"),
    ("sv_107", "REAL_SHUTTLE", "shuttle low over the court"),
    ("sv_108", "REAL_SHUTTLE", "shuttle mid-court, translating"),
    ("sv_109", "REAL_SHUTTLE", "shuttle in front of the player, translating"),
    ("sv_110", "REAL_SHUTTLE", "shuttle against the dark upper background, translating"),
    ("sv_111", "OTHER_CONFOUNDER", "small white mark at an IDENTICAL image position in all three frames - a fixed scene element, not a shuttle"),
    ("sv_112", "REAL_SHUTTLE", "bright blob at the racket head, separate from the dark racket ellipse"),
    ("sv_113", "OTHER_CONFOUNDER", "the same static white mark as sv_111, 98 frames later"),
    ("sv_114", "OTHER_CONFOUNDER", "the same static white mark, 143 frames after sv_111"),
    ("sv_115", "REAL_SHUTTLE", "shuttle at the server's hand, absent at t-4"),
    ("sv_116", "REAL_SHUTTLE", "shuttle held in the serving hand; the racket blur overlaps it, so the box is inside a racket box while the object is unmistakably a shuttle"),
    ("sv_117", "REAL_SHUTTLE", "box sits on the lower part of a visible shuttle's motion blur"),
    ("sv_118", "REAL_SHUTTLE", "white cone with a visible skirt, descending across the frames"),
    ("sv_119", "REAL_SHUTTLE", "shuttle above the racket blur, visibly descending at t-4 and t-2"),
    ("sv_120", "REAL_SHUTTLE", "shuttle at the net, visibly descending across the frames"),
]


def auc(pos, neg):
    """Mann-Whitney AUC of `pos` scoring HIGHER than `neg`. 0.5 = no discrimination."""
    pos = [p for p in pos if p is not None and math.isfinite(p)]
    neg = [n for n in neg if n is not None and math.isfinite(n)]
    if not pos or not neg:
        return None, len(pos), len(neg)
    wins = ties = 0
    for p in pos:
        for n in neg:
            if p > n:
                wins += 1
            elif p == n:
                ties += 1
    return (wins + 0.5 * ties) / (len(pos) * len(neg)), len(pos), len(neg)


def quant(v):
    v = sorted(x for x in v if x is not None and math.isfinite(x))
    if not v:
        return {"n": 0}
    def q(p):
        return round(v[min(len(v) - 1, int(p * len(v)))], 4)
    return {"n": len(v), "min": round(v[0], 4), "p25": q(.25),
            "median": round(v[len(v) // 2], 4), "p75": q(.75), "p90": q(.90),
            "p95": q(.95), "p99": q(.99), "max": round(v[-1], 4)}


def overlap_fraction(a, b):
    """Fraction of the two distributions' ranges that overlaps - a blunt but honest
    statement of separability that does not depend on a threshold."""
    a = sorted(x for x in a if x is not None and math.isfinite(x))
    b = sorted(x for x in b if x is not None and math.isfinite(x))
    if not a or not b:
        return None
    lo, hi = max(a[0], b[0]), min(a[-1], b[-1])
    if hi <= lo:
        return 0.0
    in_a = sum(1 for x in a if lo <= x <= hi) / len(a)
    in_b = sum(1 for x in b if lo <= x <= hi) / len(b)
    return round((in_a + in_b) / 2, 4)


def main():
    os.makedirs(os.path.join(BASE, "evaluation"), exist_ok=True)
    with open(os.path.join(BASE, "labels", "episodes_frozen.json"),
              encoding="utf-8") as f:
        frozen = json.load(f)
    eps = {e["episode_id"]: e for e in frozen["episodes"]}

    rows = []
    for eid, label, note in LABELS:
        if eid not in eps:
            raise SystemExit(f"{eid} is not in the frozen episode set")
        e = eps[eid]
        rows.append({"episode_id": eid, "clip": e["clip"], "split": e["split"],
                     "frame_index": e["frame_index"], "band": e["band"],
                     "label": label, "note": note, "evidence": e["evidence"]})
    labelled = {r["episode_id"] for r in rows}
    unlabelled = [e["episode_id"] for e in frozen["episodes"]
                  if e["episode_id"] not in labelled]

    by_label = collections.Counter(r["label"] for r in rows)
    by_split = collections.defaultdict(collections.Counter)
    for r in rows:
        by_split[r["split"]][r["label"]] += 1

    with open(os.path.join(BASE, "labels", "pass1.json"), "w", encoding="utf-8") as f:
        json.dump({"protocol": REVIEW_PROTOCOL, "n_labelled": len(rows),
                   "n_unlabelled": len(unlabelled),
                   "unlabelled_episode_ids": unlabelled,
                   "by_label": dict(by_label),
                   "by_split_and_label": {k: dict(v) for k, v in sorted(by_split.items())},
                   "labels": rows}, f, indent=1)

    # ------------------------------------------------- STEP 4/6: does anything separate?
    real = [r for r in rows if r["label"] == "REAL_SHUTTLE"]
    rack = [r for r in rows if r["label"] == "RACKET_CONFOUNDER"]
    other = [r for r in rows if r["label"] == "OTHER_CONFOUNDER"]

    def field(rs, k):
        return [r["evidence"].get(k) for r in rs]

    signals = {}
    for name, key, direction in [
            ("shuttle_confidence", "shuttle_confidence", "higher_for_real"),
            ("shuttle_inside_racket", "shuttle_inside_racket", "higher_for_confounder"),
            ("max_racket_iou", "max_racket_iou", "higher_for_confounder"),
            ("nearest_racket_distance_normalised", "nearest_racket_distance_normalised",
             "higher_for_real"),
            ("area_ratio_shuttle_over_racket", "area_ratio_shuttle_over_racket",
             "higher_for_confounder"),
            ("shuttle_area_px", "shuttle_area_px", "higher_for_confounder"),
            ("attached_to_racket_score", "attached_to_racket_score",
             "higher_for_confounder"),
            ("relative_motion_normalised", "relative_motion_normalised",
             "higher_for_real"),
            ("shuttle_motion_px", "shuttle_motion_px", "higher_for_real"),
            ("shuttle_racket_relative_motion_px", "shuttle_racket_relative_motion_px",
             "higher_for_real")]:
        rv, cv = field(real, key), field(rack, key)
        if direction == "higher_for_real":
            a, b = rv, cv
        else:
            a, b = cv, rv
        v, npos, nneg = auc(a, b)
        signals[name] = {
            "direction_tested": direction,
            "auc": None if v is None else round(v, 4),
            "n_real_with_value": sum(1 for x in rv if x is not None),
            "n_racket_confounder_with_value": sum(1 for x in cv if x is not None),
            "real_shuttle": quant(rv),
            "racket_confounder": quant(cv),
            "range_overlap_fraction": overlap_fraction(rv, cv),
        }

    doc = {
        "what_this_measures": "whether any single measured signal separates REAL_SHUTTLE "
                              "from RACKET_CONFOUNDER on the labelled episodes. AUC 0.5 "
                              "means no discrimination; the direction tested is stated per "
                              "signal so an AUC below 0.5 means the signal points the "
                              "OPPOSITE way to the hypothesis.",
        "n_labelled": len(rows),
        "counts": dict(by_label),
        "by_split_and_label": {k: dict(v) for k, v in sorted(by_split.items())},
        "n_unlabelled_in_corpus": len(unlabelled),
        "signals": signals,
        "caveat": REVIEW_PROTOCOL["why_that_is_a_trade"],
    }
    with open(os.path.join(BASE, "evaluation", "signal_discrimination.json"), "w",
              encoding="utf-8") as f:
        json.dump(doc, f, indent=1)

    print(f"  labelled {len(rows)}  unlabelled {len(unlabelled)}")
    print(f"  by label {dict(by_label)}")
    for s, c in sorted(by_split.items()):
        print(f"    {s:16s} {dict(c)}")
    print("\n  SIGNAL DISCRIMINATION  REAL_SHUTTLE vs RACKET_CONFOUNDER")
    print(f"    {'signal':38s} {'AUC':>6s}  {'nR':>3s} {'nC':>3s}  "
          f"{'real median':>12s} {'conf median':>12s}  overlap")
    for name, s in signals.items():
        print(f"    {name:38s} {str(s['auc']):>6s}  "
              f"{s['n_real_with_value']:>3d} {s['n_racket_confounder_with_value']:>3d}  "
              f"{str(s['real_shuttle'].get('median')):>12s} "
              f"{str(s['racket_confounder'].get('median')):>12s}  "
              f"{s['range_overlap_fraction']}")


if __name__ == "__main__":
    main()
