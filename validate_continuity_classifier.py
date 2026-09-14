"""
STEP 10 — automatic classification vs the manually verified Video 2 events.

Methodological point that determines whether this comparison means anything
    The 7 manual verdicts were produced on the ORIGINAL recovery configuration
    (staleness gate 12). Track numbering differs under the fixed configuration, so the
    classifier is run here on original_recovery too. Comparing against fixed_recovery
    would be comparing verdicts about different tracks.

Ground truth is limited to the 7 events that were actually inspected by eye. Nothing is
invented for events that were never reviewed; unreviewed automatic events are reported
separately as UNVALIDATED rather than scored.
"""
from __future__ import annotations

import argparse
import collections
import json
import os

from player_tracking.config import load_config
from player_tracking.identity_continuity import (AMBIGUOUS, TRACK_FRAGMENTATION,
                                                 TRUE_ID_SWITCH)
from player_tracking.schemas import to_jsonable
from analyze_identity_continuity import run_one

HERE = os.path.dirname(os.path.abspath(__file__))

# The 7 manually inspected Video 2 events, from
# outputs/id_switch_fix/events/classified_events.json. Verdicts reached by eye against
# side-by-side baseline/recovery renders plus the numeric record.
#
# Mapping the previous vocabulary onto this module's classes:
#   TRACK_FRAGMENTATION      -> TRACK_FRAGMENTATION   (same player, new id)
#   FALSE_HEURISTIC_FLAG     -> NOT_A_CONTINUATION    (the pairing was never real)
MANUAL = [
    {"old_track_id": 2, "new_track_id": 5, "frame": 18198,
     "manual": "NOT_A_CONTINUATION",
     "note": "ghost box of track 2 lay on the sponsor boards, not on a player; "
             "track 5 is a different player entering"},
    {"old_track_id": 3, "new_track_id": 9, "frame": 18593,
     "manual": "NOT_A_CONTINUATION",
     "note": "flagged identically in baseline; not recovery related"},
    {"old_track_id": 8, "new_track_id": 10, "frame": 19709,
     "manual": "TRACK_FRAGMENTATION",
     "note": "same near-court player, track 8 died of staleness, track 10 born on them"},
    {"old_track_id": 8, "new_track_id": 12, "frame": 19719,
     "manual": "NOT_A_CONTINUATION",
     "note": "double count of the 8->10 episode"},
    {"old_track_id": 16, "new_track_id": 17, "frame": 20654,
     "manual": "TRACK_FRAGMENTATION",
     "note": "same player, track 16 died of staleness"},
    {"old_track_id": 16, "new_track_id": 18, "frame": 20659,
     "manual": "NOT_A_CONTINUATION",
     "note": "double count of the 16->17 episode"},
    {"old_track_id": 19, "new_track_id": 20, "frame": 21155,
     "manual": "TRACK_FRAGMENTATION",
     "note": "same player, track 19 died of staleness"},
]

CONTINUATION_CLASSES = {TRACK_FRAGMENTATION}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--start", type=float, default=300.0)
    ap.add_argument("--seconds", type=float, default=60.0)
    ap.add_argument("--chunk", type=int, default=8)
    ap.add_argument("--floor", type=float, default=0.03)
    ap.add_argument("--out-dir",
                    default=os.path.join(HERE, "outputs", "identity_continuity"))
    a = ap.parse_args()

    cfg = load_config()
    os.makedirs(os.path.join(a.out_dir, "validation"), exist_ok=True)

    print("running original_recovery (the configuration the manual audit was done on)",
          flush=True)
    pipe, meta, records, events, analysis, metrics = run_one(
        cfg, a.video, a.start, a.seconds, a.chunk, "original_recovery", a.floor)

    auto = {}
    for e in analysis["events"]:
        if e["old_track_id"] is None:
            continue
        auto[(e["old_track_id"], e["new_track_id"])] = e

    rows, correct, incorrect, ambiguous = [], 0, 0, 0
    for m in MANUAL:
        key = (m["old_track_id"], m["new_track_id"])
        e = auto.get(key)
        if e is None:
            predicted = "NOT_A_CONTINUATION"
            detail = {"reason": "the pair was never proposed as a candidate "
                                "(different shot, gap beyond the search window, or "
                                "score below the candidate floor)"}
            score = None
        else:
            predicted = (TRACK_FRAGMENTATION
                         if e["classification"] == TRACK_FRAGMENTATION
                         else (AMBIGUOUS if e["classification"] == AMBIGUOUS
                               else "NOT_A_CONTINUATION"))
            detail = {"raw_classification": e["classification"],
                      "components": e["components"],
                      "evidence": e["evidence"]}
            score = e["fragmentation_score"]
        if predicted == AMBIGUOUS:
            ambiguous += 1
            ok = None
        else:
            ok = (predicted == m["manual"])
            correct += int(ok)
            incorrect += int(not ok)
        rows.append({**m, "automatic": predicted, "agrees": ok,
                     "fragmentation_score": score, "detail": detail})

    tp = sum(1 for r in rows if r["automatic"] == TRACK_FRAGMENTATION
             and r["manual"] == TRACK_FRAGMENTATION)
    fp = sum(1 for r in rows if r["automatic"] == TRACK_FRAGMENTATION
             and r["manual"] != TRACK_FRAGMENTATION)
    fn = sum(1 for r in rows if r["automatic"] != TRACK_FRAGMENTATION
             and r["manual"] == TRACK_FRAGMENTATION)
    precision = tp / (tp + fp) if (tp + fp) else None
    recall = tp / (tp + fn) if (tp + fn) else None

    reviewed = {(m["old_track_id"], m["new_track_id"]) for m in MANUAL}
    unvalidated = [e for k, e in auto.items() if k not in reviewed]

    doc = {
        "method": "the 7 manually inspected Video 2 events only. No ground truth was "
                  "invented for events that were not reviewed by eye.",
        "configuration": "original_recovery - the configuration the manual audit used; "
                         "track numbering differs under fixed_recovery",
        "total_manual_events": len(MANUAL),
        "correct": correct, "incorrect": incorrect, "ambiguous": ambiguous,
        "fragmentation_precision": None if precision is None else round(precision, 4),
        "fragmentation_recall": None if recall is None else round(recall, 4),
        "true_positives": tp, "false_positives": fp, "false_negatives": fn,
        "comparison": rows,
        "unvalidated_automatic_events": [
            {"old_track_id": e["old_track_id"], "new_track_id": e["new_track_id"],
             "classification": e["classification"],
             "fragmentation_score": e["fragmentation_score"]}
            for e in unvalidated],
        "note_on_unvalidated": "these were produced by the classifier but never "
                               "inspected by eye, so they are listed, not scored",
    }
    with open(os.path.join(a.out_dir, "validation", "manual_ground_truth.json"),
              "w", encoding="utf-8") as f:
        json.dump(to_jsonable({"events": MANUAL}), f, indent=1)
    with open(os.path.join(a.out_dir, "validation",
                           "classification_comparison.json"), "w",
              encoding="utf-8") as f:
        json.dump(to_jsonable(doc), f, indent=1)

    print(f"\n{'old':>4} {'new':>4} {'manual':<22} {'automatic':<22} {'score':>7} ok")
    for r in rows:
        s = "-" if r["fragmentation_score"] is None else f"{r['fragmentation_score']:.3f}"
        mark = {True: "yes", False: "NO", None: "amb"}[r["agrees"]]
        print(f"{r['old_track_id']:>4} {r['new_track_id']:>4} {r['manual']:<22} "
              f"{r['automatic']:<22} {s:>7} {mark}")
    print(f"\ncorrect {correct}  incorrect {incorrect}  ambiguous {ambiguous}")
    print(f"fragmentation precision {precision}  recall {recall}")
    print(f"unvalidated automatic events: {len(unvalidated)}")


if __name__ == "__main__":
    main()
