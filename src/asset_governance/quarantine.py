"""Quarantine: copy restricted and unknown-provenance media out of the working tree, verify the
copies, and only with the project owner's recorded approval remove the originals.

    plan     -> which files go to which bucket (from the registry)
    copy     -> hash before, copy (timestamps kept), hash after; never overwrites
    verify   -> re-hash copies (and originals still present); counts and bytes
    prepare_removal -> a removal plan whose SHA-256 the owner's approval must name
    execute_removal -> refuses without that approval; re-verifies each file before deleting
    restore  -> copies files back from quarantine to their original paths
    discard_copies -> removes the quarantine copies (undo), only while every original is intact

Every action appends one JSON line to quarantine_audit.log. Git history and Git LFS objects
are never touched.
"""
from __future__ import annotations

import datetime as _dt
import json
import os
import shutil
from typing import Dict, Iterable, List, Optional

from . import common as C

BUCKETS = {"RESTRICTED_BROADCAST": "restricted_broadcast",
           "UNKNOWN_PROVENANCE": "unknown_provenance"}
QUARANTINE_KINDS = {"video", "image", "archive"}
MANIFEST_SCHEMA = "quarantine_manifest/1"


def _now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")


def audit(qroot: str, event: str, **fields) -> None:
    os.makedirs(qroot, exist_ok=True)
    with open(os.path.join(qroot, "quarantine_audit.log"), "a", encoding="utf-8",
              newline="\n") as fh:
        fh.write(json.dumps({"at": _now(), "event": event, **fields}, ensure_ascii=False) + "\n")


def plan(assets: Iterable[dict], roots: Dict[str, str],
         kinds=QUARANTINE_KINDS) -> Dict[str, List[dict]]:
    """bucket -> files. Only media (video, image, archive) whose status is quarantined."""
    out: Dict[str, List[dict]] = {b: [] for b in BUCKETS.values()}
    for a in assets:
        bucket = BUCKETS.get(a["rights_status"])
        if not bucket or a["kind"] not in kinds:
            continue
        if a["kind"] == "archive" and a["relative_path"].lower().endswith((".jsonl.gz", ".json.gz")):
            continue    # compressed JSON records (perception caches), not footage containers
        out[bucket].append({
            "asset_id": a["asset_id"], "storage_root": a["storage_root"],
            "original_relative_path": a["relative_path"],
            "original_absolute_path": os.path.join(roots[a["storage_root"]], a["relative_path"]),
            "sha256": a["sha256"], "size_bytes": a.get("size_bytes"), "kind": a["kind"],
            "rights_status": a["rights_status"], "collection_id": a.get("collection_id")})
    return out


def _dest(qroot: str, bucket: str, f: dict) -> str:
    return os.path.join(qroot, bucket, "files", f["storage_root"], f["original_relative_path"])


def _load_manifest(qroot: str, bucket: str) -> dict:
    return C.load_json(os.path.join(qroot, bucket, "manifest.json"), None) or {
        "schema": MANIFEST_SCHEMA, "bucket": bucket, "created_at": _now(), "files": []}


def _save_manifest(qroot: str, bucket: str, manifest: dict) -> None:
    files = manifest["files"]
    manifest["file_count"] = len(files)
    manifest["total_bytes"] = sum(f["size_bytes"] for f in files)
    manifest["verified_count"] = sum(1 for f in files if f.get("verified"))
    manifest["updated_at"] = _now()
    C.write_json(os.path.join(qroot, bucket, "manifest.json"), manifest)


def copy(qroot: str, planned: Dict[str, List[dict]], dry_run: bool = False) -> dict:
    """Copy each planned file. Hash before and after; a mismatch is recorded and fails."""
    report = {"copied": 0, "already_present": 0, "failed": [], "bytes": 0}
    for bucket, files in planned.items():
        if not files:
            continue
        manifest = _load_manifest(qroot, bucket)
        have = {(f["storage_root"], f["original_relative_path"]): f for f in manifest["files"]}
        for f in files:
            key = (f["storage_root"], f["original_relative_path"])
            src = f["original_absolute_path"]
            dst = _dest(qroot, bucket, f)
            if key in have and have[key].get("verified") and have[key]["sha256"] == f["sha256"]:
                # trust nothing recorded: the copy on disk must still hash to the recorded value
                if os.path.isfile(dst) and C.sha256_file(dst) == f["sha256"]:
                    report["already_present"] += 1
                    continue
                if os.path.exists(dst):
                    report["failed"].append({"asset_id": f["asset_id"],
                                             "why": "a different file is already at the "
                                                    "quarantine path; not overwritten"})
                    audit(qroot, "COPY_REFUSED_QUARANTINE_CHANGED", asset_id=f["asset_id"],
                          bucket=bucket)
                    continue
            if dry_run:
                report["copied"] += 1
                continue
            try:
                st = os.stat(src)
                before = C.sha256_file(src)
                if before != f["sha256"]:
                    report["failed"].append({"asset_id": f["asset_id"],
                                             "why": "original changed since the registry scan"})
                    audit(qroot, "COPY_REFUSED_CHANGED", asset_id=f["asset_id"], bucket=bucket)
                    continue
                if os.path.exists(dst):
                    if C.sha256_file(dst) != before:
                        report["failed"].append({"asset_id": f["asset_id"],
                                                 "why": "a different file is already at the "
                                                        "quarantine path; not overwritten"})
                        continue
                else:
                    os.makedirs(os.path.dirname(dst), exist_ok=True)
                    shutil.copy2(src, dst)
                after = C.sha256_file(dst)
                ok = after == before and os.path.getsize(dst) == st.st_size
                entry = {**{k: f[k] for k in ("asset_id", "storage_root", "original_relative_path",
                                              "kind", "rights_status", "collection_id")},
                         "original_absolute_path": src, "quarantine_relative_path":
                             C.rel(dst, os.path.join(qroot, bucket)),
                         "sha256": before, "sha256_after_copy": after, "size_bytes": st.st_size,
                         "original_mtime_ns": st.st_mtime_ns, "original_ctime_ns": st.st_ctime_ns,
                         "copied_at": _now(), "verified": ok, "original_removed": False}
                have[key] = entry
                if ok:
                    report["copied"] += 1
                    report["bytes"] += st.st_size
                else:
                    report["failed"].append({"asset_id": f["asset_id"], "why": "hash after copy differs"})
                audit(qroot, "COPIED" if ok else "COPY_HASH_MISMATCH", asset_id=f["asset_id"],
                      bucket=bucket, sha256=before, size_bytes=st.st_size)
            except OSError as exc:
                report["failed"].append({"asset_id": f["asset_id"], "why": "OSError %s" % exc.errno})
        manifest["files"] = sorted(have.values(), key=lambda e: (e["storage_root"],
                                                                 e["original_relative_path"]))
        if not dry_run:
            _save_manifest(qroot, bucket, manifest)
    return report


def verify(qroot: str, rehash_originals: bool = True, records_only: bool = False) -> dict:
    """Re-hash every quarantine copy; check counts and byte totals; check originals still
    present (unless removed with approval) and identical."""
    result = {"buckets": {}, "ok": True, "errors": []}
    for bucket in BUCKETS.values():
        path = os.path.join(qroot, bucket, "manifest.json")
        m = C.load_json(path)
        if m is None:
            continue
        b = {"file_count": len(m["files"]), "total_bytes": 0, "copies_verified": 0,
             "originals_present": 0, "originals_removed": 0, "errors": []}
        if m.get("schema") != MANIFEST_SCHEMA:
            b["errors"].append("manifest schema %r" % m.get("schema"))
        if m.get("file_count") != len(m["files"]):
            b["errors"].append("manifest file_count %s != %d entries" % (m.get("file_count"),
                                                                          len(m["files"])))
        if m.get("total_bytes") != sum(f["size_bytes"] for f in m["files"]):
            b["errors"].append("manifest total_bytes does not equal the sum of its entries")
        for f in m["files"]:
            b["total_bytes"] += f["size_bytes"]
            if f.get("sha256") != f.get("sha256_after_copy") or not f.get("verified"):
                b["errors"].append("%s: copy not verified at copy time" % f["asset_id"])
            if records_only:
                continue
            q = os.path.join(qroot, bucket, f["quarantine_relative_path"])
            if not os.path.isfile(q):
                b["errors"].append("%s: quarantine copy missing" % f["asset_id"])
                continue
            if os.path.getsize(q) != f["size_bytes"] or C.sha256_file(q) != f["sha256"]:
                b["errors"].append("%s: quarantine copy changed" % f["asset_id"])
                continue
            b["copies_verified"] += 1
            o = f["original_absolute_path"]
            if f.get("original_removed"):
                b["originals_removed"] += 1
                if os.path.exists(o):
                    b["errors"].append("%s: marked removed but the original exists" % f["asset_id"])
            elif not os.path.isfile(o):
                b["errors"].append("%s: original missing without an approved removal" % f["asset_id"])
            else:
                b["originals_present"] += 1
                if rehash_originals and C.sha256_file(o) != f["sha256"]:
                    b["errors"].append("%s: original changed after quarantine" % f["asset_id"])
        if not records_only and b["copies_verified"] != b["file_count"]:
            b["errors"].append("%d of %d copies verified" % (b["copies_verified"], b["file_count"]))
        result["buckets"][bucket] = b
        if b["errors"]:
            result["ok"] = False
            result["errors"].extend("%s: %s" % (bucket, e) for e in b["errors"])
    if not result["buckets"]:
        result["ok"] = False
        result["errors"].append("no quarantine manifest found under %s" % qroot)
    return result


def removal_plan(qroot: str, code_references: Optional[Dict[str, List[str]]] = None) -> dict:
    """The exact list of originals that removal would delete, with a digest the owner's approval
    must quote. Nothing is deleted here."""
    v = verify(qroot)
    files = []
    for bucket in BUCKETS.values():
        m = C.load_json(os.path.join(qroot, bucket, "manifest.json")) or {"files": []}
        for f in m["files"]:
            if not f.get("original_removed"):
                files.append({"bucket": bucket, "asset_id": f["asset_id"],
                              "original_absolute_path": f["original_absolute_path"],
                              "sha256": f["sha256"], "size_bytes": f["size_bytes"]})
    body = json.dumps(files, sort_keys=True)
    plan_ = {"schema": "quarantine_removal_plan/1", "created_at": _now(),
             "verification_ok": v["ok"], "verification_errors": v["errors"],
             "file_count": len(files), "total_bytes": sum(f["size_bytes"] for f in files),
             "plan_sha256": C.sha256_text(body), "files": files,
             "code_references": code_references or {},
             "approval_required": {"file": "an owner approval JSON passed to "
                                           "execute_removal(--approval)",
                                   "fields": ["plan_sha256", "approved_by", "approved_on",
                                              "statement"]},
             "status": "PREPARED_NOT_EXECUTED"}
    return plan_


def execute_removal(qroot: str, plan_: dict, approval: Optional[dict]) -> dict:
    """Delete originals only with an approval that names this plan's digest, and only for files
    whose quarantine copy still hashes identical to the original."""
    if not approval:
        return {"ok": False, "removed": 0, "why": "no owner approval supplied"}
    missing = [k for k in ("plan_sha256", "approved_by", "approved_on", "statement")
               if not approval.get(k)]
    if missing:
        return {"ok": False, "removed": 0, "why": "approval lacks %s" % ", ".join(missing)}
    body = json.dumps(plan_["files"], sort_keys=True)
    if approval["plan_sha256"] != plan_["plan_sha256"] or C.sha256_text(body) != plan_["plan_sha256"]:
        return {"ok": False, "removed": 0, "why": "approval does not name this plan"}
    if not plan_.get("verification_ok"):
        return {"ok": False, "removed": 0, "why": "the plan was prepared while verification failed"}
    removed, errors = 0, []
    manifests = {b: _load_manifest(qroot, b) for b in BUCKETS.values()}
    for f in plan_["files"]:
        m = manifests[f["bucket"]]
        entry = next((e for e in m["files"] if e["asset_id"] == f["asset_id"]), None)
        if entry is None:
            errors.append("%s: not in manifest" % f["asset_id"])
            continue
        q = os.path.join(qroot, f["bucket"], entry["quarantine_relative_path"])
        o = entry["original_absolute_path"]
        try:
            if C.sha256_file(q) != entry["sha256"] or C.sha256_file(o) != entry["sha256"]:
                errors.append("%s: copy or original no longer matches; kept" % f["asset_id"])
                continue
            os.remove(o)
        except OSError as exc:
            errors.append("%s: %s" % (f["asset_id"], exc))
            continue
        entry["original_removed"] = True
        entry["removed_at"] = _now()
        entry["removal_approval"] = {k: approval[k] for k in ("approved_by", "approved_on",
                                                             "plan_sha256")}
        removed += 1
        audit(qroot, "ORIGINAL_REMOVED", asset_id=f["asset_id"], plan_sha256=plan_["plan_sha256"],
              approved_by=approval["approved_by"])
    for b, m in manifests.items():
        if m["files"]:
            _save_manifest(qroot, b, m)
    return {"ok": not errors, "removed": removed, "errors": errors}


def restore(qroot: str, asset_ids: Optional[List[str]] = None) -> dict:
    """Copy quarantined files back to their original paths. Never overwrites a different file."""
    restored, skipped, errors = 0, 0, []
    for bucket in BUCKETS.values():
        m = C.load_json(os.path.join(qroot, bucket, "manifest.json"))
        if not m:
            continue
        for f in m["files"]:
            if asset_ids and f["asset_id"] not in asset_ids:
                continue
            q = os.path.join(qroot, bucket, f["quarantine_relative_path"])
            o = f["original_absolute_path"]
            if os.path.exists(o):
                if C.sha256_file(o) == f["sha256"]:
                    skipped += 1
                else:
                    errors.append("%s: a different file is at the original path" % f["asset_id"])
                continue
            if C.sha256_file(q) != f["sha256"]:
                errors.append("%s: quarantine copy changed; not restored" % f["asset_id"])
                continue
            os.makedirs(os.path.dirname(o), exist_ok=True)
            shutil.copy2(q, o)
            if C.sha256_file(o) != f["sha256"]:
                errors.append("%s: restored file does not verify" % f["asset_id"])
                continue
            f["original_removed"] = False
            f["restored_at"] = _now()
            restored += 1
            audit(qroot, "RESTORED", asset_id=f["asset_id"], bucket=bucket)
        _save_manifest(qroot, bucket, m)
    return {"ok": not errors, "restored": restored, "already_in_place": skipped, "errors": errors}


def discard_copies(qroot: str) -> dict:
    """Undo a quarantine: delete the copies, but only if every original is present and identical."""
    v = verify(qroot)
    if not v["ok"]:
        return {"ok": False, "why": "verification failed; copies kept", "errors": v["errors"]}
    for bucket in BUCKETS.values():
        m = C.load_json(os.path.join(qroot, bucket, "manifest.json"))
        if not m:
            continue
        if any(f.get("original_removed") for f in m["files"]):
            return {"ok": False, "why": "some originals were removed; restore first"}
    removed = 0
    for bucket in BUCKETS.values():
        d = os.path.join(qroot, bucket)
        if os.path.isdir(d):
            n = sum(len(fs) for _, _, fs in os.walk(os.path.join(d, "files")))
            shutil.rmtree(d)
            removed += n
            audit(qroot, "QUARANTINE_DISCARDED", bucket=bucket, files=n)
    return {"ok": True, "copies_removed": removed}
