"""
Safe loading of the served temporal stroke checkpoint (2026-10-26).

The served classifier's own loader (src/stroke/stroke_inference.py) deserialises with
torch.load(weights_only=False), which can execute code a checkpoint carries. That file is
protected and part of the frozen external-validation fingerprint, so it is not changed here; a
proposed fix awaits the owner (reports/FOUR_PLAYER_CHECKPOINT_SAFETY_AND_ABLATION.md).

This module is the safe alternative the four-player adapter uses:
  1. the bytes are read ONCE and their sha256 is checked against a TRUSTED value (the model
     manifest's) before anything is deserialised - on the very bytes that are deserialised;
  2. deserialisation uses weights_only=True (tensors and plain containers only), with NO fallback
     to unrestricted loading;
  3. the payload's metadata, feature schema and every tensor name and shape are validated against
     the architecture it names, before any weight is used.

It loads weights only. It never trains, saves, fetches anything over a network or starts a
process (its test scans for that). It checks no PERMISSION: callers must (four_player_stroke_adapter.load_served_classifier
refuses while the checkpoint licence is unresolved, before reading a byte).
"""
from __future__ import annotations

import hashlib
import math
from typing import Any, Dict, List


def _int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


CHECKPOINT_ARCHITECTURE = "tcn"
CHECKPOINT_MODEL_VERSION = "stroke_temporal_model/1"
CHECKPOINT_SOURCE = "BFMD"
CHECKPOINT_KEYS = ("architecture", "dropout", "feature_names", "feature_schema",
                   "features_per_frame", "hidden", "model_version", "n_classes",
                   "source_dataset", "state_dict", "taxonomy", "window_frames", "window_mode")


class CheckpointRejected(ValueError):
    pass


def read_verified_payload(path: str, expected_sha256: Any) -> Dict[str, Any]:
    """The checkpoint's payload, deserialised safely - only when its bytes have the trusted
    sha256. The hash is checked on the very bytes that are deserialised."""
    if not isinstance(expected_sha256, str) or len(expected_sha256) != 64:
        raise CheckpointRejected("NO_TRUSTED_SHA256")
    try:
        with open(path, "rb") as fh:
            data = fh.read()
    except OSError as exc:
        raise CheckpointRejected("CHECKPOINT_UNREADABLE:%s" % type(exc).__name__)
    if hashlib.sha256(data).hexdigest() != expected_sha256:
        raise CheckpointRejected("CHECKPOINT_SHA256_MISMATCH")
    import io
    import torch
    try:
        payload = torch.load(io.BytesIO(data), map_location="cpu", weights_only=True)
    except Exception as exc:                                              # noqa: BLE001
        raise CheckpointRejected("SAFE_LOAD_REFUSED:%s" % type(exc).__name__)
    if not isinstance(payload, dict):
        raise CheckpointRejected("PAYLOAD_NOT_A_MAPPING")
    return payload


def payload_problems(payload: Dict[str, Any]) -> List[str]:
    """Every way a payload differs from the classifier this build serves: metadata, feature
    schema, and the exact tensor names and shapes of the architecture it names."""
    from src.stroke import feature_builder as FB
    import torch
    out = ["MISSING_KEY:%s" % k for k in CHECKPOINT_KEYS if k not in payload]
    if out:
        return out
    if payload["architecture"] != CHECKPOINT_ARCHITECTURE:
        out.append("ARCHITECTURE_NOT_%s" % CHECKPOINT_ARCHITECTURE.upper())
    if payload["model_version"] != CHECKPOINT_MODEL_VERSION:
        out.append("MODEL_VERSION_MISMATCH")
    if payload["source_dataset"] != CHECKPOINT_SOURCE:
        out.append("SOURCE_DATASET_MISMATCH")
    if payload["window_mode"] != FB.MODE_OFFLINE:
        out.append("WINDOW_MODE_NOT_OFFLINE")
    if list(payload["feature_names"] or []) != list(FB.FEATURE_NAMES):
        out.append("FEATURE_NAMES_OR_ORDER_MISMATCH")
    if (payload["feature_schema"] or {}).get("schema_version") != FB.SCHEMA_VERSION:
        out.append("FEATURE_SCHEMA_VERSION_MISMATCH")
    if payload["features_per_frame"] != FB.FEATURE_COUNT or \
            payload["window_frames"] != FB.DEFAULT_PRE + FB.DEFAULT_POST + 1:
        out.append("INPUT_SHAPE_MISMATCH")
    classes = (payload["taxonomy"] or {}).get("classes") if isinstance(payload["taxonomy"],
                                                                       dict) else None
    if not _int(payload["n_classes"]) or not isinstance(classes, list) or \
            len(classes) != payload["n_classes"]:
        out.append("CLASS_COUNT_INCONSISTENT")
    if not _int(payload["hidden"]) or not _num(payload["dropout"]):
        out.append("HYPERPARAMETERS_INVALID")
    sd = payload["state_dict"]
    if not isinstance(sd, dict) or not all(isinstance(v, torch.Tensor) for v in sd.values()):
        return out + ["STATE_DICT_NOT_TENSORS"]
    if out:
        return out
    from src.stroke import model as M
    ref = M.build_model(payload["architecture"], payload["n_classes"], payload["window_frames"],
                        payload["features_per_frame"], payload["source_dataset"],
                        payload["window_mode"], payload["hidden"],
                        payload["dropout"]).state_dict()
    out += ["MISSING_TENSOR:%s" % k for k in sorted(set(ref) - set(sd))]
    out += ["UNEXPECTED_TENSOR:%s" % k for k in sorted(set(sd) - set(ref))]
    out += ["TENSOR_SHAPE_MISMATCH:%s" % k for k in sorted(set(ref) & set(sd))
            if tuple(ref[k].shape) != tuple(sd[k].shape)]
    return out


def load_verified_classifier(path: str, expected_sha256: Any):
    """A classifier built from a verified payload. This is NOT a permission check: callers must
    check permission first (load_served_classifier does)."""
    payload = read_verified_payload(path, expected_sha256)
    problems = payload_problems(payload)
    if problems:
        raise CheckpointRejected(", ".join(problems))
    import torch
    from src.stroke import labels as L
    from src.stroke import model as M
    from src.stroke import stroke_inference as SINF
    SINF._verify_feature_domain(payload, path)
    net = M.build_model(payload["architecture"], payload["n_classes"], payload["window_frames"],
                        payload["features_per_frame"], payload["source_dataset"],
                        payload["window_mode"], payload["hidden"], payload["dropout"])
    net.load_state_dict(payload["state_dict"], strict=True)
    net.eval()
    return SINF.StrokeClassifier(net, L.taxonomy_from_dict(payload["taxonomy"]), payload,
                                 torch.device("cpu"))


