"""
Shared machinery for the non-neural classifiers: train-only preprocessing, a common score
interface, and immutable, fingerprinted artifacts.

PREPROCESSING (fitted on TRAIN rows only, stored with the artifact)
    NATIVE_MISSING       tree models (random forest, XGBoost): values untouched, NaN passed
                         through - both libraries route missing values natively. Trees are
                         monotone-invariant, so no scaling is needed or applied.
    ROBUST_ASINH_MASKED  dense models (SVM, k-NN): the SAME RobustNormaliser the neural models use
                         (median, IQR/1.349, asinh; fitted on MEASURED train entries), then a
                         missing entry -> 0 in normalised space PLUS a missingness indicator
                         column. That is exactly the neural [x*m, m] encoding: the value channel
                         is neutral and the mask says it was not measured. Indicator columns that
                         are constant or duplicate on TRAIN are dropped (recorded), optional PCA is
                         fitted on TRAIN.

ARTIFACTS: models/stroke_classifier/experimental/<model_id>/ (production/ only in PRODUCTION
mode). Never overwritten. A model file is hashed at save time and its hash is checked BEFORE it
is deserialised; any fingerprint mismatch fails closed.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import shutil
import sys
from typing import Dict, List, Optional

import numpy as np
import torch

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.stroke_multimodal import config as C, fingerprint as FP        # noqa: E402
from src.stroke_multimodal.encoders import RobustNormaliser              # noqa: E402
from src.stroke_alternatives import representations as R                # noqa: E402

NATIVE = "NATIVE_MISSING/1"
DENSE = "ROBUST_ASINH_MASKED/1"
EPS = 1e-6
MODELS_ROOT = os.path.join(ROOT, "models", "stroke_classifier")
EXPERIMENTAL_ROOT = os.path.join(MODELS_ROOT, "experimental")
PRODUCTION_ROOT = os.path.join(MODELS_ROOT, "production")


class ArtifactError(RuntimeError):
    """An artifact is missing, altered, or does not match the live contracts: fail closed."""


def sha_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha_json(obj) -> str:
    return sha_bytes(json.dumps(obj, sort_keys=True, default=str).encode())


# ==================================================================== preprocessing
class Preprocessor:
    def __init__(self, kind: str = NATIVE, pca_components: Optional[int] = None):
        if kind not in (NATIVE, DENSE):
            raise ValueError("unknown preprocessing %r" % kind)
        self.kind = kind
        self.pca_components = pca_components
        self.state: Dict[str, np.ndarray] = {}

    def fit(self, X: np.ndarray, seed: int = 0) -> "Preprocessor":
        """X: TRAIN rows only."""
        if self.kind == NATIVE:
            self.state = {"n_in": np.array([X.shape[1]])}
            return self
        miss = np.isnan(X)
        rn = RobustNormaliser(X.shape[1]).fit(torch.as_tensor(np.nan_to_num(X)),
                                              torch.as_tensor(~miss))
        centre, scale = rn.centre.numpy(), rn.scale.numpy()
        varying = miss.any(0) & ~miss.all(0)
        cand = np.where(varying)[0]
        _, first = np.unique(miss[:, cand].T, axis=0, return_index=True)
        ind = np.sort(cand[first]) if len(cand) else np.zeros(0, int)
        self.state = {"n_in": np.array([X.shape[1]]), "centre": centre, "scale": scale,
                      "indicators": ind.astype(np.int64)}
        if self.pca_components:
            Z = self._dense(X)
            mu = Z.mean(0)
            _, _, Vt = np.linalg.svd(Z - mu, full_matrices=False)
            self.state["pca_mean"] = mu.astype(np.float32)
            self.state["pca_components"] = Vt[:self.pca_components].astype(np.float32)
        return self

    def _dense(self, X):
        s = self.state
        miss = np.isnan(X)
        Z = np.arcsinh((np.nan_to_num(X) - s["centre"]) / s["scale"])
        Z[miss] = 0.0
        return np.concatenate([Z, miss[:, s["indicators"]].astype(np.float32)], 1) \
            .astype(np.float32)

    def transform(self, X: np.ndarray) -> np.ndarray:
        if X.shape[1] != int(self.state["n_in"][0]):
            raise ArtifactError("representation has %d columns, preprocessor expects %d" % (
                X.shape[1], int(self.state["n_in"][0])))
        if self.kind == NATIVE:
            return X.astype(np.float32)
        Z = self._dense(X)
        if "pca_components" in self.state:
            Z = (Z - self.state["pca_mean"]) @ self.state["pca_components"].T
        return Z.astype(np.float32)

    def fingerprint(self) -> str:
        h = hashlib.sha256(self.kind.encode())
        for k in sorted(self.state):
            h.update(k.encode())
            h.update(np.ascontiguousarray(self.state[k]).tobytes())
        return h.hexdigest()

    def save(self, path: str):
        np.savez(path, kind=np.array(self.kind),
                 pca=np.array(self.pca_components or 0), **self.state)

    @classmethod
    def load(cls, path: str) -> "Preprocessor":
        z = np.load(path, allow_pickle=False)
        p = cls(str(z["kind"]), int(z["pca"]) or None)
        p.state = {k: z[k] for k in z.files if k not in ("kind", "pca")}
        return p


def class_balanced_weights(y: np.ndarray) -> np.ndarray:
    """Per-sample 'balanced' weights from TRAIN labels: n / (k * n_c)."""
    counts = np.bincount(y, minlength=C.N_CLASSES).astype(np.float64)
    present = counts > 0
    w = np.zeros(C.N_CLASSES)
    w[present] = counts.sum() / (present.sum() * counts[present])
    return w[y]


def to_nine(classes: np.ndarray, P: np.ndarray, fill: float) -> np.ndarray:
    """A library's per-class columns (its classes_ order) -> the frozen 9-class order."""
    out = np.full((len(P), C.N_CLASSES), fill, np.float64)
    out[:, np.asarray(classes, int)] = P
    return out


# ==================================================================== base model
class ClassicalModel:
    """fit / scores (logit-like, frozen class order) / save / load."""
    model_type = "base"
    preprocessing = NATIVE
    deterministic = False
    file_name = "model.joblib"

    def __init__(self, representation: str, params: Dict, seed: int = 0):
        if representation not in R.REPRESENTATIONS:
            raise ValueError("unknown representation %r" % representation)
        self.representation = representation
        self.params = dict(params)
        self.seed = int(seed)
        self.pre = Preprocessor(self.params.pop("preprocessing", self.preprocessing),
                                self.params.pop("pca_components", None))
        self.est = None
        self.fit_info: Dict = {}

    def fit(self, X, y, X_val=None, y_val=None):
        self.pre.fit(X, self.seed)
        self._fit(self.pre.transform(X), y, None if X_val is None else
                  self.pre.transform(X_val), y_val)
        return self

    def scores(self, X: np.ndarray) -> np.ndarray:
        return self._scores(self.pre.transform(X))

    # subclasses
    def _fit(self, Z, y, Z_val, y_val):
        raise NotImplementedError

    def _scores(self, Z):
        raise NotImplementedError

    def _save_model(self, path):
        import joblib
        joblib.dump(self.est, path)

    def _load_model(self, path):
        # joblib IS pickle: loading runs code. Only artifacts this project wrote are loaded, and
        # load_artifact() checks the file's sha256 against artifact.json first. That catches an
        # altered or corrupted file; it is NOT a defence against someone who can rewrite both
        # files, so never load an artifact directory from an untrusted source.
        import joblib
        self.est = joblib.load(path)

    def training_config(self) -> Dict:
        return {"model_type": self.model_type, "representation": self.representation,
                "preprocessing": self.pre.kind, "pca_components": self.pre.pca_components,
                "params": self.params, "seed": self.seed}

    def normalizer_fingerprint(self) -> str:
        """Everything fitted on TRAIN that transforms the input (subclasses add their own)."""
        return self.pre.fingerprint()


# ==================================================================== artifacts
def artifact_record(model, data, temperature: float, label: str, metrics: Dict,
                    code_commit: Optional[str], fp: Dict) -> Dict:
    cfg = model.training_config()
    return {"model_version": None, "model_type": model.model_type,
            "label": label, "mode": data.mode,
            "representation": model.representation,
            "representation_fingerprint": R.fingerprint(model.representation),
            "modality_condition": R.MODALITY_CONDITION[model.representation],
            "class_mapping_hash": C.class_mapping_sha256(),
            "class_names": list(C.CLASS_NAMES),
            "dataset_fingerprint": data.dataset_fingerprint,
            "feature_schema_hash": C.feature_schema()["sha256"],
            "feature_schema_version": C.feature_schema()["version"],
            "normalizer_hash": model.normalizer_fingerprint(),
            "split_hash": data.split_hash,
            "pipeline_fingerprint": fp["fingerprint"],
            "training_config": cfg, "training_config_hash": sha_json(cfg),
            "code_commit": code_commit, "seed": model.seed, "temperature": temperature,
            "created_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "metrics": metrics}


def save_artifact(model, record: Dict, fp: Dict, root: Optional[str] = None) -> str:
    """Write an immutable artifact directory; refuses PRODUCTION output from a non-PRODUCTION run."""
    production = record["mode"] == C.MODE_PRODUCTION
    root = root or (PRODUCTION_ROOT if production else EXPERIMENTAL_ROOT)
    real = os.path.realpath(root)
    if not production and (real + os.sep).startswith(os.path.realpath(PRODUCTION_ROOT) + os.sep):
        raise ArtifactError("a %s run may not write under %s" % (record["mode"],
                                                                 PRODUCTION_ROOT))
    mid = "%s_%s_%s_s%d" % (record["mode"].lower(), record["model_type"],
                            record["training_config_hash"][:10], record["seed"])
    out = os.path.join(root, mid)
    if os.path.exists(out):
        raise ArtifactError("%s exists - artifacts are immutable" % out)
    tmp = out + ".part"
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp)
    model._save_model(os.path.join(tmp, model.file_name))
    model.pre.save(os.path.join(tmp, "preprocessor.npz"))
    extra = getattr(model, "_extra_files", lambda d: {})(tmp)
    files = [model.file_name, "preprocessor.npz"] + list(extra)
    record = dict(record, model_version=mid, model_id=mid,
                  files_sha256={f: C.sha256_file(os.path.join(tmp, f)) for f in files},
                  model_size_bytes=sum(os.path.getsize(os.path.join(tmp, f)) for f in files))
    with open(os.path.join(tmp, "artifact.json"), "w", encoding="utf-8") as fh:
        json.dump(record, fh, indent=1, default=str)
    with open(os.path.join(tmp, "pipeline_fingerprint.json"), "w", encoding="utf-8") as fh:
        json.dump(fp, fh, indent=1, default=str)
    shutil.copyfile(C.CLASS_MAPPING_PATH, os.path.join(tmp, "class_mapping.json"))
    os.replace(tmp, out)
    return out


def load_artifact(path: str, factory, current_fingerprint: Optional[Dict] = None,
                  allow_experimental: bool = False):
    """Verify every hash and contract, THEN deserialise. `factory(record)` builds the empty model."""
    rec_path = os.path.join(path, "artifact.json")
    if not os.path.exists(rec_path):
        raise ArtifactError("no artifact.json in %s" % path)
    with open(rec_path, encoding="utf-8") as fh:
        rec = json.load(fh)
    for f, h in rec.get("files_sha256", {}).items():
        p = os.path.join(path, f)
        if not os.path.exists(p) or C.sha256_file(p) != h:
            raise ArtifactError("%s is missing or altered (sha256 mismatch) - refusing to "
                                "deserialise it" % f)
    if rec["class_mapping_hash"] != C.class_mapping_sha256() or \
            rec["class_names"] != list(C.CLASS_NAMES):
        raise ArtifactError("class mapping differs from the frozen 9-class mapping")
    if rec["feature_schema_hash"] != C.feature_schema()["sha256"]:
        raise ArtifactError("feature schema differs from the live builder schema")
    if rec["representation_fingerprint"] != R.fingerprint(rec["representation"]):
        raise ArtifactError("representation %s changed since training" % rec["representation"])
    cur = current_fingerprint or FP.compute()
    if rec["pipeline_fingerprint"] != cur["fingerprint"]:
        with open(os.path.join(path, "pipeline_fingerprint.json"), encoding="utf-8") as fh:
            FP.verify(json.load(fh), cur)                              # raises with the diff
    if rec["mode"] != C.MODE_PRODUCTION and not allow_experimental:
        raise ArtifactError("%s is a %s artifact, not PRODUCTION" % (rec["model_id"],
                                                                     rec["mode"]))
    model = factory(rec)
    model.pre = Preprocessor.load(os.path.join(path, "preprocessor.npz"))
    model._load_model(os.path.join(path, model.file_name))
    getattr(model, "_load_extra", lambda d: None)(path)
    if model.normalizer_fingerprint() != rec["normalizer_hash"]:
        raise ArtifactError("normaliser fingerprint mismatch")
    return model, rec
