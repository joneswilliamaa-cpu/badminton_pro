"""
Baselines (A-E) and the modality ablation (arms A-H) under ONE protocol: the same EXPERIMENTAL
grouped split, the same TRAIN-fitted robust normalisation, the same class mapping, metrics and seed
policy (every configuration is trained with the same SEEDS). Selection uses VALIDATION only.

    python scripts/evaluate_stroke_multimodal.py run      # trains everything (GPU, ~30-60 min)
    python scripts/evaluate_stroke_multimodal.py report   # aggregates + writes the reports
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import sys
import time

import numpy as np
import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.stroke_multimodal import config as C, training as TR          # noqa: E402

CORPUS = os.path.join(ROOT, "outputs", "stroke_multimodal", "corpus_phase5e.npz")
OUT = os.path.join(ROOT, "outputs", "stroke_multimodal", "evaluation")
RUNS = os.path.join(OUT, "runs.jsonl")
CFG_DIR = os.path.join(ROOT, "configs", "stroke_multimodal")
SEEDS = (1234, 2345, 3456)

ARMS = {
    "A": ("engineered only", ["engineered"], False),
    "B": ("pose only", ["pose"], False),
    "C": ("shuttle/racket only", ["trajectory"], False),
    "D": ("pose + engineered", ["pose", "engineered"], False),
    "E": ("shuttle/racket + engineered", ["trajectory", "engineered"], False),
    "F": ("pose + shuttle/racket", ["pose", "trajectory"], False),
    "G": ("full multimodal", ["engineered", "pose", "trajectory", "context"], False),
    "H": ("full multimodal + hierarchical auxiliary head",
          ["engineered", "pose", "trajectory", "context"], True),
}
BASELINES = {"A": ("MLP", "baseline.yaml", "mlp"), "B": ("GRU", "baseline.yaml", "gru"),
             "C": ("TCN", "baseline.yaml", "tcn"),
             "D": ("Temporal Transformer", "transformer.yaml", "transformer"),
             "E": ("Multimodal ST-GCN + Temporal Fusion Transformer", None, "arm:G")}


def load(name):
    with open(os.path.join(CFG_DIR, name), encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def configs():
    """(group, key, label, cfg) for every configuration that is trained."""
    base = load("multimodal.yaml")
    out = []
    for k, (label, mods, aux) in ARMS.items():
        cfg = copy.deepcopy(base)
        cfg["name"] = "arm%s" % k
        cfg["modalities"] = mods
        cfg["hierarchical_aux"] = aux
        # dropping the ONLY modality would just train on empty input: no dropout for 1-modality arms
        cfg["modality_dropout"] = {m: p for m, p in base["modality_dropout"].items()
                                   if m in mods} if len(mods) > 1 else {}
        out.append(("ablation", k, label, cfg))
    for k, (label, f, arch) in BASELINES.items():
        if f is None:
            continue
        cfg = load(f)
        cfg["arch"] = arch
        cfg["name"] = "baseline%s_%s" % (k, arch)
        out.append(("baseline", k, label, cfg))
    return out


def run(args):
    os.makedirs(OUT, exist_ok=True)
    done = set()
    if os.path.exists(RUNS):
        for line in open(RUNS, encoding="utf-8"):
            r = json.loads(line)
            done.add((r["group"], r["key"], r["seed"]))
    corpus = TR.Corpus(CORPUS)
    for group, key, label, cfg in configs():
        for seed in SEEDS:
            if (group, key, seed) in done:
                continue
            t = time.time()
            exp = TR.run(cfg, corpus, mode=C.MODE_EXPERIMENTAL, seed=seed,
                         out_root=os.path.join(ROOT, "outputs", "stroke_training"))
            rec = {"group": group, "key": key, "label": label, "seed": seed,
                   "experiment_id": exp["experiment_id"], "out_dir": os.path.relpath(
                       exp["out_dir"], ROOT), "wall_seconds": round(time.time() - t, 1),
                   "parameters": exp["parameters"], "epochs_run": exp["epochs_run"],
                   "val": TR.summary(exp["results"]["val"]),
                   "val_bfmd_only": exp["results"]["val"]["bfmd_only"],
                   "test": TR.summary(exp["results"]["test"]),
                   "test_bfmd_only": exp["results"]["test"]["bfmd_only"],
                   "unseen": TR.summary(exp["results"]["unseen_video_test"]),
                   "unseen_bfmd_only": exp["results"]["unseen_video_test"]["bfmd_only"],
                   "peak_vram_mb": exp["environment"]["peak_vram_mb"],
                   "temperature": {k: exp["temperature"][k] for k in
                                   ("adopted", "fitted_temperature", "temperature")}}
            with open(RUNS, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(rec) + "\n")
            print("%-9s %s seed %d  val mF1 %.3f  test %.3f  unseen %.3f  (%ds)" % (
                group, key, seed, rec["val"]["macro_f1_present_classes"],
                rec["test"]["macro_f1_present_classes"],
                rec["unseen"]["macro_f1_present_classes"], rec["wall_seconds"]), flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("stage", choices=["run", "report"])
    a = ap.parse_args()
    if a.stage == "run":
        run(a)
    else:
        from scripts import stroke_multimodal_report as R
        R.main()


if __name__ == "__main__":
    main()
