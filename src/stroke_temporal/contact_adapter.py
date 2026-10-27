"""
Contact events -> nine-class stroke results (`stroke_contact_adapter/1`). EXPERIMENTAL and
reachable only on the dashboard's flagged route with `config/stroke_classification.json`
enabled (off by default). It never edits a contact, a hitter or the legacy stroke rows; it
writes its own block.

WHERE CONTACTS COME FROM (read through the existing interfaces, never re-detected)
    detector   `contact_event_detector/1` events on the flagged result: CONFIRMED / CANDIDATE /
               CANDIDATE_REJECTED / CONTACT_UNVERIFIABLE, each with a PTS time, an uncertainty
               interval, its camera shot and its trajectory evidence
    served     the production detector's contact rows (`result["contact"]["events"]`): no
               confirmation state at all
    "auto" uses the detector's events when that layer ran, else the served rows.

THE POLICY (declared before any data; nothing tuned)
    - ONE stroke per contact event. Two inputs on the same frame (or with the same event id)
      are one contact: the second is suppressed and listed, never classified twice. Distinct
      contacts whose windows overlap (a fast exchange) are each classified once.
    - CANDIDATE_REJECTED -> no stroke (skipped, with the reason).
      CONTACT_UNVERIFIABLE -> ABSTAINED, no window built (cut / gap / no court / no time).
    - Every stroke is PROVISIONAL while contact detection is not validated: CONFIRMED events
      carry CONTACT_DETECTION_NOT_VALIDATED, candidates CONTACT_NOT_CONFIRMED, served rows
      SERVED_CONTACT_NOT_VERIFIED. A contact whose only shuttle evidence is predicted or
      interpolated (no OBSERVED frame) is never treated as verified.
    - The time of a stroke is its contact's time, with that time's source and reliability. An
      invalid or missing contact time stays None - no stroke time is invented, and no stroke
      exists without a contact event.
    - The hitter for the WINDOW is the contact's court side, resolved exactly as the served
      path does (one pose row per side, then `associate_hitter`). The hitter's IDENTITY is
      separate: taken from the doubles-attribution layer when it attributed the contact, else
      UNKNOWN. A stroke result is valid with an UNKNOWN hitter identity.
    - The court is the contact's own camera-shot court when the per-shot plan is in use, else
      the legacy court - the same court the contact itself was found with.
"""
from __future__ import annotations

import collections
import math
from typing import Any, Dict, List, Optional, Sequence

from src.stroke import feature_builder as FB
from src.stroke_temporal import inference as INF
from src.stroke_temporal import runtime_config as RC
from src.stroke_temporal import window_evidence as WE

ADAPTER_VERSION = "stroke_contact_adapter/1"

SRC_DETECTOR = "detector"
SRC_SERVED = "served"
S_CONFIRMED = "CONTACT_CONFIRMED"
S_CANDIDATE = "CONTACT_CANDIDATE"
S_REJECTED = "CANDIDATE_REJECTED"
S_UNVERIFIABLE = "CONTACT_UNVERIFIABLE"
S_SERVED = "SERVED_UNVERIFIED"

P_NOT_VALIDATED = "CONTACT_DETECTION_NOT_VALIDATED"
P_NOT_CONFIRMED = "CONTACT_NOT_CONFIRMED"
P_SERVED = "SERVED_CONTACT_NOT_VERIFIED"
P_NO_OBSERVED = "NO_OBSERVED_SHUTTLE_NEAR_CONTACT"

_ENGINES: Dict[Any, Any] = {}


def engine_for(cfg: RC.StrokeConfig):
    """(engine, load_error). A refused checkpoint is reported, never silently replaced."""
    path = RC.checkpoint_path(cfg)
    key = (path, cfg.values.get("abstain_below_confidence"))
    if key not in _ENGINES:
        try:
            _ENGINES[key] = (INF.StrokeInference(path, cfg.values.get(
                "abstain_below_confidence")), None)
        except (INF.CheckpointRefused, ValueError) as exc:
            _ENGINES[key] = (None, "MODEL_LOAD_REFUSED:%s" % str(exc)[:160])
    return _ENGINES[key]


def _valid_time(t: Any) -> bool:
    return isinstance(t, (int, float)) and not isinstance(t, bool) and math.isfinite(t) \
        and t >= 0


def contacts_from(result: Dict[str, Any], source: str = "auto") -> Dict[str, Any]:
    """The contact list, normalised, from the chosen interface."""
    served = [r for r in ((result.get("contact") or {}).get("events") or [])
              if isinstance(r, dict) and isinstance(r.get("frame"), int)]
    by_frame = {r["frame"]: r for r in served}
    ed = result.get("contact_event_detection") or {}
    use_detector = (source == SRC_DETECTOR) or (source == "auto" and ed.get("state") == "OK")
    out = []
    if use_detector:
        if ed.get("state") != "OK":
            return {"source": SRC_DETECTOR, "available": False, "contacts": [],
                    "reason": "EVENT_DETECTION_LAYER_NOT_RUN"}
        for ev in ed.get("events") or []:
            frame = ev.get("frame_index")
            row = by_frame.get(frame) or next(
                (by_frame[m] for m in (ev.get("members") or []) if m in by_frame), None)
            t = (ev.get("time") or {})
            out.append({"event_id": ev.get("event_id"), "frame_index": frame,
                        "status": ev.get("status"), "reasons": list(ev.get("reasons") or []),
                        "time": {"t": t.get("t"), "source": t.get("source"),
                                 "reliability": t.get("reliability")},
                        "uncertainty_interval_s": ev.get("uncertainty_interval_s"),
                        "shot_id": ev.get("shot_id"), "kind": ev.get("kind"),
                        "observed_shuttle_frames": len(((ev.get("trajectory_evidence") or {})
                                                        .get("observed_frames")) or []),
                        "side": (row or {}).get("side"),
                        "served_player_ref": (row or {}).get("player_id")})
        return {"source": SRC_DETECTOR, "available": True, "contacts": out}
    for r in served:
        out.append({"event_id": "served_%d" % r["frame"], "frame_index": r["frame"],
                    "status": S_SERVED, "reasons": [],
                    "time": {"t": r.get("timestamp_seconds"), "source": "INDEX_OVER_FPS",
                             "reliability": "UNVERIFIED"},
                    "uncertainty_interval_s": None, "shot_id": r.get("camera_shot_id"),
                    "kind": "SERVED", "observed_shuttle_frames": None,
                    "side": r.get("side"), "served_player_ref": r.get("player_id")})
    return {"source": SRC_SERVED, "available": True, "contacts": out}


def dedupe(contacts: Sequence[Dict[str, Any]]):
    """ONE stroke per contact: the same frame or event id twice is one contact."""
    kept, dropped, seen_f, seen_id = [], [], set(), set()
    for c in contacts:
        f, eid = c.get("frame_index"), c.get("event_id")
        if f in seen_f or (eid is not None and eid in seen_id):
            dropped.append({"event_id": eid, "frame_index": f,
                            "reason": "DUPLICATE_CONTACT_SUPPRESSED"})
            continue
        seen_f.add(f)
        if eid is not None:
            seen_id.add(eid)
        kept.append(c)
    return kept, dropped


def verification(c: Dict[str, Any]) -> Dict[str, Any]:
    st = c.get("status")
    reasons = []
    if st == S_CONFIRMED:
        reasons.append(P_NOT_VALIDATED)
    elif st == S_CANDIDATE:
        reasons.append(P_NOT_CONFIRMED)
    elif st == S_SERVED:
        reasons.append(P_SERVED)
    if c.get("observed_shuttle_frames") == 0:
        reasons.append(P_NO_OBSERVED)
    return {"contact_status": st, "verified": False, "provisional": True,
            "reasons": reasons}


def _hitter_identity(result: Dict[str, Any], frame: int) -> Dict[str, Any]:
    att = result.get("doubles_attribution") or {}
    if att.get("state") == "OK":
        for rec in att.get("records") or []:
            if rec.get("frame") == frame:
                if rec.get("attribution") == "TRACK":
                    return {"identity": "ATTRIBUTED_TRACK", "track_id": rec.get("track_id"),
                            "persistent_player_id": rec.get("persistent_player_id"),
                            "source": "doubles_attribution"}
                return {"identity": "UNKNOWN", "reasons": list(rec.get("reasons") or []),
                        "source": "doubles_attribution"}
    return {"identity": "UNKNOWN", "reasons": ["NO_HITTER_ATTRIBUTION_FOR_CONTACT"],
            "source": None}


class _Evidence:
    """Everything a window needs, built once per analysis from the stored records."""

    def __init__(self, result, frames, analysis):
        from src.contact import detect as CDET
        from src.contact_events import court_policy as CP
        from src.contact_events import timeline as TL
        from streamlit_app.services import contact_stroke_service as CSS
        recs = [f for f in frames or [] if isinstance(f, dict)]
        self.video_id = CSS._video_id(analysis, recs)
        self.fps = CSS._fps(analysis)
        self.poses, self.shuttle, self.court_valid = CDET.perception_to_evidence(recs)
        self.record_frames = sorted({r["frame_index"] for r in recs
                                     if isinstance(r.get("frame_index"), int)})
        self.shot_by_frame = {r["frame_index"]: (r.get("shot") or {}).get("shot_id")
                              for r in recs if isinstance(r.get("frame_index"), int)}
        self.cut_frames = [r["frame_index"] for r in recs
                           if (r.get("shot") or {}).get("is_boundary")
                           and isinstance(r.get("frame_index"), int)]
        video = (analysis or {}).get("video")
        self.timeline = TL.build(recs, video if isinstance(video, str) else None)
        flags = result.get("contact_flags") or {}
        plan = result.get("court_plan")
        self.shot_courts = CP.court_frames(self.video_id, plan) \
            if (plan and flags.get("court_policy_effective") == "shot_consensus") else None
        self.legacy_court = None if self.shot_courts is not None \
            else CSS.court_frame_for(self.video_id, recs)
        self._reduced = {}
        self.CSS = CSS

    def court(self, shot_id):
        if self.shot_courts is not None:
            return self.shot_courts.get(shot_id), "PER_SHOT_PLAN"
        return self.legacy_court, "LEGACY_FIRST_VALID"

    def reduced(self, court):
        key = id(court)
        if key not in self._reduced:
            self._reduced[key] = self.CSS._one_player_per_side(court, self.poses)
        return self._reduced[key]


def classify_one(c: Dict[str, Any], get_evidence, engine, load_error: Optional[str],
                 result: Dict[str, Any]) -> Dict[str, Any]:
    """`get_evidence()` returns the analysis-wide `_Evidence`, built on first use only - a
    contact refused by policy never touches the video."""
    frame = int(c["frame_index"])
    ver = verification(c)
    t = c.get("time") or {}
    ts = {"t": t.get("t"), "source": t.get("source"), "reliability": t.get("reliability")} \
        if _valid_time(t.get("t")) else None
    ref = {"event_id": c.get("event_id"), "frame_index": frame, "status": c.get("status"),
           "kind": c.get("kind"), "shot_id": c.get("shot_id"),
           "uncertainty_interval_s": c.get("uncertainty_interval_s"),
           "verification": ver}
    base = {"contact_event": ref, "frame_index": frame, "timestamp": ts,
            "timestamp_note": None if ts else "CONTACT_TIME_MISSING_OR_INVALID_NOT_INVENTED",
            "hitter": {"window_side": c.get("side"), **_hitter_identity(result, frame)},
            "provisional": True, "provisional_reasons": ver["reasons"],
            "is_ground_truth": False}

    def abstain(reasons, status=INF.ABSTAINED, extra=None):
        r = {"result_version": INF.RESULT_VERSION, "status": status, "predicted_class": None,
             "probabilities": None, "confidence": None, "confidence_calibrated": False,
             "abstention": {"abstained": True, "reasons": reasons},
             "model": engine.model_ref() if engine else {"state": "LOAD_REFUSED"},
             "feature_contract": INF.StrokeInference.contract_ref()}
        r.update(extra or {})
        return {**base, **r}

    if c.get("status") == S_UNVERIFIABLE:
        return abstain([INF.A_CONTACT, S_UNVERIFIABLE] + list(c.get("reasons") or []))
    if load_error:
        return abstain([load_error])
    evidence = get_evidence()
    court, court_source = evidence.court(c.get("shot_id"))
    if court is None:
        return abstain(["NO_COURT_FOR_CONTACT_SHOT"], extra={"court_source": court_source})
    builder = FB.WindowBuilder(court, fps=evidence.fps)
    window = builder.frames_for(frame)
    built = builder.build(frame, c.get("side"), evidence.reduced(court), evidence.shuttle,
                          evidence.court_valid)
    if built.get("features") is None:
        return abstain([built.get("reject_reason") or "WINDOW_NOT_BUILT"],
                       extra={"court_source": court_source})
    ev = WE.assess(built["features"], contact_frame=frame, window_frames=window,
                   record_frames=evidence.record_frames, shot_by_frame=evidence.shot_by_frame,
                   cut_frames=evidence.cut_frames, timeline=evidence.timeline,
                   court_valid_supplied=True,
                   nonfinite_replaced=built.get("nonfinite_replaced") or 0,
                   court_space_valid=WE.court_frame_usable(court))
    res = engine.classify(built["features"], window_evidence=ev, contact=ref, timestamp=ts,
                          frame_index=frame,
                          provenance={"evidence": "stored perception records",
                                      "court_source": court_source,
                                      "hitter_association": built.get("association"),
                                      "window_mode": FB.MODE_OFFLINE})
    res.pop("contact_event", None)
    return {**base, **res}


def run(result: Dict[str, Any], frames, analysis: Optional[dict],
        cfg: Optional[RC.StrokeConfig] = None) -> Dict[str, Any]:
    cfg = cfg or RC.current()
    out: Dict[str, Any] = {"adapter_version": ADAPTER_VERSION, "state": "OK",
                           "config": cfg.describe(), "experimental": True,
                           "label": "EXPERIMENTAL - NOT VALIDATED. Provisional nine-class "
                                    "stroke results; never ground truth.",
                           "policy": "ONE_STROKE_PER_CONTACT_EVENT", "strokes": [],
                           "skipped": [], "counts": {}}
    engine, load_error = engine_for(cfg)
    out["model"] = engine.model_ref() if engine else {"state": "LOAD_REFUSED",
                                                      "reason": load_error}
    src = contacts_from(result, cfg.values.get("contact_source") or "auto")
    out["contact_source"] = src["source"]
    if not src["available"]:
        out.update({"state": "NO_CONTACT_SOURCE", "reason": src.get("reason")})
        return out
    if not src["contacts"]:
        out["state"] = "NO_CONTACTS"
        return out
    kept, dropped = dedupe(src["contacts"])
    out["skipped"].extend(dropped)
    holder: Dict[str, _Evidence] = {}

    def get_evidence() -> _Evidence:
        if "e" not in holder:
            holder["e"] = _Evidence(result, frames, analysis)
        return holder["e"]
    for c in kept:
        if c.get("status") == S_REJECTED:
            out["skipped"].append({"event_id": c.get("event_id"),
                                   "frame_index": c.get("frame_index"),
                                   "reason": "CONTACT_REJECTED"})
            continue
        try:
            out["strokes"].append(classify_one(c, get_evidence, engine, load_error, result))
        except Exception as exc:                                       # noqa: BLE001
            out["strokes"].append({"contact_event": {"event_id": c.get("event_id"),
                                                     "frame_index": c.get("frame_index")},
                                   "status": INF.ERROR, "predicted_class": None,
                                   "abstention": {"abstained": True, "reasons": [
                                       "ADAPTER_FAILED:%s" % type(exc).__name__]},
                                   "provisional": True, "is_ground_truth": False})
    out["counts"] = dict(collections.Counter(s["status"] for s in out["strokes"]))
    out["counts"]["skipped"] = len(out["skipped"])
    out["counts"]["provisional"] = sum(1 for s in out["strokes"] if s.get("provisional"))
    return out
