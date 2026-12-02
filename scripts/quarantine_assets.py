"""Copy restricted and unknown-provenance media into the quarantine, outside the repository.

    python scripts/quarantine_assets.py plan                      # what would be copied
    python scripts/quarantine_assets.py copy                      # copy + hash-verify, keep originals
    python scripts/quarantine_assets.py prepare-removal           # write the removal plan (no deletion)
    python scripts/quarantine_assets.py execute-removal --plan P --approval A
    python scripts/quarantine_assets.py restore [--asset-id ID ...]
    python scripts/quarantine_assets.py discard-copies            # undo: delete the copies

The quarantine root is E:\\badmitnton_quarantine (override with ASSET_QUARANTINE_ROOT); it is
outside the repository and therefore outside every Docker build context. Originals are never
deleted except by execute-removal, which refuses unless the owner's approval JSON names the
removal plan's SHA-256. Git history and Git LFS objects are never touched.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.asset_governance import common as C          # noqa: E402
from src.asset_governance import quarantine as Q      # noqa: E402
from src.asset_governance import registry as R        # noqa: E402

QROOT = os.environ.get("ASSET_QUARANTINE_ROOT", r"E:\badmitnton_quarantine")
REGISTRY = os.path.join(ROOT, "config", "dataset_provenance.json")
EXTERNAL = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"),
                        "badminton_pro", "external_datasets")


def _inside(child: str, parent: str) -> bool:
    c, p = os.path.realpath(child), os.path.realpath(parent)
    return os.path.normcase(c).startswith(os.path.normcase(p) + os.sep) or \
        os.path.normcase(c) == os.path.normcase(p)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["plan", "copy", "prepare-removal", "execute-removal",
                                       "restore", "discard-copies"])
    ap.add_argument("--plan")
    ap.add_argument("--approval")
    ap.add_argument("--asset-id", action="append")
    ap.add_argument("--public-log", action="store_true")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if _inside(QROOT, ROOT):
        print("refused: the quarantine root must be outside the repository (%s)" % QROOT)
        return 2

    if a.action in ("plan", "copy"):
        reg = C.load_json(REGISTRY)
        if not reg:
            print("registry missing: run scripts/scan_dataset_provenance.py first")
            return 2
        assets = R.load_hash_lists(reg, ROOT)
        planned = Q.plan(assets, {"repo": ROOT, "external": EXTERNAL})
        for bucket, files in planned.items():
            print("%-22s %6d files  %s" % (bucket, len(files),
                                          C.human(sum(f["size_bytes"] or 0 for f in files))))
        if a.action == "plan":
            return 0
        Q.audit(QROOT, "COPY_STARTED", files=sum(len(v) for v in planned.values()))
        rep = Q.copy(QROOT, planned)
        Q.audit(QROOT, "COPY_FINISHED", copied=rep["copied"], already=rep["already_present"],
                failed=len(rep["failed"]))
        print(json.dumps({k: v for k, v in rep.items() if k != "failed"}),
              "failed:", len(rep["failed"]))
        for f in rep["failed"][:20]:
            print("  FAILED", f["asset_id"], f["why"])
        return 0 if not rep["failed"] else 1

    if a.action == "prepare-removal":
        refs_path = os.path.join(ROOT, "outputs", "provenance", "code_references.json")
        refs = C.load_json(refs_path, {}) or {}
        plan_ = Q.removal_plan(QROOT, refs)
        out = os.path.join(QROOT, "removal_plan.json")
        C.write_json(out, plan_)
        Q.audit(QROOT, "REMOVAL_PLAN_PREPARED", plan_sha256=plan_["plan_sha256"],
                files=plan_["file_count"], verification_ok=plan_["verification_ok"])
        print("removal plan: %d files, %s, plan_sha256 %s, verification %s" % (
            plan_["file_count"], C.human(plan_["total_bytes"]), plan_["plan_sha256"],
            "OK" if plan_["verification_ok"] else "FAILED"))
        print("written: %s  (nothing deleted)" % out)
        return 0 if plan_["verification_ok"] else 1

    if a.action == "execute-removal":
        plan_ = C.load_json(a.plan) if a.plan else None
        approval = C.load_json(a.approval) if a.approval else None
        if not plan_:
            print("refused: --plan is required")
            return 2
        res = Q.execute_removal(QROOT, plan_, approval)
        print(json.dumps(res)[:2000])
        return 0 if res["ok"] else 1

    if a.action == "restore":
        res = Q.restore(QROOT, a.asset_id)
        print(json.dumps(res)[:2000])
        return 0 if res["ok"] else 1

    if a.action == "discard-copies":
        res = Q.discard_copies(QROOT)
        print(json.dumps(res)[:2000])
        return 0 if res["ok"] else 1
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
