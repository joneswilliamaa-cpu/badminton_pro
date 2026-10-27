"""
Train a SOURCE-SPECIFIC temporal stroke classifier.

WHAT IS SELECTED ON WHAT
    Three architectures are fitted on TRAIN and compared on VALIDATION macro-F1. TEST is
    not read here at all - not for early stopping, not for selection, not for a sanity
    print. `src.stroke.evaluate` reads it, once, after the model is chosen.

WHY MACRO-F1 IS THE SELECTION METRIC
    The BFMD corpus is 33.8 : 1 majority to minority. Accuracy is maximised by a model
    that predicts `net_shot` and `lift` well and ignores `net_kill` and `flick_serve`
    entirely, which is not a stroke classifier. Macro-F1 makes the rare classes count.

IMBALANCE IS HANDLED AT THE LOSS AND NOWHERE ELSE
    Class-weighted focal loss on the TRAINING partition. No sample is synthesised,
    duplicated, interpolated or resampled, and the validation and test distributions are
    left exactly as measured - a rebalanced validation set would measure a corpus that
    does not exist.

DETERMINISM
    One seed, recorded. cuDNN is put in deterministic mode. A seed is provenance: it says
    the run can be repeated, not that any value was chosen by measuring an outcome.
"""
from __future__ import annotations

import argparse
import collections
import datetime
import io
import json
import os
import platform
import random
import sys
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import torch                                                            # noqa: E402
import torch.nn as nn                                                   # noqa: E402
from torch.utils.data import DataLoader, TensorDataset                  # noqa: E402

from src.stroke import feature_builder as FB                            # noqa: E402
from src.stroke import labels as L                                      # noqa: E402
from src.stroke import model as M                                       # noqa: E402
from src.stroke import temporal_dataset as TD                           # noqa: E402

TRAINER_VERSION = "stroke_trainer/1"
RANDOM_SEED = 20260918
CKPT_DIR = os.path.join(ROOT, "outputs", "stroke_models")


class TrainingError(RuntimeError):
    """Training could not proceed as specified."""


def _now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def seed_everything(seed: int = RANDOM_SEED) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    torch.cuda.manual_seed_all(seed)
    torch.backends.cudnn.deterministic = True
    torch.backends.cudnn.benchmark = False


# ---------------------------------------------------------------- metrics
def macro_f1(y_true: np.ndarray, y_pred: np.ndarray, n_classes: int
             ) -> Tuple[float, List[Dict[str, Any]]]:
    """
    Macro-F1 with per-class detail.

    A class with no true samples and no predictions contributes F1 = 0 and is FLAGGED
    rather than dropped from the average. Dropping it would raise the score by removing
    the classes the model is worst at.
    """
    per: List[Dict[str, Any]] = []
    for c in range(n_classes):
        tp = int(np.sum((y_pred == c) & (y_true == c)))
        fp = int(np.sum((y_pred == c) & (y_true != c)))
        fn = int(np.sum((y_pred != c) & (y_true == c)))
        support = int(np.sum(y_true == c))
        p = tp / (tp + fp) if (tp + fp) else 0.0
        r = tp / (tp + fn) if (tp + fn) else 0.0
        f = 2 * p * r / (p + r) if (p + r) else 0.0
        per.append({"class_index": c, "support": support, "tp": tp, "fp": fp, "fn": fn,
                    "precision": round(p, 6), "recall": round(r, 6),
                    "f1": round(f, 6),
                    "absent_from_partition": support == 0})
    present = [x for x in per if x["support"] > 0]
    mf = sum(x["f1"] for x in present) / len(present) if present else 0.0
    return float(mf), per


def summarise(y_true: np.ndarray, y_pred: np.ndarray, n_classes: int) -> Dict[str, Any]:
    mf, per = macro_f1(y_true, y_pred, n_classes)
    n = len(y_true)
    acc = float(np.mean(y_true == y_pred)) if n else 0.0
    present = [x for x in per if x["support"] > 0]
    tot = sum(x["support"] for x in present) or 1
    return {
        "samples": int(n),
        "accuracy": round(acc, 6),
        "macro_precision": round(sum(x["precision"] for x in present)
                                 / max(1, len(present)), 6),
        "macro_recall": round(sum(x["recall"] for x in present)
                              / max(1, len(present)), 6),
        "macro_f1": round(mf, 6),
        "weighted_f1": round(sum(x["f1"] * x["support"] for x in present) / tot, 6),
        "classes_present": len(present),
        "per_class": per,
    }


# ---------------------------------------------------------------- training loop
def train_one(arch: str, data: Dict[str, np.ndarray], taxonomy: L.SourceTaxonomy,
              window_mode: str, device: torch.device, epochs: int = 60,
              batch_size: int = 64, lr: float = 1e-3, hidden: int = 128,
              dropout: float = 0.3, gamma: float = 1.0, weight_decay: float = 1e-4,
              patience: int = 12, verbose: bool = True) -> Dict[str, Any]:
    """
    Fit one architecture. Returns the best-on-VALIDATION state and its history.

    Early stopping watches VALIDATION macro-F1. It never watches TEST.
    """
    seed_everything(RANDOM_SEED)
    Xtr = torch.from_numpy(data["X_train"])
    ytr = torch.from_numpy(data["y_train"])
    Xva = torch.from_numpy(data["X_val"])
    yva = torch.from_numpy(data["y_val"])
    if not len(Xtr):
        raise TrainingError("the TRAIN partition is empty; there is nothing to fit")
    if not len(Xva):
        raise TrainingError("the VALIDATION partition is empty; selection would be blind")

    n_classes = len(taxonomy)
    window, n_features = Xtr.shape[1], Xtr.shape[2]
    net = M.build_model(arch, n_classes, window, n_features, taxonomy.dataset,
                        window_mode, hidden, dropout).to(device)
    net.norm.fit(Xtr.to(device))

    # Weights from the TRAIN counts actually present, not from the corpus-wide taxonomy
    # counts: the partition is what the loss sees.
    tr_counts = collections.Counter(int(v) for v in ytr.tolist())
    total = sum(tr_counts.values())
    raw = [total / (n_classes * max(1, tr_counts.get(c, 0))) for c in range(n_classes)]
    mean = sum(raw) / len(raw)
    weights = torch.tensor([w / mean for w in raw], dtype=torch.float32, device=device)
    crit = M.FocalLoss(weight=weights, gamma=gamma).to(device)

    opt = torch.optim.AdamW(net.parameters(), lr=lr, weight_decay=weight_decay)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=epochs)
    loader = DataLoader(TensorDataset(Xtr, ytr), batch_size=batch_size, shuffle=True,
                        drop_last=False,
                        generator=torch.Generator().manual_seed(RANDOM_SEED))

    best = {"macro_f1": -1.0, "epoch": -1, "state": None, "val": None}
    history: List[Dict[str, Any]] = []
    stale = 0
    t0 = time.perf_counter()
    for ep in range(1, int(epochs) + 1):
        net.train()
        tot_loss = 0.0
        seen = 0
        for xb, yb in loader:
            xb, yb = xb.to(device), yb.to(device)
            opt.zero_grad(set_to_none=True)
            loss = crit(net(xb), yb)
            loss.backward()
            nn.utils.clip_grad_norm_(net.parameters(), 5.0)
            opt.step()
            tot_loss += float(loss.item()) * len(xb)
            seen += len(xb)
        sched.step()

        net.eval()
        with torch.no_grad():
            pv = []
            for i in range(0, len(Xva), 256):
                pv.append(net(Xva[i:i + 256].to(device)).argmax(1).cpu())
            pred = torch.cat(pv).numpy() if pv else np.zeros(0, dtype=np.int64)
        val = summarise(yva.numpy(), pred, n_classes)
        history.append({"epoch": ep, "train_loss": round(tot_loss / max(1, seen), 6),
                        "val_macro_f1": val["macro_f1"],
                        "val_accuracy": val["accuracy"]})
        if val["macro_f1"] > best["macro_f1"]:
            best = {"macro_f1": val["macro_f1"], "epoch": ep,
                    "state": {k: v.detach().cpu().clone()
                              for k, v in net.state_dict().items()},
                    "val": val}
            stale = 0
        else:
            stale += 1
        if verbose and (ep % 5 == 0 or ep == 1):
            print(f"    {arch:4s} ep{ep:3d} loss={tot_loss/max(1,seen):.4f} "
                  f"val_macroF1={val['macro_f1']:.4f} acc={val['accuracy']:.4f}",
                  file=sys.stderr, flush=True)
        if stale >= patience:
            if verbose:
                print(f"    {arch:4s} early stop at ep{ep} "
                      f"(no val gain for {patience} epochs)", file=sys.stderr)
            break

    if best["state"] is None:
        raise TrainingError(f"{arch} produced no usable epoch")
    net.load_state_dict(best["state"])
    return {
        "architecture": arch,
        "model": net,
        "best_epoch": best["epoch"],
        "validation": best["val"],
        "history": history,
        "epochs_run": len(history),
        "train_seconds": round(time.perf_counter() - t0, 2),
        "parameters": net.parameter_count(),
        "description": net.describe(),
        "train_class_counts": {taxonomy.label(c): tr_counts.get(c, 0)
                               for c in range(n_classes)},
        "class_weights": {taxonomy.label(c): round(float(weights[c]), 4)
                          for c in range(n_classes)},
    }


def run(dataset: str = L.BFMD, mode: str = FB.MODE_OFFLINE,
        archs: Sequence[str] = M.ARCHITECTURES, epochs: int = 60,
        batch_size: int = 64, lr: float = 1e-3, hidden: int = 128,
        dropout: float = 0.3, gamma: float = 1.0, cache_dir: str = TD.CACHE_DIR,
        ckpt_dir: str = CKPT_DIR, device_name: Optional[str] = None,
        verbose: bool = True) -> Dict[str, Any]:
    """Train every requested architecture, select on validation, save the winner."""
    L.assert_no_unification()
    cached = TD.load_cached(dataset, mode, cache_dir)
    arrays, manifest = cached["arrays"], cached["manifest"]
    taxonomy = L.taxonomy_from_dict(manifest["taxonomy"])
    leak = TD.verify_no_video_leakage(manifest)
    if not leak["clean"]:
        raise TrainingError(
            f"the cached dataset has video-level leakage: {leak['overlaps']}. Training "
            f"on it would make every validation number meaningless.")

    device = torch.device(device_name or
                          ("cuda" if torch.cuda.is_available() else "cpu"))
    if verbose:
        print(f"  device={device} "
              f"{torch.cuda.get_device_name(0) if device.type == 'cuda' else ''}",
              file=sys.stderr)

    results: Dict[str, Any] = {}
    trained: Dict[str, Any] = {}
    for arch in archs:
        if verbose:
            print(f"  fitting {arch} ...", file=sys.stderr)
        out = train_one(arch, arrays, taxonomy, mode, device, epochs, batch_size, lr,
                        hidden, dropout, gamma, verbose=verbose)
        trained[arch] = out
        results[arch] = {k: v for k, v in out.items() if k != "model"}

    ranked = sorted(results, key=lambda a: results[a]["validation"]["macro_f1"],
                    reverse=True)
    selected = ranked[0]
    net = trained[selected]["model"]

    os.makedirs(ckpt_dir, exist_ok=True)
    ckpt_path = os.path.join(ckpt_dir, f"{dataset}_{mode}_{selected}.pt")
    payload = {
        "trainer_version": TRAINER_VERSION,
        "model_version": M.MODEL_VERSION,
        "saved_at": _now(),
        "state_dict": net.state_dict(),
        "architecture": selected,
        "source_dataset": dataset,
        "classification_mode": "source_specific",
        "window_mode": mode,
        "window_frames": int(arrays["X_train"].shape[1]),
        "features_per_frame": int(arrays["X_train"].shape[2]),
        "hidden": hidden,
        "dropout": dropout,
        "n_classes": len(taxonomy),
        "taxonomy": taxonomy.to_dict(),
        "feature_schema": manifest["window"],
        "feature_names": list(FB.FEATURE_NAMES),
        "random_seed": RANDOM_SEED,
        "selected_on": "validation macro_f1",
        "validation": trained[selected]["validation"],
        "test_read_during_training": False,
    }
    torch.save(payload, ckpt_path)

    report = {
        "trainer_version": TRAINER_VERSION,
        "trained_at": _now(),
        "source_dataset": dataset,
        "classification_mode": "source_specific",
        "mode_reason": L.assert_no_unification(),
        "window": manifest["window"],
        "taxonomy": manifest["taxonomy"],
        "partitions": {p: {"samples": manifest["partitions"][p]["samples"],
                           "videos": len(manifest["partitions"][p]["videos"]),
                           "class_distribution":
                               manifest["partitions"][p]["class_distribution"]}
                       for p in TD.PARTITIONS},
        "video_leakage": leak,
        "split_unit": "video",
        "architectures": results,
        "ranking": [{"architecture": a,
                     "validation_macro_f1": results[a]["validation"]["macro_f1"],
                     "validation_accuracy": results[a]["validation"]["accuracy"],
                     "parameters": results[a]["parameters"]} for a in ranked],
        "selected_architecture": selected,
        "checkpoint": os.path.relpath(ckpt_path, ROOT).replace("\\", "/"),
        "imbalance_handling": {
            "method": "class-weighted focal loss on TRAIN only",
            "focal_gamma": gamma,
            "weights": trained[selected]["class_weights"],
            "oversampling": "none",
            "synthetic_samples": "none",
            "validation_and_test_distributions": "unchanged as measured",
        },
        "environment": {
            "python": sys.version.split()[0],
            "torch": torch.__version__,
            "platform": platform.platform(),
            "device": str(device),
            "gpu": torch.cuda.get_device_name(0) if device.type == "cuda" else None,
        },
        "test_partition_read": False,
    }
    rpath = os.path.join(ckpt_dir, f"{dataset}_{mode}_training_report.json")
    with io.open(rpath, "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=1, ensure_ascii=False)
    report["report_file"] = os.path.relpath(rpath, ROOT).replace("\\", "/")
    return report


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dataset", default=L.BFMD, choices=list(L.SOURCE_DATASETS))
    ap.add_argument("--mode", default=FB.MODE_OFFLINE, choices=list(FB.WINDOW_MODES))
    ap.add_argument("--arch", action="append", default=None,
                    choices=list(M.ARCHITECTURES))
    ap.add_argument("--epochs", type=int, default=60)
    ap.add_argument("--batch-size", type=int, default=64)
    ap.add_argument("--lr", type=float, default=1e-3)
    ap.add_argument("--hidden", type=int, default=128)
    ap.add_argument("--dropout", type=float, default=0.3)
    ap.add_argument("--gamma", type=float, default=1.0,
                    help="focal gamma; 0 gives plain weighted cross-entropy")
    ap.add_argument("--cache-dir", default=TD.CACHE_DIR)
    ap.add_argument("--ckpt-dir", default=CKPT_DIR)
    ap.add_argument("--device", default=None)
    a = ap.parse_args(argv)

    rep = run(a.dataset, a.mode, a.arch or list(M.ARCHITECTURES), a.epochs,
              a.batch_size, a.lr, a.hidden, a.dropout, a.gamma, a.cache_dir,
              a.ckpt_dir, a.device)
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps({
        "source_dataset": rep["source_dataset"],
        "window_mode": rep["window"]["window_mode"],
        "partitions": {p: rep["partitions"][p]["samples"] for p in TD.PARTITIONS},
        "ranking": rep["ranking"],
        "selected": rep["selected_architecture"],
        "checkpoint": rep["checkpoint"],
        "report": rep["report_file"],
    }, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
