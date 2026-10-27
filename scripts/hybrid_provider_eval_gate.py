"""
Preconditions for evaluating an identification provider (ReID embedding, jersey reader) for the
hybrid identity layer. It evaluates nothing itself: it decides whether an evaluation may run.

    python scripts/hybrid_provider_eval_gate.py

A provider may be evaluated for release only when BOTH hold:
  1. its registry entry (config/player_identity_reid.yaml, config/player_identity_jersey.yaml)
     says approval.status APPROVED, with approved_by and approved_at - set by the project owner,
     never by this script;
  2. independently labelled data exists: identity ground truth is GROUND_TRUTH_READY
     (artifacts/identity_ground_truth/readiness.json, two blind reviews + adjudication, frozen),
     AND a source-independent final test exists (outputs/hybrid_identity/lineage/
     FINAL_SPLIT_AUDIT.json).
Development benchmarks on model-made labels (reports/PLAYER_IDENTITY_V6_*.md) never satisfy 2,
and a better development number is never a reason to approve (1).
Writes outputs/hybrid_identity/provider_eval_gate.json; exit 1 while evaluation is not permitted.
"""
from __future__ import annotations

import json
import os
import sys
import time

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REGISTRIES = {"config/player_identity_reid.yaml": "models",
              "config/player_identity_jersey.yaml": "providers"}
GT_READINESS = os.path.join(ROOT, "artifacts", "identity_ground_truth", "readiness.json")
SPLIT_AUDIT = os.path.join(ROOT, "outputs", "hybrid_identity", "lineage",
                           "FINAL_SPLIT_AUDIT.json")


def _load_json(p):
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else None


def evaluate():
    gt = _load_json(GT_READINESS) or {}
    split = _load_json(SPLIT_AUDIT) or {}
    data_ok = gt.get("status") == "GROUND_TRUTH_READY" and \
        bool(split.get("independent_final_test_exists"))
    data = {"identity_ground_truth": gt.get("status") or "missing",
            "independent_final_test_exists": bool(split.get("independent_final_test_exists")),
            "satisfied": data_ok}
    rows = []
    for path, key in REGISTRIES.items():
        doc = yaml.safe_load(open(os.path.join(ROOT, path), encoding="utf-8")) or {}
        for p in doc.get(key) or []:
            ap = p.get("approval") or {}
            approved = ap.get("status") == "APPROVED" and bool(ap.get("approved_by")) and \
                bool(ap.get("approved_at"))
            why = []
            if not approved:
                why.append(f"approval.status is {ap.get('status')!r} (owner approval required)")
            if not data_ok:
                why.append("no independently labelled data (human GT not ready and/or no "
                           "independent final test)")
            rows.append({"provider": p.get("name"), "registry": path, "licence":
                         p.get("license"), "approval_status": ap.get("status"),
                         "evaluation_permitted": approved and data_ok, "why_not": why})
    return {"measured_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "independent_data": data,
            "providers": rows,
            "any_permitted": any(r["evaluation_permitted"] for r in rows)}


def main() -> int:
    res = evaluate()
    out = os.path.join(ROOT, "outputs", "hybrid_identity", "provider_eval_gate.json")
    with open(out, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(res, fh, indent=1)
    print(json.dumps(res, indent=1))
    print("written", out)
    return 0 if res["any_permitted"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
