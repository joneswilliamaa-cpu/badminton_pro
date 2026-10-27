"""
Export a trained checkpoint: PyTorch checkpoint, TorchScript (traced), ONNX when the onnx package
is installed. Each exported form is checked against the eager model on REAL samples, including
windows with missing modalities, and the maximum absolute logit difference is recorded against a
documented tolerance. A form that exceeds it is reported FAILED, never shipped silently.

IMMUTABLE. An export directory that already exists is never overwritten. A PRODUCTION export
(models/stroke_classifier/production/<version>/) needs a PRODUCTION checkpoint; anything else is
exported elsewhere (outputs/ or models/stroke_classifier/experimental/) and labelled EXPERIMENTAL
in its model card.
"""
from __future__ import annotations

import datetime
import importlib.util
import json
import os
import shutil
import sys
from typing import Dict, Optional

import numpy as np
import torch
import torch.nn as nn
import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.stroke_multimodal import config as C, model as MM              # noqa: E402

TOLERANCE = 1e-4                       # max |logit difference|, fp32, same device
# production-approved models only; experiments go to models/stroke_classifier/experimental/
PRODUCTION_ROOT = os.path.join(ROOT, "models", "stroke_classifier", "production")
INPUTS = ("engineered_features", "engineered_mask", "pose", "pose_mask", "shuttle",
          "shuttle_mask", "racket", "racket_mask", "context", "context_mask",
          "modality_available")


class ExportRefused(RuntimeError):
    pass


class PositionalWrapper(nn.Module):
    """dict-input model -> positional tensors in INPUTS order -> logits (export-friendly)."""

    def __init__(self, net: nn.Module):
        super().__init__()
        self.net = net

    def forward(self, engineered_features, engineered_mask, pose, pose_mask, shuttle,
                shuttle_mask, racket, racket_mask, context, context_mask, modality_available):
        b = {"engineered_features": engineered_features, "engineered_mask": engineered_mask,
             "pose": pose, "pose_mask": pose_mask, "shuttle": shuttle,
             "shuttle_mask": shuttle_mask, "racket": racket, "racket_mask": racket_mask,
             "context": context, "context_mask": context_mask,
             "modality_available": modality_available}
        return self.net(b)["logits"]


def load_checkpoint(path: str):
    ck = torch.load(path, map_location="cpu", weights_only=True)
    net = MM.build(ck["config"], C.skeleton()["edges"])
    net.load_state_dict(ck["state_dict"], strict=True)
    return ck, net.eval()


_rel = C.relpath


def with_masked_copies(batch: Dict[str, torch.Tensor], n: int = 8) -> Dict[str, torch.Tensor]:
    """
    Verification input: the real windows, plus copies of the first `n` with one modality at a
    time marked unavailable and fully masked - the exact path inference takes when a modality is
    absent. Used only to CHECK exported forms; never for training.
    """
    parts = [batch]
    groups = {1: ("pose_mask",), 2: ("shuttle_mask", "racket_mask"), 3: ("context_mask",)}
    for col, masks in groups.items():
        c = {k: v[:n].clone() for k, v in batch.items()}
        c["modality_available"][:, col] = False
        for m in masks:
            c[m][:] = False
        parts.append(c)
    return {k: torch.cat([p[k] for p in parts]) for k in batch}


def _max_diff(a, b) -> float:
    return float(np.abs(np.asarray(a, np.float64) - np.asarray(b, np.float64)).max())


def export(checkpoint: str, batch: Dict[str, torch.Tensor], out_dir: Optional[str] = None,
           version: Optional[str] = None) -> Dict:
    """`batch`: real samples (dict of CPU tensors in INPUTS) used to trace and to verify."""
    ck, net = load_checkpoint(checkpoint)
    batch = with_masked_copies(batch)
    production = ck["mode"] == C.MODE_PRODUCTION
    if out_dir is None:
        if not production:
            raise ExportRefused("a non-PRODUCTION checkpoint needs an explicit out_dir "
                                "outside models/stroke_classifier/production/")
        out_dir = os.path.join(PRODUCTION_ROOT, version or "stroke_multimodal_v1")
    real = os.path.realpath(out_dir)
    if not production and (real + os.sep).startswith(os.path.realpath(PRODUCTION_ROOT) + os.sep):
        raise ExportRefused("%s checkpoint may not be exported into %s" % (ck["mode"],
                                                                          PRODUCTION_ROOT))
    if os.path.exists(out_dir):
        raise ExportRefused("%s exists - exports are immutable, choose a new version" % out_dir)
    os.makedirs(out_dir)
    args = tuple(batch[k] for k in INPUTS)
    wrapper = PositionalWrapper(net).eval()
    with torch.no_grad():
        eager = wrapper(*args).numpy()
    report = {"checkpoint": _rel(checkpoint), "mode": ck["mode"],
              "experiment_id": ck["experiment_id"], "tolerance_max_abs_logit": TOLERANCE,
              "verification_samples": int(args[0].shape[0]),
              "verification_missing_modalities": {
                  "pose": int((~batch["modality_available"][:, 1]).sum()),
                  "trajectory": int((~batch["modality_available"][:, 2]).sum()),
                  "context": int((~batch["modality_available"][:, 3]).sum())},
              "created_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
              "forms": {}}
    shutil.copyfile(checkpoint, os.path.join(out_dir, "model.pt"))
    report["forms"]["pytorch"] = {"file": "model.pt", "status": "OK"}
    # ---- TorchScript
    try:
        with torch.no_grad():
            ts = torch.jit.trace(wrapper, args, check_trace=False)
            ts.save(os.path.join(out_dir, "model.ts"))
            ts2 = torch.jit.load(os.path.join(out_dir, "model.ts"))
            # a DIFFERENT batch size than the trace, to catch baked shapes
            half = tuple(a[: max(1, a.shape[0] // 2)] for a in args)
            d = max(_max_diff(ts2(*args).numpy(), eager),
                    _max_diff(ts2(*half).numpy(), wrapper(*half).numpy()))
        report["forms"]["torchscript"] = {"file": "model.ts", "max_abs_diff": d,
                                          "status": "OK" if d <= TOLERANCE else "FAILED"}
    except Exception as e:                                           # noqa: BLE001
        report["forms"]["torchscript"] = {"status": "FAILED", "error": repr(e)[:400]}
    # ---- ONNX
    if importlib.util.find_spec("onnx") is None:
        report["forms"]["onnx"] = {"status": "NOT_AVAILABLE",
                                   "why": "the onnx package is not installed in this environment "
                                          "(.venv313); torch.onnx.export needs it"}
    else:
        try:
            path = os.path.join(out_dir, "model.onnx")
            torch.onnx.export(wrapper, args, path, input_names=list(INPUTS),
                              output_names=["logits"], opset_version=17,
                              dynamic_axes={k: {0: "batch"} for k in list(INPUTS) + ["logits"]})
            if importlib.util.find_spec("onnxruntime") is None:
                report["forms"]["onnx"] = {"file": "model.onnx", "status": "EXPORTED_UNVERIFIED",
                                           "why": "onnxruntime not installed"}
            else:
                import onnxruntime as ort
                sess = ort.InferenceSession(path, providers=["CPUExecutionProvider"])
                feed = {k: batch[k].numpy() for k in INPUTS}
                d = _max_diff(sess.run(None, feed)[0], eager)
                report["forms"]["onnx"] = {"file": "model.onnx", "max_abs_diff": d,
                                           "status": "OK" if d <= TOLERANCE else "FAILED"}
        except Exception as e:                                       # noqa: BLE001
            report["forms"]["onnx"] = {"status": "FAILED", "error": repr(e)[:400]}
    # ---- side files
    with open(os.path.join(out_dir, "config.yaml"), "w", encoding="utf-8") as fh:
        yaml.safe_dump(ck["config"], fh, sort_keys=False)
    shutil.copyfile(C.CLASS_MAPPING_PATH, os.path.join(out_dir, "class_mapping.json"))
    with open(os.path.join(out_dir, "normalizer.json"), "w", encoding="utf-8") as fh:
        json.dump(ck.get("normalisers"), fh, indent=1)
    with open(os.path.join(out_dir, "pipeline_fingerprint.json"), "w", encoding="utf-8") as fh:
        json.dump(ck["pipeline_fingerprint"], fh, indent=1, default=str)
    with open(os.path.join(out_dir, "export_report.json"), "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=1)
    with open(os.path.join(out_dir, "model_card.md"), "w", encoding="utf-8") as fh:
        fh.write(model_card(ck, report))
    report["out_dir"] = out_dir
    return report


def model_card(ck: Dict, report: Dict, experiment: Optional[Dict] = None) -> str:
    status = "PRODUCTION" if ck["mode"] == C.MODE_PRODUCTION else \
        "%s - NOT A PRODUCTION MODEL" % ck["mode"]
    lines = ["# Stroke classifier model card", "",
             "**Status: %s**" % status, "",
             "| field | value |", "|---|---|",
             "| experiment_id | `%s` |" % ck["experiment_id"],
             "| architecture | `%s` (modalities: %s) |" % (
                 ck["config"]["arch"], ", ".join(ck["config"].get("modalities") or ["engineered"])),
             "| classes | %s (frozen order) |" % ", ".join(C.CLASS_NAMES),
             "| feature schema | `%s` |" % ck["feature_schema"]["version"],
             "| dataset fingerprint | `%s` |" % ck["dataset_fingerprint"],
             "| pipeline fingerprint | `%s` |" % ck["pipeline_fingerprint"]["fingerprint"],
             "| temperature | %.4f |" % ck["temperature"], ""]
    lines += ["## Export", ""]
    for k, v in report["forms"].items():
        lines.append("- **%s**: %s%s" % (k, v["status"], (" (max |logit diff| %.2e, tolerance "
                     "%.0e)" % (v["max_abs_diff"], TOLERANCE)) if "max_abs_diff" in v else
                     (" - " + v.get("why", v.get("error", ""))) if v["status"] != "OK" else ""))
    if ck["mode"] != C.MODE_PRODUCTION:
        lines += ["", "## Not for production use", "",
                  "Trained on the EXPERIMENTAL grouped split of a dataset that has NOT passed the "
                  "production gates (see reports/STROKE_PRODUCTION_READINESS_REPORT.md). Several "
                  "classes are confounded with their source dataset and High Serve has 3 training "
                  "windows. The inference API refuses this checkpoint unless "
                  "allow_experimental=True, and labels every result EXPERIMENTAL."]
    return "\n".join(lines) + "\n"
