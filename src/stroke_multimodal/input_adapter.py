"""
Canonical multimodal input: one StrokeSample per contact window, built from what the project
already produces. Nothing is recomputed and nothing missing is filled in.

WHERE EACH MODALITY COMES FROM
    engineered  the existing [31, 104] window (src/stroke/feature_builder.py), unchanged, with an
                explicit per-feature mask derived from the builder's OWN contract: a value is
                MEASURED only when the evidence it was computed from was present (presence flags;
                kinematics derived from present neighbours - the rule enforced by
                scripts/phase5b_serve_seed.mask_violations).
    pose        the hitter's 17 COCO joints x (x_rel, y_rel, visibility): the 51 pose columns of
                the same window, re-arranged to [31, 17, 3] for the graph encoder.
    shuttle     the shuttle and shuttle-player interaction columns of the same window, plus the
                shuttle DETECTOR confidence read from the perception record (not a feature).
    racket      the only new evidence: per frame, the racket detector box nearest the hitter's
                box (project hitter association), relative to that box. Racket association is
                disabled in the pipeline, so nothing more is claimed.
    context     player/opponent court geometry columns of the same window. Rally context is
                UNAVAILABLE: rally segmentation is disabled in config/unified_pipeline.yaml.

MASKS, NOT FILLS
    Masked entries keep whatever the builder wrote (0.0) AND carry mask 0; encoders multiply by
    the mask and never treat a masked value as an observation.
"""
from __future__ import annotations

import collections
import gzip
import json
import os
import sys
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.stroke_multimodal import config as C                           # noqa: E402

ADAPTER_VERSION = "stroke_multimodal_input/1"
KINEMATIC_V = ("vx", "vy", "speed", "dir_sin", "dir_cos")
KINEMATIC_A = ("ax", "ay", "accel")
SHUTTLE_COLS = ["shuttle.court_x", "shuttle.court_y", "shuttle.vx", "shuttle.vy",
                "shuttle.speed", "shuttle.ax", "shuttle.ay", "shuttle.accel", "shuttle.dir_sin",
                "shuttle.dir_cos", "interaction.shuttle_to_nearest_wrist",
                "interaction.shuttle_to_player_feet", "interaction.shuttle_to_player_torso",
                "interaction.shuttle_signed_net_distance", "interaction.shuttle_minus_player_y",
                "interaction.shuttle_above_player_head"]
SHUTTLE_EXTRA = ["shuttle.detector_confidence"]
CONTEXT_COLS = ["player.court_x", "player.court_y", "opponent.present", "opponent.court_x",
                "opponent.court_y", "opponent.distance_to_player",
                "interaction.player_signed_net_distance", "context.court_valid"]
RACKET_COLS = ["racket.rel_x", "racket.rel_y", "racket.width", "racket.height",
               "racket.confidence"]
MODALITIES = ("engineered", "pose", "trajectory", "context")
INTERACTION_NEEDS = {
    "interaction.shuttle_to_nearest_wrist": ("shuttle", "player"),
    "interaction.shuttle_to_player_feet": ("shuttle", "player"),
    "interaction.shuttle_to_player_torso": ("shuttle", "player"),
    "interaction.shuttle_signed_net_distance": ("shuttle",),
    "interaction.player_signed_net_distance": ("player",),
    "interaction.shuttle_minus_player_y": ("shuttle", "player"),
    "interaction.shuttle_above_player_head": ("shuttle", "player"),
}


class AdapterError(ValueError):
    """The input does not satisfy the window/feature contract."""


@dataclass
class StrokeSample:
    sample_id: str
    video_id: str
    match_id: str
    player_id: Optional[str]
    contact_frame: int
    class_id: Optional[int]
    engineered_features: np.ndarray          # [31, 104]
    engineered_mask: np.ndarray              # [31, 104] bool
    pose: np.ndarray                         # [31, 17, 3]
    pose_mask: np.ndarray                    # [31, 17]
    shuttle: np.ndarray                      # [31, S]
    shuttle_mask: np.ndarray                 # [31, S]
    racket: np.ndarray                       # [31, R]
    racket_mask: np.ndarray                  # [31, R]
    context: np.ndarray                      # [31, Ctx]
    context_mask: np.ndarray                 # [31, Ctx]
    evidence: Dict[str, str] = field(default_factory=dict)


# ==================================================================== masks
def _presence(X, idx, name):
    return X[:, idx[name]] > 0.5


def engineered_mask(X: np.ndarray, names: Sequence[str]) -> np.ndarray:
    """
    [31, 104] bool, True where the value is MEASURED under the builder's contract.
    Presence flags and context columns are always measured (they ARE the evidence of absence).
    """
    X = np.asarray(X)
    if X.shape != (C.WINDOW, C.N_FEATURES):
        raise AdapterError("expected [31, 104], got %s" % (X.shape,))
    idx = {n: i for i, n in enumerate(names)}
    T = X.shape[0]
    pres = {g: _presence(X, idx, g + ".present") for g in ("player", "shuttle", "opponent")}

    def kin(group, field_):
        p = pres[group]
        out = p.copy()
        for t in range(T):
            if p[t]:
                continue
            if field_ in KINEMATIC_V:
                out[t] = 0 < t < T - 1 and p[t - 1] and p[t + 1]
            else:
                out[t] = bool(p[max(0, t - 2):min(T, t + 2)].any())
        return out
    M = np.zeros_like(X, dtype=bool)
    vis_idx = {n.split(".")[1]: idx[n] for n in names if n.endswith(".visibility")}
    for j, n in enumerate(names):
        head, *rest = n.split(".")
        last = n.split(".")[-1]
        if n in ("player.present", "shuttle.present", "opponent.present") or head == "context":
            M[:, j] = True
        elif head == "pose":
            joint = rest[0]
            if last == "visibility":
                M[:, j] = pres["player"]
            else:
                M[:, j] = pres["player"] & (X[:, vis_idx[joint]] > 0)
        elif head in ("player", "shuttle"):
            M[:, j] = kin(head, last) if last in KINEMATIC_V + KINEMATIC_A else pres[head]
        elif head == "joint":
            M[:, j] = (kin("player", "accel") if last == "accel" else
                       kin("player", "speed") if last == "speed" else pres["player"])
        elif head == "opponent":
            M[:, j] = pres["opponent"] & (pres["player"] if last == "distance_to_player"
                                          else True)
        elif head == "interaction":
            need = INTERACTION_NEEDS[n]
            m = np.ones(T, dtype=bool)
            for g in need:
                m &= pres[g]
            M[:, j] = m
        else:
            raise AdapterError("feature %s has no mask rule" % n)
    return M


# ==================================================================== streams from the window
def pose_stream(X, M, names):
    from src.stroke.court_frame import KEYPOINT_NAMES
    idx = {n: i for i, n in enumerate(names)}
    P = np.zeros((C.WINDOW, len(KEYPOINT_NAMES), 3), np.float32)
    PM = np.zeros((C.WINDOW, len(KEYPOINT_NAMES)), bool)
    for k, j in enumerate(KEYPOINT_NAMES):
        for c, f in enumerate(("x_rel", "y_rel", "visibility")):
            P[:, k, c] = X[:, idx["pose.%s.%s" % (j, f)]]
        PM[:, k] = M[:, idx["pose.%s.x_rel" % j]] & M[:, idx["pose.%s.y_rel" % j]]
    return P, PM


def columns(X, M, names, cols):
    idx = {n: i for i, n in enumerate(names)}
    ii = [idx[c] for c in cols]
    return X[:, ii].astype(np.float32), M[:, ii]


# ==================================================================== streams from perception
def _records(path):
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        d = json.load(fh)
    return {r["frame_index"]: r for r in d["records"] if isinstance(r.get("frame_index"), int)}


def racket_and_shuttle_conf(by_frame: Dict[int, dict], window: Sequence[int], side: str,
                            contact: int, event_id: str):
    """
    Racket stream [31, 5] + mask, and shuttle detector confidence [31, 1] + mask, from the
    perception records of THIS window. The hitter box per frame uses the project's own
    association (court_frame.associate_hitter on the contact-local court, as QC does).
    """
    from src.stroke.court_frame import associate_hitter
    from src.stroke.stroke_inference import perception_to_evidence
    from streamlit_app.services.contact_stroke_service import court_frame_for
    frames = list(range(window[0], window[1] + 1))
    if len(frames) != C.WINDOW:
        raise AdapterError("window %s is not 31 frames" % (window,))
    recs = [by_frame[f] for f in frames if f in by_frame]
    court = court_frame_for(event_id, sorted(recs, key=lambda r: abs(r["frame_index"] - contact)))
    poses, _, _ = perception_to_evidence(recs)
    Rk = np.zeros((C.WINDOW, len(RACKET_COLS)), np.float32)
    RM = np.zeros((C.WINDOW, len(RACKET_COLS)), bool)
    SC = np.zeros((C.WINDOW, 1), np.float32)
    SM = np.zeros((C.WINDOW, 1), bool)
    for t, f in enumerate(frames):
        r = by_frame.get(f)
        if r is None:
            continue
        s = r.get("shuttle")
        if s and s.get("confidence") is not None:
            SC[t, 0], SM[t, 0] = float(s["confidence"]), True
        if court is None or side not in ("top", "bottom"):
            continue
        hit = associate_hitter(poses.get(f) or [], side, court)["hitter"]
        if hit is None:
            continue
        bx = hit["bbox"]
        H = max(1.0, float(bx[3]) - float(bx[1]))
        cx, cy = (bx[0] + bx[2]) / 2.0, (bx[1] + bx[3]) / 2.0
        rk = [q for q in (r.get("rackets") or []) if q.get("bbox")]
        if not rk:
            continue
        q = min(rk, key=lambda q: ((q["bbox"][0] + q["bbox"][2]) / 2 - cx) ** 2
                + ((q["bbox"][1] + q["bbox"][3]) / 2 - cy) ** 2)
        b = q["bbox"]
        Rk[t] = [((b[0] + b[2]) / 2 - cx) / H, ((b[1] + b[3]) / 2 - cy) / H,
                 (b[2] - b[0]) / H, (b[3] - b[1]) / H, float(q.get("confidence") or 0.0)]
        RM[t] = True
    return Rk, RM, SC, SM, court is not None


def evidence_of(mask: np.ndarray, available_source: bool, min_frames: int = 1) -> str:
    """Modality-level evidence in the project vocabulary."""
    if not available_source:
        return "UNAVAILABLE"
    frames = mask.reshape(mask.shape[0], -1).any(1).sum()
    return "MEASURED" if frames >= min_frames else "MISSING"


def make_sample(X, meta: Dict[str, Any], by_frame: Optional[Dict[int, dict]] = None,
                names: Optional[Sequence[str]] = None) -> StrokeSample:
    """One window -> StrokeSample. `by_frame` is the perception record map (None = no cache)."""
    names = names or C.feature_schema()["names"]
    X = np.asarray(X, np.float32)
    if X.shape != (C.WINDOW, C.N_FEATURES) or not np.isfinite(X).all():
        raise AdapterError("engineered window must be a finite [31, 104] array")
    M = engineered_mask(X, names)
    P, PM = pose_stream(X, M, names)
    S, SMk = columns(X, M, names, SHUTTLE_COLS)
    Cx, CM = columns(X, M, names, CONTEXT_COLS)
    if by_frame is not None:
        Rk, RM, SC, SCM, _ = racket_and_shuttle_conf(by_frame, meta["window"], meta.get("side"),
                                                     meta["contact_frame"], meta["event_id"])
    else:
        Rk = np.zeros((C.WINDOW, len(RACKET_COLS)), np.float32)
        RM = np.zeros_like(Rk, dtype=bool)
        SC = np.zeros((C.WINDOW, 1), np.float32)
        SCM = np.zeros_like(SC, dtype=bool)
    S = np.concatenate([S, SC], 1)
    SMk = np.concatenate([SMk, SCM], 1)
    cls = meta.get("class")
    ev = {"engineered_features": "MEASURED",
          "pose": evidence_of(PM, True, 16), "shuttle": evidence_of(SMk[:, :1], True, 1),
          "racket": evidence_of(RM, by_frame is not None, 1),
          "context": evidence_of(CM, True, 1), "rally_context": "UNAVAILABLE"}
    return StrokeSample(
        sample_id=meta["event_id"], video_id=str(meta.get("canonical_video") or
                                                 meta.get("video_path")),
        match_id=str(meta.get("match_id")), player_id=meta.get("hitter"),
        contact_frame=int(meta["contact_frame"]),
        class_id=C.CLASS_KEYS.index(cls) if cls in C.CLASS_KEYS else None,
        engineered_features=X, engineered_mask=M, pose=P, pose_mask=PM, shuttle=S,
        shuttle_mask=SMk, racket=Rk, racket_mask=RM, context=Cx, context_mask=CM, evidence=ev)


# ==================================================================== corpus
ARRAYS = ("engineered_features", "engineered_mask", "pose", "pose_mask", "shuttle",
          "shuttle_mask", "racket", "racket_mask", "context", "context_mask")


def build_corpus(features_npz: str, metadata_jsonl: str, out_npz: str,
                 root: str = ROOT) -> Dict[str, Any]:
    """
    A whole feature-ready corpus -> one multimodal npz (each perception cache read once).
    The engineered arrays are copied bit-for-bit from the source artifact.
    """
    z = np.load(features_npz)
    X = z["X"]
    keys = [str(k) for k in z["keys"]]
    meta = {}
    with open(metadata_jsonl, encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                r = json.loads(line)
                meta[r["event_id"]] = r
    by_cache = collections.defaultdict(list)
    for i, k in enumerate(keys):
        by_cache[meta[k].get("perception_cache")].append(i)
    out = {a: [None] * len(keys) for a in ARRAYS}
    ev = [None] * len(keys)
    for cache, ii in by_cache.items():
        path = os.path.join(root, cache) if cache else None
        recs = _records(path) if path and os.path.exists(path) else None
        for i in ii:
            s = make_sample(X[i], meta[keys[i]], recs)
            for a in ARRAYS:
                out[a][i] = getattr(s, a)
            ev[i] = s.evidence
    arrays = {a: np.stack(v) for a, v in out.items()}
    cls = np.array([C.CLASS_KEYS.index(meta[k]["class"]) for k in keys], np.int64)
    side = {k: {"video": str(meta[k].get("canonical_video")), "match": str(meta[k].get(
        "match_id")), "partition": meta[k].get("existing_bfmd_split_partition"),
        "dataset": meta[k].get("dataset"), "fps": meta[k].get("fps"),
        "players": meta[k].get("players_in_match") or [], "hitter": meta[k].get("hitter")}
        for k in keys}
    np.savez_compressed(out_npz, keys=np.array(keys), class_id=cls, **arrays)
    sidecar = {"adapter_version": ADAPTER_VERSION, "source_features": features_npz,
               "source_metadata": metadata_jsonl,
               "source_features_sha256": C.sha256_file(features_npz),
               "feature_schema": C.feature_schema()["sha256"],
               "shuttle_cols": SHUTTLE_COLS + SHUTTLE_EXTRA, "racket_cols": RACKET_COLS,
               "context_cols": CONTEXT_COLS, "rows": side, "evidence": dict(zip(keys, ev))}
    with open(out_npz + ".meta.json", "w", encoding="utf-8") as fh:
        json.dump(sidecar, fh, ensure_ascii=False)
    return sidecar
