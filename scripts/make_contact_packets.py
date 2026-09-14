"""
STEP 10: build a BLIND contact-candidate review dataset.

WHY THIS EXISTS
    There is no contact/hit ground truth in this repository, so contact precision and recall
    are unmeasurable today. This script builds the artefact that would make them measurable:
    temporal review packets that a human can label CONTACT / NO_CONTACT / AMBIGUOUS /
    UNCERTAIN without being able to see what the model thought.

WHAT IS HIDDEN FROM A PACKET, AND WHY EACH ONE MATTERS
    status              a reviewer shown HIGH_EVIDENCE is no longer an independent reviewer
    score               same, with a number attached
    every feature value direction change, speed change, gap, containment, relative motion
    thresholds          the operating point is not in the packet at all
    reasons             they name the rule that fired
    event_id            derived from the event frame, and would let packets be joined to the
                        model output before labelling
    the sampling stratum whether a packet came from a model POSITIVE or a model NEGATIVE is
                        the single biggest leak available, so it lives in a SEPARATE key file
                        that the packets do not reference
    the ordering        packet ids are assigned after a deterministic SHUFFLE, so position in
                        the set carries no information about rank, score or stratum

NEGATIVES ARE SAMPLED DELIBERATELY, AND THIS IS NOT OPTIONAL
    A packet set built only from model positives can measure precision and NEVER recall: a
    contact the policy missed is not in the set to be found. So near-racket windows the policy
    did NOT flag are sampled as well, and the two strata are mixed and shuffled together. The
    reviewer cannot tell them apart; the key file can.

WHAT THIS SCRIPT DOES NOT DO
    It does not label anything. The label fields ship EMPTY. The agent that wrote this code
    built the model being reviewed and is therefore not an independent reviewer, and
    labelling a contact from a rendered sheet is a genuinely hard perceptual task. Filling
    these in from the same process that produced the candidates would manufacture agreement,
    not measure it.

    python scripts/make_contact_packets.py
    python scripts/make_contact_packets.py --render      # also draw blind contact sheets
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import sys
from typing import Dict, List, Optional, Sequence

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from src.components import contact_detection as CD                      # noqa: E402
from src.components.contact_detection import (ContactPolicy,             # noqa: E402
                                              extract_window_features)
from scripts.contact_measure import (SPLIT, clip_observations, load_clip,  # noqa: E402
                                     load_manifest, run_generator)

OUT = os.path.join(HERE, "outputs", "contact_detection")
PACKETS = os.path.join(OUT, "review_packets")
KEYS = os.path.join(OUT, "keys")
SHEETS = os.path.join(OUT, "review_sheets")
MODEL_PATH = os.path.join(HERE, "CONTACT_DETECTION_MODEL.json")

# The temporal context a reviewer sees, in PROCESSED frames each side of the frame in
# question. Deliberately WIDER than the decision window (3 + 1 + 3): a reviewer judging
# whether the shuttle changed direction needs to see the flight before and after the window
# the policy used, not just the window itself.
CONTEXT_FRAMES = 12

# Deterministic shuffle. A fixed seed means the packet set is reproducible; the shuffle means
# packet order carries no information about score, rank or stratum.
SHUFFLE_SEED = 20260826

LABELS = ("CONTACT", "NO_CONTACT", "AMBIGUOUS", "UNCERTAIN")


def locked_config() -> dict:
    with open(MODEL_PATH, encoding="utf-8") as f:
        return dict(json.load(f)["selected_config"])


def _bbox(b) -> Optional[List[float]]:
    return None if b is None else [round(float(v), 2) for v in b]


def candidate_and_negative_frames(obs, wh, cfg) -> Dict[str, List[int]]:
    """
    Every window the policy flagged, and every near-racket window it did not.

    The negative stratum is restricted to windows where PROXIMITY WAS SATISFIED - the shuttle
    really was at a racket - because a window with no racket anywhere near the shuttle is not a
    plausible missed contact and would only pad the set with easy negatives that inflate any
    accuracy number computed from it later.
    """
    pol = ContactPolicy(cfg)
    pre, post = int(pol.pre_frames), int(pol.post_frames)
    need = pre + 1 + post
    flagged, near_miss = [], []
    for start in range(0, max(0, len(obs) - need + 1)):
        win = list(obs[start:start + need])
        if len({o.shot_id for o in win}) != 1:
            continue
        f = extract_window_features(win, pre, wh, pre, post,
                                    int(pol.max_gap_frames),
                                    int(pol.proximity_window_frames))
        status, _reasons, _score = pol.decide(f)
        fi = int(win[pre].frame_index)
        if status in CD.CONTACT_EVENT_STATUSES:
            flagged.append(fi)
        elif (f.proximity_available and f.gap_over_racket_diagonal is not None
              and f.gap_over_racket_diagonal <= float(pol.proximity_threshold)):
            # near a racket, and the policy still said nothing. Exactly the population a
            # missed contact would hide in.
            near_miss.append(fi)
    return {"flagged": flagged, "near_miss": near_miss}


def thin(frames: Sequence[int], min_spacing: int) -> List[int]:
    """One representative per neighbourhood, so a single incident does not become 15 packets."""
    out: List[int] = []
    for fi in frames:
        if not out or (fi - out[-1]) >= min_spacing:
            out.append(fi)
    return out


def build_packet(clip: str, meta: dict, obs, centre_frame: int) -> dict:
    """
    One blind packet. Geometry and time only.

    The frame list is the reviewer's evidence: where the shuttle was on each frame, where every
    racket was, and which frames had no shuttle detection at all. `state` is included because a
    reviewer must be able to tell "the shuttle was not detected here" from "the shuttle was
    here" - hiding that would make the motion unreadable - but it is a DETECTOR fact, not a
    model verdict.
    """
    by_index = {o.frame_index: o for o in obs}
    lo, hi = centre_frame - CONTEXT_FRAMES, centre_frame + CONTEXT_FRAMES
    frames = []
    for fi in range(lo, hi + 1):
        o = by_index.get(fi)
        if o is None:
            continue
        frames.append({
            "frame_index": int(o.frame_index),
            "timestamp_s": round(float(o.timestamp), 4),
            "offset_from_centre": int(o.frame_index - centre_frame),
            "shuttle_detected": o.state == CD.OBS_DETECTED,
            "shuttle_state": o.state,
            "shuttle_bbox": _bbox(o.shuttle_bbox),
            "racket_bboxes": [_bbox(b) for b in o.racket_bboxes],
        })
    return {
        "clip": clip,
        "width": meta["width"], "height": meta["height"], "fps": meta["fps"],
        "coordinate_space": "SOURCE_VIDEO_PIXELS",
        "centre_frame_index": int(centre_frame),
        "centre_timestamp_s": round(by_index[centre_frame].timestamp, 4),
        "context_frames_each_side": CONTEXT_FRAMES,
        "frames": frames,
        "question": ("Watching the shuttle's motion across these frames, does a RACKET "
                     "CONTACT occur at the centre frame (offset 0), plus or minus one frame?"),
        "labels_allowed": list(LABELS),
        "instructions": [
            "Judge from the MOTION across the whole context, not from a single frame.",
            "A contact is a change in the shuttle's flight caused by a racket. A shuttle "
            "passing close to a racket without its flight changing is NO_CONTACT.",
            "If the shuttle box sits inside a racket box and moves WITH the racket for "
            "several frames, that is a detector artefact rather than a contact - the "
            "detector sometimes fires on a racket head. Label it NO_CONTACT.",
            "Use AMBIGUOUS when a contact may have occurred but the evidence does not "
            "settle it. Use UNCERTAIN when you cannot judge at all - for example the "
            "shuttle is not detected on the frames that matter.",
            "Do not guess to fill a label in.",
        ],
        # UNFILLED, deliberately. See the module docstring.
        "label": None,
        "reviewer": None,
        "pass_number": None,
        "reviewer_confidence": None,
        "reviewer_notes": None,
        "adjudication_status": "NOT_REVIEWED",
        "adjudicated_label": None,
        "adjudicator": None,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--per-clip-positives", type=int, default=8)
    ap.add_argument("--per-clip-negatives", type=int, default=8)
    ap.add_argument("--min-spacing", type=int, default=12,
                    help="frames between sampled centres, so one incident is one packet")
    ap.add_argument("--render", action="store_true",
                    help="also draw blind temporal contact sheets (needs the source videos)")
    a = ap.parse_args()

    locked = locked_config()
    cfg = dict(locked)
    cfg["enabled"] = True
    man = load_manifest()["per_clip"]
    split_of = {n: s for s, names in SPLIT.items() for n in names}

    rows = []
    per_clip = {}
    for clip in split_of:
        recs = load_clip(clip)
        wh = (man[clip]["width"], man[clip]["height"])
        obs = clip_observations(recs, wh)
        strata = candidate_and_negative_frames(obs, wh, cfg)
        pos = thin(strata["flagged"], a.min_spacing)[:a.per_clip_positives]
        neg = thin(strata["near_miss"], a.min_spacing)
        # DETERMINISTIC even spacing through the negative pool rather than the first N: taking
        # the first N would sample only the start of the clip.
        if len(neg) > a.per_clip_negatives and a.per_clip_negatives > 0:
            step = len(neg) / float(a.per_clip_negatives)
            neg = [neg[int(i * step)] for i in range(a.per_clip_negatives)]
        else:
            neg = neg[:a.per_clip_negatives]
        per_clip[clip] = {
            "split": split_of[clip],
            "description": man[clip]["description"],
            "resolution": f"{wh[0]}x{wh[1]}",
            "flagged_windows": len(strata["flagged"]),
            "near_miss_windows": len(strata["near_miss"]),
            "sampled_positives": len(pos),
            "sampled_negatives": len(neg),
        }
        for fi in pos:
            rows.append({"clip": clip, "centre": fi, "stratum": "MODEL_POSITIVE",
                         "obs": obs, "meta": man[clip]})
        for fi in neg:
            rows.append({"clip": clip, "centre": fi, "stratum": "MODEL_NEGATIVE_NEAR_RACKET",
                         "obs": obs, "meta": man[clip]})

    # ---- deterministic shuffle, THEN id assignment. Order carries no information.
    rng = random.Random(SHUFFLE_SEED)
    rng.shuffle(rows)

    os.makedirs(PACKETS, exist_ok=True)
    os.makedirs(KEYS, exist_ok=True)
    key_rows = []
    for i, r in enumerate(rows, start=1):
        pid = f"cp_{i:04d}"
        packet = build_packet(r["clip"], r["meta"], r["obs"], r["centre"])
        packet["packet_id"] = pid
        d = os.path.join(PACKETS, pid)
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "packet.json"), "w", encoding="utf-8") as f:
            json.dump(packet, f, indent=1)
        key_rows.append({"packet_id": pid, "clip": r["clip"],
                         "split": split_of[r["clip"]],
                         "centre_frame_index": r["centre"],
                         "sampling_stratum": r["stratum"]})

    key_doc = {
        "what_this_is": "the JOIN KEY between blind packets and the model's own output. It is "
                        "deliberately NOT inside any packet.",
        "why_it_is_separate": "sampling stratum is the largest available leak: a reviewer who "
                              "knew a packet came from a model positive would be scoring the "
                              "model's confidence, not the footage.",
        "do_not_open_before_labelling": True,
        "shuffle_seed": SHUFFLE_SEED,
        "packets": key_rows,
        "stratum_counts": {
            s: sum(1 for k in key_rows if k["sampling_stratum"] == s)
            for s in ("MODEL_POSITIVE", "MODEL_NEGATIVE_NEAR_RACKET")},
        "operating_point_used_to_sample": locked,
    }
    with open(os.path.join(KEYS, "packet_key.json"), "w", encoding="utf-8") as f:
        json.dump(key_doc, f, indent=1)

    index = {
        "contact_accuracy": "NOT_MEASURED",
        "contact_classification": "NOT_MEASURED",
        "labels_present": 0,
        "labels_allowed": list(LABELS),
        "packets": len(key_rows),
        "context_frames_each_side": CONTEXT_FRAMES,
        "min_spacing_frames": a.min_spacing,
        "shuffle_seed": SHUFFLE_SEED,
        "per_clip": per_clip,
        "stratum_counts": key_doc["stratum_counts"],
        "what_is_hidden_from_a_packet": [
            "status", "score", "every feature value", "thresholds", "reasons", "event_id",
            "sampling stratum", "ordering",
        ],
        "why_no_labels_are_filled_in": (
            "the process that produced these candidates also wrote this script, so it is not "
            "an independent reviewer. Labelling a contact from a rendered sheet is a hard "
            "perceptual task and self-labelling would manufacture agreement rather than "
            "measure it. The label, reviewer, pass_number, agreement and adjudication fields "
            "ship EMPTY."),
        "what_becomes_measurable_once_labelled": [
            "contact precision on the MODEL_POSITIVE stratum",
            "contact recall, using the MODEL_NEGATIVE_NEAR_RACKET stratum to find misses",
            "F1, with clip-level confidence intervals",
            "event timing error, against the labelled contact frame",
            "false event rate per minute",
            "inter-reviewer agreement and adjudication rate",
        ],
        "how_to_evaluate_without_bootstrapping_neighbouring_frames": (
            "packets are thinned to at least min_spacing frames apart and grouped by source "
            "clip. Confidence intervals must be computed over CLIPS, not over packets: "
            "neighbouring frames of one incident are not independent samples and bootstrapping "
            "them would report an interval several times too narrow."),
    }
    with open(os.path.join(PACKETS, "index.json"), "w", encoding="utf-8") as f:
        json.dump(index, f, indent=1)

    print(f"  packets           {len(key_rows)}")
    print(f"  strata            {key_doc['stratum_counts']}")
    print(f"  labels present    0  (deliberately - see index.json)")
    for clip, c in per_clip.items():
        print(f"  {clip:<18}{c['split']:<13}flagged {c['flagged_windows']:>4}  "
              f"near-miss {c['near_miss_windows']:>4}  "
              f"sampled {c['sampled_positives']}+{c['sampled_negatives']}")
    print(f"-> {PACKETS}")
    print(f"-> {os.path.join(KEYS, 'packet_key.json')}")

    if a.render:
        _render(key_rows, man)
    return 0


def _render(key_rows, man) -> None:
    """
    Blind temporal contact sheets: a strip of the context frames with the shuttle and rackets
    marked, and NOTHING that encodes a verdict.

    Needs the source videos. Skipped with a message when they are not present, rather than
    failing - the JSON packets are the artefact that matters and they carry the geometry.
    """
    import cv2
    os.makedirs(SHEETS, exist_ok=True)
    made = skipped = 0
    caps: Dict[str, object] = {}
    for k in key_rows:
        src = man[k["clip"]]["source"]
        if not os.path.exists(src):
            skipped += 1
            continue
        if k["clip"] not in caps:
            caps[k["clip"]] = cv2.VideoCapture(src)
        cap = caps[k["clip"]]
        with open(os.path.join(PACKETS, k["packet_id"], "packet.json"),
                  encoding="utf-8") as f:
            packet = json.load(f)
        # every 3rd frame of the context, so one sheet spans the whole motion
        chosen = [fr for fr in packet["frames"] if fr["offset_from_centre"] % 3 == 0]
        tiles = []
        for fr in chosen:
            cap.set(cv2.CAP_PROP_POS_FRAMES, fr["frame_index"])
            ok, img = cap.read()
            if not ok:
                continue
            for rb in fr["racket_bboxes"]:
                if rb:
                    cv2.rectangle(img, (int(rb[0]), int(rb[1])), (int(rb[2]), int(rb[3])),
                                  (0, 220, 255), 2)
            if fr["shuttle_bbox"]:
                sb = fr["shuttle_bbox"]
                cv2.rectangle(img, (int(sb[0]) - 8, int(sb[1]) - 8),
                              (int(sb[2]) + 8, int(sb[3]) + 8), (255, 0, 200), 2)
            # the centre frame is marked by POSITION and a neutral border, never by colour
            # that encodes a decision
            if fr["offset_from_centre"] == 0:
                cv2.rectangle(img, (2, 2), (img.shape[1] - 3, img.shape[0] - 3),
                              (255, 255, 255), 6)
            cv2.putText(img, f"{fr['offset_from_centre']:+d}", (12, 34),
                        cv2.FONT_HERSHEY_SIMPLEX, 1.0, (255, 255, 255), 2, cv2.LINE_AA)
            h = 220
            w = int(img.shape[1] * h / img.shape[0])
            tiles.append(cv2.resize(img, (w, h)))
        if not tiles:
            skipped += 1
            continue
        import numpy as np
        sheet = np.hstack(tiles)
        cv2.imwrite(os.path.join(SHEETS, f"{k['packet_id']}.jpg"), sheet,
                    [int(cv2.IMWRITE_JPEG_QUALITY), 88])
        made += 1
    for c in caps.values():
        c.release()
    print(f"  sheets            {made} written, {skipped} skipped (source unavailable)")
    print(f"-> {SHEETS}")


if __name__ == "__main__":
    sys.exit(main())
