"""
Racket and shuttle detector accuracy: NOT_EVALUATED_NO_ELIGIBLE_DATA, with the evidence.

The provenance registry (config/dataset_provenance.json) is read to list every collection that
could hold racket or shuttle boxes and its status. None is LICENSED_DATASET, FIRST_PARTY_RECORDING
or SYNTHETIC_DEMO with labels for these classes, so no accuracy is measured. The licensed pose
set shows rackets and shuttles but does not label them. Throughput of both detectors is measured
in the pipeline benchmark (tests/test_full_validation_pipeline.py) on generated video.
"""
from __future__ import annotations

import json
import os
from typing import Dict, List

from evaluation import core as C

ELIGIBLE = {"LICENSED_DATASET", "FIRST_PARTY_RECORDING", "SYNTHETIC_DEMO"}
CANDIDATES = ("roboflow-badminton-crsqf", "clean-badminton-crsqf", "roboflow-shuttle-4sodm",
              "rfdetr-person-only", "rfdetr-shuttle", "roboflow-pose", "clean-pose")


def run(cfg: Dict) -> List[Dict]:
    with open(os.path.join(C.ROOT, "config", "dataset_provenance.json"), encoding="utf-8") as f:
        prov = json.load(f)
    inv = []
    for c in prov["collections"]:
        if c["collection_id"] in CANDIDATES:
            labels = ("person, racket, shuttle boxes" if "crsqf" in c["collection_id"] or
                      c["collection_id"] == "rfdetr-person-only" else
                      "shuttle boxes" if "shuttle" in c["collection_id"] else
                      "person keypoints only (no racket/shuttle labels)")
            statuses = set(c.get("by_status", {}))
            inv.append({"collection": c["collection_id"], "labels": labels,
                        "statuses": sorted(statuses),
                        "eligible_for_racket_or_shuttle_evaluation":
                            bool(statuses and statuses <= ELIGIBLE and "keypoints" not in labels)})
    out = []
    for mid, name, note in (
            ("rt.racket-detector", "racket_detection",
             "player-racket association: CONDITIONALLY_READY and off; racket recall measured "
             "0.55 on non-eligible data earlier"),
            ("rt.shuttle-detector", "shuttle_detection",
             "earlier recall ~0.68 was measured on data now NEEDS_LEGAL_REVIEW")):
        ck = C.checkpoint_sha(mid)
        rec = C.new_record(name, model_id=mid, model_sha256=ck["disk_sha256"],
                           config={"inventory": CANDIDATES}, dataset_id=None,
                           dataset_provenance="NONE ELIGIBLE (see metrics.inventory)",
                           data_kind="NONE", ground_truth_version=None, include_torch=False)
        rec["metrics"] = {"inventory": inv,
                          "eligible_collections": [r["collection"] for r in inv
                                                   if r["eligible_for_racket_or_shuttle_evaluation"]],
                          "registry_hash_matches_disk": ck["matches_registry"],
                          "earlier_figures_not_reused": note}
        rec["limitations"] = [
            "precision, recall, F1, mAP@50, mAP@50:95, small-object, blur, occlusion and "
            "trajectory-continuity strata all require labelled eligible frames; none exist",
            "data requirement: >= 5,000 cleared frames from >= 10 sessions with per-frame "
            "racket boxes and shuttle centres, two annotators, adjudicated"]
        rec["evidence"] = ["config/dataset_provenance.json"]
        C.decide(rec, "NOT_EVALUATED_NO_ELIGIBLE_DATA")
        out.append(rec)
    return out
