"""
Read-only drawing of AI outputs onto a COPY of a decoded frame. Nothing drawn is a label: boxes
carry the tracker's own id (and the match-local slot a person mapped to it, if any); a
tracker-predicted box is drawn thin and marked "pred"; a pose point below the confidence floor is
not drawn. Missing data is reported by the caller, never drawn as if present.
"""
from __future__ import annotations

from typing import Any, Dict, Optional

SKELETON = ((5, 7), (7, 9), (6, 8), (8, 10), (5, 6), (5, 11), (6, 12), (11, 12), (11, 13),
            (13, 15), (12, 14), (14, 16), (0, 5), (0, 6))
POSE_CONFIDENCE_FLOOR = 0.3          # the project's existing keypoint-visibility convention
_PALETTE = ((66, 135, 245), (60, 180, 75), (245, 130, 48), (145, 30, 180), (240, 50, 230),
            (0, 200, 200), (210, 245, 60), (128, 128, 0))


def _colour(track_id: Optional[int]):
    if track_id is None:
        return (160, 160, 160)
    return _PALETTE[int(track_id) % len(_PALETTE)]


def draw(img, record: Optional[Dict[str, Any]], *, boxes: bool = True, pose: bool = True,
         shuttle: bool = True, slot_of_track: Optional[Dict[int, str]] = None,
         contact_marker: bool = False):
    import cv2
    out = img.copy()
    h, w = out.shape[:2]
    scale = max(0.4, min(w, h) / 900.0)
    if contact_marker:
        cv2.rectangle(out, (2, 2), (w - 3, h - 3), (0, 0, 255), max(2, int(4 * scale)))
    if not record:
        return out
    for p in record.get("players") or []:
        c = _colour(p.get("track_id"))
        x1, y1, x2, y2 = (int(round(v)) for v in p["bbox"])
        if boxes:
            predicted = p.get("provenance") == "predicted"
            cv2.rectangle(out, (x1, y1), (x2, y2), c, 1 if predicted else max(2, int(2 * scale)))
            tid = p.get("track_id")
            label = "T%s" % tid if tid is not None else "T?"
            slot = (slot_of_track or {}).get(tid) if tid is not None else None
            if slot:
                label = "%s (%s)" % (slot, label)
            if predicted:
                label += " pred"
            cv2.putText(out, label, (x1, max(12, y1 - 6)), cv2.FONT_HERSHEY_SIMPLEX,
                        0.5 * scale + 0.2, c, max(1, int(2 * scale)), cv2.LINE_AA)
        kps = p.get("keypoints")
        if pose and kps:
            for a, b in SKELETON:
                if kps[a][2] >= POSE_CONFIDENCE_FLOOR and kps[b][2] >= POSE_CONFIDENCE_FLOOR:
                    cv2.line(out, (int(kps[a][0]), int(kps[a][1])),
                             (int(kps[b][0]), int(kps[b][1])), c, max(1, int(2 * scale)),
                             cv2.LINE_AA)
            for x, y, conf in kps:
                if conf >= POSE_CONFIDENCE_FLOOR:
                    cv2.circle(out, (int(x), int(y)), max(2, int(3 * scale)), c, -1, cv2.LINE_AA)
    sh = record.get("shuttle")
    if shuttle and sh:
        x1, y1, x2, y2 = (int(round(v)) for v in sh["bbox"])
        cv2.rectangle(out, (x1 - 3, y1 - 3), (x2 + 3, y2 + 3), (0, 255, 255),
                      max(1, int(2 * scale)))
    return out


def to_rgb(img):
    return img[:, :, ::-1].copy()
