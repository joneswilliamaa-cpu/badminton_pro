"""
Train one stroke classifier.

    # EXPERIMENTAL (current dataset, EXPERIMENTAL grouped split, never a production artifact)
    python scripts/train_stroke_multimodal.py --config configs/stroke_multimodal/multimodal.yaml \
        --mode EXPERIMENTAL --corpus outputs/stroke_multimodal/corpus_phase5e.npz

    # OFFICIAL PRODUCTION (refuses with ProductionDatasetNotReady until every Phase 5H gate passes;
    # needs the frozen grouped production split, which does not exist yet)
    python scripts/train_stroke_multimodal.py --config configs/stroke_multimodal/<selected>.yaml \
        --mode PRODUCTION --corpus <phase5h production corpus> --split <frozen split json>

There is deliberately no flag that overrides a production gate.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.stroke_multimodal import config as C, training as TR          # noqa: E402
from src.stroke_multimodal.gates import ProductionDatasetNotReady       # noqa: E402

DEFAULT_CORPUS = os.path.join(ROOT, "outputs", "stroke_multimodal", "corpus_phase5e.npz")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", required=True)
    ap.add_argument("--mode", choices=[C.MODE_EXPERIMENTAL, C.MODE_PRODUCTION],
                    default=C.MODE_EXPERIMENTAL,
                    help="TEST mode exists for unit tests only and is not offered here")
    ap.add_argument("--corpus", default=DEFAULT_CORPUS)
    ap.add_argument("--split", help="frozen production split json (PRODUCTION only)")
    ap.add_argument("--arch", help="override cfg.arch (mlp|gru|tcn for baseline.yaml)")
    ap.add_argument("--seed", type=int)
    ap.add_argument("--epochs", type=int)
    ap.add_argument("--tag", default="")
    ap.add_argument("--device")
    ap.add_argument("--resume", action="store_true")
    a = ap.parse_args(argv)
    with open(a.config, encoding="utf-8") as fh:
        cfg = yaml.safe_load(fh)
    if a.arch:
        cfg["arch"] = a.arch
        cfg["name"] = a.arch
    if a.epochs:
        cfg["training"]["epochs"] = a.epochs
    if a.mode != C.MODE_PRODUCTION and a.split:
        ap.error("--split is the frozen PRODUCTION split; it is not used for EXPERIMENTAL runs")
    try:
        exp = TR.run(cfg, a.corpus, mode=a.mode, experiment_tag=a.tag, device=a.device,
                     seed=a.seed, split_path=a.split, resume=a.resume, verbose=True)
    except ProductionDatasetNotReady as e:
        print("REFUSED: %s" % e, file=sys.stderr)
        return 2
    r = exp["results"]
    print(json.dumps({"experiment_id": exp["experiment_id"], "label": exp["label"],
                      "out_dir": exp["out_dir"], "best_val_macro_f1": exp["best_val_macro_f1"],
                      "test_macro_f1": r["test"]["macro_f1_present_classes"],
                      "unseen_macro_f1": r["unseen_video_test"]["macro_f1_present_classes"]},
                     indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
