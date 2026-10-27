"""
The frozen-model manifest. Built ONCE, before any external footage is touched, from the
designated EXPERIMENTAL candidate - never chosen here. Verification fails closed on any change:
checkpoint bytes, preprocessor, class mapping, feature schema, representation, normaliser,
training config, inference code, or the live pipeline fingerprint.
"""
from __future__ import annotations

import json
import os
import sys
from typing import Dict, Optional

from src.external_validation import common as K

if K.ROOT not in sys.path:
    sys.path.insert(0, K.ROOT)

SELECTION = os.path.join(K.ROOT, "outputs", "stroke_alternatives", "experimental",
                         "selection.json")
REGISTERED = os.path.join(K.ROOT, "outputs", "stroke_alternatives", "experimental",
                          "registered.jsonl")
INFERENCE_CODE = ("src/stroke_alternatives/inference.py", "src/stroke_alternatives/registry.py",
                  "src/stroke_alternatives/classical.py", "src/stroke_alternatives/rf.py",
                  "src/stroke_alternatives/representations.py",
                  "src/stroke_alternatives/calibration.py",
                  "src/stroke_multimodal/input_adapter.py", "src/stroke_multimodal/config.py",
                  "src/stroke_multimodal/inference.py", "src/stroke/feature_builder.py",
                  "src/stroke/court_frame.py", "scripts/phase5b_serve_seed.py",
                  "scripts/phase5c_qc.py")


class FrozenModelError(RuntimeError):
    """The model, its contracts or the pipeline differ from the frozen manifest: STOP."""


def designated_candidate() -> Dict:
    """The candidate the bake-off designated - read, never chosen."""
    with open(SELECTION, encoding="utf-8") as fh:
        sel = json.load(fh)
    ind = sel["indication"]                       # e.g. "Random Forest [RAW_ENGINEERED/1]"
    names = {"Random Forest": "random_forest", "XGBoost": "xgboost", "MLP": "mlp",
             "Linear SVM": "linear_svm", "RBF SVM": "rbf_svm", "k-NN": "knn",
             "Prototype": "prototype", "TCN": "tcn", "GRU": "gru",
             "Temporal Transformer": "transformer", "Multimodal Transformer": "multimodal"}
    mt_label, rep = ind.split(" [")
    mt, rep = names[mt_label], rep.rstrip("]")
    reg = [r for r in K.jl(REGISTERED) if r["model_type"] == mt and r["representation"] == rep]
    if len(reg) != 1:
        raise FrozenModelError("designated candidate %s has %d registered artifacts" % (
            ind, len(reg)))
    return {"designation": ind, "selection_deferred": sel["deferred"],
            "designation_source": K.rel(SELECTION), "artifact": reg[0]["artifact"],
            "seed": reg[0]["seed"]}


def build(current_fingerprint: Optional[Dict] = None) -> Dict:
    from src.stroke_multimodal import config as C, fingerprint as FP
    from src.stroke_alternatives import representations as R
    cand = designated_candidate()
    art = os.path.join(K.ROOT, cand["artifact"])
    with open(os.path.join(art, "artifact.json"), encoding="utf-8") as fh:
        rec = json.load(fh)
    fp = current_fingerprint or FP.compute()
    if rec["pipeline_fingerprint"] != fp["fingerprint"]:
        raise FrozenModelError("the live pipeline fingerprint %s differs from the model's %s" % (
            fp["fingerprint"][:12], rec["pipeline_fingerprint"][:12]))
    files = {f: K.sha256_file(os.path.join(art, f)) for f in rec["files_sha256"]}
    if files != rec["files_sha256"]:
        raise FrozenModelError("the artifact's files no longer match their recorded hashes")
    return {
        "label": K.LABEL,
        "not_production_validation": True,
        "model_name": "%s (%s)" % (cand["designation"], rec["model_version"]),
        "designation": cand,
        "model_version": rec["model_version"], "model_type": rec["model_type"],
        "checkpoint_path": K.rel(os.path.join(art, "model.joblib")),
        "checkpoint_sha256": files.get("model.joblib"),
        "artifact_dir": K.rel(art), "artifact_files_sha256": files,
        "artifact_record_sha256": K.sha256_file(os.path.join(art, "artifact.json")),
        "architecture": {"estimator": "sklearn.ensemble.RandomForestClassifier"
                         if rec["model_type"] == "random_forest" else rec["model_type"],
                         **rec["training_config"]},
        "class_mapping": list(C.CLASS_NAMES), "class_mapping_sha256": C.class_mapping_sha256(),
        "feature_schema_version": C.feature_schema()["version"],
        "feature_schema_sha256": C.feature_schema()["sha256"],
        "window": [C.WINDOW, C.N_FEATURES], "representation": rec["representation"],
        "representation_fingerprint": R.fingerprint(rec["representation"]),
        "feature_dimensionality": len(R.names(rec["representation"])),
        "normalization": {"preprocessing": rec["training_config"]["preprocessing"],
                          "artifact": K.rel(os.path.join(art, "preprocessor.npz")),
                          "artifact_sha256": files.get("preprocessor.npz"),
                          "normalizer_hash": rec["normalizer_hash"],
                          "fitted_on": "the EXPERIMENTAL TRAIN partition only - never refitted"},
        "temperature": rec["temperature"],
        "review_thresholds": {"confident": 0.70, "uncertain": 0.40,
                              "source": "src/stroke_alternatives/inference.REVIEW_DEFAULTS"},
        "pipeline_fingerprint": fp["fingerprint"],
        "pipeline_fingerprint_detail": fp,
        "configuration_hash": rec["training_config_hash"],
        "inference_code_sha256": {f: K.sha256_file(os.path.join(K.ROOT, f))
                                  for f in INFERENCE_CODE},
        "training_dataset_fingerprint": rec["dataset_fingerprint"],
        "training_split_hash": rec["split_hash"],
        "training_code_commit": rec.get("code_commit"),
        "git_commit": K.git_commit(),
        "created_at": K.now()}


def write(manifest: Dict, path: str = K.MANIFEST) -> Dict:
    """Never overwrite a different frozen manifest."""
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            old = json.load(fh)
        keys = ("checkpoint_sha256", "pipeline_fingerprint", "class_mapping_sha256",
                "feature_schema_sha256", "normalization", "configuration_hash",
                "inference_code_sha256")
        a = {k: old.get(k) for k in keys}
        b = {k: manifest.get(k) for k in keys}
        if a != b:
            raise FrozenModelError("%s already freezes a DIFFERENT model / contract; a new "
                                   "validation run needs a new manifest path" % path)
        return old
    K.write_json(path, manifest)
    return manifest


def load(path: str = K.MANIFEST) -> Dict:
    if not os.path.exists(path):
        raise FrozenModelError("no frozen manifest at %s" % path)
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def verify(manifest: Dict, current_fingerprint: Optional[Dict] = None) -> Dict:
    """Every frozen property re-measured; any difference raises FrozenModelError (STOP)."""
    from src.stroke_multimodal import config as C, fingerprint as FP
    from src.stroke_alternatives import representations as R
    art = os.path.join(K.ROOT, manifest["artifact_dir"])
    problems = []
    for f, h in manifest["artifact_files_sha256"].items():
        p = os.path.join(art, f)
        if not os.path.exists(p) or K.sha256_file(p) != h:
            problems.append("artifact file %s changed or missing" % f)
    if K.sha256_file(os.path.join(art, "artifact.json")) != manifest["artifact_record_sha256"]:
        problems.append("artifact.json changed")
    if list(C.CLASS_NAMES) != manifest["class_mapping"] or \
            C.class_mapping_sha256() != manifest["class_mapping_sha256"]:
        problems.append("class mapping changed")
    if C.feature_schema()["sha256"] != manifest["feature_schema_sha256"]:
        problems.append("feature schema changed")
    if R.fingerprint(manifest["representation"]) != manifest["representation_fingerprint"]:
        problems.append("representation changed")
    for f, h in manifest["inference_code_sha256"].items():
        p = os.path.join(K.ROOT, f)
        if not os.path.exists(p) or K.sha256_file(p) != h:
            problems.append("inference code %s changed" % f)
    fp = current_fingerprint or FP.compute()
    if fp["fingerprint"] != manifest["pipeline_fingerprint"]:
        problems.append("pipeline fingerprint %s != frozen %s" % (
            fp["fingerprint"][:12], manifest["pipeline_fingerprint"][:12]))
    if problems:
        raise FrozenModelError("frozen model check FAILED - STOP: " + "; ".join(problems))
    return {"verified_at": K.now(), "checks": "all frozen properties identical"}
