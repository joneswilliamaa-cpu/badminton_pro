"""
Four-player stroke adapter (`four_player_stroke_adapter/1`): one hit event and the four-player
tracking records -> the input of the served two-player temporal classifier (src/stroke), or an
explicit rejection. DISABLED by default; nothing in the perception pipeline, the router or a
dashboard imports this module.

    verify_hit()             the hit event's own fields (frame, anchor status, timestamp)
    hitter                   DoublesStrokePipeline.attribute_hitter - the existing rule
                             (src/contact_events/doubles_attribution), unchanged
    track checks             the attributed TRACKER ID must be one track for the whole window
    build_hitter_window()    the unchanged feature builder (src/stroke/feature_builder), given
                             ONLY that track's own rows - a single-hitter view
    gates                    model permission and the opponent representation
    classifier               the unchanged StrokeClassifier.classify_contact, never modified

WHY THE CLASSIFIER IS NEVER GIVEN FOUR-PLAYER FRAMES
    The builder binds a contact's side to the ONE pose on that side and follows it through the
    window by nearest feet; pose rows carry no identity there. With two players per half that is
    AMBIGUOUS_SAME_SIDE, and with the partner's pose missing it would accept the partner. Here
    the hitter is a tracker id decided beforehand, and each frame of the view holds that id's own
    row or nothing: the association has one candidate, and the nearest-feet link can only take
    that row. A frame without the hitter's measured row is a missing frame. No other player's
    row is ever used in its place.

THE OPPONENT GROUP IS NOT FILLED, AND THAT IS NOT YET ALLOWED
    The classifier's last-but-one feature group is ONE opponent: `opponent.present`, its feet in
    court coordinates, and its distance to the hitter (OPPONENT_FEATURES; columns 97-100 of
    104). The builder fills it only when exactly one other pose row exists. Doubles has two
    opponents, so choosing one, or averaging them, would be an invented value. The single-hitter
    view leaves the group at the builder's own missing-value form (present = 0, values 0).
    Whether the classifier's answers survive that is UNMEASURED, so an event is REJECTED
    (OPPONENT_MASKING_NOT_VALIDATED) unless a validation record for this exact checkpoint is
    supplied. `compare_opponent_masking` is the experiment that would produce the evidence, on
    labelled singles windows only; it is never a doubles evaluation.

MODEL PERMISSION
    The served checkpoint was fitted on BFMD. production_model_manifest.json records its licence
    status as UNRESOLVED, so weights from a licence-blocked corpus are never run here and
    `load_served_classifier` refuses. No licence value is recognised as permitting: the owner
    decides that vocabulary, and this gate changes with it under review. Software tests use
    synthetic untrained weights (SYNTHETIC_SOURCE); their output is SOFTWARE_TEST_ONLY, kept
    apart from `stroke`, and is never a prediction.

LABELS
    A prediction is a label of the checkpoint's own source taxonomy. It is never mapped to the
    production classes, and `validated` is always False.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
from typing import Any, Dict, Iterable, List, Optional, Sequence

from src.stroke_doubles import pipeline as P

VERSION = "four_player_stroke_adapter/1"
RESULT_SCHEMA = "four_player_stroke_adapter_result/1"
CONFIG_SCHEMA = "four_player_stroke_adapter_config/1"
MASKING_VALIDATION_SCHEMA = "opponent_masking_validation/1"
MASKING_PROTOCOL = "opponent_masking_compatibility/1"

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CONFIG_PATH = os.path.join(ROOT, "config", "four_player_stroke_adapter.json")
MODEL_MANIFEST = os.path.join(ROOT, "production_model_manifest.json")

DEFAULTS = {"enabled": False, "opponent_masking_validation": None}

# src/stroke/temporal_dataset builds every training window with fps=30.0, and the window is
# counted in frames, so another rate is another time span. DECLARED refusal bounds, not fitted:
# 0.5 admits 29.97; nothing is resampled.
TRAINING_FPS = 30.0
FPS_TOLERANCE = 0.5
# DECLARED, not fitted: a box centre that moves more than half its own height between two
# consecutive frames is not one person (about 25 m/s for a 1.7 m box). It only ever refuses.
MAX_STEP_BOX_HEIGHTS = 0.5

OPPONENT_FEATURES = ("opponent.present", "opponent.court_x", "opponent.court_y",
                     "opponent.distance_to_player")
LICENCE_UNRESOLVED = "UNRESOLVED"
SYNTHETIC_SOURCE = "SYNTHETIC_UNTRAINED"
PURPOSE_TEST = "synthetic_test"
PURPOSE_INFERENCE = "inference"
PURPOSES = (PURPOSE_TEST, PURPOSE_INFERENCE)
HALF_OF_SIDE = {v: k for k, v in P.K.SIDE_OF_HALF.items()}        # FAR -> top, NEAR -> bottom

DISABLED = "DISABLED"
REJECTED = "REJECTED"
ABSTAINED = "ABSTAINED"
SOFTWARE_TEST_ONLY = "SOFTWARE_TEST_ONLY"
PREDICTED_UNVALIDATED = "PREDICTED_UNVALIDATED"
ERROR = "ERROR"
STATUSES = (DISABLED, REJECTED, ABSTAINED, SOFTWARE_TEST_ONLY, PREDICTED_UNVALIDATED, ERROR)
STAGES = ("PURPOSE", "VIDEO", "EVENT", "WINDOW", "COURT", "TIMESTAMPS", "HITTER", "TRACK",
          "POSE", "SHUTTLE", "FEATURES", "MODEL_PERMISSION", "OPPONENT_REPRESENTATION",
          "CLASSIFIER")


class ModelUseBlocked(PermissionError):
    pass


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


# ------------------------------------------------------------------ configuration and records
def load_config(path: str = CONFIG_PATH) -> Dict[str, Any]:
    """Fail CLOSED: an unreadable or inconsistent file means disabled, with the reasons."""
    try:
        with open(path, encoding="utf-8") as fh:
            raw = json.load(fh)
        if not isinstance(raw, dict):
            raise ValueError("not an object")
    except (OSError, ValueError) as exc:
        return {**DEFAULTS, "config_problems": ["CONFIG_UNREADABLE:%s" % type(exc).__name__]}
    cfg = {**DEFAULTS, **raw}
    problems = []
    if not isinstance(cfg.get("enabled"), bool):
        problems.append("ENABLED_NOT_A_BOOLEAN")
    v = cfg.get("opponent_masking_validation")
    if v is not None and not isinstance(v, dict):
        problems.append("MASKING_VALIDATION_NOT_AN_OBJECT")
    if problems:
        cfg["enabled"] = False
    cfg["config_problems"] = problems
    return cfg


def read_manifest(path: str = MODEL_MANIFEST) -> Optional[Dict[str, Any]]:
    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return None
    return doc if isinstance(doc, dict) else None


def checkpoint_identity(manifest_path: str = MODEL_MANIFEST) -> Dict[str, Any]:
    """The served checkpoint's bytes against the manifest's recorded hash. The file is hashed,
    never opened as a model."""
    m = read_manifest(manifest_path) or {}
    served = m.get("currently_served_checkpoint") or {}
    rel = str(served.get("path") or "").replace("\\", "/")
    full = os.path.join(os.path.dirname(os.path.abspath(manifest_path)), rel) if rel else None
    out = {"path": rel or None, "manifest_sha256": served.get("sha256"), "present": False,
           "bytes": None, "sha256": None, "matches_manifest": False}
    if full and os.path.isfile(full):
        h = hashlib.sha256()
        with open(full, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
        out.update({"present": True, "bytes": os.path.getsize(full), "sha256": h.hexdigest()})
        out["matches_manifest"] = bool(out["manifest_sha256"]) and \
            out["sha256"] == out["manifest_sha256"]
    return out


def checkpoint_permission(manifest_path: str = MODEL_MANIFEST) -> Dict[str, Any]:
    """Whether trained weights may be run, from the model manifest's own record. No value is
    recognised as permitting, so this is blocked until the owner resolves the licence."""
    m = read_manifest(manifest_path)
    if m is None:
        return {"permitted": False, "licence_status": None,
                "reasons": ["MODEL_MANIFEST_UNREADABLE"]}
    status = m.get("license_status")
    reasons = ["CHECKPOINT_LICENCE_UNRESOLVED"] if status == LICENCE_UNRESOLVED else \
        ["CHECKPOINT_LICENCE_STATUS_NOT_RECOGNISED:%s" % status]
    return {"permitted": False, "licence_status": status,
            "redistribution_status": m.get("redistribution_status"), "reasons": reasons}


def masking_validation_problems(record: Any, checkpoint_sha256: Optional[str]) -> List[str]:
    """What a record must state before the masked opponent group may reach trained weights."""
    if record is None:
        return ["OPPONENT_MASKING_NOT_VALIDATED"]
    if not isinstance(record, dict) or record.get("schema") != MASKING_VALIDATION_SCHEMA:
        return ["MASKING_VALIDATION_NOT_A_%s" % MASKING_VALIDATION_SCHEMA]
    out = []
    if record.get("protocol") != MASKING_PROTOCOL:
        out.append("MASKING_VALIDATION_PROTOCOL_MISMATCH")
    if not checkpoint_sha256 or record.get("checkpoint_sha256") != checkpoint_sha256:
        out.append("MASKING_VALIDATION_FOR_ANOTHER_CHECKPOINT")
    if record.get("evaluated_on") != "AUTHORISED_LABELLED_SINGLES":
        out.append("MASKING_VALIDATION_DATA_NOT_AUTHORISED_SINGLES")
    if record.get("is_doubles_evaluation") is not False:
        out.append("MASKING_VALIDATION_MUST_NOT_CLAIM_A_DOUBLES_EVALUATION")
    if record.get("decision") != "MASKING_ACCEPTED_BY_OWNER" or \
            not isinstance(record.get("owner_approval_reference"), str) or \
            not record["owner_approval_reference"].strip():
        out.append("MASKING_VALIDATION_WITHOUT_OWNER_DECISION")
    return out


# ------------------------------------------------------------------ the classifier's contract
def opponent_columns() -> List[int]:
    """The opponent group's columns, by NAME. A changed builder schema raises: the adapter must
    never keep masking whatever happens to sit at fixed positions."""
    from src.stroke import feature_builder as FB
    cols = [FB.FEATURE_INDEX.get(n) for n in OPPONENT_FEATURES]
    if list(FB.FEATURE_GROUPS.get("opponent") or []) != list(OPPONENT_FEATURES) or \
            None in cols or cols != list(range(cols[0], cols[0] + len(cols))):
        raise ValueError("the feature builder's opponent group is not %s" %
                         (OPPONENT_FEATURES,))
    return cols


def builder_contract_problems() -> List[str]:
    try:
        opponent_columns()
    except ValueError:
        return ["BUILDER_OPPONENT_GROUP_CHANGED"]
    return []


def feature_contract_problems(classifier) -> List[str]:
    """Dimensions, order, window and normalisation of a classifier against THIS build's
    feature builder."""
    from src.stroke import feature_builder as FB
    out = builder_contract_problems()
    payload = getattr(classifier, "payload", None) or {}
    schema = payload.get("feature_schema") or {}
    if list(payload.get("feature_names") or []) != list(FB.FEATURE_NAMES):
        out.append("FEATURE_NAMES_OR_ORDER_MISMATCH")
    if schema.get("schema_version") not in (None, FB.SCHEMA_VERSION):
        out.append("FEATURE_SCHEMA_VERSION_MISMATCH")
    if getattr(classifier, "window_mode", None) != FB.MODE_OFFLINE:
        out.append("WINDOW_MODE_NOT_OFFLINE")
    if (getattr(classifier, "pre", None), getattr(classifier, "post", None)) != \
            (FB.DEFAULT_PRE, FB.DEFAULT_POST):
        out.append("WINDOW_LENGTH_MISMATCH")
    net = getattr(classifier, "net", None)
    if getattr(net, "n_features", None) != FB.FEATURE_COUNT or \
            getattr(net, "window", None) != FB.DEFAULT_PRE + FB.DEFAULT_POST + 1:
        out.append("MODEL_INPUT_SHAPE_MISMATCH")
    norm = getattr(net, "norm", None)
    shapes = [tuple(getattr(getattr(norm, k, None), "shape", ())) for k in ("mean", "scale")]
    if shapes != [(FB.FEATURE_COUNT,)] * 2 or getattr(norm, "fitted", None) is None:
        out.append("NORMALISER_MISSING_OR_WRONG_SHAPE")
    elif getattr(classifier, "source_dataset", None) != SYNTHETIC_SOURCE and \
            float(norm.fitted.item()) != 1.0:
        out.append("NORMALISER_NOT_FITTED")
    return out


def training_masked_share(classifier) -> Optional[float]:
    """Share of TRAINING frames whose opponent group was masked, read from the normaliser the
    checkpoint carries: the stored mean of `opponent.present` is the share that was present.
    None for unfitted (synthetic) weights."""
    norm = getattr(getattr(classifier, "net", None), "norm", None)
    if norm is None or float(norm.fitted.item()) != 1.0:
        return None
    return round(1.0 - float(norm.mean[opponent_columns()[0]].item()), 6)


def load_served_classifier(manifest_path: str = MODEL_MANIFEST):
    """The served checkpoint as a classifier - only when its use is permitted, and then only
    through the verified safe path. Today the permission is unresolved, so this always refuses,
    before any byte of the checkpoint is read."""
    perm = checkpoint_permission(manifest_path)
    if not perm["permitted"]:
        raise ModelUseBlocked("the served checkpoint may not be run: %s"
                              % ", ".join(perm["reasons"]))
    ident = checkpoint_identity(manifest_path)
    if not ident["matches_manifest"]:
        raise ModelUseBlocked("the served checkpoint is not the manifest's file")
    # the verified safe path (src/stroke_doubles/safe_checkpoint.py): the trusted sha256 is
    # checked on the very bytes deserialised, with weights_only=True, and every tensor name
    # and shape is validated. The classifier's own loader (weights_only=False) is not used.
    from src.stroke_doubles import safe_checkpoint as SCK
    try:
        return SCK.load_verified_classifier(
            os.path.join(os.path.dirname(os.path.abspath(manifest_path)), ident["path"]),
            ident["manifest_sha256"])
    except SCK.CheckpointRejected as exc:
        raise ModelUseBlocked("the served checkpoint was rejected: %s" % exc)


# ------------------------------------------------------------------ evidence checks
def verify_hit(hit: Any) -> List[str]:
    """The hit event's own fields. A hit here is an ANCHOR from the existing contact events;
    no contact in this project is validated, and the result says so."""
    if not isinstance(hit, dict):
        return ["HIT_NOT_AN_OBJECT"]
    out = []
    f = hit.get("frame_index")
    if not _int(f) or f < 0:
        out.append("HIT_FRAME_NOT_A_NON_NEGATIVE_INTEGER")
    if not isinstance(hit.get("event_id"), str) or not hit["event_id"]:
        out.append("HIT_EVENT_ID_MISSING")
    if hit.get("contact_status") not in P.ANCHOR_STATUSES:
        out.append("HIT_NOT_AN_ANCHOR:%s" % hit.get("contact_status"))
    if hit.get("side") not in (None, "top", "bottom"):
        out.append("HIT_SIDE_INVALID")
    t = hit.get("contact_time_s")
    if t is not None and (not _num(t) or t < 0):
        out.append("HIT_TIMESTAMP_INVALID")
    return out


def timestamp_problems(times: Dict[int, Optional[float]], hit: Dict[str, Any], lo: int,
                       hi: int) -> List[str]:
    ts = [times.get(g) for g in range(lo, hi + 1)]
    if any(not _num(t) for t in ts):
        return ["WINDOW_TIMESTAMP_MISSING"]
    out = []
    if any(b <= a for a, b in zip(ts, ts[1:])):
        out.append("WINDOW_TIMESTAMPS_NOT_INCREASING")
    if abs((ts[-1] - ts[0]) - (hi - lo) / TRAINING_FPS) > 1.0 / TRAINING_FPS:
        out.append("WINDOW_TIME_SPAN_NOT_THE_TRAINING_SPAN")
    t, at = hit.get("contact_time_s"), times.get(hit["frame_index"])
    if _num(t) and abs(t - at) > 0.5 / TRAINING_FPS:
        out.append("HIT_TIME_DISAGREES_WITH_TIMELINE")
    return out


def _rows_of(rec: Optional[dict], track_id: int) -> List[dict]:
    return [p for p in ((rec or {}).get("players") or [])
            if isinstance(p, dict) and p.get("local_track_id") == track_id]


def _measured_pose(row: dict) -> bool:
    kps = (row.get("pose") or {}).get("keypoints") if isinstance(row.get("pose"), dict) else None
    return isinstance(kps, list) and len(kps) == P.N_KEYPOINTS


def _box(row: dict) -> Optional[List[float]]:
    bb = row.get("bbox")
    if isinstance(bb, (list, tuple)) and len(bb) == 4 and all(_num(v) for v in bb) and \
            bb[2] > bb[0] and bb[3] > bb[1]:
        return [float(v) for v in bb]
    return None


def track_problems(by_frame: Dict[int, dict], run: Dict[str, Any], track_id: int, lo: int,
                   hi: int, overlapping_pairs: Sequence[Sequence[int]]) -> List[str]:
    """Is `track_id` ONE track for the whole window? Decided from the tracker's own ids, the
    track's lifetime inside the camera run, and its own motion. Nothing here selects a row."""
    out = []
    if any(len(_rows_of(by_frame.get(g), track_id)) > 1 for g in range(lo, hi + 1)):
        out.append("HITTER_TRACK_ID_DUPLICATED_IN_A_FRAME")
    # the id must exist at or before the window's first frame and at or after its last, inside
    # the same camera run: an id born or lost inside the window is not one track for all of it
    if not any(_rows_of(by_frame.get(g), track_id)
               for g in range(lo, run["first_frame"] - 1, -1)):
        out.append("HITTER_TRACK_STARTS_INSIDE_WINDOW")
    if not any(_rows_of(by_frame.get(g), track_id) for g in range(hi, run["last_frame"] + 1)):
        out.append("HITTER_TRACK_ENDS_INSIDE_WINDOW")
    last = None
    for g in range(lo, hi + 1):
        rows = _rows_of(by_frame.get(g), track_id)
        bb = _box(rows[0]) if len(rows) == 1 else None
        if bb is None:
            continue
        if last is not None:
            step = math.hypot((bb[0] + bb[2]) / 2 - (last[1][0] + last[1][2]) / 2,
                              (bb[1] + bb[3]) / 2 - (last[1][1] + last[1][3]) / 2)
            height = max(bb[3] - bb[1], last[1][3] - last[1][1])
            if step / height / (g - last[0]) > MAX_STEP_BOX_HEIGHTS:
                out.append("HITTER_TRACK_POSITION_JUMP")
                break
        last = (g, bb)
    if any(track_id in pair for pair in overlapping_pairs or []):
        out.append("HITTER_TRACK_OVERLAPS_ANOTHER_PLAYER_IN_WINDOW")
    return out


def contact_pose_problems(by_frame: Dict[int, dict], track_id: int, frame: int) -> List[str]:
    rows = _rows_of(by_frame.get(frame), track_id)
    if len(rows) != 1:
        return ["HITTER_TRACK_ABSENT_AT_CONTACT"]
    if rows[0].get("provenance") == "predicted":
        return ["HITTER_BOX_PREDICTED_AT_CONTACT"]
    if _box(rows[0]) is None or not _measured_pose(rows[0]):
        return ["HITTER_POSE_MISSING_AT_CONTACT"]
    return []


# ------------------------------------------------------------------ the single-hitter view
def build_hitter_window(ctx, court, video: Dict[str, Any], frame: int, track_id: int,
                        side: Optional[str], pre: Optional[int] = None,
                        post: Optional[int] = None) -> Dict[str, Any]:
    """The unchanged builder's window for ONE tracker id.

    poses     that id's own measured row per frame (a predicted box, a duplicated id or an
              absent id is a missing frame), through the classifier's own pose converter
    shuttle   OBSERVED trajectory points only; an interpolated, predicted or rejected point is
              not a measurement and is left missing
    court     the camera shot's validated quad, with the video's real frame size (the plan's
              court object carries none, and the builder would then assume 1280 x 720)
    """
    from src.contact_events import shuttle_trajectory as ST
    from src.stroke import feature_builder as FB
    from src.stroke.court_frame import CourtFrame
    from src.stroke.stroke_inference import perception_pose_to_evidence
    pre = FB.DEFAULT_PRE if pre is None else int(pre)
    post = FB.DEFAULT_POST if post is None else int(post)
    lo, hi = frame - pre, frame + post
    sized = CourtFrame(court.video_id, court.quad, net=None, width=video["width"],
                       height=video["height"], source=court.source)
    poses, shuttle, valid, statuses = {}, {}, {}, {}
    measured = predicted = 0
    for g in range(lo, hi + 1):
        rec = ctx.by_frame.get(g) or {}
        rows = _rows_of(rec, track_id)
        row = rows[0] if len(rows) == 1 else None
        if row is not None and row.get("provenance") == "predicted":
            predicted += 1
            row = None
        ev = None
        if row is not None and _box(row) is not None and _measured_pose(row):
            try:
                ev = perception_pose_to_evidence(row)
            except (TypeError, ValueError):
                ev = None
        poses[g] = [ev] if ev is not None else []
        measured += ev is not None
        pt = ST.point(ctx.traj, g, ctx.idx)
        statuses[pt["status"]] = statuses.get(pt["status"], 0) + 1
        if pt["status"] == ST.OBSERVED and _num(pt.get("x")) and _num(pt.get("y")):
            shuttle[g] = {"x": float(pt["x"]), "y": float(pt["y"]), "frame_id": g}
        valid[g] = bool((rec.get("court") or {}).get("valid"))
    builder = FB.WindowBuilder(sized, fps=float(video["fps"]), mode=FB.MODE_OFFLINE, pre=pre,
                               post=post, online_pre=pre)
    built = builder.build(frame, side, poses, shuttle, valid)
    return {"built": built, "poses": poses, "shuttle": shuttle, "court_valid": valid,
            "court": sized, "window": [lo, hi], "measured_pose_frames": measured,
            "predicted_box_frames": predicted, "observed_shuttle_frames": len(shuttle),
            "shuttle_status_counts": dict(sorted(statuses.items())),
            "shuttle_observed_at_contact": frame in shuttle}


def window_problems(view: Dict[str, Any]) -> List[str]:
    """The built window against the builder's declared shape and missing-value behaviour."""
    import numpy as np
    from src.stroke import feature_builder as FB
    built = view["built"]
    x = built.get("features")
    if x is None:
        return ["BUILDER:%s" % built.get("reject_reason")]
    out = []
    lo, hi = view["window"]
    if built.get("association") != "ASSOCIATED":
        out.append("BUILDER_ASSOCIATION:%s" % built.get("association"))
    if x.shape != (hi - lo + 1, FB.FEATURE_COUNT) or str(x.dtype) != "float32":
        out.append("WINDOW_SHAPE_OR_TYPE_MISMATCH")
        return out
    if not bool(np.all(np.isfinite(x))) or built.get("nonfinite_replaced"):
        out.append("NON_FINITE_FEATURES")
    if bool(np.any(x[:, opponent_columns()] != 0.0)):
        out.append("OPPONENT_GROUP_NOT_MASKED")
    if built.get("pose_frames") != view["measured_pose_frames"]:
        out.append("POSE_FRAMES_NOT_THE_HITTERS_OWN")
    return out


# ------------------------------------------------------------------ the adapter
class FourPlayerStrokeAdapter:
    def __init__(self, config: Optional[Dict[str, Any]] = None, config_path: str = CONFIG_PATH,
                 classifier=None, manifest_path: str = MODEL_MANIFEST, pipeline=None):
        self.cfg = config if config is not None else load_config(config_path)
        self.classifier = classifier
        self.manifest_path = manifest_path
        # the doubles layer's own orchestration, for its evidence context and hitter rule only;
        # its `enabled` switch and its backends are not consulted
        self.pipe = pipeline if pipeline is not None else \
            P.DoublesStrokePipeline(config=dict(P.DEFAULTS), backend=None)

    # ---- standing gates: the same answer for every event
    def gates(self, purpose: str) -> Dict[str, Any]:
        clf = self.classifier
        source = getattr(clf, "source_dataset", None)
        synthetic = clf is not None and source == SYNTHETIC_SOURCE
        sha = ((read_manifest(self.manifest_path) or {}).get("currently_served_checkpoint")
               or {}).get("sha256")
        if clf is None:
            model = {"permitted": False, "weights": None, "reasons": ["NO_CLASSIFIER_PROVIDED"]}
        elif synthetic:
            model = {"permitted": purpose == PURPOSE_TEST, "weights": SYNTHETIC_SOURCE,
                     "reasons": [] if purpose == PURPOSE_TEST else
                     ["SYNTHETIC_WEIGHTS_ARE_NOT_A_TRAINED_MODEL"]}
        else:
            perm = checkpoint_permission(self.manifest_path)
            model = {"permitted": perm["permitted"] and purpose == PURPOSE_INFERENCE,
                     "weights": "TRAINED:%s" % source, "licence_status": perm["licence_status"],
                     "served_checkpoint_sha256": sha,
                     "reasons": list(perm["reasons"]) + (
                         [] if purpose == PURPOSE_INFERENCE else
                         ["SYNTHETIC_TEST_REQUIRES_SYNTHETIC_WEIGHTS"])}
        if synthetic and purpose == PURPOSE_TEST:
            opponent = {"allowed": True, "representation": "MASKED_EXPERIMENT_SOFTWARE_TEST",
                        "validated": False, "reasons": []}
        else:
            bad = masking_validation_problems(self.cfg.get("opponent_masking_validation"), sha)
            opponent = {"allowed": not bad, "representation": "MASKED" if not bad else None,
                        "validated": not bad, "reasons": bad}
        bad = feature_contract_problems(clf) if clf is not None else builder_contract_problems()
        return {"model_permission": model, "opponent_representation": opponent,
                "feature_contract": {"ok": not bad, "reasons": bad}}

    def health_check(self) -> Dict[str, Any]:
        g = self.gates(PURPOSE_INFERENCE)
        return {"version": VERSION, "enabled": bool(self.cfg.get("enabled")),
                "config_problems": list(self.cfg.get("config_problems") or []),
                "checkpoint": checkpoint_identity(self.manifest_path),
                "checkpoint_permission": checkpoint_permission(self.manifest_path),
                "gates": g, "status": "NOT_OPERATIONAL",
                "doubles_evaluation": "BLOCKED_NO_CLEARED_LABELLED_DOUBLES_SET"}

    # ---- one event
    def _result(self, hit, video, purpose, status, stage=None, reasons=(), gates=None,
                hitter=None, stroke=None, quality=None, window=None, test_output=None):
        g = gates or {}
        hit = hit if isinstance(hit, dict) else {}
        tid = (hitter or {}).get("track_id")
        return {
            "schema": RESULT_SCHEMA, "version": VERSION, "purpose": purpose,
            "event_id": hit.get("event_id"), "frame_index": hit.get("frame_index"),
            "window": window, "match_format": (video or {}).get("match_format")
            if isinstance(video, dict) else None,
            "status": status, "rejection_stage": stage,
            "exclusion_reasons": list(dict.fromkeys(reasons)),
            "hitter": {"hitter_id": "track:%d" % tid if _int(tid) else "unknown",
                       "track_id": tid if _int(tid) else None,
                       "court_side": (hitter or {}).get("court_side"),
                       "attribution_status": (hitter or {}).get("status", "not_run"),
                       "attribution_confidence": (hitter or {}).get("confidence"),
                       "attribution_confidence_type": "UNCALIBRATED_RULE_SCORE"
                       if (hitter or {}).get("confidence") is not None else None,
                       "unknown_reasons": list((hitter or {}).get("unknown_reasons") or [])},
            "stroke": stroke or {"label": None, "confidence": None, "confidence_type": None,
                                 "top_k": None, "taxonomy": None, "model_version": None},
            "software_test_output": test_output,
            "gates": g, "input_quality": quality or {},
            "contact_status": hit.get("contact_status"), "contact_validated": False,
            "validated": False, "production_taxonomy_label": None,
            "partner_modelled": False, "opponents_modelled": False,
        }

    def classify_event(self, hit: Dict[str, Any], ctx, video: Dict[str, Any],
                       purpose: str) -> Dict[str, Any]:
        """One hit -> one result. Evidence stages run in order and stop at the first that
        fails; the standing gates' reasons are always added, so a result names every reason
        that applied."""
        if not self.cfg.get("enabled"):
            return self._result(hit, video, purpose, DISABLED,
                                reasons=list(self.cfg.get("config_problems") or []))
        if purpose not in PURPOSES:
            return self._result(hit, video, purpose, REJECTED, "PURPOSE",
                                ["PURPOSE_NOT_SUPPORTED:%s" % purpose])
        gates = self.gates(purpose)
        standing = gates["model_permission"]["reasons"] + \
            gates["opponent_representation"]["reasons"] + gates["feature_contract"]["reasons"]

        def reject(stage, reasons, **kw):
            return self._result(hit, video, purpose, REJECTED, stage,
                                list(reasons) + standing, gates, **kw)

        bad = P.validate_video(video)
        if not bad:
            if video["match_format"] != P.DOUBLES:
                bad.append("SINGLES_USE_THE_EXISTING_TWO_PLAYER_PATH"
                           if video["match_format"] == P.SINGLES
                           else "MATCH_FORMAT_NOT_ESTABLISHED_FAIL_CLOSED")
            if abs(float(video["fps"]) - TRAINING_FPS) > FPS_TOLERANCE:
                bad.append("FRAME_RATE_NOT_THE_TRAINING_RATE")
        if bad:
            return reject("VIDEO", bad)
        bad = verify_hit(hit)
        if bad:
            return reject("EVENT", bad)
        if builder_contract_problems():
            return reject("FEATURES", [])

        from src.stroke import feature_builder as FB
        f = hit["frame_index"]
        pre = getattr(self.classifier, "pre", None)
        post = getattr(self.classifier, "post", None)
        pre = FB.DEFAULT_PRE if pre is None else int(pre)
        post = FB.DEFAULT_POST if post is None else int(post)
        lo, hi = f - pre, f + post
        window = [lo, hi]
        run = ctx.run_for(f)
        if run is None:
            return reject("WINDOW", ["HIT_FRAME_NOT_IN_THE_RECORDS"], window=window)
        bad = []
        if lo < 0:
            bad.append("WINDOW_BEFORE_FRAME_ZERO")
        if run["first_frame"] > lo:
            bad.append("WINDOW_CROSSES_RUN_START:%s" % run.get("starts_because"))
        if run["last_frame"] < hi:
            bad.append("WINDOW_CROSSES_RUN_END")
        if bad:
            return reject("WINDOW", bad, window=window)
        court = ctx.court_for(run)
        if court is None:
            return reject("COURT", ["NO_VALIDATED_COURT_FOR_THE_CAMERA_SHOT"], window=window)
        bad = timestamp_problems(ctx.times, hit, lo, hi)
        if bad:
            return reject("TIMESTAMPS", bad, window=window)

        try:
            att = self.pipe.attribute_hitter(hit, ctx)
        except Exception as exc:                                      # noqa: BLE001
            return self._result(hit, video, purpose, ERROR, "HITTER",
                                ["ATTRIBUTION_FAILED:%s" % type(exc).__name__] + standing,
                                gates, window=window)
        known = att.get("attribution") == "TRACK" and _int(att.get("track_id"))
        hitter = {"track_id": att.get("track_id") if known else None,
                  "court_side": att.get("_player_side") if known else None,
                  "status": P.K.HITTER_CANDIDATE if known else P.K.HITTER_UNKNOWN,
                  "confidence": (att.get("confidence") or {}).get("value") if known else None,
                  "unknown_reasons": att.get("unknown_reasons")}
        quality = {"players_in_window": att.get("players_in_window"),
                   "capacity_exceeded": att.get("capacity_exceeded"),
                   "overlapping_pairs": att.get("overlapping_pairs"),
                   "tracker_state": (att.get("tracker_state") or {}).get("state"),
                   "timeline_source": getattr(ctx.timeline, "source", None)}
        common = {"hitter": hitter, "quality": quality, "window": window}
        if not known:
            return reject("HITTER", ["HITTER_UNKNOWN"] + [
                "ATTRIBUTION:%s" % r for r in att.get("unknown_reasons") or []], **common)
        bad = []
        if att.get("capacity_exceeded"):
            bad.append("MORE_THAN_FOUR_PLAYER_TRACKS_IN_WINDOW")
        side = HALF_OF_SIDE.get(att.get("_player_side"))
        if side is None:
            bad.append("HITTER_COURT_HALF_NOT_MEASURED")
        if bad:
            return reject("HITTER", bad, **common)
        tid = att["track_id"]
        bad = track_problems(ctx.by_frame, run, tid, lo, hi, att.get("overlapping_pairs") or [])
        if bad:
            return reject("TRACK", bad, **common)
        bad = contact_pose_problems(ctx.by_frame, tid, f)
        if bad:
            return reject("POSE", bad, **common)

        view = build_hitter_window(ctx, court, video, f, tid, side, pre, post)
        quality.update({k: view[k] for k in (
            "measured_pose_frames", "predicted_box_frames", "observed_shuttle_frames",
            "shuttle_status_counts", "shuttle_observed_at_contact")})
        quality["window_frames"] = hi - lo + 1
        quality["court_valid_frames"] = sum(1 for v in view["court_valid"].values() if v)
        if not view["shuttle"]:
            return reject("SHUTTLE", ["NO_OBSERVED_SHUTTLE_IN_WINDOW"], **common)
        bad = window_problems(view)
        if bad:
            return reject("FEATURES", bad, **common)
        quality["opponent_group"] = {"columns": opponent_columns(),
                                     "features": list(OPPONENT_FEATURES),
                                     "state": "MASKED_IN_EVERY_FRAME"}
        if not gates["model_permission"]["permitted"]:
            return reject("MODEL_PERMISSION", [], **common)
        if not gates["opponent_representation"]["allowed"]:
            return reject("OPPONENT_REPRESENTATION", [], **common)
        if not gates["feature_contract"]["ok"]:
            return reject("FEATURES", [], **common)

        try:
            from src.contact_events import doubles_attribution as DA
            rec = self.classifier.classify_contact(
                DA.video_ref(ctx.video_id), f, side, view["court"], view["poses"],
                view["shuttle"], view["court_valid"], "track:%d" % tid, float(video["fps"]))
        except Exception as exc:                                      # noqa: BLE001
            return self._result(hit, video, purpose, ERROR, "CLASSIFIER",
                                ["%s:%s" % (type(exc).__name__, str(exc)[:120])], gates,
                                **common)
        from src.stroke import stroke_inference as SINF
        out = {"label": rec.get("stroke_label"), "confidence": rec.get("confidence"),
               "confidence_type": "uncalibrated" if rec.get("confidence") is not None else None,
               "top_k": rec.get("top_k"), "taxonomy": "source_specific:%s" % rec.get(
                   "source_dataset"), "model_version": rec.get("model_version")}
        if rec.get("status") not in (SINF.S_CLASSIFIED, SINF.S_UNKNOWN_LOW_CONFIDENCE):
            return reject("CLASSIFIER", ["CLASSIFIER:%s" % rec.get("status")], **common)
        if not _num(out["confidence"]):
            return self._result(hit, video, purpose, ERROR, "CLASSIFIER",
                                ["NO_FINITE_SCORE_FROM_CLASSIFIER"], gates, **common)
        if gates["model_permission"]["weights"] == SYNTHETIC_SOURCE:
            return self._result(hit, video, purpose, SOFTWARE_TEST_ONLY, None,
                                ["UNTRAINED_SYNTHETIC_WEIGHTS_OUTPUT_IS_NOT_A_PREDICTION"],
                                gates, test_output=out, **common)
        if rec["status"] == SINF.S_UNKNOWN_LOW_CONFIDENCE:
            return self._result(hit, video, purpose, ABSTAINED, None,
                                ["SCORE_BELOW_THE_CLASSIFIER_THRESHOLD"], gates,
                                stroke={**out, "label": None}, **common)
        return self._result(hit, video, purpose, PREDICTED_UNVALIDATED, None,
                            ["SINGLES_TRAINED_MODEL_ON_A_DOUBLES_INPUT_NEVER_EVALUATED"], gates,
                            stroke=out, **common)

    # ---- a whole video
    def classify_events(self, frames: Sequence[dict], contacts: Iterable[Dict[str, Any]],
                        video: Dict[str, Any], purpose: str) -> Dict[str, Any]:
        """Every anchor contact of one video, each once. Disabled: nothing is read."""
        base = {"version": VERSION, "purpose": purpose, "events": [], "skipped": []}
        if not self.cfg.get("enabled"):
            return {**base, "status": DISABLED,
                    "reasons": list(self.cfg.get("config_problems") or [])}
        bad = P.validate_video(video)
        if purpose not in PURPOSES:
            bad = ["PURPOSE_NOT_SUPPORTED:%s" % purpose] + bad
        if bad:
            return {**base, "status": "INSUFFICIENT_INPUT", "reasons": bad}
        ctx = self.pipe.build_context(frames, video)
        found = self.pipe.detect_candidate_hit(contacts, ctx.video_id, fps=video["fps"])
        events = [self.classify_event(hit, ctx, video, purpose) for hit in found["hits"]]
        counts: Dict[str, int] = {}
        for e in events:
            key = e["status"] if e["rejection_stage"] is None else \
                "%s:%s" % (e["status"], e["rejection_stage"])
            counts[key] = counts.get(key, 0) + 1
        return {**base, "status": "OK", "match_format": video["match_format"], "events": events,
                "skipped": found["skipped"], "counts": dict(sorted(counts.items())),
                "label": "UNVERIFIED"}


# ------------------------------------------------------------------ the compatibility experiment
UNREAD_PARTITIONS = ("test", "unseen_video_test")      # never read by the training run


def data_authorisation_problems(record: Any) -> List[str]:
    """What the caller must supply before labelled singles data is used for the experiment:
    which dataset and partitions, and the owner's reference. Partitions the training run never
    read stay unread."""
    if record is None:
        return ["NO_LABELLED_SINGLES_DATA_AUTHORISED_FOR_THIS_EXPERIMENT"]
    if not isinstance(record, dict) or record.get("use") != MASKING_PROTOCOL:
        return ["DATA_AUTHORISATION_NOT_FOR_%s" % MASKING_PROTOCOL]
    out = []
    parts = record.get("partitions")
    if not isinstance(record.get("dataset"), str) or not record["dataset"] or \
            not isinstance(parts, list) or not parts:
        out.append("DATA_AUTHORISATION_WITHOUT_DATASET_OR_PARTITIONS")
    elif any(p in UNREAD_PARTITIONS for p in parts):
        out.append("DATA_AUTHORISATION_NAMES_AN_UNREAD_TEST_PARTITION")
    if record.get("match_format") != P.SINGLES:
        out.append("DATA_AUTHORISATION_NOT_SINGLES")
    if not isinstance(record.get("owner_approval_reference"), str) or \
            not record["owner_approval_reference"].strip():
        out.append("DATA_AUTHORISATION_WITHOUT_OWNER_DECISION")
    return out


def compatibility_experiment_status(manifest_path: str = MODEL_MANIFEST,
                                    data_authorisation: Any = None) -> Dict[str, Any]:
    """May `compare_opponent_masking` be run on the served checkpoint? Reads records only."""
    blockers = list(checkpoint_permission(manifest_path)["reasons"]) + \
        data_authorisation_problems(data_authorisation)
    return {"protocol": MASKING_PROTOCOL, "status": "BLOCKED" if blockers else "PERMITTED",
            "blockers": blockers, "checkpoint": checkpoint_identity(manifest_path),
            "is_doubles_evaluation": False, "metrics": None}


def compare_opponent_masking(classifier, windows: Sequence[Any], labels: Optional[Sequence[str]]
                             = None, groups: Optional[Sequence[Any]] = None, *,
                             purpose: str, manifest_path: str = MODEL_MANIFEST,
                             data_authorisation: Any = None,
                             event_ids: Optional[Sequence[str]] = None,
                             declared_classes: Optional[Sequence[str]] = None,
                             analysis_settings: Optional[Dict[str, Any]] = None
                             ) -> Dict[str, Any]:
    """`opponent_masking_compatibility/1`: the SAME windows through the classifier twice - as
    the builder produced them (unmodified), and with the opponent group set to the builder's
    own missing-value form (masked). Windows are two-player singles windows; `labels` are their
    source labels and `groups` the videos they come from. Reports what changed and decides
    nothing: no acceptance value exists. Never a doubles evaluation."""
    import numpy as np
    import torch
    from src.stroke import feature_builder as FB
    source = getattr(classifier, "source_dataset", None)
    synthetic = source == SYNTHETIC_SOURCE
    if synthetic != (purpose == PURPOSE_TEST):
        raise ModelUseBlocked("synthetic weights and the synthetic_test purpose go together")
    if not synthetic:
        status = compatibility_experiment_status(manifest_path, data_authorisation)
        if status["blockers"]:
            raise ModelUseBlocked("the experiment is blocked: %s" % ", ".join(
                status["blockers"]))
    bad = feature_contract_problems(classifier)
    if bad:
        raise ValueError("classifier does not match the feature builder: %s" % ", ".join(bad))
    cols = opponent_columns()
    x = np.asarray(windows, dtype=np.float32)
    if x.ndim != 3 or x.shape[1:] != (classifier.net.window, FB.FEATURE_COUNT) or not len(x):
        raise ValueError("windows must be (N, %d, %d)" % (classifier.net.window,
                                                          FB.FEATURE_COUNT))
    if not bool(np.all(np.isfinite(x))):
        raise ValueError("non-finite window values")
    masked = x.copy()
    masked[:, :, cols] = 0.0

    def run(arr):
        with torch.no_grad():
            t = torch.from_numpy(arr).to(classifier.device)
            return torch.softmax(classifier.net(t), dim=1).cpu().numpy()
    pa, pb = run(x), run(masked)
    ia, ib = pa.argmax(1), pb.argmax(1)
    present = x[:, :, cols[0]]
    names = [classifier.taxonomy.label(int(i)) for i in range(pa.shape[1])]
    out = {
        "protocol": MASKING_PROTOCOL, "is_doubles_evaluation": False,
        "evidence_grade": "SOFTWARE_TEST_ONLY" if synthetic else "SINGLES_ABLATION",
        "windows": int(len(x)), "columns_masked": cols, "features_masked": list(OPPONENT_FEATURES),
        "other_columns_changed": int(np.sum(np.delete(x, cols, axis=2) !=
                                            np.delete(masked, cols, axis=2))),
        "opponent_present_share_of_frames": round(float((present != 0).mean()), 6),
        "windows_with_opponent_never_present": int((~(present != 0).any(axis=1)).sum()),
        "training_masked_share_of_frames": training_masked_share(classifier),
        "prediction_agreement": round(float((ia == ib).mean()), 6),
        "predictions_changed": int((ia != ib).sum()),
        "mean_abs_top_score_change": round(float(np.abs(pa.max(1) - pb.max(1)).mean()), 6),
        "changes": [{"unmodified": names[a], "masked": names[b], "windows": int(n)}
                    for (a, b), n in sorted(_pairs(ia, ib).items()) if a != b],
        "decision": "OWNER_DECISION_REQUIRED_NO_ACCEPTANCE_VALUE_SET",
    }
    if labels is not None:
        if len(labels) != len(x):
            raise ValueError("one label per window")
        truth = np.asarray([classifier.taxonomy.index(lab) for lab in labels])
        out["labelled"] = {"unmodified": _scores(truth, ia, len(names)),
                           "masked": _scores(truth, ib, len(names))}
        if groups is not None:
            if len(groups) != len(x):
                raise ValueError("one group per window")
            g = np.asarray([str(v) for v in groups])
            out["labelled"]["by_group"] = {
                k: {"windows": int((g == k).sum()),
                    "unmodified_accuracy": round(float((ia[g == k] == truth[g == k]).mean()), 6),
                    "masked_accuracy": round(float((ib[g == k] == truth[g == k]).mean()), 6)}
                for k in sorted(set(g.tolist()))}
    # the pre-registered analysis (src/eval/ablation_analysis.py): only with every
    # input it needs - never a partial analysis
    extra = (event_ids, declared_classes, analysis_settings)
    if any(v is not None for v in extra):
        if any(v is None for v in extra) or labels is None or groups is None:
            raise ValueError("the pre-registered analysis needs labels, groups, event_ids, "
                             "declared_classes and analysis_settings together")
        from src.eval import ablation_analysis as AA
        shared = {"event_ids": list(event_ids), "match_ids": [str(v) for v in groups],
                  "labels": list(labels), "class_order": list(names)}
        out["preregistered_analysis"] = AA.analyse(
            {**shared, "predictions": [names[int(i)] for i in ia]},
            {**shared, "predictions": [names[int(i)] for i in ib]},
            class_order=names, declared_classes=declared_classes, settings=analysis_settings)
    return out


def _pairs(a, b) -> Dict[Any, int]:
    out: Dict[Any, int] = {}
    for i, j in zip(a.tolist(), b.tolist()):
        out[(i, j)] = out.get((i, j), 0) + 1
    return out


def _scores(truth, pred, n_classes: int) -> Dict[str, Any]:
    from src.eval import ablation_analysis as AA      # the single F1 definition
    f1s = []
    for c in range(n_classes):
        tp = int(((pred == c) & (truth == c)).sum())
        fp = int(((pred == c) & (truth != c)).sum())
        fn = int(((pred != c) & (truth == c)).sum())
        if tp + fn == 0:
            continue                                   # a class absent from the labels
        f1s.append(AA.f1_from_counts(tp, fp, fn))
    return {"accuracy": round(float((pred == truth).mean()), 6),
            "macro_f1": round(sum(f1s) / len(f1s), 6) if f1s else None,
            "classes_scored": len(f1s)}
