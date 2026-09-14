"""
Perception record types and the JSON boundary.

One rule is enforced here rather than trusted: NOTHING numpy leaves this module. Every
value written to JSON goes through to_jsonable(), because np.float32 serialises fine
under some encoders and raises under others, and the failure surfaces hours later in a
consumer rather than at the point of the mistake.
"""
from __future__ import annotations

import dataclasses
import enum
from typing import List, Optional, Tuple

import numpy as np


class TrackState(str, enum.Enum):
    TENTATIVE = "tentative"
    CONFIRMED = "confirmed"
    LOST = "lost"
    REMOVED = "removed"


class EventType(str, enum.Enum):
    TRACK_CREATED = "track_created"
    TRACK_CONFIRMED = "track_confirmed"
    TRACK_LOST = "track_lost"
    TRACK_RECOVERED = "track_recovered"
    TRACK_REMOVED = "track_removed"
    POSSIBLE_ID_SWITCH = "possible_id_switch"
    PLAYER_COUNT_CHANGED = "player_count_changed"
    COURT_INVALID = "court_invalid"


@dataclasses.dataclass
class Detection:
    """The tracker's only view of the detector. Nothing RF-DETR-specific reaches here."""
    bbox_xyxy: Tuple[float, float, float, float]
    confidence: float
    class_id: int = 0
    class_name: str = "person"

    @property
    def foot_xy(self) -> Tuple[float, float]:
        x1, y1, x2, y2 = self.bbox_xyxy
        return ((x1 + x2) / 2.0, y2)

    @property
    def wh(self) -> Tuple[float, float]:
        x1, y1, x2, y2 = self.bbox_xyxy
        return (x2 - x1, y2 - y1)

    def to_dict(self):
        return {"bbox_xyxy": [float(v) for v in self.bbox_xyxy],
                "confidence": float(self.confidence),
                "class_id": int(self.class_id),
                "class_name": str(self.class_name)}


@dataclasses.dataclass
class PlayerRecord:
    track_id: int
    status: str
    bbox_xyxy: List[float]
    confidence: float
    foot_image_xy: List[float]
    court_position_m: Optional[List[float]]
    velocity_mps: Optional[List[float]]
    track_age_frames: int
    frames_since_seen: int
    court_half: Optional[str]
    is_player: bool
    player_score: float
    # Provenance. These three values are never mixed:
    #   high_confidence           a real RF-DETR box above the high threshold
    #   recovered_low_confidence  a real RF-DETR box admitted through the recovery gates
    #   predicted                 a Kalman prediction with NO detector evidence
    # detector_confidence is None exactly when detection_source == "predicted", so a
    # consumer cannot read a stale score as if it applied to this frame.
    detection_source: str = "high_confidence"
    detector_confidence: Optional[float] = None
    recovery_confidence: Optional[float] = None
    frames_since_real_detection: int = 0

    def to_dict(self):
        return to_jsonable(dataclasses.asdict(self))


@dataclasses.dataclass
class FrameRecord:
    frame_index: int
    timestamp_sec: float
    court: dict
    players: List[PlayerRecord]

    def to_dict(self):
        return {"frame_index": int(self.frame_index),
                "timestamp_sec": round(float(self.timestamp_sec), 4),
                "court": to_jsonable(self.court),
                "players": [p.to_dict() for p in self.players]}


def to_jsonable(obj):
    """Recursively convert numpy scalars/arrays and tuples into JSON-native types."""
    if obj is None or isinstance(obj, (str, bool)):
        return obj
    if isinstance(obj, (np.floating, float)):
        v = float(obj)
        return None if not np.isfinite(v) else round(v, 4)
    if isinstance(obj, (np.integer, int)):
        return int(obj)
    if isinstance(obj, np.ndarray):
        return [to_jsonable(v) for v in obj.tolist()]
    if isinstance(obj, dict):
        return {str(k): to_jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [to_jsonable(v) for v in obj]
    if isinstance(obj, enum.Enum):
        return obj.value
    return obj
