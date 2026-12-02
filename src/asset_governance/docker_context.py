"""Docker build-context resolution and fail-closed packaging validation.

resolve_context() applies .dockerignore with Docker's rules (patternmatcher: patterns are
cleaned, `**` spans directories, a pattern that matches a parent directory excludes everything
under it, `!` re-includes, the last matching pattern wins). Every resulting file is then
checked against config/docker_packaging_allowlist.json:

  - it must match an `include` pattern and no `deny` pattern
  - media, archives, feature caches, checkpoints and LFS pointers are refused unless listed
    by SHA-256 in `approved_assets` / `approved_checkpoints`
  - no file may carry a SHA-256 from config/restricted_asset_hashes.json
  - no symlink may point outside the context
  - no file may match a Git LFS filter in .gitattributes
  - no credential pattern may appear in an included text file
  - LICENSE and NOTICE must be included, and NOTICE must match the licensing records

Any error fails. Required runtime models that are not approved for packaging are reported;
with release=True they fail too, so a model is never silently left out.
"""
from __future__ import annotations

import datetime as _dt
import fnmatch
import json
import os
import posixpath
import re
from typing import Dict, List, Optional, Tuple

from . import common as C

MANIFEST_SCHEMA = "packaging_manifest/1"
CREDENTIAL_PATTERNS = [
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bhf_[A-Za-z0-9]{30,}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b"),
    re.compile(r"\bsk-(?:ant-)?[A-Za-z0-9_-]{32,}\b"),
    re.compile(r"(?i)\b(?:ROBOFLOW|OPENAI|ANTHROPIC|HF|HUGGINGFACE)_(?:API_)?(?:KEY|TOKEN)\s*=\s*['\"]?[A-Za-z0-9_\-]{16,}"),
]
PRIVATE_PATH = re.compile(r"(?i)(?:[A-Z]:\\{1,2}Users\\{1,2}[^\\\"']+\\{1,2}(?:Downloads|Desktop|"
                          r"Documents|Videos|Pictures)|/home/[^/\"']+/(?:Downloads|Desktop|Videos)|"
                          r"/Users/[^/\"']+/(?:Downloads|Desktop|Movies))")
DATA_EXT = {".json", ".yaml", ".yml", ".toml", ".csv", ".txt", ".md"}
TEXT_EXT = {".py", ".json", ".yaml", ".yml", ".toml", ".md", ".txt", ".cfg", ".ini", ".env",
            ".sh", ".csv", ".html", ".js", ".css"}
PROHIBITED_KINDS = {"video", "image", "archive", "checkpoint", "feature", "lfs_pointer"}


# ------------------------------------------------------------------ .dockerignore semantics
def _clean(pattern: str) -> str:
    p = pattern.strip().replace("\\", "/")
    p = posixpath.normpath(p) if p not in ("", ".") else p
    return p.lstrip("/") if p != "/" else p


def _pattern_regex(pattern: str) -> re.Pattern:
    """Docker patternmatcher -> regex. `**` any number of path segments, `*` and `?` never
    cross '/', `[...]` classes, `\\` escapes."""
    i, out = 0, "^"
    n = len(pattern)
    while i < n:
        ch = pattern[i]
        if ch == "*":
            if i + 1 < n and pattern[i + 1] == "*":
                i += 1
                # '**' (optionally followed by '/') matches zero or more directories
                if i + 1 < n and pattern[i + 1] == "/":
                    i += 1
                    out += "(?:.*/)?"
                else:
                    out += ".*"
            else:
                out += "[^/]*"
        elif ch == "?":
            out += "[^/]"
        elif ch == "[":
            j = pattern.find("]", i + 1)
            if j == -1:
                out += re.escape(ch)
            else:
                cls = pattern[i + 1:j]
                if cls.startswith("^") or cls.startswith("!"):
                    cls = "^" + cls[1:]
                out += "[" + cls.replace("\\", "\\\\") + "]"
                i = j
        elif ch == "\\" and i + 1 < n:
            i += 1
            out += re.escape(pattern[i])
        else:
            out += re.escape(ch)
        i += 1
    return re.compile(out + "$")


def parse_dockerignore(text: str) -> List[Tuple[bool, str, re.Pattern]]:
    rules = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        neg = line.startswith("!")
        if neg:
            line = line[1:].strip()
        pat = _clean(line)
        if not pat:
            continue
        rules.append((neg, pat, _pattern_regex(pat)))
    return rules


def is_excluded(relpath: str, rules) -> bool:
    """Docker semantics: a pattern matches a path if it matches the path or any parent
    directory of it; the last matching pattern decides."""
    parts = relpath.split("/")
    candidates = ["/".join(parts[:k]) for k in range(1, len(parts) + 1)]
    excluded = False
    for neg, _pat, rx in rules:
        if any(rx.match(c) for c in candidates):
            excluded = not neg
    return excluded


# ------------------------------------------------------------------ allowlist
def _glob_match(path: str, pattern: str) -> bool:
    return bool(_pattern_regex(_clean(pattern)).match(path))


def load_allowlist(path: str) -> dict:
    data = C.load_json(path)
    if not isinstance(data, dict):
        raise ValueError("packaging allowlist missing or invalid: %s" % path)
    for key in ("include", "deny"):
        if not isinstance(data.get(key), list) or not data[key]:
            raise ValueError("allowlist.%s must be a non-empty list" % key)
    for pat in data["include"]:
        if _clean(pat) in ("*", "**", "**/*", "."):
            raise ValueError("allowlist include pattern %r re-includes everything" % pat)
    return data


def lfs_patterns(context: str) -> List[str]:
    pats = []
    p = os.path.join(context, ".gitattributes")
    if os.path.isfile(p):
        with open(p, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                bits = line.split()
                if len(bits) >= 2 and any(b in ("filter=lfs", "diff=lfs") for b in bits[1:]):
                    pats.append(bits[0])
    return pats


def _could_match_below(dir_rel: str, pattern: str) -> bool:
    """Could `pattern` match something inside directory `dir_rel`?"""
    dsegs, psegs = dir_rel.split("/"), pattern.split("/")
    for i, d in enumerate(dsegs):
        if i >= len(psegs):
            return False
        if psegs[i] == "**":
            return True
        if not _pattern_regex(psegs[i]).match(d):
            return False
    return len(psegs) > len(dsegs)


def resolve_context(context: str) -> Tuple[List[str], List[dict], int]:
    """(included regular files, symlinks found anywhere in the context, excluded file count).

    Excluded directories are pruned unless an exception pattern could re-include something
    below them (as BuildKit does)."""
    di = os.path.join(context, ".dockerignore")
    text = open(di, encoding="utf-8").read() if os.path.isfile(di) else ""
    rules = parse_dockerignore(text)
    exceptions = [r for r in rules if r[0]]
    included, links, excluded = [], [], 0
    for dirpath, dirnames, filenames in os.walk(context, followlinks=False):
        reld = C.rel(dirpath, context)
        reld = "" if reld == "." else reld
        keep = []
        for d in dirnames:
            full = os.path.join(dirpath, d)
            relp = (reld + "/" + d) if reld else d
            if C.is_link(full):
                links.append({"path": relp, "target": os.path.realpath(full), "dir": True,
                              "excluded": is_excluded(relp, rules),
                              # a builder that traverses the link (a Windows junction is read
                              # as a directory) would apply these exceptions to its contents
                              "reachable_by_exception": any(_could_match_below(relp, p)
                                                            for _n, p, _r in exceptions)})
                continue
            if is_excluded(relp, rules) and not any(
                    _could_match_below(relp, p) for _n, p, _r in exceptions):
                excluded += 1
                continue
            keep.append(d)
        dirnames[:] = keep
        for f in filenames:
            full = os.path.join(dirpath, f)
            relp = (reld + "/" + f) if reld else f
            ex = is_excluded(relp, rules)
            if C.is_link(full):
                links.append({"path": relp, "target": os.path.realpath(full), "dir": False,
                              "excluded": ex})
                continue
            if ex:
                excluded += 1
                continue
            included.append(relp)
    return sorted(included), links, excluded


# ------------------------------------------------------------------ validation
def source_closure_check(context: str, allow: dict, included: List[str]) -> Tuple[List[str], dict]:
    """The packaged Python must be exactly the import closure of the declared entry points.
    An unreachable module in the image is dead weight at best and research code at worst; a
    reachable module missing from the image is a crash. Every file-path import, subprocess or
    computed import inside the closure must have a recorded decision."""
    from . import source_closure as SC
    errors: List[str] = []
    spec = allow.get("runtime_source") or {}
    entries = [e["path"] for e in spec.get("entry_points") or []]
    if not entries:
        return ["allowlist declares no runtime_source.entry_points"], {}
    res = SC.closure(context, entries)
    want = set(res["files"])
    packaged = {p for p in included if p.endswith(".py")}
    for e in res["missing"]:
        errors.append("runtime entry point missing: %s" % e)
    extra = sorted(packaged - want)
    missing = sorted(want - packaged)
    for p in extra:
        errors.append("packaged source outside the runtime closure: %s" % p)
    for p in missing:
        errors.append("runtime source missing from the context: %s" % p)
    sites = SC.dynamic_load_sites(context, res["files"])
    by_file: Dict[str, int] = {}
    for s in sites:
        f = s.rsplit(":", 1)[0]
        by_file[f] = by_file.get(f, 0) + 1
    reviewed = {d["file"]: d for d in spec.get("dynamic_load_sites") or []}
    for f, n in sorted(by_file.items()):
        d = reviewed.get(f)
        if d is None or d.get("count") != n or not d.get("decision"):
            errors.append("unreviewed dynamic load site(s) in %s: %d found, %s recorded"
                          % (f, n, d.get("count") if d else 0))
    for f in reviewed:
        if f not in by_file:
            errors.append("recorded dynamic load site no longer present (update the allowlist): %s" % f)
    rules = [r for r in spec.get("research_only_patterns") or []]
    research = sorted(p for p in included if any(_glob_match(p, r) for r in rules))
    for p in research:
        errors.append("research-only code in context: %s" % p)
    return errors, {"closure_files": len(want), "packaged_py": len(packaged), "extra": len(extra),
                    "missing": len(missing), "dynamic_sites": len(sites),
                    "third_party_imports": sorted(res["third_party"]), "research_only_files": len(research)}


def validate(context: str, allowlist_path: str, restricted_path: str,
             model_deps_path: Optional[str] = None, release: bool = False,
             notice_check=None, manifest_pending: bool = False,
             model_registry_path: Optional[str] = None) -> dict:
    """manifest_pending: the first pass of --write-manifest, before the manifest exists.
    model_registry_path: config/runtime_model_registry.json; a checkpoint is admitted only if it
    is approved by hash here AND its registry model is fully approved (PACKAGE_APPROVED with both
    approval records), and release mode fails while any core runtime role is not."""
    errors: List[str] = []
    warnings: List[str] = []
    try:
        allow = load_allowlist(allowlist_path)
    except ValueError as exc:
        return {"ok": False, "errors": [str(exc)], "warnings": [], "files": []}
    restricted = C.load_json(restricted_path)
    if not restricted or "by_status" not in restricted:
        return {"ok": False, "errors": ["restricted asset hash list missing: %s" % restricted_path],
                "warnings": [], "files": []}
    bad_hashes = {h: s for s, hs in restricted["by_status"].items() for h in hs}
    approved = {a["sha256"]: a for a in allow.get("approved_assets") or []}
    approved_ckpt = {a["sha256"]: a for a in allow.get("approved_checkpoints") or []}
    models = (C.load_json(model_deps_path) or {}).get("models", []) if model_deps_path else []
    packaged_ok = {m["id"] for m in models if m.get("packaging") == "PACKAGED_APPROVED"}
    policy = None
    if model_registry_path:
        from . import model_policy as MP
        policy = MP.ModelPackagingPolicy(registry_path=model_registry_path, mode=MP.PRODUCTION)
        reg_problems = policy.validate_model_manifest()
        for p in reg_problems:
            (errors if not p.startswith("core runtime roles") else warnings).append(
                "model registry: %s" % p)
        registry_approved = set(policy.get_approved_runtime_models())

    included, links, excluded = resolve_context(context)
    lfs = lfs_patterns(context)
    files = []
    for relp in included:
        full = os.path.join(context, relp)
        head = C.read_head(full, 300)
        kind = C.kind_of(full, head)
        sha = C.sha256_file(full)
        size = os.path.getsize(full)
        files.append({"path": relp, "sha256": sha, "size_bytes": size, "kind": kind})
        if not any(_glob_match(relp, p) for p in allow["include"]):
            errors.append("outside the allowlist: %s" % relp)
        if any(_glob_match(relp, p) for p in allow["deny"]):
            errors.append("matches a deny pattern: %s" % relp)
        if sha in bad_hashes:
            errors.append("known restricted asset (%s) in context: %s" % (bad_hashes[sha], relp))
        if kind in PROHIBITED_KINDS:
            if kind == "checkpoint":
                a = approved_ckpt.get(sha)
                if not a or a.get("model_id") not in packaged_ok:
                    errors.append("unapproved checkpoint: %s" % relp)
                elif policy is not None and (policy.model_for_sha256(sha) not in registry_approved):
                    errors.append("checkpoint not PACKAGE_APPROVED in the runtime model registry: %s" % relp)
            elif kind == "lfs_pointer":
                errors.append("Git LFS pointer in context: %s" % relp)
            elif sha not in approved:
                errors.append("prohibited %s (not an approved asset): %s" % (kind, relp))
        if any(fnmatch.fnmatch(relp, p) or fnmatch.fnmatch(os.path.basename(relp), p) for p in lfs):
            errors.append("matches a Git LFS filter in .gitattributes: %s" % relp)
        ext = os.path.splitext(relp)[1].lower()
        if (ext in TEXT_EXT or os.path.basename(relp).startswith(".env")) and size < 5_000_000:
            try:
                text = open(full, encoding="utf-8", errors="replace").read()
            except OSError:
                text = ""
            for rx in CREDENTIAL_PATTERNS:
                if rx.search(text):
                    errors.append("credential pattern in %s" % relp)
                    break
            if ext in DATA_EXT and PRIVATE_PATH.search(text):
                errors.append("private local file path in a packaged record: %s" % relp)
    real_ctx = os.path.realpath(context)
    for link in links:
        inside = C.rel(link["target"], real_ctx)
        escapes = inside == ".." or inside.startswith("../") or os.path.isabs(inside) or \
            re.match(r"^[A-Za-z]:", inside) is not None
        if not link["excluded"] or link.get("reachable_by_exception"):
            errors.append(("symlink escapes the context: %s" if escapes else
                           "symlink in the build context (not allowed): %s") % link["path"])
        elif escapes:
            warnings.append("excluded symlink points outside the context: %s" % link["path"])
    for required in allow.get("required_files") or []:
        if manifest_pending and required == "packaging/PACKAGING_MANIFEST.json":
            continue
        if required not in included:
            errors.append("required file not in context: %s" % required)
    if notice_check is not None:
        problem = notice_check()
        if problem:
            errors.append(problem)

    closure_summary = {}
    if allow.get("runtime_source"):
        cerr, closure_summary = source_closure_check(context, allow, included)
        errors.extend(cerr)
    for rec in allow.get("private_records") or []:
        if rec in included:
            errors.append("private rights record in context: %s" % rec)
    registry_runtime = []
    if policy is not None:
        avail = policy.runtime_availability(MP.PRODUCTION)
        for r in avail["models"]:
            if r["tier"] == MP.CORE_TIER:
                registry_runtime.append({"model_id": r["model_id"],
                                         "packaging_decision": r["packaging_decision"],
                                         "approved": r["allowed"]})
        not_ok = [r["model_id"] for r in registry_runtime if not r["approved"]]
        if not_ok:
            msg = ("%d core runtime model role(s) are not PACKAGE_APPROVED in the runtime model "
                   "registry: %s" % (len(not_ok), ", ".join(not_ok)))
            (errors if release else warnings).append(msg)
    runtime = []
    for m in models:
        if m.get("runtime_required"):
            runtime.append({"model_id": m["id"], "commercial_use": m.get("commercial_use"),
                            "packaging": m.get("packaging"), "in_image": m["id"] in packaged_ok})
    unresolved = [r for r in runtime if r["packaging"] == "NOT_APPROVED"]
    if unresolved:
        msg = ("%d runtime model(s) have no approved packaging decision: %s" %
               (len(unresolved), ", ".join(r["model_id"] for r in unresolved)))
        (errors if release else warnings).append(msg)
    return {"ok": not errors, "errors": errors, "warnings": warnings, "files": files,
            "excluded_file_count": excluded, "symlinks": len(links),
            "runtime_model_dependencies": runtime, "release_mode": release,
            "registry_core_models": registry_runtime, "source_closure": closure_summary}


def manifest(result: dict, restricted: dict, build: Dict[str, str]) -> dict:
    files = [f for f in result["files"] if f["path"] != "packaging/PACKAGING_MANIFEST.json"]
    return {"schema": MANIFEST_SCHEMA,
            "generated_at": _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds"),
            "build": build, "validation_ok": result["ok"],
            "file_count": len(files), "total_bytes": sum(f["size_bytes"] for f in files),
            "files": [{"path": f["path"], "sha256": f["sha256"], "size_bytes": f["size_bytes"]}
                      for f in files],
            "included_model_hashes": [f["sha256"] for f in files if f["kind"] == "checkpoint"],
            "excluded_file_count": result.get("excluded_file_count"),
            "restricted_hashes_checked": restricted.get("count"),
            "runtime_model_dependencies": result.get("runtime_model_dependencies"),
            "warnings": result.get("warnings")}


def verify_staged(stage_dir: str, manifest_rel: str = "packaging/PACKAGING_MANIFEST.json") -> dict:
    """Inside the image build: every staged file must be in the manifest with the same hash,
    and every manifest file must be staged."""
    m = C.load_json(os.path.join(stage_dir, manifest_rel))
    if not m or m.get("schema") != MANIFEST_SCHEMA:
        return {"ok": False, "errors": ["packaging manifest missing or invalid"]}
    if not m.get("validation_ok"):
        return {"ok": False, "errors": ["the manifest was produced by a failing validation"]}
    want = {f["path"]: f["sha256"] for f in m["files"]}
    errors = []
    seen = set()
    for dirpath, _dirs, filenames in os.walk(stage_dir):
        for f in filenames:
            full = os.path.join(dirpath, f)
            relp = C.rel(full, stage_dir)
            if relp == manifest_rel:
                continue
            seen.add(relp)
            if relp not in want:
                errors.append("staged file not in manifest: %s" % relp)
            elif C.sha256_file(full) != want[relp]:
                errors.append("staged file differs from manifest: %s" % relp)
    for relp in want:
        if relp not in seen:
            errors.append("manifest file not staged: %s" % relp)
    return {"ok": not errors, "errors": errors, "files": len(seen)}
