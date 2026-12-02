"""Verify the quarantine: every copy re-hashed, counts and byte totals checked, every original
still present and identical (or removed with a recorded approval).

    python scripts/verify_quarantine.py                  # full verification (re-hashes everything)
    python scripts/verify_quarantine.py --records-only   # manifest arithmetic + registry agreement (CI)
    python scripts/verify_quarantine.py --report reports/QUARANTINE_HASH_VERIFICATION.json

With --records-only the manifests are read from --manifest-dir (default: the quarantine root,
or config/quarantine_manifest_digest.json when the quarantine is absent, as in CI).
Exit 0 = verified, 1 = a failure, 2 = nothing to verify.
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
DIGEST = os.path.join(ROOT, "config", "quarantine_manifest_digest.json")


def digest(qroot: str) -> dict:
    """A file-name-free summary of the manifests, safe to commit and to publish in CI."""
    out = {"schema": "quarantine_manifest_digest/1", "buckets": {}}
    for bucket in Q.BUCKETS.values():
        m = C.load_json(os.path.join(qroot, bucket, "manifest.json"))
        if not m:
            continue
        out["buckets"][bucket] = {
            "file_count": m["file_count"], "total_bytes": m["total_bytes"],
            "verified_count": m["verified_count"],
            "originals_removed": sum(1 for f in m["files"] if f.get("original_removed")),
            "manifest_sha256": C.sha256_file(os.path.join(qroot, bucket, "manifest.json")),
            "entries": sorted([f["asset_id"], f["sha256"], f["size_bytes"],
                               bool(f.get("verified")), f["rights_status"]] for f in m["files"])}
    return out


def records_check(d: dict, registry: dict) -> dict:
    errors = []
    by_hash = {}
    # per-file registry records (committed) ...
    for a in registry.get("assets") or []:
        by_hash.setdefault(a["sha256"], set()).add(a["rights_status"])
    # ... and the committed restricted hash list, which covers quarantined images
    restricted = C.load_json(os.path.join(ROOT, "config", "restricted_asset_hashes.json")) or {}
    for status, hashes in (restricted.get("by_status") or {}).items():
        for h in hashes:
            by_hash.setdefault(h, set()).add(status)
    for bucket, b in d["buckets"].items():
        entries = b["entries"]
        if len(entries) != b["file_count"]:
            errors.append("%s: entry count %d != file_count %d" % (bucket, len(entries), b["file_count"]))
        if sum(e[2] for e in entries) != b["total_bytes"]:
            errors.append("%s: entry bytes do not sum to total_bytes" % bucket)
        if sum(1 for e in entries if e[3]) != b["verified_count"]:
            errors.append("%s: verified_count disagrees with the entries" % bucket)
        for aid, sha, _size, ok, status in entries:
            if not ok:
                errors.append("%s: %s not verified" % (bucket, aid))
            st = by_hash.get(sha)
            if st is None:
                errors.append("%s: %s is not in the registry" % (bucket, aid))
            elif not st & set(C.QUARANTINE_STATUSES):
                errors.append("%s: %s registry status %s is not a quarantine status" % (
                    bucket, aid, sorted(st)))
    if not d["buckets"]:
        errors.append("no quarantine buckets")
    return {"ok": not errors, "errors": errors}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--records-only", action="store_true")
    ap.add_argument("--no-original-rehash", action="store_true")
    ap.add_argument("--report")
    ap.add_argument("--write-digest", action="store_true")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    registry = C.load_json(os.path.join(ROOT, "config", "dataset_provenance.json"))

    if a.records_only:
        d = digest(QROOT) if os.path.isdir(QROOT) else C.load_json(DIGEST)
        if not d or not registry:
            print("nothing to verify: no quarantine manifests and no committed digest")
            return 2
        res = records_check(d, registry)
        for bucket, b in d["buckets"].items():
            print("%-22s %6d files  %s  verified %d  originals removed %d" % (
                bucket, b["file_count"], C.human(b["total_bytes"]), b["verified_count"],
                b["originals_removed"]))
        print("records:", "CONSISTENT" if res["ok"] else "%d errors" % len(res["errors"]))
        for e in res["errors"][:30]:
            print("  ERROR", e)
        return 0 if res["ok"] else 1

    res = Q.verify(QROOT, rehash_originals=not a.no_original_rehash)
    for bucket, b in res["buckets"].items():
        print("%-22s files %d  bytes %s  copies verified %d  originals present %d  removed %d  errors %d"
              % (bucket, b["file_count"], C.human(b["total_bytes"]), b["copies_verified"],
                 b["originals_present"], b["originals_removed"], len(b["errors"])))
    print("quarantine:", "VERIFIED" if res["ok"] else "FAILED")
    for e in res["errors"][:30]:
        print("  ERROR", e)
    Q.audit(QROOT, "VERIFIED" if res["ok"] else "VERIFY_FAILED",
            errors=len(res["errors"]), buckets={k: v["copies_verified"] for k, v in res["buckets"].items()})
    if a.report:
        C.write_json(a.report, {"schema": "quarantine_verification/1", **res,
                                "quarantine_root": "outside the repository (ASSET_QUARANTINE_ROOT)"})
    if a.write_digest and res["ok"]:
        C.write_json(DIGEST, digest(QROOT))
        print("written config/quarantine_manifest_digest.json (no file names)")
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
