"""
PHASE 5 - readiness audit invariants.

The audit's central claims, pinned so they cannot drift:
    - no train/val/test manifest exists while any of the nine classes is empty
    - the feature-ready pool reconciles exactly with the project's cached windows
    - the window->video reconstruction the audit relies on is exact
    - the 9-class consumer accepts a real (31, 104) window and emits 9 logits
    - "technically ready" is NOT treated as trainable: sources without per-frame evidence
      contribute nothing to the feature-ready pool
"""
from __future__ import annotations

import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

DOC = os.path.join(ROOT, "reports", "phase5_readiness.json")
CACHE_MANIFEST = os.path.join(ROOT, "outputs", "stroke_windows", "BFMD_offline_manifest.json")
PASSED, FAILED = [], []


def check(name, cond):
    (PASSED if cond else FAILED).append(name)
    print(("  ok    " if cond else "  FAIL  ") + name)


def load(path):
    with io.open(path, encoding="utf-8") as fh:
        return json.load(fh)


def main():
    doc = load(DOC)
    t3 = doc["t3_classes"]

    # ---- the gate: no training manifest while a class is empty
    empty = [c for c, d in t3.items() if d["events"] == 0]
    check("High Serve has no feature-ready example", t3["high_serve"]["events"] == 0)
    check("Low Serve has no feature-ready example (all aligned Low Serves lack evidence)",
          t3["low_serve"]["events"] == 0)
    check("status is BLOCKED while a class is empty",
          (doc["status"] == "BLOCKED_FOR_9_CLASS_TRAINING") == bool(empty))
    check("training_ready is False", doc["training_ready"] is False)
    for part in ("train", "val", "test"):
        path = os.path.join(ROOT, "data", "manifests", "production_stroke_%s.jsonl" % part)
        check("no %s manifest is written while a class is empty" % part,
              not (empty and os.path.exists(path)))

    # ---- reconciliation with the project's own cached windows
    cm = load(CACHE_MANIFEST)
    nine = sum(d["events"] for d in t3.values())
    non_nine = sum(doc["t3_non_nine"].values())
    check("feature-ready + non-production labels == cached windows",
          nine + non_nine == cm["total_windows"])
    check("partition events sum to the feature-ready pool",
          sum(doc["split"][p]["events"] for p in doc["split"]) == nine)
    check("the reported pool equals the per-class sum",
          doc["tiers"]["T3_feature_ready"] == nine)

    # ---- the reconstruction is exact, not assumed
    import numpy as np
    z = np.load(os.path.join(ROOT, "outputs", "stroke_windows", "BFMD_offline.npz"))
    for part in ("train", "val", "test", "unseen_video_test"):
        per = sum(s["windows"] for s in cm["per_video"].values() if s["partition"] == part)
        check("window->video reconstruction exact for %s" % part, per == len(z["y_" + part]))

    # ---- nothing is attributed to a source that has no per-frame evidence
    for c, d in t3.items():
        check("%s: every feature-ready example is BFMD" % c,
              set(d["sources"]) <= {"BFMD"})

    # ---- no leakage in the feature-ready pool
    check("no video appears in two partitions", doc["video_leakage"] == [])
    check("player overlap is reported, not hidden",
          any(doc["shared_players"].values()))

    # ---- shapes and model compatibility
    check("every tensor is (31, 104)", doc["feature"]["shapes_seen"] == ["(31, 104)"])
    check("104 features per frame", doc["feature"]["feature_count"] == 104)
    m = doc["model"]
    check("the 9-class consumer accepts a real batch",
          m["input_shape"][1:] == [31, 104] and m["output_shape"][1] == 9)
    check("the consumer's classes are the frozen nine",
          m["classes"] == ["smash", "drop", "clear", "drive", "lift", "net_shot",
                           "high_serve", "flick_serve", "low_serve"])
    check("the compatibility check used untrained weights, and says so",
          "RANDOM" in m["weights"])

    # ---- duplicates are the known frame-defect groups only
    dup = doc["duplicate_identity"]
    check("every recurring identity is a SOURCE_FRAME_DEFECT group",
          dup["all_source_frame_defect"])
    check("no duplicate is technically ready", not dup["any_technically_ready"])

    print()
    print("%d passed, %d failed" % (len(PASSED), len(FAILED)))
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
