"""
Pipeline fingerprint for training/inference compatibility - computed LIVE from the files, never
written into an earlier phase's outputs. Training records it; inference recomputes it and FAILS
CLOSED on any difference.

Content = everything that shapes a feature window: perception config + tracking config +
detector/court checkpoints + pose model id/revision + resolved thresholds + the perception,
feature-builder, court, evidence-adapter and QC code + the 104-feature schema + the frozen class
mapping + the multimodal adapter version + the pose skeleton.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
from typing import Dict

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from src.stroke_multimodal import config as C                           # noqa: E402

CODE = {"unified_pipeline": "src/unified_pipeline.py",
        "feature_builder": "src/stroke/feature_builder.py",
        "court_frame": "src/stroke/court_frame.py",
        "stroke_inference_adapters": "src/stroke/stroke_inference.py",
        "contact_local_court": "streamlit_app/services/contact_stroke_service.py",
        "qc_5b": "scripts/phase5b_serve_seed.py", "qc_5c": "scripts/phase5c_qc.py",
        "input_adapter": "src/stroke_multimodal/input_adapter.py"}


class FingerprintMismatch(RuntimeError):
    """Training-time and inference-time pipelines differ. Never continue."""


def compute() -> Dict:
    from run_unified_pipeline import load_configs
    from src.stroke_multimodal import input_adapter as IA
    cfg, base, _, resolved = load_configs(os.path.join(ROOT, "config", "unified_pipeline.yaml"))
    files = {"config/unified_pipeline.yaml": "config/unified_pipeline.yaml",
             "configs/tracking.yaml": "configs/tracking.yaml",
             "person_detector": base["detector"].get("weights")
             or "runs/person_medium_768/checkpoint_best_total.pth",
             "racket_detector": cfg["racket"]["weights"],
             "shuttle_detector": cfg["shuttle"]["weights"],
             "court_model": base.get("court", {}).get("checkpoint")
             or "outputs/court_full/production_all_clips/model/best.pt", **CODE}
    sha = {}
    for k, rel in files.items():
        p = os.path.join(ROOT, rel)
        sha[k] = C.sha256_file(p) if os.path.exists(p) else "MISSING"
    body = {"files_sha256": sha,
            "pose_model": {"id": cfg["pose"].get("model"),
                           "revision": cfg["pose"].get("revision")},
            "resolved_thresholds": json.loads(json.dumps(resolved, default=str)),
            "feature_schema_sha256": C.feature_schema()["sha256"],
            "feature_schema_version": C.feature_schema()["version"],
            "class_mapping_sha256": C.class_mapping_sha256(),
            "adapter_version": IA.ADAPTER_VERSION,
            "skeleton_sha256": C.skeleton()["source_sha256"]}
    body["fingerprint"] = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
    return body


def verify(expected: Dict, current: Dict = None) -> Dict:
    current = current or compute()
    if expected.get("fingerprint") != current["fingerprint"]:
        diff = [k for k in ("pose_model", "resolved_thresholds", "feature_schema_sha256",
                            "class_mapping_sha256", "adapter_version", "skeleton_sha256")
                if expected.get(k) != current.get(k)]
        diff += ["file:%s" % k for k, v in (expected.get("files_sha256") or {}).items()
                 if current["files_sha256"].get(k) != v]
        raise FingerprintMismatch("pipeline fingerprint mismatch (%s): refusing to continue"
                                  % (diff or "unknown field"))
    return current
