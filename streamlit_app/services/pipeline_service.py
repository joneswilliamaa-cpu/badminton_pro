"""
Pipeline service: upload handling, video validation, and driving the existing pipeline.

NOTHING HERE READS A VIDEO THE RIGHTS RECORDS DO NOT CLEAR (video_eligibility_service).

THIS LAYER RUNS NO INFERENCE.
    Every detection, track, pose, contact, shot and rally comes from
    `scripts/analyse_video.py`, which drives `src.unified_pipeline`. Nothing here reopens a
    model or re-implements a detector; this module starts a subprocess, reads its progress
    protocol, and hands the structured result upwards.

WHAT VIDEO VALIDATION VALIDATES
    The FILE, not the content. It answers "can this be decoded, at what resolution and
    frame rate". It does NOT answer "is this badminton": this pipeline measured court
    validity as a sport discriminator and it failed - 1% on football, 2% on real 1080p
    badminton - so the sport is DECLARED by the operator and never inferred.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
UPLOAD_DIR = os.path.join(ROOT, "outputs", "uploads")
ANALYSIS_DIR = os.path.join(ROOT, "outputs", "analysis")
ANNOTATED_DIR = os.path.join(ROOT, "outputs", "annotated")

ALLOWED_EXTENSIONS = (".mp4", ".mov", ".avi", ".mkv")
MAX_UPLOAD_BYTES = 2 * 1024 * 1024 * 1024          # 2 GB
_SAFE = re.compile(r"[^A-Za-z0-9._-]+")

# The user-facing stage list. One pass, not fifteen: the pipeline traverses the video once
# and runs every stage on each frame. This list reports what each stage produced.
STAGES: Tuple[Tuple[str, str, str], ...] = (
    ("upload", "Upload", "MEASURED"),
    ("video_validation", "Video validation", "MEASURED"),
    ("court_detection", "Court", "MEASURED"),
    ("player_tracking", "Player tracking", "MEASURED"),
    ("pose", "Pose", "MEASURED"),
    ("racket_detection", "Racket", "MEASURED"),
    ("shuttle_detection", "Shuttle", "MEASURED"),
    ("contact_events", "Contact", "NOT_VALIDATED"),
    ("attribution", "Attribution", "NOT_VALIDATED"),
    ("shot_analysis", "Shot analysis", "NOT_VALIDATED"),
    ("rally_analysis", "Rally analysis", "NOT_VALIDATED"),
    ("player_performance", "Player analytics", "MEASURED"),
    ("match_analytics", "Match analytics", "NOT_VALIDATED"),
    ("llm", "LLM", "NOT_VALIDATED"),
)

# The three real states of a domain declaration. "Not badminton" is a declaration too:
# the operator is asserting something about the footage, and the pipeline needs a named
# sport to record it against. Declaring nothing is the third, separate state.
DOMAIN_CHOICES: Tuple[Tuple[str, str, bool], ...] = (
    ("Badminton", "badminton", True),
    ("Another sport (not badminton)", "other_sport", True),
    ("Not declared", "", False),
)


def domain_selection(label: str) -> Tuple[str, bool]:
    """Map a dropdown label to (sport, declared). Unknown labels declare nothing."""
    for text, sport, declared in DOMAIN_CHOICES:
        if text == label:
            return sport, declared
    return "", False


# Failure codes a user can act on. A stack trace is not one of those.
ERROR_MESSAGES: Dict[str, str] = {
    "VIDEO_INVALID": "This file could not be decoded as a video.",
    "VIDEO_TOO_LARGE": "This file exceeds the upload size limit.",
    "VIDEO_TYPE_REFUSED": "This file type is not accepted.",
    "VIDEO_NOT_ELIGIBLE": "The project's rights records do not clear this video, so nothing may "
                          "read it.",
    "PIPELINE_FAILED": "The analysis did not complete. Technical details are below.",
    "ANALYSIS_TIMEOUT": "The analysis exceeded its time limit and was stopped.",
    "ANALYSIS_STOPPED": "The analysis was stopped before it finished.",
    "ALREADY_RUNNING": "An analysis for this video is already running.",
    "MODEL_ABSENT": "The declared language model is not installed, so AI analysis is "
                    "disabled. Everything else still works.",
    "EVIDENCE_UNAVAILABLE": "The evidence needed for this view was not produced.",
    "NO_SHUTTLE_DETECTED": "The shuttle was not found in this footage.",
    "COURT_INVALID": "No valid court geometry was found, so court-referenced metrics "
                     "are unavailable.",
    "AMBIGUOUS_PLAYER": "More than one player matches that description.",
}


class PipelineError(RuntimeError):
    """A failure with a code the dashboard can render as a sentence."""

    def __init__(self, code: str, detail: str = ""):
        self.code = code
        self.detail = detail
        super().__init__(f"{code}: {detail}"[:400])


# ============================================================ eligibility
def not_eligible(answer: Dict[str, Any]) -> "PipelineError":
    return PipelineError("VIDEO_NOT_ELIGIBLE", ", ".join(answer.get("reasons") or []))


def require_eligible_upload(stored: Dict[str, Any]) -> Dict[str, Any]:
    """After an upload is stored: its digest must be a cleared record's, or the file is removed.

    An upload has no identity until its bytes are hashed, so this is the one hash ahead of the
    answer. The panels offer no upload box unless `processing_status` says a video is cleared, so
    it never runs while none is, and bytes that match no clearance do not stay on disk."""
    from streamlit_app.services import video_eligibility_service as VE
    answer = VE.check_path(stored["path"])
    if answer["state"] != VE.CLEARED:
        try:
            inside = os.path.commonpath([os.path.abspath(stored["path"]), UPLOAD_DIR]) == UPLOAD_DIR
        except ValueError:                      # another drive: not in the upload folder
            inside = False
        if inside:
            os.remove(stored["path"])
        raise not_eligible(answer)
    return {**stored, "licence_notices": answer.get("licence_notices") or [],
            "product_cleared": answer.get("product_cleared", answer.get("basis") != VE.BASIS_POLICY)}


# ============================================================ upload safety
def safe_filename(name: str) -> str:
    """
    Strip everything that could escape the upload directory.

    Path separators, parent references and control characters all go. The result is used
    only as a display label; identity comes from the content digest, never the name.
    """
    base = os.path.basename(str(name or "video"))
    base = base.replace("\\", "_").replace("/", "_")
    base = _SAFE.sub("_", base).strip("._") or "video"
    return base[:120]


def streamlit_upload_limit_mb() -> Optional[int]:
    """What Streamlit will actually accept, as opposed to what this module would like."""
    try:
        from streamlit import config as _cfg
        return int(_cfg.get_option("server.maxUploadSize"))
    except Exception:                                                     # noqa: BLE001
        return None


def store_upload_stream(uploaded, chunk: int = 1 << 22) -> Dict[str, Any]:
    """
    Store an uploaded file WITHOUT copying it whole into memory, and hash it as it goes.

    Streamlit hands back a file-like object. Reading it in chunks keeps peak memory to one
    chunk rather than a second full copy of the video, and the digest falls out of the
    same pass.
    """
    name = getattr(uploaded, "name", "video")
    size = int(getattr(uploaded, "size", 0) or 0)
    if size > MAX_UPLOAD_BYTES:
        raise PipelineError("VIDEO_TOO_LARGE",
                            f"{size / 1e9:.2f} GB exceeds the "
                            f"{MAX_UPLOAD_BYTES / 1e9:.0f} GB limit")
    clean = safe_filename(name)
    ext = os.path.splitext(clean)[1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise PipelineError("VIDEO_TYPE_REFUSED",
                            f"{ext or 'no extension'} is not in {ALLOWED_EXTENSIONS}")
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    # One isolated lifecycle PER UPLOAD, shared with the multi-user entry (defect O9). The
    # old staging name, `.incoming_<pid><ext>`, was shared by every session of the process,
    # so two uploads at once wrote into each other's file. The content-signature check is
    # enforced here too (owner decision 1e, N5), as on the multi-user path.
    from streamlit_app.security import upload_staging as _staging
    try:
        stored = _staging.store_isolated(
            uploaded, clean, size, UPLOAD_DIR, max_bytes=MAX_UPLOAD_BYTES, chunk=chunk,
            content_check=True,
            root=os.environ.get(_staging.STAGING_ENV) or os.path.join(UPLOAD_DIR, "staging"))
    except _staging.UploadRefused as refusal:
        raise PipelineError(refusal.code if refusal.code in ERROR_MESSAGES else "VIDEO_INVALID",
                            refusal.detail)
    return {"path": stored["path"], "video_id": stored["video_id"], "display_name": clean,
            "bytes": stored["bytes"], "extension": ext, "upload_id": stored["upload_id"]}


def store_upload(data: bytes, filename: str) -> Dict[str, Any]:
    """
    Write an uploaded file to a safe location under a deterministic, digest-based name.

    The digest is the identity. Two uploads of the same bytes under different names are
    the same video, and the same name with different bytes is not.
    """
    if len(data) > MAX_UPLOAD_BYTES:
        raise PipelineError("VIDEO_TOO_LARGE",
                            f"{len(data) / 1e9:.2f} GB exceeds the "
                            f"{MAX_UPLOAD_BYTES / 1e9:.0f} GB limit")
    clean = safe_filename(filename)
    ext = os.path.splitext(clean)[1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise PipelineError("VIDEO_TYPE_REFUSED",
                            f"{ext or 'no extension'} is not in {ALLOWED_EXTENSIONS}")
    dig = hashlib.sha256(data).hexdigest()[:32]
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    path = os.path.join(UPLOAD_DIR, f"{dig}{ext}")
    # Path traversal check on the resolved path, not on the input string.
    if os.path.commonpath([os.path.abspath(path), UPLOAD_DIR]) != UPLOAD_DIR:
        raise PipelineError("VIDEO_TYPE_REFUSED", "resolved outside the upload directory")
    if not os.path.exists(path) or os.path.getsize(path) != len(data):
        with open(path, "wb") as f:
            f.write(data)
    return {"path": path, "video_id": dig, "display_name": clean,
            "bytes": len(data), "extension": ext}


def adopt_local_path(path: str) -> Dict[str, Any]:
    """Use a file already on this machine. Digested the same way an upload is."""
    path = os.path.abspath(str(path).strip().strip('"'))
    if not os.path.isfile(path):
        raise PipelineError("VIDEO_INVALID", "no file at that path")
    ext = os.path.splitext(path)[1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise PipelineError("VIDEO_TYPE_REFUSED", f"{ext} is not in {ALLOWED_EXTENSIONS}")
    from streamlit_app.services import video_eligibility_service as VE
    answer = VE.check_path(path)
    if answer["state"] != VE.CLEARED:
        raise not_eligible(answer)
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for c in iter(lambda: f.read(1 << 22), b""):
            h.update(c)
    return {"path": path, "video_id": h.hexdigest()[:32],
            "display_name": safe_filename(os.path.basename(path)),
            "bytes": os.path.getsize(path), "extension": ext,
            "licence_notices": answer.get("licence_notices") or [],
            "product_cleared": answer.get("product_cleared",
                                          answer.get("basis") != VE.BASIS_POLICY)}


# ============================================================ validation
def validate_video(path: str) -> Dict[str, Any]:
    """Decode-level validation. Every field is observed, none is assumed from the name."""
    out: Dict[str, Any] = {
        "path": path, "filename": os.path.basename(path),
        "exists": os.path.isfile(path),
        "bytes": os.path.getsize(path) if os.path.isfile(path) else None,
        "checks": {}, "content_claim": "NOT_DECLARED",
        "content_claim_note":
            "this covers the FILE only. Whether the footage is badminton is declared by "
            "the operator: court validity was measured as a sport discriminator and "
            "failed (1% on football, 2% on real 1080p badminton), so the system cannot "
            "tell and does not guess.",
    }
    if not out["exists"]:
        return {**out, "valid": False, "error_code": "VIDEO_INVALID",
                "reason": "file does not exist"}
    if out["bytes"] == 0:
        return {**out, "valid": False, "error_code": "VIDEO_INVALID",
                "reason": "file is empty"}
    if os.path.splitext(path)[1].lower() not in ALLOWED_EXTENSIONS:
        return {**out, "valid": False, "error_code": "VIDEO_INVALID",
                "reason": "this is not one of the accepted video types"}
    from streamlit_app.services import video_eligibility_service as VE
    answer = VE.check_path(path)
    if answer["state"] != VE.CLEARED:
        return {**out, "valid": False, "error_code": "VIDEO_NOT_ELIGIBLE",
                "reason": ", ".join(answer.get("reasons") or []), "eligibility": answer}
    try:
        import cv2
    except ImportError:
        return {**out, "valid": False, "error_code": "VIDEO_INVALID",
                "reason": "OpenCV is unavailable, so nothing can be decoded here"}

    cap = cv2.VideoCapture(path)
    opened = bool(cap.isOpened())
    out["checks"]["opens"] = opened
    if not opened:
        cap.release()
        return {**out, "valid": False, "error_code": "VIDEO_INVALID",
                "reason": "the decoder could not open this file. It may be corrupt, "
                          "truncated, or in a codec this build does not carry."}
    fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
    w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
    h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
    nframes = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    raw = int(cap.get(cv2.CAP_PROP_FOURCC) or 0)
    fourcc = "".join(chr((raw >> (8 * i)) & 0xFF) for i in range(4)).strip()
    ok, _frame = cap.read()
    cap.release()

    out["checks"].update({"decodes_a_frame": bool(ok), "has_fps": fps > 0,
                          "has_dimensions": w > 0 and h > 0})
    out.update({
        "fps": round(fps, 3) if fps > 0 else None,
        "width": w or None, "height": h or None,
        "resolution": f"{w}x{h}" if w and h else None,
        "frame_count": nframes or None,
        "duration_seconds": (round(nframes / fps, 2)
                             if fps > 0 and nframes > 0 else None),
        "codec": fourcc or None,
        "frame_count_provenance":
            "DECLARED_BY_CONTAINER - not verified by decoding every frame, and often "
            "wrong on trimmed or streamed files",
    })
    failed = [k for k, v in out["checks"].items() if not v]
    out["valid"] = not failed
    out["failed_checks"] = failed
    if failed:
        out["error_code"] = "VIDEO_INVALID"
        out["reason"] = f"failed {failed}"
    return out


def estimate_runtime(seconds_of_footage: float, fps: Optional[float],
                     measured_fps: float = 3.1) -> Dict[str, Any]:
    """
    Predicted duration from MEASURED throughput, not an optimistic constant.

    3.1 fps is what real clips achieved on this machine. A user told "about 30 seconds"
    who waits four minutes assumes something broke.
    """
    if not fps or fps <= 0:
        return {"frames": None, "estimate_seconds": None,
                "note": "frame rate unknown, so no estimate is possible"}
    frames = int(round(seconds_of_footage * fps))
    return {"frames": frames, "measured_throughput_fps": measured_fps,
            "estimate_seconds": round(frames / measured_fps, 1),
            "source_fps": fps,
            "note": f"{frames} frames at a measured {measured_fps} fps. This pipeline "
                    f"runs at roughly a tenth of real time; the shuttle detector alone "
                    f"costs about 203 ms per frame."}


# ============================================================ running
_RUNNING: Dict[str, "AnalysisRun"] = {}
_LOCK = threading.Lock()


class AnalysisRun:
    """
    One analysis of one video. Owns the subprocess and its progress.

    Concurrency is refused rather than queued: two runs of the same video would compete
    for the same GPU and write the same artefacts, and the second result would silently
    depend on which finished last.
    """

    def __init__(self, video_id: str, path: str, seconds: float, start: float,
                 sport: str, declared: bool, annotate: bool = False,
                 overlays: Optional[Dict[str, bool]] = None):
        self.video_id = video_id
        self.path = path
        self.args = {"seconds": seconds, "start": start, "sport": sport,
                     "declared": declared, "annotate": annotate,
                     "overlays": dict(overlays or {})}
        self.analysis_id = hashlib.sha256(
            json.dumps({"v": video_id, **self.args}, sort_keys=True,
                       default=str).encode()).hexdigest()[:16]
        self.progress: Dict[str, Any] = {"frames": 0, "total": None, "phase": "starting"}
        self.result: Optional[Dict[str, Any]] = None
        self.error: Optional[Dict[str, Any]] = None
        self.log: List[str] = []
        self.proc: Optional[subprocess.Popen] = None
        self.started = time.time()
        self.finished: Optional[float] = None
        self.stopped = False

    # -------------------------------------------------- command
    def command(self) -> List[str]:
        cmd = [sys.executable, "-u",
               os.path.join(ROOT, "scripts", "analyse_video.py"),
               "--video", self.path,
               "--seconds", str(float(self.args["seconds"])),
               "--start", str(float(self.args["start"])),
               "--declared", "1" if self.args["declared"] else "0"]
        # A sport is named only when something was declared. Sending a sport alongside
        # declared=0 is a contradiction the pipeline validator refuses, correctly.
        if self.args["declared"] and self.args["sport"]:
            cmd += ["--sport", str(self.args["sport"])]
        if self.args["annotate"]:
            cmd += ["--annotate", os.path.join(ANNOTATED_DIR,
                                               f"{self.video_id}_{self.analysis_id}.mp4")]
            for k, v in (self.args["overlays"] or {}).items():
                cmd += [f"--draw-{k}", "1" if v else "0"]
        return cmd

    # -------------------------------------------------- execution
    def run(self, on_progress: Optional[Callable[[dict], None]] = None,
            timeout_seconds: float = 3600.0) -> Dict[str, Any]:
        from streamlit_app.services import video_eligibility_service as VE
        answer = VE.check_path(self.path)
        if answer["state"] != VE.CLEARED:
            self.error = {"code": "VIDEO_NOT_ELIGIBLE",
                          "detail": ", ".join(answer.get("reasons") or [])}
            return self._finish()
        cmd = self.command()
        # The script checks the video again in its own process. It must ask about the same use
        # this process asked about (an evaluation dashboard asks `evaluation`); without this it
        # asked `product`, and a video cleared for evaluation failed as an unexplained exit 3.
        env = dict(os.environ)
        if VE.process_use():
            env[VE.ENV_USE] = VE.process_use()
        try:
            self.proc = subprocess.Popen(
                cmd, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace", bufsize=1, env=env)
        except OSError as exc:
            self.error = {"code": "PIPELINE_FAILED", "detail": str(exc)[:300]}
            return self._finish()

        for line in self.proc.stdout:
            line = line.rstrip()
            if time.time() - self.started > timeout_seconds:
                self.stop()
                self.error = {"code": "ANALYSIS_TIMEOUT",
                              "detail": f"exceeded {timeout_seconds:.0f}s"}
                break
            if line.startswith("@@PROGRESS@@"):
                try:
                    self.progress = json.loads(line[len("@@PROGRESS@@"):])
                    if on_progress:
                        on_progress(self.progress)
                except ValueError:
                    pass
            elif line.startswith("@@RESULT@@"):
                try:
                    self.result = json.loads(line[len("@@RESULT@@"):])
                except ValueError:
                    self.error = {"code": "PIPELINE_FAILED",
                                  "detail": "result record was not valid JSON"}
            elif line.startswith("@@REFUSED@@"):
                # the script's own rights check refused the video: say so, with its reasons,
                # instead of reporting a bare non-zero exit
                try:
                    refused = json.loads(line[len("@@REFUSED@@"):])
                except ValueError:
                    refused = {}
                self.error = {"code": refused.get("code") or "VIDEO_NOT_ELIGIBLE",
                              "detail": ", ".join(refused.get("reasons") or [])
                              or "refused by the analysis script's rights check"}
            else:
                self.log.append(line)
                if len(self.log) > 400:
                    self.log.pop(0)
        self.proc.wait()
        if self.stopped and self.result is None:
            self.error = {"code": "ANALYSIS_STOPPED", "detail": "stopped by the operator"}
        elif self.result is None and self.error is None:
            # the last thing the script printed is usually the exception that stopped it
            last = next((ln.strip() for ln in reversed(self.log) if ln.strip()), "")
            self.error = {"code": "PIPELINE_FAILED",
                          "detail": f"exit {self.proc.returncode}; no result record"
                                    + (f" (last output: {last[:300]})" if last else "")}
        return self._finish()

    def _finish(self) -> Dict[str, Any]:
        self.finished = time.time()
        with _LOCK:
            _RUNNING.pop(self.video_id, None)
        # A finished run's result goes straight into the session, so it gets the same
        # canonical-player view a loaded analysis gets: without this, the page right after an
        # analysis showed the identity layer's participants (5 on a doubles match) and a reload
        # showed the four slots.
        result = self.result
        if isinstance(result, dict):
            from streamlit_app.services import doubles_slot_service as DSS
            result = DSS.view(result)
        return {"ok": self.result is not None, "analysis_id": self.analysis_id,
                "result": result, "error": self.error,
                "log_tail": self.log[-25:], "wall_seconds": round(
                    self.finished - self.started, 2)}

    def stop(self) -> None:
        self.stopped = True
        if self.proc and self.proc.poll() is None:
            try:
                self.proc.terminate()
            except OSError:
                pass


def start_analysis(video_id: str, path: str, seconds: float, start: float, sport: str,
                   declared: bool, annotate: bool = False,
                   overlays: Optional[Dict[str, bool]] = None) -> AnalysisRun:
    """Refuse a second concurrent run of the same video rather than queueing it."""
    with _LOCK:
        if video_id in _RUNNING:
            raise PipelineError("ALREADY_RUNNING",
                                "an analysis of this video is already in progress")
        run = AnalysisRun(video_id, path, seconds, start, sport, declared, annotate,
                          overlays)
        _RUNNING[video_id] = run
    return run


def running_for(video_id: str) -> Optional[AnalysisRun]:
    with _LOCK:
        return _RUNNING.get(video_id)


def stop_analysis(video_id: str) -> bool:
    with _LOCK:
        run = _RUNNING.get(video_id)
    if run is None:
        return False
    run.stop()
    return True


# ============================================================ stored results
def stored_analyses() -> List[Dict[str, Any]]:
    """Every completed analysis on disk, newest first."""
    if not os.path.isdir(ANALYSIS_DIR):
        return []
    out = []
    for name in sorted(os.listdir(ANALYSIS_DIR), reverse=True):
        if not name.endswith(".json"):
            continue
        try:
            with open(os.path.join(ANALYSIS_DIR, name), encoding="utf-8") as f:
                doc = json.load(f)
        except (OSError, ValueError):
            continue
        out.append(doc)
    return out


def load_analysis(session_id: str) -> Optional[Dict[str, Any]]:
    p = os.path.join(ANALYSIS_DIR, f"{session_id}.json")
    if not os.path.isfile(p):
        return None
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def frame_records(session_id: str, limit: int = 100000) -> List[dict]:
    """Per-frame records from a completed analysis. Read lazily, never held in session."""
    p = os.path.join(ANALYSIS_DIR, f"{session_id}.jsonl")
    if not os.path.isfile(p):
        return []
    out: List[dict] = []
    with open(p, encoding="utf-8") as f:
        for i, line in enumerate(f):
            if i >= limit:
                break
            try:
                out.append(json.loads(line))
            except ValueError:
                continue
    # Persistent player identity: each frame player gains `player_id` (a confirmed match
    # participant, or None) from the analysis's stored resolution. `local_track_id` is left
    # exactly as recorded - the two ids are never conflated.
    try:
        from streamlit_app.services import player_identity_service as PIDS
        PIDS.annotate_frames(out, PIDS.resolution_for_session(session_id))
    except Exception:                                                     # noqa: BLE001
        pass
    return out


def cleanup_uploads(keep_video_ids: Optional[List[str]] = None,
                    older_than_seconds: float = 86400.0) -> Dict[str, Any]:
    """Remove old uploads. Anything still referenced by a session is kept."""
    keep = set(keep_video_ids or [])
    removed, kept = [], []
    if not os.path.isdir(UPLOAD_DIR):
        return {"removed": [], "kept": []}
    now = time.time()
    for name in os.listdir(UPLOAD_DIR):
        p = os.path.join(UPLOAD_DIR, name)
        vid = os.path.splitext(name)[0]
        if vid in keep or (now - os.path.getmtime(p)) < older_than_seconds:
            kept.append(name)
            continue
        try:
            os.remove(p)
            removed.append(name)
        except OSError:
            kept.append(name)
    return {"removed": removed, "kept": kept}



def identity_records(analysis=None):
    """
    Deprecated alias. The loader lives in `identity_service` so that adding it does not
    require restarting a running dashboard - Streamlit does not re-import modules that
    are already in sys.modules, and a restart discards the operator's uploaded video.
    """
    from streamlit_app.services import identity_service as _IDS
    return _IDS.identity_records(analysis)


def list_analyses():
    """
    Every completed analysis on disk, newest first, as (session_id, label, path).

    Analyses are already persisted; before this there was no way to get one back into
    the UI without re-running inference, so restarting the server threw away work that
    was sitting in `outputs/analysis/` the whole time.
    """
    import glob as _glob
    rows = []
    # ANALYSIS_DIR, the folder the analysis script writes to (one definition, not a second copy)
    for path in _glob.glob(os.path.join(ANALYSIS_DIR, "*.json")):
        try:
            with open(path, encoding="utf-8") as f:
                doc = json.load(f)
        except (OSError, ValueError):
            continue
        if not doc.get("session_id"):
            continue
        # listed with the player count its cards will show (four doubles / two singles slots)
        from streamlit_app.services import doubles_slot_service as DSS
        if DSS.canonical_mode(doc):
            doc = DSS.view(doc)
        rows.append({
            "session_id": doc["session_id"],
            "path": path,
            "declared_sport": doc.get("declared_sport"),
            "frames": doc.get("frames"),
            "players": len(doc.get("players") or []),
            "video": os.path.basename(str(doc.get("video") or "")),
            "mtime": os.path.getmtime(path),
        })
    rows.sort(key=lambda r: -r["mtime"])
    return rows


def load_analysis(session_id):
    """One analysis by session id, or None. Reads what the run wrote; computes nothing.
    The canonical-player view (doubles_slot_service.view) is applied by the dashboard's own
    entry - app.py, state.context, player_performance_service.all_bundles - not here, so a
    loaded analysis is exactly the stored one (test_64 of the interactive dashboard)."""
    for row in list_analyses():
        if row["session_id"] == session_id:
            try:
                with open(row["path"], encoding="utf-8") as f:
                    return json.load(f)
            except (OSError, ValueError):
                return None
    return None
