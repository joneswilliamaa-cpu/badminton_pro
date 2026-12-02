"""The asset provenance registry (config/dataset_provenance.json) and its checks.

build_registry() classifies every file in the index. Duplicates (same SHA-256) share the most
restrictive status of the group: a copy never relaxes a restriction. Near-duplicate signals are
recorded for review only and never change a status.

check_against_disk() reports missing, changed and unregistered files.
check_records() validates the registry on its own (CI, where the footage is absent).
"""
from __future__ import annotations

import collections
import datetime as _dt
import json
import os
import re
from typing import Dict, List, Optional, Tuple

from . import classify as K
from . import common as C
from .index import load_index

REGISTRY_SCHEMA = "asset_provenance_registry/1"
PER_FILE_KINDS = {"video", "archive", "checkpoint", "feature", "lfs_pointer", "other"}
YOUTUBE_ID = re.compile(r"(?:v=|youtu\.be/|^yt_)([A-Za-z0-9_-]{11})")


def _commercial(status: str) -> str:
    return "BLOCKED" if status in ("RESTRICTED_BROADCAST", "RESEARCH_ONLY") else "NOT_APPROVED"


def near_duplicate_signals(assets: List[dict], evidence: K.Evidence) -> List[dict]:
    """Review signals only. Never proof of identical content or identical rights."""
    signals = []
    by_ytid: Dict[str, List[dict]] = collections.defaultdict(list)
    for a in assets:
        if a["kind"] != "video":
            continue
        for text in (a.get("original_source_url") or "", os.path.basename(
                os.path.dirname(a["relative_path"]))):
            m = YOUTUBE_ID.search(text)
            if m:
                by_ytid[m.group(1)].append(a)
                break
    for ytid, group in by_ytid.items():
        shas = {g["sha256"] for g in group}
        if len(group) > 1 and len(shas) > 1:
            signals.append({"signal": "SAME_UPSTREAM_SOURCE_ID", "upstream_id": "youtube:" + ytid,
                            "assets": [g["asset_id"] for g in group], "status": "REVIEW",
                            "note": "same published source, different bytes"})
    vid = evidence.json("video_identity") or {}
    path_to_id = {a["relative_path"]: a["asset_id"] for a in assets}
    for pair in vid.get("same_broadcast_pairs") or []:
        paths = [v for k, v in pair.items() if k != "match" and isinstance(v, str)]
        ids = [path_to_id.get(p) for p in paths]
        signals.append({"signal": "SAME_BROADCAST_RECORDED", "match": pair.get("match"),
                        "assets": [i for i in ids if i], "status": "REVIEW",
                        "source_record": evidence.records.get("video_identity")})
    ded = evidence.json("dedup_registry") or {}
    for cand in ded.get("near_duplicate_candidates") or []:
        signals.append({"signal": "SAME_FRAME_COUNT_AND_FPS", "a": cand.get("a"), "b": cand.get("b"),
                        "status": "REVIEW", "source_record": evidence.records.get("dedup_registry"),
                        "evidence": cand.get("evidence")})
    return signals


def perceptual_image_hash(path: str, size: int = 8) -> Optional[int]:
    """Average hash of an image, for near-duplicate REVIEW only. Requires Pillow; returns None
    without it. Never used to transfer or infer rights."""
    try:
        from PIL import Image
    except ImportError:
        return None
    with Image.open(path) as im:
        small = im.convert("L").resize((size, size))
        px = list(small.tobytes())
    mean = sum(px) / len(px)
    bits = 0
    for p in px:
        bits = (bits << 1) | (1 if p >= mean else 0)
    return bits


def image_near_duplicates(paths: List[str], max_distance: int = 4) -> List[Tuple[str, str, int]]:
    hashes = [(p, perceptual_image_hash(p)) for p in paths]
    hashes = [(p, h) for p, h in hashes if h is not None]
    out = []
    for i in range(len(hashes)):
        for j in range(i + 1, len(hashes)):
            d = bin(hashes[i][1] ^ hashes[j][1]).count("1")
            if d <= max_distance:
                out.append((hashes[i][0], hashes[j][0], d))
    return out


def build_registry(repo_root: str, index_path: str, collections_file: str, model_file: str,
                   hashes_dir: str, quarantine_root: Optional[str] = None) -> dict:
    spec = C.load_json(collections_file)
    if not spec:
        raise SystemExit("collections file missing or invalid: %s" % collections_file)
    evidence = K.Evidence(repo_root, spec["evidence_records"])
    models, model_for_path = K.model_index(model_file)
    ctx = {"model_for_path": model_for_path}
    collections_ = spec["collections"]
    fallback = dict(spec["fallback"])
    index = load_index(index_path)
    qstatus = quarantine_lookup(quarantine_root) if quarantine_root else {}

    assets, symlinks = [], []
    per_collection: Dict[str, dict] = {}
    hash_lists: Dict[str, List[str]] = collections.defaultdict(list)
    for key, row in sorted(index.items()):
        if row.get("symlink"):
            symlinks.append({"path": row["path"], "root": row["root"], "target": row["target"],
                             "rights_status": "UNKNOWN_PROVENANCE"})
            continue
        root_label = row["root"]
        base = repo_root if root_label == "repo" else os.path.join(
            os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "badminton_pro",
            "external_datasets")
        abs_path = os.path.join(base, row["path"])
        col = K.match_collection(collections_, fallback, root_label, row["path"], row["kind"])
        status, ev, extra = K.resolve(col, row, abs_path, evidence, ctx)
        cid = col["id"]
        rec = {
            "asset_id": C.asset_id("%s:%s" % (root_label, row["path"])),
            "relative_path": row["path"],
            "storage_root": root_label,
            "sha256": row["sha256"],
            "size_bytes": row["size"],
            "modified_ns": row["mtime_ns"],
            "kind": row["kind"],
            "media_type": C.media_type(row["path"], row["kind"]),
            "collection_id": cid,
            "layer": col.get("layer"),
            "source": extra.get("source") or col.get("source"),
            "original_source_url": extra.get("original_source_url") or extra.get("source_url")
            or col.get("source_url"),
            "dataset_id": extra.get("dataset_id") or col.get("dataset_id"),
            "licence": extra.get("licence") or col.get("licence"),
            "rights_status": status,
            "status_evidence": ev,
            "content_rights_status": extra.get("content_rights_status"),
            "usage_permissions": [],
            "intended_use": col.get("intended_use"),
            "training_dependency": col.get("training_dependency") or [],
            "training_usage": "NOT_APPROVED",
            "commercial_usage": _commercial(status),
            "quarantine_status": qstatus.get(row["sha256"] + "|" + row["path"], "NOT_QUARANTINED"),
        }
        for flag in ("hash_unconfirmed", "changed_since_download", "model_id"):
            if flag in extra:
                rec[flag] = extra[flag]
        assets.append(rec)
        hash_lists[cid].append([row["sha256"], status, row["path"], rec])
        pc = per_collection.setdefault(cid, {"collection_id": cid, "storage_root": root_label,
                                             "layer": col.get("layer"),
                                             "dataset_id": rec["dataset_id"],
                                             "source": rec["source"], "licence": rec["licence"],
                                             "files": 0, "bytes": 0, "by_kind": {},
                                             "by_status": {}, "pairs": []})
        pc["files"] += 1
        pc["bytes"] += row["size"]
        pc["by_kind"][row["kind"]] = pc["by_kind"].get(row["kind"], 0) + 1
        pc["by_status"][status] = pc["by_status"].get(status, 0) + 1
        if extra.get("content_rights_status"):
            pc["content_rights_status"] = extra["content_rights_status"]
        pc["pairs"].append((row["path"], row["sha256"]))

    # duplicates: one SHA-256, many paths -> most restrictive status for all
    groups: Dict[str, List[dict]] = collections.defaultdict(list)
    for a in assets:
        groups[a["sha256"]].append(a)
    duplicate_groups, inconsistencies = [], []
    for sha, members in groups.items():
        if len(members) < 2:
            continue
        statuses = {m["rights_status"] for m in members}
        strict = K.most_restrictive(statuses)
        duplicate_groups.append({"sha256": sha, "assets": [m["asset_id"] for m in members],
                                 "status": strict})
        if len(statuses) > 1:
            inconsistencies.append({"sha256": sha, "statuses": sorted(statuses),
                                    "resolved_to": strict,
                                    "assets": [m["asset_id"] for m in members]})
            for m in members:
                if m["rights_status"] != strict:
                    m["status_evidence"].append(
                        "raised from %s to %s: identical bytes elsewhere carry %s" %
                        (m["rights_status"], strict, strict))
                    m["rights_status"] = strict
                    m["commercial_usage"] = _commercial(strict)
        for m in members:
            m["duplicate_group"] = sha

    os.makedirs(hashes_dir, exist_ok=True)
    collections_out = []
    for cid, pc in sorted(per_collection.items()):
        path = os.path.join(hashes_dir, "%s.sha256" % cid)
        # one line per file: sha256, final status (after duplicate raising), size, path
        lines = sorted("%s  %s  %d  %s" % (sha, r["rights_status"], r["size_bytes"], p)
                       for sha, _s, p, r in hash_lists[cid])
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write("\n".join(lines) + "\n")
        pc["aggregate_sha256"] = C.aggregate_hash(pc.pop("pairs"))
        pc["hash_list"] = C.rel(path, repo_root)
        collections_out.append(pc)

    summary = summarise(assets)
    signals = near_duplicate_signals(assets, evidence)
    # the full duplicate list (mostly training-export copies of dataset images) stays local;
    # the committed registry keeps the groups that involve per-file assets
    C.write_json(os.path.join(hashes_dir, "..", "duplicate_groups.json"),
                 {"groups": duplicate_groups})
    per_file_ids = {a["asset_id"] for a in assets if a["kind"] in PER_FILE_KINDS}
    committed_groups = [g for g in duplicate_groups if per_file_ids.intersection(g["assets"])]
    # per-file records for footage, containers, caches and weights; compressed JSON records
    # (perception and research caches, ~12,600 files) stay in the hash lists only
    per_file = [a for a in assets if a["kind"] in PER_FILE_KINDS and not (
        a["kind"] == "archive" and a["relative_path"].lower().endswith((".jsonl.gz", ".json.gz")))]
    return {
        "schema": REGISTRY_SCHEMA,
        "generated_at": _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds"),
        "generated_by": "scripts/scan_dataset_provenance.py",
        "statuses": list(C.STATUSES),
        "rules": "Status comes from the evidence records in config/asset_collections.json. "
                 "No status is inferred from a file name alone, unknown files are "
                 "UNKNOWN_PROVENANCE, identical bytes share the most restrictive status, and "
                 "near-duplicate signals are review prompts that never change a status. "
                 "usage_permissions is empty for every asset: no permission is recorded "
                 "anywhere in this repository.",
        "roots": {"repo": "repository root", "external": "%LOCALAPPDATA%/badminton_pro/external_datasets"},
        "summary": summary,
        "collections": collections_out,
        "assets": per_file,
        "image_assets_note": "Images are summarised per collection; their per-file SHA-256 "
                             "lists are in the hash_list files. Quarantined images are listed "
                             "per file in the quarantine manifests.",
        "duplicate_group_count": len(duplicate_groups),
        "duplicate_groups_note": "Groups of identical bytes. Listed here when they involve a "
                                 "per-file asset; all groups: outputs/provenance/duplicate_groups.json.",
        "duplicate_groups": committed_groups,
        "duplicate_status_inconsistencies": inconsistencies,
        "near_duplicate_signals": signals,
        "symlinks": symlinks,
    }, assets


def summarise(assets: List[dict]) -> dict:
    by_status: Dict[str, dict] = {}
    for a in assets:
        s = by_status.setdefault(a["rights_status"], {"files": 0, "bytes": 0, "by_kind": {}})
        s["files"] += 1
        s["bytes"] += a["size_bytes"]
        k = s["by_kind"].setdefault(a["kind"], {"files": 0, "bytes": 0})
        k["files"] += 1
        k["bytes"] += a["size_bytes"]
    return {"files": len(assets), "bytes": sum(a["size_bytes"] for a in assets),
            "by_status": by_status}


def restricted_hashes(assets: List[dict]) -> dict:
    """SHA-256 of every media file that may not be packaged. No file names."""
    out: Dict[str, set] = collections.defaultdict(set)
    high_risk = {"RESTRICTED_BROADCAST", "RESEARCH_ONLY", "UNKNOWN_PROVENANCE"}
    for a in assets:
        if a["kind"] not in ("video", "image", "archive", "feature", "checkpoint"):
            continue
        # every kind for the high-risk statuses; for the rest (dataset images under review or
        # licensed) the kind rule already bars images from a package, so only non-images are
        # listed, which keeps the committed list small
        if a["rights_status"] in high_risk or (
                a["rights_status"] in C.NOT_PACKAGEABLE and a["kind"] != "image"):
            out[a["rights_status"]].add(a["sha256"])
    return {"schema": "restricted_asset_hashes/1",
            "purpose": "SHA-256 of media, archives, feature caches and checkpoints that may not "
                       "enter a production image or a commercial package. Hashes only: no file "
                       "names, so it is safe in public CI logs and artifacts.",
            "by_status": {k: sorted(v) for k, v in sorted(out.items())},
            "count": sum(len(v) for v in out.values())}


def quarantine_lookup(qroot: str) -> Dict[str, str]:
    out = {}
    for bucket in ("restricted_broadcast", "unknown_provenance"):
        m = C.load_json(os.path.join(qroot, bucket, "manifest.json"), {}) or {}
        for f in m.get("files") or []:
            state = "ORIGINAL_REMOVED" if f.get("original_removed") else (
                "COPIED_VERIFIED" if f.get("verified") else "COPY_UNVERIFIED")
            out[f["sha256"] + "|" + f["original_relative_path"]] = state
    return out


# ------------------------------------------------------------------------------ checks
def check_against_disk(registry: dict, assets: List[dict], index_path: str) -> dict:
    """Compare a fresh index with the registry's records."""
    index = load_index(index_path)
    now = {(r["root"], r["path"]): r for r in index.values() if not r.get("symlink")}
    missing, changed, new = [], [], []
    known = set()
    for a in assets:
        key = (a["storage_root"], a["relative_path"])
        known.add(key)
        cur = now.get(key)
        if cur is None:
            if a.get("quarantine_status") != "ORIGINAL_REMOVED":
                missing.append(a["asset_id"])
        elif cur["sha256"] != a["sha256"]:
            changed.append(a["asset_id"])
    for key in now:
        if key not in known:
            new.append(C.asset_id("%s:%s" % key))
    return {"missing": missing, "changed": changed, "unregistered": new,
            "ok": not (missing or changed or new)}


def load_hash_lists(registry: dict, repo_root: str) -> List[dict]:
    """Rebuild the per-file view (images included) from the registry and its hash lists."""
    per_file = {(a["storage_root"], a["relative_path"]): a for a in registry.get("assets") or []}
    out = list(per_file.values())
    for col in registry.get("collections") or []:
        path = os.path.join(repo_root, col["hash_list"])
        if not os.path.isfile(path):
            continue
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                line = line.rstrip("\n")
                if not line:
                    continue
                sha, status, size, relp = line.split("  ", 3)
                root = col.get("storage_root") or "repo"
                if (root, relp) in per_file:
                    continue
                out.append({"asset_id": C.asset_id("%s:%s" % (root, relp)), "relative_path": relp,
                            "storage_root": root, "sha256": sha,
                            "kind": C.kind_of(relp, b""), "collection_id": col["collection_id"],
                            "rights_status": status, "size_bytes": int(size),
                            "quarantine_status": "NOT_QUARANTINED"})
    return out


def check_records(registry: dict, restricted: Optional[dict] = None,
                  quarantine_manifests: Optional[List[dict]] = None) -> dict:
    """Internal consistency of the registry; needs no footage on disk."""
    errors = []
    if registry.get("schema") != REGISTRY_SCHEMA:
        errors.append("registry schema is %r" % registry.get("schema"))
    seen_ids = set()
    for a in registry.get("assets") or []:
        if a.get("rights_status") not in C.STATUSES:
            errors.append("%s: invalid rights_status %r" % (a.get("asset_id"), a.get("rights_status")))
        if not re.fullmatch(r"[0-9a-f]{64}", str(a.get("sha256"))):
            errors.append("%s: invalid sha256" % a.get("asset_id"))
        if a.get("usage_permissions"):
            errors.append("%s: usage_permissions recorded without a permission record" % a["asset_id"])
        if a.get("rights_status") in ("RESTRICTED_BROADCAST", "RESEARCH_ONLY") and \
                a.get("commercial_usage") != "BLOCKED":
            errors.append("%s: restricted asset not commercially BLOCKED" % a["asset_id"])
        if a.get("training_usage") not in ("NOT_APPROVED",):
            errors.append("%s: training_usage %r without an approval record" % (
                a["asset_id"], a.get("training_usage")))
        if a["asset_id"] in seen_ids:
            errors.append("%s: duplicate asset_id" % a["asset_id"])
        seen_ids.add(a["asset_id"])
    for inc in registry.get("duplicate_status_inconsistencies") or []:
        pass  # resolved conservatively at build time; reported, not an error
    if restricted is not None:
        listed = set(h for v in restricted.get("by_status", {}).values() for h in v)
        for a in registry.get("assets") or []:
            if a["kind"] in ("video", "archive", "feature", "checkpoint") and \
                    a["rights_status"] in C.NOT_PACKAGEABLE and a["sha256"] not in listed:
                errors.append("%s: not-packageable asset missing from the restricted hash list"
                              % a["asset_id"])
    if quarantine_manifests:
        by_hash = collections.defaultdict(set)
        for a in registry.get("assets") or []:
            by_hash[a["sha256"]].add(a["rights_status"])
        for m in quarantine_manifests:
            for f in m.get("files") or []:
                st = by_hash.get(f["sha256"])
                if st and not (st & set(C.QUARANTINE_STATUSES)):
                    errors.append("quarantined %s has registry status %s" % (
                        f.get("asset_id"), sorted(st)))
    return {"ok": not errors, "errors": errors}
