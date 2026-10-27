"""
SANDBOX launcher of the blind annotation app - live reliability verification only (identity V6
brief section 31). Never used for real annotation.

    python scripts/run_annotation_app_supervised.py --port 8534 --sandbox <dir>

Everything the app writes goes under <dir>:
    annotations/ground_truth.jsonl   a COPY of the real store, taken once - so "the labels are
                                     unchanged after a crash" can be checked without touching it
    annotations/_safety/             journal, session checkpoints, decoder log
    reviewer_registry.json           one TEST reviewer (SANDBOX_TEST_REVIEWER) - never a real
                                     identity; the real registry is not used here at all
The real store, registry and the annotation contract files (annotation.py, common.py) are only
read. The paths are redirected BEFORE the app imports annotation / annotation_safety (their
defaults bind at import); the launcher refuses to run if any of them still points outside <dir>.
"""
from __future__ import annotations

import json
import os
import runpy
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
APP = os.path.join(ROOT, "streamlit_app", "external_validation_annotation_app.py")
TEST_REVIEWER = "SANDBOX_TEST_REVIEWER"

SB = os.environ.get("ANNOTATION_SANDBOX_DIR")
if not SB:
    raise SystemExit("ANNOTATION_SANDBOX_DIR is not set: refusing to run (this launcher never "
                     "serves the real store)")
SB = os.path.abspath(SB)

from src.external_validation import common as K                            # noqa: E402

if not getattr(K, "_annotation_sandbox", None):
    real_gt = K.GROUND_TRUTH
    K.ANNOT_DIR = os.path.join(SB, "annotations")
    K.GROUND_TRUTH = os.path.join(K.ANNOT_DIR, "ground_truth.jsonl")
    os.makedirs(K.ANNOT_DIR, exist_ok=True)
    if not os.path.exists(K.GROUND_TRUTH) and os.path.exists(real_gt):
        shutil.copyfile(real_gt, K.GROUND_TRUTH)
    reg = os.path.join(SB, "reviewer_registry.json")
    if not os.path.exists(reg):
        json.dump({"reviewers": [{"reviewer_id": TEST_REVIEWER, "status": "ACTIVE",
                                  "scope": ["external_validation_annotation"],
                                  "note": "sandbox test fixture - not a person"}]},
                  open(reg, "w", encoding="utf-8"), indent=1)
    from src.external_validation import annotation as A                    # noqa: E402
    from src.external_validation import annotation_safety as S             # noqa: E402
    A.REGISTRY = reg
    A.reviewers.__defaults__ = (reg,)
    inside = {"safety_dir": S.SAFETY_DIR, "journal": S.JOURNAL_DIR,
              "checkpoints": S.CHECKPOINT_DIR, "store": K.GROUND_TRUTH,
              "record_default_store": A.record.__defaults__[-2],
              "ground_truth_default": A.ground_truth.__defaults__[0],
              "registry": A.reviewers.__defaults__[0]}
    outside = {k: v for k, v in inside.items()
               if not os.path.abspath(v).startswith(SB + os.sep)}
    if outside:
        raise SystemExit(f"sandbox not isolated, refusing to run: {outside}")
    K._annotation_sandbox = SB

runpy.run_path(APP, run_name="__main__")
