"""
Person-ReID benchmark for identity V5.

    python scripts/player_identity_v5_reid_benchmark.py

1. INVENTORY  every local model file that could be mistaken for a person-ReID model (torch hub
              cache, Hugging Face cache, rtmlib cache, the project's runs/), classified by what
              it is. Nothing is downloaded.
2. REGISTRY   config/reid_models.json: the only models V5 may load.
3. EVALUATION for each APPROVED model: load status, embedding dimension, CPU/GPU latency per
              crop (batch of real dev crops), extra VRAM, and the same-person vs same-kit
              teammate AUC on labelled development crops (upload_85833c4c32, v1.1). With no
              approved model: NOT_RUN, and V5 runs on non-ReID evidence.

Writes outputs/player_identity_benchmark/v5_reid_benchmark.json.
"""
from __future__ import annotations

import glob
import importlib.util
import json
import os
import sys
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.identity import person_reid as PR                        # noqa: E402

OUT = os.path.join(ROOT, "outputs", "player_identity_benchmark", "v5_reid_benchmark.json")
HOME = os.path.expanduser("~")
SEARCH = {
    "torch_hub": os.path.join(HOME, ".cache", "torch", "hub", "checkpoints"),
    "huggingface": os.path.join(HOME, ".cache", "huggingface", "hub"),
    "rtmlib": os.path.join(HOME, ".cache", "rtmlib"),
    "project_runs": os.path.join(ROOT, "runs"),
}
KINDS = (          # checked in order, against the file's whole relative path
    (("keypointrcnn", "vitpose", "rtmpose"), "POSE_MODEL", "keypoints, not identity"),
    (("resnet", "alexnet", "vgg", "densenet", "googlenet", "mobilenet", "squeezenet"),
     "IMAGENET_CLASSIFIER", "not a person-ReID model; measured AUC 0.59 / 0.57 (ResNet18/50) "
                            "on same-kit teammates in the hardening"),
    (("qwen",), "LANGUAGE_OR_VISION_LANGUAGE_MODEL",
     "general (V)LM; no person-ReID training (Qwen3-VL-8B / Qwen2.5-1.5B)"),
    (("person_medium", "racket_medium", "shuttle_medium"), "PROJECT_DETECTOR",
     "the project's own detectors: detection, not identity"),
    (("osnet", "reid", "market1501", "msmt17", "fastreid", "torchreid"), "PERSON_REID",
     "candidate person-ReID model - needs licence, provenance and approval in the registry"),
)


def inventory():
    rows = []
    for where, path in SEARCH.items():
        if not os.path.isdir(path):
            rows.append({"location": where, "path": path, "exists": False})
            continue
        files = [p for p in glob.glob(os.path.join(path, "**", "*"), recursive=True)
                 if os.path.isfile(p) and p.lower().endswith((".pth", ".pt", ".onnx",
                                                              ".safetensors", ".bin"))]
        dirs = [d for d in glob.glob(os.path.join(path, "models--*"))]
        for p in files + dirs:
            name = os.path.relpath(p, path).lower()
            kind, note = "UNCLASSIFIED", None
            for keys, k, n in KINDS:
                if any(x in name for x in keys):
                    kind, note = k, n
                    break
            rows.append({"location": where, "file": os.path.relpath(p, path), "kind": kind,
                         "note": note})
    return rows


def dev_crops(n_max=200):
    """Labelled development crops: (crop, person, team)."""
    def _load(name):
        spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, "scripts",
                                                                         f"{name}.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    import cv2
    HB = _load("player_identity_hardening_benchmark")
    clip = "upload_85833c4c32"
    a = json.load(open(os.path.join(ROOT, "outputs", "analysis", f"{clip}.json"),
                       encoding="utf-8"))
    from src.identity import player_identity as PI
    from src.identity import player_identity_io as IO
    m = PI.PlayerIdentityManager({"appearance": False}, video_id=clip, fps=IO.cap_fps(a["video"]))
    for rec in IO.iter_jsonl(a["jsonl"]):
        m.update(rec)
    gt = json.load(open(os.path.join(HB.GT_DIR, HB.CLIPS[clip]["gt"]), encoding="utf-8"))
    tab = HB.BENCH.gt_table(gt, m)
    want = {}
    for (f, tid), (p, team, lvl, role) in sorted(tab.items()):
        if lvl == "PERSON" and role == "PLAYER" and f % 30 == 0:
            o = next((o for o in m.tracks[tid] if o.frame == f), None)
            if o is not None and o.h >= 80:
                want.setdefault(f, []).append((o.bbox, p, team))
    cap = cv2.VideoCapture(a["video"])
    out = []
    for f in sorted(want)[:n_max]:
        cap.set(cv2.CAP_PROP_POS_FRAMES, f)
        ok, img = cap.read()
        if not ok:
            continue
        for box, p, team in want[f]:
            x1, y1, x2, y2 = (int(v) for v in box)
            out.append((img[max(0, y1):y2, max(0, x1):x2].copy(), p, team))
    cap.release()
    return out


def auc(pos, neg):
    if not pos or not neg:
        return None
    pos, neg = np.array(pos), np.array(neg)
    return float((pos[:, None] > neg[None, :]).mean() + 0.5 * (pos[:, None] == neg[None, :]).mean())


def evaluate(name, crops):
    p = PR.make_person_reid(name)
    rec = {"name": name, "meta": p.meta()}
    if not p.available():
        rec["status"] = "UNAVAILABLE"
        return rec
    import torch
    vram0 = torch.cuda.memory_allocated() if torch.cuda.is_available() else None
    t0 = time.perf_counter()
    embs = [(p.extract_embedding(c), person, team) for c, person, team in crops]
    dt = time.perf_counter() - t0
    embs = [(e, person, team) for e, person, team in embs if e is not None]
    same, mate, other = [], [], []
    for i in range(len(embs)):
        for j in range(i + 1, len(embs)):
            s = p.compare(embs[i][0], embs[j][0])
            if embs[i][1] == embs[j][1]:
                same.append(s)
            elif embs[i][2] == embs[j][2]:
                mate.append(s)
            else:
                other.append(s)
    rec.update(status="EVALUATED", crops=len(crops), embedded=len(embs),
               embedding_dim=int(embs[0][0].shape[0]) if embs else None,
               ms_per_crop=round(1000 * dt / max(1, len(crops)), 3),
               extra_vram_bytes=(torch.cuda.memory_allocated() - vram0)
               if vram0 is not None else None,
               auc_same_person_vs_teammate=auc(same, mate),
               auc_same_person_vs_other_team=auc(same, other))
    return rec


def main():
    reg = PR.registry()
    approved = PR.approved_names()
    out = {"measured_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
           "inventory": inventory(), "registry": reg, "approved_models": approved,
           "evaluations": [],
           "status": None}
    person_reid_found = [r for r in out["inventory"] if r.get("kind") == "PERSON_REID"]
    out["person_reid_files_found_locally"] = person_reid_found
    if not approved:
        out["status"] = ("NOT_RUN: no approved person-ReID model (config/reid_models.json is "
                         "empty; no person-ReID checkpoint exists locally). V5 runs on shirt, "
                         "lower-body, pose, court-context and history evidence; ReID is "
                         "UNAVAILABLE in every V5 record.")
    else:
        crops = dev_crops()
        out["evaluations"] = [evaluate(n, crops) for n in approved]
        out["status"] = "EVALUATED"
    json.dump(out, open(OUT, "w", encoding="utf-8"), indent=1, default=str)
    print(out["status"])
    print("inventory:", {k: sum(1 for r in out["inventory"] if r.get("kind") == k)
                         for k in {r.get("kind") for r in out["inventory"]}})
    print("written", OUT)


if __name__ == "__main__":
    main()
