"""
EXPERIMENTAL few-shot study (prototype classifier). Does not bypass any production gate and does
not show that few-shot learning fixes insufficient production coverage.

    .venv313/Scripts/python.exe scripts/run_fewshot_study.py

For each encoder seed:
    ALL_CLASS    encoder trained on every TRAIN class; prototypes rebuilt from N-shot TRAIN supports
    NOVEL_CLASS  encoder trained WITHOUT High Serve / Flick Serve; those two prototypes come only
                 from the N-shot TRAIN support
N in {1, 3, 5, 10, 20}, 5 support draws per N. Queries: validation, test, unseen (never support).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

import numpy as np
import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.stroke_multimodal import config as C                           # noqa: E402
from src.stroke_alternatives import dataset as DS, representations as R  # noqa: E402
from src.stroke_alternatives import fewshot as FS, metrics as M         # noqa: E402
from src.stroke_alternatives.prototype import PrototypeModel             # noqa: E402

OUT = os.path.join(ROOT, "outputs", "stroke_alternatives", "experimental")
CORPUS = os.path.join(ROOT, "outputs", "stroke_multimodal", "corpus_phase5e.npz")


def best_params():
    """The validation-best prototype candidate from the benchmark search (else candidate 0)."""
    log = os.path.join(OUT, "search.jsonl")
    rows = [json.loads(l) for l in open(log, encoding="utf-8")] if os.path.exists(log) else []
    rows = [r for r in rows if r["model_type"] == "prototype"]
    if rows:
        return max(rows, key=lambda r: r["val_macro_f1"])["params"], "benchmark search (val)"
    cfg = yaml.safe_load(open(os.path.join(ROOT, "configs", "stroke_alternatives",
                                           "prototype.yaml"), encoding="utf-8"))
    return cfg["candidates"][0], "prototype.yaml candidate 0 (search not run)"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", default="1234,2345,3456")
    ap.add_argument("--draws", type=int, default=5)
    a = ap.parse_args()
    cfg = yaml.safe_load(open(os.path.join(ROOT, "configs", "stroke_alternatives",
                                           "prototype.yaml"), encoding="utf-8"))
    shots = cfg["fewshot"]["shots"]
    data = DS.Data(CORPUS)
    X = R.build(data.corpus.arrays, R.RAW)
    idx, y = data.idx, data.y
    tr = idx["train"]
    queries = {s: (X[idx[p]], y[idx[p]]) for s, p in (("val", "val"), ("test", "test"),
                                                       ("unseen", "unseen_video_test"))}
    params, origin = best_params()
    out = {"experimental": True, "label": "EXPERIMENTAL few-shot study - not a production result",
           "params": params, "params_from": origin, "shots": shots, "draws": a.draws,
           "train_counts": {C.CLASS_NAMES[c]: int((y[tr] == c).sum()) for c in range(9)},
           "held_out_counts": {s: {C.CLASS_NAMES[c]: int((q[1] == c).sum()) for c in range(9)}
                               for s, q in queries.items()},
           "novel_classes": [C.CLASS_NAMES[c] for c in FS.NOVEL],
           "split_hash": data.split_hash, "dataset_fingerprint": data.dataset_fingerprint,
           "runs": {}}
    for variant, excl in (("ALL_CLASS", ()), ("NOVEL_CLASS", FS.NOVEL)):
        for seed in [int(s) for s in a.seeds.split(",")]:
            t0 = time.perf_counter()
            m = PrototypeModel(R.RAW, params, seed)
            m.exclude_classes = excl
            m.fit(X[tr], y[tr], *queries["val"])
            full = {s: M.summary(M.classification_report(q[1], M.softmax(m.scores(q[0]))))
                    for s, q in queries.items()}
            st = FS.study(m, X[tr], y[tr], queries, shots, a.draws, seed)
            out["runs"]["%s|%d" % (variant, seed)] = {
                "variant": variant, "seed": seed, "fit_info": m.fit_info,
                "seconds": round(time.perf_counter() - t0, 1),
                "full_train_prototypes": full, "fewshot": st}
            print("%s seed %d: full-train unseen mF1 %.3f | 1-shot %.3f | 20-shot %.3f" % (
                variant, seed, full["unseen"]["macro_f1_present_classes"],
                st["1"]["aggregate"]["unseen"]["macro_f1_mean"],
                st["20"]["aggregate"]["unseen"]["macro_f1_mean"]), flush=True)
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "fewshot.json"), "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=1, default=str)
    print("wrote", os.path.join(OUT, "fewshot.json"))


if __name__ == "__main__":
    main()
