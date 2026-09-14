"""
STEP 8/9 - visibility and background labels for the blind sample, and the join that
turns them into measured recall.

    python small_shuttle_visibility_labels.py

PROCEDURE, STATED IN FULL BECAUSE IT AFFECTS HOW MUCH THE NUMBERS ARE WORTH
    Sample      48 ground-truth shuttles under 10 px equivalent diameter from the
                VALIDATION split, chosen by `deterministic_sample` over (clip,
                frame_number) - evenly spaced, no seed, reproducible.
    Blinding    rendered by `contact_sheet(..., blind=True)`, which draws every box in
                ONE colour and prints only the diameter. The evaluator could not see
                which shuttles the detector found. (The first render of this sheet
                colour-coded the box by outcome; it was discarded and re-rendered.)
    Evaluator   the automated agent that produced this audit, working from the rendered
                contact sheet alone. This is NOT an independent human annotator, and the
                labels below carry that limitation.
    Labels      VISIBLE / PARTIALLY_OCCLUDED / HEAVILY_OCCLUDED / UNKNOWN, plus one
                background-context label per panel.
    Unblinding  outcomes were joined only after every label was written to this file.

WHAT 48 SAMPLES CAN AND CANNOT SUPPORT
    n = 48 gives roughly +/-14 pp on a proportion near 0.5. It can tell you that heavy
    occlusion is rare. It cannot resolve a 5 pp recall difference between backgrounds,
    and no such claim is made from it.
"""
from __future__ import annotations

import collections
import csv
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from small_shuttle_audit import OUT, wilson, write_csv          # noqa: E402

# panel -> (visibility, background_context)
LABELS = {
    0:  ("VISIBLE", "COURT_LINE"),
    1:  ("VISIBLE", "ADVERT_TEXT"),
    2:  ("VISIBLE", "CROWD"),
    3:  ("VISIBLE", "ADVERT_TEXT"),
    4:  ("VISIBLE", "ADVERT_BOARD"),
    5:  ("VISIBLE", "ADVERT_BOARD"),
    6:  ("VISIBLE", "ADVERT_BOARD"),
    7:  ("VISIBLE", "DARK_LOW_LIGHT"),
    8:  ("VISIBLE", "ADVERT_TEXT"),
    9:  ("VISIBLE", "ADVERT_BOARD"),
    10: ("VISIBLE", "COURT_FLOOR"),
    11: ("VISIBLE", "COURT_FLOOR"),
    12: ("VISIBLE", "COURT_FLOOR"),
    13: ("VISIBLE", "COURT_FLOOR"),
    14: ("VISIBLE", "ADVERT_TEXT"),
    15: ("VISIBLE", "COURT_FLOOR"),
    16: ("VISIBLE", "COURT_FLOOR"),
    17: ("VISIBLE", "ADVERT_BOARD"),
    18: ("VISIBLE", "COURT_FLOOR"),
    19: ("VISIBLE", "ADVERT_BOARD"),
    20: ("PARTIALLY_OCCLUDED", "PLAYER_BODY"),
    21: ("PARTIALLY_OCCLUDED", "PLAYER_BODY"),
    22: ("VISIBLE", "COURT_FLOOR"),
    23: ("VISIBLE", "COURT_LINE"),
    24: ("VISIBLE", "NET"),
    25: ("VISIBLE", "COURT_FLOOR"),
    26: ("PARTIALLY_OCCLUDED", "PLAYER_BODY"),
    27: ("VISIBLE", "COURT_FLOOR"),
    28: ("VISIBLE", "ADVERT_BOARD"),
    29: ("VISIBLE", "COURT_LINE"),
    30: ("VISIBLE", "DARK_LOW_LIGHT"),
    31: ("PARTIALLY_OCCLUDED", "PLAYER_RACKET"),
    32: ("PARTIALLY_OCCLUDED", "NET"),
    33: ("VISIBLE", "COURT_FLOOR"),
    34: ("VISIBLE", "COURT_FLOOR"),
    35: ("PARTIALLY_OCCLUDED", "NET"),
    36: ("VISIBLE", "DARK_LOW_LIGHT"),
    37: ("VISIBLE", "ADVERT_BOARD"),
    38: ("VISIBLE", "ADVERT_BOARD"),
    39: ("VISIBLE", "COURT_FLOOR"),
    40: ("VISIBLE", "COURT_LINE"),
    41: ("VISIBLE", "CROWD"),
    42: ("VISIBLE", "ADVERT_TEXT"),
    43: ("VISIBLE", "COURT_LINE"),
    44: ("VISIBLE", "CROWD"),
    45: ("VISIBLE", "COURT_FLOOR"),
    46: ("VISIBLE", "ADVERT_BOARD"),
    47: ("VISIBLE", "DARK_LOW_LIGHT"),
}


def main(split="valid"):
    src = os.path.join(OUT, f"blind_visibility_sample_{split}.csv")
    with open(src, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    if len(rows) != len(LABELS):
        raise SystemExit(f"sample is {len(rows)} rows but {len(LABELS)} labels exist - "
                         f"the sheet was re-rendered and the labels no longer apply")
    joined = []
    for r in rows:
        vis, bg = LABELS[int(r["panel"])]
        joined.append({**r, "visibility": vis, "background_context": bg,
                       "detected": r["detected"] == "True"})

    def block(key):
        out = []
        for v in sorted({j[key] for j in joined}):
            sub = [j for j in joined if j[key] == v]
            k = sum(j["detected"] for j in sub)
            lo, hi = wilson(k, len(sub))
            out.append({key: v, "n": len(sub), "detected": k,
                        "recall": round(k / len(sub), 4),
                        "recall_ci_lo": lo, "recall_ci_hi": hi,
                        "median_diameter_px": round(sorted(
                            float(j["diameter"]) for j in sub)[len(sub) // 2], 3)})
        return out

    vis, bg = block("visibility"), block("background_context")
    doc = {
        "split": split, "n": len(joined),
        "procedure": {
            "selection": "deterministic_sample over (clip, frame_number) among GT with "
                         "diameter < 10px; evenly spaced, no seed",
            "blinding": "contact sheet drew every box in one colour and printed only the "
                        "diameter; outcomes joined after labelling",
            "evaluator": "the automated agent running this audit, from the rendered sheet "
                         "only - NOT an independent human annotator",
            "limitation": "n=48 gives roughly +/-14 pp on a proportion near 0.5; this "
                          "sample sizes the occlusion rate, it does not resolve small "
                          "recall differences between backgrounds"},
        "visibility_counts": dict(collections.Counter(j["visibility"] for j in joined)),
        "recall_by_visibility": vis,
        "recall_by_background": bg,
        "overall_recall_in_sample": round(sum(j["detected"] for j in joined)
                                          / len(joined), 4),
    }
    write_csv(os.path.join(OUT, f"visibility_sample_labelled_{split}.csv"), joined)
    write_csv(os.path.join(OUT, f"visibility_recall_{split}.csv"), vis + bg)
    with open(os.path.join(OUT, f"visibility_{split}.json"), "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1)

    print(f"blind visibility sample, {split}: n={len(joined)}  "
          f"recall {doc['overall_recall_in_sample']:.4f}")
    print(f"  counts {doc['visibility_counts']}")
    for t in vis + bg:
        k = "visibility" if "visibility" in t else "background_context"
        print(f"  {t[k]:<22}n {t['n']:>3}  recall {t['recall']:.3f}  "
              f"95% [{t['recall_ci_lo']}, {t['recall_ci_hi']}]  "
              f"med {t['median_diameter_px']}px")


if __name__ == "__main__":
    main()
