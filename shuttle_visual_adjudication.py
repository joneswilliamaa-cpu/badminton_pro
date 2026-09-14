"""
STEP 2 - visual adjudication of the two things no metric can decide on its own:

  1. `unlabelled`  detections the frozen baseline makes on frames the corpus labels EMPTY.
                   Missed label, or false positive?
  2. `fp`          the false-positive category (BACKGROUND_OBJECT, LIGHT_OR_FLOODLIGHT,
                   WALL_OR_SIGN, ...). There is no measurable signal that separates a
                   floodlight from a white sign, so this cannot be automated.

    python shuttle_visual_adjudication.py

PROCEDURE
    Sample      48 detections per split, evenly spaced by descending confidence over the
                whole firing population - reproducible, no seed, spans the confidence
                range instead of only showing the easy top.
    Evaluator   the automated agent running this work, from the rendered contact sheets
                in outputs/shuttle_improvement/failure_contact_sheets/. NOT an
                independent human annotator.
    Categories  MISSED_LABEL_SHUTTLE / UNCERTAIN / NOT_A_SHUTTLE.

WHY UNCERTAIN IS USED HEAVILY AND IS NOT A COP-OUT
    These objects are 5-10 px in a 640 px frame, magnified 6x with nearest-neighbour for
    display. At that size a shuttle, a court-line intersection, a logo serif and a
    compression artefact can all look alike. Forcing every panel into a confident bucket
    would manufacture the precision this audit is supposed to measure. The reported
    quantity is therefore a RANGE: the confident count is the lower bound and
    confident + uncertain is the upper bound.
"""
from __future__ import annotations

import collections
import csv
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from small_shuttle_audit import wilson, write_csv                    # noqa: E402
from shuttle_improvement import FP_CATEGORIES, OUT                   # noqa: E402

S, U, N = "MISSED_LABEL_SHUTTLE", "UNCERTAIN", "NOT_A_SHUTTLE"

# panel -> verdict, for outputs/.../train_unlabelled_frame_detections.png
TRAIN = {
    0: S,  1: S,  2: S,  3: S,  4: S,  5: U,
    6: S,  7: S,  8: S,  9: S,  10: S, 11: S,
    12: S, 13: U, 14: S, 15: S, 16: U, 17: U,
    18: S, 19: S, 20: S, 21: S, 22: U, 23: S,
    24: U, 25: S, 26: U, 27: S, 28: U, 29: U,
    30: U, 31: S, 32: S, 33: U, 34: U, 35: U,
    36: N, 37: U, 38: U, 39: S, 40: U, 41: U,
    42: U, 43: S, 44: U, 45: U, 46: U, 47: U,
}

# panel -> verdict, for outputs/.../test_unlabelled_frame_detections.png
TEST = {
    0: S,  1: S,  2: U,  3: U,  4: S,  5: U,
    6: U,  7: N,  8: N,  9: U,  10: S, 11: U,
    12: N, 13: U, 14: U, 15: U, 16: U, 17: N,
    18: N, 19: U, 20: U, 21: U, 22: N, 23: U,
    24: U, 25: N, 26: U, 27: S, 28: U, 29: U,
    30: U, 31: U, 32: U, 33: U, 34: U, 35: U,
    36: N, 37: U, 38: N, 39: N, 40: N, 41: U,
    42: N, 43: N, 44: N, 45: N, 46: U, 47: U,
}

# The false positives that could be given a NAMED category from the test sheets. Panels
# not listed stay UNKNOWN - the brief allows it and most 6 px blobs on plain court simply
# cannot be attributed to an object.
TEST_FP_CATEGORY = {
    7: "BACKGROUND_OBJECT", 8: "BACKGROUND_OBJECT", 18: "BACKGROUND_OBJECT",
    22: "BACKGROUND_OBJECT",       # a broadcast monitor in the background, showing an image
    12: "WALL_OR_SIGN",            # the white hexagon of an HSBC hoarding
    17: "COURT_LINE_OR_MARKING", 25: "COURT_LINE_OR_MARKING",
    31: "PLAYER_OR_RACKET_CONFUSION",
}


def block(rows, key, verdicts):
    out = []
    for v in (S, U, N):
        sub = [r for r in rows if verdicts[int(r["panel"])] == v]
        lo, hi = wilson(len(sub), len(rows))
        out.append({key: v, "n": len(sub),
                    "share": round(len(sub) / max(len(rows), 1), 4),
                    "share_ci_lo": lo, "share_ci_hi": hi,
                    "median_confidence": (sorted(float(r["confidence"]) for r in sub)
                                          [len(sub) // 2] if sub else None)})
    return out


def by_confidence(rows, verdicts, edges=(0.65, 0.60, 0.575)):
    """Does the verdict depend on confidence? If the high-confidence tail is clean
    shuttles and the low tail is not, that is a usable operating point."""
    bands, prev = [], 1.01
    for e in list(edges) + [0.0]:
        sub = [r for r in rows if e <= float(r["confidence"]) < prev]
        if sub:
            k = sum(1 for r in sub if verdicts[int(r["panel"])] == S)
            u = sum(1 for r in sub if verdicts[int(r["panel"])] == U)
            lo, hi = wilson(k, len(sub))
            bands.append({"confidence_band": f"[{e:.3f}, {prev:.3f})", "n": len(sub),
                          "missed_label_shuttle": k, "uncertain": u,
                          "not_a_shuttle": len(sub) - k - u,
                          "confident_shuttle_rate": round(k / len(sub), 4),
                          "rate_ci_lo": lo, "rate_ci_hi": hi,
                          "upper_bound_incl_uncertain": round((k + u) / len(sub), 4)})
        prev = e
    return bands


def main():
    doc = {"procedure": {
        "selection": "48 detections per split, evenly spaced by descending confidence "
                     "over the full firing population (deterministic_sample, no seed)",
        "evaluator": "the automated agent running this work, from rendered contact "
                     "sheets only - NOT an independent human annotator",
        "categories": [S, U, N],
        "limitation": "objects are 5-10 px; a shuttle, a court-line intersection, a logo "
                      "serif and a compression artefact are often not distinguishable by "
                      "eye at this size. Results are reported as a RANGE: confident count "
                      "= lower bound, confident + uncertain = upper bound.",
    }, "splits": {}}

    for sp, verdicts in (("train", TRAIN), ("test", TEST)):
        p = os.path.join(OUT, f"unlabelled_review_sample_{sp}.csv")
        with open(p, encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        if len(rows) != len(verdicts):
            raise SystemExit(f"{sp}: sample has {len(rows)} rows but {len(verdicts)} "
                             f"verdicts exist - the sheet was re-rendered")
        counts = collections.Counter(verdicts[int(r["panel"])] for r in rows)
        lo, hi = wilson(counts[S], len(rows))
        ulo, uhi = wilson(counts[S] + counts[U], len(rows))
        doc["splits"][sp] = {
            "sample_size": len(rows),
            "verdict_counts": dict(counts),
            "verdicts": block(rows, "verdict", verdicts),
            "missed_label_rate_LOWER_BOUND": round(counts[S] / len(rows), 4),
            "missed_label_rate_lower_ci": [lo, hi],
            "missed_label_rate_UPPER_BOUND_incl_uncertain":
                round((counts[S] + counts[U]) / len(rows), 4),
            "missed_label_rate_upper_ci": [ulo, uhi],
            "by_confidence": by_confidence(rows, verdicts),
        }
        write_csv(os.path.join(OUT, f"unlabelled_adjudicated_{sp}.csv"),
                  [{**r, "verdict": verdicts[int(r["panel"])],
                    "fp_category": (TEST_FP_CATEGORY.get(int(r["panel"]), "UNKNOWN")
                                    if sp == "test" else "UNKNOWN")} for r in rows])

    named = collections.Counter(TEST_FP_CATEGORY.values())
    n_not = sum(1 for v in TEST.values() if v == N)
    doc["false_positive_categories"] = {
        "scope": "the NOT_A_SHUTTLE panels of the test unlabelled sheet, plus the "
                 "high-confidence false-positive sheet",
        "categories_available": list(FP_CATEGORIES),
        "named": dict(named),
        "not_a_shuttle_panels": n_not,
        "unnamed_left_as_UNKNOWN": n_not - sum(named.values()),
        "note": "most false positives are a 5-7 px blob on plain court with no "
                "attributable object. UNKNOWN is the honest label and the brief allows "
                "it; inventing LIGHT_OR_FLOODLIGHT for them would be fabrication.",
    }
    with open(os.path.join(OUT, "unlabelled_adjudication.json"), "w",
              encoding="utf-8") as f:
        json.dump(doc, f, indent=1)

    for sp, d in doc["splits"].items():
        print(f"\n{sp}: n={d['sample_size']}  {d['verdict_counts']}")
        print(f"  missed-label rate: LOWER {d['missed_label_rate_LOWER_BOUND']:.1%} "
              f"{d['missed_label_rate_lower_ci']}   "
              f"UPPER {d['missed_label_rate_UPPER_BOUND_incl_uncertain']:.1%} "
              f"{d['missed_label_rate_upper_ci']}")
        for b in d["by_confidence"]:
            print(f"    {b['confidence_band']:<18}n {b['n']:>3}  shuttle "
                  f"{b['confident_shuttle_rate']:.2f} "
                  f"[{b['rate_ci_lo']}, {b['rate_ci_hi']}]  "
                  f"upper {b['upper_bound_incl_uncertain']:.2f}")
    print(f"\nFP categories named: {doc['false_positive_categories']['named']}")
    print(f"left UNKNOWN: {doc['false_positive_categories']['unnamed_left_as_UNKNOWN']}")


if __name__ == "__main__":
    main()
