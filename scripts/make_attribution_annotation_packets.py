"""
BLIND annotation packets for independent attribution review.

    python scripts/make_attribution_annotation_packets.py --quotas '{"MODEL_ATTRIBUTED":..}'

A packet contains the evidence a reviewer needs to judge a physical event, and nothing
that carries the model's opinion about it. `assert_blind_packet` checks the packet against
the pristine allowed-information specification AND scans the rendered caption text; both
run before a packet is written, and both raise.
"""
from __future__ import annotations

import argparse
import collections
import glob
import json
import os
import sys
from typing import Dict, List

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from src.eval import attribution_footage as F                            # noqa: E402
from src.eval import attribution_ground_truth as G                       # noqa: E402
from scripts.audit_attribution_footage import REGISTRY_PATH              # noqa: E402
from scripts.mine_attribution_events import CAPTURE, OUT as MINE_OUT     # noqa: E402

OUT = os.path.join(HERE, "outputs", "attribution_independent")
PACKETS = os.path.join(OUT, "reviewer_packets")
SHEETS = os.path.join(OUT, "review_sheets")

QUESTIONS = [
    "Q1 PLAYER-RACKET: is the racket marked with the subject number held by the same "
    "person as the lettered box it sits nearest, a different lettered person, nobody at "
    "all, or can you not tell? Answer SAME_PLAYER with the letter, DIFFERENT_PLAYER with "
    "the letter, NO_ASSOCIATION, AMBIGUOUS or UNAVAILABLE.",
    "Q2 CONTACT: in this window does the shuttle strike a racket? If it does, which "
    "lettered player made the strike? Answer PLAYER_A, PLAYER_B, OTHER_PLAYER, "
    "NO_PLAYER_ATTRIBUTABLE, AMBIGUOUS or NO_CONTACT.",
    "Q3 If you abstained on either question, say in one line what you could not see.",
]
INSTRUCTIONS = (
    "Judge only what the images show. Orange boxes are people, lettered A, B, C... from "
    "left to right. Green and grey boxes are racket candidates, numbered #1, #2... from "
    "left to right; the subject number is printed in the caption. A red box is a shuttle "
    "candidate. A box may be wrong: an object that is not a racket, or a racket nobody is "
    "holding, is a correct answer, not a failure of the question. Abstain rather than "
    "guess, and say why.")


def _chip(img, text, org, colour, scale, thick):
    import cv2
    (w, h), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, scale, thick)
    x, y = int(org[0]), int(max(h + 6, org[1]))
    cv2.rectangle(img, (x - 3, y - h - 6), (x + w + 5, y + 5), (20, 20, 20), -1)
    cv2.putText(img, text, (x, y), cv2.FONT_HERSHEY_SIMPLEX, scale, colour, thick,
                cv2.LINE_AA)


def _draw(frame, players, rackets, shuttle, subject):
    import cv2
    img = frame.copy()
    s = max(0.9, img.shape[1] / 1400.0)
    t = max(2, int(round(s * 2)))
    order = sorted(range(len(players)),
                   key=lambda i: (players[i]["bbox"][0] + players[i]["bbox"][2],
                                  players[i]["bbox"][1]))
    letters = {}
    for rank, i in enumerate(order):
        x1, y1, x2, y2 = [int(v) for v in players[i]["bbox"]]
        letters[i] = chr(ord("A") + rank)
        cv2.rectangle(img, (x1, y1), (x2, y2), (60, 170, 255), t)
        _chip(img, letters[i], (x1 + 4, y1 + int(32 * s)), (60, 170, 255), s, t)
    rorder = sorted(range(len(rackets)),
                    key=lambda j: (rackets[j]["bbox"][0] + rackets[j]["bbox"][2],
                                   rackets[j]["bbox"][1]))
    numbers = {}
    for rank, j in enumerate(rorder):
        x1, y1, x2, y2 = [int(v) for v in rackets[j]["bbox"]]
        numbers[j] = rank + 1
        col = (60, 240, 60) if j == subject else (180, 180, 180)
        cv2.rectangle(img, (x1, y1), (x2, y2), col, t)
        _chip(img, f"#{rank + 1}", (x1, y1 - 4), col, s, t)
    if shuttle and shuttle.get("bbox"):
        x1, y1, x2, y2 = [int(v) for v in shuttle["bbox"]]
        cv2.rectangle(img, (x1 - 5, y1 - 5), (x2 + 5, y2 + 5), (60, 90, 255), t)
        _chip(img, "S", (x1 - 6, y1 - 8), (60, 90, 255), s, t)
    return img, letters, numbers


def _zoom(img, box, w, h, min_half):
    import cv2
    H, W = img.shape[:2]
    x1, y1, x2, y2 = box
    cx, cy = (x1 + x2) / 2.0, (y1 + y2) / 2.0
    half = max(max(x2 - x1, y2 - y1) * 2.25, float(min_half))
    ar = w / float(h)
    a, b = int(max(0, cx - half * ar)), int(max(0, cy - half))
    c, d = int(min(W, cx + half * ar)), int(min(H, cy + half))
    crop = img[b:d, a:c]
    return cv2.resize(crop if crop.size else img, (w, h), interpolation=cv2.INTER_CUBIC)


def main() -> int:
    import cv2
    ap = argparse.ArgumentParser()
    ap.add_argument("--quotas", required=True)
    ap.add_argument("--per-sheet", type=int, default=4)
    a = ap.parse_args()
    quotas = json.loads(a.quotas)

    reg = G.read_json(REGISTRY_PATH)
    groups = G.read_json(os.path.join(HERE, "ATTRIBUTION_EVENT_GROUPS.json"))
    if not groups:
        raise F.FootageError("run mine_attribution_events --mine first")
    ctx = groups["corpus_constants"]["context_frames"]["value"]

    chosen: List[dict] = []
    for stratum in G.STRATA:
        pool = sorted((e for e in groups["events"] if e["sampling_stratum"] == stratum),
                      key=lambda e: G.canonical_digest(e["event_id"]))
        chosen += pool[:int(quotas.get(stratum, 0))]
    chosen.sort(key=lambda e: (e["clip_id"], e["temporal_start"]))

    os.makedirs(PACKETS, exist_ok=True)
    os.makedirs(SHEETS, exist_ok=True)
    packets: List[dict] = []
    skipped: List[dict] = []
    by_clip: Dict[str, List[dict]] = collections.defaultdict(list)
    for e in chosen:
        by_clip[e["clip_id"]].append(e)

    for cid in sorted(by_clip):
        rows = {}
        want = set()
        for e in by_clip[cid]:
            want |= {e["peak_frame"], e["peak_frame"] - ctx, e["peak_frame"] + ctx}
        with open(os.path.join(CAPTURE, f"{cid}.jsonl"), encoding="utf-8") as f:
            for line in f:
                r = json.loads(line)
                if int(r["frame_index"]) in want:
                    rows[int(r["frame_index"])] = r
        cap = cv2.VideoCapture(reg["videos"][cid]["path"])
        for e in sorted(by_clip[cid], key=lambda x: x["peak_frame"]):
            rec = rows.get(e["peak_frame"])
            if rec is None:
                continue
            target = int(e["peak_frame"])
            cap.set(cv2.CAP_PROP_POS_FRAMES, target)
            ok, frame = cap.read()
            landed = int(cap.get(cv2.CAP_PROP_POS_FRAMES)) - 1
            if not ok:
                # These clips carry variable frame rates and unreliable frame counts, so
                # the last frame or two can be unreadable. That is a MISSING PACKET, not a
                # wrong one: it is recorded and skipped rather than silently substituted.
                skipped.append({"event_id": e["event_id"], "clip_id": cid,
                                "frame": target, "reason": "frame unreadable"})
                continue
            if abs(landed - target) > 1:
                # A wrong frame IS fatal. A packet drawn on footage nobody asked for is a
                # mislabel waiting to happen, and this exact bug already produced one
                # confident, entirely false finding earlier in this project.
                raise F.FootageError(
                    f"{cid}: asked for frame {target}, decoder landed on {landed}")
            players, rackets = rec.get("players") or [], rec.get("rackets") or []
            subject = e.get("peak_racket_index")
            if subject is None or subject >= len(rackets):
                continue
            annotated, letters, numbers = _draw(frame, players, rackets,
                                                rec.get("shuttle"), subject)
            heights = sorted(float(p["bbox"][3]) - float(p["bbox"][1]) for p in players
                             if p.get("bbox")) or [160.0]
            left = cv2.resize(annotated, (900, 900), interpolation=cv2.INTER_AREA)
            right = _zoom(annotated, [int(v) for v in rackets[subject]["bbox"]], 700, 900,
                          0.75 * heights[len(heights) // 2])
            sheet = cv2.hconcat([left, right])
            caption = f"{e['event_id']}   racket #{numbers.get(subject)}"
            _chip(sheet, caption, (12, 30), (255, 255, 255), 0.8, 2)
            d = os.path.join(PACKETS, e["event_id"])
            os.makedirs(d, exist_ok=True)
            img_path = os.path.join(d, "sheet.jpg")
            cv2.imwrite(img_path, sheet, [int(cv2.IMWRITE_JPEG_QUALITY), 92])
            packet = {
                "packet_id": e["event_id"], "event_id": e["event_id"], "video_id": cid,
                "frame_start": e["temporal_start"], "frame_peak": e["peak_frame"],
                "frame_end": e["temporal_end"],
                "player_letters": sorted(letters.values()),
                "racket_numbers": sorted(numbers.values()),
                "subject_racket_number": numbers.get(subject),
                "images": {"sheet": os.path.relpath(img_path, HERE)},
                "questions": QUESTIONS, "instructions": INSTRUCTIONS,
                "label_vocabulary": {
                    "player_racket": list(F.PLAYER_RACKET_LABELS),
                    "contact_event": list(F.CONTACT_EVENT_LABELS)},
                "schema_version": G.SCHEMA_VERSION,
            }
            packet["packet_digest"] = G.canonical_digest(packet)
            packet["render_digest"] = G.digest_file(img_path)
            blind = F.assert_blind_packet(packet, caption + INSTRUCTIONS
                                          + " ".join(QUESTIONS))
            packet["blindness_status"] = blind["blindness_status"]
            G.write_json(os.path.join(d, "reviewer_packet.json"), packet)
            packets.append({**packet, "_stratum": e["sampling_stratum"],
                            "_letter_to_track": {letters[i]: players[i]["local_track_id"]
                                                 for i in sorted(letters)},
                            "_player_track_id": e["player_track_id"],
                            "_session_id": e.get("session_id")})
        cap.release()

    for s in range(0, len(packets), a.per_sheet):
        cells = []
        for p in packets[s:s + a.per_sheet]:
            img = cv2.imread(os.path.join(HERE, p["images"]["sheet"]))
            if img is not None:
                cells.append(img)
        while len(cells) < a.per_sheet and cells:
            cells.append(cells[-1] * 0)
        if cells:
            grid = cv2.vconcat([cv2.hconcat(cells[:2]), cv2.hconcat(cells[2:4])])
            cv2.imwrite(os.path.join(SHEETS, f"sheet_{s // a.per_sheet + 1:03d}.jpg"),
                        grid, [int(cv2.IMWRITE_JPEG_QUALITY), 92])

    doc = {"manifest_version": G.MANIFEST_VERSION,
           "declared_quotas": quotas,
           "quota_rule": "declared on the command line before any packet was opened; "
                         "order inside a stratum is the SHA-256 of the event id",
           "packets": packets, "packet_count": len(packets),
           "packets_per_clip": dict(sorted(collections.Counter(
               p["video_id"] for p in packets).items())),
           "packets_per_session": dict(sorted(collections.Counter(
               p["_session_id"] for p in packets).items())),
           "packets_per_stratum": dict(sorted(collections.Counter(
               p["_stratum"] for p in packets).items())),
           "skipped_packets": skipped,
           "all_blind": all(p["blindness_status"] == "BLIND" for p in packets),
           "blindness_spec": list(F.ALLOWED_PACKET_FIELDS),
           "sheets": sorted(os.path.basename(x)
                            for x in glob.glob(os.path.join(SHEETS, "*.jpg"))),
           "built_at_local_time": F.now_local()}
    G.write_json(os.path.join(OUT, "packet_manifest.json"), doc)
    print(f"-> outputs/attribution_independent/packet_manifest.json")
    print(f"  packets {len(packets)}  blind {doc['all_blind']}  "
          f"{json.dumps(doc['packets_per_stratum'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
