"""
The integrated path: permitted video -> this project's models -> events -> COURTSIDE-style view.

    1  gate      the project's rights gate (four_player_annotation.rights / data_readiness),
                 intended use "product", decided from the RECORDS for the sha256 the caller
                 names. The file is not read at all unless the records clear it.
    2  bytes     only then is the file hashed; it must be the cleared bytes
    3  perceive  src.unified_pipeline.UnifiedPerceptionPipeline - RF-DETR person / racket /
                 shuttle, ViTPose, the project's tracker and court - configured exactly as
                 scripts/analyse_video.py configures it, ONE pass. Records stay in memory:
                 nothing is written to outputs/analysis or the session registry
    4  analyse   contact_stroke_service.analyse (contact detector + the served stroke
                 classifier, models loaded once per process) and contact_identity_service.apply
    5  diagnose  stroke_report_diagnostics.diagnose (court check, per-contact outcome)
    6  view      courtside_viz.adapter.build
    7  render    courtside_viz.render.render_video - a second DECODE of the same cleared video,
                 no second inference

Stages 3 and 4 are injectable callables, so a test can stand in for the models and count calls.
Nothing here trains, downloads weights, enables a flag or writes outside `out_dir`.
"""
from __future__ import annotations

import os
from typing import Any, Callable, Dict, Optional, Sequence, Tuple

ORCHESTRATOR_VERSION = "courtside_viz_orchestrator/1"
PRODUCT_USES = ("product",)

_MODELS = {"bundle": None, "loads": 0}


class Refused(PermissionError):
    """The video is not cleared for this use, or is not the cleared bytes."""


# ------------------------------------------------------------------ default stages
def perceive_with_project_pipeline(video_path: str, start_sec: float = 0.0,
                                   seconds: float = 0.0
                                   ) -> Tuple[list, Dict[str, Any]]:
    """The project's perception, one pass, configured as scripts/analyse_video.py does."""
    import yaml
    from src import experimental_full_stack as EFS
    from src.config_validation import apply_validated_thresholds
    import src.unified_pipeline as UP
    UnifiedPerceptionPipeline = UP.UnifiedPerceptionPipeline
    # the repository is wherever the project's pipeline lives, not wherever this file is
    root = os.path.dirname(os.path.dirname(os.path.abspath(UP.__file__)))
    with open(os.path.join(root, "config", "unified_pipeline.yaml"), encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    with open(os.path.join(root, cfg["base_config"]), encoding="utf-8") as f:
        base = yaml.safe_load(f)
    cfg = EFS.build_production_config(cfg, domain_sport="badminton", domain_declared=True,
                                      enable_llm=False)
    cfg["video"] = {"start_sec": float(start_sec), "seconds": float(seconds)}
    cfg["output"]["annotated_video"] = False
    cfg["benchmark"] = {"enabled": False, "cuda_sync": False, "warmup_frames": 0}
    apply_validated_thresholds(cfg)
    records: list = []
    pipe = UnifiedPerceptionPipeline(cfg, base)
    meta = pipe.run(video_path, on_record=records.append)
    return records, {"stride": int(cfg["runtime"].get("stride", 1)),
                     "device": getattr(pipe, "device", None),
                     "component_failures": (meta or {}).get("component_failures")
                     if isinstance(meta, dict) else None}


def analyse_with_project_services(records: list, analysis: Dict[str, Any]
                                  ) -> Dict[str, Any]:
    """Contacts, the served stroke classifier and identity - the dashboard's own chain.
    The models are loaded ONCE per process and reused."""
    from streamlit_app.services import contact_identity_service as CID
    from streamlit_app.services import contact_stroke_service as CSS
    if _MODELS["bundle"] is None:
        _MODELS["bundle"] = CSS.load_models()
        _MODELS["loads"] += 1
    return CID.apply(CSS.analyse(_MODELS["bundle"], records, analysis, {}), records,
                     analysis)


# ------------------------------------------------------------------ the path
def run(video_path: str, expected_sha256: str, gate, out_dir: str, *,
        perceive: Optional[Callable] = None, analyse: Optional[Callable] = None,
        start_sec: float = 0.0, seconds: float = 0.0, render: bool = True,
        layers: Optional[Sequence[str]] = None) -> Dict[str, Any]:
    from four_player_annotation import rights as R
    from streamlit_app.services import stroke_report_diagnostics as SRD
    from courtside_viz import adapter as AD
    from courtside_viz import render as RN
    perceive = perceive or perceive_with_project_pipeline
    analyse = analyse or analyse_with_project_services
    sha = str(expected_sha256 or "").lower()

    # 1 the gate, from the records alone
    verdict = gate.check(sha, video_path, PRODUCT_USES)
    if verdict.get("verdict") != R.PASS:
        raise Refused("NOT_CLEARED_FOR_PRODUCT_USE: " + ", ".join(verdict.get("reasons") or []))
    # 2 the bytes must be the cleared bytes
    if not os.path.isfile(video_path) or R.fingerprint(video_path) != sha:
        raise Refused("NOT_THE_CLEARED_BYTES")

    # 3-4 the project's models, once each
    records, perception_meta = perceive(video_path, start_sec, seconds)
    import cv2
    cap = cv2.VideoCapture(video_path)
    fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0) or 30.0
    wh = (int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)))
    cap.release()
    analysis = {"fps": fps, "width": wh[0], "height": wh[1]}
    result = analyse(records, analysis)
    # 4b the side-first attribution and landing layers (src/contact_events/trajectory_layers):
    # their own switch, off by default. Additive keys on the SAME result, from the SAME records:
    # no second inference, and nothing changes while the switch is off.
    from src.contact_events import trajectory_layers as TRL
    switch = TRL.current()
    if switch.any_enabled:
        result = TRL.attach(result, records, analysis, switch)

    # 5-6 diagnostics and the view
    diagnostics = SRD.diagnose(result, records, analysis)
    view = AD.build(records, result, diagnostics, frame_wh=wh)
    status = SRD.model_status(result, diagnostics)
    out: Dict[str, Any] = {
        "orchestrator_version": ORCHESTRATOR_VERSION,
        "video_sha256": sha,
        "gate": {"verdict": verdict.get("verdict"), "uses": list(PRODUCT_USES)},
        "records": len(records),
        "contacts": len((result or {}).get("events") or []),
        "stroke_model_status": status["status"],
        "by_outcome": status["by_outcome"],
        "court_states": view["court_states"],
        "perception": perception_meta,
        "rendered": None,
    }
    if switch.any_enabled:
        out["trajectory_layers"] = {
            "switch": dict(switch.values),
            "side_first_attribution": (result.get("side_first_attribution") or {}).get(
                "summary") or (result.get("side_first_attribution") or {}).get("state"),
            "landing_estimate": (result.get("landing_estimate") or {}).get("summary")
            or (result.get("landing_estimate") or {}).get("state")}
    # 7 render: a second decode of the SAME cleared video, no inference
    if render:
        os.makedirs(out_dir, exist_ok=True)
        target = os.path.join(out_dir, "courtside_overlay_%s.mp4" % sha[:12])
        out["rendered"] = RN.render_video(video_path, records, view, target,
                                          start_sec=start_sec, seconds=seconds,
                                          stride=int((perception_meta or {}).get("stride")
                                                     or 1),
                                          layers=layers or RN.LAYERS)
    out["view"] = view
    out["result"] = result
    out["diagnostics"] = diagnostics
    return out
