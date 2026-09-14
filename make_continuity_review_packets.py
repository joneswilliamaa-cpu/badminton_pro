"""
STEP 4 - blind manual review packets, one per sampled episode.

    python make_continuity_review_packets.py

Each packet is a directory under review_packets/episode_NNN/ containing

    packet.json    the blind episode definition (Episode.blind() - no model fields)
    sheet.jpg      PASS 1: 30 frames before the old track dies, the death frame, the gap,
                   the new track's birth, 30 frames after
    crops.jpg      PASS 1: the old track's last box and the new track's first box blown
                   up side by side - the single most informative picture for "same
                   physical player?"
    context.jpg    PASS 2: a wider, denser temporal strip with every other player drawn,
                   for the episodes pass 1 could not settle

WHAT IS DELIBERATELY ABSENT
    No fragmentation score, no classification, no confidence, no threshold, no stratum.
    The annotator is blind to every model quantity, which is the only way the resulting
    labels can be used to judge the model. `assert_blind()` enforces it and a test pins
    it.

WHAT IS DELIBERATELY PRESENT
    The dashed white box is the tracker's own Kalman forward prediction of where the old
    track should have been. STEP 4 requires it, and it is tracker state rather than the
    classifier's verdict - it shows the annotator the same physical situation the
    classifier faces without telling them what the classifier concluded.
"""
from __future__ import annotations

import argparse
import json
import os

import cv2
import numpy as np

from player_tracking.continuity_groundtruth import Episode
from player_tracking.schemas import to_jsonable

HERE = os.path.dirname(os.path.abspath(__file__))

OLD_C = (0, 190, 255)        # amber
NEW_C = (255, 200, 60)       # cyan
PRED_C = (255, 255, 255)     # dashed white
OTHER_C = (130, 130, 130)    # grey

BANNED = ("fragmentation_score", "classification", "confidence", "score_margin",
          "components", "temporal_score", "position_score", "motion_score",
          "scale_score", "court_score", "threshold", "prediction", "strata",
          "geometry", "predicted_bbox", "prediction_distance_px")


def assert_blind(packet: dict):
    """STEP 8 - the packet must not carry a single model quantity."""
    blob = json.dumps(packet).lower()
    for b in BANNED:
        if b in blob:
            raise AssertionError(f"review packet leaks model field '{b}': {packet}")
    return packet


def dashed(img, bbox, colour, dash=10):
    x1, y1, x2, y2 = [int(round(v)) for v in bbox]
    for x in range(x1, x2, dash * 2):
        cv2.line(img, (x, y1), (min(x + dash, x2), y1), colour, 2)
        cv2.line(img, (x, y2), (min(x + dash, x2), y2), colour, 2)
    for y in range(y1, y2, dash * 2):
        cv2.line(img, (x1, y), (x1, min(y + dash, y2)), colour, 2)
        cv2.line(img, (x2, y), (x2, min(y + dash, y2)), colour, 2)


def draw_panel(frame, players, old_id, new_id, pred_bbox, title, court_valid,
               is_cut, scale_to=(640, 360)):
    img = frame.copy()
    for p in players:
        tid = int(p["track_id"])
        col = OLD_C if tid == old_id else NEW_C if tid == new_id else OTHER_C
        th = 3 if tid in (old_id, new_id) else 1
        x1, y1, x2, y2 = [int(round(v)) for v in p["bbox_xyxy"]]
        cv2.rectangle(img, (x1, y1), (x2, y2), col, th)
        src = (p.get("detection_source") or "")[:4]
        dc = p.get("detector_confidence")
        lab = f"T{tid} {src}" + (f" {dc:.2f}" if dc is not None else "")
        cv2.putText(img, lab, (x1, max(14, y1 - 5)), cv2.FONT_HERSHEY_SIMPLEX,
                    0.5 if tid in (old_id, new_id) else 0.4, col,
                    2 if tid in (old_id, new_id) else 1, cv2.LINE_AA)
    if pred_bbox:
        dashed(img, pred_bbox, PRED_C)
        cv2.putText(img, "predicted old", (int(pred_bbox[0]),
                    min(img.shape[0] - 6, int(pred_bbox[3]) + 18)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.45, PRED_C, 1, cv2.LINE_AA)
    img = cv2.resize(img, scale_to)
    cv2.rectangle(img, (0, 0), (scale_to[0], 24), (0, 0, 0), -1)
    tag = title
    if not court_valid:
        tag += "  [court INVALID]"
    if is_cut:
        tag += "  [SHOT CUT]"
    cv2.putText(img, tag, (6, 17), cv2.FONT_HERSHEY_SIMPLEX, 0.45,
                (255, 255, 255), 1, cv2.LINE_AA)
    return img


def grid(tiles, cols, w, h):
    rows = (len(tiles) + cols - 1) // cols
    sheet = np.zeros((h * rows, w * cols, 3), np.uint8)
    for i, t in enumerate(tiles):
        sheet[h * (i // cols):h * (i // cols + 1), w * (i % cols):w * (i % cols + 1)] = t
    return sheet


def banner(lines, width, colour=(210, 230, 255)):
    b = np.zeros((24 * len(lines) + 12, width, 3), np.uint8)
    for i, t in enumerate(lines):
        cv2.putText(b, t, (10, 22 + 24 * i), cv2.FONT_HERSHEY_SIMPLEX, 0.52,
                    colour, 1, cv2.LINE_AA)
    return b


def crop_box(frame, bbox, out_h=340, pad=0.35):
    x1, y1, x2, y2 = bbox
    w, h = x2 - x1, y2 - y1
    cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
    half_w, half_h = w * (1 + pad) / 2, h * (1 + pad) / 2
    X1 = int(max(0, cx - half_w)); X2 = int(min(frame.shape[1], cx + half_w))
    Y1 = int(max(0, cy - half_h)); Y2 = int(min(frame.shape[0], cy + half_h))
    if X2 - X1 < 4 or Y2 - Y1 < 4:
        return np.zeros((out_h, out_h // 2, 3), np.uint8)
    c = frame[Y1:Y2, X1:X2]
    s = out_h / c.shape[0]
    return cv2.resize(c, (max(4, int(c.shape[1] * s)), out_h))


class Segment:
    def __init__(self, out_dir, tag):
        base = os.path.join(out_dir, "candidates", "segments")
        self.meta = json.load(open(os.path.join(base, f"{tag}_episodes.json"),
                                   encoding="utf-8"))
        fr = json.load(open(os.path.join(base, f"{tag}_frames.json"), encoding="utf-8"))
        self.frames = {int(f["frame_index"]): f for f in fr["frames"]}
        self.cuts = set(int(x) for x in self.meta["shot_boundaries"])
        self.cap = cv2.VideoCapture(self.meta["video"])
        self._pos = None

    def read(self, idx):
        if self._pos != idx:
            self.cap.set(cv2.CAP_PROP_POS_FRAMES, int(idx))
        ok, f = self.cap.read()
        self._pos = idx + 1 if ok else None
        return f if ok else None

    def players(self, idx):
        return (self.frames.get(idx) or {}).get("players", [])

    def court_valid(self, idx):
        return bool((self.frames.get(idx) or {}).get("court_valid", False))


def build(ep: Episode, seg: Segment, d: str, pred_bbox):
    oe, ns = ep.old_track_end, ep.new_track_start
    gap_mid = (oe + ns) // 2
    picks = [(oe - 30, "old track -30"), (oe - 15, "old track -15"),
             (oe, "OLD TRACK T%d ENDS" % ep.old_track_id),
             (gap_mid, "gap (no track)"),
             (ns, "NEW TRACK T%d STARTS" % ep.new_track_id),
             (ns + 15, "new track +15"), (ns + 30, "new track +30")]

    tiles = []
    for fi, lab in picks:
        f = seg.read(fi)
        if f is None:
            continue
        tiles.append(draw_panel(
            f, seg.players(fi), ep.old_track_id, ep.new_track_id,
            pred_bbox if fi >= oe else None, f"f{fi}  {lab}",
            seg.court_valid(fi), fi in seg.cuts))
    if len(tiles) < 3:
        return False
    sheet = grid(tiles, 4, 640, 360)
    head = banner([
        f"{ep.episode_id}   {ep.video_id} / {ep.segment_id}   shot {ep.shot_id}",
        f"OLD track {ep.old_track_id} (amber, frames {ep.old_track_start}-{oe})   ->   "
        f"NEW track {ep.new_track_id} (cyan, frames {ns}-{ep.new_track_end})",
        f"temporal gap {ep.gap_frames} frames    "
        "dashed white = tracker's predicted position of the OLD track",
        "QUESTION: are the old track and the new track the SAME PHYSICAL PLAYER?   "
        "SAME_PLAYER / DIFFERENT_PLAYER / UNCERTAIN",
    ], sheet.shape[1])
    cv2.imwrite(os.path.join(d, "sheet.jpg"), np.vstack([head, sheet]),
                [cv2.IMWRITE_JPEG_QUALITY, 88])

    # ---- appearance comparison: the old track's last box vs the new track's first box
    fo, fn = seg.read(oe), seg.read(ns)
    if fo is not None and fn is not None:
        ob = ep.geometry.get("old_end_bbox")
        nb = ep.geometry.get("new_start_bbox")
        if ob and nb:
            a, b = crop_box(fo, ob), crop_box(fn, nb)
            pad = np.zeros((340, 24, 3), np.uint8)
            strip = np.hstack([a, pad, b])
            lab = banner([f"{ep.episode_id}    LEFT = OLD track {ep.old_track_id} at "
                          f"f{oe}      RIGHT = NEW track {ep.new_track_id} at f{ns}",
                          "same shirt / shorts / build / racket hand?  "
                          "(crops are scaled to equal height - ignore size)"],
                         strip.shape[1])
            cv2.imwrite(os.path.join(d, "crops.jpg"), np.vstack([lab, strip]),
                        [cv2.IMWRITE_JPEG_QUALITY, 92])
    return True


def build_context(ep: Episode, seg: Segment, d: str, pred_bbox):
    """PASS 2 - denser strip so a verdict can be revisited with more temporal context."""
    oe, ns = ep.old_track_end, ep.new_track_start
    picks = ([(oe - 60, "-60"), (oe - 40, "-40"), (oe - 20, "-20"), (oe, "OLD ENDS")]
             + [(oe + k, f"gap +{k}") for k in (2, 5) if oe + k < ns]
             + [(ns, "NEW STARTS"), (ns + 10, "+10"), (ns + 25, "+25"),
                (ns + 45, "+45"), (ns + 60, "+60")])
    tiles = []
    for fi, lab in picks:
        f = seg.read(fi)
        if f is None:
            continue
        tiles.append(draw_panel(f, seg.players(fi), ep.old_track_id, ep.new_track_id,
                                pred_bbox if fi >= oe else None, f"f{fi} {lab}",
                                seg.court_valid(fi), fi in seg.cuts,
                                scale_to=(512, 288)))
    if not tiles:
        return
    sheet = grid(tiles, 5, 512, 288)
    head = banner([f"{ep.episode_id}  PASS 2 CONTEXT   old T{ep.old_track_id} -> "
                   f"new T{ep.new_track_id}   gap {ep.gap_frames} frames",
                   "grey = other tracked people.  same physical player?"],
                  sheet.shape[1])
    cv2.imwrite(os.path.join(d, "context.jpg"), np.vstack([head, sheet]),
                [cv2.IMWRITE_JPEG_QUALITY, 86])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir",
                    default=os.path.join(HERE, "outputs", "identity_ground_truth"))
    ap.add_argument("--context", action="store_true",
                    help="also render the pass-2 context sheets")
    ap.add_argument("--only", default=None, help="comma-separated episode_ids")
    a = ap.parse_args()

    src = json.load(open(os.path.join(a.out_dir, "candidates",
                                      "sampled_candidates.json"), encoding="utf-8"))
    eps = [Episode(**e) for e in src["episodes"]]
    # stable global numbering: video, then segment, then first frame of the episode
    eps.sort(key=lambda e: (e.video_id, e.segment_id, e.old_track_end, e.new_track_start))
    frozen = []
    segs = {}
    want = None if not a.only else set(a.only.split(","))

    for i, ep in enumerate(eps, 1):
        source_id = ep.episode_id
        ep.episode_id = f"episode_{i:03d}"
        frozen.append({**ep.to_dict(), "source_episode_id": source_id})
        if want is not None and ep.episode_id not in want:
            continue
        if ep.segment_id not in segs:
            segs[ep.segment_id] = Segment(a.out_dir, ep.segment_id)
        seg = segs[ep.segment_id]
        d = os.path.join(a.out_dir, "review_packets", ep.episode_id)
        os.makedirs(d, exist_ok=True)
        packet = assert_blind(ep.blind())
        with open(os.path.join(d, "packet.json"), "w", encoding="utf-8") as f:
            json.dump(to_jsonable(packet), f, indent=1)
        pred = ep.geometry.get("predicted_bbox")
        ok = build(ep, seg, d, pred)
        if a.context:
            build_context(ep, seg, d, pred)
        print(f"  {ep.episode_id}  {ep.video_id}/{ep.segment_id}  "
              f"T{ep.old_track_id}->T{ep.new_track_id}  gap {ep.gap_frames}"
              + ("" if ok else "   (INCOMPLETE - frames unreadable)"), flush=True)

    for s in segs.values():
        s.cap.release()

    os.makedirs(os.path.join(a.out_dir, "labels"), exist_ok=True)
    with open(os.path.join(a.out_dir, "labels", "episodes_frozen.json"), "w",
              encoding="utf-8") as f:
        json.dump(to_jsonable({
            "n": len(frozen),
            "note": "canonical episode list. episode_id is assigned here and is stable; "
                    "the join key to model output is "
                    "(video_id, segment_id, old_track_id, new_track_id).",
            "episodes": frozen}), f, indent=1)
    print(f"\n{len(frozen)} episodes frozen -> labels/episodes_frozen.json")


if __name__ == "__main__":
    main()
