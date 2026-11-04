"""
Court frames, the court gate, and the top-down mini-court.

TWO COORDINATE FRAMES, OPPOSITE Y
    project     the perception records' `court_position` and every court quad in this repo:
                origin at the FAR-left corner, y grows toward the NEAR baseline (the camera).
                `court_policy.check_quad` calls a quad FLIPPED when the far baseline is not
                above the near one, which is this convention stated as a test.
    courtside   COURTSIDE (jayclim/BadmintonAI, src/badminton/court.py): origin at the
                NEAR-left corner, y grows toward the FAR baseline.
    Left and right agree (image-left is x = 0 in both). The conversion is therefore one
    reflection, y' = COURT_LENGTH - y, and it is made HERE and nowhere else: mixing the two
    frames without it would put every player on the wrong half - the same family of failure
    as the flipped court that blocked stroke attribution on upload_0fa84e5a3b.

THE GATE
    A position is drawn only from a frame whose OWN court passes the project's check
    (`court_policy.check_quad`). A frame whose court fails says so and plots nothing: a wrong
    court would draw plausible-looking positions in the wrong places.

The mini-court drawing is ported from COURTSIDE `viz.py` (MIT, (c) 2026 Jayden Lim; see
LICENSE_COURTSIDE.txt): its line set and its metre-to-pixel mapping, re-parameterised to this
project's court constants and frame.
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

from src.components.player_performance import COURT_LENGTH_M, COURT_WIDTH_M

NET_Y_M = COURT_LENGTH_M / 2.0
# BWF Laws: the singles side line is 0.46 m inside the doubles side line (6.10 -> 5.18 m);
# the short service line is 1.98 m from the net; the doubles long service line 0.76 m inside
# the back boundary line.
SINGLES_INSET_M = 0.46
SHORT_SERVICE_M = 1.98
DOUBLES_LONG_SERVICE_M = 0.76

FRAME_PROJECT = "PROJECT_FAR_ORIGIN"
FRAME_COURTSIDE = "COURTSIDE_NEAR_ORIGIN"

COURT_SOUND = "COURT_SOUND"
COURT_FAILED = "COURT_FAILED_CHECK"
COURT_NONE = "NO_COURT"
POS_OK = "OK"
POS_NO_POSITION = "NO_POSITION"
POS_OFF_COURT = "OFF_COURT"
OFF_COURT_MARGIN_M = 2.0       # a lunge or a step behind the line is still drawn


# ------------------------------------------------------------------ frame conversion
def project_to_courtside(x: float, y: float) -> Tuple[float, float]:
    return float(x), COURT_LENGTH_M - float(y)


def courtside_to_project(x: float, y: float) -> Tuple[float, float]:
    return float(x), COURT_LENGTH_M - float(y)


def half_of(y_project: float) -> str:
    """FAR or NEAR, in the project frame (the far baseline is y = 0)."""
    return "FAR" if float(y_project) < NET_Y_M else "NEAR"


# ------------------------------------------------------------------ the court gate
def frame_court_state(record: Dict[str, Any],
                      frame_wh: Optional[Tuple[float, float]] = None) -> Dict[str, Any]:
    """The court state of ONE perception record, judged by the project's own quad check."""
    from src.contact_events import court_policy as CP
    court = (record or {}).get("court") or {}
    if not court.get("valid") or court.get("homography_image_to_court") is None:
        return {"state": COURT_NONE, "reasons": [court.get("reason_invalid") or "NOT_VALID"]}
    quad = CP.quad_from_homography(court["homography_image_to_court"])
    reasons = CP.check_quad(quad, tuple(frame_wh) if frame_wh else (0.0, 0.0))
    return {"state": COURT_FAILED if reasons else COURT_SOUND, "reasons": list(reasons),
            "quad": quad}


def player_position(player: Dict[str, Any], court_state: Dict[str, Any]
                    ) -> Tuple[Optional[Tuple[float, float]], str]:
    """(x, y) in PROJECT metres and a status. Never a position from an unsound court."""
    if court_state.get("state") != COURT_SOUND:
        return None, court_state.get("state") or COURT_NONE
    cp = (player or {}).get("court_position")
    if not isinstance(cp, dict) or cp.get("x") is None or cp.get("y") is None:
        return None, POS_NO_POSITION
    x, y = float(cp["x"]), float(cp["y"])
    if not (math.isfinite(x) and math.isfinite(y)):
        return None, POS_NO_POSITION
    m = OFF_COURT_MARGIN_M
    if not (-m <= x <= COURT_WIDTH_M + m and -m <= y <= COURT_LENGTH_M + m):
        return None, POS_OFF_COURT
    return (x, y), POS_OK


# ------------------------------------------------------------------ mini-court (ported)
SCALE = 34          # px per metre (COURTSIDE viz.SCALE)
PAD = 22            # px (COURTSIDE viz.PAD)
LINE_C = (235, 235, 235)
FLOOR_C = (60, 110, 60)
NET_C = (255, 255, 255)


def court_lines() -> List[Tuple[Tuple[float, float], Tuple[float, float]]]:
    """The court's lines in PROJECT metres (ported from COURTSIDE `viz._segments`)."""
    W, L, net, ins = COURT_WIDTH_M, COURT_LENGTH_M, NET_Y_M, SINGLES_INSET_M
    s, b = SHORT_SERVICE_M, DOUBLES_LONG_SERVICE_M
    return [
        ((0, 0), (W, 0)), ((0, L), (W, L)), ((0, 0), (0, L)), ((W, 0), (W, L)),
        ((ins, 0), (ins, L)), ((W - ins, 0), (W - ins, L)),
        ((0, net - s), (W, net - s)), ((0, net + s), (W, net + s)),
        ((0, b), (W, b)), ((0, L - b), (W, L - b)),
        ((W / 2, 0), (W / 2, net - s)), ((W / 2, net + s), (W / 2, L)),
    ]


def minimap_size(scale: float = SCALE) -> Tuple[int, int]:
    return (int(COURT_WIDTH_M * scale + 2 * PAD), int(COURT_LENGTH_M * scale + 2 * PAD))


def to_px(x: float, y: float, scale: float = SCALE) -> Tuple[int, int]:
    """PROJECT metres -> mini-court pixels: far baseline at the TOP, as the camera sees it.

    COURTSIDE draws its near-origin frame with the near baseline at the bottom; in the
    project frame that is simply y downwards, so no second flip happens here."""
    return int(round(PAD + float(x) * scale)), int(round(PAD + float(y) * scale))


def render_minimap(scale: float = SCALE):
    import cv2
    import numpy as np
    w, h = minimap_size(scale)
    img = np.full((h, w, 3), FLOOR_C, np.uint8)
    for (x1, y1), (x2, y2) in court_lines():
        cv2.line(img, to_px(x1, y1, scale), to_px(x2, y2, scale), LINE_C, 1, cv2.LINE_AA)
    cv2.line(img, to_px(0, NET_Y_M, scale), to_px(COURT_WIDTH_M, NET_Y_M, scale),
             NET_C, 2, cv2.LINE_AA)
    return img


def draw_point(img, x: float, y: float, colour, radius: int = 5,
               label: Optional[str] = None, scale: float = SCALE):
    import cv2
    p = to_px(x, y, scale)
    cv2.circle(img, p, radius, colour, -1, cv2.LINE_AA)
    cv2.circle(img, p, radius, (0, 0, 0), 1, cv2.LINE_AA)
    if label:
        cv2.putText(img, label, (p[0] + 6, p[1] - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.4,
                    colour, 1, cv2.LINE_AA)
    return img
