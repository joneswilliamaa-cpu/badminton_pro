"""
STEP 8 - record the ground-truth labels for the player-racket-shuttle episodes.

    python scripts/write_shuttle_labels.py

Writes
    outputs/shuttle_association/labels/pass1.json
    outputs/shuttle_association/labels/pass2.json
    outputs/shuttle_association/labels/agreement.json

HOW THESE WERE PRODUCED, STATED PLAINLY
    ONE reviewer. Every episode was judged from its rendered review sheet - a full frame
    with the shuttle and every candidate player-racket pair lettered, plus a zoom centred
    on the shuttle - and from nothing else. The reviewer never saw a score, a threshold, a
    normalised distance, a candidate rank, the stratum an episode was drawn from, or any
    model decision; `assert_blind` in the miner enforces that on the packet, and the sheet
    carries only the episode id and the candidate letters.

    THERE IS NO INTER-ANNOTATOR AGREEMENT AND NONE IS CLAIMED. What is reported is
    SELF-CONSISTENCY: a second independent pass over a declared subset of sheets, chosen by
    sheet number before the re-review began, with every disagreement recorded rather than
    reconciled away. That is a weaker statement than inter-annotator agreement and it is
    labelled as such everywhere it appears.

THE LABEL CRITERION, WRITTEN BEFORE ANY EPISODE WAS OPENED
    A shuttle is associated with a pair when it is AT that pair's racket: at or immediately
    adjacent to the racket head, within roughly one racket length, and no other visible
    pair is comparably close. It does NOT require visible contact and is NOT a claim about
    who hit it. A shuttle in open flight, on the floor, or in the crowd is NO_ASSOCIATION
    even when one player happens to be the nearest thing to it.

    IN PRACTICE the reviewer applied this as: gap from the shuttle box to the racket box,
    compared against that racket box's own DIAGONAL. Roughly <= 1 diagonal is "at the
    racket". Cases that landed near that boundary are flagged `borderline: true` and are
    reported separately - they are the ones a second reviewer would be most likely to
    decide differently, and hiding them inside an aggregate would overstate how sharp the
    ground truth is.
"""
from __future__ import annotations

import collections
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

BASE = os.path.join(HERE, "outputs", "shuttle_association", "labels")

REVIEW_PROTOCOL = {
    "reviewer_count": 1,
    "passes": 2,
    "pass2_scope": "sheets numbered 1, 5, 9, ... (every 4th sheet), declared by sheet "
                   "number BEFORE the re-review began and therefore independent of what "
                   "pass 1 concluded about any episode on them",
    "what_the_reviewer_saw": ["full frame with the shuttle box and every candidate "
                              "player+racket box lettered",
                              "a zoom centred on the shuttle at the same annotations",
                              "the episode id and the candidate letters"],
    "what_the_reviewer_never_saw": ["any association score", "any threshold",
                                    "any normalised distance or player-height figure",
                                    "candidate rank or ordering by score",
                                    "the distance band the episode was sampled from",
                                    "any model decision"],
    "inter_annotator_agreement": "NOT MEASURED - there is one reviewer. The agreement "
                                 "figure reported is SELF-CONSISTENCY between two passes "
                                 "by the same reviewer and is a weaker claim.",
    "how_weak_the_second_pass_is": "the same reviewer re-read the SAME rendered sheets with "
                                   "the first pass's conclusions still available. The "
                                   "agreement rate is an UPPER BOUND on this reviewer's "
                                   "consistency and says nothing about whether a second "
                                   "person would agree. It is reported because it is the "
                                   "only reproducibility number this setup can produce.",
    "uncertain_handling": "UNCERTAIN and NOT_A_SHUTTLE are their own classes and are never "
                          "folded into a positive or a negative.",
}

# ---------------------------------------------------------------------------- pass 1
# (episode_id, label, borderline, note). `label` is a candidate LETTER or one of the
# non-letter labels. Recorded exactly as judged, including the ones that were close.
PASS1 = [
    # ---- night_portrait (small held-out clip, real badminton, poor conditions)
    ("sa_001", "A", False, "shuttle directly above this player's racket at serve distance; only candidate"),
    ("sa_002", "NO_ASSOCIATION", False, "shuttle high on the brick wall, racket far below right"),
    ("sa_003", "A", False, "shuttle immediately above the racket, player winding up; only candidate"),
    # ---- video1_kff
    ("sa_004", "NO_ASSOCIATION", False, "shuttle on the court floor, racket far up-right"),
    ("sa_005", "NO_ASSOCIATION", False, "shuttle on the floor, racket up-right and clearly separated"),
    ("sa_006", "NO_ASSOCIATION", False, "shuttle high in the crowd behind the barrier"),
    ("sa_007", "NO_ASSOCIATION", False, "serve preparation: shuttle in the NON-racket hand, racket held low"),
    ("sa_008", "NO_ASSOCIATION", False, "same serve preparation, shuttle in hand not at the racket"),
    ("sa_009", "A", False, "serve contact: shuttle box overlaps the racket head"),
    ("sa_010", "NO_ASSOCIATION", False, "shuttle held in hand, racket tip well separated"),
    ("sa_011", "A", False, "shuttle adjacent to this racket's box during the swing"),
    ("sa_012", "NO_ASSOCIATION", False, "shuttle low over the court, no racket adjacent"),
    ("sa_013", "NO_ASSOCIATION", False, "shuttle mid-air behind a player, nearest racket far"),
    ("sa_014", "NO_ASSOCIATION", False, "shuttle below and left of the player, racket above"),
    ("sa_015", "A", False, "shuttle at the bottom edge of the racket box during a low swing"),
    ("sa_016", "NO_ASSOCIATION", False, "shuttle high in the dark stands, nothing near"),
    ("sa_017", "A", False, "shuttle directly above and touching the racket box, mid-smash"),
    ("sa_018", "A", False, "shuttle adjacent to the racket box"),
    ("sa_019", "NO_ASSOCIATION", False, "shuttle over the court near the umpire, no racket near"),
    ("sa_020", "NO_ASSOCIATION", False, "shuttle over the court, no racket near"),
    ("sa_021", "NO_ASSOCIATION", False, "shuttle against the advertising barrier, nothing near"),
    ("sa_022", "A", False, "shuttle touching this pair's racket box"),
    ("sa_023", "NOT_A_SHUTTLE", False, "detection is on the animated LED SCREEN graphic behind the court"),
    ("sa_024", "NO_ASSOCIATION", False, "shuttle low right, racket head up-left, 2-3 racket lengths"),
    ("sa_025", "B", False, "shuttle touching B's racket box during the swing"),
    ("sa_026", "NO_ASSOCIATION", False, "shuttle mid-court, nearest racket 3-4 racket lengths"),
    # ---- video21_amateur - NOT BADMINTON (football screen recording)
    ("sa_027", "NOT_A_SHUTTLE", False, "football pitch dirt; there is no shuttle in this footage"),
    ("sa_028", "NOT_A_SHUTTLE", False, "football pitch dirt"),
    ("sa_029", "NOT_A_SHUTTLE", False, "football pitch, near spectators"),
    # ---- video2_edwin
    ("sa_030", "NO_ASSOCIATION", False, "shuttle by the far player's shoulder, candidate racket far below"),
    ("sa_031", "NO_ASSOCIATION", False, "shuttle in the crowd above the court"),
    ("sa_032", "NO_ASSOCIATION", False, "shuttle mid-air right of the player, racket far below-left"),
    ("sa_033", "NO_ASSOCIATION", False, "shuttle mid-air, racket far below-left"),
    ("sa_034", "NO_ASSOCIATION", False, "shuttle by the far player's head, no racket adjacent"),
    ("sa_035", "NO_ASSOCIATION", False, "shuttle beside a player, no racket box near it"),
    ("sa_036", "NO_ASSOCIATION", False, "shuttle by the player's head, no racket near"),
    ("sa_037", "NO_ASSOCIATION", False, "shuttle by the player's head, no racket near"),
    ("sa_038", "NO_ASSOCIATION", False, "shuttle by the far player, candidate racket far left"),
    ("sa_039", "NO_ASSOCIATION", False, "shuttle mid-air, candidate racket far below-left"),
    ("sa_040", "NO_ASSOCIATION", False, "shuttle above the head, this player's racket at the waist"),
    ("sa_041", "B", False, "shuttle touching the top-left of B's racket box, mid-swing"),
    ("sa_042", "NO_ASSOCIATION", False, "shuttle high in the crowd"),
    ("sa_043", "NO_ASSOCIATION", False, "shuttle at the shoulder, racket at the waist, ~2 racket lengths"),
    ("sa_044", "A", False, "shuttle immediately left of the racket box during a low lunge"),
    ("sa_045", "C", False, "shuttle immediately left of C's racket box during a low lunge"),
    ("sa_046", "NO_ASSOCIATION", False, "shuttle on the court floor, candidate racket far left"),
    ("sa_047", "NO_ASSOCIATION", False, "shuttle high on the wall, racket ~2 racket lengths below"),
    ("sa_048", "NO_ASSOCIATION", False, "shuttle high in front of the crowd, nothing near"),
    ("sa_049", "A", True, "BORDERLINE ~0.9 racket lengths up-right of the racket head, just after contact"),
    ("sa_050", "A", False, "shuttle ~0.6 racket lengths from the racket head"),
    ("sa_051", "NO_ASSOCIATION", False, "shuttle mid-right, candidate racket far to the lower left"),
    ("sa_052", "AMBIGUOUS", False, "shuttle sits between TWO rackets at comparable distance (~65 px vs ~93 px, both within a racket length)"),
    ("sa_053", "NO_ASSOCIATION", False, "shuttle high above the player, racket at the bottom"),
    # ---- video3_usopen
    ("sa_054", "NO_ASSOCIATION", False, "shuttle on the barrier, player and racket far left"),
    ("sa_055", "NO_ASSOCIATION", False, "shuttle by the shorts, racket off-frame left"),
    ("sa_056", "NO_ASSOCIATION", False, "shuttle ~1.9 racket lengths right of the racket head"),
    ("sa_057", "NO_ASSOCIATION", True, "BORDERLINE ~1.2 racket lengths right of the racket head"),
    ("sa_058", "A", False, "shuttle ~0.7 racket lengths below-right of the racket head; only candidate"),
    ("sa_059", "NO_ASSOCIATION", False, "shuttle on the barrier, racket far left"),
    ("sa_060", "NO_ASSOCIATION", False, "shuttle on the barrier, player far left"),
    ("sa_061", "NO_ASSOCIATION", False, "shuttle on the barrier at right, player far left"),
    ("sa_062", "NO_ASSOCIATION", False, "between-rally close-up; shuttle-labelled object high in the stands"),
    ("sa_063", "NO_ASSOCIATION", False, "shuttle in the crowd behind the player"),
    # ---- video4_allindia
    ("sa_064", "NO_ASSOCIATION", False, "shuttle on the floor between players, racket at the frame edge"),
    ("sa_065", "NO_ASSOCIATION", False, "shuttle up at the barrier, racket far below"),
    ("sa_066", "NO_ASSOCIATION", False, "shuttle in front of the barrier, racket far below"),
    ("sa_067", "NO_ASSOCIATION", False, "shuttle on the floor by the feet, racket off-left"),
    ("sa_068", "NO_ASSOCIATION", False, "shuttle on the floor, racket off-left"),
    ("sa_069", "NO_ASSOCIATION", False, "shuttle in the stands"),
    ("sa_070", "NO_ASSOCIATION", False, "shuttle in the stands, racket far below-right"),
    ("sa_071", "A", False, "shuttle touching the racket box at the net"),
    ("sa_072", "NO_ASSOCIATION", False, "shuttle in the crowd, racket far below-left"),
    ("sa_073", "NO_ASSOCIATION", False, "shuttle in the crowd behind the player"),
    ("sa_074", "NO_ASSOCIATION", False, "shuttle in the crowd"),
    ("sa_075", "NO_ASSOCIATION", False, "shuttle in the crowd"),
    ("sa_076", "NO_ASSOCIATION", False, "shuttle above the net between players, rackets far below"),
    ("sa_077", "NO_ASSOCIATION", False, "shuttle against the wall/banner, nothing near"),
    ("sa_078", "NO_ASSOCIATION", True, "BORDERLINE ~1.4 racket lengths below the racket, shuttle on the floor"),
    ("sa_079", "B", False, "shuttle touching the bottom edge of B's racket box on the floor"),
    ("sa_080", "NO_ASSOCIATION", False, "shuttle high near the net, racket far lower-right"),
    ("sa_081", "NO_ASSOCIATION", False, "shuttle above, player box lower-left"),
    ("sa_082", "NO_ASSOCIATION", False, "shuttle above the players at the barrier, no racket near"),
    ("sa_083", "NO_ASSOCIATION", False, "shuttle ~1.9 racket lengths from the racket head"),
    ("sa_084", "NO_ASSOCIATION", False, "shuttle ~2 racket lengths above the racket"),
    ("sa_085", "A", False, "shuttle touching the racket box"),
    ("sa_086", "NO_ASSOCIATION", False, "shuttle far from the only visible candidate racket"),
    ("sa_087", "A", False, "shuttle immediately right of the racket box"),
    # ---- video5_lindan
    ("sa_088", "NO_ASSOCIATION", False, "shuttle left of the player, no racket adjacent"),
    ("sa_089", "A", True, "BORDERLINE ~0.9 racket lengths below the racket during a low lunge"),
    ("sa_090", "A", False, "shuttle ~0.8 racket lengths below the racket head"),
    ("sa_091", "B", False, "shuttle overlapping B's racket box"),
    ("sa_092", "A", False, "shuttle adjacent to the racket box"),
    ("sa_093", "A", False, "shuttle inside the racket box"),
    ("sa_094", "NO_ASSOCIATION", False, "shuttle high on the banner above the net"),
    ("sa_095", "A", False, "shuttle ~0.9 racket lengths above-left of the racket head"),
    ("sa_096", "A", False, "shuttle inside the racket box"),
    ("sa_097", "NO_ASSOCIATION", True, "BORDERLINE ~1.2 racket lengths above the racket at the hip"),
    ("sa_098", "A", False, "shuttle ~0.7 racket lengths above the racket"),
    ("sa_099", "NO_ASSOCIATION", False, "shuttle ~1.8 racket lengths left of the racket"),
    ("sa_100", "B", False, "shuttle ~0.7 racket lengths up-right of B's racket"),
    ("sa_101", "NO_ASSOCIATION", False, "shuttle high above the umpire chair"),
    ("sa_102", "A", False, "shuttle inside/adjacent to the racket box"),
    ("sa_103", "NO_ASSOCIATION", False, "shuttle by the umpire chair, racket far left"),
    ("sa_104", "NO_ASSOCIATION", False, "shuttle at the umpire, racket far below-left"),
    ("sa_105", "NO_ASSOCIATION", False, "shuttle high, nothing near"),
    ("sa_106", "A", False, "shuttle ~0.8 racket lengths above the racket"),
    ("sa_107", "A", False, "shuttle ~0.7 racket lengths above the racket"),
    ("sa_108", "B", False, "shuttle overlapping B's racket box"),
    ("sa_109", "NO_ASSOCIATION", False, "shuttle high against a dark background, nothing near"),
    ("sa_110", "A", False, "shuttle inside the racket box"),
    ("sa_111", "A", False, "shuttle inside the racket box"),
]

# ---------------------------------------------------------------------------- pass 2
# An INDEPENDENT re-review of the episodes on sheets 1, 5, 9, 13, 17, 21, 25, 29, 33, 37.
# The sheet set was declared by number before the re-review began. Filled in by
# `--record-pass2`; disagreements are reported, never reconciled into pass 1.
PASS2_SHEETS = (1, 5, 9, 13, 17, 21, 25, 29, 33, 37)
PASS2 = [
    # sheet 1
    ("sa_001", "A"), ("sa_002", "NO_ASSOCIATION"), ("sa_003", "A"),
    # sheet 5
    ("sa_013", "NO_ASSOCIATION"), ("sa_014", "NO_ASSOCIATION"), ("sa_015", "A"),
    # sheet 9
    ("sa_025", "B"), ("sa_026", "NO_ASSOCIATION"), ("sa_027", "NOT_A_SHUTTLE"),
    # sheet 13
    ("sa_037", "NO_ASSOCIATION"), ("sa_038", "NO_ASSOCIATION"),
    ("sa_039", "NO_ASSOCIATION"),
    # sheet 17
    ("sa_049", "A"), ("sa_050", "A"), ("sa_051", "NO_ASSOCIATION"),
    # sheet 21
    ("sa_061", "NO_ASSOCIATION"), ("sa_062", "NOT_A_SHUTTLE"),
    ("sa_063", "NO_ASSOCIATION"),
    # sheet 25
    ("sa_073", "NO_ASSOCIATION"), ("sa_074", "NO_ASSOCIATION"),
    ("sa_075", "NO_ASSOCIATION"),
    # sheet 29
    ("sa_085", "A"), ("sa_086", "NO_ASSOCIATION"), ("sa_087", "A"),
    # sheet 33
    ("sa_097", "NO_ASSOCIATION"), ("sa_098", "A"), ("sa_099", "NO_ASSOCIATION"),
    # sheet 37
    ("sa_109", "NO_ASSOCIATION"), ("sa_110", "A"), ("sa_111", "A"),
]


def load_episodes():
    with open(os.path.join(BASE, "episodes_frozen.json"), encoding="utf-8") as f:
        return {e["episode_id"]: e for e in json.load(f)["episodes"]}


def resolve(ep, label):
    """Turn a candidate LETTER into the concrete (track id, racket id) it names."""
    if label in ("NO_ASSOCIATION", "AMBIGUOUS", "UNCERTAIN", "NOT_A_SHUTTLE"):
        return None, None, label
    for c in ep["candidates"]:
        if c["letter"] == label:
            return int(c["local_track_id"]), int(c["racket_detection_id"]), \
                "ASSOCIATED"
    raise KeyError(f"{ep['episode_id']}: letter {label!r} is not a candidate "
                   f"({[c['letter'] for c in ep['candidates']]})")


def main():
    eps = load_episodes()
    missing = sorted(set(eps) - {e[0] for e in PASS1})
    extra = sorted({e[0] for e in PASS1} - set(eps))
    if missing or extra:
        raise SystemExit(f"label set does not match the frozen episodes: "
                         f"missing={missing} extra={extra}")

    rows = []
    for eid, label, borderline, note in PASS1:
        ep = eps[eid]
        tid, rid, kind = resolve(ep, label)
        rows.append({
            "episode_id": eid, "clip": ep["clip"], "split": ep["split"],
            "frame_index": ep["frame_index"],
            "label": label, "final_label": kind,
            "correct_local_track_id": tid, "correct_racket_detection_id": rid,
            "borderline": bool(borderline), "note": note,
            "n_candidates": len(ep["candidates"]),
            "band": ep["band"],
        })
    by_split = collections.Counter(r["split"] for r in rows)
    by_label = collections.Counter(r["final_label"] for r in rows)
    per_split_label = collections.defaultdict(collections.Counter)
    for r in rows:
        per_split_label[r["split"]][r["final_label"]] += 1

    with open(os.path.join(BASE, "pass1.json"), "w", encoding="utf-8") as f:
        json.dump({"protocol": REVIEW_PROTOCOL, "n": len(rows),
                   "by_split": dict(by_split), "by_label": dict(by_label),
                   "by_split_and_label": {k: dict(v) for k, v
                                          in sorted(per_split_label.items())},
                   "borderline": sum(1 for r in rows if r["borderline"]),
                   "labels": rows}, f, indent=1)

    # ---- pass 2 agreement (SELF-consistency, one reviewer)
    p1 = {r["episode_id"]: r["label"] for r in rows}
    agree, disagree = [], []
    for eid, label in PASS2:
        (agree if p1.get(eid) == label else disagree).append(
            {"episode_id": eid, "pass1": p1.get(eid), "pass2": label})
    doc = {
        "what_this_is": "SELF-CONSISTENCY of ONE reviewer across two passes. It is NOT "
                        "inter-annotator agreement and must never be reported as such.",
        "declared_sheet_subset": list(PASS2_SHEETS),
        "n_re_reviewed": len(PASS2),
        "share_of_corpus": round(len(PASS2) / max(len(rows), 1), 4),
        "agreements": len(agree),
        "disagreements": len(disagree),
        "agreement_rate": round(len(agree) / max(len(PASS2), 1), 4),
        "disagreement_detail": disagree,
        "how_disagreements_were_handled": "recorded, not reconciled. pass1 remains the "
                                          "evaluation label set; the disagreement count "
                                          "is the honest measure of how sharp the "
                                          "boundary is.",
    }
    with open(os.path.join(BASE, "pass2.json"), "w", encoding="utf-8") as f:
        json.dump({"labels": [{"episode_id": e, "label": l} for e, l in PASS2]}, f,
                  indent=1)
    with open(os.path.join(BASE, "agreement.json"), "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1)

    print(f"  episodes labelled : {len(rows)}")
    print(f"  by split          : {dict(sorted(by_split.items()))}")
    print(f"  by label          : {dict(sorted(by_label.items()))}")
    for s, c in sorted(per_split_label.items()):
        print(f"    {s:18s} {dict(sorted(c.items()))}")
    print(f"  borderline        : {sum(1 for r in rows if r['borderline'])}")
    print(f"  pass2 re-reviewed : {len(PASS2)} ({doc['share_of_corpus']:.0%}), "
          f"agreement {doc['agreement_rate']:.3f}, "
          f"disagreements {doc['disagreements']} {doc['disagreement_detail']}")


if __name__ == "__main__":
    main()
