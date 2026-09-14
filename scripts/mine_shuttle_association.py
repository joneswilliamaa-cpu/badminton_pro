"""
STEP 7 / 8 / 9 - mine player-racket-shuttle episodes, declare the split, render BLIND
review packets.

    python scripts/mine_shuttle_association.py
    python scripts/mine_shuttle_association.py --per-clip 24

Writes
    outputs/shuttle_association/candidates/all_shuttle_episodes.json
    outputs/shuttle_association/candidates/split_feasibility.json
    outputs/shuttle_association/candidates/leakage_audit.json
    outputs/shuttle_association/labels/split.json
    outputs/shuttle_association/labels/episodes_frozen.json
    outputs/shuttle_association/review_packets/<episode_id>/{packet.json}
    outputs/shuttle_association/review_sheets/sheet_XXX.jpg

ONE EPISODE = ONE SHUTTLE DETECTION on one frame, with the set of eligible player-racket
pairs on that frame. Not one (pair, shuttle) row: there is exactly one shuttle per frame
and it has exactly one answer, so enumerating pairs would make one frame contribute
several non-independent rows and would silently weight crowded frames more heavily.

WHY THE SAMPLE IS STRATIFIED BY SHUTTLE-TO-RACKET DISTANCE, AND WHY THAT IS NOT CHEATING
    The STEP 1 audit measured that only 100 of 2,091 scoreable pairs have the shuttle
    centre inside a racket box, and that the median shuttle-to-racket gap is 0.84 player
    heights. A uniform sample would therefore be almost entirely trivial negatives and
    would contain a handful of positives at best - which is exactly the position that left
    the racket layer at n=14.

    So the quota per distance band is DECLARED IN ADVANCE (below), every band including
    the far ones is sampled, and the TRUE POPULATION SHARE of each band is recorded. That
    makes this a stratified sample with known weights, not a filtered one: within-stratum
    rates are measured directly, and population rates are recovered by re-weighting with
    w_b = N_b / N. What is never done is selecting by a MODEL SCORE or by a label.

    The honest cost is stated in the report: raw pooled counts over this corpus are NOT
    population rates, and every population claim is the re-weighted estimate with its
    stratified interval.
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

import cv2                                                           # noqa: E402
import numpy as np                                                   # noqa: E402

from scripts.audit_racket_interfaces import SOURCES                  # noqa: E402
from scripts.mine_racket_association import Cap, banner, draw        # noqa: E402
from src.components.shuttle_association import (centre, gap_to_box,  # noqa: E402
                                                valid_box)

BASE = os.path.join(HERE, "outputs", "shuttle_association")
CAP_DIR = os.path.join(BASE, "capture")

# ------------------------------------------------------------------- the mining rule
MINING_RULE = {
    "question": "For this detected shuttle, which player-racket pair, if any, is the "
                "shuttle associated with on this frame?",
    "one_episode_is": "one shuttle detection on one frame",
    "candidate_pairs": "every player on the same frame whose racket_association status is "
                       "ASSOCIATED and whose provenance is not `predicted`",
    "why_that_candidate_set": "it is exactly the eligibility rule the production policy "
                              "uses, so the labels measure the decision the policy has to "
                              "make rather than a hypothetical one",
    "includes_recovered_players_as_candidates": True,
    "why_recovered_is_included": "the recovered-player policy is CONFIGURABLE and must be "
                                 "measured, not assumed. Excluding them from the "
                                 "candidate set would make that stratum unmeasurable.",
    "no_mining_distance_gate": "every eligible pair on the frame is a candidate regardless "
                               "of distance, so the labels can show where the boundary "
                               "really is instead of inheriting one",
    "minimum_frame_separation_within_a_clip": 15,
    "why_frame_separation": "consecutive frames of one rally are near-duplicates. Two "
                            "episodes 3 frames apart are one observation counted twice "
                            "and would inflate the effective sample size.",
}

# WHAT THE LABEL MEANS. Written BEFORE any episode was scored or opened.
LABEL_DEFINITIONS = {
    "<letter>": "the shuttle is AT that pair's racket: at or immediately adjacent to the "
                "racket head, within roughly one racket length, and no other visible "
                "player-racket pair is comparably close. This does NOT require visible "
                "contact and is NOT a claim about who hit it.",
    "NO_ASSOCIATION": "the shuttle is in open flight, on the floor, in the crowd, or "
                      "otherwise not at any candidate pair's racket - even if one player "
                      "happens to be the nearest thing to it.",
    "AMBIGUOUS": "two or more candidate pairs are comparably close to the shuttle and the "
                 "frame does not separate them.",
    "UNCERTAIN": "the reviewer cannot tell from this frame - motion blur, occlusion, the "
                 "shuttle is not locatable in the image. NEVER folded into a positive or "
                 "a negative.",
    "NOT_A_SHUTTLE": "the shuttle detection is a FALSE POSITIVE - the marked object is not "
                     "a shuttlecock. Kept as its own class: the shuttle detector runs at "
                     "precision 0.728, so this is a normal input, and a policy that "
                     "associates a false shuttle with a real player is making the exact "
                     "error this layer exists to prevent.",
}
LABELS = ("NO_ASSOCIATION", "AMBIGUOUS", "UNCERTAIN", "NOT_A_SHUTTLE")

# A KNOWN LIMITATION, RECORDED WITH THE DATASET RATHER THAN DISCOVERED LATER.
LABEL_INDEPENDENCE_CAVEAT = (
    "The label criterion ('the shuttle is at that racket') and the policy's evidence "
    "(shuttle-to-racket distance) are NOT independent. The reviewer sees only pixels - no "
    "score, no threshold, no normalised distance - but both the human and the model are "
    "reasoning about the same visible relationship. This evaluation therefore measures "
    "whether the policy reproduces a careful frame-level human judgement. It does NOT "
    "measure recovery of physical contact, which nothing in this corpus establishes.")

# ---- DECLARED STRATUM QUOTAS, by shuttle-to-nearest-eligible-racket gap in player
# heights. Fixed before any label existed. The bands bracket the measured distribution
# (p05 0.0098, p25 0.478, median 0.841, p75 1.316).
BANDS = (("0.00-0.10", 0.00, 0.10, 0.30),
         ("0.10-0.25", 0.10, 0.25, 0.25),
         ("0.25-0.50", 0.25, 0.50, 0.20),
         ("0.50-1.00", 0.50, 1.00, 0.15),
         ("1.00+", 1.00, float("inf"), 0.10))

# Secondary axes, used for the rarity-first round-robin WITHIN each band.
AXES = ("n_candidates", "rackets_in_frame", "court", "provenance", "pose",
        "player_scale", "shot_boundary", "shuttle_confidence")

# ---- STEP 9: the split, declared before any label exists.
SPLIT = {
    "declared_before_any_label_exists": True,
    "unit": "SOURCE VIDEO",
    "why_by_video": "consecutive frames of one rally are near-duplicates of each other. A "
                    "random frame-level split would put a frame in training and its "
                    "neighbour in test and would measure memorisation of a rally. "
                    "Splitting by source also separates camera, venue, lighting, kit and "
                    "broadcast style, which is what a new upload actually differs by.",
    "splits": {
        "development": ["video2_edwin"],
        "validation": ["video1_kff", "video4_allindia"],
        "frozen_test": ["video5_lindan", "video3_usopen"],
        "negative_control": ["video21_amateur", "night_portrait"],
    },
    "rationale": {
        "development": "720p60 doubles, court-valid throughout, pose-rich (1,425 HIGH / "
                       "832 MEDIUM poses among eligible players) and 730 scoreable pairs. "
                       "The ablation needs the regime where every evidence component is "
                       "actually present, or it cannot tell components apart.",
        "validation": "two DIFFERENT broadcast styles - 1080p doubles with camera cuts, "
                      "and mixed doubles. Thresholds are selected here and nowhere else.",
        "frozen_test": "edited singles highlights and a broadcast singles final: the two "
                       "regimes least like development, and TWO clips so a clip-level "
                       "interval is computable at all. Locked until the policy is final.",
        "negative_control": "video21_amateur is NOT BADMINTON - it is a screen recording "
                            "of a football coaching dashboard - and night_portrait is a "
                            "handheld portrait night clip that is 154/390 predicted boxes "
                            "wholly off-frame. Both contribute 3 scoreable pairs each, far "
                            "too few to split on, and both are used only to check that "
                            "the policy refuses.",
    },
}


# ----------------------------------------------------------------- the blind guard
# Fields an annotator must never see: every model quantity and every derived geometry the
# policy thresholds on.
#
# THE LIST IS THIS SPECIFIC ON PURPOSE. A bare ban on "association" rejects the packet's
# own label NO_ASSOCIATION; a bare ban on "candidate" rejects `candidate_letters`, which
# the annotator needs; a bare ban on "shuttle" rejects the question itself. The guard has
# caught exactly these mistakes three times in this project. Ban the MODEL-OUTPUT senses,
# and keep the check a deep substring scan so a leak nested inside a debug block is still
# caught.
BANNED_IN_PACKET = (
    "score", "threshold", "margin", "confidence", "player_heights", "gap_px",
    "geometry", "evidence", "status", "reason", "provenance", "strata", "stratum",
    "band", "decision", "accepted", "racket_association", "associated_track",
    "best", "rank", "bbox", "local_track_id", "racket_detection_id", "eligib",
)


def assert_blind(packet: dict) -> dict:
    """The packet must carry no model quantity and no sampling aid, at ANY depth."""
    blob = json.dumps(packet).lower()
    for b in BANNED_IN_PACKET:
        if b in blob:
            raise AssertionError(
                f"shuttle-association packet leaks '{b}': the annotator must not see model "
                f"quantities, the geometry the policy thresholds on, or the stratum the "
                f"episode was drawn from: {packet}")
    return packet


# ---------------------------------------------------------------------- the mining
def band_of(gap_h) -> str:
    if gap_h is None or not math.isfinite(gap_h):
        return "none"
    for name, lo, hi, _q in BANDS:
        if lo <= gap_h < hi:
            return name
    return BANDS[-1][0]


def load_capture(clip):
    p = os.path.join(CAP_DIR, f"{clip}.jsonl")
    if not os.path.exists(p):
        return None
    with open(p, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def mine_clip(clip: str, recs) -> list:
    """Every shuttle detection with at least one eligible player-racket pair."""
    out = []
    for r in recs:
        s = r.get("shuttle")
        if s is None or not valid_box(s.get("bbox")):
            continue
        rackets = r.get("rackets") or []
        players = r.get("players") or []
        cands = []
        for p in players:
            if p.get("provenance") == "predicted":
                continue
            ra = p.get("racket_association")
            if not isinstance(ra, dict) or ra.get("status") != "ASSOCIATED":
                continue
            rid = ra.get("racket_detection_id")
            if not isinstance(rid, int) or rid < 0 or rid >= len(rackets):
                continue
            pb, rb = p.get("bbox"), rackets[rid].get("bbox")
            if not (valid_box(pb) and valid_box(rb)):
                continue
            h = pb[3] - pb[1]
            if h <= 0:
                continue
            sc = centre(s["bbox"])
            rc = centre(rb)
            pose = p.get("pose") if isinstance(p.get("pose"), dict) else None
            cands.append({
                "local_track_id": int(p["local_track_id"]),
                "provenance": p.get("provenance"),
                "confirmed": p.get("confirmed"),
                "player_bbox": pb,
                "player_height_px": round(h, 2),
                "racket_detection_id": int(rid),
                "racket_bbox": rb,
                "racket_confidence": rackets[rid].get("confidence"),
                "racket_association_score": ra.get("association_score"),
                "shuttle_racket_box_gap_heights": round(gap_to_box(sc, rb) / h, 4),
                "shuttle_racket_centre_gap_heights": round(
                    math.hypot(sc[0] - rc[0], sc[1] - rc[1]) / h, 4),
                "shuttle_player_box_gap_heights": round(gap_to_box(sc, pb) / h, 4),
                "pose_status": (pose or {}).get("status"),
                # THE KEYPOINTS THEMSELVES. The racket layer's first ablation stored only
                # `pose_status`, so the evaluation harness rebuilt candidates with
                # `keypoints: None`; `pose_score` returns None without keypoints, so the
                # pose ablations were byte-identical to geometry-only BY CONSTRUCTION and
                # "tied". Storing them is what makes STEP 12's assertion satisfiable.
                "keypoints": (pose or {}).get("keypoints"),
            })
        if not cands:
            continue
        gaps = [c["shuttle_racket_box_gap_heights"] for c in cands]
        out.append({
            "clip": clip,
            "frame_index": int(r["frame_index"]),
            "timestamp_seconds": r["timestamp_seconds"],
            "shuttle_bbox": s["bbox"],
            "shuttle_confidence": s["confidence"],
            "n_rackets_in_frame": len(rackets),
            "n_players_in_frame": len(players),
            "n_predicted_players": sum(1 for p in players
                                       if p.get("provenance") == "predicted"),
            "court_valid": bool(r["court"]["valid"]),
            "is_shot_boundary": bool(r["shot"]["is_boundary"]),
            "shot_id": int(r["shot"]["shot_id"]),
            "nearest_gap_heights": round(min(gaps), 4),
            "band": band_of(min(gaps)),
            "candidates": cands,
            # every OTHER player box on the frame, so the reviewer can see that someone was
            # tracked but not offered as a candidate - itself a labelling-relevant fact
            "other_player_boxes": [p["bbox"] for p in players
                                   if not any(c["local_track_id"] == p["local_track_id"]
                                              for c in cands)],
        })
    return out


def strata(ep: dict) -> dict:
    """Situation strata for the within-band round-robin. Machine-only; never in a packet."""
    c = ep["candidates"]
    provs = {x["provenance"] for x in c}
    poses = {x["pose_status"] for x in c if x.get("keypoints")}
    heights = [x["player_height_px"] for x in c]
    conf = float(ep["shuttle_confidence"])
    return {
        "n_candidates": ("1" if len(c) == 1 else "2" if len(c) == 2 else "3+"),
        "rackets_in_frame": "1" if ep["n_rackets_in_frame"] == 1 else "2+",
        "court": "valid" if ep["court_valid"] else "invalid",
        # LOWERCASE, because that is what perception_schema publishes.
        "provenance": ("has_recovered" if "recovered" in provs else "detected_only"),
        "pose": ("none" if not poses else "high" if "HIGH" in poses
                 else "medium" if "MEDIUM" in poses else "low"),
        "player_scale": ("small" if max(heights) < 120 else
                         "medium" if max(heights) < 260 else "large"),
        "shot_boundary": "yes" if ep["is_shot_boundary"] else "no",
        # The measured range of shuttle confidence across the whole corpus is 0.55-0.69,
        # so these are thirds of a NARROW band, not a wide one. Recorded so the report can
        # say that the axis has almost no dynamic range rather than implying it does.
        "shuttle_confidence": ("low" if conf < 0.60 else
                               "mid" if conf < 0.645 else "high"),
    }


def _draw_band(pool, want, taken_frames, seen, rng, min_sep):
    """Rarity-first round-robin over the secondary axes, honouring frame separation."""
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
                fid = e["frame_index"]
                if fid in seen:
                    continue
                if any(abs(fid - f) < min_sep for f in taken_frames):
                    continue
                seen.add(fid)
                taken_frames.append(fid)
                got.append(e)
                progressed = True
                break
        if not progressed:
            break
    return got


def sample_clip(eps, quota, seed=20260826, min_sep=15):
    """
    Declared band quotas, rarity-first round-robin within each band, fixed seed, and a
    minimum frame separation so one rally instant cannot enter the sample twice.

    UNFILLED QUOTA IS REDISTRIBUTED, in declared band order, and this rule is part of the
    sampling rule rather than a repair applied after seeing the result. Two things starve a
    band: a band can be genuinely small (video3_usopen has only 2 episodes in [0, 0.10)),
    and the separation rule can exhaust the frames that are far enough from what is already
    taken. Without redistribution the first pass produced 10 of 24 for that clip, which
    would have thrown away labelling capacity for no methodological gain - the leftover is
    spent on OTHER bands of the SAME clip, so no band's own population share is
    misrepresented and the per-band counts stay reported.

    Never selects by model score, by predicted class, or by label - none of which exist
    when this runs.
    """
    rng = np.random.RandomState(seed)
    by_band = collections.defaultdict(list)
    for e in eps:
        by_band[e["band"]].append(e)
    chosen, taken_frames, seen, per_band = [], [], set(), {}
    for name, _lo, _hi, share in BANDS:
        want = int(round(quota * share))
        got = _draw_band(by_band.get(name, []), want, taken_frames, seen, rng, min_sep)
        per_band[name] = {"population": len(by_band.get(name, [])), "quota": want,
                          "sampled": len(got), "from_redistribution": 0}
        chosen.extend(got)
    shortfall = quota - len(chosen)
    for name, _lo, _hi, _share in BANDS:
        if shortfall <= 0:
            break
        got = _draw_band(by_band.get(name, []), shortfall, taken_frames, seen, rng,
                         min_sep)
        per_band[name]["sampled"] += len(got)
        per_band[name]["from_redistribution"] = len(got)
        chosen.extend(got)
        shortfall -= len(got)
    per_band["_shortfall_after_redistribution"] = max(0, shortfall)
    return chosen, per_band


# ------------------------------------------------------------------- leakage audit
def leakage_audit(all_eps, chosen, split_of) -> dict:
    """
    STEP 9. Do not trust filenames; compare the actual published geometry.

    Two earlier failures in this repository are the reason: filename-derived grouping
    missed renamed duplicate frames, and a clip-parser bug manufactured a false
    no-leakage result. So the identity of an episode here is a tuple of its ROUNDED BOX
    COORDINATES, not its name.
    """
    def sig(e):
        return (tuple(round(float(v)) for v in e["shuttle_bbox"]),
                tuple(sorted(tuple(round(float(v)) for v in c["racket_bbox"])
                             for c in e["candidates"])),
                tuple(sorted(tuple(round(float(v)) for v in c["player_bbox"])
                             for c in e["candidates"])))

    def near(a, b, tol=2.0):
        for x, y in zip(a["shuttle_bbox"], b["shuttle_bbox"]):
            if abs(float(x) - float(y)) > tol:
                return False
        return len(a["candidates"]) == len(b["candidates"])

    sigs = collections.defaultdict(list)
    for e in all_eps:
        sigs[sig(e)].append(e)
    exact_dupes = {k: [f"{e['clip']}#{e['frame_index']}" for e in v]
                   for k, v in sigs.items() if len(v) > 1}

    # cross-split: impossible by construction (the unit is the whole clip), so this is a
    # CHECK of that claim rather than a search
    cross = []
    for v in sigs.values():
        splits = {split_of.get(e["clip"]) for e in v}
        if len(splits) > 1:
            cross.append(sorted(f"{e['clip']}#{e['frame_index']}" for e in v))

    # near-duplicates AMONG THE SAMPLED EPISODES: this is the number that decides whether
    # the labelled n is the effective n
    near_pairs = []
    by_clip = collections.defaultdict(list)
    for e in chosen:
        by_clip[e["clip"]].append(e)
    for clip, rows in by_clip.items():
        rows.sort(key=lambda e: e["frame_index"])
        for i in range(len(rows)):
            for j in range(i + 1, len(rows)):
                if rows[j]["frame_index"] - rows[i]["frame_index"] > 60:
                    break
                if near(rows[i], rows[j]):
                    near_pairs.append([f"{clip}#{rows[i]['frame_index']}",
                                       f"{clip}#{rows[j]['frame_index']}"])
    gaps = []
    for clip, rows in by_clip.items():
        f = sorted(e["frame_index"] for e in rows)
        gaps.extend(b - a for a, b in zip(f, f[1:]))
    return {
        "method": "episode identity is a tuple of ROUNDED published box coordinates - "
                  "shuttle, every candidate racket, every candidate player. Filenames and "
                  "frame indices are never trusted as the grouping key.",
        "population_episodes": len(all_eps),
        "exact_duplicate_groups_in_population": len(exact_dupes),
        "exact_duplicate_examples": list(exact_dupes.values())[:3],
        "cross_split_duplicate_groups": len(cross),
        "cross_split_examples": cross[:3],
        "sampled_episodes": len(chosen),
        "near_duplicate_pairs_among_sampled": len(near_pairs),
        "near_duplicate_examples": near_pairs[:5],
        "min_frame_gap_between_sampled_episodes_of_one_clip":
            (min(gaps) if gaps else None),
        "min_frame_gap_excluding_negative_control_clips": (
            min([b - a for clip, rows in by_clip.items()
                 if split_of.get(clip) != "negative_control"
                 for a, b in zip(sorted(e["frame_index"] for e in rows),
                                 sorted(e["frame_index"] for e in rows)[1:])] or [None])),
        "enforced_minimum_frame_separation":
            MINING_RULE["minimum_frame_separation_within_a_clip"],
        "separation_exemption": "the two NEGATIVE-CONTROL clips contribute 3 episodes each "
                                "and ALL of them are taken, so the separation rule is not "
                                "applied there. Stated rather than left to be inferred "
                                "from a smaller minimum gap; those six episodes are used "
                                "only to check that the policy refuses, never in a rate.",
    }


# ======================================================================== the packets
SHUTTLE_C = (60, 220, 255)      # amber
PAIR_C = [(80, 220, 120), (255, 170, 80), (200, 120, 255), (120, 200, 255),
          (180, 180, 100), (255, 120, 160)]
OTHER_C = (120, 120, 120)


def blind_packet(ep: dict) -> dict:
    """
    Exactly what the annotator may see.

    Candidate pairs are LETTERS (A, B, C...) in frame order, never track ids and never in
    score order, so the packet cannot hint at a ranking. Clip and frame stay, because
    without them the episode cannot be found in the video.
    """
    return {
        "episode_id": ep["episode_id"],
        "clip": ep["clip"],
        "frame_index": ep["frame_index"],
        "question": MINING_RULE["question"],
        "answer_with": "the letter of the pair the shuttle is with, or one of the labels",
        "candidate_letters": [c["letter"] for c in ep["candidates"]],
        "allowed_labels": list(LABELS),
        "label_definitions": {k: v for k, v in LABEL_DEFINITIONS.items()},
    }


def crop(img, box, half_px, out_w):
    cx, cy = (box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0
    X1 = int(max(0, cx - half_px)); X2 = int(min(img.shape[1], cx + half_px))
    Y1 = int(max(0, cy - half_px)); Y2 = int(min(img.shape[0], cy + half_px))
    if X2 - X1 < 8 or Y2 - Y1 < 8:
        return None
    c = img[Y1:Y2, X1:X2]
    s = out_w / max(c.shape[1], 1)
    return cv2.resize(c, (out_w, max(8, int(c.shape[0] * s))))


def episode_panel(ep, img, width=1500):
    """
    One row: the whole frame on the left, a zoom on the SHUTTLE on the right.

    The zoom is what the judgement is actually made on - at broadcast scale a shuttle is a
    few pixels and "is it at that racket" is not answerable from the wide view alone.
    """
    full = img.copy()
    for c in ep["candidates"]:
        col = PAIR_C[c["index"] % len(PAIR_C)]
        draw(full, c["player_bbox"], col, 2, c["letter"])
        draw(full, c["racket_bbox"], col, 2, f"{c['letter']}-racket")
    for b in ep.get("other_player_boxes", []):
        draw(full, b, OTHER_C, 1)
    draw(full, ep["shuttle_bbox"], SHUTTLE_C, 2, "SHUTTLE")
    lw = width // 2
    s = lw / max(full.shape[1], 1)
    full = cv2.resize(full, (lw, max(8, int(full.shape[0] * s))))

    z = img.copy()
    for c in ep["candidates"]:
        col = PAIR_C[c["index"] % len(PAIR_C)]
        draw(z, c["player_bbox"], col, 2, c["letter"])
        draw(z, c["racket_bbox"], col, 3, f"{c['letter']}-racket")
    draw(z, ep["shuttle_bbox"], SHUTTLE_C, 2, "SHUTTLE")
    half = max(140, 0.35 * max(c["player_height_px"] for c in ep["candidates"]))
    zoom = crop(z, ep["shuttle_bbox"], half, width - lw)
    if zoom is None:
        zoom = np.zeros((full.shape[0], width - lw, 3), np.uint8)
    h = max(full.shape[0], zoom.shape[0])
    row = np.zeros((h, width, 3), np.uint8)
    row[:full.shape[0], :lw] = full
    row[:zoom.shape[0], lw:lw + zoom.shape[1]] = zoom
    head = banner([f"{ep['episode_id']}   letters: "
                   f"{', '.join(c['letter'] for c in ep['candidates'])}"], width)
    return np.vstack([head, row])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--per-clip", type=int, default=24)
    ap.add_argument("--per-sheet", type=int, default=3)
    ap.add_argument("--out-dir", default=BASE)
    a = ap.parse_args()
    for sub in ("candidates", "labels", "review_packets", "review_sheets"):
        os.makedirs(os.path.join(a.out_dir, sub), exist_ok=True)

    split_of = {c: s for s, cs in SPLIT["splits"].items() for c in cs}
    all_eps, per_clip = [], {}
    for name, _path, _start, desc in SOURCES:
        recs = load_capture(name)
        if recs is None:
            continue
        eps = mine_clip(name, recs)
        for e in eps:
            e["strata"] = strata(e)
        per_clip[name] = {
            "description": desc, "frames": len(recs), "episodes": len(eps),
            "split": split_of.get(name),
            "band_population": dict(collections.Counter(e["band"] for e in eps)),
        }
        all_eps.extend(eps)
        print(f"  {name:18s} {len(recs):5d} frames  {len(eps):5d} episodes  "
              f"bands {per_clip[name]['band_population']}", flush=True)

    band_pop = collections.Counter(e["band"] for e in all_eps)
    total = sum(band_pop.values())
    feasibility = {
        "mining_rule": MINING_RULE,
        "label_definitions": LABEL_DEFINITIONS,
        "label_independence_caveat": LABEL_INDEPENDENCE_CAVEAT,
        "episodes_by_clip": {k: v["episodes"] for k, v in sorted(per_clip.items())},
        "clips_with_at_least_20_episodes": sorted(
            c for c, v in per_clip.items() if v["episodes"] >= 20),
        "video_level_three_way_split_possible": sum(
            1 for v in per_clip.values() if v["episodes"] >= 20) >= 3,
        "band_population": dict(band_pop),
        # The known weights that make the stratified sample re-weightable to population.
        "band_population_share": {k: round(v / max(total, 1), 5)
                                  for k, v in sorted(band_pop.items())},
        "declared_band_quota_share": {n: q for n, _lo, _hi, q in BANDS},
        "per_clip": per_clip,
    }
    with open(os.path.join(a.out_dir, "candidates", "split_feasibility.json"), "w",
              encoding="utf-8") as f:
        json.dump(feasibility, f, indent=1)
    with open(os.path.join(a.out_dir, "candidates", "all_shuttle_episodes.json"), "w",
              encoding="utf-8") as f:
        json.dump({"n": len(all_eps), "mining_rule": MINING_RULE,
                   "episodes": all_eps}, f, indent=1)

    # ---- sample: declared quota per clip, declared band shares within it
    chosen = []
    sample_meta = {}
    for clip in sorted(per_clip):
        eps = [e for e in all_eps if e["clip"] == clip]
        # negative-control clips contribute everything they have; there is nothing to
        # stratify over at n = 3 and pretending otherwise would be theatre
        if split_of.get(clip) == "negative_control":
            got, bands = list(eps), {"note": "all episodes taken; population too small "
                                             "to stratify"}
        else:
            got, bands = sample_clip(eps, a.per_clip,
                                     min_sep=MINING_RULE[
                                         "minimum_frame_separation_within_a_clip"])
        sample_meta[clip] = {"population": len(eps), "sampled": len(got),
                             "split": split_of.get(clip), "bands": bands}
        chosen.extend(got)
        print(f"  sample {clip:18s} {len(got):3d} of {len(eps):5d}  {bands}", flush=True)

    chosen.sort(key=lambda e: (e["clip"], e["frame_index"]))
    for n, e in enumerate(chosen, 1):
        e["episode_id"] = f"sa_{n:03d}"
        e["split"] = split_of.get(e["clip"])
        for k, c in enumerate(e["candidates"]):
            c["index"] = k
            c["letter"] = chr(ord("A") + k)

    leak = leakage_audit(all_eps, chosen, split_of)
    with open(os.path.join(a.out_dir, "candidates", "leakage_audit.json"), "w",
              encoding="utf-8") as f:
        json.dump(leak, f, indent=1)
    with open(os.path.join(a.out_dir, "labels", "split.json"), "w",
              encoding="utf-8") as f:
        json.dump({**SPLIT, "sampling": sample_meta,
                   "episodes_per_split": dict(collections.Counter(
                       e["split"] for e in chosen))}, f, indent=1)

    # ---- packets + sheets
    caps = {}
    sheet, sheet_n, index = [], 0, []
    for e in chosen:
        d = os.path.join(a.out_dir, "review_packets", e["episode_id"])
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "packet.json"), "w", encoding="utf-8") as f:
            json.dump(assert_blind(blind_packet(e)), f, indent=1)
        if e["clip"] not in caps:
            src = next(s for s in SOURCES if s[0] == e["clip"])
            caps[e["clip"]] = Cap(src[1], src[2])
        img = caps[e["clip"]].read_frame(e["frame_index"])
        if img is None:
            print(f"  {e['episode_id']} FRAME UNREADABLE", flush=True)
            continue
        sheet.append(episode_panel(e, img))
        index.append(e["episode_id"])
        if len(sheet) >= a.per_sheet:
            sheet_n += 1
            w = max(p.shape[1] for p in sheet)
            padded = [np.pad(p, ((0, 0), (0, w - p.shape[1]), (0, 0))) for p in sheet]
            cv2.imwrite(os.path.join(a.out_dir, "review_sheets",
                                     f"sheet_{sheet_n:03d}.jpg"),
                        np.vstack(padded), [cv2.IMWRITE_JPEG_QUALITY, 88])
            sheet, index = [], []
    if sheet:
        sheet_n += 1
        w = max(p.shape[1] for p in sheet)
        padded = [np.pad(p, ((0, 0), (0, w - p.shape[1]), (0, 0))) for p in sheet]
        cv2.imwrite(os.path.join(a.out_dir, "review_sheets", f"sheet_{sheet_n:03d}.jpg"),
                    np.vstack(padded), [cv2.IMWRITE_JPEG_QUALITY, 88])
    for c in caps.values():
        c.release()

    with open(os.path.join(a.out_dir, "labels", "episodes_frozen.json"), "w",
              encoding="utf-8") as f:
        json.dump({"n": len(chosen), "population": len(all_eps),
                   "mining_rule": MINING_RULE,
                   "label_definitions": LABEL_DEFINITIONS,
                   "label_independence_caveat": LABEL_INDEPENDENCE_CAVEAT,
                   "sampling": sample_meta,
                   "band_population_share": feasibility["band_population_share"],
                   "episodes": chosen}, f, indent=1)

    print(f"\n  population episodes      : {len(all_eps)}")
    print(f"  sampled episodes         : {len(chosen)}")
    print(f"  per split                : {dict(collections.Counter(e['split'] for e in chosen))}")
    print(f"  review sheets            : {sheet_n}")
    print(f"  band population share    : {feasibility['band_population_share']}")
    print(f"  LEAKAGE: exact dup groups {leak['exact_duplicate_groups_in_population']}, "
          f"cross-split {leak['cross_split_duplicate_groups']}, "
          f"near-dup among sampled {leak['near_duplicate_pairs_among_sampled']}, "
          f"min frame gap {leak['min_frame_gap_between_sampled_episodes_of_one_clip']}")


if __name__ == "__main__":
    main()
