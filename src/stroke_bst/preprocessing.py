"""
BST input preprocessing (`bst_preprocessing/1`): exact ports of the upstream normalisation,
plus the adapter from this project's stored perception records.

UPSTREAM FUNCTIONS, PORTED VERBATIM IN ARITHMETIC (commit fb9b310; equivalence is tested against
values produced by the upstream code itself, tests/fixtures/bst_upstream_golden.json)
    normalize_joints       keypoints relative to the player's bbox top-left, divided by the bbox
                           diagonal; center_align=True (the upstream run used it) moves the
                           origin to the bbox centre. An exact 0.0 coordinate stays 0.0 (missing)
    normalize_shuttlecock  pixel centre / video width, height
    normalize_position     court coordinates / court border -> [0, 1]
    create_bones           19 COCO bone vectors; 0 where either joint is missing
    make_seq_len_same      stride-subsample long clips, zero-pad short ones, return the real
                           length (the model masks the padding with it)

HOW THIS PROJECT'S RECORDS MAP ONTO THEM (verified, not assumed)
    pose        ViTPose COCO-17 keypoints in pixels, the SAME joint order as upstream's MMPose
                COCO-17 (asserted against src/components/pose_estimator.py). Upstream used
                MMPose's default 2D model; this project uses ViTPose-base - a model-domain shift.
    position    upstream: mean of the two ankle keypoints -> court via a homography -> divided by
                the court corners. ShuttleSet's corners span 300 x 660 court units, ratio 0.4545
                = the DOUBLES court (6.10 / 13.40 = 0.4552), far baseline up. This project's
                `homography_image_to_court` maps pixels to metres on the same doubles court, x
                0..6.10 left->right, y 0..13.40 far->near. So position = (x / 6.10, y / 13.40).
    shuttle     the record's shuttle bbox centre, only when it is a DETECTOR detection the
                temporal filter and the validity check did not reject. Otherwise (0, 0) - the
                encoding upstream training saw for an undetected shuttle - AND `shuttle_present`
                false, so the missing frame is counted, never mistaken for a position.
    a frame     is usable only with a valid court and EXACTLY two in-court players carrying a
                pose (upstream's rule), both graded at least `min_pose_status` by this
                project's pose quality gate (this project's rule - upstream had no gate).
                Otherwise the whole frame is zeros (upstream's rule) and it is counted as
                failed with its reason.
    players     only `detected` / `recovered` tracker boxes; a `predicted` box carries no
                measured pose. `foot_image_xy` is NOT used: upstream's position is the ankle
                mean, and a bbox-derived foot point would be a different feature.
    keypoint    confidences are not used to zero joints - upstream fed every MMPose keypoint
                regardless of its score, and the model learned on that.
    slots       slot 0 = TOP (far, smaller court y), slot 1 = BOTTOM - upstream's ordering.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence

import numpy as np

VERSION = "bst_preprocessing/1"
COCO17 = ("nose", "left_eye", "right_eye", "left_ear", "right_ear",
          "left_shoulder", "right_shoulder", "left_elbow", "right_elbow",
          "left_wrist", "right_wrist", "left_hip", "right_hip",
          "left_knee", "right_knee", "left_ankle", "right_ankle")
N_JOINTS = 17
BONE_PAIRS_COCO = [(0, 1), (0, 2), (1, 2), (1, 3), (2, 4), (3, 5), (4, 6),
                   (5, 7), (7, 9), (6, 8), (8, 10), (5, 6), (5, 11), (6, 12), (11, 12),
                   (11, 13), (13, 15), (12, 14), (14, 16)]
COURT_WIDTH_M, COURT_LENGTH_M = 6.10, 13.40
COURT_INFO_METRES = {"border_L": 0.0, "border_R": COURT_WIDTH_M,
                     "border_U": 0.0, "border_D": COURT_LENGTH_M}
IN_COURT_EPS = 0.01                     # upstream check_pos_in_court soft border
POSE_STYLES = {"J_only": 0, "JnB_bone": 1}   # extra bone groups; others are refused
REJECTED_SHUTTLE_STATES = ("REJECTED_TEMPORAL", "REJECTED_RACKET_CONFOUNDER",
                           "REJECTED_OTHER_CONFOUNDER")
USABLE_PLAYER_PROVENANCE = ("detected", "recovered")
POSE_STATUS_RANK = {"HIGH": 3, "MEDIUM": 2, "LOW": 1}   # the pose quality gate's grades

# frame failure reasons
F_COURT = "COURT_GEOMETRY_INVALID"
F_PLAYERS = "NOT_EXACTLY_TWO_IN_COURT_PLAYERS_WITH_POSE"
F_MISSING = "NO_PERCEPTION_RECORD_FOR_FRAME"
F_POSE = "POSE_QUALITY_BELOW_MINIMUM"


# ------------------------------------------------------------------ upstream ports
def normalize_joints(arr: np.ndarray, bbox: np.ndarray, v_height=None,
                     center_align=False) -> np.ndarray:
    """arr (m, J, 2), bbox (m, 4) -> (m, J, 2). Upstream prepare_train_on_shuttleset.py."""
    if v_height:
        dist = v_height / 4
    else:
        dist = np.linalg.norm(bbox[:, 2:] - bbox[:, :2], axis=-1, keepdims=True)
    arr_x = arr[:, :, 0]
    arr_y = arr[:, :, 1]
    x_normalized = np.where(arr_x != 0.0, (arr_x - bbox[:, None, 0]) / dist, 0.0)
    y_normalized = np.where(arr_y != 0.0, (arr_y - bbox[:, None, 1]) / dist, 0.0)
    if center_align:
        center = (bbox[:, :2] + bbox[:, 2:]) / 2
        c_normalized = (center - bbox[:, :2]) / dist
        x_normalized -= c_normalized[:, None, 0]
        y_normalized -= c_normalized[:, None, 1]
    return np.stack((x_normalized, y_normalized), axis=-1)


def normalize_shuttlecock(arr: np.ndarray, v_width, v_height) -> np.ndarray:
    """arr (t, 2) pixels -> (t, 2) in [0, 1]. Upstream."""
    x_normalized = arr[:, 0] / v_width
    y_normalized = arr[:, 1] / v_height
    return np.stack((x_normalized, y_normalized), axis=-1)


def normalize_position(arr: np.ndarray, court_info: dict) -> np.ndarray:
    """arr (2, N) court coordinates -> (2, N); in-court in [0, 1]. Upstream."""
    x_dist = court_info["border_R"] - court_info["border_L"]
    y_dist = court_info["border_D"] - court_info["border_U"]
    x_normalized = (arr[0, :] - court_info["border_L"]) / x_dist
    y_normalized = (arr[1, :] - court_info["border_U"]) / y_dist
    return np.stack((x_normalized, y_normalized))


def create_bones(joints: np.ndarray, pairs) -> np.ndarray:
    """joints (t, m, J, 2) -> bones (t, m, B, 2). Upstream shuttleset_dataset.py."""
    bones = []
    for start, end in pairs:
        start_j = joints[:, :, start, :]
        end_j = joints[:, :, end, :]
        bone = np.where((start_j != 0.0) & (end_j != 0.0), end_j - start_j, 0.0)
        bones.append(bone)
    return np.stack(bones, axis=-2)


def make_seq_len_same(target_len: int, joints: np.ndarray, pos: np.ndarray,
                      shuttle: np.ndarray):
    """Upstream shuttleset_dataset.py, unchanged. NOTE what upstream does: a clip longer than
    target but with (len % target) <= target // 2 is TRUNCATED to its first `target` frames
    (stride 1); otherwise it is strided and zero-padded."""
    video_len = len(pos)
    if video_len > target_len:
        need_padding = (video_len % target_len) > (target_len // 2)
        stride = video_len // target_len + int(need_padding)
        joints = joints[::stride][:target_len]
        pos = pos[::stride][:target_len]
        shuttle = shuttle[::stride][:target_len]
        new_video_len = len(pos)
        if need_padding:
            pad_len = target_len - new_video_len
            joints = np.pad(joints, ((0, pad_len), *([(0, 0)]*3)))
            pos = np.pad(pos, ((0, pad_len), *([(0, 0)]*2)))
            shuttle = np.pad(shuttle, ((0, pad_len), (0, 0)))
    else:
        new_video_len = video_len
        pad_len = target_len - new_video_len
        joints = np.pad(joints, ((0, pad_len), *([(0, 0)]*3)))
        pos = np.pad(pos, ((0, pad_len), *([(0, 0)]*2)))
        shuttle = np.pad(shuttle, ((0, pad_len), (0, 0)))
    return joints, pos, shuttle, new_video_len


def pose_features(joints: np.ndarray, pose_style: str) -> np.ndarray:
    """(t, m, J, 2) -> (t, m, (J + B*extra) * 2), flattened joint-major exactly as upstream's
    `human_pose.view(*shape[:-2], -1)`."""
    if pose_style not in POSE_STYLES:
        raise ValueError("pose style %r not supported (%s)" % (pose_style, list(POSE_STYLES)))
    feats = joints if POSE_STYLES[pose_style] == 0 else np.concatenate(
        (joints, create_bones(joints, BONE_PAIRS_COCO)), axis=-2)
    return feats.reshape(*feats.shape[:-2], -1).astype(np.float32)


def in_dim(pose_style: str) -> int:
    return (N_JOINTS + len(BONE_PAIRS_COCO) * POSE_STYLES[pose_style]) * 2


# ------------------------------------------------------------------ this project's records
def _project(H, xy) -> Optional[np.ndarray]:
    v = np.asarray(H, dtype=np.float64) @ np.array([xy[0], xy[1], 1.0])
    if not np.isfinite(v).all() or abs(v[2]) < 1e-12:
        return None
    return v[:2] / v[2]


def _keypoints(player) -> Optional[np.ndarray]:
    pose = player.get("pose") or {}
    kps = pose.get("keypoints")
    if not isinstance(kps, list) or len(kps) != N_JOINTS:
        return None
    try:
        arr = np.array([[float(k["x"]), float(k["y"])] for k in kps], dtype=np.float64)
    except (KeyError, TypeError, ValueError):
        return None
    return arr if np.isfinite(arr).all() else None


def shuttle_xy(record: Dict[str, Any]) -> Optional[np.ndarray]:
    """Measured shuttle centre in pixels, or None. Never a prediction or a rejected candidate."""
    sh = record.get("shuttle")
    if not isinstance(sh, dict) or sh.get("provenance") != "DETECTOR":
        return None
    if sh.get("temporal_status") in REJECTED_SHUTTLE_STATES or \
            (sh.get("validity") or {}).get("status") in REJECTED_SHUTTLE_STATES:
        return None
    b = sh.get("bbox")
    if not isinstance(b, (list, tuple)) or len(b) != 4:
        return None
    c = np.array([(b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0], dtype=np.float64)
    return c if np.isfinite(c).all() else None


def frame_inputs(record: Optional[Dict[str, Any]], width: int, height: int,
                 center_align: bool = True, min_pose_status: str = "MEDIUM") -> Dict[str, Any]:
    """One frame -> BST's per-frame arrays, or a FAILED frame (zeros) with its reason.
    Who is in court is decided first, exactly as upstream (ankles -> court); THEN both of the two
    must carry a pose graded at least `min_pose_status` by the pose quality gate. Upstream had no
    such gate; it is this project's own rule, so a low-graded pose fails the frame (reason
    POSE_QUALITY_BELOW_MINIMUM) instead of being fed to the model."""
    zero = {"ok": False, "joints": np.zeros((2, N_JOINTS, 2)), "pos": np.zeros((2, 2)),
            "shuttle": np.zeros(2), "shuttle_present": False, "track_ids": (None, None)}
    if record is None:
        return {**zero, "reason": F_MISSING}
    court = record.get("court") or {}
    H = court.get("homography_image_to_court")
    if not court.get("valid") or H is None:
        return {**zero, "reason": F_COURT}
    people = []
    for p in record.get("players") or []:
        if p.get("is_player") is False or p.get("provenance") not in USABLE_PLAYER_PROVENANCE:
            continue
        kp = _keypoints(p)
        bb = p.get("bbox")
        if kp is None or not isinstance(bb, (list, tuple)) or len(bb) != 4:
            continue
        ankles = kp[[15, 16]]
        feet = [_project(H, a) for a in ankles]
        if any(f is None for f in feet):
            continue
        pos = normalize_position(np.mean(np.stack(feet), axis=0).reshape(2, 1),
                                 COURT_INFO_METRES)[:, 0]
        if not ((pos > -IN_COURT_EPS) & (pos < 1 + IN_COURT_EPS)).all():
            continue
        people.append({"kp": kp, "bbox": np.array(bb, dtype=np.float64), "pos": pos,
                       "track": p.get("local_track_id"),
                       "pose_rank": POSE_STATUS_RANK.get((p.get("pose") or {}).get("status"), 0)})
    if len(people) != 2:
        return {**zero, "reason": F_PLAYERS, "in_court_players": len(people)}
    if min(q["pose_rank"] for q in people) < POSE_STATUS_RANK[min_pose_status]:
        return {**zero, "reason": F_POSE, "in_court_players": 2}
    people.sort(key=lambda q: q["pos"][1])                  # TOP (far) first, as upstream
    joints = normalize_joints(np.stack([q["kp"] for q in people]),
                              np.stack([q["bbox"] for q in people]), center_align=center_align)
    sc = shuttle_xy(record)
    shuttle = normalize_shuttlecock(sc.reshape(1, 2), width, height)[0] if sc is not None \
        else np.zeros(2)
    return {"ok": True, "reason": None, "joints": joints,
            "pos": np.stack([q["pos"] for q in people]), "shuttle": shuttle,
            "shuttle_present": sc is not None,
            "track_ids": tuple(q["track"] for q in people)}


def sequence_arrays(frames: Sequence[Dict[str, Any]]):
    """Stack per-frame outputs -> joints (t, 2, J, 2), pos (t, 2, 2), shuttle (t, 2)."""
    return (np.stack([f["joints"] for f in frames]).astype(np.float32),
            np.stack([f["pos"] for f in frames]).astype(np.float32),
            np.stack([f["shuttle"] for f in frames]).astype(np.float32))


def longest_run(flags: List[bool]) -> int:
    best = cur = 0
    for f in flags:
        cur = cur + 1 if f else 0
        best = max(best, cur)
    return best
