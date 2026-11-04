"""
The stroke of the ATTRIBUTED hitter (`doubles_hitter_stroke/2`).

WHOSE STROKE
    The window is built from one track's rows: the track the side-first attribution named. An
    UNKNOWN hitter gets no stroke, because a stroke with no owner would have to be somebody's guess.
    A wrongly attributed hitter is not corrected here: the stroke read is that track's, and the
    record says which track it was. The served classifier does the opposite on doubles frames: it
    keeps the two players at the court-y extremes, so it reads the partner standing further back,
    whoever hit.

THE WINDOW
    src/doubles_stroke/features.py: src/stroke/feature_builder's window of the named track's
    measured pose rows and OBSERVED shuttle points, without its single-opponent columns, plus where
    the partner and both opponents stand (31 x 122, `doubles_stroke_features/1`). Below the declared
    minimum of pose or shuttle evidence there is no window, and the contact reads UNKNOWN.

WHAT CAN RUN
    Only a checkpoint the owner named in config/doubles_stroke_model.json (absent today), with the
    sha256 it was approved under, loaded with `weights_only=True`. Its classes must be exactly the
    labels of the owner-approved taxonomy (config/doubles_stroke_taxonomy.json, absent today), in the
    same order, and the checkpoint must say it was trained on this feature schema. Nothing falls
    back to another model. Without one, every contact reads UNKNOWN and says why.

ONE RECORD PER ATTRIBUTED CONTACT
    event_id, frame, hitter_track_id, hitter_stable_player_id (the identity layer's, or null with
    the reason), hitter_attribution_status and confidence, stroke, confidence, status,
    abstention_reason (null only when a stroke is named), model_version, and the evidence counts.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
from typing import Any, Callable, Dict, List, Optional

VERSION = "doubles_hitter_stroke/2"
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CONFIG_PATH = os.path.join(ROOT, "config", "doubles_stroke_model.json")
RUNS_DIR = os.path.join(ROOT, "outputs", "doubles_stroke", "runs")
UNKNOWN = "UNKNOWN"

M_NOT_TRAINED = "NOT_TRAINED"
M_NOT_APPROVED = "TRAINED_NOT_APPROVED"
M_BAD_CONFIG = "CONFIG_INVALID"
M_NO_TAXONOMY = "TAXONOMY_NOT_APPROVED"
M_CLASSES = "MODEL_CLASSES_ARE_NOT_THE_APPROVED_TAXONOMY"
M_NOT_THE_BYTES = "CHECKPOINT_NOT_THE_APPROVED_BYTES"
M_LOAD_FAILED = "CHECKPOINT_LOAD_FAILED"
M_READY = "READY"

S_CLASSIFIED = "CLASSIFIED"
S_HITTER_UNKNOWN = "HITTER_UNKNOWN"
S_NO_MODEL = "MODEL_UNAVAILABLE"
S_NO_COURT = "COURT_UNAVAILABLE_FOR_SHOT"
S_NO_FRAME_SIZE = "FRAME_SIZE_UNAVAILABLE"
S_WINDOW = "WINDOW_UNAVAILABLE"
S_LOW = "UNKNOWN_LOW_CONFIDENCE"
S_FAILED = "INFERENCE_FAILED"


def _sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


class CheckpointRefused(ValueError):
    """The approved bytes are not a model for this taxonomy and this feature schema."""


def model_status(config_path: Optional[str] = None, runs_dir: Optional[str] = None,
                 taxonomy_path: Optional[str] = None) -> Dict[str, Any]:
    """What the dashboard reports. Reads the owner's config, the approved taxonomy and the
    checkpoint's bytes; loads nothing."""
    path = config_path or CONFIG_PATH
    if not os.path.isfile(path):
        trained = os.path.isdir(runs_dir or RUNS_DIR) and bool(os.listdir(runs_dir or RUNS_DIR))
        return {"status": M_NOT_APPROVED if trained else M_NOT_TRAINED, "checkpoint": None,
                "classes": None}
    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
        checkpoint, sha = doc["checkpoint"], str(doc["checkpoint_sha256"]).lower()
        classes = list(doc["classes"])
        approved_by = doc["approved_by"]
        threshold = float(doc["confidence_threshold"])
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return {"status": M_BAD_CONFIG, "checkpoint": None, "classes": None,
                "reason": type(exc).__name__}
    if not approved_by or len(classes) < 2:
        return {"status": M_BAD_CONFIG, "checkpoint": None, "classes": None}
    from src.doubles_stroke import training as TR
    taxonomy = TR.approved_taxonomy(taxonomy_path)
    if taxonomy["status"] != TR.PASS:
        return {"status": M_NO_TAXONOMY, "checkpoint": None, "classes": classes,
                "reason": taxonomy["reason"]}
    if classes != taxonomy["labels"]:
        return {"status": M_CLASSES, "checkpoint": None, "classes": classes,
                "reason": "approved labels, in order: %s" % ",".join(taxonomy["labels"])}
    full = checkpoint if os.path.isabs(checkpoint) else os.path.join(ROOT, checkpoint)
    if not os.path.isfile(full) or _sha256(full) != sha:
        return {"status": M_NOT_THE_BYTES, "checkpoint": None, "classes": classes}
    return {"status": M_READY, "checkpoint": full, "classes": classes, "sha256": sha,
            "confidence_threshold": threshold,
            "confidence_meaning": "UNCALIBRATED_MODEL_SCORE_NOT_A_PROBABILITY"}


def load_model(status: Dict[str, Any]) -> Callable[[Any], List[float]]:
    """A callable from one window to class scores. Only ever called on a READY status. The bytes
    must say they are a model of these classes, in this order, on this feature schema."""
    import torch
    from src.doubles_stroke import features as DF
    from src.stroke import model as M
    payload = torch.load(status["checkpoint"], map_location="cpu", weights_only=True)
    if list(payload.get("classes") or []) != list(status["classes"]):
        raise CheckpointRefused("CHECKPOINT_CLASSES_DIFFER_FROM_THE_APPROVED_CLASSES")
    if payload.get("feature_schema") != DF.FEATURE_SCHEMA or \
            int(payload.get("n_features") or 0) != DF.N_FEATURES:
        raise CheckpointRefused("CHECKPOINT_NOT_TRAINED_ON_%s" % DF.FEATURE_SCHEMA)
    net = M.build_model(payload["arch"], len(status["classes"]), int(payload["window"]),
                        int(payload["n_features"]), "doubles_first_party", payload["window_mode"],
                        int(payload["hidden"]), float(payload["dropout"]))
    net.load_state_dict(payload["state_dict"], strict=True)
    net.eval()

    def predict(window) -> List[float]:
        with torch.no_grad():
            x = torch.as_tensor(window, dtype=torch.float32).unsqueeze(0)
            return torch.softmax(net(x), dim=1)[0].tolist()

    return predict


def side_at_contact(ctx, court, frame: int, track_id: int) -> Optional[str]:
    """The half this track's measured pose stands on at the contact. None without one row and a
    pose: an annotation names a track, not a side, and the window builder asks for the side."""
    from src.stroke.court_frame import pose_feet_image
    from src.stroke.stroke_inference import perception_pose_to_evidence
    rows = [r for r in (ctx.by_frame.get(frame) or {}).get("players") or [] if isinstance(r, dict)
            and r.get("local_track_id") == track_id]
    if len(rows) != 1 or rows[0].get("provenance") == "predicted" or \
            not (rows[0].get("pose") or {}).get("keypoints"):
        return None
    try:
        feet = pose_feet_image(perception_pose_to_evidence(rows[0]))
    except (TypeError, ValueError):
        return None
    if feet is None:
        return None
    y = court.to_court(*feet)[1]
    return court.side_of(y) if math.isfinite(y) else None


def hitter_window(ctx, court, frame_wh, frame: int, track_id: int, side: Optional[str]
                  ) -> Dict[str, Any]:
    """The feature window of ONE track around a contact, from measured rows and observed points."""
    from src.contact_events import shuttle_trajectory as ST
    from src.stroke import feature_builder as FB
    from src.stroke.court_frame import CourtFrame
    from src.stroke.stroke_inference import perception_pose_to_evidence
    lo, hi = frame - FB.DEFAULT_PRE, frame + FB.DEFAULT_POST
    sized = CourtFrame(court.video_id, court.quad, net=None, width=frame_wh[0], height=frame_wh[1],
                       source=court.source)
    poses, shuttle, valid = {}, {}, {}
    measured = observed = 0
    for g in range(lo, hi + 1):
        rec = ctx.by_frame.get(g) or {}
        rows = [r for r in rec.get("players") or [] if isinstance(r, dict)
                and r.get("local_track_id") == track_id]
        row = rows[0] if len(rows) == 1 else None
        ev = None
        if row is not None and row.get("provenance") != "predicted" and \
                (row.get("pose") or {}).get("keypoints"):
            try:
                ev = perception_pose_to_evidence(row)
            except (TypeError, ValueError):
                ev = None
        poses[g] = [ev] if ev is not None else []
        measured += ev is not None
        pt = ST.point(ctx.traj, g, ctx.idx)
        if pt["status"] == ST.OBSERVED and pt.get("x") is not None and pt.get("y") is not None:
            shuttle[g] = {"x": float(pt["x"]), "y": float(pt["y"]), "frame_id": g}
            observed += 1
        valid[g] = bool((rec.get("court") or {}).get("valid"))
    builder = FB.WindowBuilder(sized, fps=float(ctx.fps), mode=FB.MODE_OFFLINE)
    return {"built": builder.build(frame, side, poses, shuttle, valid), "track_id": track_id,
            "measured_pose_frames": measured, "observed_shuttle_frames": observed,
            "window": [lo, hi]}


def stable_id_at(ctx, frame: int, track_id: Any) -> Dict[str, Any]:
    """The identity layer's stable player id for this track at the contact, or null and why. A
    track id is never turned into a person here."""
    if not isinstance(track_id, int):
        return {"id": None, "reason": S_HITTER_UNKNOWN}
    rows = [r for r in (ctx.by_frame.get(frame) or {}).get("players") or []
            if isinstance(r, dict) and r.get("local_track_id") == track_id]
    if len(rows) != 1:
        return {"id": None, "reason": "HITTER_TRACK_NOT_IN_THE_CONTACT_FRAME"}
    ident = rows[0].get("identity")
    if not isinstance(ident, dict):
        return {"id": None, "reason": "IDENTITY_LAYER_NOT_IN_THIS_RESULT"}
    sid = ident.get("stable_player_id")
    if not isinstance(sid, str) or not sid:
        return {"id": None, "reason": "NO_STABLE_ID_FOR_THIS_TRACK:%s"
                % (ident.get("identity_status") or "UNSTATED")}
    return {"id": sid, "reason": None}


def model_version(status: Dict[str, Any]) -> str:
    """Which model produced (or could not produce) a record: layer, features, checkpoint bytes."""
    from src.doubles_stroke import features as DF
    sha = status.get("sha256")
    ck = ("checkpoint:%s" % sha[:12]) if status.get("status") == M_READY and sha else \
        "no_model:%s" % status.get("status")
    return "%s+%s+%s" % (VERSION, DF.FEATURE_SCHEMA, ck)


def classify_one(rec: Dict[str, Any], ctx, frame_wh, status: Dict[str, Any],
                 predict: Optional[Callable[[Any], List[float]]]) -> Dict[str, Any]:
    """One contact's stroke. Hitter and stroke stay separate: this reads `rec`, never changes it."""
    from src.doubles_stroke import features as DF
    frame = int(rec["frame"])
    ident = stable_id_at(ctx, frame, rec.get("track_id"))
    out: Dict[str, Any] = {"event_id": rec.get("event_id"), "frame": frame,
                           "hitter_track_id": rec.get("track_id"),
                           "hitter_stable_player_id": ident["id"],
                           "hitter_identity_reason": ident["reason"],
                           "hitter_attribution_status": rec.get("attribution"),
                           "hitter_attribution_confidence": rec.get("confidence"),
                           "stroke": UNKNOWN, "confidence": None, "status": None, "reasons": [],
                           "abstention_reason": None, "model_version": model_version(status)}

    def abstain(state: str, reasons: List[str]) -> Dict[str, Any]:
        out["status"], out["reasons"] = state, list(reasons)
        out["abstention_reason"] = (reasons or [state])[0]
        return out

    if rec.get("attribution") != "TRACK" or not isinstance(rec.get("track_id"), int):
        return abstain(S_HITTER_UNKNOWN, [rec.get("abstention_reason") or S_HITTER_UNKNOWN])
    if predict is None:
        return abstain(S_NO_MODEL, [status["status"]])
    run = ctx.run_for(frame)
    court = ctx.court_for(run)
    if court is None:
        return abstain(S_NO_COURT, [])
    if not frame_wh:
        return abstain(S_NO_FRAME_SIZE, [])
    built = DF.build(ctx, court, frame_wh, frame, int(rec["track_id"]), rec.get("side"))
    out["evidence"] = {**built["evidence"], "roles": built["roles"],
                       "role_reasons": built["role_reasons"]}
    if built["features"] is None:
        return abstain(S_WINDOW, [built["reason"] or S_WINDOW])
    try:
        scores = [float(v) for v in predict(built["features"])]
    except Exception as exc:                                              # noqa: BLE001
        return abstain(S_FAILED, [type(exc).__name__])
    classes = status["classes"]
    if len(scores) != len(classes) or not all(math.isfinite(v) for v in scores):
        return abstain(S_FAILED, ["MODEL_OUTPUT_DOES_NOT_MATCH_ITS_CLASSES"])
    best = max(range(len(scores)), key=lambda i: scores[i])
    out["confidence"] = round(scores[best], 4)
    out["confidence_meaning"] = status.get("confidence_meaning")
    if scores[best] < float(status.get("confidence_threshold") or 0.0):
        return abstain(S_LOW, [])
    out["stroke"] = classes[best]
    out["status"] = S_CLASSIFIED
    return out


def layer(ctx, attribution: Dict[str, Any], status: Optional[Dict[str, Any]] = None,
          predict: Optional[Callable[[Any], List[float]]] = None) -> Dict[str, Any]:
    """The additive block: one record per attributed contact. A load failure is reported, and no
    other model stands in for it."""
    status = status or model_status()
    if predict is None and status["status"] == M_READY:
        try:
            predict = load_model(status)
        except Exception as exc:                                          # noqa: BLE001
            status = {**status, "status": M_LOAD_FAILED,
                      "reason": str(exc) if isinstance(exc, CheckpointRefused)
                      else type(exc).__name__}
    wh = (ctx.frame_geometry or {}).get("frame_wh")
    frame_wh = wh if isinstance(wh, (list, tuple)) and len(wh) == 2 else None
    records = [classify_one(r, ctx, frame_wh, status, predict)
               for r in attribution.get("records") or []]
    return {"available": True, "state": "OK", "schema": VERSION,
            "model_status": {k: status.get(k) for k in ("status", "classes", "sha256", "reason")},
            "model_version": model_version(status),
            "records": records, "label": "UNVERIFIED",
            "metrics": {"stroke_accuracy": "NOT_MEASURED",
                        "why": "no independently annotated doubles footage exists to score it on"}}
