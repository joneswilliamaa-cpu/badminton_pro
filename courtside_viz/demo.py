"""
Synthetic data for the viewer's demo mode and the tests. SYNTHETIC: invented players, poses,
shuttle and court, built with the project's own perception-schema constructors so the records
have exactly the shape the pipeline writes. Nothing here is a measurement of anything.

The contact detector stand-in fixes two contacts so the demo has events to show; the stroke
model that classifies them is the project's served one. A synthetic contact is not evidence.
"""
from __future__ import annotations

import os
import tempfile
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from src.components.player_performance import COURT_LENGTH_M, COURT_WIDTH_M
from src.schemas import perception_schema as S

REF_W, REF_H = 1280, 720
SOUND_QUAD = [[440.0, 200.0], [840.0, 200.0], [1040.0, 650.0], [240.0, 650.0]]
FLIPPED_QUAD = [[240.0, 650.0], [1040.0, 650.0], [840.0, 200.0], [440.0, 200.0]]
MIRRORED_QUAD = [[840.0, 200.0], [440.0, 200.0], [240.0, 650.0], [1040.0, 650.0]]
FAR_FEET, NEAR_FEET = (640.0, 300.0), (640.0, 580.0)
CONTACTS: Tuple[Tuple[int, str], ...] = ((20, "top"), (40, "bottom"))
DEMO_DIR_ENV = "COURTSIDE_VIZ_DEMO_DIR"


def homography(quad: Sequence[Sequence[float]]) -> List[List[float]]:
    """The image->court homography whose court corners land on `quad` (project frame)."""
    court = [(0.0, 0.0), (COURT_WIDTH_M, 0.0), (COURT_WIDTH_M, COURT_LENGTH_M),
             (0.0, COURT_LENGTH_M)]
    rows, rhs = [], []
    for (x, y), (u, v) in zip(court, quad):
        rows += [[x, y, 1, 0, 0, 0, -u * x, -u * y], [0, 0, 0, x, y, 1, -v * x, -v * y]]
        rhs += [u, v]
    h = np.linalg.solve(np.asarray(rows, float), np.asarray(rhs, float))
    i2c = np.linalg.inv(np.append(h, 1.0).reshape(3, 3))
    return (i2c / i2c[2, 2]).tolist()


def to_court(Hm, x: float, y: float) -> Tuple[float, float]:
    v = np.asarray(Hm) @ np.array([x, y, 1.0])
    return float(v[0] / v[2]), float(v[1] / v[2])


def keypoints(feet, t: int) -> List[Dict[str, float]]:
    fx, fy = feet
    arm = 18.0 * np.sin(t / 3.0)
    pts = [(fx, fy - 160), (fx - 4, fy - 164), (fx + 4, fy - 164), (fx - 9, fy - 160),
           (fx + 9, fy - 160), (fx - 20, fy - 130), (fx + 20, fy - 130), (fx - 28, fy - 100),
           (fx + 28, fy - 100 - arm), (fx - 32, fy - 75), (fx + 34, fy - 80 - 2 * arm),
           (fx - 15, fy - 80), (fx + 15, fy - 80), (fx - 15, fy - 40), (fx + 15, fy - 40),
           (fx - 12, fy), (fx + 12, fy)]
    return [{"x": float(x), "y": float(y), "confidence": 0.9} for x, y in pts]


def records(quad=SOUND_QUAD, n: int = 60, pose: bool = True, shuttle: bool = True,
            scale: float = 1.0, video_id: str = "synthetic") -> List[Dict[str, Any]]:
    """A two-player rally as perception records (project schema, validated shape)."""
    Hm = homography([[x * scale, y * scale] for x, y in quad])
    out = []
    for t in range(n):
        players = []
        for tid, feet in ((1, FAR_FEET), (2, NEAR_FEET)):
            fx, fy = feet[0] * scale, feet[1] * scale
            players.append(S.make_player(
                tid, [fx - 30 * scale, fy - 170 * scale, fx + 30 * scale, fy], 0.95,
                S.DETECTED, True, court_position=to_court(Hm, fx, fy), foot_image_xy=(fx, fy),
                pose=({"keypoints": keypoints((fx, fy), t), "model": "synthetic",
                       "source": S.POSE_SOURCE_MEASURED} if pose else None)))
        sy = (210 + (t % 20) * 15) * scale
        sh = S.make_shuttle([650 * scale, sy - 3, 656 * scale, sy + 3], 0.8) if shuttle \
            else None
        out.append(S.make_frame_record(
            video_id, t, t / 30.0,
            S.make_court(True, confidence=0.9, homography=Hm, n_points=4),
            players, [], sh,
            {"court_status": S.STATUS_OK, "player_status": S.STATUS_OK,
             "racket_status": S.STATUS_SKIPPED,
             "shuttle_status": S.STATUS_OK if shuttle else S.STATUS_SKIPPED}))
    return out


class StubContactDetector:
    """Fixes the contacts (frame, side) so a demo or test can name them. Not a detector."""

    def __init__(self, contacts: Sequence[Tuple[int, str]] = CONTACTS):
        self.contacts = tuple(contacts)
        self.calls = 0

    def detect_video(self, video_id, court, poses, shuttle, court_valid, fps, frame_range):
        self.calls += 1
        return {"events": [{"frame": f, "side": s, "probability": 0.9,
                            "player_confidence": 0.8,
                            "association_method": "chain_viterbi_gap_transition"}
                           for f, s in self.contacts],
                "association_outcomes": {"ASSOCIATED": len(self.contacts)}}

    def describe(self):
        return {"model_version": "synthetic_contact_stand_in/1"}


def video_shape(path: str) -> Tuple[int, int, int]:
    import cv2
    cap = cv2.VideoCapture(path)
    try:
        return (int(cap.get(cv2.CAP_PROP_FRAME_COUNT)), int(cap.get(3)), int(cap.get(4)))
    finally:
        cap.release()


def demo_base() -> str:
    return os.environ.get(DEMO_DIR_ENV) or os.path.join(tempfile.gettempdir(),
                                                        "courtside_viz_demo")


def world(base: Optional[str] = None, fresh: bool = False) -> Dict[str, Any]:
    """A synthetic world cleared for 'product' on its own synthetic video ONLY, through the
    project's gate (four_player_annotation.demo; built outside the repository)."""
    from four_player_annotation import demo as D
    w = D.build(os.path.join(base or demo_base(), "world"), fresh=fresh,
                deployment_consented=True, permitted_uses=("storage", "product"))
    w["gate"] = D.gate_for(w)
    # generated here, cleared above by the demo's own gate: the shared reader may open this one file
    from streamlit_app.services import video_eligibility_service as VE
    VE.register_synthetic(w["video_path"])
    return w
