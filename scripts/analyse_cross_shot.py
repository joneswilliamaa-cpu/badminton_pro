"""
STEP 6 / 7 / 8 / 18 - what the labelled cross-shot episodes say about court-plane
evidence, ambiguity, and whether a threshold can be calibrated at all.

    python scripts/analyse_cross_shot.py

Writes outputs/cross_shot/analysis/cross_shot_analysis.json.

THE QUESTION THIS ANSWERS
    "How far can validated court-plane evidence take us across shot boundaries?"

    It is answered descriptively, not by fitting a threshold, and the reason is in the
    labels: the corpus contains ZERO confirmed SAME_PLAYER cross-shot episodes. A
    decision threshold separates two classes; with one class empty there is nothing to
    separate, and any number chosen would be a number chosen to reject everything - which
    is what `enabled: false` already does, honestly and without pretending to be
    calibrated.

WHAT IS STILL WORTH MEASURING WITHOUT POSITIVES
    1. Whether court distance separates KNOWN-DIFFERENT pairs from the rest at all.
    2. The teammate problem: how close together the candidates for one new track sit,
       which is what the ambiguity margin has to survive.
    3. Whether the profile comparison behaves differently from the naive
       last-frame-to-first-frame comparison the same-shot path would have used.
"""
from __future__ import annotations

import collections
import json
import os
import statistics
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

BASE = os.path.join(HERE, "outputs", "cross_shot")
OUT = os.path.join(BASE, "analysis")


def _same_team(a, b):
    """
    Do these two identifications name the same TEAM (or the same non-player role)?

    Compares the part before the `__` suffix, not the whole string. The suffix records
    whether the individual was resolved - `PLAYER_WHITE_KIT_TPE__INDIVIDUAL_UNRESOLVED`
    against `PLAYER_WHITE_KIT_TPE__RESOLVED_YANG_P_H` is two members of the SAME team,
    one of whom happened to have a legible shirt back. Comparing whole strings would put
    that pair in the "different kit" bucket and quietly overstate how well court distance
    separates teams.
    """
    if a is None or b is None:
        return None
    return a.split("__")[0] == b.split("__")[0]


def describe(vals):
    v = sorted(float(x) for x in vals if x is not None)
    if not v:
        return {"n": 0}
    return {
        "n": len(v), "min": round(v[0], 3),
        "p25": round(v[len(v) // 4], 3),
        "median": round(statistics.median(v), 3),
        "p75": round(v[(3 * len(v)) // 4], 3),
        "max": round(v[-1], 3), "mean": round(statistics.fmean(v), 3),
    }


def main():
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(BASE, "labels", "episodes_frozen.json"),
              encoding="utf-8") as f:
        frozen = json.load(f)
    with open(os.path.join(BASE, "labels", "pass1.json"), encoding="utf-8") as f:
        labels = json.load(f)
    with open(os.path.join(BASE, "candidates", "feasibility.json"),
              encoding="utf-8") as f:
        feas = json.load(f)

    by_id = {e["episode_id"]: e for e in frozen["episodes"]}
    rows = []
    for L in labels["labels"]:
        ep = by_id[L["episode_id"]]
        rows.append({**L,
                     "profile_court_distance_m": ep["court"]["profile_court_distance_m"],
                     "endpoint_court_distance_m": ep["court"][
                         "endpoint_court_distance_m"],
                     "boundary_type": ep["boundary"]["boundary_type"],
                     "n_boundaries": ep["boundary"]["n_boundaries"],
                     "old_profile_n": ep["court"]["old_profile"]["n_observations"],
                     "new_profile_n": ep["court"]["new_profile"]["n_observations"],
                     "same_kit": _same_team(L["old_track_identified_as"],
                                            L["new_track_identified_as"])})

    counts = collections.Counter(r["final_label"] for r in rows)
    n_same = counts.get("SAME_PLAYER", 0)

    # ---- court distance by label
    by_label = {lab: describe([r["profile_court_distance_m"] for r in rows
                               if r["final_label"] == lab])
                for lab in sorted(counts)}

    # ---- the teammate problem: distance when the two tracks are the SAME kit vs not
    same_kit = describe([r["profile_court_distance_m"] for r in rows if r["same_kit"]])
    diff_kit = describe([r["profile_court_distance_m"] for r in rows
                         if not r["same_kit"]])

    # ---- STEP 8: how close are the competing candidates for ONE new track?
    groups = collections.defaultdict(list)
    for r in rows:
        groups[(r["segment_id"], r["new_track_id"])].append(r)
    margins = []
    for k, g in sorted(groups.items()):
        ds = sorted((r["profile_court_distance_m"], r) for r in g
                    if r["profile_court_distance_m"] is not None)
        if len(ds) < 2:
            continue
        margins.append({
            "segment_id": k[0], "new_track_id": k[1], "n_candidates": len(ds),
            "closest_m": round(ds[0][0], 3),
            "runner_up_m": round(ds[1][0], 3),
            "separation_m": round(ds[1][0] - ds[0][0], 3),
            "closest_label": ds[0][1]["final_label"],
            "runner_up_label": ds[1][1]["final_label"],
            "closest_is_same_kit_as_new": ds[0][1]["same_kit"],
            "runner_up_is_same_kit_as_new": ds[1][1]["same_kit"],
        })
    tight = [m for m in margins if m["separation_m"] < 0.5]

    # ---- profile vs naive endpoint comparison
    both = [(r["profile_court_distance_m"], r["endpoint_court_distance_m"])
            for r in rows if r["profile_court_distance_m"] is not None
            and r["endpoint_court_distance_m"] is not None]
    delta = describe([abs(a - b) for a, b in both])
    n_profile = sum(1 for r in rows if r["profile_court_distance_m"] is not None)
    n_endpoint = sum(1 for r in rows if r["endpoint_court_distance_m"] is not None)

    # ---- scene composition of the gaps
    scenes = collections.Counter(r["intervening_scene"] for r in rows)
    boundaries = collections.Counter(r["boundary_type"] for r in rows)

    doc = {
        "question": "How far can validated court-plane evidence take us across shot "
                    "boundaries?",
        "corpus": {
            "population_cross_shot_candidates": feas["total_candidates"],
            "candidates_by_video": feas["candidates_by_video"],
            "sampled": labels["n_sampled"],
            "labelled": labels["n_labelled"],
            "unlabelled": labels["n_unlabelled"],
            "label_counts": dict(counts),
            "video_disjoint_three_way_split_possible":
                feas["split_requirement"]["video_disjoint_three_way_split_possible"],
        },
        "THE_BLOCKING_RESULT": {
            "same_player_episodes_confirmed": n_same,
            "consequence": (
                "A decision threshold separates two classes. With zero confirmed "
                "SAME_PLAYER episodes there is no positive class, so "
                "max_gap_frames, court_distance_threshold_m and ambiguity_margin CANNOT "
                "be calibrated from this corpus. They stay null and cross-shot matching "
                "stays disabled."),
            "why_there_are_no_positives": (
                "Every cross-shot pair in this corpus falls into one of two groups. "
                "CROSS-TEAM or cross-role pairs are decisively DIFFERENT on kit colour "
                "alone. SAME-TEAM pairs are two players in identical kit whose backs are "
                "not legible in the wide shot, separated by several seconds of close-up "
                "footage - a human reviewer cannot confirm them either way, so they are "
                "UNCERTAIN. There is no third group."),
        },
        "court_distance_by_label_m": by_label,
        "court_distance_by_kit_m": {
            "same_kit_as_new_track": same_kit,
            "different_kit_or_role": diff_kit,
            "reading": (
                "Court distance separates TEAMS, because in badminton the two sides "
                "occupy opposite halves of a 13.4 m court. It does not separate "
                "TEAMMATES, who share a half. That is a fact about the sport, not about "
                "the estimator, and it caps what court-plane evidence can ever decide "
                "on its own in doubles."),
        },
        "ambiguity": {
            "groups_with_more_than_one_candidate": len(margins),
            "groups_where_top_two_are_within_0.5_m": len(tight),
            "detail": margins,
            "reading": (
                "Where a new track has several eligible old identities, the top two are "
                "frequently the two players on the SAME side of the net, and their "
                "court distances are near-tied. Ambiguity rejection - not the distance "
                "threshold - is what prevents a false merge in those groups."),
        },
        "profile_vs_endpoint_comparison": {
            "episodes_with_a_profile_distance": n_profile,
            "episodes_with_an_endpoint_distance": n_endpoint,
            "abs_difference_m_where_both_exist": delta,
            "reading": (
                "The naive last-frame-to-first-frame comparison, which is what the "
                "same-shot path uses, produces NO NUMBER AT ALL on this population. "
                "A cross-shot episode exists because the camera changed, and the old "
                "track therefore almost always dies inside a close-up where the "
                "homography does not solve - so court_valid_at_end is false and the "
                "endpoint distance is undefined. The robust profile, which reaches back "
                "to the last court-valid observations, is not merely more accurate here: "
                "it is the only one of the two that is computable."),
        },
        "gap_composition": {
            "intervening_scene": dict(scenes),
            "boundary_type": dict(boundaries),
            "reading": (
                "Not one labelled gap showed continuous match play. Every one was a "
                "close-up or a broadcast graphic, which is precisely the footage STEP 5 "
                "says identity must not be carried through without explicit evidence."),
        },
        "rows": rows,
    }
    with open(os.path.join(OUT, "cross_shot_analysis.json"), "w",
              encoding="utf-8") as f:
        json.dump(doc, f, indent=1)

    print(f"  labelled {labels['n_labelled']}  {dict(counts)}")
    print(f"  SAME_PLAYER confirmed          : {n_same}")
    print(f"  court distance by label        : "
          f"{ {k: v.get('median') for k, v in by_label.items()} }")
    print(f"  same-kit median distance       : {same_kit.get('median')} m  "
          f"(n={same_kit.get('n')})")
    print(f"  different-kit median distance  : {diff_kit.get('median')} m  "
          f"(n={diff_kit.get('n')})")
    print(f"  candidate groups               : {len(margins)}, "
          f"of which {len(tight)} have the top two within 0.5 m")
    for m in tight:
        print(f"     {m['segment_id']} newT{m['new_track_id']}: "
              f"{m['closest_m']} vs {m['runner_up_m']} m  "
              f"(separation {m['separation_m']} m)")
    print(f"  distance computable via profile: {n_profile}/{len(rows)}   "
          f"via naive endpoints: {n_endpoint}/{len(rows)}")
    print(f"  intervening scenes             : {dict(scenes)}")


if __name__ == "__main__":
    main()
