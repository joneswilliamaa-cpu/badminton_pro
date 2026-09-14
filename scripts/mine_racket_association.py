"""
STEP 7 / 8 - mine player-racket association candidates and render BLIND review packets.

    python scripts/mine_racket_association.py
    python scripts/mine_racket_association.py --target 90

Reads the capture written by `scripts/audit_racket_interfaces.py` so the dataset and the
interface audit describe the SAME detector run, and writes:

    outputs/racket_association/candidates/all_racket_candidates.json
    outputs/racket_association/candidates/split_feasibility.json
    outputs/racket_association/labels/episodes_frozen.json
    outputs/racket_association/review_packets/<episode_id>/{packet.json, sheet.jpg}

ONE EPISODE = ONE RACKET DETECTION, not one (racket, player) pair. The question is "for
this racket detection, which tracked player, if any, is the correct associated player?"
and it has exactly one answer per racket. Enumerating pairs instead would let one racket
contribute several rows that are not independent, and would silently weight frames with
many players more heavily.

THE SAMPLING RULE IS DECLARED BEFORE ANY LABEL EXISTS and never selects by model score.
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

import cv2                                                          # noqa: E402
import numpy as np                                                  # noqa: E402

from scripts.audit_racket_interfaces import SOURCES                 # noqa: E402
from src.components.racket_association import (gap_to_box, valid_box,  # noqa: E402
                                               containment)

BASE = os.path.join(HERE, "outputs", "racket_association")

# ------------------------------------------------------------------- the mining rule
# Declared before labelling. A racket is a candidate episode iff it is a usable box on a
# frame that has at least one eligible player; the CANDIDATE PLAYER SET is every eligible
# player within a deliberately generous gate. The gate is a DATASET parameter, wider than
# any policy that could ship, so it cannot truncate the distribution it exists to measure.
MINING_RULE = {
    "question": "For this racket detection, which tracked player, if any, is the "
                "correct associated player?",
    "one_episode_is": "one racket detection",
    "candidate_players": "every player record on the same frame with a valid box, "
                         "within max_gap_player_heights of the racket centre",
    "max_gap_player_heights": 3.0,
    "why_3.0": "a racket is held within roughly 0.5 player-heights of the body; 3.0 is "
               "6x that, so the candidate set includes players no policy would ever "
               "accept and the labels can show where the boundary really is",
    "includes_predicted_players_as_candidates": True,
    "why": "the LABEL must be able to say 'the correct player is one the production "
           "policy refuses to evaluate'. Excluding them from the candidate set would "
           "hide that failure mode instead of measuring it.",
}

LABELS = ("SAME_PLAYER_ASSOCIATION", "DIFFERENT_PLAYER", "AMBIGUOUS", "NO_VALID_PLAYER")

# Fields an annotator must never see: every model quantity, and every derived geometry
# the policy thresholds on. `gap_player_heights` is a measurement rather than a
# prediction, and it is banned anyway - the whole baseline is a threshold on it.
BANNED_IN_PACKET = (
    "score", "threshold", "margin", "confidence", "gap_player_heights", "gap_px",
    "containment", "geometry", "evidence", "status", "reason", "provenance",
    "strata", "decision", "accepted", "racket_association", "associated_track",
    "best", "rank", "bbox", "local_track_id",
)
# NOTE on what is NOT banned, and why the list is this specific. A bare ban on
# "association" rejects the packet's own question ("which tracked player is the correct
# associated player?") and the label SAME_PLAYER_ASSOCIATION; a bare ban on "candidates"
# rejects `candidate_letters`, which the annotator needs; a bare ban on "predicted"
# rejects nothing useful that "prediction" does not already cover. The guard caught all
# of these on its first run. The fix is to ban the MODEL-OUTPUT senses of each word, not
# to weaken the guard to top-level key matching - it must still catch a leak nested
# inside a debug block.


def assert_blind(packet: dict) -> dict:
    """The packet must not carry a model quantity or a sampling aid, at any depth."""
    blob = json.dumps(packet).lower()
    for b in BANNED_IN_PACKET:
        if b in blob:
            raise AssertionError(
                f"racket-association packet leaks '{b}': the annotator must not see "
                f"model quantities or the geometry the policy thresholds on: {packet}")
    return packet


def load_capture(clip):
    p = os.path.join(BASE, "capture", f"{clip}.jsonl")
    if not os.path.exists(p):
        return None
    with open(p, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def mine_clip(clip: str, recs) -> list:
    """Every racket detection on every frame, with its candidate player set."""
    out = []
    gate = float(MINING_RULE["max_gap_player_heights"])
    for r in recs:
        rackets = r.get("rackets") or []
        players = r.get("players") or []
        if not rackets:
            continue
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
                    "provenance": p.get("provenance"),
                    "confirmed": p.get("confirmed"),
                    "is_player": p.get("is_player"),
                    "bbox": pb,
                    "gap_player_heights": round(gap_h, 4),
                    "containment_in_player": round(containment(rb, pb), 4),
                    "player_height_px": round(h, 2),
                    "pose_status": (pose or {}).get("status"),
                    "has_keypoints": bool((pose or {}).get("keypoints")),
                    # THE KEYPOINTS THEMSELVES, so the pose ablation actually tests pose.
                    # The first version of this miner stored only `pose_status` and
                    # `has_keypoints`, which made the evaluation harness reconstruct
                    # candidates with `keypoints: None` - and `pose_score` returns None
                    # without keypoints, so ablations B and D were byte-identical to A by
                    # construction. They tied, and "pose adds nothing" would have been
                    # reported from an experiment that never fed pose in.
                    "keypoints": (pose or {}).get("keypoints"),
                })
            out.append({
                "clip": clip,
                "frame_index": int(r["frame_index"]),
                "racket_detection_id": j,
                "racket_bbox": rb,
                "racket_confidence": det.get("confidence"),
                "n_rackets_in_frame": len(rackets),
                "n_players_in_frame": len(players),
                "court_valid": bool(r["court"]["valid"]),
                "is_shot_boundary": bool(r["shot"]["is_boundary"]),
                "shot_id": int(r["shot"]["shot_id"]),
                "candidates": cands,
            })
    return out


def strata(ep: dict) -> dict:
    """Situation strata for balanced sampling. Machine-only; stripped from the packet."""
    c = ep["candidates"]
    provs = {x["provenance"] for x in c}
    poses = {x["pose_status"] for x in c if x["has_keypoints"]}
    heights = [x["player_height_px"] for x in c]
    # overlap: do the two closest candidate player boxes overlap each other?
    overlap = False
    for a in range(len(c)):
        for b in range(a + 1, len(c)):
            pa, pb = c[a]["bbox"], c[b]["bbox"]
            ix = max(0.0, min(pa[2], pb[2]) - max(pa[0], pb[0]))
            iy = max(0.0, min(pa[3], pb[3]) - max(pa[1], pb[1]))
            if ix * iy > 0:
                overlap = True
    return {
        "n_candidates": ("0" if not c else "1" if len(c) == 1
                         else "2" if len(c) == 2 else "3+"),
        "rackets_in_frame": "1" if ep["n_rackets_in_frame"] == 1 else "2+",
        "court": "valid" if ep["court_valid"] else "invalid",
        "overlapping_players": "yes" if overlap else "no",
        "player_scale": ("none" if not heights else
                         "small" if max(heights) < 120 else
                         "medium" if max(heights) < 260 else "large"),
        # LOWERCASE, because that is what perception_schema publishes. The brief's
        # conceptual names (REAL_DETECTION / RECOVERED_DETECTION / PREDICTED) are not the
        # values on the record, and matching on them silently reported every episode as
        # "real" - which the interface audit contradicted outright (1,354 predicted
        # player records across the same capture).
        "provenance": ("has_predicted" if "predicted" in provs else
                       "has_recovered" if "recovered" in provs else "detected_only"),
        "pose": ("none" if not poses else
                 "high" if "HIGH" in poses else
                 "medium" if "MEDIUM" in poses else "low"),
        "shot_boundary": "yes" if ep["is_shot_boundary"] else "no",
    }


AXES = ("n_candidates", "rackets_in_frame", "court", "overlapping_players",
        "player_scale", "provenance", "pose", "shot_boundary")


def sample_per_clip(eps, per_clip_quota, seed=20260825):
    """
    A stratified sample WITHIN each source clip, with an equal per-clip quota.

    DECLARED BEFORE ANY LABEL EXISTS. A single global round-robin was tried first and
    rejected: it drew 42 of 90 episodes from `video2_edwin` (which contributes 1,229 of
    the 2,773 detections) and ZERO from `video21_amateur`, which would have left a clip
    with no labels at all and made a balanced video-level split impossible. An equal
    quota per clip is what makes development / validation / frozen_test comparable
    instead of being three different mixtures of source footage.

    Within a clip the selection is still the difficulty-stratified round-robin, seeded,
    and never by model score or predicted class.
    """
    by_clip = collections.defaultdict(list)
    for e in eps:
        by_clip[e["clip"]].append(e)
    chosen, per = [], {}
    for clip in sorted(by_clip):
        got, meta = sample_balanced(by_clip[clip], per_clip_quota, seed=seed)
        per[clip] = {"population": len(by_clip[clip]), "sampled": len(got)}
        chosen.extend(got)
    return chosen, {"per_clip_quota": per_clip_quota, "seed": int(seed),
                    "population": len(eps), "sampled": len(chosen), "per_clip": per}


def sample_balanced(eps, target, seed=20260825):
    """Round-robin over (axis, bucket) cells, rarest first, with a fixed seed. The same
    sampler the identity corpora used - never by model score, never by predicted class."""
    if target >= len(eps):
        return list(eps), {"note": "target >= population", "population": len(eps)}
    rng = np.random.RandomState(seed)
    pool = [eps[i] for i in rng.permutation(len(eps))]
    cells = collections.defaultdict(list)
    for e in pool:
        for ax in AXES:
            cells[(ax, e["strata"][ax])].append(e)
    chosen, taken = [], set()
    keys = sorted(cells, key=lambda k: len(cells[k]))
    while len(chosen) < target:
        progressed = False
        for k in keys:
            if len(chosen) >= target:
                break
            for e in cells[k]:
                key = (e["clip"], e["frame_index"], e["racket_detection_id"])
                if key in taken:
                    continue
                taken.add(key)
                chosen.append(e)
                progressed = True
                break
        if not progressed:
            break
    return chosen, {"population": len(eps), "sampled": len(chosen), "seed": int(seed)}


# ======================================================================== the packets
RACKET_C = (60, 220, 255)      # amber
CAND_C = [(80, 220, 120), (255, 170, 80), (200, 120, 255), (120, 200, 255),
          (180, 180, 100), (255, 120, 160)]
OTHER_C = (120, 120, 120)


def blind_packet(ep: dict) -> dict:
    """
    Exactly what the annotator may see.

    The candidate players are presented as LETTERS (A, B, C...), not as track ids and not
    in score order, so the packet cannot hint at a ranking. Frame and clip stay, because
    without them the episode cannot be found in the video.
    """
    return {
        "episode_id": ep["episode_id"],
        "clip": ep["clip"],
        "frame_index": ep["frame_index"],
        "question": MINING_RULE["question"],
        "answer_with": "the letter of the correct player, or one of the labels below",
        "candidate_letters": [c["letter"] for c in ep["candidates"]],
        "allowed_labels": list(LABELS),
    }


def draw(img, box, colour, thickness, label=None):
    x1, y1, x2, y2 = [int(round(v)) for v in box]
    cv2.rectangle(img, (x1, y1), (x2, y2), colour, thickness)
    if label:
        cv2.putText(img, label, (x1, max(16, y1 - 6)), cv2.FONT_HERSHEY_SIMPLEX,
                    0.7, colour, 2, cv2.LINE_AA)


def banner(lines, width, colour=(220, 235, 255)):
    b = np.zeros((26 * len(lines) + 14, width, 3), np.uint8)
    for i, t in enumerate(lines):
        cv2.putText(b, t, (10, 24 + 26 * i), cv2.FONT_HERSHEY_SIMPLEX, 0.55,
                    colour, 1, cv2.LINE_AA)
    return b


def crop_around(img, box, pad_px, out_w=900):
    x1, y1, x2, y2 = box
    cx, cy = (x1 + x2) / 2.0, (y1 + y2) / 2.0
    half = max(pad_px, (x2 - x1), (y2 - y1)) / 1.0
    X1 = int(max(0, cx - half)); X2 = int(min(img.shape[1], cx + half))
    Y1 = int(max(0, cy - half)); Y2 = int(min(img.shape[0], cy + half))
    if X2 - X1 < 8 or Y2 - Y1 < 8:
        return None
    c = img[Y1:Y2, X1:X2]
    s = out_w / max(c.shape[1], 1)
    return cv2.resize(c, (out_w, max(8, int(c.shape[0] * s))))


def render(ep, cap, out_dir) -> bool:
    """
    Two panels: the whole frame with every candidate lettered, and a zoom on the racket.

    The racket is drawn in amber and each candidate player in its own colour with its
    LETTER. Non-candidate tracked people are grey, so the annotator can see that a person
    was tracked but not offered - which is itself a labelling-relevant fact.
    """
    img = cap.read_frame(ep["frame_index"])
    if img is None:
        return False
    full = img.copy()
    for c in ep["candidates"]:
        draw(full, c["bbox"], CAND_C[c["index"] % len(CAND_C)], 3, c["letter"])
    for b in ep.get("other_player_boxes", []):
        draw(full, b, OTHER_C, 1)
    draw(full, ep["racket_bbox"], RACKET_C, 3, "RACKET")
    scale = 1100 / max(full.shape[1], 1)
    full = cv2.resize(full, (1100, max(8, int(full.shape[0] * scale))))

    zoom = crop_around(img.copy(), ep["racket_bbox"], pad_px=260, out_w=1100)
    if zoom is not None:
        z = img.copy()
        for c in ep["candidates"]:
            draw(z, c["bbox"], CAND_C[c["index"] % len(CAND_C)], 3, c["letter"])
        draw(z, ep["racket_bbox"], RACKET_C, 3, "RACKET")
        zoom = crop_around(z, ep["racket_bbox"], pad_px=260, out_w=1100)

    head = banner([
        f"{ep['episode_id']}   {ep['clip']}   frame {ep['frame_index']}",
        "AMBER = the racket detection.  Coloured boxes = candidate players (A, B, C...).",
        "Grey = tracked people who are NOT candidates.",
        "Q: which candidate letter, if any, is the correct associated player?",
        "   answer: a letter  |  AMBIGUOUS  |  NO_VALID_PLAYER",
    ], 1100)
    parts = [head, full] + ([zoom] if zoom is not None else [])
    cv2.imwrite(os.path.join(out_dir, "sheet.jpg"), np.vstack(parts),
                [cv2.IMWRITE_JPEG_QUALITY, 84])
    return True


class Cap:
    """Frame access for one clip, seeking only when it has to."""

    def __init__(self, path, start_sec):
        self.cap = cv2.VideoCapture(path)
        self.fps = self.cap.get(cv2.CAP_PROP_FPS) or 30.0
        self.start = start_sec
        self._pos = None

    def read_frame(self, idx):
        if self._pos != idx:
            self.cap.set(cv2.CAP_PROP_POS_FRAMES, int(idx))
        ok, f = self.cap.read()
        self._pos = idx + 1 if ok else None
        return f if ok else None

    def release(self):
        self.cap.release()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", type=int, default=90)
    ap.add_argument("--out-dir", default=BASE)
    a = ap.parse_args()
    for sub in ("candidates", "labels", "review_packets"):
        os.makedirs(os.path.join(a.out_dir, sub), exist_ok=True)

    all_eps, per_clip, missing = [], {}, []
    for name, path, start, desc in SOURCES:
        recs = load_capture(name)
        if recs is None:
            missing.append(name)
            continue
        eps = mine_clip(name, recs)
        for e in eps:
            e["strata"] = strata(e)
        per_clip[name] = {"description": desc, "frames": len(recs),
                          "racket_detections": len(eps),
                          "with_at_least_one_candidate":
                              sum(1 for e in eps if e["candidates"])}
        all_eps.extend(eps)
        print(f"  {name:18s} {len(recs):4d} frames  {len(eps):4d} racket detections  "
              f"{per_clip[name]['with_at_least_one_candidate']:4d} with a candidate",
              flush=True)

    # ---- STEP 8: is a video-level three-way split possible at all?
    by_clip = collections.Counter(e["clip"] for e in all_eps)
    usable = sorted([c for c, n in by_clip.items() if n >= 10])
    feasibility = {
        "mining_rule": MINING_RULE,
        "sources_missing_capture": missing,
        "racket_detections_by_clip": {k: int(v) for k, v in sorted(by_clip.items())},
        "clips_with_at_least_10": usable,
        "video_level_three_way_split_possible": len(usable) >= 3,
        "note": "the split is by SOURCE VIDEO. Frames from one clip are never divided "
                "across splits: consecutive frames of the same rally are near-duplicates "
                "and splitting them randomly would measure memorisation.",
        "per_clip": per_clip,
        "stratum_histogram": {ax: dict(collections.Counter(
            e["strata"][ax] for e in all_eps).most_common()) for ax in AXES},
    }
    with open(os.path.join(a.out_dir, "candidates", "split_feasibility.json"), "w",
              encoding="utf-8") as f:
        json.dump(feasibility, f, indent=1)
    with open(os.path.join(a.out_dir, "candidates", "all_racket_candidates.json"), "w",
              encoding="utf-8") as f:
        json.dump({"n": len(all_eps), "mining_rule": MINING_RULE,
                   "episodes": all_eps}, f, indent=1)

    print(f"\n  racket detections mined : {len(all_eps)}")
    print(f"  by clip                 : {dict(sorted(by_clip.items()))}")
    print(f"  clips with >= 10        : {usable}")
    print(f"  VIDEO-LEVEL 3-WAY SPLIT : "
          f"{'POSSIBLE' if len(usable) >= 3 else 'IMPOSSIBLE'}")
    for ax in AXES:
        print(f"    {ax:22s} {feasibility['stratum_histogram'][ax]}")

    # ---- ZERO-CANDIDATE DETECTIONS ARE HANDLED ANALYTICALLY, NOT BY EYE.
    #
    # A racket with no candidate player inside the 3.0-height mining gate has exactly one
    # possible answer - NO_VALID_PLAYER - because there is no player to choose. Asking a
    # reviewer to look at it establishes nothing.
    #
    # Excluding them from the PACKETS also fixes a real sampling distortion: the
    # rarity-first stratified sampler treats "0 candidates" as a rare cell and takes rare
    # cells first, so it drew 14 of the 20 such detections into an 84-episode sample -
    # over-representing 0.7% of the population as 17% of the labels, which would have
    # skewed every aggregate rate computed from it. They are counted here instead.
    zero = [e for e in all_eps if not e["candidates"]]
    labelled_pool = [e for e in all_eps if e["candidates"]]
    zero_summary = {
        "n": len(zero),
        "share_of_population": round(len(zero) / max(len(all_eps), 1), 5),
        "on_frames_with_zero_published_players": sum(
            1 for e in zero if e["n_players_in_frame"] == 0),
        "on_frames_where_every_player_is_beyond_the_gate": sum(
            1 for e in zero if e["n_players_in_frame"] > 0),
        "deterministic_label": "NO_VALID_PLAYER",
        "why_not_reviewed": "there is no candidate to choose between, so the label is "
                            "determined by the mining rule rather than by judgement",
        "by_clip": dict(collections.Counter(e["clip"] for e in zero)),
    }
    with open(os.path.join(a.out_dir, "candidates", "zero_candidate_detections.json"),
              "w", encoding="utf-8") as f:
        json.dump(zero_summary, f, indent=1)
    print(f"\n  zero-candidate detections (analytic NO_VALID_PLAYER): {len(zero)} "
          f"({zero_summary['share_of_population']:.2%}); "
          f"{zero_summary['on_frames_with_zero_published_players']} are on frames with "
          f"no published player at all")

    # ---- sample and render
    chosen, meta = sample_per_clip(labelled_pool, a.target)
    meta["zero_candidate_excluded_from_packets"] = zero_summary["n"]
    chosen.sort(key=lambda e: (e["clip"], e["frame_index"], e["racket_detection_id"]))
    caps, frozen = {}, []
    for n, e in enumerate(chosen, 1):
        e["episode_id"] = f"ra_{n:03d}"
        for k, c in enumerate(e["candidates"]):
            c["index"] = k
            c["letter"] = chr(ord("A") + k)
        frozen.append(e)
        if e["clip"] not in caps:
            src = next(s for s in SOURCES if s[0] == e["clip"])
            caps[e["clip"]] = Cap(src[1], src[2])
        d = os.path.join(a.out_dir, "review_packets", e["episode_id"])
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "packet.json"), "w", encoding="utf-8") as f:
            json.dump(assert_blind(blind_packet(e)), f, indent=1)
        ok = render(e, caps[e["clip"]], d)
        if not ok:
            print(f"  {e['episode_id']} FRAME UNREADABLE", flush=True)
    for c in caps.values():
        c.release()

    with open(os.path.join(a.out_dir, "labels", "episodes_frozen.json"), "w",
              encoding="utf-8") as f:
        json.dump({"n": len(frozen), "population": len(all_eps),
                   "sampling_rule": {"sampler": "sample_balanced", "axes": list(AXES),
                                     "never_selects_by": ["model score", "predicted "
                                                          "class", "gap rank"],
                                     **meta},
                   "episodes": frozen}, f, indent=1)
    print(f"\n  {len(frozen)} of {len(all_eps)} episodes frozen  {meta}")


if __name__ == "__main__":
    main()
