"""
Training / evaluation framework. One function, three modes:

    EXPERIMENTAL  the current (incomplete) dataset, an explicitly named EXPERIMENTAL grouped split;
                  artifacts go to outputs/stroke_training/<experiment_id>/ labelled EXPERIMENTAL.
    PRODUCTION    calls gates.assert_production_ready() FIRST, then needs a frozen production
                  split file. There is no argument that skips either.
    TEST          unit tests only: needs a scratch out_root outside models/ and
                  outputs/stroke_training/, so it can never produce an artifact.

Discipline (as src/stroke/train.py): normalisers and class weights from TRAIN only; model
selection on VALIDATION macro-F1; temperature fitted AND adopted on VALIDATION only; TEST and
UNSEEN are read once, after selection. No sample is synthesised, duplicated or resampled.
"""
from __future__ import annotations

import collections
import copy
import datetime
import hashlib
import json
import os
import platform
import subprocess
import sys
import time
from typing import Dict, Optional, Union

import numpy as np
import torch

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.stroke_multimodal import config as C, metrics as MT, model as MM  # noqa: E402
from src.stroke_multimodal import fingerprint as FP, gates as GT        # noqa: E402
from src.stroke_multimodal import calibration as CAL, losses as LS      # noqa: E402

ARRAYS = ("engineered_features", "engineered_mask", "pose", "pose_mask", "shuttle",
          "shuttle_mask", "racket", "racket_mask", "context", "context_mask")
TRAIN_ROOT = os.path.join(ROOT, "outputs", "stroke_training")
MODELS_ROOT = os.path.join(ROOT, "models")
PARTS = ("train", "val", "test", "unseen_video_test")
RESIDENT_BUDGET_MB = 1024


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def git_state():
    try:
        head = subprocess.run(["git", "-C", ROOT, "rev-parse", "HEAD"], capture_output=True,
                              text=True).stdout.strip() or None
        dirty = bool(subprocess.run(["git", "-C", ROOT, "status", "--porcelain", "--",
                                     "src/stroke_multimodal", "configs/stroke_multimodal"],
                                    capture_output=True, text=True).stdout.strip())
        return {"commit": head, "classifier_code_uncommitted": dirty}
    except OSError:
        return {"commit": None, "classifier_code_uncommitted": None}


# ==================================================================== data
class Corpus:
    """
    A multimodal corpus loaded ONCE. When it fits RESIDENT_BUDGET_MB it is moved to the device
    once and batches are index views; otherwise batches are gathered into pinned host buffers and
    copied non-blocking. Nothing is re-read from disk per batch or per run.
    """

    def __init__(self, path: str):
        z = np.load(path)
        self.path = path
        self.sha256 = C.sha256_file(path)
        self.keys = [str(k) for k in z["keys"]]
        self.y = z["class_id"].astype(np.int64)
        self.arrays = {a: z[a] for a in ARRAYS}
        with open(path + ".meta.json", encoding="utf-8") as fh:
            self.meta = json.load(fh)
        check_corpus_contract(self.meta, path)
        self.rows = [self.meta["rows"][k] for k in self.keys]
        self.evidence = [self.meta["evidence"][k] for k in self.keys]
        self.available = np.array([[True,
                                    e["pose"] == "MEASURED",
                                    e["shuttle"] == "MEASURED" or e["racket"] == "MEASURED",
                                    e["context"] == "MEASURED"] for e in self.evidence], bool)
        self._dev, self._t, self._pin = None, None, None

    @property
    def nbytes(self) -> int:
        return sum(a.nbytes for a in self.arrays.values())

    @property
    def device_resident(self) -> bool:
        return self._dev is not None and self._pin is None

    def to(self, dev) -> "Corpus":
        if self._dev == dev:
            return self
        t = {a: torch.as_tensor(self.arrays[a]) for a in ARRAYS}
        for a in ARRAYS:
            t[a] = t[a].bool() if a.endswith("mask") else t[a].float()
        t["modality_available"] = torch.as_tensor(self.available)
        if dev.type == "cpu" or self.nbytes / 2 ** 20 <= RESIDENT_BUDGET_MB:
            self._t, self._pin = {k: v.to(dev) for k, v in t.items()}, None
        else:
            self._t, self._pin = t, {}
        self._dev = dev
        return self

    def batch(self, idx, dev) -> Dict[str, torch.Tensor]:
        self.to(dev)
        if self._pin is None:
            ii = torch.as_tensor(np.asarray(idx), device=dev)
            return {k: v.index_select(0, ii) for k, v in self._t.items()}
        ii = torch.as_tensor(np.asarray(idx))
        out = {}
        for k, v in self._t.items():
            buf = self._pin.get(k)
            if buf is None or buf.shape[0] < len(ii):
                buf = self._pin[k] = torch.empty((max(len(ii), 256),) + tuple(v.shape[1:]),
                                                 dtype=v.dtype).pin_memory()
            torch.index_select(v, 0, ii, out=buf[:len(ii)])
            out[k] = buf[:len(ii)].to(dev, non_blocking=True)
        return out


def check_corpus_contract(meta: Dict, path: str):
    """FAIL CLOSED: a corpus built by another adapter / feature schema / column layout is refused."""
    from src.stroke_multimodal import input_adapter as IA
    want = {"adapter_version": IA.ADAPTER_VERSION,
            "feature_schema": C.feature_schema()["sha256"],
            "shuttle_cols": IA.SHUTTLE_COLS + IA.SHUTTLE_EXTRA,
            "racket_cols": IA.RACKET_COLS, "context_cols": IA.CONTEXT_COLS}
    bad = [k for k, v in want.items() if meta.get(k) != v]
    if bad:
        raise C.ContractError("corpus %s was built under a different contract (%s); rebuild it "
                              "with input_adapter.build_corpus" % (path, ", ".join(bad)))


def _leakage(corpus, part):
    vparts, mparts, players = (collections.defaultdict(set) for _ in range(3))
    for r, p in zip(corpus.rows, part):
        vparts[r["video"]].add(p)
        mparts[r["match"]].add(p)
        players[p].update(r.get("players") or [])
    return {"video_leakage": sorted(v for v, s in vparts.items() if len(s) > 1),
            "match_leakage": sorted(m for m, s in mparts.items() if len(s) > 1),
            "player_overlap": {"%s|%s" % (a, b): sorted(players[a] & players[b])
                               for i, a in enumerate(PARTS) for b in PARTS[i + 1:]}}


def _split_doc(corpus, part, name, is_production):
    by_video = {}
    for r, p in zip(corpus.rows, part):
        by_video.setdefault(r["video"], p)
    P = np.array(part)
    return {"name": name, "is_production_split": is_production, "partition": list(part),
            "videos": {p: sorted(v for v, q in by_video.items() if q == p) for p in PARTS},
            **_leakage(corpus, part),
            "class_counts": {p: {C.CLASS_NAMES[c]: int(((P == p) & (corpus.y == c)).sum())
                                 for c in range(C.N_CLASSES)} for p in PARTS}}


def experimental_split(corpus: Corpus) -> Dict:
    """
    EXPERIMENTAL grouped split - NOT a production split. The video is the unit: BFMD videos keep
    their existing partition (badminton_dataset/unified/splits, including unseen_video_test);
    every other video is hashed into train/val/test (70/15/15). Nothing is moved into unseen.
    """
    by_video, part = {}, []
    for r in corpus.rows:
        v = r["video"]
        if v not in by_video:
            if r.get("partition") in PARTS:
                by_video[v] = r["partition"]
            else:
                h = int(hashlib.sha1(v.encode()).hexdigest(), 16) % 100
                by_video[v] = "train" if h < 70 else "val" if h < 85 else "test"
        part.append(by_video[v])
    return _split_doc(corpus, part, "EXPERIMENTAL", False)


def frozen_split(corpus: Corpus, path: str) -> Dict:
    """The official split: a frozen file that assigns EVERY corpus video to exactly one part."""
    with open(path, encoding="utf-8") as fh:
        doc = json.load(fh)
    if doc.get("is_production_split") is not True:
        raise RuntimeError("%s is not marked as a frozen production split" % path)
    owner = {}
    for p, vids in (doc.get("videos") or {}).items():
        if p not in PARTS:
            raise RuntimeError("unknown partition %r in %s" % (p, path))
        for v in vids:
            if v in owner:
                raise RuntimeError("video %s is in both %s and %s" % (v, owner[v], p))
            owner[v] = p
    missing = sorted({r["video"] for r in corpus.rows} - set(owner))
    if missing:
        raise RuntimeError("%d corpus videos are not in the frozen split" % len(missing))
    return _split_doc(corpus, [owner[r["video"]] for r in corpus.rows],
                      doc.get("name", "PRODUCTION"), True)


# ==================================================================== run
def _out_root(mode, out_root):
    if mode == C.MODE_TEST:
        if not out_root:
            raise ValueError("TEST mode needs an explicit scratch out_root")
        real = os.path.realpath(out_root)
        for forbidden in (MODELS_ROOT, TRAIN_ROOT):
            fr = os.path.realpath(forbidden)
            if real == fr or real.startswith(fr + os.sep):
                raise ValueError("TEST mode may not write under %s" % forbidden)
        return out_root
    return out_root or TRAIN_ROOT


def experiment_id(cfg, corpus_sha, mode, seed, split_name, tag=""):
    h = hashlib.sha1(json.dumps([cfg, corpus_sha, mode, seed, split_name], sort_keys=True,
                                default=str).encode()).hexdigest()[:10]
    return "%s_%s%s_s%d_%s" % (mode.lower(), cfg.get("name", cfg["arch"]),
                               ("_" + tag) if tag else "", seed, h)


def run(cfg: Dict, corpus: Union[str, Corpus], mode: str = C.MODE_EXPERIMENTAL,
        out_root: Optional[str] = None, experiment_tag: str = "", device: Optional[str] = None,
        seed: Optional[int] = None, split_path: Optional[str] = None,
        resume: bool = False, verbose: bool = False,
        stop_after: Optional[int] = None) -> Dict:
    """
    Train one model. `resume=True` continues from <out>/last.pt; `stop_after=N` ends this call
    after N epochs (a time-boxed chunk) and leaves last.pt for a later resume.
    """
    if mode not in C.MODES:
        raise ValueError("mode must be one of %s" % (C.MODES,))
    # ---- gates FIRST: nothing is loaded or trained for PRODUCTION until they pass
    gate = GT.assert_production_ready() if mode == C.MODE_PRODUCTION else GT.status()
    if mode == C.MODE_PRODUCTION and not split_path:
        raise RuntimeError("PRODUCTION training needs the frozen production split file")
    root = _out_root(mode, out_root)
    cfg = copy.deepcopy(cfg)
    tr = cfg["training"]
    if seed is not None:
        tr["seed"] = int(seed)
    seed = int(tr["seed"])
    if isinstance(corpus, str):
        corpus = Corpus(corpus)
    split = frozen_split(corpus, split_path) if split_path else experimental_split(corpus)
    if split["video_leakage"] or split["match_leakage"]:
        raise RuntimeError("leakage in the split: %d videos / %d matches" % (
            len(split["video_leakage"]), len(split["match_leakage"])))
    if mode != C.MODE_PRODUCTION and split["is_production_split"]:
        raise RuntimeError("a frozen production split may only be used in PRODUCTION mode")
    eid = experiment_id(cfg, corpus.sha256, mode, seed, split["name"], experiment_tag)
    out = os.path.join(root, eid)
    os.makedirs(out, exist_ok=True)

    torch.manual_seed(seed)
    np.random.seed(seed)
    torch.backends.cudnn.benchmark = False
    torch.backends.cudnn.deterministic = True
    dev = torch.device(device or ("cuda" if torch.cuda.is_available() else "cpu"))
    corpus.to(dev)
    P = np.array(split["partition"])
    idx = {p: np.where(P == p)[0] for p in PARTS}
    counts = np.bincount(corpus.y[idx["train"]], minlength=C.N_CLASSES)
    w = LS.class_weights(counts, tr["class_weighting"])
    sk = C.skeleton()
    net = MM.build(cfg, sk["edges"]).to(dev)
    norms = fit_normalisers(net, corpus, idx["train"], dev)          # TRAIN ONLY
    loss_fn = LS.StrokeLoss(w, tr["focal_gamma"], tr["label_smoothing"],
                            cfg.get("aux_weight", 0.0) if cfg.get("hierarchical_aux") else 0.0
                            ).to(dev)
    opt = torch.optim.AdamW(net.parameters(), lr=tr["lr"], weight_decay=tr["weight_decay"])
    use_amp = bool(tr.get("amp")) and dev.type == "cuda"
    scaler = torch.amp.GradScaler("cuda", enabled=use_amp)
    accum = int(tr.get("grad_accumulation", 1))
    rng = np.random.default_rng(seed)
    state = {"epoch": 0, "best": -1.0, "best_state": None, "hist": [], "bad": 0,
             "train_seconds": 0.0, "stopped": False}
    ckpt = os.path.join(out, "last.pt")
    if resume and os.path.exists(ckpt):
        c = torch.load(ckpt, map_location=dev, weights_only=True)
        if c["experiment_id"] != eid:
            raise RuntimeError("resume checkpoint belongs to %s, not %s" % (
                c["experiment_id"], eid))
        net.load_state_dict(c["model"])
        opt.load_state_dict(c["optimizer"])
        scaler.load_state_dict(c["scaler"])
        rng.bit_generator.state = c["rng"]
        torch.set_rng_state(c["torch_rng"])
        if dev.type == "cuda" and c.get("cuda_rng") is not None:
            torch.cuda.set_rng_state(c["cuda_rng"], dev)
        state = c["state"]
    if dev.type == "cuda":
        torch.cuda.reset_peak_memory_stats(dev)
    done_here = 0
    while state["epoch"] < tr["epochs"] and not state["stopped"]:
        if stop_after is not None and done_here >= stop_after:
            return {"experiment_id": eid, "interrupted": True, "epoch": state["epoch"],
                    "out_dir": out, "checkpoint": ckpt}
        done_here += 1
        t0 = time.perf_counter()
        net.train()
        order = rng.permutation(idx["train"])
        tot, nb = 0.0, 0
        opt.zero_grad(set_to_none=True)
        for s in range(0, len(order), tr["batch_size"]):
            bi = order[s:s + tr["batch_size"]]
            b = corpus.batch(bi, dev)
            yb = torch.as_tensor(corpus.y[bi], device=dev)
            with torch.autocast(dev.type, enabled=use_amp):
                outd = net(b)
            loss = loss_fn(outd, yb)
            scaler.scale(loss / accum).backward()
            nb += 1
            if nb % accum == 0 or s + tr["batch_size"] >= len(order):
                scaler.unscale_(opt)
                torch.nn.utils.clip_grad_norm_(net.parameters(), tr["grad_clip"])
                scaler.step(opt)
                scaler.update()
                opt.zero_grad(set_to_none=True)
            tot += float(loss.detach())
        if not np.isfinite(tot):
            raise FloatingPointError("non-finite training loss at epoch %d" % state["epoch"])
        vl = predict(net, corpus, idx["val"], dev)
        yv = corpus.y[idx["val"]]
        score = MT.classification_report(yv, MT.softmax(vl))["macro_f1_present_classes"] or 0.0
        state["hist"].append({"epoch": state["epoch"], "train_loss": tot / max(1, nb),
                              "val_nll": CAL.nll(vl, yv) if len(yv) else None,
                              "val_macro_f1": score})
        if score > state["best"]:
            state["best"], state["bad"] = score, 0
            state["best_state"] = {k: v.detach().cpu().clone()
                                   for k, v in net.state_dict().items()}
        else:
            state["bad"] += 1
            state["stopped"] = state["bad"] >= tr["patience"]
        state["epoch"] += 1
        state["train_seconds"] += time.perf_counter() - t0
        torch.save({"experiment_id": eid, "model": net.state_dict(),
                    "optimizer": opt.state_dict(), "scaler": scaler.state_dict(),
                    "rng": rng.bit_generator.state, "torch_rng": torch.get_rng_state(),
                    "cuda_rng": torch.cuda.get_rng_state(dev) if dev.type == "cuda" else None,
                    "state": state}, ckpt)
        if verbose:
            print("  epoch %3d  loss %.4f  val macro-F1 %.4f" % (
                state["epoch"] - 1, state["hist"][-1]["train_loss"], score), flush=True)
    net.load_state_dict(state["best_state"])
    peak = torch.cuda.max_memory_allocated(dev) / 2 ** 20 if dev.type == "cuda" else None

    # ---- VAL: temperature fit + adoption decision; TEST / UNSEEN read once
    vl = predict(net, corpus, idx["val"], dev)
    temp = CAL.decide_temperature(vl, corpus.y[idx["val"]],
                                  [corpus.rows[i]["video"] for i in idx["val"]])
    T = temp["temperature"]
    res, preds = {}, {}
    for p in ("val", "test", "unseen_video_test"):
        lg = vl if p == "val" else predict(net, corpus, idx[p], dev)
        y = corpus.y[idx[p]]
        r = MT.classification_report(y, MT.softmax(lg))
        r["calibration_after_temperature"] = MT.calibration(y, MT.softmax(lg, T))
        r["videos"] = len({corpus.rows[i]["video"] for i in idx[p]})
        bf = np.array([corpus.rows[i]["dataset"] == "BFMD" for i in idx[p]], bool)
        r["bfmd_only"] = summary(MT.classification_report(y[bf], MT.softmax(lg[bf]))) \
            if bf.any() else {"n": 0}
        res[p] = r
        preds[p] = lg
    res["test_conditions"] = conditions(net, corpus, idx, dev, T)
    env = {"python": platform.python_version(), "torch": torch.__version__,
           "cuda": torch.version.cuda, "cudnn": torch.backends.cudnn.version(),
           "gpu": torch.cuda.get_device_name(dev) if dev.type == "cuda" else None,
           "peak_vram_mb": peak, "amp": use_amp, "corpus_device_resident": corpus.device_resident}
    fpr = FP.compute()
    exp = {
        "experiment_id": eid, "mode": mode,
        "label": "PRODUCTION" if mode == C.MODE_PRODUCTION else
        "EXPERIMENTAL - NOT A PRODUCTION MODEL",
        "created_at": now(), "git": git_state(),
        "dataset_fingerprint": corpus.sha256,
        "dataset": {"corpus": C.relpath(corpus.path), "sha256": corpus.sha256,
                    "source_features": corpus.meta["source_features"],
                    "source_features_sha256": corpus.meta["source_features_sha256"],
                    "adapter_version": corpus.meta["adapter_version"]},
        "feature_schema_version": C.feature_schema()["version"],
        "model_config": {k: v for k, v in cfg.items() if k != "training"},
        "optimizer": tr["optimizer"], "learning_rate": tr["lr"],
        "batch_size": tr["batch_size"], "epochs": tr["epochs"], "seed": seed,
        "training": tr,
        "normalizer_fingerprint": hashlib.sha256(json.dumps(
            {k: v["sha256"] for k, v in norms.items()}, sort_keys=True).encode()).hexdigest(),
        "normalisers": norms,
        "class_counts": split["class_counts"],
        "class_counts_train": {C.CLASS_NAMES[i]: int(c) for i, c in enumerate(counts)},
        "class_weights": {C.CLASS_NAMES[i]: float(x) for i, x in enumerate(w)},
        "training_time_seconds": round(state["train_seconds"], 1),
        "epochs_run": state["epoch"], "best_val_macro_f1": state["best"],
        "gpu": env["gpu"], "pytorch_version": torch.__version__,
        "cuda_version": torch.version.cuda, "environment": env,
        "pipeline_fingerprint": fpr, "production_gate": gate,
        "split": {k: v for k, v in split.items() if k != "partition"},
        "parameters": MM.parameter_count(net), "temperature": temp,
        "history": state["hist"], "results": res}
    torch.save({"state_dict": net.state_dict(), "config": cfg, "mode": mode,
                "label": exp["label"], "class_mapping": C.class_mapping(),
                "class_mapping_sha256": C.class_mapping_sha256(),
                "temperature": T, "pipeline_fingerprint": fpr,
                "feature_schema": C.feature_schema(), "skeleton": sk,
                "normalisers": norms, "dataset_fingerprint": corpus.sha256,
                "experiment_id": eid}, os.path.join(out, "model.pt"))
    with open(os.path.join(out, "experiment.json"), "w", encoding="utf-8") as fh:
        json.dump(exp, fh, ensure_ascii=False, indent=1, default=str)
    with open(os.path.join(out, "split.json"), "w", encoding="utf-8") as fh:
        json.dump({"name": split["name"], "is_production_split": split["is_production_split"],
                   "videos": split["videos"]}, fh, indent=1)
    np.savez_compressed(os.path.join(out, "predictions.npz"),
                        **{"%s_logits" % p: v for p, v in preds.items()},
                        **{"%s_index" % p: idx[p] for p in preds})
    os.remove(ckpt)
    exp["out_dir"] = out
    return exp


def summary(r: Dict) -> Dict:
    return {k: r.get(k) for k in ("n", "accuracy", "macro_f1_present_classes", "macro_f1_all_9",
                                  "balanced_accuracy", "weighted_f1", "classes_absent")}


def fit_normalisers(net, corpus, train_idx, dev) -> Dict:
    """Fit every input normaliser on the TRAIN partition only and return what was fitted."""
    A = corpus.arrays
    out = {}
    for name, (norm, xk, mk) in net.normalisers().items():
        X = torch.as_tensor(np.concatenate([A[k][train_idx] for k in xk], -1)).float()
        M = torch.as_tensor(np.concatenate([A[k][train_idx] for k in mk], -1)).bool()
        norm.fit(X, M)
        z = norm(X.to(dev))[M.to(dev)]
        c = norm.centre.detach().cpu().numpy().astype(np.float32)
        s = norm.scale.detach().cpu().numpy().astype(np.float32)
        out[name] = {"kind": "RobustNormaliser (median, IQR/1.349, asinh; measured entries)",
                     "fitted_on": "TRAIN partition only", "n_train_windows": int(len(train_idx)),
                     "centre": c.tolist(), "scale": s.tolist(),
                     "sha256": hashlib.sha256(np.concatenate([c, s]).tobytes()).hexdigest(),
                     "max_abs_normalised_train": float(z.abs().max()) if z.numel() else None}
    return out


@torch.no_grad()
def predict(net, corpus, idx, dev, bs: int = 256) -> np.ndarray:
    net.eval()
    out = []
    for s in range(0, len(idx), bs):
        out.append(net(corpus.batch(idx[s:s + bs], dev))["logits"].float().cpu().numpy())
    return np.concatenate(out) if out else np.zeros((0, C.N_CLASSES), np.float32)


def conditions(net, corpus, idx, dev, T):
    """
    Performance by condition on TEST + UNSEEN. Thresholds come from TRAIN quantiles. Conditions
    with no measurable proxy in the data are reported as NOT_MEASURABLE, never estimated.
    """
    ev_idx = np.concatenate([idx["test"], idx["unseen_video_test"]])
    if not len(ev_idx):
        return {}
    A = corpus.arrays
    sh = A["shuttle_mask"][:, :, 0].mean(1)
    vis = (A["pose"][:, :, :, 2] * A["pose_mask"]).sum((1, 2)) / np.maximum(
        1, A["pose_mask"].sum((1, 2)))
    occl = 1 - A["pose_mask"].mean((1, 2))
    rk = A["racket_mask"][:, :, 0].mean(1)
    tri = idx["train"]
    q_sh, q_vis, q_occ = (float(np.quantile(sh[tri], 0.25)), float(np.quantile(vis[tri], 0.25)),
                          float(np.quantile(occl[tri], 0.75)))
    pr = MT.softmax(predict(net, corpus, ev_idx, dev), T)
    y = corpus.y[ev_idx]
    pos = np.arange(len(ev_idx))

    def rep(sel):
        sel = np.asarray(sel, bool)
        return summary(MT.classification_report(y[sel], pr[sel])) if sel.any() else {"n": 0}
    out = {"population": "test + unseen_video_test",
           "thresholds_from_train": {"shuttle_measured_frac_q25": q_sh,
                                     "pose_visibility_q25": q_vis,
                                     "pose_masked_frac_q75": q_occ},
           "normal": rep((sh[ev_idx] >= q_sh) & (vis[ev_idx] >= q_vis) & (rk[ev_idx] > 0)),
           "difficult_shuttle_visibility": rep(sh[ev_idx] < q_sh),
           "difficult_pose_visibility": rep(vis[ev_idx] < q_vis),
           "racket_missing": rep(rk[ev_idx] == 0),
           "partial_occlusion": rep(occl[ev_idx] > q_occ),
           "camera_movement": "NOT_MEASURABLE: the windows carry no camera-motion signal "
                              "(windows spanning a camera cut are already removed by QC)",
           "unseen_videos": rep(np.isin(ev_idx, idx["unseen_video_test"]))}
    groups = {"camera_position_proxy_by_source": "dataset", "by_match": "match",
              "by_player": "hitter"}
    for key, fld in groups.items():
        g = collections.defaultdict(list)
        for k, i in enumerate(ev_idx):
            g[corpus.rows[i].get(fld)].append(k)
        out[key] = {str(m): rep(np.isin(pos, v)) for m, v in g.items() if m}
    out["camera_position_note"] = ("no camera-position label exists; grouping by source "
                                   "dataset is a proxy that conflates camera with source")
    return out
