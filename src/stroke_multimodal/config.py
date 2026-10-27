"""
Frozen contracts of the multimodal stroke classifier: class mapping, skeleton, modes, evidence.

Everything here is READ from a canonical source and validated; nothing is re-declared:
  * classes   - configs/stroke_multimodal/class_mapping.json, cross-checked against
                config/stroke_attribute_schema.json `stroke_classes` (same order).
  * skeleton  - the pinned pose model's own config (ViTPose `edges` + `id2label`), cross-checked
                against src/stroke/court_frame.KEYPOINT_NAMES index for index.
  * evidence  - config/stroke_attribute_schema.json `attribute_evidence_states`.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
from typing import Dict, List, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

CLASS_MAPPING_PATH = os.path.join(ROOT, "configs", "stroke_multimodal", "class_mapping.json")
ATTRIBUTE_SCHEMA_PATH = os.path.join(ROOT, "config", "stroke_attribute_schema.json")
PIPELINE_CONFIG = os.path.join(ROOT, "config", "unified_pipeline.yaml")

CLASS_NAMES = ["Smash", "Drop", "Clear", "Drive", "Lift", "Net Shot", "High Serve",
               "Flick Serve", "Low Serve"]
CLASS_KEYS = ["smash", "drop", "clear", "drive", "lift", "net_shot", "high_serve",
              "flick_serve", "low_serve"]
N_CLASSES = 9
SERVE_KEYS = ("high_serve", "flick_serve", "low_serve")

WINDOW = 31
PRE = 15
POST = 15
N_FEATURES = 104

MODE_EXPERIMENTAL = "EXPERIMENTAL"
MODE_PRODUCTION = "PRODUCTION"
MODE_TEST = "TEST"                      # unit tests only; can never produce an artifact
MODES = (MODE_EXPERIMENTAL, MODE_PRODUCTION, MODE_TEST)

REVIEW_CONFIDENT = "CONFIDENT"
REVIEW_UNCERTAIN = "UNCERTAIN"
REVIEW_REQUIRED = "REVIEW_REQUIRED"

MODEL_FAMILY = "stroke_multimodal"


class ContractError(ValueError):
    """A frozen contract (classes, skeleton, schema) does not hold."""


def _load(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def relpath(path: str) -> str:
    """Path relative to the repo root, or the absolute path when it is on another drive."""
    try:
        return os.path.relpath(path, ROOT).replace(os.sep, "/")
    except ValueError:
        return path


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for b in iter(lambda: fh.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def class_mapping() -> Dict:
    """The canonical mapping, validated against the frozen order and the attribute schema."""
    m = _load(CLASS_MAPPING_PATH)
    ids = [c["id"] for c in m["classes"]]
    keys = [c["key"] for c in m["classes"]]
    names = [c["name"] for c in m["classes"]]
    if ids != list(range(N_CLASSES)) or keys != CLASS_KEYS or names != CLASS_NAMES:
        raise ContractError("class mapping differs from the frozen order: %s" % names)
    schema = _load(ATTRIBUTE_SCHEMA_PATH).get("stroke_classes")
    if schema != CLASS_KEYS:
        raise ContractError("config/stroke_attribute_schema.json stroke_classes %s != frozen %s"
                            % (schema, CLASS_KEYS))
    return m


def class_mapping_sha256() -> str:
    return sha256_file(CLASS_MAPPING_PATH)


def evidence_states() -> List[str]:
    states = list(_load(ATTRIBUTE_SCHEMA_PATH)["attribute_evidence_states"].keys())
    for s in ("MEASURED", "MISSING", "UNAVAILABLE", "AMBIGUOUS", "NOT_VALIDATED"):
        if s not in states:
            raise ContractError("evidence state %s missing from the attribute schema" % s)
    return states


def pose_model_config_path() -> str:
    """The pinned pose model's config.json in the local Hugging Face cache."""
    import yaml
    with open(PIPELINE_CONFIG, encoding="utf-8") as fh:
        cfg = yaml.safe_load(fh)
    pose = cfg.get("pose") or {}
    model, rev = pose.get("model"), pose.get("revision")
    if not model or not rev:
        raise ContractError("config/unified_pipeline.yaml does not pin pose.model/revision")
    base = os.path.expanduser(os.path.join("~", ".cache", "huggingface", "hub",
                                           "models--" + model.replace("/", "--"),
                                           "snapshots", rev, "config.json"))
    if not os.path.exists(base):
        raise ContractError("pose model config not found at %s" % base)
    return base


def skeleton() -> Dict:
    """
    Joint names and edges of the project's pose skeleton, read from the pinned pose model and
    validated against court_frame.KEYPOINT_NAMES. Never declared by hand.
    """
    from src.stroke.court_frame import KEYPOINT_NAMES
    path = pose_model_config_path()
    cfg = _load(path)
    edges = [tuple(int(v) for v in e) for e in cfg.get("edges") or []]
    id2 = {int(k): v for k, v in (cfg.get("id2label") or {}).items()}
    if len(id2) != len(KEYPOINT_NAMES):
        raise ContractError("pose model has %d joints, project has %d" % (len(id2),
                                                                         len(KEYPOINT_NAMES)))
    norm = lambda s: s.lower().replace("l_", "left_").replace("r_", "right_")      # noqa: E731
    for i, name in enumerate(KEYPOINT_NAMES):
        if norm(id2[i]) != name:
            raise ContractError("joint %d: pose model %r vs project %r" % (i, id2[i], name))
    for a, b in edges:
        if not (0 <= a < len(KEYPOINT_NAMES) and 0 <= b < len(KEYPOINT_NAMES)):
            raise ContractError("edge %s out of range" % ((a, b),))
    if not edges:
        raise ContractError("the pose model publishes no skeleton edges")
    return {"joints": list(KEYPOINT_NAMES), "edges": edges, "source": path,
            "source_sha256": sha256_file(path)}


def feature_schema() -> Dict:
    from src.stroke import feature_builder as FB
    names = list(FB.FEATURE_NAMES)
    if len(names) != N_FEATURES:
        raise ContractError("feature schema has %d features, contract is %d" % (len(names),
                                                                               N_FEATURES))
    return {"version": FB.SCHEMA_VERSION, "names": names,
            "sha256": hashlib.sha256(json.dumps(names).encode()).hexdigest()}
