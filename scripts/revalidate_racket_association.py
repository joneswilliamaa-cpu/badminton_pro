"""
BRIEF ITEM 1 - validate PLAYER-RACKET ASSOCIATION more broadly, on data it has never seen.

    python scripts/revalidate_racket_association.py --mine     # sample + render sheets
    python scripts/revalidate_racket_association.py --evaluate # score the LOCKED config

Writes
    outputs/racket_association/revalidation/{episodes.json, sheets/*.jpg, revalidation.json}

WHAT THIS IS, AND WHAT IT IS NOT
    It is a SECOND held-out test for the already-locked racket policy, drawn from footage
    the original 31-episode corpus never covered: the original capture was 10 s per source
    (300 frames), and every episode here comes from frame index >= 300 of the 30 s capture,
    so no frame and no rally instant is shared with the original labelled set.

    It is NOT a re-calibration. The configuration is read from
    PLAYER_RACKET_ASSOCIATION_MODEL.json and nothing is tuned - if the numbers are worse
    here than on the original frozen test, that is the finding and it stands.

    STRUCTURAL CHECKS ARE RUN OVER THE WHOLE 6,491-FRAME CAPTURE, not just the labelled
    sample. Those need no labels and cover the properties a label set of this size cannot:
    whether a racket is ever handed to two players at once, and how often a stable track's
    associated racket flips between consecutive frames while the racket set is unchanged.
"""
from __future__ import annotations

import argparse
import collections
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import cv2                                                            # noqa: E402
import numpy as np                                                    # noqa: E402

from scripts.audit_racket_interfaces import SOURCES                   # noqa: E402
from scripts.mine_racket_association import (AXES, Cap, MINING_RULE,  # noqa: E402
                                             assert_blind, banner, draw,
                                             sample_balanced, strata)
from src.components.racket_association import (ASSOCIATED,            # noqa: E402
                                               RacketAssociator, containment,
                                               gap_to_box, valid_box)

CAP_DIR = os.path.join(HERE, "outputs", "shuttle_association", "capture")
OUT = os.path.join(HERE, "outputs", "racket_association", "revalidation")

# The original racket corpus was mined from the first 300 frames of each source. Anything
# at or beyond this index is footage that corpus never contained.
FIRST_NEW_FRAME = 300
PER_CLIP = 6
RACKET_C = (60, 220, 255)
CAND_C = [(80, 220, 120), (255, 170, 80), (200, 120, 255), (120, 200, 255),
          (180, 180, 100), (255, 120, 160)]
OTHER_C = (120, 120, 120)

# ------------------------------------------------------------------- the labels
# Recorded here after review of the rendered sheets, under the SAME question and the SAME
# blind protocol as the original corpus: "for this racket detection, which tracked player,
# if any, is the correct associated player?"
LABELS = [
    # (episode_id, letter-or-label, note)
    # ---- night_portrait. Reviewed on the FIRST rendering of these sheets, before the
    # zoom was widened; the six episodes are the same frames either way.
    ("rv_001", "A", "racket at this player's hand"),
    ("rv_002", "NO_VALID_PLAYER", "racket isolated against the wall, no candidate adjacent"),
    ("rv_003", "UNCERTAIN", "racket between two walking people, night footage, cannot attribute"),
    ("rv_004", "UNCERTAIN", "racket between two walking people, cannot attribute"),
    ("rv_005", "UNCERTAIN", "racket between two walking people, cannot attribute"),
    ("rv_006", "B", "racket box overlaps this player at hand height"),
    # ---- video1_kff
    ("rv_007", "A", "racket at the end of this player's reaching arm"),
    ("rv_008", "C", "racket box sits inside this player's box at the hand"),
    ("rv_009", "B", "racket handle visible in this player's hand"),
    ("rv_010", "NO_VALID_PLAYER", "racket is part of the animated LED SCREEN graphic behind the court"),
    ("rv_011", "UNCERTAIN", "two candidate boxes overlap the same net player, cannot separate"),
    ("rv_012", "C", "racket at the lunging player's hand"),
    # ---- video21_amateur - NOT BADMINTON. Every 'racket' here is a false positive on a
    # football pitch; the correct answer is always to refuse.
    ("rv_013", "NO_VALID_PLAYER", "football pitch; detection is on a player's torso"),
    ("rv_014", "NO_VALID_PLAYER", "football pitch; detection on a player's midriff"),
    ("rv_015", "NO_VALID_PLAYER", "football pitch; detection in empty dirt"),
    ("rv_016", "NO_VALID_PLAYER", "football pitch; detection beside a running player"),
    ("rv_017", "NO_VALID_PLAYER", "football pitch; detection on a player's leg"),
    ("rv_018", "NO_VALID_PLAYER", "football pitch; detection on the FOOTBALL itself"),
    # ---- video2_edwin
    ("rv_019", "UNCERTAIN", "racket clearly held, but no candidate box is visible in frame"),
    ("rv_020", "C", "racket at full extension above this jumping player"),
    ("rv_021", "UNCERTAIN", "racket is at the OTHER yellow player's hand; his box is not in view"),
    ("rv_022", "UNCERTAIN", "racket isolated mid-court, candidate boxes not separable here"),
    ("rv_023", "D", "racket inside this player's box at the hand"),
    ("rv_024", "D", "racket at the bottom of this player's box, at the hand"),
    # ---- video3_usopen
    ("rv_025", "A", "racket at the walking player's hand"),
    ("rv_026", "NO_VALID_PLAYER", "racket lying in an open KIT BAG on the bench"),
    ("rv_027", "UNCERTAIN", "small object at a player's raised hand; may not be a racket"),
    ("rv_028", "NO_VALID_PLAYER", "racket in the kit bag"),
    ("rv_029", "NO_VALID_PLAYER", "racket in the kit bag"),
    ("rv_030", "NO_VALID_PLAYER", "racket in the kit bag"),
    # ---- video4_allindia
    ("rv_031", "D", "racket inside this player's box at the hand"),
    ("rv_032", "B", "racket above this player mid-swing"),
    ("rv_033", "B", "racket just above this player's box, mid-swing"),
    ("rv_034", "A", "racket inside this player's box at the right hand"),
    ("rv_035", "A", "racket inside this player's box"),
    ("rv_036", "B", "racket inside this player's box"),
    # ---- video5_lindan
    ("rv_037", "B", "racket at this player's hand"),
    ("rv_038", "B", "racket at the end of this player's extended arm"),
    ("rv_039", "UNCERTAIN", "racket mid-court, no candidate box around the lunging player"),
    ("rv_040", "D", "racket at the end of this player's extended arm"),
    ("rv_041", "A", "racket at the end of this player's extended arm"),
    ("rv_042", "UNCERTAIN", "two candidate boxes overlap the same player at the racket"),
]


def load_capture(clip):
    p = os.path.join(CAP_DIR, f"{clip}.jsonl")
    if not os.path.exists(p):
        return None
    with open(p, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def mine(clip, recs):
    """The ORIGINAL mining rule, unchanged, restricted to unseen frames."""
    gate = float(MINING_RULE["max_gap_player_heights"])
    out = []
    for r in recs:
        if int(r["frame_index"]) < FIRST_NEW_FRAME:
            continue
        rackets = r.get("rackets") or []
        players = r.get("players") or []
        for j, det in enumerate(rackets):
            if not valid_box(det.get("bbox")):
                continue
            rb = det["bbox"]
            rc = ((rb[0] + rb[2]) / 2.0, (rb[1] + rb[3]) / 2.0)
            cands = []
            for p in players:
                pb = p.get("bbox")
                if not valid_box(pb):
                    continue
                h = pb[3] - pb[1]
                if h <= 0:
                    continue
                gap_h = gap_to_box(rc, pb) / h
                if not math.isfinite(gap_h) or gap_h > gate:
                    continue
                pose = p.get("pose") if isinstance(p.get("pose"), dict) else None
                cands.append({
                    "local_track_id": int(p["local_track_id"]),
                    "provenance": p.get("provenance"), "confirmed": p.get("confirmed"),
                    "is_player": p.get("is_player"), "bbox": pb,
                    "gap_player_heights": round(gap_h, 4),
                    "containment_in_player": round(containment(rb, pb), 4),
                    "player_height_px": round(h, 2),
                    "pose_status": (pose or {}).get("status"),
                    "has_keypoints": bool((pose or {}).get("keypoints")),
                    "keypoints": (pose or {}).get("keypoints")})
            if not cands:
                continue
            out.append({
                "clip": clip, "frame_index": int(r["frame_index"]),
                "racket_detection_id": j, "racket_bbox": rb,
                "racket_confidence": det.get("confidence"),
                "n_rackets_in_frame": len(rackets), "n_players_in_frame": len(players),
                "court_valid": bool(r["court"]["valid"]),
                "is_shot_boundary": bool(r["shot"]["is_boundary"]),
                "shot_id": int(r["shot"]["shot_id"]), "candidates": cands,
                "other_player_boxes": [p["bbox"] for p in players
                                       if not any(c["local_track_id"]
                                                  == p["local_track_id"]
                                                  for c in cands)]})
    return out


# ------------------------------------------------- structural checks, no labels needed
def structural(recs) -> dict:
    """
    Properties the whole capture can answer without a single label.

    ONE-TO-ONE VIOLATIONS is the one that matters: the policy claims a racket is never
    handed to two players at once, and 6,491 frames is a far better test of that claim
    than 31 labelled episodes.
    """
    s = collections.Counter()
    flips = 0
    stable = 0
    last = {}
    for r in recs:
        rackets = r.get("rackets") or []
        assigned = collections.Counter()
        per_player = collections.Counter()
        for p in r.get("players") or []:
            ra = p.get("racket_association")
            if not isinstance(ra, dict):
                continue
            s[f"status:{ra['status']}"] += 1
            if ra["status"] != ASSOCIATED:
                continue
            rid = ra.get("racket_detection_id")
            assigned[rid] += 1
            per_player[p["local_track_id"]] += 1
            tid = p["local_track_id"]
            prev = last.get(tid)
            if prev is not None and prev[0] == int(r["frame_index"]) - 1:
                stable += 1
                if prev[1] != rid and prev[2] == len(rackets):
                    flips += 1
            last[tid] = (int(r["frame_index"]), rid, len(rackets))
        s["one_racket_to_two_players"] += sum(1 for v in assigned.values() if v > 1)
        s["one_player_two_rackets"] += sum(1 for v in per_player.values() if v > 1)
        s["frames"] += 1
    return {
        **{k: int(v) for k, v in sorted(s.items())},
        "consecutive_frame_pairs_with_a_live_association": stable,
        "racket_id_flips_with_an_unchanged_racket_count": flips,
        "flip_rate": (None if not stable else round(flips / stable, 5)),
        "what_a_flip_means": "the same track's associated racket index changed between "
                             "consecutive frames while the number of racket detections "
                             "did not. Detections are confidence-sorted, so a genuine "
                             "re-ordering of two similar rackets also produces this - it "
                             "is an INSTABILITY UPPER BOUND, not an error count.",
    }


# ----------------------------------------------------------------------- rendering
def panel(ep, img, width=1400):
    """
    ONE wide zoom per episode, not a half-width zoom beside a shrunken full frame.

    The first rendering split the row between a whole-frame view and a 700 px zoom, and at
    broadcast scale the candidate LETTERS in the zoom were unreadable - which would have
    forced UNCERTAIN on episodes whose answer is perfectly visible. The whole frame adds
    nothing here: the question is "whose hand is this racket in", and that is a local
    question. Non-candidate people are still drawn in grey so "tracked but not offered"
    stays visible.
    """
    z = img.copy()
    for c in ep["candidates"]:
        col = CAND_C[c["index"] % len(CAND_C)]
        draw(z, c["bbox"], col, 3)
        x1, y1, _x2, _y2 = [int(round(v)) for v in c["bbox"]]
        cv2.putText(z, c["letter"], (x1 + 4, max(34, y1 + 34)),
                    cv2.FONT_HERSHEY_SIMPLEX, 1.4, col, 4, cv2.LINE_AA)
    for b in ep.get("other_player_boxes", []):
        draw(z, b, OTHER_C, 1)
    draw(z, ep["racket_bbox"], RACKET_C, 3, "RACKET")

    x1, y1, x2, y2 = ep["racket_bbox"]
    cx, cy = (x1 + x2) / 2.0, (y1 + y2) / 2.0
    half = max(260, 0.7 * max(c["player_height_px"] for c in ep["candidates"]))
    X1, X2 = int(max(0, cx - half)), int(min(z.shape[1], cx + half))
    Y1, Y2 = int(max(0, cy - half)), int(min(z.shape[0], cy + half))
    crop = z[Y1:Y2, X1:X2]
    if not crop.size:
        crop = z
    zoom = cv2.resize(crop, (width,
                             max(8, int(crop.shape[0] * width / max(crop.shape[1], 1)))))
    head = banner([f"{ep['episode_id']}  {ep['clip']}  frame {ep['frame_index']}  "
                   f"letters: {', '.join(c['letter'] for c in ep['candidates'])}"], width)
    return np.vstack([head, zoom])


def do_mine(per_clip, per_sheet):
    os.makedirs(os.path.join(OUT, "sheets"), exist_ok=True)
    chosen = []
    per = {}
    for name, _p, _s, _d in SOURCES:
        recs = load_capture(name)
        if recs is None:
            continue
        eps = mine(name, recs)
        for e in eps:
            e["strata"] = strata(e)
        got, meta = sample_balanced(eps, per_clip, seed=20260826)
        per[name] = {"population_unseen": len(eps), "sampled": len(got)}
        chosen.extend(got)
        print(f"  {name:18s} unseen episodes {len(eps):5d}  sampled {len(got)}")
    chosen.sort(key=lambda e: (e["clip"], e["frame_index"], e["racket_detection_id"]))
    for n, e in enumerate(chosen, 1):
        e["episode_id"] = f"rv_{n:03d}"
        for k, c in enumerate(e["candidates"]):
            c["index"], c["letter"] = k, chr(ord("A") + k)
        assert_blind({"episode_id": e["episode_id"], "clip": e["clip"],
                      "frame_index": e["frame_index"],
                      "question": MINING_RULE["question"],
                      "candidate_letters": [c["letter"] for c in e["candidates"]]})
    with open(os.path.join(OUT, "episodes.json"), "w", encoding="utf-8") as f:
        json.dump({"n": len(chosen), "first_new_frame": FIRST_NEW_FRAME,
                   "per_clip": per, "episodes": chosen}, f, indent=1)

    caps, sheet, sheet_n = {}, [], 0
    for e in chosen:
        if e["clip"] not in caps:
            src = next(s for s in SOURCES if s[0] == e["clip"])
            caps[e["clip"]] = Cap(src[1], src[2])
        img = caps[e["clip"]].read_frame(e["frame_index"])
        if img is None:
            continue
        sheet.append(panel(e, img))
        if len(sheet) >= per_sheet:
            sheet_n += 1
            w = max(p.shape[1] for p in sheet)
            cv2.imwrite(os.path.join(OUT, "sheets", f"sheet_{sheet_n:03d}.jpg"),
                        np.vstack([np.pad(p, ((0, 0), (0, w - p.shape[1]), (0, 0)))
                                   for p in sheet]), [cv2.IMWRITE_JPEG_QUALITY, 86])
            sheet = []
    if sheet:
        sheet_n += 1
        w = max(p.shape[1] for p in sheet)
        cv2.imwrite(os.path.join(OUT, "sheets", f"sheet_{sheet_n:03d}.jpg"),
                    np.vstack([np.pad(p, ((0, 0), (0, w - p.shape[1]), (0, 0)))
                               for p in sheet]), [cv2.IMWRITE_JPEG_QUALITY, 86])
    for c in caps.values():
        c.release()
    print(f"  {len(chosen)} episodes, {sheet_n} sheets -> {OUT}")


def do_evaluate():
    with open(os.path.join(HERE, "PLAYER_RACKET_ASSOCIATION_MODEL.json"),
              encoding="utf-8") as f:
        model = json.load(f)
    cfg = model["locked_config"]
    with open(os.path.join(OUT, "episodes.json"), encoding="utf-8") as f:
        eps = {e["episode_id"]: e for e in json.load(f)["episodes"]}

    rows, counts = [], collections.Counter()
    for eid, label, note in LABELS:
        ep = eps[eid]
        truth = None
        if label not in ("NO_VALID_PLAYER", "AMBIGUOUS", "UNCERTAIN"):
            truth = next(int(c["local_track_id"]) for c in ep["candidates"]
                         if c["letter"] == label)
        a = RacketAssociator(cfg)
        players = [{"local_track_id": c["local_track_id"], "bbox": c["bbox"],
                    "provenance": c["provenance"], "confirmed": c["confirmed"],
                    "pose": ({"status": c["pose_status"],
                              "keypoints": c.get("keypoints")}
                             if c["pose_status"] else None)}
                   for c in ep["candidates"]]
        recs = a.associate(players, [{"bbox": ep["racket_bbox"],
                                      "confidence": ep["racket_confidence"]}],
                           ep["frame_index"], shot_id=ep["shot_id"])
        named = None
        for p, r in zip(players, recs):
            if r["status"] == ASSOCIATED:
                named = int(p["local_track_id"])
        if label in ("AMBIGUOUS", "UNCERTAIN"):
            kind = "gt_excluded"
        elif truth is not None and named == truth:
            kind = "correct"
        elif named is not None:
            kind = "false_association"
        elif truth is not None:
            kind = "miss"
        else:
            kind = "correct_rejection"
        counts[kind] += 1
        rows.append({"episode_id": eid, "clip": ep["clip"],
                     "frame_index": ep["frame_index"], "label": label,
                     "truth": truth, "named": named, "kind": kind, "note": note})

    # ---- structural checks over the WHOLE capture
    struct = {}
    for name, _p, _s, _d in SOURCES:
        recs = load_capture(name)
        if recs is None:
            continue
        struct[name] = structural(recs)
    pooled = collections.Counter()
    for v in struct.values():
        for k, x in v.items():
            if isinstance(x, int):
                pooled[k] += x

    n = counts["correct"] + counts["false_association"] + counts["miss"] \
        + counts["correct_rejection"]
    doc = {
        "what_this_is": "a SECOND held-out test of the ALREADY-LOCKED racket policy on "
                        "footage the original 31-episode corpus never contained "
                        f"(frame_index >= {FIRST_NEW_FRAME} of the 30 s capture). "
                        "Nothing was re-tuned.",
        "locked_config_source": "PLAYER_RACKET_ASSOCIATION_MODEL.json",
        "locked_config": cfg,
        "n_labelled": n,
        "counts": dict(counts),
        "false_association_rate": (None if not n else
                                   round(counts["false_association"] / n, 4)),
        "detail": rows,
        "structural_checks_over_the_whole_capture": {
            "per_clip": struct,
            "pooled": {k: int(v) for k, v in sorted(pooled.items())},
            "one_to_one_holds": pooled["one_racket_to_two_players"] == 0
            and pooled["one_player_two_rackets"] == 0,
        },
        "limitation": "this ADDS held-out evidence; it does not replace a large labelled "
                      "racket corpus. The combined labelled n is still small and the "
                      "component stays CONDITIONALLY_READY.",
    }
    with open(os.path.join(OUT, "revalidation.json"), "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1)
    print(f"  labelled n={n}  {dict(counts)}")
    print(f"  structural pooled: {doc['structural_checks_over_the_whole_capture']['pooled']}")
    print(f"  one-to-one holds : "
          f"{doc['structural_checks_over_the_whole_capture']['one_to_one_holds']}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mine", action="store_true")
    ap.add_argument("--evaluate", action="store_true")
    ap.add_argument("--per-clip", type=int, default=PER_CLIP)
    ap.add_argument("--per-sheet", type=int, default=6)
    a = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)
    if a.mine:
        do_mine(a.per_clip, a.per_sheet)
    if a.evaluate:
        do_evaluate()


if __name__ == "__main__":
    main()
