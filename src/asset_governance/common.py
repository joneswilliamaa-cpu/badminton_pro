"""Shared primitives: hashing, file kinds, content sniffing and the governed-file walk.

A file's kind comes from its extension AND its leading bytes, so a video renamed to `.txt` is
still a video. Nothing is decoded.
"""
from __future__ import annotations

import hashlib
import json
import os
import stat
from typing import Dict, Iterator, List, Optional, Tuple

CHUNK = 4 * 1024 * 1024

STATUSES = ("RESTRICTED_BROADCAST", "RESEARCH_ONLY", "LICENSED_DATASET", "FIRST_PARTY_RECORDING",
            "SYNTHETIC_DEMO", "UNKNOWN_PROVENANCE", "NEEDS_LEGAL_REVIEW")
# statuses that may never enter a production image or a commercial package
NOT_PACKAGEABLE = {"RESTRICTED_BROADCAST", "RESEARCH_ONLY", "UNKNOWN_PROVENANCE",
                   "NEEDS_LEGAL_REVIEW", "LICENSED_DATASET"}
QUARANTINE_STATUSES = ("RESTRICTED_BROADCAST", "UNKNOWN_PROVENANCE")

VIDEO_EXT = {".mp4", ".avi", ".mov", ".mkv", ".webm", ".m4v", ".flv", ".wmv", ".mpg", ".mpeg",
             ".3gp", ".mts", ".m2ts"}
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".bmp", ".webp", ".gif", ".tif", ".tiff"}
ARCHIVE_EXT = {".zip", ".tar", ".gz", ".tgz", ".bz2", ".xz", ".7z", ".rar", ".zst"}
CHECKPOINT_EXT = {".pt", ".pth", ".ckpt", ".onnx", ".safetensors", ".engine", ".tflite", ".h5",
                  ".pkl", ".joblib", ".bin"}
FEATURE_EXT = {".npz", ".npy"}
GOVERNED_EXT = VIDEO_EXT | IMAGE_EXT | ARCHIVE_EXT | CHECKPOINT_EXT | FEATURE_EXT

MEDIA_TYPES = {".mp4": "video/mp4", ".mov": "video/quicktime", ".avi": "video/x-msvideo",
               ".mkv": "video/x-matroska", ".webm": "video/webm", ".m4v": "video/mp4",
               ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
               ".gif": "image/gif", ".bmp": "image/bmp", ".webp": "image/webp",
               ".zip": "application/zip", ".gz": "application/gzip",
               ".tar": "application/x-tar", ".7z": "application/x-7z-compressed",
               ".npz": "application/x-npz", ".npy": "application/x-npy"}

SKIP_DIRS = {".git", ".venv313", ".venv-bench", ".venv-gui", ".venv", "venv", "env",
             "__pycache__", ".pytest_cache", ".mypy_cache", "node_modules"}

LFS_POINTER_PREFIX = b"version https://git-lfs.github.com/spec/v1"


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            block = fh.read(CHUNK)
            if not block:
                break
            h.update(block)
    return h.hexdigest()


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def rel(path: str, root: str) -> str:
    try:
        r = os.path.relpath(path, root)
    except ValueError:              # different drives on Windows
        r = path
    return r.replace("\\", "/")


def asset_id(original_relative_path: str) -> str:
    """Stable identifier: derived from the original location, not from the bytes, so a changed
    file keeps its identity and is reported as changed."""
    return "asset_" + sha256_text(original_relative_path)[:16]


def read_head(path: str, n: int = 64) -> bytes:
    try:
        with open(path, "rb") as fh:
            return fh.read(n)
    except OSError:
        return b""


def sniff(head: bytes) -> Optional[str]:
    """The kind implied by a file's leading bytes, or None. No decoding."""
    if len(head) >= 12 and head[4:8] == b"ftyp":
        return "video"                                    # MP4 / MOV / M4V / 3GP
    if head.startswith(b"\x1a\x45\xdf\xa3"):
        return "video"                                    # Matroska / WebM
    if head.startswith(b"RIFF") and head[8:12] == b"AVI ":
        return "video"
    if head.startswith(b"FLV"):
        return "video"
    if head.startswith(b"\x00\x00\x01\xba") or head.startswith(b"\x00\x00\x01\xb3"):
        return "video"                                    # MPEG-PS
    if head.startswith(b"\xff\xd8\xff"):
        return "image"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image"
    if head.startswith(b"GIF87a") or head.startswith(b"GIF89a"):
        return "image"
    if head.startswith(b"RIFF") and head[8:12] == b"WEBP":
        return "image"
    if head.startswith(b"BM") and len(head) > 14 and head[6:10] == b"\x00\x00\x00\x00":
        return "image"
    if head.startswith(b"PK\x03\x04") or head.startswith(b"PK\x05\x06"):
        return "archive"                                  # zip (also torch .pt, .npz)
    if head.startswith(b"\x1f\x8b"):
        return "archive"                                  # gzip
    if head.startswith(b"7z\xbc\xaf\x27\x1c"):
        return "archive"
    if head.startswith(b"Rar!\x1a\x07"):
        return "archive"
    if head.startswith(b"BZh"):
        return "archive"
    if head.startswith(b"\xfd7zXZ\x00"):
        return "archive"
    if head.startswith(b"\x28\xb5\x2f\xfd"):
        return "archive"                                  # zstd
    if len(head) > 262 and head[257:262] == b"ustar":
        return "archive"
    if head.startswith(b"\x80") and len(head) > 1 and head[1] in (2, 3, 4, 5):
        return "checkpoint"                               # pickle protocol 2-5
    if head.startswith(LFS_POINTER_PREFIX):
        return "lfs_pointer"
    return None


def kind_of(path: str, head: Optional[bytes] = None) -> str:
    """video | image | archive | checkpoint | feature | lfs_pointer | other."""
    ext = os.path.splitext(path)[1].lower()
    if path.lower().endswith(".jsonl.gz"):
        ext = ".gz"
    if head is None:
        head = read_head(path, 300)
    sniffed = sniff(head)
    if sniffed in ("video", "image", "lfs_pointer"):
        return sniffed
    if ext in VIDEO_EXT:
        return "video"
    if ext in IMAGE_EXT:
        return "image"
    if ext in CHECKPOINT_EXT:
        return "checkpoint"
    if ext in FEATURE_EXT:
        return "feature"
    if ext in ARCHIVE_EXT:
        return "archive"
    if sniffed:
        return sniffed
    return "other"


def media_type(path: str, kind: str) -> str:
    ext = os.path.splitext(path)[1].lower()
    return MEDIA_TYPES.get(ext) or {"video": "video/unknown", "image": "image/unknown",
                                    "archive": "application/octet-stream",
                                    "checkpoint": "application/x-model-checkpoint",
                                    "feature": "application/octet-stream"}.get(
        kind, "application/octet-stream")


def is_governed(path: str, head: Optional[bytes] = None) -> bool:
    ext = os.path.splitext(path)[1].lower()
    if ext in GOVERNED_EXT or path.lower().endswith(".jsonl.gz"):
        return True
    return sniff(head if head is not None else read_head(path, 300)) is not None


def is_link(path: str) -> bool:
    """A symlink, or a Windows directory junction (which needs no privilege to create and
    escapes a directory tree just as a symlink does)."""
    if os.path.islink(path):
        return True
    isjunction = getattr(os.path, "isjunction", None)
    return bool(isjunction and isjunction(path))


def walk_files(root: str, skip_dirs=SKIP_DIRS) -> Iterator[Tuple[str, os.stat_result, bool]]:
    """(path, lstat, is_symlink) for every file under root. Symlinked directories are reported
    as entries and NOT followed."""
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        keep = []
        for d in dirnames:
            full = os.path.join(dirpath, d)
            if d in skip_dirs:
                continue
            if is_link(full):
                yield full, os.lstat(full), True
                continue
            keep.append(d)
        dirnames[:] = keep
        for f in filenames:
            full = os.path.join(dirpath, f)
            try:
                st = os.lstat(full)
            except OSError:
                continue
            yield full, st, stat.S_ISLNK(st.st_mode)


def load_json(path: str, default=None):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def write_json(path: str, data) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(data, fh, indent=1, ensure_ascii=False, sort_keys=False)
        fh.write("\n")
    os.replace(tmp, path)


def aggregate_hash(pairs: List[Tuple[str, str]]) -> str:
    """One digest over (relative path, sha256) pairs, order-independent."""
    lines = sorted("%s  %s" % (sha, path) for path, sha in pairs)
    return sha256_text("\n".join(lines))


def human(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1000 or unit == "TB":
            return ("%.2f %s" % (n, unit)) if unit != "B" else "%d B" % n
        n /= 1000.0
    return "%d" % n
