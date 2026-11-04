"""
A synthetic rally, as perception records in the project schema - for tests, the diagnostics and the
demo. It reads no video and no stored analysis: every value is generated here, so the contacts,
the hitters and the landing point are KNOWN, which is the only kind of ground truth this project may
use for the side-first attribution and landing layers (no real video is cleared for evaluation).

    from src.contact_events import synthetic_rally as SR
    w = SR.rally()                      # singles, sound court, three contacts, a settled landing
    w["records"], w["contacts"], w["landing"], w["frame_wh"]

THE GEOMETRY (the same behind-the-baseline camera every project court check assumes)
    The court quad is the far baseline at the top of the image and the near one at the bottom. The
    record homography maps IMAGE -> COURT METRES (perception_schema.make_court), origin at the
    FAR-left corner, y growing toward the near baseline. Track ids 1 and 3 play the far half
    (`top`), 2 and 4 the near half (`bottom`).

THE SHUTTLE
    A flight between two contacts is monotone in image-y, so a near contact is a local maximum of
    the shuttle's image-y and a far one a local minimum (the physics COURTSIDE's doubles stroke
    builder relies on). The final flight arcs up and then DESCENDS onto its floor point, where it
    lies still for `settle_frames` frames. Scenario switches remove or move evidence (occlusion,
    leaving the frame, a camera cut, missing pose, overlapping partners, a broken court) so each
    layer's abstention can be exercised against a known answer.
"""
from __future__ import annotations

import math
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from src.components.player_performance import COURT_LENGTH_M, COURT_WIDTH_M
from src.schemas import perception_schema as S

GENERATOR_VERSION = "synthetic_rally/1"
FRAME_WH = (1280, 720)
FPS = 30.0
# far-left, far-right, near-right, near-left (CourtFrame's TL, TR, BR, BL)
SOUND_QUAD = [[440.0, 200.0], [840.0, 200.0], [1040.0, 650.0], [240.0, 650.0]]
FLIPPED_QUAD = [[240.0, 650.0], [1040.0, 650.0], [840.0, 200.0], [440.0, 200.0]]
MIRRORED_QUAD = [[840.0, 200.0], [440.0, 200.0], [240.0, 650.0], [1040.0, 650.0]]
# far and near swapped AND left and right swapped (a 180-degree turn): FLIPPED + MIRRORED, the
# check_quad verdict of upload_0fa84e5a3b's first-valid court
ROTATED_QUAD = [[1040.0, 650.0], [240.0, 650.0], [440.0, 200.0], [840.0, 200.0]]
COURT_CORNERS_M = [[0.0, 0.0], [COURT_WIDTH_M, 0.0], [COURT_WIDTH_M, COURT_LENGTH_M],
                   [0.0, COURT_LENGTH_M]]

SINGLES_FEET_M = {1: (3.05, 3.0), 2: (3.05, 10.4)}
DOUBLES_FEET_M = {1: (1.6, 3.4), 3: (4.5, 3.4), 2: (1.6, 10.0), 4: (4.5, 10.0)}
FAR_TRACKS = (1, 3)
SHUTTLE_HALF_PX = 3.0


def side_of_track(track: int) -> str:
    return "top" if track in FAR_TRACKS else "bottom"


def homography(src: Sequence[Sequence[float]], dst: Sequence[Sequence[float]]) -> List[List[float]]:
    """The 3x3 homography mapping the four `src` points onto the four `dst` points (DLT)."""
    import numpy as np
    a = []
    for (x, y), (u, v) in zip(src, dst):
        a.append([x, y, 1, 0, 0, 0, -u * x, -u * y, -u])
        a.append([0, 0, 0, x, y, 1, -v * x, -v * y, -v])
    _, _, vt = np.linalg.svd(np.asarray(a, dtype=np.float64))
    h = vt[-1].reshape(3, 3)
    h = h / h[2, 2]
    return [[float(v) for v in row] for row in h]


def apply(h: Sequence[Sequence[float]], x: float, y: float) -> Tuple[float, float]:
    u = h[0][0] * x + h[0][1] * y + h[0][2]
    v = h[1][0] * x + h[1][1] * y + h[1][2]
    w = h[2][0] * x + h[2][1] * y + h[2][2]
    return u / w, v / w


def image_to_court_h(quad: Sequence[Sequence[float]]) -> List[List[float]]:
    """IMAGE -> COURT METRES for a quad given far-left, far-right, near-right, near-left."""
    return homography(quad, COURT_CORNERS_M)


def _box_for(feet: Tuple[float, float]) -> List[float]:
    fx, fy = feet
    h = 60.0 + 0.25 * (fy - 200.0)
    w = 0.4 * h
    return [fx - w / 2.0, fy - h, fx + w / 2.0, fy]


def _keypoints(box: List[float], raised: Optional[Tuple[float, float]], conf: float,
               wrist_conf: float) -> List[Dict[str, float]]:
    """COCO-17 in the box. `raised`: the right wrist's image point when swinging."""
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    cx = (x0 + x1) / 2.0
    pts = [(cx, y0 + 0.08 * h), (cx - 0.04 * w, y0 + 0.06 * h), (cx + 0.04 * w, y0 + 0.06 * h),
           (cx - 0.08 * w, y0 + 0.08 * h), (cx + 0.08 * w, y0 + 0.08 * h),
           (cx - 0.18 * w, y0 + 0.22 * h), (cx + 0.18 * w, y0 + 0.22 * h),
           (cx - 0.26 * w, y0 + 0.36 * h), (cx + 0.26 * w, y0 + 0.36 * h),
           (cx - 0.30 * w, y0 + 0.48 * h), (cx + 0.30 * w, y0 + 0.48 * h),
           (cx - 0.10 * w, y0 + 0.55 * h), (cx + 0.10 * w, y0 + 0.55 * h),
           (cx - 0.11 * w, y0 + 0.76 * h), (cx + 0.11 * w, y0 + 0.76 * h),
           (cx - 0.11 * w, y0 + 0.98 * h), (cx + 0.11 * w, y0 + 0.98 * h)]
    if raised is not None:
        pts[10] = raised
        pts[8] = ((pts[6][0] + raised[0]) / 2.0, (pts[6][1] + raised[1]) / 2.0)
    out = []
    for j, (x, y) in enumerate(pts):
        c = wrist_conf if j in (9, 10) else conf
        out.append({"x": round(float(x), 2), "y": round(float(y), 2), "confidence": float(c)})
    return out


def rally(contacts: Sequence[Tuple[int, int]] = ((12, 2), (36, 1), (60, 2)),
          landing_m: Optional[Tuple[float, float]] = (1.0, 1.4),
          final_frames: int = 26, settle_frames: int = 10, tail_frames: int = 12,
          doubles: bool = False, quad: Sequence[Sequence[float]] = SOUND_QUAD,
          record_quad: Optional[Sequence[Sequence[float]]] = None,
          first_valid_frame: Optional[int] = None,
          first_valid_quad: Optional[Sequence[Sequence[float]]] = None,
          pose: bool = True, no_pose_tracks: Iterable[int] = (),
          hidden_wrist_tracks: Iterable[int] = (),
          absent: Optional[Dict[int, Tuple[int, int]]] = None,
          feet_m: Optional[Dict[int, Tuple[float, float]]] = None,
          shuttle_gaps: Iterable[Tuple[int, int]] = (),
          shuttle_off_after: Optional[int] = None,
          leave_frame: bool = False, cut_at: Optional[int] = None,
          bounce: bool = False, shuttle_half_px: float = SHUTTLE_HALF_PX,
          video_id: str = "synthetic_rally",
          contact_heights: Optional[Dict[int, float]] = None) -> Dict[str, Any]:
    """
    One rally. `contacts`: (frame, hitter track). `landing_m`: the final flight's floor point in
    court metres (project frame), or None for a rally whose last flight is never seen to land.

    `quad` is the TRUE court in the image (where players and shuttle are drawn); `record_quad`,
    when given, is the WRONG court the records carry instead - a broken homography over a correct
    image, which is how a court fails in practice.

    Evidence switches: `first_valid_frame` + `first_valid_quad` give a DIFFERENT (e.g. flipped)
    court to that one frame and no court to the frames before it - production's first-valid court
    is then that one. `absent` removes a track's rows for [f0, f1]. `shuttle_gaps` removes the
    shuttle for [f0, f1]; `shuttle_off_after` removes it from that frame on. `leave_frame` sends
    the final flight out of the top of the image. `cut_at` starts camera shot 1 at that frame.
    `contact_heights` {contact frame: f} puts that contact's shuttle point (and the raised wrist
    under it) at y0 + f x box height instead of the default -0.35 (above the head); 0.65 is about
    thigh height.
    """
    feet_m = dict(feet_m or (DOUBLES_FEET_M if doubles else SINGLES_FEET_M))
    h_court = image_to_court_h(record_quad or quad)
    h_img = homography(COURT_CORNERS_M, quad)
    feet_img = {t: apply(h_img, *xy) for t, xy in feet_m.items()}
    boxes = {t: _box_for(f) for t, f in feet_img.items()}
    no_pose = set(no_pose_tracks)
    hidden = set(hidden_wrist_tracks)
    absent = dict(absent or {})
    heights = dict(contact_heights or {})

    def contact_point(track: int, frame: Optional[int] = None) -> Tuple[float, float]:
        x0, y0, x1, y1 = boxes[track]
        h = y1 - y0
        return ((x0 + x1) / 2.0 + 0.3 * (x1 - x0), y0 + heights.get(frame, -0.35) * h)

    order = sorted(contacts)
    points: Dict[int, Tuple[float, float]] = {}
    for (f0, t0), (f1, t1) in zip(order, order[1:]):
        p0, p1 = contact_point(t0, f0), contact_point(t1, f1)
        for f in range(f0, f1 + 1):
            s = (f - f0) / float(f1 - f0)
            points[f] = (p0[0] + (p1[0] - p0[0]) * s + 12.0 * math.sin(math.pi * s),
                         p0[1] + (p1[1] - p0[1]) * s)
    last_f, last_t = order[-1]
    land: Optional[Dict[str, Any]] = None
    if landing_m is not None or leave_frame:
        p0 = contact_point(last_t, last_f)
        if leave_frame:
            target = (p0[0] + 60.0, -80.0)
        else:
            target = apply(h_img, *landing_m)
        arc = max(80.0, (p0[1] - target[1]) / math.pi + 40.0)
        for k in range(0, final_frames + 1):
            s = k / float(final_frames)
            points[last_f + k] = (p0[0] + (target[0] - p0[0]) * s,
                                  p0[1] + (target[1] - p0[1]) * s - arc * math.sin(math.pi * s))
        if not leave_frame:
            lf = last_f + final_frames
            if bounce:
                # a small rebound off the floor, then the shuttle is lost (picked up / occluded)
                for k, up in ((1, 5.0), (2, 9.0), (3, 11.0)):
                    points[lf + k] = (target[0] + 1.5 * k, target[1] - up)
            else:
                for k in range(1, settle_frames + 1):
                    points[lf + k] = (target[0] + 0.4 * ((-1) ** k), target[1])
            land = {"frame": lf, "court_m": [float(landing_m[0]), float(landing_m[1])],
                    "image": [round(target[0], 2), round(target[1], 2)]}
    n = max(points) + tail_frames + 1 if points else last_f + tail_frames + 1
    gaps = [tuple(g) for g in shuttle_gaps]

    records = []
    for f in range(n):
        sh = None
        p = points.get(f)
        hidden_shuttle = any(a <= f <= b for a, b in gaps) or (
            shuttle_off_after is not None and f >= shuttle_off_after)
        if p is not None and not hidden_shuttle and 0 <= p[0] < FRAME_WH[0] and \
                0 <= p[1] < FRAME_WH[1]:
            sh = S.make_shuttle([p[0] - shuttle_half_px, p[1] - shuttle_half_px,
                                 p[0] + shuttle_half_px, p[1] + shuttle_half_px], 0.82)
        players = []
        for t in sorted(feet_m):
            if t in absent and absent[t][0] <= f <= absent[t][1]:
                continue
            raised = None
            for cf, ct in order:
                if ct == t and cf - 3 <= f <= cf + 1:
                    cp = contact_point(t, cf)
                    raised = (cp[0] - 4.0, cp[1] + 0.12 * (boxes[t][3] - boxes[t][1]))
            pose_block = None
            if pose and t not in no_pose:
                pose_block = {"keypoints": _keypoints(boxes[t], raised, 0.9,
                                                      0.1 if t in hidden else 0.9),
                              "model": "synthetic", "source": S.POSE_SOURCE_MEASURED}
            fx, fy = feet_img[t]
            players.append(S.make_player(
                t, boxes[t], 0.95, S.DETECTED, True,
                court_position=apply(h_court, fx, fy), foot_image_xy=(fx, fy),
                track_age_frames=f, pose=pose_block if pose_block is not None
                else S.POSE_OMITTED))
        if first_valid_frame is not None and f < first_valid_frame:
            court = S.make_court(False, reason_invalid="synthetic: no court yet")
        elif first_valid_frame is not None and f == first_valid_frame and first_valid_quad:
            court = S.make_court(True, confidence=0.9,
                                 homography=image_to_court_h(first_valid_quad), n_points=4)
        else:
            court = S.make_court(True, confidence=0.9, homography=h_court, n_points=4)
        shot = {"shot_id": 1 if (cut_at is not None and f >= cut_at) else 0,
                "is_boundary": cut_at is not None and f == cut_at, "is_dissolve": False}
        records.append(S.make_frame_record(
            video_id, f, f / FPS, court, players, [], sh,
            {"court_status": S.STATUS_OK, "player_status": S.STATUS_OK,
             "racket_status": S.STATUS_SKIPPED,
             "shuttle_status": S.STATUS_OK if sh else S.STATUS_SKIPPED}, shot=shot))
    return {"generator": GENERATOR_VERSION, "records": records,
            "contacts": [{"frame": f, "track": t, "side": side_of_track(t)} for f, t in order],
            "landing": land, "frame_wh": list(FRAME_WH), "fps": FPS, "video_id": video_id,
            "quad": [list(p) for p in quad], "feet_m": {t: list(v) for t, v in feet_m.items()}}


def scaled(world: Dict[str, Any], s: float) -> Dict[str, Any]:
    """The same world in an image `s` times the size: every IMAGE coordinate (boxes, feet,
    keypoints, shuttle, quad, the record homography's image side) is scaled; court metres are not.
    For a synthetic video of another size, e.g. a cleared demo video."""
    import copy
    w = copy.deepcopy(world)
    inv = [[1.0 / s, 0.0, 0.0], [0.0, 1.0 / s, 0.0], [0.0, 0.0, 1.0]]

    def box(b):
        return None if b is None else [round(v * s, 2) for v in b]
    for rec in w["records"]:
        h = (rec.get("court") or {}).get("homography_image_to_court")
        if h is not None:
            rec["court"]["homography_image_to_court"] = [
                [round(sum(h[i][k] * inv[k][j] for k in range(3)), 8) for j in range(3)]
                for i in range(3)]
        for p in rec.get("players") or []:
            p["bbox"] = box(p.get("bbox"))
            if p.get("foot_image_xy") is not None:
                p["foot_image_xy"] = [round(v * s, 2) for v in p["foot_image_xy"]]
            pose = p.get("pose")
            if isinstance(pose, dict) and isinstance(pose.get("keypoints"), list):
                for k in pose["keypoints"]:
                    k["x"], k["y"] = round(k["x"] * s, 2), round(k["y"] * s, 2)
        if isinstance(rec.get("shuttle"), dict):
            rec["shuttle"]["bbox"] = box(rec["shuttle"].get("bbox"))
    w["frame_wh"] = [int(round(v * s)) for v in w["frame_wh"]]
    w["quad"] = [[x * s, y * s] for x, y in w["quad"]]
    if w.get("landing"):
        w["landing"]["image"] = [round(v * s, 2) for v in w["landing"]["image"]]
    return w


def analysis(world: Dict[str, Any]) -> Dict[str, Any]:
    """The analysis metadata a synthetic world declares: size and rate, never a video path."""
    return {"video_id": world["video_id"], "width": world["frame_wh"][0],
            "height": world["frame_wh"][1], "fps": world["fps"]}


class StubContactDetector:
    """Returns the world's KNOWN contacts (frame, side). A labelled stand-in, never a detector."""

    def __init__(self, contacts: Sequence[Dict[str, Any]], side_override: Optional[Dict[int, str]]
                 = None):
        self.contacts = [dict(c) for c in contacts]
        self.side_override = dict(side_override or {})
        self.calls = 0

    def detect_video(self, video_id, court, poses, shuttle, court_valid, fps, frame_range):
        self.calls += 1
        lo, hi = frame_range if frame_range else (None, None)
        events = []
        for c in self.contacts:
            if lo is not None and not (lo <= c["frame"] <= hi):
                continue
            events.append({"frame": c["frame"],
                           "side": self.side_override.get(c["frame"], c["side"]),
                           "probability": 0.9, "player_confidence": 0.8,
                           "association_method": "synthetic_known_contact"})
        return {"events": events, "association_outcomes": {"ASSOCIATED": len(events)}}

    def describe(self):
        return {"model_version": "synthetic_contact_stand_in/1"}
