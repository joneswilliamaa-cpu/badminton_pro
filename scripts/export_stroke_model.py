"""
Export a trained stroke classifier (PyTorch / TorchScript / ONNX-if-installed), verified against
the eager model on real windows plus masked-modality copies.

    # an EXPERIMENTAL checkpoint: explicit out dir outside models/stroke_classifier/production/
    python scripts/export_stroke_model.py --checkpoint outputs/stroke_training/<id>/model.pt \
        --out outputs/stroke_multimodal/export/<id>

    # a PRODUCTION checkpoint: immutable models/stroke_classifier/production/<version>/
    python scripts/export_stroke_model.py --checkpoint <production model.pt> \
        --version stroke_multimodal_v1

Verification windows come from the VALIDATION partition of the run's own split (nothing is fitted
on them; they only exercise the exported graph).
"""
from __future__ import annotations

import argparse
import json
import os
import sys

import numpy as np
import torch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.stroke_multimodal import export as EX, training as TR          # noqa: E402

CORPUS = os.path.join(ROOT, "outputs", "stroke_multimodal", "corpus_phase5e.npz")


def verification_batch(checkpoint: str, corpus_path: str, n: int):
    split = os.path.join(os.path.dirname(checkpoint), "split.json")
    corpus = TR.Corpus(corpus_path)
    vids = set(json.load(open(split, encoding="utf-8"))["videos"]["val"]) \
        if os.path.exists(split) else None
    idx = np.array([i for i, r in enumerate(corpus.rows) if vids is None or r["video"] in vids])
    idx = idx[np.linspace(0, len(idx) - 1, min(n, len(idx))).astype(int)]
    cpu = torch.device("cpu")
    corpus.to(cpu)
    return corpus.batch(idx, cpu)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--checkpoint", required=True)
    ap.add_argument("--out", help="export dir (required for a non-PRODUCTION checkpoint)")
    ap.add_argument("--version",
                    help="PRODUCTION only: models/stroke_classifier/production/<version>")
    ap.add_argument("--corpus", default=CORPUS)
    ap.add_argument("--n", type=int, default=64)
    a = ap.parse_args()
    b = verification_batch(a.checkpoint, a.corpus, a.n)
    try:
        rep = EX.export(a.checkpoint, b, out_dir=a.out, version=a.version)
    except EX.ExportRefused as e:
        print("REFUSED: %s" % e, file=sys.stderr)
        return 2
    print(json.dumps(rep, indent=1, default=str))
    return 0 if all(f["status"] in ("OK", "NOT_AVAILABLE", "EXPORTED_UNVERIFIED")
                    for f in rep["forms"].values()) else 1


if __name__ == "__main__":
    sys.exit(main())
