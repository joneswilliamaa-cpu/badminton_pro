"""
Assisted identity for the dashboard: run the persistent identity manager on a WORKING COPY,
show a person what it is unsure of, record their answer, apply it.

    review_resolution(analysis)    the working copy for this video, or None
    run(analysis)                  (re-)resolve with mode `persistent` and every answer so far
    confirm(...)                   append a person's answer (never overwrites)
    revoke(...)                    withdraw one (append-only as well)
    crops(video, frames)           the representative frames, cropped, for display

The production analysis (outputs/analysis/<session>.json, resolved with the configured mode -
`legacy`) is NEVER modified here: the working copy lives in outputs/identity_review/ and the
answers in the append-only confirmation store. Production stays what the configuration says.
"""
from __future__ import annotations

import importlib.util
import json
import os
import sys
from typing import Any, Dict, List, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.identity import identity_confirmations as IC                  # noqa: E402
from src.identity import player_identity as PI                         # noqa: E402

# Environment overrides exist for sandboxed instances (verification, demos): a sandbox never
# writes the real working copies or the real store.
REVIEW_DIR = os.environ.get("IDENTITY_REVIEW_DIR") or os.path.join(ROOT, "outputs",
                                                                    "identity_review")
BACKUP_DIR = os.path.join(ROOT, "outputs", "analysis_pre_identity")
# None = the configured `persistent.confirmations_dir`. ONE store: the screen writes answers
# where the resolver reads them (run() passes this directory into the configuration).
CONFIRMATIONS_DIR: Optional[str] = os.environ.get("IDENTITY_CONFIRMATIONS_DIR") or None
CHOICE_NEW, CHOICE_IGNORE = "New player", "Not a player"


def _store(cfg: Optional[dict] = None) -> IC.ConfirmationStore:
    if CONFIRMATIONS_DIR:
        return IC.ConfirmationStore(CONFIRMATIONS_DIR)
    pc = (cfg or PI.merge_config({"mode": "persistent"}))["persistent"]
    d = pc["confirmations_dir"]
    return IC.ConfirmationStore(d if os.path.isabs(d) else os.path.join(ROOT, d))


def _path(session_id: str, review_dir: Optional[str] = None) -> str:
    safe = "".join(ch if ch.isalnum() or ch in "-_." else "_" for ch in str(session_id))
    return os.path.join(review_dir or REVIEW_DIR, f"{safe}.json")


def review_resolution(analysis: Optional[dict], review_dir: Optional[str] = None
                      ) -> Optional[dict]:
    """The working copy for this video - only if it was made from the same frame records."""
    if not analysis or not analysis.get("session_id"):
        return None
    p = _path(analysis["session_id"], review_dir)
    if not os.path.exists(p):
        return None
    try:
        with open(p, encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return None
    if doc.get("jsonl") != analysis.get("jsonl"):
        return None
    pid = doc.get("player_identity") or {}
    return doc if pid.get("identity_version") == "persistent" else None


def _production_config() -> dict:
    spec = importlib.util.spec_from_file_location(
        "resolve_player_identity", os.path.join(ROOT, "scripts", "resolve_player_identity.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.production_config()


def run(analysis: dict, review_dir: Optional[str] = None, cfg: Optional[dict] = None,
        base: Optional[dict] = None) -> dict:
    """Resolve the video with mode `persistent` and every recorded answer; save the working
    copy. Perception is not re-run (identity is a post-pass over the stored frame records)."""
    from src.components import player_identity as CPI
    cfg = CPI.with_identity_mode(cfg or _production_config(), PI.MODE_PERSISTENT)
    sec = cfg["player_identity"]
    sec["persistent"] = dict(sec.get("persistent") or {}, confirmations_dir=_store().root)
    if base is None:
        sid = analysis.get("session_id")
        bk = os.path.join(BACKUP_DIR, f"{sid}.json") if sid else None
        if bk and os.path.exists(bk):
            with open(bk, encoding="utf-8") as fh:
                base = json.load(fh)
            if base.get("jsonl") != analysis.get("jsonl"):
                base = analysis
        else:
            base = analysis
    out = CPI.resolve_analysis(base, cfg)
    p = _path(analysis["session_id"], review_dir)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".part"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=1, default=str)
    os.replace(tmp, p)
    return out


def review(doc: dict) -> dict:
    return ((doc.get("player_identity") or {}).get("persistent") or {}).get("review") or {}


def status_summary(doc: dict) -> Dict[str, int]:
    """AI inferred / AI uncertain / User confirmed - by track segment and by time."""
    rows = (doc.get("player_identity") or {}).get("track_map") or []
    out = {"ai_inferred": 0, "ai_uncertain": 0, "user_confirmed": 0, "not_a_player": 0}
    for e in rows:
        p = e.get("provenance") or {}
        if p.get("source") in ("USER_CONFIRMED", "USER_REFERENCE"):
            out["user_confirmed"] += 1
        elif p.get("source") == "USER_IGNORED" or p.get("confidence_category") == \
                "NOT_A_PLAYER":
            out["not_a_player"] += 1
        elif p.get("confidence_category") == "UNCERTAIN":
            out["ai_uncertain"] += 1
        else:
            out["ai_inferred"] += 1
    return out


def choices(doc: dict) -> List[str]:
    return [o["label"] for o in review(doc).get("player_options") or []
            if o.get("reference_segment_id")] + [CHOICE_NEW, CHOICE_IGNORE]


def confirm(doc: dict, segment_id: str, choice: str, confirmed_by: str,
            presented_frames: List[int], store: Optional[IC.ConfirmationStore] = None,
            note: str = "") -> dict:
    """Record one answer. `choice` is a player label, CHOICE_NEW or CHOICE_IGNORE."""
    pid_doc = doc["player_identity"]
    rows = {e["segment_id"]: e for e in pid_doc["track_map"]}
    e = rows.get(segment_id)
    if e is None:
        raise IC.ConfirmationError(f"no segment {segment_id} in this resolution")
    opt = next((o for o in review(doc).get("player_options") or []
                if o["label"] == choice), None)
    if choice == CHOICE_NEW:
        decision = IC.NEW_PLAYER
    elif choice == CHOICE_IGNORE:
        decision = IC.IGNORE
    elif opt is not None:
        decision = IC.PLAYER
    else:
        raise IC.ConfirmationError(f"{choice!r} is not one of the choices shown")
    rec = IC.make_confirmation(
        pid_doc["video_id"], segment_id, decision, confirmed_by=confirmed_by,
        track_id=e["track_id"], start_frame=e["start_frame"], end_frame=e["end_frame"],
        target_player_id=(opt or {}).get("player_id"),
        target_player_label=(opt or {}).get("label"),
        target_reference_segment_id=(opt or {}).get("reference_segment_id"),
        presented_frames=presented_frames,
        reference_frames=[f["frame"] for f in (opt or {}).get("reference_frames") or []],
        config_digest=pid_doc.get("config_digest"), note=note)
    return (store or _store(pid_doc.get("config"))).append(rec)


def revoke(doc: dict, segment_id: str, confirmed_by: str,
           store: Optional[IC.ConfirmationStore] = None) -> dict:
    pid_doc = doc["player_identity"]
    rec = IC.make_confirmation(pid_doc["video_id"], segment_id, IC.REVOKE,
                               confirmed_by=confirmed_by)
    return (store or _store(pid_doc.get("config"))).append(rec)


def answers(doc: dict, store: Optional[IC.ConfirmationStore] = None) -> List[dict]:
    """The answers recorded for this video, with what each became in this resolution."""
    pid_doc = doc["player_identity"]
    recs, _bad = (store or _store(pid_doc.get("config"))).read(pid_doc["video_id"])
    status = ((pid_doc.get("persistent") or {}).get("user_constraints") or {})
    conflicts = status.get("conflicts") or {}
    cur, old = IC.latest_per_segment(recs)
    out = []
    for r in recs:
        st = ("IN_FORCE" if cur.get(r["track_segment_id"]) is r else
              next((o["status"] for o in old if o["confirmation_id"] == r["confirmation_id"]),
                   "WITHDRAWN" if r["decision"] == IC.REVOKE else "SUPERSEDED"))
        if r["confirmation_id"] in conflicts:
            st = conflicts[r["confirmation_id"]]["status"]
        out.append(dict(r, status=st))
    return out


def crops(video: Optional[str], frames: List[dict], margin: float = 0.15) -> List[Any]:
    """RGB crops of the given {frame, bbox} for display; a frame that cannot be read is
    None (shown as unavailable), never a substitute frame."""
    from streamlit_app.services import video_eligibility_service as VE
    if not video or not os.path.exists(video) or \
            VE.check_path(video)["state"] != VE.CLEARED:
        return [None] * len(frames)
    import cv2
    cap = cv2.VideoCapture(video)
    out = []
    try:
        for f in frames:
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(f["frame"]))
            ok, img = cap.read()
            if not ok or img is None:
                out.append(None)
                continue
            x1, y1, x2, y2 = f["bbox"]
            w, h = x2 - x1, y2 - y1
            x1, y1 = max(0, int(x1 - margin * w)), max(0, int(y1 - margin * h))
            x2 = min(img.shape[1], int(x2 + margin * w))
            y2 = min(img.shape[0], int(y2 + margin * h))
            c = img[y1:y2, x1:x2]
            out.append(cv2.cvtColor(c, cv2.COLOR_BGR2RGB) if c.size else None)
    finally:
        cap.release()
    return out
