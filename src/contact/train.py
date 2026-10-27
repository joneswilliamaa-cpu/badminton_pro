"""
Train the contact detector (Phases 6, 8, 9) and calibrate its threshold on VALIDATION only.

WHAT IS SELECTED ON WHAT
    Architectures are fitted on TRAIN and compared on VALIDATION. The decision threshold is
    then swept on VALIDATION. TEST and the unseen video are not read here at all - not for
    early stopping, not for selection, not for the threshold. `src.contact.evaluate` reads
    them afterwards.

THE SELECTION METRIC IS RECALL-CONSTRAINED F1, NOT F1
    Phase 12 names recall as the most important metric because a missed contact removes a
    stroke and can move a rally boundary, while a false positive is absorbed by temporal NMS
    and by the rally machine's hysteresis. But selecting on recall alone picks the model that
    says "contact" everywhere. So the rule is: **among thresholds reaching at least
    `min_recall`, take the best F1; if none reaches it, take the best recall.** The
    constraint is declared before the sweep, not chosen after seeing one.

FRAME-LEVEL HERE, EVENT-LEVEL LATER
    These numbers are per-window frame classification. They are NOT the end-to-end contact
    recall, because several adjacent frames of one contact each count separately and temporal
    NMS has not run yet. `src.contact.detect` and `src.contact.evaluate` produce the
    event-level figures that compare against the 27% baseline.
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

from src.contact import dataset as CD                                   # noqa: E402
from src.contact import features as CF                                  # noqa: E402
from src.contact import labels as CL                                    # noqa: E402
from src.contact import model as CM                                     # noqa: E402

TRAINER_VERSION = "contact_trainer/1"
RANDOM_SEED = 20260918
CKPT_DIR = os.path.join(ROOT, "outputs", "contact_models")

# DECLARED BEFORE ANY SWEEP. Phase 9's threshold grid, verbatim.
THRESHOLD_GRID = (0.10, 0.15, 0.20, 0.25, 0.30, 0.35, 0.40, 0.45, 0.50,
                  0.55, 0.60, 0.65, 0.70, 0.75, 0.80, 0.85, 0.90)
# The recall floor the selection must reach before F1 is allowed to decide.
MIN_RECALL = 0.80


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


# ==================================================================== metrics
def binary_metrics(y: np.ndarray, p: np.ndarray, threshold: float) -> Dict[str, Any]:
    """Frame-level precision / recall / F1 at one threshold."""
    pred = (p >= float(threshold)).astype(np.int64)
    tp = int(np.sum((pred == 1) & (y == 1)))
    fp = int(np.sum((pred == 1) & (y == 0)))
    fn = int(np.sum((pred == 0) & (y == 1)))
    tn = int(np.sum((pred == 0) & (y == 0)))
    prec = tp / (tp + fp) if (tp + fp) else 0.0
    rec = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * prec * rec / (prec + rec) if (prec + rec) else 0.0
    return {"threshold": round(float(threshold), 4), "tp": tp, "fp": fp, "fn": fn,
            "tn": tn, "precision": round(prec, 6), "recall": round(rec, 6),
            "f1": round(f1, 6),
            "positives": int((y == 1).sum()), "predicted_positive": int(pred.sum())}


def sweep_threshold(y: np.ndarray, p: np.ndarray,
                    grid: Sequence[float] = THRESHOLD_GRID,
                    min_recall: float = MIN_RECALL) -> Dict[str, Any]:
    """
    Phase 9's sweep, with the declared selection rule.

    Among thresholds reaching `min_recall`, best F1. If none does, best recall. Reported
    either way so a reader can see which branch fired.
    """
    rows = [binary_metrics(y, p, t) for t in grid]
    eligible = [r for r in rows if r["recall"] >= float(min_recall)]
    if eligible:
        best = max(eligible, key=lambda r: (r["f1"], r["recall"]))
        rule = f"best F1 among thresholds with recall >= {min_recall}"
    else:
        best = max(rows, key=lambda r: (r["recall"], r["f1"]))
        rule = (f"no threshold reached recall {min_recall}; fell back to best recall")
    return {"grid": list(grid), "min_recall_constraint": float(min_recall),
            "rows": rows, "selected": best, "selection_rule": rule,
            "selected_on": "validation"}


def average_precision(y: np.ndarray, p: np.ndarray) -> float:
    """Threshold-free summary, so a model is not judged only at one operating point."""
    if not len(y) or y.sum() == 0:
        return 0.0
    order = np.argsort(-p)
    ys = y[order]
    tp = np.cumsum(ys)
    prec = tp / np.arange(1, len(ys) + 1)
    return float((prec * ys).sum() / ys.sum())


# ==================================================================== training
@torch.no_grad()
def predict(net, X: np.ndarray, device, batch: int = 512) -> np.ndarray:
    if not len(X):
        return np.zeros((0,), dtype=np.float32)
    out = []
    net.eval()
    for i in range(0, len(X), batch):
        xb = torch.from_numpy(X[i:i + batch]).to(device)
        out.append(torch.sigmoid(net(xb)).cpu().numpy())
    return np.concatenate(out).astype(np.float32)


def train_one(arch: str, arrays: Dict[str, np.ndarray], device, window_mode: str,
              epochs: int = 40, batch_size: int = 256, lr: float = 1e-3,
              hidden: int = 96, dropout: float = 0.3, pos_weight: Optional[float] = None,
              gamma: float = 0.0, weight_decay: float = 1e-4, patience: int = 8,
              ablation_arm: str = "E_full", verbose: bool = True) -> Dict[str, Any]:
    """
    Fit one architecture. Early stopping watches VALIDATION average precision.

    AP rather than F1-at-0.5 for early stopping: the operating threshold has not been chosen
    yet, so stopping on a fixed-threshold metric would select a model for a threshold that is
    about to change.
    """
    seed_everything(RANDOM_SEED)
    Xtr, ytr = arrays["X_train"], arrays["y_train"]
    Xva, yva = arrays["X_val"], arrays["y_val"]
    if not len(Xtr):
        raise TrainingError("the TRAIN partition is empty; there is nothing to fit")
    if not len(Xva):
        raise TrainingError("the VALIDATION partition is empty; selection would be blind")

    window, n_features = Xtr.shape[1], Xtr.shape[2]
    net = CM.build_model(arch, window, n_features, window_mode, hidden, dropout,
                         ablation_arm).to(device)
    net.norm.fit(torch.from_numpy(Xtr).to(device))
    if ablation_arm != "E_full":
        net.norm.set_mask(CF.arm_mask(ablation_arm))

    # Declared asymmetry: inverse positive rate, so the two classes contribute equally before
    # any extra recall preference is applied.
    if pos_weight is None:
        n_pos = float(max(1, int(ytr.sum())))
        pos_weight = float(len(ytr) - n_pos) / n_pos
    crit = CM.RecallWeightedBCE(pos_weight, gamma).to(device)
    opt = torch.optim.AdamW(net.parameters(), lr=lr, weight_decay=weight_decay)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=epochs)
    loader = DataLoader(
        TensorDataset(torch.from_numpy(Xtr), torch.from_numpy(ytr)),
        batch_size=batch_size, shuffle=True,
        generator=torch.Generator().manual_seed(RANDOM_SEED))

    best = {"ap": -1.0, "epoch": -1, "state": None}
    history: List[dict] = []
    stale = 0
    t0 = time.perf_counter()
    for ep in range(1, int(epochs) + 1):
        net.train()
        tot = 0.0
        seen = 0
        for xb, yb in loader:
            xb, yb = xb.to(device), yb.to(device)
            opt.zero_grad(set_to_none=True)
            loss = crit(net(xb), yb)
            loss.backward()
            nn.utils.clip_grad_norm_(net.parameters(), 5.0)
            opt.step()
            tot += float(loss.item()) * len(xb)
            seen += len(xb)
        sched.step()
        pv = predict(net, Xva, device)
        ap = average_precision(yva, pv)
        m50 = binary_metrics(yva, pv, 0.5)
        history.append({"epoch": ep, "train_loss": round(tot / max(1, seen), 6),
                        "val_ap": round(ap, 6), "val_recall@0.5": m50["recall"],
                        "val_precision@0.5": m50["precision"]})
        if ap > best["ap"]:
            best = {"ap": ap, "epoch": ep,
                    "state": {k: v.detach().cpu().clone()
                              for k, v in net.state_dict().items()}}
            stale = 0
        else:
            stale += 1
        if verbose and (ep % 5 == 0 or ep == 1):
            print(f"    {arch:4s} ep{ep:3d} loss={tot/max(1,seen):.4f} "
                  f"val_AP={ap:.4f} R@.5={m50['recall']:.4f} "
                  f"P@.5={m50['precision']:.4f}", file=sys.stderr, flush=True)
        if stale >= patience:
            if verbose:
                print(f"    {arch:4s} early stop at ep{ep}", file=sys.stderr)
            break

    if best["state"] is None:
        raise TrainingError(f"{arch} produced no usable epoch")
    net.load_state_dict(best["state"])
    pv = predict(net, Xva, device)
    sweep = sweep_threshold(yva, pv)
    return {
        "architecture": arch, "model": net, "best_epoch": best["epoch"],
        "val_average_precision": round(best["ap"], 6),
        "val_threshold_sweep": sweep,
        "val_selected": sweep["selected"],
        "history": history, "epochs_run": len(history),
        "train_seconds": round(time.perf_counter() - t0, 2),
        "parameters": net.parameter_count(),
        "description": net.describe(),
        "pos_weight": round(float(pos_weight), 4),
        "focal_gamma": gamma,
    }


def fit_rule_baseline(arrays: Dict[str, np.ndarray],
                      d0_grid: Sequence[float] = (0.03, 0.05, 0.08, 0.12, 0.18, 0.25)
                      ) -> Dict[str, Any]:
    """
    The rule baseline, with its one scale parameter fitted on VALIDATION.

    Fitted the same way and on the same partition as the learned models' threshold, so the
    comparison is between models rather than between tuning budgets.
    """
    Xva, yva = arrays["X_val"], arrays["y_val"]
    centre = Xva.shape[1] // 2 if Xva.shape[1] else 0
    best = None
    rows = []
    for d0 in d0_grid:
        rb = CM.ProximityRuleBaseline(d0)
        p = rb.score_windows(Xva, centre, CF.FEATURE_INDEX)
        sw = sweep_threshold(yva, p)
        ap = average_precision(yva, p)
        rows.append({"d0": d0, "val_average_precision": round(ap, 6),
                     "selected": sw["selected"]})
        key = (sw["selected"]["f1"], sw["selected"]["recall"])
        if best is None or key > best[0]:
            best = (key, d0, sw, ap)
    _key, d0, sweep, ap = best
    return {"architecture": CM.ARCH_RULE, "d0": d0,
            "val_average_precision": round(ap, 6),
            "val_threshold_sweep": sweep, "val_selected": sweep["selected"],
            "d0_grid": rows, "parameters": 1,
            "description": CM.ProximityRuleBaseline(d0).describe()}


def run(mode: str = CF.MODE_OFFLINE, half: int = CF.DEFAULT_HALF,
        archs: Sequence[str] = CM.LEARNED_ARCHITECTURES, epochs: int = 40,
        batch_size: int = 256, lr: float = 1e-3, hidden: int = 96,
        dropout: float = 0.3, gamma: float = 0.0, cache_dir: str = CD.CACHE_DIR,
        ckpt_dir: str = CKPT_DIR, device_name: Optional[str] = None,
        ablation_arm: str = "E_full", verbose: bool = True) -> Dict[str, Any]:
    cached = CD.load_cached(mode, half, CL.BFMD, cache_dir)
    arrays, manifest = cached["arrays"], cached["manifest"]
    leak = CD.verify_no_video_leakage(manifest)
    if not leak["clean"]:
        raise TrainingError(
            f"the cached dataset has video-level leakage: {leak['overlaps']}. Training on it "
            f"would make every validation number meaningless.")
    device = torch.device(device_name or
                          ("cuda" if torch.cuda.is_available() else "cpu"))
    if verbose:
        print(f"  device={device} "
              f"{torch.cuda.get_device_name(0) if device.type == 'cuda' else ''}",
              file=sys.stderr)

    results: Dict[str, Any] = {}
    trained: Dict[str, Any] = {}

    if verbose:
        print("  fitting rule baseline ...", file=sys.stderr)
    results[CM.ARCH_RULE] = fit_rule_baseline(arrays)

    for arch in archs:
        if verbose:
            print(f"  fitting {arch} ...", file=sys.stderr)
        out = train_one(arch, arrays, device, mode, epochs, batch_size, lr, hidden,
                        dropout, None, gamma, ablation_arm=ablation_arm, verbose=verbose)
        trained[arch] = out
        results[arch] = {k: v for k, v in out.items() if k != "model"}

    def key(a):
        s = results[a]["val_selected"]
        return (s["f1"], s["recall"], results[a]["val_average_precision"])

    ranked = sorted(results, key=key, reverse=True)
    selected = next((a for a in ranked if a in trained), ranked[0])

    os.makedirs(ckpt_dir, exist_ok=True)
    ckpt_path = None
    if selected in trained:
        net = trained[selected]["model"]
        ckpt_path = os.path.join(
            ckpt_dir, f"contact_{mode}_h{half}_{selected}_{ablation_arm}.pt")
        torch.save({
            "trainer_version": TRAINER_VERSION,
            "model_version": CM.MODEL_VERSION,
            "saved_at": _now(),
            "state_dict": net.state_dict(),
            "architecture": selected,
            "window_mode": mode,
            "window_frames": int(arrays["X_train"].shape[1]),
            "features_per_frame": int(arrays["X_train"].shape[2]),
            "half": half,
            "hidden": hidden,
            "dropout": dropout,
            "ablation_arm": ablation_arm,
            "feature_names": list(CF.FEATURE_NAMES),
            "feature_schema": manifest["window"],
            "random_seed": RANDOM_SEED,
            "threshold": trained[selected]["val_selected"]["threshold"],
            "threshold_selected_on": "validation",
            "threshold_selection_rule": trained[selected]["val_threshold_sweep"][
                "selection_rule"],
            "val_selected": trained[selected]["val_selected"],
            "test_read_during_training": False,
        }, ckpt_path)

    report = {
        "trainer_version": TRAINER_VERSION,
        "trained_at": _now(),
        "window": manifest["window"],
        "sampling_policy": manifest["sampling_policy"],
        "partitions": {p: {k: manifest["partitions"][p][k] for k in
                           ("samples", "positives", "negatives", "positive_rate",
                            "bands")}
                       for p in CD.PARTITIONS},
        "video_leakage": leak,
        "split_unit": "video",
        "models": results,
        "ranking": [{"architecture": a,
                     "val_f1": results[a]["val_selected"]["f1"],
                     "val_recall": results[a]["val_selected"]["recall"],
                     "val_precision": results[a]["val_selected"]["precision"],
                     "val_average_precision": results[a]["val_average_precision"],
                     "threshold": results[a]["val_selected"]["threshold"],
                     "parameters": results[a].get("parameters")} for a in ranked],
        "selected_architecture": selected,
        "selection_metric": f"best F1 among thresholds with recall >= {MIN_RECALL}",
        "checkpoint": (None if ckpt_path is None
                       else os.path.relpath(ckpt_path, ROOT).replace("\\", "/")),
        "level": "FRAME level. Not end-to-end contact recall: temporal NMS has not run and "
                 "several frames of one contact each count separately here.",
        "environment": {
            "python": sys.version.split()[0], "torch": torch.__version__,
            "platform": platform.platform(), "device": str(device),
            "gpu": torch.cuda.get_device_name(0) if device.type == "cuda" else None},
        "test_partition_read": False,
    }
    rpath = os.path.join(ckpt_dir,
                         f"contact_{mode}_h{half}_{ablation_arm}_training_report.json")
    with io.open(rpath, "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=1, ensure_ascii=False)
    report["report_file"] = os.path.relpath(rpath, ROOT).replace("\\", "/")
    return report


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--mode", default=CF.MODE_OFFLINE, choices=list(CF.WINDOW_MODES))
    ap.add_argument("--half", type=int, default=CF.DEFAULT_HALF)
    ap.add_argument("--arch", action="append", default=None,
                    choices=list(CM.LEARNED_ARCHITECTURES))
    ap.add_argument("--epochs", type=int, default=40)
    ap.add_argument("--batch-size", type=int, default=256)
    ap.add_argument("--lr", type=float, default=1e-3)
    ap.add_argument("--hidden", type=int, default=96)
    ap.add_argument("--dropout", type=float, default=0.3)
    ap.add_argument("--gamma", type=float, default=0.0)
    ap.add_argument("--ablation-arm", default="E_full",
                    choices=list(CF.ABLATION_ARMS))
    ap.add_argument("--cache-dir", default=CD.CACHE_DIR)
    ap.add_argument("--ckpt-dir", default=CKPT_DIR)
    ap.add_argument("--device", default=None)
    a = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")

    rep = run(a.mode, a.half, a.arch or list(CM.LEARNED_ARCHITECTURES), a.epochs,
              a.batch_size, a.lr, a.hidden, a.dropout, a.gamma, a.cache_dir,
              a.ckpt_dir, a.device, a.ablation_arm)
    print(json.dumps({
        "window_mode": rep["window"]["window_mode"],
        "window_frames": rep["window"]["window_length_frames"],
        "ablation_arm": a.ablation_arm,
        "partitions": {p: {"samples": rep["partitions"][p]["samples"],
                           "positives": rep["partitions"][p]["positives"]}
                       for p in CD.PARTITIONS},
        "ranking": rep["ranking"],
        "selected": rep["selected_architecture"],
        "checkpoint": rep["checkpoint"],
        "report": rep["report_file"],
    }, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
