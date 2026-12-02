"""
Server-side enforcement in front of the storage functions.

`install()` wraps the functions of `pipeline_service` that list, load, store and start
things, so every page that calls them goes through an ownership check. The pages keep
calling `PS.load_analysis(...)`; they cannot opt out, and hiding a control is never the
check.

WHY A WRAPPER AND NOT AN EDIT
    `pipeline_service.py` carried the owner's uncommitted changes when this was written, so
    it was not edited. The proposed in-file change is in reports/OWNER_PATCH_REQUIRED.md.
    Until it is applied, enforcement depends on entering through
    `streamlit_app/dashboard/secure_app.py`, which calls `install()` before any page runs.

DENIAL IS QUIET AND LOGGED
    A refused read returns what "does not exist" returns (None, an empty list), so a caller
    cannot tell a foreign record from a missing one. Every refusal is written to the audit
    log with the opaque user id, never an e-mail address, token or secret.
"""
from __future__ import annotations

import functools
import io
import json
import os
import threading
import time
from typing import Any, Dict, Optional

from streamlit_app.security import identity as IDENTITY
from streamlit_app.security import ownership as OWN
from streamlit_app.security import policy as POLICY
from streamlit_app.security import upload_staging as STAGING

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
AUDIT_ENV = "BADMINTON_ACCESS_AUDIT_LOG"
DEFAULT_AUDIT = os.path.join(ROOT, "outputs", "access", "audit.jsonl")
STATE_KEY = "_access_principal"

_AUDIT_LOCK = threading.Lock()
# The display-name store is ONE file shared by every tenant, rewritten whole on each rename
# (read, modify, replace). Unserialised, two renames at once lose one of them, silently
# (round 005: 20 of 20 trials with 2 writers). Every multi-user process runs enforced, so
# serialising the guarded write here covers every multi-user deployment in one process.
_NAME_STORE_LOCK = threading.Lock()
_INSTALLED: Dict[str, Any] = {}
_OVERRIDE = threading.local()          # tests and non-Streamlit callers


class AccessDenied(Exception):
    def __init__(self, permission: str, detail: str = ""):
        super().__init__("%s: %s" % (permission, detail))
        self.permission, self.detail = permission, detail


# ------------------------------------------------------------------ audit
def audit(action: str, outcome: str, principal=None, resource: str = "",
          detail: str = "") -> None:
    record = {"at": round(time.time(), 3), "action": action, "outcome": outcome,
              "user_id": getattr(principal, "user_id", None),
              "tenant_id": getattr(principal, "tenant_id", None),
              "role": getattr(principal, "role", None),
              "resource": str(resource)[:120], "detail": str(detail)[:200]}
    path = os.environ.get(AUDIT_ENV) or DEFAULT_AUDIT
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with _AUDIT_LOCK, open(path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, sort_keys=True) + "\n")
    except OSError:
        pass


# ------------------------------------------------------------------ who is calling
def set_principal_for_thread(principal) -> None:
    """For code that runs without a Streamlit session (tests, jobs)."""
    _OVERRIDE.principal = principal


def _valid(principal):
    """
    A principal is honoured only when it names a user, a tenant and a known role. Anything
    else (an empty tenant, a role outside the policy, an object without `can`) is treated as
    no principal at all, so every check that follows denies.
    """
    if principal is None:
        return None
    user, tenant = getattr(principal, "user_id", None), getattr(principal, "tenant_id", None)
    if not isinstance(user, str) or not user.strip() or not isinstance(tenant, str) \
            or not tenant.strip() or getattr(principal, "role", None) not in POLICY.ROLES \
            or not callable(getattr(principal, "can", None)):
        audit("principal", "REJECTED", None, "", "invalid user, tenant or role")
        return None
    return principal


def current():
    """The signed-in principal of this browser session, or None."""
    forced = getattr(_OVERRIDE, "principal", None)
    if forced is not None:
        return _valid(forced)
    try:
        import streamlit as st
        from streamlit.runtime.scriptrunner import get_script_run_ctx
        if get_script_run_ctx() is None:
            return None
        return _valid(st.session_state.get(STATE_KEY))
    except Exception:                                                     # noqa: BLE001
        return None


def require(permission: str, action: str, resource: str = ""):
    principal = current()
    if principal is None or not principal.can(permission):
        audit(action, "DENIED", principal, resource, "missing " + permission)
        raise AccessDenied(permission, "not permitted")
    return principal


# ------------------------------------------------------------------ the wrappers
def _session_of(doc: Any) -> Optional[str]:
    return doc.get("session_id") if isinstance(doc, dict) else None


def install(service=None) -> Dict[str, Any]:
    """Wrap the storage functions once. Returns the originals (for `uninstall`)."""
    if service is None:
        from streamlit_app.services import pipeline_service as service
    if _INSTALLED.get("service") is service:
        return _INSTALLED["originals"]
    originals = {name: getattr(service, name) for name in (
        "stored_analyses", "list_analyses", "load_analysis", "frame_records",
        "store_upload_stream", "store_upload", "adopt_local_path", "start_analysis",
        "running_for", "stop_analysis", "cleanup_uploads")}
    finish = service.AnalysisRun._finish

    def _visible(session_id) -> bool:
        return OWN.can_view(current(), OWN.ANALYSIS, session_id)

    @functools.wraps(originals["stored_analyses"])
    def stored_analyses(*a, **k):
        return [d for d in originals["stored_analyses"](*a, **k) if _visible(_session_of(d))]

    @functools.wraps(originals["list_analyses"])
    def list_analyses(*a, **k):
        return [r for r in originals["list_analyses"](*a, **k) if _visible(r.get("session_id"))]

    @functools.wraps(originals["load_analysis"])
    def load_analysis(session_id, *a, **k):
        if not _visible(session_id):
            audit("load_analysis", "DENIED", current(), session_id)
            return None
        return originals["load_analysis"](session_id, *a, **k)

    @functools.wraps(originals["frame_records"])
    def frame_records(session_id, *a, **k):
        if not _visible(session_id):
            audit("frame_records", "DENIED", current(), session_id)
            return []
        return originals["frame_records"](session_id, *a, **k)

    def _staged(principal, stream, name, size):
        try:
            stored = STAGING.store_isolated(stream, name, size, service.UPLOAD_DIR,
                                            owner_id=principal.user_id,
                                            tenant_id=principal.tenant_id,
                                            max_bytes=service.MAX_UPLOAD_BYTES)
        except STAGING.UploadRefused as refusal:
            audit("upload", "REFUSED", principal, "", refusal.code)
            known = refusal.code if refusal.code in service.ERROR_MESSAGES else "VIDEO_INVALID"
            raise service.PipelineError(known, refusal.detail)
        OWN.claim(principal, OWN.VIDEO, stored["video_id"], via="upload")
        OWN.claim(principal, OWN.UPLOAD, stored["upload_id"], via="upload")
        audit("upload", "STORED", principal, stored["video_id"])
        return stored

    @functools.wraps(originals["store_upload_stream"])
    def store_upload_stream(uploaded, chunk: int = 1 << 22):
        principal = require(POLICY.UPLOAD_VIDEO, "upload")
        return _staged(principal, uploaded, getattr(uploaded, "name", "video"),
                       int(getattr(uploaded, "size", 0) or 0))

    @functools.wraps(originals["store_upload"])
    def store_upload(data: bytes, filename: str):
        principal = require(POLICY.UPLOAD_VIDEO, "upload")
        return _staged(principal, io.BytesIO(data), filename, len(data))

    @functools.wraps(originals["adopt_local_path"])
    def adopt_local_path(path: str):
        principal = require(POLICY.USE_SERVER_PATH, "adopt_local_path")
        refusal = server_path_refusal(path)
        if refusal:
            audit("adopt_local_path", "DENIED", principal, "", refusal)
            raise AccessDenied(POLICY.USE_SERVER_PATH, refusal)
        stored = originals["adopt_local_path"](path)
        OWN.claim(principal, OWN.VIDEO, stored["video_id"], via="server_path")
        audit("adopt_local_path", "ALLOWED", principal, stored["video_id"])
        return stored

    @functools.wraps(originals["start_analysis"])
    def start_analysis(video_id, *a, **k):
        principal = require(POLICY.RUN_ANALYSIS, "start_analysis", video_id)
        if not OWN.can_view(principal, OWN.VIDEO, video_id):
            audit("start_analysis", "DENIED", principal, video_id, "not the video's owner")
            raise AccessDenied(POLICY.RUN_ANALYSIS, "this video is not yours")
        run = originals["start_analysis"](video_id, *a, **k)
        run._access_principal = principal
        audit("start_analysis", "ALLOWED", principal, video_id)
        return run

    def _own_run(run) -> bool:
        principal, owner = current(), getattr(run, "_access_principal", None)
        if run is None or principal is None or owner is None:
            return False
        return owner.tenant_id == principal.tenant_id and (
            owner.user_id == principal.user_id or principal.can(POLICY.VIEW_ADMIN))

    @functools.wraps(originals["running_for"])
    def running_for(video_id):
        run = originals["running_for"](video_id)
        return run if _own_run(run) else None

    @functools.wraps(originals["stop_analysis"])
    def stop_analysis(video_id):
        if not _own_run(originals["running_for"](video_id)):
            audit("stop_analysis", "DENIED", current(), video_id)
            return False
        return originals["stop_analysis"](video_id)

    @functools.wraps(originals["cleanup_uploads"])
    def cleanup_uploads(*a, **k):
        require(POLICY.VIEW_ADMIN, "cleanup_uploads")
        return originals["cleanup_uploads"](*a, **k)

    @functools.wraps(finish)
    def _finish(self):
        outcome = finish(self)
        owner = getattr(self, "_access_principal", None)
        session_id = _session_of(self.result)
        if owner is not None and session_id:
            OWN.claim(owner, OWN.ANALYSIS, session_id, via="analysis_run")
            audit("analysis_finished", "CLAIMED", owner, session_id)
        return outcome

    for name, wrapped in (("stored_analyses", stored_analyses),
                          ("list_analyses", list_analyses), ("load_analysis", load_analysis),
                          ("frame_records", frame_records),
                          ("store_upload_stream", store_upload_stream),
                          ("store_upload", store_upload),
                          ("adopt_local_path", adopt_local_path),
                          ("start_analysis", start_analysis), ("running_for", running_for),
                          ("stop_analysis", stop_analysis),
                          ("cleanup_uploads", cleanup_uploads)):
        setattr(service, name, wrapped)
    service.AnalysisRun._finish = _finish
    _INSTALLED.update(service=service, originals=originals, finish=finish)
    _install_stores()
    _install_download_gate()
    return originals


# ------------------------------------------------------------------ server-side paths
IMPORT_DIR_ENV = "BADMINTON_SERVER_IMPORT_DIR"
MANAGED_STORAGE = os.path.join(ROOT, "outputs")


def _inside(path: str, folder: str) -> bool:
    try:
        return os.path.commonpath([os.path.normcase(path), os.path.normcase(folder)]) \
            == os.path.normcase(folder)
    except ValueError:                                     # different drives on Windows
        return False


def server_path_refusal(path: Any, env=None) -> Optional[str]:
    """
    Why a server-side path may not be adopted, or None.

    Adopting a path claims the video for the caller. Without this check a tenant OWNER or
    ADMIN could adopt another tenant's stored upload (its name is its content digest) and so
    gain that tenant's video. The managed storage under `outputs/` is therefore never
    adoptable, symbolic links are resolved first, and in a production deployment the path
    must lie inside the one folder named by BADMINTON_SERVER_IMPORT_DIR (no folder named:
    nothing is adoptable).
    """
    env = os.environ if env is None else env
    raw = str(path or "").strip().strip('"')
    if not raw or "\x00" in raw:
        return "SERVER_PATH_INVALID"
    real = os.path.realpath(os.path.abspath(raw))
    if _inside(real, os.path.realpath(MANAGED_STORAGE)):
        return "SERVER_PATH_IN_MANAGED_STORAGE"
    if IDENTITY.is_production(env):
        folder = str(env.get(IMPORT_DIR_ENV, "")).strip()
        if not folder:
            return "SERVER_IMPORT_DIR_NOT_CONFIGURED"
        if not _inside(real, os.path.realpath(os.path.abspath(folder))):
            return "SERVER_PATH_OUTSIDE_IMPORT_DIR"
    return None


# ------------------------------------------------------------------ the other stores
def _analysis_id_of(analysis: Any) -> str:
    if isinstance(analysis, dict):
        return str(analysis.get("session_id") or "")
    return str(analysis or "")


def _may_edit(session_id: str, action: str):
    """The principal, when it may change this analysis's metadata; else None (logged)."""
    principal = current()
    if principal is None or not principal.can(POLICY.EDIT_METADATA) \
            or not OWN.can_view(principal, OWN.ANALYSIS, session_id):
        audit(action, "DENIED", principal, session_id, "missing " + POLICY.EDIT_METADATA)
        return None
    return principal


def _install_stores() -> None:
    """
    Ownership checks in front of the two stores that are keyed by analysis id and were read
    and written directly: the display-name store and the scoreboard store.

    Reads of a record the caller may not see return what "nothing stored" returns. Writes
    are refused: the name store reports `saved: False` (the page already shows that as "not
    saved"), the scoreboard store raises AccessDenied.
    """
    from streamlit_app.services import player_display_service as names
    from src.scoreboard import store as scoreboard

    saved: Dict[str, Any] = {"names": names, "scoreboard": scoreboard, "originals": {}}
    keep = saved["originals"]

    def _visible(session_id: str) -> bool:
        return OWN.can_view(current(), OWN.ANALYSIS, session_id)

    keep["assign_name"] = names.assign_name
    keep["assigned_names"] = names.assigned_names

    @functools.wraps(keep["assign_name"])
    def assign_name(analysis, track_id, name):
        session_id = _analysis_id_of(analysis)
        principal = _may_edit(session_id, "rename_player")
        if principal is None:
            return {"service_version": getattr(names, "SERVICE_VERSION", None), "key": None,
                    "name": None, "saved": False, "refused": "ACCESS_DENIED",
                    "video_id": None, "analysis_id": session_id, "track_id": str(track_id)}
        audit("rename_player", "ALLOWED", principal, session_id)
        with _NAME_STORE_LOCK:
            return keep["assign_name"](analysis, track_id, name)

    @functools.wraps(keep["assigned_names"])
    def assigned_names(analysis):
        if not _visible(_analysis_id_of(analysis)):
            return {}
        return keep["assigned_names"](analysis)

    names.assign_name, names.assigned_names = assign_name, assigned_names

    absent = {"load": lambda: None, "load_calibration": lambda: None,
              "labelled_frames": lambda: []}
    for name in absent:
        keep["sb_" + name] = getattr(scoreboard, name)

        def _read(analysis_id, *a, _name=name, **k):
            if not _visible(str(analysis_id or "")):
                return absent[_name]()
            return keep["sb_" + _name](analysis_id, *a, **k)
        setattr(scoreboard, name, functools.wraps(keep["sb_" + name])(_read))

    keep["sb_templates_for"] = scoreboard.templates_for

    @functools.wraps(keep["sb_templates_for"])
    def templates_for(analysis_id, *a, **k):
        if not _visible(str(analysis_id or "")):
            from src.scoreboard import ocr as _ocr
            return _ocr.font_templates()          # what an analysis with no templates gets
        return keep["sb_templates_for"](analysis_id, *a, **k)
    scoreboard.templates_for = templates_for

    for name in ("save_calibration", "add_labelled_frame", "run", "build_templates"):
        keep["sb_" + name] = getattr(scoreboard, name)

        def _write(target, *a, _name=name, **k):
            session_id = _analysis_id_of(target)
            if _may_edit(session_id, "scoreboard_" + _name) is None:
                raise AccessDenied(POLICY.EDIT_METADATA, "not permitted")
            return keep["sb_" + _name](target, *a, **k)
        setattr(scoreboard, name, functools.wraps(keep["sb_" + name])(_write))

    _INSTALLED["stores"] = saved


def _uninstall_stores() -> None:
    saved = _INSTALLED.get("stores")
    if not saved:
        return
    for name, original in saved["originals"].items():
        if name.startswith("sb_"):
            setattr(saved["scoreboard"], name[3:], original)
        else:
            setattr(saved["names"], name, original)


# ------------------------------------------------------------------ downloads
DOWNLOAD_REFUSED = "🔒 Your role cannot download exports."


def _install_download_gate() -> None:
    """
    Every download on every page goes through Streamlit's `download_button`. Its data is
    handed to the server's media store when the button is drawn, so hiding the button in
    the browser would not be a check. This replaces the method: for a principal without the
    export permission the data is never registered and a notice is drawn instead.
    """
    try:
        import streamlit as st
        from streamlit.delta_generator import DeltaGenerator
    except Exception:                                                     # noqa: BLE001
        return
    original = DeltaGenerator.download_button
    if getattr(original, "_access_gate", False):
        return

    @functools.wraps(original)
    def download_button(self, label, *a, **k):
        principal = current()
        if principal is None or not principal.can(POLICY.EXPORT_REPORT):
            audit("download", "DENIED", principal, str(label)[:80],
                  "missing " + POLICY.EXPORT_REPORT)
            self.caption(DOWNLOAD_REFUSED)
            return False
        audit("download", "ALLOWED", principal, str(label)[:80])
        return original(self, label, *a, **k)

    download_button._access_gate = True
    DeltaGenerator.download_button = download_button
    module_level = getattr(st, "download_button", None)
    _INSTALLED["download"] = {"original": original, "module_level": module_level, "st": st,
                              "cls": DeltaGenerator}
    main = getattr(module_level, "__self__", None)
    if main is not None:
        st.download_button = download_button.__get__(main, type(main))


def _uninstall_download_gate() -> None:
    saved = _INSTALLED.get("download")
    if not saved:
        return
    saved["cls"].download_button = saved["original"]
    if saved["module_level"] is not None:
        saved["st"].download_button = saved["module_level"]


def uninstall() -> None:
    service = _INSTALLED.get("service")
    if service is None:
        return
    for name, original in _INSTALLED["originals"].items():
        setattr(service, name, original)
    service.AnalysisRun._finish = _INSTALLED["finish"]
    _uninstall_stores()
    _uninstall_download_gate()
    _INSTALLED.clear()


def installed() -> bool:
    return bool(_INSTALLED.get("service"))


# ------------------------------------------------------------------ the page gate
def enter(st, headers=None, oidc_user=None, server_address=None, env=None):
    """
    Resolve and check the caller for this script run. Returns a Principal or Denied.

    Stores the principal in this browser session's state (which no other session can read)
    and applies the session lifetime. On any denial the stored principal is removed.
    """
    resolved = IDENTITY.resolve(headers, env, oidc_user, server_address)
    if isinstance(resolved, IDENTITY.Principal):
        resolved = IDENTITY.check_session(st.session_state, resolved, env=env)
    if isinstance(resolved, IDENTITY.Denied):
        st.session_state.pop(STATE_KEY, None)
        audit("enter", "DENIED", None, "", resolved.reason)
        return resolved
    if st.session_state.get(STATE_KEY) != resolved:
        audit("enter", "ALLOWED", resolved)
    st.session_state[STATE_KEY] = resolved
    return resolved
