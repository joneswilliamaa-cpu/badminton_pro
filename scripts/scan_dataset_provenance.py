"""Scan the repository's media, archives, caches and checkpoints into the provenance registry.

    python scripts/scan_dataset_provenance.py                 # index (incremental) + registry
    python scripts/scan_dataset_provenance.py --check         # disk vs registry: missing/changed/new
    python scripts/scan_dataset_provenance.py --records-only  # registry consistency, no disk (CI)
    python scripts/scan_dataset_provenance.py --tracked       # git-tracked governed files (CI)

Writes config/dataset_provenance.json (per-file records for video, archives, caches and
checkpoints; collection summaries with aggregate hashes), config/restricted_asset_hashes.json
(hashes only) and outputs/provenance/hashes/<collection>.sha256 (every file, images included).
--public-log prints counts and asset ids only, never file names. Standard library only.
Exit 0 = consistent, 1 = findings, 2 = usage or missing records.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.asset_governance import common as C          # noqa: E402
from src.asset_governance import index as I           # noqa: E402
from src.asset_governance import registry as R        # noqa: E402

REGISTRY = os.path.join(ROOT, "config", "dataset_provenance.json")
RESTRICTED = os.path.join(ROOT, "config", "restricted_asset_hashes.json")
COLLECTIONS = os.path.join(ROOT, "config", "asset_collections.json")
MODELS = os.path.join(ROOT, "config", "model_training_dependencies.json")
INDEX = os.path.join(ROOT, "outputs", "provenance", "file_index.jsonl")
HASHES = os.path.join(ROOT, "outputs", "provenance", "hashes")
EXTERNAL = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"),
                        "badminton_pro", "external_datasets")
QUARANTINE = os.environ.get("ASSET_QUARANTINE_ROOT", r"E:\badmitnton_quarantine")


def roots():
    return {"repo": ROOT, "external": EXTERNAL}


def summary_lines(summary: dict):
    yield "governed files: %d, %s" % (summary["files"], C.human(summary["bytes"]))
    for status in C.STATUSES:
        s = summary["by_status"].get(status)
        if s:
            kinds = ", ".join("%s %d" % (k, v["files"]) for k, v in sorted(s["by_kind"].items()))
            yield "  %-22s %7d files  %10s  (%s)" % (status, s["files"], C.human(s["bytes"]), kinds)


def tracked_scan() -> dict:
    try:
        out = subprocess.run(["git", "-C", ROOT, "ls-files", "-z"], capture_output=True,
                             check=True, timeout=120).stdout.decode("utf-8", "replace")
    except (OSError, subprocess.SubprocessError) as exc:
        return {"ok": False, "errors": ["git ls-files failed: %s" % exc]}
    restricted = C.load_json(RESTRICTED) or {"by_status": {}}
    bad = {h: s for s, hs in restricted["by_status"].items() for h in hs}
    findings, errors, owner = [], [], []
    for relp in filter(None, out.split("\0")):
        full = os.path.join(ROOT, relp)
        if not os.path.isfile(full):
            continue
        head = C.read_head(full, 300)
        if not C.is_governed(full, head):
            continue
        kind = C.kind_of(full, head)
        sha = C.sha256_file(full)
        entry = {"asset_id": C.asset_id("repo:" + relp), "kind": kind}
        if kind in ("video", "image", "archive", "checkpoint", "lfs_pointer") and (
                sha in bad or kind in ("video", "lfs_pointer", "checkpoint")):
            # footage, frames, containers, weights: never in the repository
            errors.append(dict(entry, why="%s is git-tracked%s" % (
                kind, " (restricted hash: %s)" % bad[sha] if sha in bad else "")))
        elif sha in bad:
            # derived numeric data (feature windows) from restricted sources: kept out of every
            # image by the packaging gate; untracking it is an owner decision (a commit, and a
            # history plan for what is already pushed), so it is reported, not failed
            owner.append(dict(entry, why="derived %s from %s data is git-tracked" % (kind, bad[sha])))
        else:
            findings.append(entry)
    return {"ok": not errors, "errors": errors, "tracked_governed_files": findings,
            "owner_decision_required": owner}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--records-only", action="store_true")
    ap.add_argument("--tracked", action="store_true")
    ap.add_argument("--rehash", action="store_true")
    ap.add_argument("--public-log", action="store_true")
    ap.add_argument("--json-out")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    if a.tracked:
        res = tracked_scan()
        print("git-tracked governed files: %d (errors %d)" % (
            len(res.get("tracked_governed_files", [])), len(res["errors"])))
        for e in res["errors"]:
            print("  ERROR %s %s: %s" % (e["asset_id"], e["kind"], e["why"]))
        for e in res.get("owner_decision_required", []):
            print("  OWNER DECISION %s %s: %s" % (e["asset_id"], e["kind"], e["why"]))
        if a.json_out:
            C.write_json(a.json_out, res)
        return 0 if res["ok"] else 1

    if a.records_only:
        reg = C.load_json(REGISTRY)
        if not reg:
            print("registry missing: config/dataset_provenance.json")
            return 2
        res = R.check_records(reg, C.load_json(RESTRICTED))
        print("registry records: %d per-file assets, %d collections; %s" % (
            len(reg.get("assets") or []), len(reg.get("collections") or []),
            "consistent" if res["ok"] else "%d errors" % len(res["errors"])))
        for e in res["errors"][:50]:
            print("  ERROR", e)
        if a.json_out:
            C.write_json(a.json_out, res)
        return 0 if res["ok"] else 1

    print("indexing (incremental) ...", flush=True)
    counts = I.build_index(roots(), INDEX, rehash=a.rehash, progress=not a.public_log)
    print("index:", json.dumps(counts))
    if a.check:
        reg = C.load_json(REGISTRY)
        if not reg:
            print("registry missing: run without --check first")
            return 2
        assets = R.load_hash_lists(reg, ROOT)
        for asset in assets:
            asset.setdefault("quarantine_status", "NOT_QUARANTINED")
        q = R.quarantine_lookup(QUARANTINE)
        for asset in assets:
            asset["quarantine_status"] = q.get(asset["sha256"] + "|" + asset["relative_path"],
                                               asset.get("quarantine_status"))
        res = R.check_against_disk(reg, assets, INDEX)
        print("missing %d, changed %d, unregistered %d" % (len(res["missing"]), len(res["changed"]),
                                                          len(res["unregistered"])))
        for k in ("missing", "changed", "unregistered"):
            for aid in res[k][:20]:
                print("  %s %s" % (k.upper(), aid))
        if a.json_out:
            C.write_json(a.json_out, res)
        return 0 if res["ok"] else 1

    reg, assets = R.build_registry(ROOT, INDEX, COLLECTIONS, MODELS, HASHES,
                                   quarantine_root=QUARANTINE)
    C.write_json(REGISTRY, reg)
    C.write_json(RESTRICTED, R.restricted_hashes(assets))
    for line in summary_lines(reg["summary"]):
        print(line)
    print("duplicate groups %d (status raised in %d); near-duplicate review signals %d" % (
        reg["duplicate_group_count"], len(reg["duplicate_status_inconsistencies"]),
        len(reg["near_duplicate_signals"])))
    res = R.check_records(reg, C.load_json(RESTRICTED))
    print("registry consistency:", "OK" if res["ok"] else res["errors"][:10])
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
