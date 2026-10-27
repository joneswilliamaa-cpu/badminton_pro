"""
Robustness conditions, applied to the CANONICAL arrays so every model - neural or classical -
sees exactly the same degraded input.

Missing evidence is produced the way the feature builder encodes it: the value becomes 0 and the
canonical mask says "not measured"; a group's presence flag becomes 0 (a measured absence). No
measurement is invented. The engineered window is perturbed first, then the pose / shuttle /
context streams are REBUILT from it with the adapter's own functions, so the streams can never
disagree with the window. Only the `noisy_features` condition changes measured values, by adding
noise scaled by the TRAIN-fitted robust scale - a stress test, never training data.
"""
from __future__ import annotations

import os
import sys
from typing import Dict, List

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.stroke_multimodal import config as C, input_adapter as IA      # noqa: E402

NAMES = C.feature_schema()["names"]
IX = {n: i for i, n in enumerate(NAMES)}
LOWER_BODY = ("left_hip", "right_hip", "left_knee", "right_knee", "left_ankle", "right_ankle")
COURT_SPACE = [n for n in NAMES if n.endswith(("court_x", "court_y"))
               or n.startswith(("interaction.", "opponent.distance"))
               or n in ("player.vx", "player.vy", "player.speed", "player.ax", "player.ay",
                        "player.accel", "shuttle.vx", "shuttle.vy", "shuttle.speed",
                        "shuttle.ax", "shuttle.ay", "shuttle.accel", "shuttle.dir_sin",
                        "shuttle.dir_cos")
               or (n.startswith("joint.") and n.endswith(("speed", "accel")))]
CONDITIONS = ("missing_pose", "missing_shuttle", "missing_racket", "partial_player_visibility",
              "occlusion", "noisy_features", "court_degraded_half_frames", "court_unavailable")
# explainability only: every feature masked in one temporal segment of the window
TEMPORAL = {"temporal_pre_contact": list(range(0, C.PRE - 2)),
            "temporal_contact_window": list(range(C.PRE - 2, C.PRE + 3)),
            "temporal_post_contact": list(range(C.PRE + 3, C.WINDOW))}


def _cols(pred) -> List[int]:
    return [i for n, i in IX.items() if pred(n)]


def _joint_cols(joint: str):
    """(x_rel, y_rel) value columns and the visibility column of one pose joint."""
    return [IX["pose.%s.x_rel" % joint], IX["pose.%s.y_rel" % joint]], IX["pose.%s.visibility"
                                                                          % joint]


def _drop(X, M, rows, frames, cols):
    for c in cols:
        X[np.ix_(rows, frames, [c])] = 0.0
        M[np.ix_(rows, frames, [c])] = False


def apply(arrays: Dict[str, np.ndarray], evidence: List[Dict], condition: str,
          seed: int = 0, robust_scale: np.ndarray = None):
    """Return perturbed (arrays, evidence) copies. `arrays` is the canonical corpus layout."""
    if condition not in CONDITIONS and condition not in TEMPORAL:
        raise ValueError("unknown condition %r" % condition)
    A = {k: v.copy() for k, v in arrays.items()}
    ev = [dict(e) for e in evidence]
    X, M = A["engineered_features"], A["engineered_mask"].astype(bool)
    N, T, _ = X.shape
    rows, frames = np.arange(N), np.arange(T)
    rng = np.random.default_rng(seed)
    pose_val = _cols(lambda n: n.startswith("pose.") and not n.endswith("visibility"))
    pose_vis = _cols(lambda n: n.startswith("pose.") and n.endswith("visibility"))
    joints = _cols(lambda n: n.startswith("joint."))
    if condition == "missing_pose":
        _drop(X, M, rows, frames, pose_val + joints)
        X[:, :, pose_vis] = 0.0                       # visibility 0 = "joint not seen"
    elif condition == "missing_shuttle":
        X[:, :, IX["shuttle.present"]] = 0.0
        _drop(X, M, rows, frames, _cols(lambda n: (n.startswith("shuttle.") and
                                                   n != "shuttle.present") or
                                        n.startswith("interaction.shuttle")))
    elif condition in ("partial_player_visibility", "occlusion"):
        for j in C.skeleton()["joints"]:
            vals, vis = _joint_cols(j)
            if condition == "partial_player_visibility":
                if j not in LOWER_BODY:
                    continue
                hit = np.ones((N, T), bool)
            else:
                hit = rng.random((N, T)) < 0.30
            for c in vals:
                X[:, :, c][hit] = 0.0
                M[:, :, c][hit] = False
            X[:, :, vis][hit] = 0.0
        for jn in ("left_wrist", "right_wrist", "left_elbow", "right_elbow", "left_shoulder",
                   "right_shoulder"):
            if condition == "partial_player_visibility":
                continue                              # upper-body joints stay visible
            gone = X[:, :, IX["pose.%s.visibility" % jn]] <= 0
            for c in _cols(lambda n, jn=jn: n.startswith("joint.%s." % jn)):
                X[:, :, c][gone] = 0.0
                M[:, :, c][gone] = False
    elif condition == "noisy_features":
        flags = {IX[n] for n in NAMES if n.endswith(("present", "visibility", "court_valid",
                                                     "is_contact_frame"))}
        cont = [i for i in range(len(NAMES)) if i not in flags]
        noise = rng.normal(0.0, 0.1, X.shape) * robust_scale[None, None, :]
        Xn = X + noise
        sel = np.zeros_like(M)
        sel[:, :, cont] = M[:, :, cont]
        X[sel] = Xn[sel]
    elif condition in ("court_degraded_half_frames", "court_unavailable"):
        hit = np.ones((N, T), bool) if condition == "court_unavailable" else \
            rng.random((N, T)) < 0.5
        for c in [IX[n] for n in COURT_SPACE]:
            X[:, :, c][hit] = 0.0
            M[:, :, c][hit] = False
        X[:, :, IX["context.court_valid"]][hit] = 0.0
    elif condition in TEMPORAL:
        fr = TEMPORAL[condition]
        X[:, fr, :] = 0.0                              # presence flags too: nothing seen there
        M[:, fr, :] = False
        A["racket"][:, fr] = 0.0
        A["racket_mask"][:, fr] = False
        n_sh0 = len(IA.SHUTTLE_COLS)
        A["shuttle"][:, fr, n_sh0:] = 0.0
        A["shuttle_mask"][:, fr, n_sh0:] = False
    if condition == "missing_racket":
        A["racket"][:] = 0.0
        A["racket_mask"][:] = False
    if condition == "missing_shuttle":
        n_sh = len(IA.SHUTTLE_COLS)
        A["shuttle"][:, :, n_sh:] = 0.0
        A["shuttle_mask"][:, :, n_sh:] = False
    A["engineered_features"], A["engineered_mask"] = X.astype(np.float32), M
    # ---- rebuild the derived streams from the perturbed window (one source of truth)
    n_sh = len(IA.SHUTTLE_COLS)
    for i in range(N):
        P, PM = IA.pose_stream(X[i], M[i], NAMES)
        S, SM = IA.columns(X[i], M[i], NAMES, IA.SHUTTLE_COLS)
        Cx, CM = IA.columns(X[i], M[i], NAMES, IA.CONTEXT_COLS)
        A["pose"][i], A["pose_mask"][i] = P, PM
        A["shuttle"][i, :, :n_sh], A["shuttle_mask"][i, :, :n_sh] = S, SM
        A["context"][i], A["context_mask"][i] = Cx, CM
        ev[i]["pose"] = IA.evidence_of(PM, True, 16)
        ev[i]["shuttle"] = IA.evidence_of(A["shuttle_mask"][i][:, :1], True, 1)
        ev[i]["context"] = IA.evidence_of(CM, True, 1)
        if ev[i].get("racket") != "UNAVAILABLE":
            ev[i]["racket"] = IA.evidence_of(A["racket_mask"][i], True, 1)
    return A, ev


def availability(evidence: List[Dict]) -> np.ndarray:
    """Per-sample modality availability exactly as training.Corpus derives it."""
    return np.array([[True, e["pose"] == "MEASURED",
                      e["shuttle"] == "MEASURED" or e["racket"] == "MEASURED",
                      e["context"] == "MEASURED"] for e in evidence], bool)
