"""
V6 standalone ReID benchmark (brief section 27) - BEFORE any ReID enters V6.

    python scripts/player_identity_v6_reid_benchmark.py

Embeddings compared on the SAME labelled keyframe crops (full body) of the development,
validation and regression clips (model-made labels; never the final test):
    hsv_shirt          V5's own shirt colour histogram (the baseline the brief calls "shirt colour")
    imagenet_resnet50  torchvision ResNet50 ImageNet weights already in the torch-hub cache
                       (no download); global-average pool, 2048-d
    detector_dinov2    the registry candidate `person_detector_dinov2_backbone` (benchmark purpose;
                       NOT approved, NOT trained for identity)
No ReID-trained checkpoint exists locally, so none is measured (not claimed).

Units: a person in one scene (between two camera cuts) = the mean embedding of its crops (>= 3).
That is the level V5/V6 decide at (a chain), not single crops.
    positive pair      same person, two different scenes        (re-identification across a cut)
    same-kit negative  two team-mates (same kit), any scenes     (the F-V5-1 confusion)
    cross-team negative different teams
Metrics per embedding: ROC-AUC (all negatives; same-kit only; cross-team only), TAR at FAR 1% /
10% (same-kit negatives), best-threshold pair accuracy with its false merge / false split rates
(IN-SAMPLE, optimistic), teammate ranking accuracy (sim(A_i, A_j) > sim(A_i, B_j) over every
positive pair and every team-mate unit B_j of the same later scene), latency per crop, peak RSS,
peak VRAM. Writes outputs/player_identity_benchmark/v6_reid_benchmark.json.
"""
from __future__ import annotations

import importlib.util
import json
import os
import sys
import time
from collections import defaultdict

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.identity import player_identity_io as IO                 # noqa: E402
from src.identity import player_identity_v6_evidence as EV         # noqa: E402


def _load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, "scripts",
                                                                     f"{name}.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


C = _load("player_identity_v6_common")
OUT = os.path.join(C.B5.OUT, "v6_reid_benchmark.json")
MIN_CROPS = 3


def decode(jpeg):
    import cv2
    return cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)


class HSV:
    name = "hsv_shirt"

    def __init__(self):
        self.enc = IO.PlayerAppearanceEncoder()

    def batch(self, crops):
        boxes = [(0, 0, c.shape[1], c.shape[0]) for c in crops]
        out = []
        for c, b in zip(crops, boxes):
            e = self.enc.encode(c, [b])[0]
            out.append(None if e is None else np.asarray(e, np.float64))
        return out


class ResNet50:
    name = "imagenet_resnet50"

    def __init__(self):
        import torch
        import torchvision
        path = os.path.join(os.path.expanduser("~"), ".cache", "torch", "hub", "checkpoints",
                            "resnet50-11ad3fa6.pth")
        m = torchvision.models.resnet50(weights=None)
        m.load_state_dict(torch.load(path, map_location="cpu", weights_only=True))
        m.fc = torch.nn.Identity()
        self.dev = "cuda" if torch.cuda.is_available() else "cpu"
        self.m, self.torch = m.eval().to(self.dev), torch
        self.sha = EV.sha256_file(path)

    def batch(self, crops):
        import cv2
        torch = self.torch
        mean, std = np.array([0.485, 0.456, 0.406]), np.array([0.229, 0.224, 0.225])
        xs = [((cv2.cvtColor(cv2.resize(c, (128, 256)), cv2.COLOR_BGR2RGB) / 255.0 - mean)
               / std).transpose(2, 0, 1) for c in crops]
        with torch.inference_mode():
            e = self.m(torch.tensor(np.stack(xs), dtype=torch.float32, device=self.dev))
        return [x for x in e.float().cpu().numpy()]


class Candidate:
    name = "detector_dinov2"

    def __init__(self):
        self.p = EV.make_reid_v6("person_detector_dinov2_backbone", purpose="benchmark")
        if not self.p.available():
            raise RuntimeError(self.p.reason)

    def batch(self, crops):
        return self.p.extract_batch(crops)


def cos01(a, b):
    return float((np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b)) + 1) / 2)


def auc(pos, neg):
    if not pos or not neg:
        return None
    pos, neg = np.asarray(pos), np.asarray(neg)
    allv = np.concatenate([pos, neg])
    ranks = allv.argsort().argsort() + 1
    rp = ranks[:len(pos)].sum()
    return round(float((rp - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg))), 4)


def tar_at_far(pos, neg, far):
    if not pos or not neg:
        return None
    thr = float(np.quantile(neg, 1 - far))
    return round(float(np.mean(np.asarray(pos) > thr)), 4)


def best_threshold(pos, neg):
    vals = sorted(set(pos) | set(neg))
    best = None
    for t in vals:
        fs = float(np.mean(np.asarray(pos) < t))
        fm = float(np.mean(np.asarray(neg) >= t))
        acc = (len(pos) * (1 - fs) + len(neg) * (1 - fm)) / (len(pos) + len(neg))
        if best is None or acc > best[0]:
            best = (acc, t, fm, fs)
    return {"pair_accuracy_in_sample": round(best[0], 4), "threshold": round(best[1], 4),
            "false_merge_rate": round(best[2], 4), "false_split_rate": round(best[3], 4)}


def main():
    import psutil
    torch = None
    try:
        import torch
    except ImportError:
        pass
    models, model_errors = [], {}
    for cls in (HSV, ResNet50, Candidate):
        try:
            models.append(cls())
        except Exception as exc:                                         # noqa: BLE001
            model_errors[cls.name] = f"{type(exc).__name__}: {exc}"[:200]
    units = defaultdict(lambda: defaultdict(list))   # model -> (clip, person, scene) -> embs
    meta = {}
    lat = defaultdict(float)
    ncrop = defaultdict(int)
    for clip in C.LABELLED:
        m, rows, info = C.load_labelled(clip)
        rows = [r for r in rows if r["person"] and r["level"] == "PERSON"
                and r["role"] == "PLAYER"]
        meta[clip] = {"crops": len(rows), "persons": sorted({r["person"] for r in rows}),
                      "teams": info["teams"]}
        crops = [decode(r["body"]) for r in rows]
        for mdl in models:
            for i in range(0, len(crops), 32):
                t = time.perf_counter()
                embs = mdl.batch(crops[i:i + 32])
                lat[mdl.name] += time.perf_counter() - t
                ncrop[mdl.name] += len(embs)
                for r, e in zip(rows[i:i + 32], embs):
                    if e is not None:
                        units[mdl.name][(clip, r["person"], r["scene"], r["team"])].append(e)
        print(clip, meta[clip])
    res = {}
    for mdl in models:
        U = {k: np.mean(v, axis=0) for k, v in units[mdl.name].items() if len(v) >= MIN_CROPS}
        keys = list(U)
        pos, kit, cross = [], [], []
        rank_ok = rank_n = 0
        for i, a in enumerate(keys):
            for b in keys[i + 1:]:
                if a[0] != b[0]:
                    continue
                s = cos01(U[a], U[b])
                if a[1] == b[1] and a[2] != b[2]:
                    pos.append(s)
                    # teammate ranking: a's twin b vs every teammate unit in b's scene
                    for c in keys:
                        if c[0] == a[0] and c[2] == b[2] and c[3] == a[3] and c[1] != a[1]:
                            rank_n += 1
                            rank_ok += s > cos01(U[a], U[c])
                elif a[1] != b[1] and a[3] == b[3]:
                    kit.append(s)
                elif a[1] != b[1]:
                    cross.append(s)
        res[mdl.name] = {
            "units": len(U), "positive_pairs": len(pos), "same_kit_negative_pairs": len(kit),
            "cross_team_negative_pairs": len(cross),
            "roc_auc_all": auc(pos, kit + cross), "roc_auc_same_kit": auc(pos, kit),
            "roc_auc_cross_team": auc(pos, cross),
            "tar_at_far_1pct_same_kit": tar_at_far(pos, kit, 0.01),
            "tar_at_far_10pct_same_kit": tar_at_far(pos, kit, 0.10),
            "same_kit_threshold": best_threshold(pos, kit) if pos and kit else None,
            "teammate_ranking_accuracy": (round(rank_ok / rank_n, 4) if rank_n else None),
            "teammate_ranking_comparisons": rank_n,
            "latency_ms_per_crop": round(1000 * lat[mdl.name] / max(1, ncrop[mdl.name]), 3)}
        print(mdl.name, json.dumps(res[mdl.name]))
    peak = psutil.Process().memory_info()
    out = {"schema": "player_identity_v6_reid_benchmark/1",
           "measured_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
           "labels": "MODEL_MADE", "final_test_read": False, "clips": meta,
           "models_measured": [m.name for m in models], "model_errors": model_errors,
           "reid_trained_models_measured": [],
           "note": "no ReID-trained checkpoint exists locally; none is claimed",
           "results": res,
           "peak_rss_mb": round((getattr(peak, "peak_wset", None) or peak.rss) / 2 ** 20, 1),
           "peak_vram_mb": (round(torch.cuda.max_memory_allocated() / 2 ** 20, 1)
                            if torch is not None and torch.cuda.is_available() else None)}
    json.dump(out, open(OUT, "w", encoding="utf-8"), indent=1, default=str)
    print("written", OUT)


if __name__ == "__main__":
    main()
