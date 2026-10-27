"""
Remove ONLY the temporary raw external-validation material, and only on explicit confirmation.

    .venv313/Scripts/python.exe scripts/cleanup_external_validation.py            # dry run
    .venv313/Scripts/python.exe scripts/cleanup_external_validation.py --confirm  # delete

Deletable (and nothing else): validation_external/raw/, frames/, features/, perception/.
Refuses unless every required report / metric / prediction / hash / manifest / lock artifact
exists. Never touches: the model checkpoint or manifest, training data, existing datasets
(external videos referenced in place, e.g. Fine-Badminton, BFMD doubles, outputs/uploads, are
NOT copies and are never deleted), reports, metrics, hashes, evaluation metadata, source code.
"""
from __future__ import annotations

import argparse
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.external_validation import common as K                           # noqa: E402

REQUIRED = ("reports/EXTERNAL_VALIDATION_PLAN.md", "reports/EXTERNAL_VALIDATION_PROVENANCE.csv",
            "reports/EXTERNAL_VALIDATION_PROVENANCE.md",
            "reports/EXTERNAL_VALIDATION_LEAKAGE_REPORT.md",
            "reports/EXTERNAL_VALIDATION_LOCK.json", "reports/EXTERNAL_VALIDATION_RESULTS.md",
            "reports/EXTERNAL_VALIDATION_ERROR_ANALYSIS.md",
            "reports/EXTERNAL_VALIDATION_FINAL_REPORT.md",
            "outputs/external_validation/predictions.jsonl",
            "outputs/external_validation/predictions.csv",
            "outputs/external_validation/probabilities.npz",
            "outputs/external_validation/metrics.json",
            "outputs/external_validation/confusion_matrix.csv",
            "outputs/external_validation/per_class_metrics.csv",
            "outputs/external_validation/leakage.json",
            "models/frozen_external_validation/model_manifest.json")


def allowed(path: str) -> bool:
    real = os.path.realpath(path)
    return any(real == os.path.realpath(t) for t in K.TEMPORARY)


def plan():
    missing = [p for p in REQUIRED if not os.path.exists(os.path.join(ROOT, p))]
    targets = [t for t in K.TEMPORARY if os.path.exists(t)]
    size = 0
    for t in targets:
        for d, _, fs in os.walk(t):
            size += sum(os.path.getsize(os.path.join(d, f)) for f in fs)
    return missing, targets, size


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--confirm", action="store_true")
    a = ap.parse_args(argv)
    missing, targets, size = plan()
    print("would remove (%.1f MB):" % (size / 2 ** 20))
    for t in targets:
        print("   ", K.rel(t))
    if missing:
        print("REFUSED - required artifacts missing (verify them first):")
        for m in missing:
            print("   ", m)
        return 2
    if not a.confirm:
        print("dry run. To delete exactly the paths above:\n    .venv313/Scripts/python.exe "
              "scripts/cleanup_external_validation.py --confirm")
        return 0
    for t in targets:
        if not allowed(t):
            raise SystemExit("REFUSED: %s is not a permitted temporary path" % t)
        shutil.rmtree(t)
        print("removed", K.rel(t))
    return 0


if __name__ == "__main__":
    sys.exit(main())
