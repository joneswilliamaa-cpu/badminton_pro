"""
Dashboard glue for the hybrid identity layer (src/identity/hybrid). One service per server
process; the current analysis is registered as a video the first time it is shown.

The video id is the analysis SESSION id: a user's answers belong to the tracker output they
were given about, and a re-analysis (new tracker ids) starts its own conversation.
"""
from __future__ import annotations

import os
import sys
import threading
from typing import Any, Dict, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.identity.hybrid import config as HC                              # noqa: E402
from src.identity.hybrid import service as HS                             # noqa: E402
from src.identity.hybrid import shadow as SH                              # noqa: E402

_SVC: Optional[HS.HybridIdentityService] = None
_TRIAL = None
_LOCK = threading.Lock()


def configuration() -> Dict[str, Any]:
    return HC.load()


def rollout() -> tuple:
    try:
        return HC.effective_rollout(configuration())
    except HC.HybridConfigError as exc:
        return HC.OFF, f"configuration refused: {exc}"


def service() -> HS.HybridIdentityService:
    global _SVC
    with _LOCK:
        if _SVC is None:
            _SVC = HS.HybridIdentityService(configuration(), SH.production_identity_section())
        return _SVC


def is_trial_instance() -> bool:
    """True when this process runs the NON-PRODUCTION trial configuration
    (HYBRID_IDENTITY_CONFIG=config/hybrid_identity.trial.yaml)."""
    try:
        cfg = configuration()
    except HC.HybridConfigError:
        return False
    return cfg["instance"] == "trial" and bool(cfg["trial"]["enabled"])


def trial_service():
    """The real-user trial (src/identity/hybrid/trial.py); trial instances only."""
    global _SVC, _TRIAL
    from src.identity.hybrid import trial as TR
    with _LOCK:
        if _TRIAL is None:
            cfg = configuration()
            if _SVC is None:
                _SVC = HS.HybridIdentityService(cfg, SH.production_identity_section())
            _TRIAL = TR.TrialService(cfg, _SVC)
        return _TRIAL


def sequence_images(video: Optional[str], sequence: list, pad: float = 0.35) -> list:
    """Policy v4 crossing cards: each frame of the short synchronized sequence, cropped to the
    region around both players, with Player 1 / Player 2 boxes drawn. A frame that cannot be
    read is None (shown as unavailable), never a substitute."""
    from streamlit_app.services import video_eligibility_service as VE
    if not video or not os.path.exists(video) or \
            VE.check_path(video)["state"] != VE.CLEARED:
        return [None] * len(sequence)
    import cv2
    colours = {1: (0, 200, 255), 2: (255, 80, 200)}
    cap = cv2.VideoCapture(video)
    out = []
    try:
        for item in sequence:
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(item["frame"]))
            ok, img = cap.read()
            if not ok or img is None or not item.get("boxes"):
                out.append(None)
                continue
            xs = [v for b in item["boxes"] for v in (b["bbox"][0], b["bbox"][2])]
            ys = [v for b in item["boxes"] for v in (b["bbox"][1], b["bbox"][3])]
            w, h = max(xs) - min(xs), max(ys) - min(ys)
            for b in item["boxes"]:
                x1, y1, x2, y2 = (int(v) for v in b["bbox"])
                c = colours.get(b["player"], (255, 255, 255))
                cv2.rectangle(img, (x1, y1), (x2, y2), c, 2)
                cv2.putText(img, str(b["player"]), (x1, max(12, y1 - 4)),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.6, c, 2)
            x1, y1 = max(0, int(min(xs) - pad * w)), max(0, int(min(ys) - pad * h))
            x2 = min(img.shape[1], int(max(xs) + pad * w))
            y2 = min(img.shape[0], int(max(ys) + pad * h))
            crop = img[y1:y2, x1:x2]
            out.append(cv2.cvtColor(crop, cv2.COLOR_BGR2RGB) if crop.size else None)
    finally:
        cap.release()
    return out


def video_for(analysis: Dict[str, Any]) -> Optional[str]:
    """Register the analysis (lazily loaded) and return its video id, or None."""
    sid = analysis.get("session_id")
    jsonl, video = analysis.get("jsonl"), analysis.get("video")
    if not sid or not jsonl or not os.path.exists(jsonl):
        return None
    svc = service()
    base = SH.production_identity_section()
    svc.register_video(str(sid), lambda: SH.load_manager(jsonl, video, base)[0], video)
    return str(sid)
