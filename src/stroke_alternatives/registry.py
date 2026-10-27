"""
Model registry: every benchmarked model type, how to build it, how to register an artifact and
how to load one back behind the common inference interface.

The existing neural models are REGISTERED, not retrained: their checkpoints (trained by
src/stroke_multimodal on the same corpus and the same split - verified by split hash) are copied
into an immutable experimental artifact with the same metadata fields as the classical ones.
"""
from __future__ import annotations

import datetime
import json
import os
import shutil
import sys
from typing import Dict, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.stroke_multimodal import config as C, fingerprint as FP        # noqa: E402
from src.stroke_multimodal import inference as MINF                     # noqa: E402
from src.stroke_alternatives import classical as CL                     # noqa: E402
from src.stroke_alternatives import inference as INF                    # noqa: E402
from src.stroke_alternatives.rf import RandomForestModel                 # noqa: E402
from src.stroke_alternatives.svm import LinearSVMModel, RBFSVMModel      # noqa: E402
from src.stroke_alternatives.knn import KNNModel                         # noqa: E402
from src.stroke_alternatives.prototype import PrototypeModel             # noqa: E402
from src.stroke_alternatives import xgboost_model as XG                  # noqa: E402

FAMILIES = {"random_forest": RandomForestModel, "linear_svm": LinearSVMModel,
            "rbf_svm": RBFSVMModel, "knn": KNNModel, "prototype": PrototypeModel}
if XG.AVAILABLE:
    FAMILIES["xgboost"] = XG.XGBoostModel
NEURAL = {"mlp": "MLP", "gru": "GRU", "tcn": "TCN", "transformer": "Temporal Transformer",
          "multimodal": "Multimodal Transformer"}
NEURAL_REPRESENTATION = "CANONICAL_MULTIMODAL/1"
NEURAL_CONDITION = {"multimodal": "ENGINEERED_104+POSE_GRAPH+SHUTTLE+RACKET+CONTEXT"}


def build(model_type: str, representation: str, params: Dict, seed: int):
    if model_type not in FAMILIES:
        raise KeyError("unknown or unavailable model type %r" % model_type)
    return FAMILIES[model_type](representation, dict(params), seed)


def factory(record: Dict):
    cfg = record["training_config"]
    params = dict(cfg["params"], preprocessing=cfg["preprocessing"],
                  pca_components=cfg["pca_components"])
    return build(cfg["model_type"], cfg["representation"], params, cfg["seed"])


def register_neural(run_dir: str, data, temperature: float, metrics: Dict,
                    root: Optional[str] = None) -> str:
    """Copy an existing neural run into an immutable experimental artifact (same fields)."""
    with open(os.path.join(run_dir, "experiment.json"), encoding="utf-8") as fh:
        exp = json.load(fh)
    if exp["dataset_fingerprint"] != data.dataset_fingerprint:
        raise CL.ArtifactError("run %s used another corpus" % exp["experiment_id"])
    if not data.check_run_split(os.path.join(run_dir, "split.json")):
        raise CL.ArtifactError("run %s used another split" % exp["experiment_id"])
    arch = exp["model_config"]["arch"]
    cfg = dict(exp["model_config"], training=exp["training"])
    mode = exp["mode"]
    rec = {"model_type": arch, "family": "neural", "label": exp["label"], "mode": mode,
           "representation": NEURAL_REPRESENTATION,
           "modality_condition": NEURAL_CONDITION.get(arch, "ENGINEERED_104"),
           "class_mapping_hash": C.class_mapping_sha256(), "class_names": list(C.CLASS_NAMES),
           "dataset_fingerprint": exp["dataset_fingerprint"],
           "feature_schema_hash": C.feature_schema()["sha256"],
           "feature_schema_version": exp["feature_schema_version"],
           "normalizer_hash": exp["normalizer_fingerprint"], "split_hash": data.split_hash,
           "pipeline_fingerprint": exp["pipeline_fingerprint"]["fingerprint"],
           "training_config": cfg, "training_config_hash": CL.sha_json(cfg),
           "code_commit": (exp.get("git") or {}).get("commit"), "seed": exp["seed"],
           "temperature": temperature, "source_run": C.relpath(run_dir),
           "experiment_id": exp["experiment_id"], "metrics": metrics,
           "created_at": datetime.datetime.now(datetime.timezone.utc).isoformat()}
    root = root or (CL.PRODUCTION_ROOT if mode == C.MODE_PRODUCTION else CL.EXPERIMENTAL_ROOT)
    mid = "%s_%s_%s_s%d" % (mode.lower(), arch, rec["training_config_hash"][:10], exp["seed"])
    out = os.path.join(root, mid)
    if os.path.exists(out):
        raise CL.ArtifactError("%s exists - artifacts are immutable" % out)
    tmp = out + ".part"
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp)
    shutil.copyfile(os.path.join(run_dir, "model.pt"), os.path.join(tmp, "model.pt"))
    shutil.copyfile(C.CLASS_MAPPING_PATH, os.path.join(tmp, "class_mapping.json"))
    with open(os.path.join(tmp, "pipeline_fingerprint.json"), "w", encoding="utf-8") as fh:
        json.dump(exp["pipeline_fingerprint"], fh, indent=1, default=str)
    rec.update(model_version=mid, model_id=mid,
               files_sha256={"model.pt": C.sha256_file(os.path.join(tmp, "model.pt"))},
               model_size_bytes=os.path.getsize(os.path.join(tmp, "model.pt")))
    with open(os.path.join(tmp, "artifact.json"), "w", encoding="utf-8") as fh:
        json.dump(rec, fh, indent=1, default=str)
    os.replace(tmp, out)
    return out


def load(path: str, allow_experimental: bool = False,
         current_fingerprint: Optional[Dict] = None, device: Optional[str] = None,
         review_cfg: Optional[Dict] = None) -> INF.Predictor:
    """Any registered artifact -> a Predictor with the common interface. Fails closed."""
    with open(os.path.join(path, "artifact.json"), encoding="utf-8") as fh:
        rec = json.load(fh)
    if rec.get("family") == "neural":
        for f, h in rec["files_sha256"].items():
            if C.sha256_file(os.path.join(path, f)) != h:
                raise CL.ArtifactError("%s is altered (sha256 mismatch)" % f)
        if rec["mode"] != C.MODE_PRODUCTION and not allow_experimental:
            raise CL.ArtifactError("%s is a %s artifact, not PRODUCTION" % (rec["model_id"],
                                                                            rec["mode"]))
        clf = MINF.StrokeClassifier(os.path.join(path, "model.pt"), device=device,
                                    allow_experimental=allow_experimental,
                                    current_fingerprint=current_fingerprint)
        return INF.NeuralPredictor(clf, rec, review_cfg)
    model, rec = CL.load_artifact(path, factory, current_fingerprint, allow_experimental)
    return INF.ClassicalPredictor(model, rec, review_cfg)
