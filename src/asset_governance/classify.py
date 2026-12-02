"""Evidence-based provenance classification.

Each governed file is matched to a collection in config/asset_collections.json. Its resolver
reads the collection's evidence records and returns a status with the evidence used. A file
name is only ever a join key into a record: if the join fails, the file is UNKNOWN_PROVENANCE.
Nothing here decodes media.
"""
from __future__ import annotations

import csv
import json
import os
import re
from typing import Dict, List, Optional, Tuple

from . import common as C

SEVERITY = ["RESTRICTED_BROADCAST", "RESEARCH_ONLY", "UNKNOWN_PROVENANCE", "NEEDS_LEGAL_REVIEW",
            "LICENSED_DATASET", "FIRST_PARTY_RECORDING", "SYNTHETIC_DEMO"]


def most_restrictive(statuses) -> str:
    present = [s for s in statuses if s in SEVERITY]
    return min(present, key=SEVERITY.index) if present else "UNKNOWN_PROVENANCE"


class Evidence:
    """Lazy loader for the evidence records named in the collections file."""

    def __init__(self, repo_root: str, records: Dict[str, str]):
        self.root = repo_root
        self.records = records
        self._cache: Dict[str, object] = {}

    def path(self, key: str) -> str:
        return os.path.join(self.root, self.records[key])

    def json(self, key: str):
        if key not in self._cache:
            self._cache[key] = C.load_json(self.path(key)) if key in self.records else None
        return self._cache[key]

    # -------------------------------------------------------- hash-keyed rights records
    def hash_records(self) -> Dict[str, List[dict]]:
        """sha256 -> [{record, id, source, rights, quote}] from every hash-keyed record."""
        if "_by_hash" in self._cache:
            return self._cache["_by_hash"]
        out: Dict[str, List[dict]] = {}

        def add(sha, row):
            if sha:
                out.setdefault(sha.lower(), []).append(row)

        reg = self.json("stroke_video_rights") or {}
        for v in reg.get("videos") or []:
            f = v.get("file") or {}
            add(f.get("sha256"), {"record": self.records["stroke_video_rights"],
                                  "id": v.get("video_id"), "source": v.get("source"),
                                  "uploader_channel": v.get("uploader_channel"),
                                  "rights": v.get("rights_state") or v.get("rights_status"),
                                  "quote": v.get("uploader_evidence")})
        inv = self.json("external_validation_inventory") or {}
        for v in inv.get("videos") or []:
            add(v.get("sha256"), {"record": self.records["external_validation_inventory"],
                                  "id": v.get("id"), "source": v.get("source"),
                                  "rights": v.get("rights_status"), "quote": v.get("rights_status")})
        ded = self.json("dedup_registry") or {}
        for g in ded.get("canonical") or []:
            for m in g.get("members") or []:
                add(g.get("video_sha256"), {"record": self.records["dedup_registry"],
                                            "id": m.get("video_id"),
                                            "source": "source_dataset " + str(m.get("source_dataset")),
                                            "rights": None, "path": m.get("path")})
        vid = self.json("video_identity") or {}
        for p, v in (vid.get("videos") or {}).items():
            add(v.get("sha256"), {"record": self.records["video_identity"], "id": p,
                                  "source": "video identity record", "rights": None, "path": p})
        self._cache["_by_hash"] = out
        return out

    def bfmd_rows(self) -> Dict[str, dict]:
        if "_bfmd" not in self._cache:
            rows = {}
            try:
                with open(self.path("bfmd_video_list"), encoding="utf-8") as fh:
                    for r in csv.DictReader(fh):
                        rows[r["match_name"].strip()] = r
            except (OSError, KeyError):
                pass
            self._cache["_bfmd"] = rows
        return self._cache["_bfmd"]


# --------------------------------------------------------------------------- record readers
BROADCAST_WORDS = re.compile(r"\b(BWF|broadcast|TV|stream|Olympic|BFMD)\b", re.I)
NOT_BROADCAST_WORDS = re.compile(r"\b(phone recording|vertical phone)\b", re.I)


def status_from_hash_rows(rows: List[dict]) -> Tuple[Optional[str], List[str]]:
    """Status implied by the hash-keyed records that name this exact file."""
    statuses, ev = [], []
    for r in rows:
        text = " ".join(str(r.get(k) or "") for k in ("source", "rights", "uploader_channel"))
        cite = "%s [%s]: %s" % (r["record"], r.get("id"), (r.get("quote") or text)[:200])
        if (r.get("uploader_channel") or "").strip().upper() == "BWF TV":
            statuses.append("RESTRICTED_BROADCAST")
            ev.append(cite)
        elif str(r.get("rights") or "").upper().startswith("LICENSE_BLOCKED") and \
                BROADCAST_WORDS.search(text):
            statuses.append("RESTRICTED_BROADCAST")
            ev.append(cite)
        elif NOT_BROADCAST_WORDS.search(text):
            statuses.append("UNKNOWN_PROVENANCE")     # a recording with no rights or consent record
            ev.append(cite)
        elif BROADCAST_WORDS.search(text) and r["record"].endswith("inventory.json"):
            statuses.append("RESTRICTED_BROADCAST")   # the record names third-party broadcast footage
            ev.append(cite)
        elif "source_dataset BFMD" in text:
            statuses.append("RESTRICTED_BROADCAST")
            ev.append(cite)
        elif r.get("rights"):
            statuses.append("UNKNOWN_PROVENANCE")
            ev.append(cite)
        else:
            ev.append(cite)                           # identity only: corroborates the hash
    return (most_restrictive(statuses) if statuses else None), ev


def resolve(collection: dict, row: dict, abs_path: str, evidence: Evidence,
            ctx: dict) -> Tuple[str, List[str], dict]:
    """(status, evidence lines, extra fields) for one indexed file."""
    resolver = collection.get("resolver")
    default = collection.get("default_status", "UNKNOWN_PROVENANCE")
    extra: dict = {}
    sha = row["sha256"]
    by_hash = evidence.hash_records().get(sha, [])

    if resolver == "bfmd_video_list":
        stem = os.path.splitext(os.path.basename(row["path"]))[0].strip()
        rec = evidence.bfmd_rows().get(stem)
        if not rec:
            return "UNKNOWN_PROVENANCE", ["no row in Badminton_video_list.csv for this file"], extra
        extra["original_source_url"] = rec.get("youtube_url")
        ev = ["%s: channel=%r, url=%s, title=%r" % (evidence.records["bfmd_video_list"],
                                                   rec.get("channel"), rec.get("youtube_url"),
                                                   rec.get("title"))]
        hashed = [r for r in by_hash if r["record"].endswith("video_dedup_registry.json")]
        if hashed:
            ev.append("SHA-256 matches %s [%s]" % (hashed[0]["record"], hashed[0]["id"]))
        else:
            extra["hash_unconfirmed"] = True
            ev.append("SHA-256 not found in any earlier hash record (first hash taken now)")
        if (rec.get("channel") or "").strip().upper() == "BWF TV":
            return "RESTRICTED_BROADCAST", ev, extra
        return "NEEDS_LEGAL_REVIEW", ev, extra

    if resolver == "ytdlp_download":
        folder = os.path.dirname(abs_path)
        info = C.load_json(os.path.join(folder, "source.info.json"), {}) or {}
        meta = C.load_json(os.path.join(folder, "download_metadata.json"), {}) or {}
        chk = C.load_json(os.path.join(folder, "checksum.json"), {}) or {}
        recorded = (chk.get("sha256") or meta.get("sha256") or "").lower()
        channel = info.get("channel") or info.get("uploader") or ""
        extra["original_source_url"] = meta.get("source_url") or info.get("webpage_url")
        ev = ["yt-dlp source.info.json: channel=%r uploader=%r" % (info.get("channel"),
                                                                  info.get("uploader")),
              "download_metadata.json: rights_status=%s" % meta.get("rights_status")]
        if not recorded:
            extra["hash_unconfirmed"] = True
            if channel.strip().upper() == "BWF TV":
                # e.g. an unfinished download (.part): the bytes cannot be checked against a
                # recorded hash, but the record names the broadcaster, so the stricter status holds
                return "RESTRICTED_BROADCAST", ev + ["no recorded checksum (incomplete download); "
                                                     "channel recorded by yt-dlp"], extra
            return "UNKNOWN_PROVENANCE", ev + ["no recorded checksum"], extra
        if recorded != sha:
            extra["changed_since_download"] = True
            return "UNKNOWN_PROVENANCE", ev + ["SHA-256 differs from checksum.json %s" % recorded], extra
        ev.append("SHA-256 matches checksum.json recorded at download")
        rights = str(meta.get("rights_status") or "")
        if channel.strip().upper() == "BWF TV" or (rights == "LICENSE_BLOCKED" and "BWF" in str(
                meta.get("license_reference", "")) and "BWF" in channel.upper()):
            return "RESTRICTED_BROADCAST", ev, extra
        if rights.startswith("NEEDS_HUMAN"):
            return "NEEDS_LEGAL_REVIEW", ev, extra
        if rights == "LICENSE_BLOCKED":
            return "RESTRICTED_BROADCAST", ev, extra
        return "UNKNOWN_PROVENANCE", ev, extra

    if resolver == "hash_records":
        status, ev = status_from_hash_rows(by_hash)
        if status:
            return status, ev, extra
        if row["kind"] in ("video",) and collection["id"] in ("dashboard-uploads",
                                                              "external-validation-footage"):
            return "UNKNOWN_PROVENANCE", ev + ["no rights record names this file's SHA-256"], extra
        dse = collection.get("default_status_evidence")
        return default, ev + ([dse] if dse else []), extra

    if resolver == "roboflow":
        ds = {d["id"]: d for d in (evidence.json("dataset_attributions") or {}).get("datasets", [])}
        d = ds.get(collection["roboflow_id"])
        if not d:
            return "UNKNOWN_PROVENANCE", ["no dataset_attributions record"], extra
        extra.update(dataset_id=d["id"], licence=d.get("licence"), source=d.get("creator_or_publisher"),
                     source_url=d.get("source_url"), content_rights_status=d.get("third_party_content_status"),
                     licence_status=d.get("licence_status"))
        ev = ["config/dataset_attributions.json %s: licence %s (%s); third-party content %s" % (
            d["id"], d.get("licence"), d.get("licence_status"), d.get("third_party_content_status"))]
        return ("LICENSED_DATASET" if d.get("licence_status") == "VERIFIED" else "NEEDS_LEGAL_REVIEW"), ev, extra

    if resolver == "model_dependencies":
        model = ctx["model_for_path"](row["path"])
        if not model:
            return "UNKNOWN_PROVENANCE", ["matches no model in config/model_training_dependencies.json"], extra
        extra["model_id"] = model["id"]
        extra["commercial_usage_record"] = model.get("commercial_use")
        ev = ["config/model_training_dependencies.json %s: commercial_use %s; training data %s" % (
            model["id"], model.get("commercial_use"), ", ".join(model.get("training_data") or []))]
        if model.get("commercial_use") == "COMMERCIAL_USE_BLOCKED":
            return "RESEARCH_ONLY", ev, extra
        if model.get("commercial_use") == "APPROVED":
            return "LICENSED_DATASET", ev, extra
        return "NEEDS_LEGAL_REVIEW", ev, extra

    dse = collection.get("default_status_evidence")
    return default, ([dse] if dse else []) + ["collection default (%s)" % collection["id"]], extra


def match_collection(collections: List[dict], fallback: dict, root_label: str, relp: str,
                     kind: str) -> dict:
    for c in collections:
        if c.get("root", "repo") != root_label:
            continue
        if c.get("kinds") and kind not in c["kinds"]:
            continue
        if any(relp.startswith(p) for p in c.get("prefixes", [])):
            return c
    return fallback


def model_index(model_file: str):
    data = C.load_json(model_file, {}) or {}
    models = data.get("models") or []

    def model_for_path(relp: str):
        for m in models:
            if relp in (m.get("checkpoint_paths") or []):
                return m
        best, best_len = None, -1
        for m in models:
            for prefix in m.get("related_checkpoints") or []:
                if relp.startswith(prefix) and len(prefix) > best_len:
                    best, best_len = m, len(prefix)
        return best
    return models, model_for_path
