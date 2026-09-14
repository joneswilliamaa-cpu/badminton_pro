"""
STEP 5/6 - the manual labelling workflow.

    python label_continuity_episodes.py template --pass 1     # blank pass-1 sheet
    python label_continuity_episodes.py template --pass 2     # blank pass-2 sheet
    python label_continuity_episodes.py review  --pass 1      # interactive terminal
    python label_continuity_episodes.py status
    python label_continuity_episodes.py freeze                # -> ground truth JSON

ONE QUESTION PER EPISODE
    Are the old track and the new track the same physical player?
    SAME_PLAYER / DIFFERENT_PLAYER / UNCERTAIN. Nothing else replaces this label; the
    reason fields are secondary metadata that explain it and never substitute for it.

UNCERTAIN IS A REAL ANSWER
    The workflow never forces a verdict. An episode where the player is occluded through
    the whole gap has no honest answer, and recording UNCERTAIN is how that fact survives
    into the metrics instead of being averaged away as a coin-flip guess.

TWO PASSES, AND WHY DISAGREEMENT GOES TO UNCERTAIN
    Pass 1 is blind and quick, from sheet.jpg + crops.jpg. Pass 2 revisits the difficult
    ones with context.jpg. If the two passes disagree the final label is UNCERTAIN - it
    is NOT resolved by looking at what the classifier said, which would manufacture
    agreement with the system under test.
"""
from __future__ import annotations

import argparse
import collections
import json
import os

from player_tracking.continuity_groundtruth import (
    DIFFERENT_PLAYER, PRIMARY_LABELS, REASON_DIFFERENT, REASON_SAME, REASON_UNCERTAIN,
    SAME_PLAYER, UNCERTAIN, resolve_passes)
from player_tracking.schemas import to_jsonable

HERE = os.path.dirname(os.path.abspath(__file__))


def _paths(out_dir):
    lab = os.path.join(out_dir, "labels")
    os.makedirs(lab, exist_ok=True)
    return lab


def load_frozen(out_dir):
    p = os.path.join(out_dir, "labels", "episodes_frozen.json")
    return json.load(open(p, encoding="utf-8"))["episodes"]


def load_pass(out_dir, n):
    p = os.path.join(out_dir, "labels", f"pass{n}.json")
    if not os.path.exists(p):
        return {}
    return {r["episode_id"]: r
            for r in json.load(open(p, encoding="utf-8"))["labels"]}


def cmd_template(a):
    eps = load_frozen(a.out_dir)
    lab = _paths(a.out_dir)
    rows = []
    for e in eps:
        rows.append({
            "episode_id": e["episode_id"],
            "video_id": e["video_id"], "segment_id": e["segment_id"],
            "old_track_id": e["old_track_id"], "new_track_id": e["new_track_id"],
            "old_track_end_frame": e["old_track_end"],
            "new_track_start_frame": e["new_track_start"],
            "gap_frames": e["gap_frames"],
            "packet": f"review_packets/{e['episode_id']}/",
            "label": None,
            "reason": [],
            "note": "",
        })
    out = os.path.join(lab, f"pass{a.pass_no}_template.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump({
            "pass": a.pass_no,
            "question": "Are the old track and the new track the same physical player?",
            "allowed_labels": list(PRIMARY_LABELS),
            "reason_same_player": list(REASON_SAME),
            "reason_different_player": list(REASON_DIFFERENT),
            "uncertainty_reason": list(REASON_UNCERTAIN),
            "instructions": [
                "Look at review_packets/<episode_id>/sheet.jpg and crops.jpg.",
                "Amber box = OLD track. Cyan box = NEW track. Grey = other people.",
                "Dashed white = where the tracker predicted the OLD track would be.",
                "Answer ONLY: is the amber person and the cyan person the same human?",
                "If the evidence does not settle it, answer UNCERTAIN. Do not guess.",
                "Fill in 'label' for every row, then save as pass%d.json" % a.pass_no,
            ],
            "labels": rows}, f, indent=1)
    print(f"wrote {out} ({len(rows)} episodes)")
    print(f"fill in 'label' for each row and save as labels/pass{a.pass_no}.json")


def cmd_review(a):
    """Interactive terminal review. Prints the packet path; reads one keystroke word."""
    eps = {e["episode_id"]: e for e in load_frozen(a.out_dir)}
    have = load_pass(a.out_dir, a.pass_no)
    order = [e for e in eps if e not in have or a.redo]
    if a.only:
        order = [e for e in order if e in set(a.only.split(","))]
    print(f"{len(order)} episodes to review in pass {a.pass_no}\n"
          "answer: s = SAME_PLAYER, d = DIFFERENT_PLAYER, u = UNCERTAIN, q = quit\n")
    rows = list(have.values())
    for eid in order:
        e = eps[eid]
        d = os.path.join(a.out_dir, "review_packets", eid)
        print(f"\n--- {eid}  {e['video_id']}/{e['segment_id']}  "
              f"T{e['old_track_id']} -> T{e['new_track_id']}  gap {e['gap_frames']}")
        print(f"    open: {os.path.join(d, 'sheet.jpg')}")
        print(f"          {os.path.join(d, 'crops.jpg')}")
        ans = input("    same physical player? [s/d/u/q] ").strip().lower()
        if ans == "q":
            break
        label = {"s": SAME_PLAYER, "d": DIFFERENT_PLAYER,
                 "u": UNCERTAIN}.get(ans)
        if label is None:
            print("    skipped")
            continue
        note = input("    note (optional): ").strip()
        rows = [r for r in rows if r["episode_id"] != eid]
        rows.append({"episode_id": eid, "video_id": e["video_id"],
                     "segment_id": e["segment_id"],
                     "old_track_id": e["old_track_id"],
                     "new_track_id": e["new_track_id"],
                     "gap_frames": e["gap_frames"],
                     "label": label, "reason": [], "note": note})
        _write_pass(a.out_dir, a.pass_no, rows)
    print(f"\nsaved {len(rows)} labels to labels/pass{a.pass_no}.json")


def _write_pass(out_dir, n, rows):
    rows = sorted(rows, key=lambda r: r["episode_id"])
    with open(os.path.join(out_dir, "labels", f"pass{n}.json"), "w",
              encoding="utf-8") as f:
        json.dump({"pass": n, "labels": rows}, f, indent=1)


def cmd_status(a):
    eps = load_frozen(a.out_dir)
    for n in (1, 2):
        p = load_pass(a.out_dir, n)
        c = collections.Counter(r["label"] for r in p.values())
        print(f"pass {n}: {len(p)}/{len(eps)} labelled   "
              + "  ".join(f"{k}={v}" for k, v in c.most_common()))


def cmd_freeze(a):
    """
    STEP 6/7 - reconcile the two passes and write the frozen ground truth.

    Pass 2 is only required for episodes flagged difficult; where it is absent the pass-1
    label stands and `review_status` records that only one pass was run, so the report
    can state exactly how much of the set is double-reviewed rather than implying all of
    it is.
    """
    eps = {e["episode_id"]: e for e in load_frozen(a.out_dir)}
    p1, p2 = load_pass(a.out_dir, 1), load_pass(a.out_dir, 2)
    out = []
    for eid, e in eps.items():
        r1 = p1.get(eid)
        if r1 is None or r1.get("label") is None:
            continue
        r2 = p2.get(eid)
        l1 = r1["label"]
        if r2 is not None and r2.get("label"):
            final, status, agreed = resolve_passes(l1, r2["label"])
            l2 = r2["label"]
            passes = 2
        else:
            final, status, agreed, l2, passes = l1, "CONFIRMED", None, None, 1
        evidence = list(dict.fromkeys(
            (r1.get("reason") or []) + ((r2.get("reason") or []) if r2 else [])))
        out.append({
            "episode_id": eid,
            "video_id": e["video_id"],
            "segment_id": e["segment_id"],
            "shot_id": e["shot_id"],
            "old_track_id": e["old_track_id"],
            "new_track_id": e["new_track_id"],
            "old_track_end_frame": e["old_track_end"],
            "new_track_start_frame": e["new_track_start"],
            "gap_frames": e["gap_frames"],
            "primary_label": final,
            "secondary_evidence": evidence,
            "review_pass_1": l1,
            "review_pass_2": l2,
            "passes_run": passes,
            "passes_agreed": agreed,
            "final_label": final,
            "review_status": status,
            "note": " | ".join(x for x in [r1.get("note", ""),
                                           (r2 or {}).get("note", "")] if x),
        })
    c = collections.Counter(r["final_label"] for r in out)
    dis = sum(1 for r in out if r["passes_agreed"] is False)
    doc = {
        "question": "Are the old track and the new track the same physical player?",
        "n_episodes": len(out),
        "counts": {k: int(v) for k, v in c.most_common()},
        "n_double_reviewed": sum(1 for r in out if r["passes_run"] == 2),
        "n_pass_disagreements": dis,
        "frozen": True,
        "note": "labels contain NO model output. Classifier predictions are joined on "
                "in evaluate_continuity_ground_truth.py, after this file is written.",
        "episodes": out,
    }
    p = os.path.join(a.out_dir, "labels", "ground_truth_identity_continuity.json")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(to_jsonable(doc), f, indent=1)
    print(f"froze {len(out)} labels -> {p}")
    print("   " + "  ".join(f"{k}={v}" for k, v in c.most_common()))
    print(f"   double reviewed {doc['n_double_reviewed']}, "
          f"pass disagreements {dis}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["template", "review", "status", "freeze"])
    ap.add_argument("--pass", dest="pass_no", type=int, default=1)
    ap.add_argument("--only", default=None)
    ap.add_argument("--redo", action="store_true")
    ap.add_argument("--out-dir",
                    default=os.path.join(HERE, "outputs", "identity_ground_truth"))
    a = ap.parse_args()
    {"template": cmd_template, "review": cmd_review,
     "status": cmd_status, "freeze": cmd_freeze}[a.cmd](a)


if __name__ == "__main__":
    main()
