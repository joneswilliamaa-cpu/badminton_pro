"""
The doubles input: the attributed hitter's own window, and where the other three players stand
(`doubles_stroke_features/1`).

WHY THE SINGLES WINDOW IS NOT ENOUGH
    src/stroke/feature_builder (protected, unchanged here) was written for singles. It binds the
    hitter by court side, which two partners share, and its four `opponent.*` columns describe
    exactly one opponent. Given only the attributed track's rows, the side binding is harmless (one
    candidate), but the opponent columns are always zero on doubles, and nothing says where the
    partner is. So the opponent columns are dropped and a doubles block replaces them. The TCN in
    src/stroke/model.py takes any number of columns, so it is reused as it is.

ONE FRAME = 100 hitter columns + 22 doubles columns = 122
    hitter          the singles builder's columns without opponent.*, from the attributed track only
    partner, opponent_front, opponent_rear, each:
                    present, court_x, court_y, net_depth, dx_to_hitter, dy_to_hitter,
                    distance_to_hitter
    formation.depth_vs_partner   the hitter's distance from the net minus the partner's
    Coordinates are the builder's normalised court coordinates; net_depth is |court_y - net_y|.
    Missing evidence is masked, never imputed: an absent role is all zeros with present = 0, and
    the hitter-relative columns are zero in a frame without the hitter (player.present says so).

ROLES ARE FIXED AT THE CONTACT, BY TRACK ID
    From measured rows only (a predicted row is a missing frame). The partner is the one other track
    on the hitter's half; the opponents are the tracks on the other half, front = nearer the net
    (side by side at the same depth, the lower track id is front: arbitrary, but always the same).
    One opponent alone takes the front or rear role by which half of its half-court it stands in.
    Two tracks claiming the partner's place, or three the opponents', leave that role empty with the
    reason: a role is never guessed. Through the window each role follows its own track id.

MINIMUM EVIDENCE (declared, not tuned; the same rule in training and in inference)
    The hitter's measured pose in at least MIN_HITTER_POSE_FRAMES of the 31 frames, and at least
    MIN_OBSERVED_SHUTTLE_FRAMES observed shuttle points. Below either, there is no window and the
    contact gets UNKNOWN with the reason. A smash and a drop look alike at the contact and differ in
    the flight after it, so a window with no flight is not classified.
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple

FEATURE_SCHEMA = "doubles_stroke_features/1"
ROLES = ("partner", "opponent_front", "opponent_rear")
ROLE_FIELDS = ("present", "court_x", "court_y", "net_depth", "dx_to_hitter", "dy_to_hitter",
               "distance_to_hitter")
MIN_HITTER_POSE_FRAMES = 8
MIN_OBSERVED_SHUTTLE_FRAMES = 3

R_NO_HITTER_ROW = "HITTER_TRACK_NOT_MEASURED_AT_CONTACT"
R_FEW_POSE = "INSUFFICIENT_HITTER_POSE"
R_FEW_SHUTTLE = "INSUFFICIENT_OBSERVED_SHUTTLE"
R_NO_PARTNER = "PARTNER_NOT_MEASURED_AT_CONTACT"
R_PARTNER_AMBIGUOUS = "PARTNER_AMBIGUOUS"
R_NO_OPPONENT = "NO_OPPONENT_MEASURED_AT_CONTACT"
R_ONE_OPPONENT = "ONE_OPPONENT_MEASURED_AT_CONTACT"
R_OPPONENTS_AMBIGUOUS = "OPPONENTS_AMBIGUOUS"


def _names() -> Tuple[List[str], List[int], List[str]]:
    from src.stroke import feature_builder as FB
    hitter = [n for n in FB.FEATURE_NAMES if not n.startswith("opponent.")]
    index = [FB.FEATURE_NAMES.index(n) for n in hitter]
    doubles = ["%s.%s" % (r, f) for r in ROLES for f in ROLE_FIELDS] + ["formation.depth_vs_partner"]
    return hitter, index, doubles


HITTER_NAMES, HITTER_INDEX, DOUBLES_NAMES = _names()
FEATURE_NAMES = HITTER_NAMES + DOUBLES_NAMES
N_FEATURES = len(FEATURE_NAMES)
MIN_EVIDENCE = {"hitter_pose_frames": MIN_HITTER_POSE_FRAMES,
                "observed_shuttle_frames": MIN_OBSERVED_SHUTTLE_FRAMES}


def sized_court(court, frame_wh):
    """The court in the frame's pixel size, as the hitter window uses it."""
    from src.stroke.court_frame import CourtFrame
    return CourtFrame(court.video_id, court.quad, net=None, width=frame_wh[0], height=frame_wh[1],
                      source=court.source)


def measured_rows(ctx, frame: int) -> Dict[int, Dict[str, Any]]:
    """{track id: row} of the frame's measured rows; a track with two rows is left out."""
    seen: Dict[int, List[Dict[str, Any]]] = {}
    for row in (ctx.by_frame.get(frame) or {}).get("players") or []:
        if isinstance(row, dict) and isinstance(row.get("local_track_id"), int) and \
                row.get("provenance") != "predicted":
            seen.setdefault(row["local_track_id"], []).append(row)
    return {t: rows[0] for t, rows in seen.items() if len(rows) == 1}


def court_xy(row: Dict[str, Any], court) -> Optional[Tuple[float, float]]:
    """Where a row stands: ankles, else the box's bottom centre. None without either."""
    from src.stroke.court_frame import pose_feet_image
    from src.stroke.stroke_inference import perception_pose_to_evidence
    try:
        ev = perception_pose_to_evidence(row)
        feet = pose_feet_image(ev) if ev else None
    except (TypeError, ValueError):
        return None
    if feet is None:
        return None
    x, y = court.to_court(*feet)
    return (x, y) if math.isfinite(x) and math.isfinite(y) else None


def roles_at_contact(ctx, court, frame: int, track_id: int) -> Dict[str, Any]:
    """{"roles": {role: track id}, "reasons": [...]}, decided at the contact frame only."""
    rows = measured_rows(ctx, frame)
    pos = {t: court_xy(r, court) for t, r in rows.items()}
    if pos.get(track_id) is None:
        return {"roles": {}, "reasons": [R_NO_HITTER_ROW], "hitter_side": None}
    side = court.side_of(pos[track_id][1])
    others = [(t, xy) for t, xy in sorted(pos.items()) if t != track_id and xy is not None]
    same = [o for o in others if court.side_of(o[1][1]) == side]
    across = [o for o in others if court.side_of(o[1][1]) not in (side, None)]
    roles: Dict[str, int] = {}
    reasons: List[str] = []
    if len(same) == 1:
        roles["partner"] = same[0][0]
    else:
        reasons.append(R_NO_PARTNER if not same else R_PARTNER_AMBIGUOUS)

    def depth(xy):
        return abs(xy[1] - court.net_y)

    if len(across) == 2:
        front, rear = sorted(across, key=lambda o: (depth(o[1]), o[0]))
        roles["opponent_front"], roles["opponent_rear"] = front[0], rear[0]
    elif len(across) == 1:
        t, xy = across[0]
        half = court.net_y if xy[1] < court.net_y else 1.0 - court.net_y
        roles["opponent_front" if depth(xy) < half / 2.0 else "opponent_rear"] = t
        reasons.append(R_ONE_OPPONENT)
    else:
        reasons.append(R_NO_OPPONENT if not across else R_OPPONENTS_AMBIGUOUS)
    return {"roles": roles, "reasons": reasons, "hitter_side": side}


def doubles_block(ctx, court, frames: List[int], track_id: int, roles: Dict[str, int]):
    """(len(frames), 22): each role's place relative to the hitter, frame by frame."""
    import numpy as np
    out = np.zeros((len(frames), len(DOUBLES_NAMES)), dtype=np.float32)
    width = len(ROLE_FIELDS)
    for i, g in enumerate(frames):
        rows = measured_rows(ctx, g)
        hxy = court_xy(rows[track_id], court) if track_id in rows else None
        depths: Dict[str, float] = {}
        for k, role in enumerate(ROLES):
            t = roles.get(role)
            xy = court_xy(rows[t], court) if t is not None and t in rows else None
            if xy is None:
                continue
            col = k * width
            out[i, col:col + 4] = (1.0, xy[0], xy[1], abs(xy[1] - court.net_y))
            depths[role] = abs(xy[1] - court.net_y)
            if hxy is not None:
                dx, dy = xy[0] - hxy[0], xy[1] - hxy[1]
                out[i, col + 4:col + 7] = (dx, dy, math.hypot(dx, dy))
        if hxy is not None and "partner" in depths:
            out[i, -1] = abs(hxy[1] - court.net_y) - depths["partner"]
    return out


def build(ctx, court, frame_wh, frame: int, track_id: int, side: Optional[str]) -> Dict[str, Any]:
    """One contact's (31, 122) window for ONE track, or the reason there is none."""
    import numpy as np
    from src.doubles_stroke import inference as DI
    window = DI.hitter_window(ctx, court, frame_wh, frame, track_id, side)
    built = window["built"] or {}
    evidence = {"measured_pose_frames": window["measured_pose_frames"],
                "observed_shuttle_frames": window["observed_shuttle_frames"]}
    sized = sized_court(court, frame_wh)
    placed = roles_at_contact(ctx, sized, frame, track_id)
    out = {"features": None, "reason": None, "evidence": evidence, "roles": placed["roles"],
           "role_reasons": placed["reasons"], "feature_schema": FEATURE_SCHEMA,
           "window": window["window"]}
    if built.get("features") is None:
        out["reason"] = built.get("reject_reason") or DI.S_WINDOW
    elif evidence["measured_pose_frames"] < MIN_HITTER_POSE_FRAMES:
        out["reason"] = R_FEW_POSE
    elif evidence["observed_shuttle_frames"] < MIN_OBSERVED_SHUTTLE_FRAMES:
        out["reason"] = R_FEW_SHUTTLE
    else:
        lo, hi = window["window"]
        block = doubles_block(ctx, sized, list(range(lo, hi + 1)), track_id, placed["roles"])
        hitter = np.asarray(built["features"], dtype=np.float32)[:, HITTER_INDEX]
        out["features"] = np.concatenate([hitter, block], axis=1)
    return out
