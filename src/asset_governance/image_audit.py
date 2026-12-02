"""Audit a built image (a `docker save` tarball) for restricted media.

The layers are applied in order, honouring whiteouts, to get the image's final filesystem.
Then:
  - no video anywhere in the image
  - no file anywhere whose SHA-256 is in the restricted hash list
  - no model checkpoint anywhere unless approved by hash
  - under the app root: no image, archive, feature cache or LFS pointer, and every file must
    match the packaging manifest (no extra, none missing, same SHA-256)
  - the packaging manifest must be present
Archives outside the app root (inside installed packages) are listed for review.

The required counts (each must be 0, or the image fails):
  restricted_media_files          videos anywhere, and media/archives whose hash is restricted
  restricted_media_hashes         any file whose sha256 is in the restricted list
  unknown_provenance_media_files  unapproved media under /app, and UNKNOWN_PROVENANCE hashes anywhere
  unapproved_checkpoints          checkpoints not approved by hash
  research_only_code_files        /app files matching the allowlist's research-only patterns
  private_rights_records          the allowlist's private records, or private local paths in /app data
  credentials                     credential patterns in /app text files or in the image environment
With require_config, the image configuration is checked too: a non-root user, the declared
port, a health check, commercial_production mode and the runtime model guard on PYTHONPATH.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import posixpath
import tarfile
from typing import Dict, Optional

from . import common as C
from . import docker_context as D

APP_ROOT = "app"
MANIFEST = "app/packaging/PACKAGING_MANIFEST.json"
STRICT_KINDS_IN_APP = {"image", "archive", "feature", "lfs_pointer", "video", "checkpoint"}


def _layers(image_tar: tarfile.TarFile):
    try:
        manifest = json.load(image_tar.extractfile("manifest.json"))
    except KeyError:
        raise ValueError("not a docker-save archive: manifest.json missing")
    if not manifest:
        raise ValueError("empty image manifest")
    for layer in manifest[0]["Layers"]:
        member = image_tar.getmember(layer)
        yield layer, image_tar.extractfile(member)


def flatten(image_path: str) -> Dict[str, dict]:
    """path -> {sha256, size, head, layer} for every regular file in the final filesystem."""
    files: Dict[str, dict] = {}
    with tarfile.open(image_path) as outer:
        for layer_name, fobj in _layers(outer):
            data = fobj.read()
            mode = "r:gz" if data[:2] == b"\x1f\x8b" else "r:"
            with tarfile.open(fileobj=io.BytesIO(data), mode=mode) as layer:
                for m in layer.getmembers():
                    name = posixpath.normpath(m.name.lstrip("./"))
                    base = posixpath.basename(name)
                    parent = posixpath.dirname(name)
                    if base == ".wh..wh..opq":
                        for k in [k for k in files if k.startswith(parent + "/")]:
                            del files[k]
                        continue
                    if base.startswith(".wh."):
                        target = posixpath.join(parent, base[4:])
                        for k in [k for k in files if k == target or k.startswith(target + "/")]:
                            del files[k]
                        continue
                    if m.issym() or m.islnk():
                        files[name] = {"link": m.linkname, "layer": layer_name, "size": 0}
                        continue
                    if not m.isfile():
                        continue
                    h = hashlib.sha256()
                    ex = layer.extractfile(m)
                    head = b""
                    while True:
                        block = ex.read(C.CHUNK)
                        if not block:
                            break
                        if len(head) < 300:
                            head += block[:300 - len(head)]
                        h.update(block)
                    files[name] = {"sha256": h.hexdigest(), "size": m.size, "head": head,
                                   "layer": layer_name}
    return files


MEDIA_KINDS = {"video", "image", "archive"}
TEXT_EXT = {".py", ".json", ".yaml", ".yml", ".toml", ".md", ".txt", ".cfg", ".ini", ".env", ".sh",
            ".csv", ".html", ".js", ".css"}
SECRET_ENV = ("TOKEN", "SECRET", "PASSWORD", "API_KEY", "ACCESS_KEY", "PRIVATE_KEY")


def image_config(image_path: str) -> Optional[dict]:
    """The image configuration JSON (docker save: manifest.json -> Config)."""
    try:
        with tarfile.open(image_path) as outer:
            manifest = json.load(outer.extractfile("manifest.json"))
            name = manifest[0].get("Config")
            if not name:
                return None
            return json.load(outer.extractfile(name))
    except (KeyError, ValueError, tarfile.TarError, TypeError, AttributeError):
        return None


def config_checks(cfg: Optional[dict], expected_port: str = "8502/tcp") -> list:
    if not isinstance(cfg, dict):
        return ["image configuration missing or unreadable"]
    c = cfg.get("config") or cfg.get("Config") or {}
    errs = []
    user = str(c.get("User") or "")
    if user in ("", "root", "0", "0:0"):
        errs.append("image runs as root (User %r)" % user)
    if expected_port not in (c.get("ExposedPorts") or {}):
        errs.append("port %s not exposed" % expected_port)
    hc = c.get("Healthcheck") or {}
    if not hc.get("Test") or hc.get("Test") == ["NONE"]:
        errs.append("no health check")
    env = dict(e.split("=", 1) for e in (c.get("Env") or []) if "=" in e)
    if env.get("BADMINTON_DEPLOYMENT_MODE") != "commercial_production":
        errs.append("BADMINTON_DEPLOYMENT_MODE is not commercial_production")
    if "runtime_guard" not in env.get("PYTHONPATH", ""):
        errs.append("the runtime model guard is not on PYTHONPATH")
    return errs


def audit(image_path: str, restricted_path: str, allowlist_path: Optional[str] = None,
          app_root: str = APP_ROOT, require_config: bool = False) -> dict:
    errors, review = [], []
    restricted = C.load_json(restricted_path) or {}
    if "by_status" not in restricted:
        return {"ok": False, "errors": ["restricted hash list missing: %s" % restricted_path]}
    bad = {h: s for s, hs in restricted["by_status"].items() for h in hs}
    unknown_hashes = set(restricted["by_status"].get("UNKNOWN_PROVENANCE") or [])
    restricted_media_hashes = set(restricted["by_status"].get("RESTRICTED_BROADCAST") or []) | \
        set(restricted["by_status"].get("RESEARCH_ONLY") or [])
    allow = C.load_json(allowlist_path) if allowlist_path else {}
    approved = {a["sha256"] for a in (allow or {}).get("approved_assets") or []}
    approved_ckpt = {a["sha256"] for a in (allow or {}).get("approved_checkpoints") or []}
    try:
        files = flatten(image_path)
    except (ValueError, tarfile.TarError, KeyError) as exc:
        return {"ok": False, "errors": ["cannot read image: %s" % exc]}
    counts = {"files": 0, "app_files": 0, "videos": 0, "restricted_hash_hits": 0,
              "checkpoints": 0, "archives_outside_app": 0,
              "restricted_media_files": 0, "restricted_media_hashes": 0,
              "unknown_provenance_media_files": 0, "unapproved_checkpoints": 0,
              "research_only_code_files": 0, "private_rights_records": 0, "credentials": 0}
    research_patterns = ((allow or {}).get("runtime_source") or {}).get("research_only_patterns") or []
    private = {app_root + "/" + r for r in (allow or {}).get("private_records") or []}
    texts = _read_files(image_path, {p for p, f in files.items() if "link" not in f
                                     and (p.startswith(app_root + "/"))
                                     and os.path.splitext(p)[1].lower() in TEXT_EXT
                                     and f["size"] < 5_000_000})
    manifest_entry = files.get(MANIFEST.replace("app/", app_root + "/", 1))
    manifest = None
    if manifest_entry is None:
        errors.append("packaging manifest missing from the image (%s)" % MANIFEST)
    for path, f in files.items():
        if "link" in f:
            continue
        counts["files"] += 1
        kind = C.kind_of(path, f["head"])
        in_app = path == app_root or path.startswith(app_root + "/")
        if kind == "video" or (kind in MEDIA_KINDS and f["sha256"] in restricted_media_hashes):
            counts["restricted_media_files"] += 1
        if f["sha256"] in unknown_hashes or (in_app and kind in {"video", "image"}
                                             and f["sha256"] not in approved):
            counts["unknown_provenance_media_files"] += 1
            errors.append("unknown-provenance media in image: %s" % (path if in_app else "[outside app]"))
        if in_app:
            rel = path[len(app_root) + 1:]
            if any(D._glob_match(rel, r) for r in research_patterns):
                counts["research_only_code_files"] += 1
                errors.append("research-only code in image: %s" % path)
            ext = os.path.splitext(path)[1].lower()
            if path in private:
                counts["private_rights_records"] += 1
                errors.append("private rights record in image: %s" % path)
            elif ext in TEXT_EXT and f["size"] < 5_000_000:
                text = (texts.get(path) or b"").decode("utf-8", "replace")
                if ext in D.DATA_EXT and D.PRIVATE_PATH.search(text):
                    counts["private_rights_records"] += 1
                    errors.append("private local path in an image data file: %s" % path)
                if any(rx.search(text) for rx in D.CREDENTIAL_PATTERNS):
                    counts["credentials"] += 1
                    errors.append("credential pattern in image file: %s" % path)
        if f["sha256"] in bad:
            counts["restricted_hash_hits"] += 1
            errors.append("restricted asset (%s) in image: layer %s" % (bad[f["sha256"]],
                                                                       f["layer"][:16]))
        if kind == "video":
            counts["videos"] += 1
            errors.append("video file in image: %s" % (path if in_app else "[outside app]"))
        if kind == "checkpoint" and f["sha256"] not in approved_ckpt:
            ext = os.path.splitext(path)[1].lower()
            if ext in C.CHECKPOINT_EXT - {".bin", ".pkl"} or in_app:
                counts["checkpoints"] += 1
                errors.append("unapproved checkpoint in image: %s" % path)
        if in_app:
            counts["app_files"] += 1
            if kind in STRICT_KINDS_IN_APP and f["sha256"] not in approved and \
                    path != MANIFEST:
                errors.append("prohibited %s under /%s: %s" % (kind, app_root, path))
        elif kind == "archive":
            counts["archives_outside_app"] += 1
            if len(review) < 200:
                review.append(path)
    counts["restricted_media_hashes"] = counts["restricted_hash_hits"]
    counts["unapproved_checkpoints"] = counts["checkpoints"]
    cfg = image_config(image_path)
    cfg_errors = []
    if cfg is not None:
        env = ((cfg.get("config") or cfg.get("Config") or {}).get("Env") or [])
        for e in env:
            k, _, v = e.partition("=")
            if v and (any(t in k.upper() for t in SECRET_ENV) or
                      any(rx.search(e) for rx in D.CREDENTIAL_PATTERNS)):
                counts["credentials"] += 1
                errors.append("credential-like variable in the image environment: %s" % k)
    if require_config:
        cfg_errors = config_checks(cfg)
        errors.extend(cfg_errors)
    # the app tree must equal the packaging manifest
    if manifest_entry is not None:
        manifest = _read_member(image_path, MANIFEST)
        if manifest is None or manifest.get("schema") != "packaging_manifest/1":
            errors.append("packaging manifest unreadable or wrong schema")
        else:
            want = {app_root + "/" + e["path"]: e["sha256"] for e in manifest["files"]}
            for path, f in files.items():
                if "link" in f or not path.startswith(app_root + "/") or path == MANIFEST:
                    continue
                if path not in want:
                    errors.append("file under /%s not in the packaging manifest: %s" % (app_root, path))
                elif want[path] != f["sha256"]:
                    errors.append("file differs from the packaging manifest: %s" % path)
            for path in want:
                if path not in files:
                    errors.append("manifest file missing from the image: %s" % path)
            if not manifest.get("validation_ok"):
                errors.append("the image was built from a manifest whose validation failed")
    required = {k: counts[k] for k in ("restricted_media_files", "restricted_media_hashes",
                                         "unknown_provenance_media_files", "unapproved_checkpoints",
                                         "research_only_code_files", "private_rights_records",
                                         "credentials")}
    c = (cfg or {}).get("config") or (cfg or {}).get("Config") or {}
    return {"ok": not errors, "errors": errors, "counts": counts, "required_counts": required,
            "required_counts_all_zero": not any(required.values()),
            "config": {"present": cfg is not None, "user": c.get("User"),
                       "exposed_ports": sorted((c.get("ExposedPorts") or {}).keys()),
                       "healthcheck": (c.get("Healthcheck") or {}).get("Test"),
                       "env_mode": next((e.split("=", 1)[1] for e in (c.get("Env") or [])
                                         if e.startswith("BADMINTON_DEPLOYMENT_MODE=")), None),
                       "checked": require_config, "errors": cfg_errors},
            "archives_outside_app_for_review": review,
            "manifest_files": len(manifest["files"]) if manifest else None}


def _read_files(image_path: str, wanted: set) -> Dict[str, bytes]:
    """Contents of these paths in the final filesystem (the last layer that has each)."""
    found: Dict[str, bytes] = {}
    if not wanted:
        return found
    with tarfile.open(image_path) as outer:
        for _name, fobj in _layers(outer):
            data = fobj.read()
            mode = "r:gz" if data[:2] == b"\x1f\x8b" else "r:"
            with tarfile.open(fileobj=io.BytesIO(data), mode=mode) as layer:
                for m in layer.getmembers():
                    name = posixpath.normpath(m.name.lstrip("./"))
                    if name in wanted and m.isfile():
                        found[name] = layer.extractfile(m).read()
    return found


def _read_member(image_path: str, wanted: str) -> Optional[dict]:
    """Read one file from the final filesystem (last layer that has it)."""
    found = None
    with tarfile.open(image_path) as outer:
        for _name, fobj in _layers(outer):
            data = fobj.read()
            mode = "r:gz" if data[:2] == b"\x1f\x8b" else "r:"
            with tarfile.open(fileobj=io.BytesIO(data), mode=mode) as layer:
                for m in layer.getmembers():
                    if posixpath.normpath(m.name.lstrip("./")) == wanted and m.isfile():
                        found = layer.extractfile(m).read()
    if found is None:
        return None
    try:
        return json.loads(found.decode("utf-8"))
    except ValueError:
        return None
