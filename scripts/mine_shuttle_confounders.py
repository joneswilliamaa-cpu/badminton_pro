"""
STEP 1 / 2 - mine shuttle-validity episodes with full evidence, audit them, declare the
split, and render BLIND review sheets.

    python scripts/mine_shuttle_confounders.py --per-clip 20

Writes
    outputs/shuttle_validity/candidates/all_episodes.json
    outputs/shuttle_validity/candidates/leakage_audit.json
    outputs/shuttle_validity/labels/split.json
    outputs/shuttle_validity/labels/episodes_frozen.json
    outputs/shuttle_validity/review_sheets/sheet_XXX.jpg
    outputs/shuttle_validity/review_packets/<episode_id>/packet.json

ONE EPISODE = ONE SHUTTLE DETECTION on one frame. The question is about that detection.

WHY THE SAMPLE IS STRATIFIED BY RACKET OVERLAP
    The confounder class lives almost entirely inside one narrow stratum: measured over
    6,491 frames, only 169 of 2,384 shuttle detections (7.1%) have their centre inside a
    racket box. A uniform sample of 120 episodes would contain roughly 8 of them, which
    cannot support any claim. Quotas per overlap band are therefore DECLARED IN ADVANCE and
    the true population share of each band is recorded, so within-stratum rates are
    measured directly and population rates are recovered by re-weighting.

    What is never done is selecting by a model score or by a label. The bands are computed
    from published detector geometry alone, and the reviewer never sees which band an
    episode came from.
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import cv2                                                            # noqa: E402
import numpy as np                                                    # noqa: E402

from scripts.audit_racket_interfaces import SOURCES                   # noqa: E402
from scripts.mine_racket_association import Cap, banner, draw         # noqa: E402
from src.components.shuttle_validity import (extract_evidence,        # noqa: E402
                                             valid_box)

CAP_DIR = os.path.join(HERE, "outputs", "shuttle_association", "capture")
BASE = os.path.join(HERE, "outputs", "shuttle_validity")

MINING_RULE = {
    "question": "Is the marked object an independent SHUTTLE, or is the shuttle detector "
                "firing on a RACKET HEAD or another object?",
    "one_episode_is": "one shuttle detection on one frame",
    "history_frames": 4,
    "why_history": "relative motion needs the preceding frames' shuttle and racket boxes. "
                   "4 frames is the window the gate itself keeps.",
    "minimum_frame_separation_within_a_clip": 10,
    "why_frame_separation": "consecutive frames of one rally are near-duplicates; two "
                            "episodes 3 frames apart are one observation counted twice.",
}

LABELS = ("REAL_SHUTTLE", "RACKET_CONFOUNDER", "OTHER_CONFOUNDER", "UNCERTAIN")
LABEL_DEFINITIONS = {
    "REAL_SHUTTLE": "the marked object IS a shuttlecock - a white/pale conical object with "
                    "a visible skirt, or a small pale blur consistent with one in flight.",
    "RACKET_CONFOUNDER": "the marked object is part of a RACKET - the head, the frame, the "
                         "strings, or the grip. Includes the case where a racket is being "
                         "swung and the detector has boxed part of it.",
    "OTHER_CONFOUNDER": "the marked object is neither a shuttle nor a racket - a shoe, a "
                        "logo, a light, a hand, a face, a line marking, a screen graphic, "
                        "a spectator's clothing.",
    "UNCERTAIN": "the reviewer cannot tell what the object is at this resolution. NEVER "
                 "folded into any other class.",
}

# ---- DECLARED BAND QUOTAS, by how much of the shuttle box lies inside a racket box.
# Fixed before any label existed. Measured population: containment p50 0.0, p95 1.0 -
# the distribution is bimodal, which is why the bands are edge-heavy.
BANDS = (("inside_0.95+", 0.95, 1.01, 0.40),
         ("partial_0.25-0.95", 0.25, 0.95, 0.20),
         ("touching_0.01-0.25", 0.01, 0.25, 0.15),
         ("near_no_overlap", -1.0, 0.01, 0.15),
         ("no_racket_in_frame", -2.0, -1.0, 0.10))

AXES = ("racket_count", "conf", "temporal", "motion", "scale")

SPLIT = {
    "declared_before_any_label_exists": True,
    "unit": "SOURCE VIDEO",
    "why_by_video": "adjacent frames of one rally are near-duplicates. Splitting by source "
                    "also separates camera, venue, lighting, kit and broadcast style.",
    "splits": {
        "development": ["video2_edwin"],
        "validation": ["video4_allindia", "video1_kff"],
        "frozen_test": ["video5_lindan", "video3_usopen"],
        "held_out_small": ["video21_amateur", "night_portrait"],
    },
    "rationale": {
        "development": "carries the largest confounder population by far (73 of the 135 "
                       "wholly-inside detections). Feature design needs the regime where "
                       "the phenomenon is actually present.",
        "validation": "two different venues and broadcast styles; 21 and 8 wholly-inside "
                      "detections. Thresholds are selected here and nowhere else.",
        "frozen_test": "32 and 1 wholly-inside detections across two clips least like "
                       "development. Locked until the policy is final.",
        "held_out_small": "video21_amateur is NOT badminton (a football screen recording) "
                          "and has a racket in only 8 of its 133 shuttle frames; "
                          "night_portrait has 14 shuttle detections in total. Both are far "
                          "too small to split on and are used only as controls.",
    },
}

BANNED_IN_PACKET = (
    "score", "threshold", "margin", "confidence", "iou", "containment", "overlap",
    "inside", "distance", "motion", "attached", "evidence", "status", "reason",
    "band", "stratum", "decision", "bbox", "racket_count", "conflict", "validity",
    "policy", "predicted_class", "class_probab", "gate_says",
)
# NOTE ON WHAT IS NOT BANNED, AND WHY THE LIST IS THIS SPECIFIC.
# A bare ban on "class" rejects the packet's own UNCERTAIN definition ("...never folded
# into any other class"); a bare ban on "racket" or "shuttle" rejects the question itself
# and two of the four labels. The ban is on the MODEL-OUTPUT senses - `predicted_class`,
# `racket_count`, `bbox`, `iou` - not on the vocabulary the reviewer needs. This guard has
# now caught the same mistake four times in this project, which is the argument for keeping
# it a deep substring scan rather than weakening it to top-level key matching.


def assert_blind(packet: dict) -> dict:
    """
    The packet must carry no model quantity, no geometry the policy thresholds on, and no
    hint of the stratum, at ANY depth.

    NOTE ON WHAT IS *NOT* BANNED. `racket` and `shuttle` are the packet's own vocabulary -
    the question names both objects and two of the four labels contain them - so the ban is
    on the MODEL-OUTPUT senses (`racket_count`, `bbox`, `iou`, `overlap`, ...). Banning the
    bare words would reject the packet's own question, which is the mistake this guard has
    caught three times in this project.
    """
    blob = json.dumps(packet).lower()
    for b in BANNED_IN_PACKET:
        if b in blob:
            raise AssertionError(
                f"shuttle-validity packet leaks '{b}': the reviewer must not see model "
                f"quantities, the geometry the policy thresholds on, or the stratum: "
                f"{packet}")
    return packet


def band_of(ev, racket_count) -> str:
    if racket_count == 0:
        return "no_racket_in_frame"
    c = ev.shuttle_inside_racket or 0.0
    for name, lo, hi, _q in BANDS:
        if lo <= c < hi:
            return name
    return BANDS[0][0]


def strata(ep) -> dict:
    e = ep["evidence"]
    conf = e.get("shuttle_confidence") or 0.0
    rel = e.get("relative_motion_normalised")
    area = e.get("shuttle_area_px") or 0.0
    return {
        "racket_count": ("0" if e["racket_count"] == 0
                         else "1" if e["racket_count"] == 1 else "2+"),
        "conf": "low" if conf < 0.60 else "mid" if conf < 0.645 else "high",
        "temporal": "yes" if e["temporal_history_available"] else "no",
        "motion": ("none" if rel is None else
                   "still" if rel < 0.15 else "moving"),
        "scale": "small" if area < 130 else "medium" if area < 300 else "large",
    }


def mine_clip(clip, recs):
    """Every shuttle detection, with the evidence the gate would see."""
    hist = collections.deque(maxlen=MINING_RULE["history_frames"])
    out = []
    prev_shot = None
    for r in recs:
        shot = int(r["shot"]["shot_id"])
        if r["shot"]["is_boundary"] or (prev_shot is not None and shot != prev_shot):
            hist.clear()
        prev_shot = shot
        rackets = r.get("rackets") or []
        boxes = [d["bbox"] for d in rackets if valid_box(d.get("bbox"))]
        s = r.get("shuttle")
        if s is not None and valid_box(s.get("bbox")):
            ev = extract_evidence(s, rackets, list(hist))
            if ev is not None:
                d = ev.to_dict()
                out.append({
                    "clip": clip, "frame_index": int(r["frame_index"]),
                    "timestamp_seconds": r["timestamp_seconds"],
                    "shuttle_bbox": s["bbox"], "shuttle_confidence": s["confidence"],
                    "racket_bboxes": boxes,
                    "nearest_racket_bbox": (boxes[ev.nearest_racket_index]
                                            if ev.nearest_racket_index is not None
                                            else None),
                    "player_bboxes": [p["bbox"] for p in (r.get("players") or [])],
                    "court_valid": bool(r["court"]["valid"]),
                    "shot_id": shot,
                    "is_shot_boundary": bool(r["shot"]["is_boundary"]),
                    "band": band_of(ev, len(boxes)),
                    "evidence": d,
                    "history_frames": [{"frame_index": h["frame_index"],
                                        "shuttle_bbox": h["shuttle_bbox"],
                                        "racket_bboxes": h["racket_bboxes"]}
                                       for h in list(hist)],
                })
        hist.append({"frame_index": int(r["frame_index"]),
                     "shuttle_bbox": (list(s["bbox"]) if s is not None
                                      and valid_box(s.get("bbox")) else None),
                     "racket_bboxes": [list(b) for b in boxes]})
    return out


def sample_clip(eps, quota, seed=20260826, min_sep=10):
    """Declared band quotas, rarity-first round-robin within each band, fixed seed,
    minimum frame separation, and declared redistribution of unfilled quota."""
    rng = np.random.RandomState(seed)
    by_band = collections.defaultdict(list)
    for e in eps:
        by_band[e["band"]].append(e)
    chosen, taken, seen, per = [], [], set(), {}

    def draw(pool, want):
        if not pool or want <= 0:
            return []
        pool = [pool[i] for i in rng.permutation(len(pool))]
        cells = collections.defaultdict(list)
        for e in pool:
            for ax in AXES:
                cells[(ax, e["strata"][ax])].append(e)
        keys = sorted(cells, key=lambda k: len(cells[k]))
        got = []
        while len(got) < want:
            progressed = False
            for k in keys:
                if len(got) >= want:
                    break
                for e in cells[k]:
                    f = e["frame_index"]
                    if f in seen or any(abs(f - t) < min_sep for t in taken):
                        continue
                    seen.add(f)
                    taken.append(f)
                    got.append(e)
                    progressed = True
                    break
            if not progressed:
                break
        return got

    for name, _lo, _hi, share in BANDS:
        want = int(round(quota * share))
        got = draw(by_band.get(name, []), want)
        per[name] = {"population": len(by_band.get(name, [])), "quota": want,
                     "sampled": len(got), "from_redistribution": 0}
        chosen.extend(got)
    short = quota - len(chosen)
    for name, _lo, _hi, _s in BANDS:
        if short <= 0:
            break
        got = draw(by_band.get(name, []), short)
        per[name]["sampled"] += len(got)
        per[name]["from_redistribution"] = len(got)
        chosen.extend(got)
        short -= len(got)
    per["_shortfall"] = max(0, short)
    return chosen, per


def leakage_audit(all_eps, chosen, split_of) -> dict:
    """Identity is the ROUNDED published geometry, never a filename or a frame index."""
    def sig(e):
        return (tuple(round(float(v)) for v in e["shuttle_bbox"]),
                tuple(sorted(tuple(round(float(v)) for v in b)
                             for b in e["racket_bboxes"])))
    groups = collections.defaultdict(list)
    for e in all_eps:
        groups[sig(e)].append(e)
    dupes = {k: v for k, v in groups.items() if len(v) > 1}
    cross = [sorted(f"{x['clip']}#{x['frame_index']}" for x in v)
             for v in dupes.values()
             if len({split_of.get(x["clip"]) for x in v}) > 1]
    by_clip = collections.defaultdict(list)
    for e in chosen:
        by_clip[e["clip"]].append(e)
    near = 0
    for rows in by_clip.values():
        rows.sort(key=lambda e: e["frame_index"])
        for i in range(len(rows)):
            for j in range(i + 1, len(rows)):
                if rows[j]["frame_index"] - rows[i]["frame_index"] > 40:
                    break
                if all(abs(float(a) - float(b)) <= 2.0
                       for a, b in zip(rows[i]["shuttle_bbox"],
                                       rows[j]["shuttle_bbox"])):
                    near += 1
    gaps = []
    for rows in by_clip.values():
        f = sorted(e["frame_index"] for e in rows)
        gaps.extend(b - a for a, b in zip(f, f[1:]))
    return {
        "method": "episode identity is a tuple of ROUNDED published box coordinates - the "
                  "shuttle box and every racket box. Filenames, frame indices and file "
                  "hashes are never the grouping key: filename-derived grouping and a clip "
                  "parser bug have each produced a false no-leakage result in this "
                  "repository before.",
        "population_episodes": len(all_eps),
        "exact_duplicate_groups": len(dupes),
        "cross_split_duplicate_groups": len(cross),
        "cross_split_examples": cross[:3],
        "sampled_episodes": len(chosen),
        "near_duplicate_pairs_among_sampled": near,
        "min_frame_gap_between_sampled_of_one_clip": (min(gaps) if gaps else None),
        "enforced_minimum_frame_separation":
            MINING_RULE["minimum_frame_separation_within_a_clip"],
        "overlapping_source_footage": "each clip is ONE contiguous capture window from ONE "
                                      "source file; no two clips share a source, so no two "
                                      "splits can contain the same footage.",
    }


# ======================================================================== the packets
SHUTTLE_C = (60, 220, 255)


def blind_packet(ep) -> dict:
    return {"episode_id": ep["episode_id"], "clip": ep["clip"],
            "frame_index": ep["frame_index"],
            "question": MINING_RULE["question"],
            "answer_with": "one of the labels below",
            "allowed_labels": list(LABELS),
            "label_definitions": dict(LABEL_DEFINITIONS)}


def panel(ep, cap, width=1500):
    """
    RAW pixels beside a marked copy, at high magnification, plus the two preceding frames.

    THE RAW CROP IS FIRST AND IS NOT ANNOTATED. The reviewer's question is "what IS this
    object", and drawing a racket box around it would answer that question for them - the
    single most contaminating thing this sheet could do. So the marked panel shows ONLY the
    amber shuttle box, never the racket boxes.

    The two preceding frames are shown because a racket sweeps and a shuttle flies: motion
    is often the only way a human can tell at this resolution. That is the same information
    the relative-motion feature uses, and the report says so.
    """
    img = cap.read_frame(ep["frame_index"])
    if img is None:
        return None
    sb = ep["shuttle_bbox"]
    cx, cy = (sb[0] + sb[2]) / 2.0, (sb[1] + sb[3]) / 2.0
    half = 90
    tile = width // 5
    tiles = []
    for k, fi in enumerate([ep["frame_index"] - 4, ep["frame_index"] - 2,
                            ep["frame_index"]]):
        f = img if fi == ep["frame_index"] else cap.read_frame(fi)
        if f is None:
            f = np.zeros_like(img)
        X1, X2 = int(max(0, cx - half)), int(min(f.shape[1], cx + half))
        Y1, Y2 = int(max(0, cy - half)), int(min(f.shape[0], cy + half))
        c = f[Y1:Y2, X1:X2]
        if not c.size:
            c = np.zeros((8, 8, 3), np.uint8)
        c = cv2.resize(c, (tile, tile), interpolation=cv2.INTER_NEAREST)
        lab = "t-4" if k == 0 else "t-2" if k == 1 else "t RAW"
        cv2.putText(c, lab, (6, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
        tiles.append(c)
    marked = img.copy()
    draw(marked, sb, SHUTTLE_C, 1)
    X1, X2 = int(max(0, cx - half)), int(min(marked.shape[1], cx + half))
    Y1, Y2 = int(max(0, cy - half)), int(min(marked.shape[0], cy + half))
    m = marked[Y1:Y2, X1:X2]
    m = cv2.resize(m if m.size else np.zeros((8, 8, 3), np.uint8), (tile, tile),
                   interpolation=cv2.INTER_NEAREST)
    cv2.putText(m, "t MARKED", (6, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.6, SHUTTLE_C, 2)
    tiles.append(m)
    # The whole frame as a FIFTH tile of the same height, so one episode is one row and a
    # sheet stays readable at 5 episodes.
    wide = img.copy()
    draw(wide, sb, SHUTTLE_C, 2, "?")
    s = tile / max(wide.shape[0], 1)
    wide = cv2.resize(wide, (max(8, int(wide.shape[1] * s)), tile))
    pad = np.zeros((tile, tile, 3), np.uint8)
    w = min(tile, wide.shape[1])
    pad[:, :w] = wide[:, :w]
    tiles.append(pad)
    row = np.hstack(tiles)
    head = banner([f"{ep['episode_id']}  {ep['clip']}  frame {ep['frame_index']}   "
                   f"| t-4 | t-2 | t RAW | t MARKED | whole frame |"], row.shape[1])
    return np.vstack([head, row])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--per-clip", type=int, default=20)
    ap.add_argument("--per-sheet", type=int, default=3)
    a = ap.parse_args()
    for sub in ("candidates", "labels", "review_packets", "review_sheets"):
        os.makedirs(os.path.join(BASE, sub), exist_ok=True)

    split_of = {c: s for s, cs in SPLIT["splits"].items() for c in cs}
    all_eps, per_clip = [], {}
    for name, _p, _s, desc in SOURCES:
        path = os.path.join(CAP_DIR, f"{name}.jsonl")
        if not os.path.exists(path):
            continue
        with open(path, encoding="utf-8") as f:
            recs = [json.loads(l) for l in f if l.strip()]
        eps = mine_clip(name, recs)
        for e in eps:
            e["strata"] = strata(e)
        per_clip[name] = {
            "description": desc, "frames": len(recs), "shuttle_detections": len(eps),
            "split": split_of.get(name),
            "bands": dict(collections.Counter(e["band"] for e in eps)),
            "with_relative_motion": sum(
                1 for e in eps if e["evidence"]["relative_motion_available"]),
        }
        all_eps.extend(eps)
        print(f"  {name:18s} {len(eps):5d} detections  bands {per_clip[name]['bands']}  "
              f"rel-motion {per_clip[name]['with_relative_motion']}", flush=True)

    bandpop = collections.Counter(e["band"] for e in all_eps)
    total = sum(bandpop.values())
    with open(os.path.join(BASE, "candidates", "all_episodes.json"), "w",
              encoding="utf-8") as f:
        json.dump({"n": len(all_eps), "mining_rule": MINING_RULE,
                   "label_definitions": LABEL_DEFINITIONS,
                   "band_population": dict(bandpop),
                   "band_population_share": {k: round(v / max(total, 1), 5)
                                             for k, v in sorted(bandpop.items())},
                   "per_clip": per_clip, "episodes": all_eps}, f, indent=1)

    chosen = []
    meta = {}
    for clip in sorted(per_clip):
        eps = [e for e in all_eps if e["clip"] == clip]
        got, bands = sample_clip(eps, a.per_clip)
        meta[clip] = {"population": len(eps), "sampled": len(got),
                      "split": split_of.get(clip), "bands": bands}
        chosen.extend(got)
        print(f"  sample {clip:18s} {len(got):3d} of {len(eps):5d}", flush=True)

    chosen.sort(key=lambda e: (e["clip"], e["frame_index"]))
    for n, e in enumerate(chosen, 1):
        e["episode_id"] = f"sv_{n:03d}"
        e["split"] = split_of.get(e["clip"])

    leak = leakage_audit(all_eps, chosen, split_of)
    with open(os.path.join(BASE, "candidates", "leakage_audit.json"), "w",
              encoding="utf-8") as f:
        json.dump(leak, f, indent=1)
    with open(os.path.join(BASE, "labels", "split.json"), "w", encoding="utf-8") as f:
        json.dump({**SPLIT, "sampling": meta,
                   "episodes_per_split": dict(collections.Counter(
                       e["split"] for e in chosen))}, f, indent=1)
    with open(os.path.join(BASE, "labels", "episodes_frozen.json"), "w",
              encoding="utf-8") as f:
        json.dump({"n": len(chosen), "population": len(all_eps),
                   "mining_rule": MINING_RULE,
                   "label_definitions": LABEL_DEFINITIONS,
                   "band_population_share": {k: round(v / max(total, 1), 5)
                                             for k, v in sorted(bandpop.items())},
                   "episodes": chosen}, f, indent=1)

    caps, sheet, sheet_n = {}, [], 0
    for e in chosen:
        d = os.path.join(BASE, "review_packets", e["episode_id"])
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "packet.json"), "w", encoding="utf-8") as f:
            json.dump(assert_blind(blind_packet(e)), f, indent=1)
        if e["clip"] not in caps:
            src = next(s for s in SOURCES if s[0] == e["clip"])
            caps[e["clip"]] = Cap(src[1], src[2])
        p = panel(e, caps[e["clip"]])
        if p is None:
            continue
        sheet.append(p)
        if len(sheet) >= a.per_sheet:
            sheet_n += 1
            w = max(x.shape[1] for x in sheet)
            cv2.imwrite(os.path.join(BASE, "review_sheets", f"sheet_{sheet_n:03d}.jpg"),
                        np.vstack([np.pad(x, ((0, 0), (0, w - x.shape[1]), (0, 0)))
                                   for x in sheet]), [cv2.IMWRITE_JPEG_QUALITY, 92])
            sheet = []
    if sheet:
        sheet_n += 1
        w = max(x.shape[1] for x in sheet)
        cv2.imwrite(os.path.join(BASE, "review_sheets", f"sheet_{sheet_n:03d}.jpg"),
                    np.vstack([np.pad(x, ((0, 0), (0, w - x.shape[1]), (0, 0)))
                               for x in sheet]), [cv2.IMWRITE_JPEG_QUALITY, 92])
    for c in caps.values():
        c.release()

    print(f"\n  population {len(all_eps)}  sampled {len(chosen)}  sheets {sheet_n}")
    print(f"  per split  {dict(collections.Counter(e['split'] for e in chosen))}")
    print(f"  band share {({k: round(v / max(total, 1), 4) for k, v in sorted(bandpop.items())})}")
    print(f"  LEAKAGE    exact-dup {leak['exact_duplicate_groups']}, cross-split "
          f"{leak['cross_split_duplicate_groups']}, near-dup {leak['near_duplicate_pairs_among_sampled']}, "
          f"min gap {leak['min_frame_gap_between_sampled_of_one_clip']}")


if __name__ == "__main__":
    main()
