"""
Record the repository's ACTUAL state before (or after) a change: read-only except for the one
record it writes.

    python scripts/stroke_readiness_baseline.py <label>
        -> outputs/stroke_classification/baselines/<label>.json   (refuses to overwrite)

Records: git HEAD and status counts; flag and configuration values; contract / policy / criteria
versions, hashes and approval states; the live stroke-pipeline fingerprint and the frozen
external-validation manifest's verification; protected-file hashes (the list the dashboard-wiring
protection uses); the current regression record; every rollback directory; the production data
manifests' hashes; the audit-anchor verification. No local path, name or e-mail is written.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, "scripts")):
    if p not in sys.path:
        sys.path.insert(0, p)
OUT = os.path.join(ROOT, "outputs", "stroke_classification", "baselines")


def sha(path):
    if not os.path.isfile(path):
        return None
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def rel(path):
    return os.path.relpath(path, ROOT).replace("\\", "/")


def git(*args):
    r = subprocess.run(["git", *args], capture_output=True, text=True, cwd=ROOT)
    return r.stdout


def capture():
    import stroke_annotation_governance as SAG
    from src.contact_events import rollout as RO
    from src.external_validation import common as K
    from src.external_validation import manifest as MF
    from src.stroke_multimodal import fingerprint as FP
    from src.stroke_temporal import annotation_contract as AC
    from src.stroke_temporal import audit_anchor as AA
    from src.stroke_temporal import governance as GV
    from src.stroke_temporal import heldout_freeze as HF
    from src.stroke_temporal import runtime_config as RC
    from src.stroke_temporal import training_gate as TG
    import yaml

    status = git("status", "--porcelain").splitlines()
    gov = GV.Governance()
    contract = AC.load()
    _, req, req_sha = TG.approved_requirements(TG.PATHS, gov)
    frz = HF.status(None, gov)
    with open(K.MANIFEST, encoding="utf-8") as fh:
        manifest = json.load(fh)
    try:
        MF.verify(manifest)
        manifest_state = "OK"
    except Exception as exc:                                          # noqa: BLE001
        manifest_state = "FAILED: %s" % type(exc).__name__
    with open(os.path.join(ROOT, "config", "stroke_training.production.yaml"),
              encoding="utf-8") as fh:
        cfg = yaml.safe_load(fh)
    prot_ref = os.path.join(ROOT, "outputs", "contact_stroke", "dashboard_wiring",
                            "protected_policy_after.json")
    with open(prot_ref, encoding="utf-8") as fh:
        protected_list = sorted(json.load(fh)["protected_sha256"])
    rollback_root = os.path.join(ROOT, "outputs", "stroke_classification", "rollback")
    rollbacks = {}
    for name in sorted(os.listdir(rollback_root)):
        p = os.path.join(rollback_root, name)
        n = sum(len(f) for _, _, f in os.walk(p)) if os.path.isdir(p) else 1
        rollbacks[name] = {"kind": "dir" if os.path.isdir(p) else "file", "files": n,
                           "snapshot_sha256": sha(os.path.join(p, "SNAPSHOT.json"))
                           if os.path.isdir(p) else sha(p)}
    hist = os.path.join(ROOT, "outputs", "contact_stroke", "regression_history")
    current = open(os.path.join(hist, "CURRENT_RUN"), encoding="utf-8").read().strip()
    with open(os.path.join(hist, current, "run_meta.json"), encoding="utf-8") as fh:
        run = json.load(fh)
    prod = os.path.join(ROOT, "data", "production", "manifest")
    return {
        "schema": "stroke_readiness_baseline/1",
        "captured_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "git": {"head": git("rev-parse", "HEAD").strip(), "porcelain_entries": len(status),
                "tracked_modified": sorted(l[3:] for l in status if l[:2].strip() == "M"),
                "untracked_entries": sum(1 for l in status if l.startswith("??"))},
        "flags": {"rollout_live_state": RO.state().get("state"),
                  "rollout_config": RO.current_config(),
                  "stroke_classification_enabled": RC.load(RC.DEFAULT_PATH).enabled},
        "configuration": {
            "stroke_training_split_manifest": (cfg.get("data") or {}).get("split_manifest"),
            "stroke_training_sha256": sha(os.path.join(ROOT, "config",
                                                       "stroke_training.production.yaml")),
            "stroke_classification_json_sha256": sha(RC.DEFAULT_PATH),
            "unified_pipeline_yaml_sha256": sha(os.path.join(ROOT, "config",
                                                             "unified_pipeline.yaml"))},
        "contract": {"version": contract["contract_version"], "status": contract["status"],
                     "sha256": contract["_sha256"],
                     "approval": AC.approval_status(contract)["status"]},
        "requirements_policy": {"sha256": req_sha, "approval": req["status"]},
        "acceptance_criteria": {"sha256": sha(HF.PATHS["acceptance_criteria"]),
                                "owner_values_unset": HF.criteria_unset()},
        "heldout_freeze": frz["status"],
        "governance": {k: gov.status()[k] for k in ("status", "blockers", "holders",
                                                    "registry_problems")},
        "training_dataset_manifest": "PRESENT" if os.path.exists(
            TG.PATHS["dataset_manifest"]) else "ABSENT",
        "fingerprints": {"live_stroke_pipeline": FP.compute()["fingerprint"],
                         "frozen_manifest_pipeline": manifest.get("pipeline_fingerprint"),
                         "frozen_manifest_verify": manifest_state,
                         "served_checkpoint_sha256": sha(os.path.join(
                             ROOT, "outputs", "stroke_models", "BFMD_offline_tcn.pt")),
                         "stroke_inference_py_sha256": sha(os.path.join(
                             ROOT, "src", "stroke", "stroke_inference.py"))},
        "protected_sha256": {p: sha(os.path.join(ROOT, p)) for p in protected_list},
        "regression": {"current_record": current, "verdict": run.get("verdict"),
                       "tests_passed": run.get("tests_passed"),
                       "tests_failed": run.get("tests_failed"),
                       "pre_existing_failures": run.get("pre_existing_baseline_failures")},
        "rollback_locations": {"outputs/stroke_classification/rollback/" + k: v
                               for k, v in rollbacks.items()},
        "production_data_manifests": {rel(os.path.join(prod, f)): sha(os.path.join(prod, f))
                                      for f in sorted(os.listdir(prod))},
        "audit_anchors": AA.verify(SAG.audit_logs())["status"],
    }


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if not argv:
        print("usage: stroke_readiness_baseline.py <label>")
        return 2
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, "%s.json" % argv[0])
    if os.path.exists(path):
        print("refused: %s exists; a baseline is never overwritten" % rel(path))
        return 2
    doc = capture()
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(doc, fh, indent=1, sort_keys=True)
    print(rel(path))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
