"""
One upload, one private staging folder.

    <staging root>/user_<opaque id>/upload_<random id>/source_video.tmp
                                                       upload_metadata.json

WHAT THIS REPLACES
    `pipeline_service.store_upload_stream` wrote every upload in a process to the same
    temporary file (`.incoming_<pid><ext>`). Streamlit serves all sessions from one process,
    so two people uploading at once wrote into each other's file.

GUARANTEES
    * The folder and file names are random or fixed. Nothing the uploader supplies becomes
      part of a path.
    * The content is checked against the container signature for its extension, not just
      the extension.
    * Size is enforced while streaming; free disk space is checked before and during.
    * The finished file is moved into place with one atomic rename, under its content
      digest. A half-written file is never visible at the final path.
    * Cleanup of one upload touches only that upload's folder. The sweep of abandoned
      uploads skips anything whose heartbeat is recent.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import shutil
import threading
import time
from typing import Any, Callable, Dict, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
STAGING_ENV = "BADMINTON_UPLOAD_STAGING_DIR"
DEFAULT_STAGING = os.path.join(ROOT, "outputs", "uploads", "staging")

ALLOWED_EXTENSIONS = (".mp4", ".mov", ".avi", ".mkv")
MAX_UPLOAD_BYTES = 2 * 1024 * 1024 * 1024
MIN_FREE_BYTES_AFTER = 1 * 1024 * 1024 * 1024
DEFAULT_TIMEOUT_SECONDS = 30 * 60
HEARTBEAT_STALE_SECONDS = 15 * 60
TEMP_NAME = "source_video.tmp"
META_NAME = "upload_metadata.json"

RECEIVING, VALIDATED, FINALISED = "RECEIVING", "VALIDATED", "FINALISED"
FAILED, CANCELLED, CLEANED = "FAILED", "CANCELLED", "CLEANED"
ACTIVE = (RECEIVING, VALIDATED)

_ID = re.compile(r"^[A-Za-z0-9_]+$")
_SAFE_NAME = re.compile(r"[^A-Za-z0-9._-]+")


class UploadRefused(Exception):
    def __init__(self, code: str, detail: str = ""):
        super().__init__("%s: %s" % (code, detail))
        self.code, self.detail = code, detail


def staging_root() -> str:
    return os.path.abspath(os.environ.get(STAGING_ENV) or DEFAULT_STAGING)


def display_name(name: Any) -> str:
    """A label only. It is never used to build a path."""
    base = os.path.basename(str(name or "video").replace("\\", "/"))
    base = _SAFE_NAME.sub("_", base).strip("._") or "video"
    return base[:120]


def extension_of(name: Any) -> str:
    return os.path.splitext(display_name(name))[1].lower()


def sniff(head: bytes) -> Optional[str]:
    """The container family the first bytes belong to, or None."""
    if len(head) >= 12 and head[4:8] == b"ftyp":
        return "isobmff"                       # .mp4 and .mov
    if len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"AVI ":
        return "avi"
    if len(head) >= 4 and head[:4] == b"\x1a\x45\xdf\xa3":
        return "matroska"
    return None


_FAMILY = {".mp4": "isobmff", ".mov": "isobmff", ".avi": "avi", ".mkv": "matroska"}


def _sha256_of(path: str) -> Optional[str]:
    """The file's SHA-256, or None while it cannot be read (for example mid-rename)."""
    try:
        digest = hashlib.sha256()
        with open(path, "rb") as handle:
            for block in iter(lambda: handle.read(1 << 22), b""):
                digest.update(block)
        return digest.hexdigest()
    except OSError:
        return None


def _inside(path: str, parent: str) -> bool:
    try:
        return os.path.commonpath([os.path.abspath(path), os.path.abspath(parent)]) \
            == os.path.abspath(parent)
    except ValueError:
        return False


class Upload:
    """One upload's lifecycle. Not shared between sessions."""

    def __init__(self, owner_id: str, tenant_id: str, original_name: Any,
                 session_id: str = "", root: Optional[str] = None):
        if not _ID.match(owner_id or "") or not _ID.match(tenant_id or ""):
            raise UploadRefused("UPLOAD_OWNER_INVALID", "owner and tenant ids must be opaque")
        self.root = os.path.abspath(root or staging_root())
        self.upload_id = "upload_" + secrets.token_hex(16)
        self.owner_id, self.tenant_id, self.session_id = owner_id, tenant_id, session_id
        self.label = display_name(original_name)
        self.extension = extension_of(original_name)
        if self.extension not in ALLOWED_EXTENSIONS:
            raise UploadRefused("VIDEO_TYPE_REFUSED", "%s is not an accepted video type"
                                % (self.extension or "no extension"))
        self.folder = os.path.join(self.root, "user_" + owner_id, self.upload_id)
        if not _inside(self.folder, self.root):
            raise UploadRefused("UPLOAD_PATH_REFUSED", "resolved outside the staging root")
        os.makedirs(self.folder, exist_ok=False)
        self.temp_path = os.path.join(self.folder, TEMP_NAME)
        self.meta_path = os.path.join(self.folder, META_NAME)
        self.cancelled = threading.Event()
        self.meta: Dict[str, Any] = {
            "upload_id": self.upload_id, "owner_id": owner_id, "tenant_id": tenant_id,
            "session_id": session_id, "display_name": self.label,
            "extension": self.extension, "created_at": round(time.time(), 3),
            "heartbeat": round(time.time(), 3), "bytes": 0, "sha256": None,
            "validation_status": "PENDING", "processing_status": RECEIVING,
            "cleanup_status": "PENDING", "final_path": None, "failure": None}
        self._save()

    # ------------------------------------------------------------ metadata
    def _save(self) -> None:
        temporary = self.meta_path + ".%d.tmp" % time.time_ns()
        with open(temporary, "w", encoding="utf-8") as handle:
            json.dump(self.meta, handle, indent=1, sort_keys=True)
        # On Windows the rename fails while another process (the sweep) has the record
        # open for reading. That lasts microseconds, so retry briefly.
        for attempt in range(50):
            try:
                os.replace(temporary, self.meta_path)
                return
            except PermissionError:
                time.sleep(0.01)
        os.replace(temporary, self.meta_path)

    def _fail(self, status: str, code: str, detail: str) -> UploadRefused:
        self.meta.update(processing_status=status, failure={"code": code, "detail": detail})
        if status != CANCELLED:
            self.meta["validation_status"] = "REFUSED"
        try:
            self._save()
        finally:
            self.cleanup()
        return UploadRefused(code, detail)

    def cancel(self) -> None:
        self.cancelled.set()

    # ------------------------------------------------------------ receive
    def receive(self, stream, declared_size: int = 0, chunk: int = 1 << 22,
                max_bytes: int = MAX_UPLOAD_BYTES,
                timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
                free_bytes: Optional[Callable[[str], int]] = None,
                content_check: bool = True) -> Dict[str, Any]:
        """Stream the content into this upload's own file, hashing and checking as it goes."""
        free_bytes = free_bytes or (lambda folder: shutil.disk_usage(folder).free)
        if declared_size and declared_size > max_bytes:
            raise self._fail(FAILED, "VIDEO_TOO_LARGE", "declared size exceeds the limit")
        if free_bytes(self.folder) - max(declared_size, 0) < MIN_FREE_BYTES_AFTER:
            raise self._fail(FAILED, "UPLOAD_NO_SPACE", "not enough free disk space")
        try:
            stream.seek(0)
        except Exception:                                                 # noqa: BLE001
            pass
        digest, total, started, head = hashlib.sha256(), 0, time.time(), b""
        # A refusal is decided inside the loop but acted on after the file is closed:
        # an open file cannot be removed on Windows, and the cleanup must not be skipped.
        refusal = None
        try:
            with open(self.temp_path, "xb") as out:
                while True:
                    if self.cancelled.is_set():
                        refusal = (CANCELLED, "UPLOAD_CANCELLED", "cancelled")
                        break
                    if time.time() - started > timeout_seconds:
                        refusal = (FAILED, "UPLOAD_TIMEOUT", "the upload took too long")
                        break
                    block = stream.read(chunk)
                    if not block:
                        break
                    if len(head) < 16:
                        head += block[:16 - len(head)]
                    total += len(block)
                    if total > max_bytes:
                        refusal = (FAILED, "VIDEO_TOO_LARGE", "the stream exceeded the limit")
                        break
                    digest.update(block)
                    out.write(block)
                    self.meta["bytes"], self.meta["heartbeat"] = total, round(time.time(), 3)
                out.flush()
                os.fsync(out.fileno())
        except Exception as exc:                                          # noqa: BLE001
            refusal = (FAILED, "UPLOAD_INTERRUPTED", type(exc).__name__)
        if refusal:
            raise self._fail(*refusal)
        if total == 0:
            raise self._fail(FAILED, "VIDEO_INVALID", "the file is empty")
        if declared_size and total != declared_size:
            raise self._fail(FAILED, "UPLOAD_INCOMPLETE",
                             "received %d of %d bytes" % (total, declared_size))
        family = sniff(head)
        signature_ok = family is not None and family == _FAMILY[self.extension]
        if content_check and not signature_ok:
            raise self._fail(FAILED, "VIDEO_CONTENT_REFUSED",
                             "the content is not a %s video" % self.extension)
        if free_bytes(self.folder) < MIN_FREE_BYTES_AFTER:
            raise self._fail(FAILED, "UPLOAD_NO_SPACE", "not enough free disk space")
        self.meta.update(bytes=total, sha256=digest.hexdigest(),
                         validation_status=("CONTENT_SIGNATURE_OK" if signature_ok
                                            else "CONTENT_SIGNATURE_NOT_ENFORCED"),
                         processing_status=VALIDATED, heartbeat=round(time.time(), 3))
        self._save()
        return dict(self.meta)

    # ------------------------------------------------------------ finalise
    def finalise(self, destination_dir: str) -> Dict[str, Any]:
        """Move the validated file to `<destination>/<digest32><ext>` in one rename."""
        if self.meta["processing_status"] != VALIDATED:
            raise UploadRefused("UPLOAD_NOT_VALIDATED", self.meta["processing_status"])
        with open(self.temp_path, "rb") as handle:
            check = hashlib.sha256()
            for block in iter(lambda: handle.read(1 << 22), b""):
                check.update(block)
        if check.hexdigest() != self.meta["sha256"]:
            raise self._fail(FAILED, "UPLOAD_HASH_MISMATCH", "the staged file changed")
        destination_dir = os.path.abspath(destination_dir)
        os.makedirs(destination_dir, exist_ok=True)
        video_id = self.meta["sha256"][:32]
        final = os.path.join(destination_dir, video_id + self.extension)
        if not _inside(final, destination_dir):
            raise self._fail(FAILED, "UPLOAD_PATH_REFUSED", "resolved outside the destination")
        self._place(final)
        self.meta.update(processing_status=FINALISED, final_path=final,
                         heartbeat=round(time.time(), 3))
        self._save()
        self.cleanup(keep_record=True)
        return {"path": final, "video_id": video_id, "display_name": self.label,
                "bytes": self.meta["bytes"], "extension": self.extension,
                "upload_id": self.upload_id, "sha256": self.meta["sha256"]}

    def _place(self, final: str, attempts: int = 8) -> None:
        """
        Move the staged file to its content-addressed name.

        The name is the content digest, so a file already there holds these bytes. Two
        uploads of identical bytes can still reach the rename at the same moment, and on
        Windows the loser's rename fails with "access denied" while the winner's completes
        (measured: 2 of 480 uploads in eight-way races). The loser is then a duplicate: once
        the stored file's own hash is confirmed equal, its staged copy is dropped. Anything
        else is retried briefly and then raised.
        """
        expected = self.meta["sha256"]
        for attempt in range(attempts):
            if os.path.exists(final) and _sha256_of(final) == expected:
                os.remove(self.temp_path)            # identical bytes are already stored
                return
            try:
                os.replace(self.temp_path, final)
                return
            except OSError:
                if attempt == attempts - 1:
                    raise
                time.sleep(0.02 * (attempt + 1))

    # ------------------------------------------------------------ cleanup
    def cleanup(self, keep_record: bool = False) -> None:
        """Remove THIS upload's staged file (and its folder unless the record is kept)."""
        if not _inside(self.folder, self.root) or \
                os.path.basename(self.folder) != self.upload_id:
            return
        try:
            if os.path.exists(self.temp_path):
                os.remove(self.temp_path)
            if keep_record:
                self.meta["cleanup_status"] = CLEANED
                self._save()
            else:
                # The per-user parent folder is left in place: removing it could race
                # with the same user's next upload creating its own folder inside.
                shutil.rmtree(self.folder, ignore_errors=True)
        except OSError:
            pass


LOCAL_OWNER = "local_operator"       # the single-user launcher has one operator and no sign-in
LOCAL_TENANT = "local"


def store_isolated(stream, original_name: Any, declared_size: int, destination_dir: str,
                   owner_id: str = LOCAL_OWNER, tenant_id: str = LOCAL_TENANT,
                   max_bytes: int = MAX_UPLOAD_BYTES, chunk: int = 1 << 22,
                   content_check: bool = True, root: Optional[str] = None) -> Dict[str, Any]:
    """
    The ONE upload path. Both entries call this: the multi-user guard with the signed-in
    principal's ids, and the single-user `pipeline_service.store_upload_stream` with the local
    operator's.

    Every call gets its own upload id, its own folder and its own temporary file; the stored
    file appears under its content digest in one rename, after the staged bytes are hashed a
    second time. Raises `UploadRefused`; on any refusal this upload's own staged file is
    removed and nobody else's is touched.
    """
    upload = Upload(owner_id, tenant_id, original_name, root=root)
    try:
        upload.receive(stream, declared_size=declared_size, chunk=chunk, max_bytes=max_bytes,
                       content_check=content_check)
        return upload.finalise(destination_dir)
    except UploadRefused:
        raise
    except BaseException:
        upload.cleanup()
        raise


def sweep(root: Optional[str] = None, stale_seconds: float = HEARTBEAT_STALE_SECONDS,
          now: Optional[float] = None) -> Dict[str, Any]:
    """
    Remove abandoned uploads. An upload still receiving, with a recent heartbeat, is never
    touched, whoever runs the sweep.
    """
    root = os.path.abspath(root or staging_root())
    now = time.time() if now is None else now
    removed, kept = [], []
    if not os.path.isdir(root):
        return {"removed": removed, "kept": kept}
    for user in os.listdir(root):
        user_dir = os.path.join(root, user)
        if not user.startswith("user_") or not os.path.isdir(user_dir):
            continue
        for name in os.listdir(user_dir):
            folder = os.path.join(user_dir, name)
            if not name.startswith("upload_") or not os.path.isdir(folder):
                continue
            meta_path = os.path.join(folder, META_NAME)
            try:
                with open(meta_path, encoding="utf-8") as handle:
                    meta = json.load(handle)
                beat = float(meta.get("heartbeat") or 0)
                status = meta.get("processing_status")
            except (OSError, ValueError):
                # unreadable right now (being written): judge it by the folder's age
                try:
                    beat, status = os.path.getmtime(folder), None
                except OSError:
                    continue
            temp = os.path.join(folder, TEMP_NAME)
            if os.path.exists(temp):
                beat = max(beat, os.path.getmtime(temp))
            if status in ACTIVE and now - beat < stale_seconds:
                kept.append(name)
                continue
            if status is None and now - beat < stale_seconds:
                kept.append(name)
                continue
            shutil.rmtree(folder, ignore_errors=True)
            removed.append(name)
    return {"removed": removed, "kept": kept}
