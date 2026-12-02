"""
Stroke classification: what can and cannot be evaluated.

ACCURACY: NOT_EVALUATED_NO_ELIGIBLE_DATA. Every labelled stroke corpus in the repository is
either broadcast-derived (BFMD, ShuttleSet, FineBadminton, VideoBadminton: RESTRICTED_BROADCAST
or RESEARCH_ONLY) or empty (first-party: 0 consented recordings, 0 approved labels). Those sets
are not opened here.

WHAT IS VERIFIED (structure, from the loaded production checkpoint and code):
  - the supported taxonomy and the confidence threshold;
  - causal vs offline operation (the online checkpoint's load is attempted and its refusal
    recorded verbatim);
  - which attribution the model supports: contacts are attributed to a COURT HALF
    (PLAYER_01/PLAYER_02 are halves, not people), so singles hitter = half is supported,
    doubles hitter (which partner) is NOT, and no player-specific stroke model exists;
  - behaviour on generated rallies is in the contact_detection record (label distribution).
"""
from __future__ import annotations

from typing import Dict, List

from evaluation import core as C


def run(cfg: Dict) -> List[Dict]:
    from src.stroke import stroke_inference as SI
    from streamlit_app.services import contact_stroke_service as CSS
    b = CSS.ModelBundle().load()
    d = dict(b.stroke_describe)
    online = "outputs/stroke_models/BFMD_online_tcn.pt"
    try:
        SI.StrokeClassifier.load(online)
        online_state = "LOADED"
    except Exception as exc:                                               # noqa: BLE001
        online_state = "%s: %s" % (type(exc).__name__, str(exc).replace(C.ROOT, "").strip("\\/"))
    ck = C.checkpoint_sha("rt.stroke-classifier")
    rec = C.new_record("stroke_classification", model_id="rt.stroke-classifier",
                       model_sha256=ck["disk_sha256"], config={"checkpoint": ck["path"]},
                       dataset_id=None,
                       dataset_provenance="NONE ELIGIBLE: labelled stroke data is broadcast-"
                                          "derived or research-only; first-party labels: 0",
                       data_kind="NONE", ground_truth_version=None)
    rec["metrics"] = {
        "taxonomy_source_labels": d.get("source_labels"),
        "classes": d.get("classes"),
        "confidence_threshold": d.get("confidence_threshold"),
        "confidence_calibrated": d.get("confidence_calibrated"),
        "window_mode": d.get("window_mode"), "window_frames": d.get("window_frames"),
        "causal_safe": d.get("causal_safe"),
        "online_causal_checkpoint": online_state,
        "uses_future_frames": True,
        "emits_unified_label": d.get("emits_unified_label"),
        "attribution_supported": {
            "singles_hitter": "court half of the contact (PLAYER_01 far/top, PLAYER_02 near/bottom)",
            "doubles_hitter": "NOT SUPPORTED: a half, never which partner",
            "player_specific_classification": "NOT SUPPORTED"},
        "per_class_precision_recall_f1": "NOT_EVALUATED_NO_ELIGIBLE_DATA",
        "macro_f1": None, "weighted_f1": None, "balanced_accuracy": None, "calibration": None,
        "registry_hash_matches_disk": ck["matches_registry"],
        "registry_packaging_decision": C.registry_model("rt.stroke-classifier")["packaging_decision"],
    }
    rec["limitations"] = [
        "no accuracy figure: no eligible labelled stroke data exists",
        "the online (causal) checkpoint is incompatible with this build (pre_frames 30 vs 15), "
        "so only offline inference exists: it reads ~15 frames after each contact; fine for "
        "post-match analysis, unusable for live use",
        "confidence is uncalibrated; the 0.5 display threshold is a dashboard constant",
        "on generated rallies the model labels mid-rally contacts 'flick_serve' (see the "
        "contact_detection record): no rally-position constraint exists",
        "REPLACEMENT_REQUIRED for commercial use (BFMD provenance)"]
    rec["evidence"] = ["src/stroke/stroke_inference.py", "outputs/stroke_models/BFMD_offline_tcn.pt",
                       "src/tests/test_stroke_inference.py::test_the_online_checkpoint_is_causal_safe"]
    C.decide(rec, "NOT_EVALUATED_NO_ELIGIBLE_DATA")
    return [rec]
