"""
Production dataset gates. OFFICIAL training refuses to start unless every gate passes. There is
deliberately NO override argument: the only way through is a dataset that passes.

Gates 1 and 2 of the brief (all 9 classes present / sufficient coverage) are one Phase 5H gate,
all_9_classes_meaningful_coverage, which needs both. Gate 11 (feature artifact fresh) is not a
Phase 5H gate, so it is computed here: the status must record the sha256 of the unified feature
artifact and the file on disk must still match it. A status that records no sha fails.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
from typing import Dict, List

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

STATUS_5H = os.path.join(ROOT, "outputs", "phase5h", "phase5h_final_status.json")
FEATURES_5H = os.path.join(ROOT, "outputs", "phase5h", "unified", "unified_features.npz")
REQUIRED = {
    "all_9_classes_meaningful_coverage": "all 9 classes present with sufficient coverage",
    "contact_validated": "contact quality validated",
    "every_event_31x104": "[31,104] compatibility",
    "same_pipeline_fingerprint": "common pipeline fingerprint",
    "provenance_complete": "provenance complete",
    "qc_passed": "QC passed",
    "duplicates_resolved": "duplicate check passed",
    "video_leakage_0": "no video leakage",
    "match_leakage_0": "no match leakage",
    "cramers_v_below_0_5_frozen_gate": "source-independence gate (Cramer's V < 0.5)",
    "unseen_video_strategy_exists": "unseen-video isolation",
    "rights_permit_production": "rights permit production use",
    "phase5f_complete": "consistent feature-generation path (Phase 5F complete)",
    "no_unresolved_integrity_incident": "Phase 5 fingerprint incident resolved",
    "feature_artifact_fresh": "feature artifact fresh",
}


def _recorded_sha(doc: Dict):
    for k in ("unified_features_sha256", "features_sha256"):
        if doc.get(k):
            return doc[k]
    art = (doc.get("artifacts") or {}).get("unified_features") or {}
    return art.get("sha256") if isinstance(art, dict) else None


def freshness(doc: Dict, features: str = FEATURES_5H) -> Dict:
    rec = _recorded_sha(doc)
    if not rec:
        from src.stroke_multimodal.config import relpath
        return {"fresh": False, "why": "the Phase 5H status records no sha256 for %s"
                % relpath(features)}
    if not os.path.exists(features):
        return {"fresh": False, "why": "feature artifact missing: %s" % features}
    h = hashlib.sha256()
    with open(features, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    ok = h.hexdigest() == rec
    return {"fresh": ok, "why": None if ok else "feature artifact changed since the status "
            "was written (recorded %s, on disk %s)" % (rec[:12], h.hexdigest()[:12])}


class ProductionDatasetNotReady(RuntimeError):
    """Official production training was requested on a dataset that has not passed its gates."""


def status(path: str = STATUS_5H, features: str = FEATURES_5H) -> Dict:
    if not os.path.exists(path):
        return {"ready": False, "failures": ["no Phase 5H status at %s" % path], "gates": {}}
    with open(path, encoding="utf-8") as fh:
        doc = json.load(fh)
    gates = dict(doc.get("gates") or {})
    fr = freshness(doc, features)
    gates["feature_artifact_fresh"] = fr["fresh"]
    fails = ["%s (%s)" % (k, why) for k, why in REQUIRED.items() if gates.get(k) is not True]
    if not fr["fresh"]:
        fails[[f.split(" ")[0] for f in fails].index("feature_artifact_fresh")] += ": " + fr["why"]
    if doc.get("final_status") not in ("READY_FOR_SPLIT", "READY_FOR_TRAINING"):
        fails.append("Phase 5H final_status is %s" % doc.get("final_status"))
    return {"ready": not fails, "failures": fails, "gates": gates,
            "final_status": doc.get("final_status"), "generated_at": doc.get("generated_at"),
            "source": path}


def assert_production_ready(path: str = STATUS_5H, features: str = FEATURES_5H) -> Dict:
    s = status(path, features)
    if not s["ready"]:
        raise ProductionDatasetNotReady(
            "OFFICIAL production training refused - %d gate(s) fail: %s"
            % (len(s["failures"]), "; ".join(s["failures"])))
    return s
