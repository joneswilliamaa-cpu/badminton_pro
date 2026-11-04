"""
Why each contact did, or did not, get a stroke name: the per-contact trace behind the report.

WHAT THIS IS
    A READ of the Contact & Stroke result that already exists, plus a re-check of the two
    inputs the stroke layer depends on: the court geometry it was given and the hitter
    association it attempted. It runs no model, chooses no court, assigns no player and changes
    no result. Nothing computed here is fed back into the analysis.

WHY IT EXISTS (2026-10-28)
    A two-player report showed 27 contacts, 0 named strokes and a blank "Stroke model" field.
    The classifier had loaded and was called for every contact, but the window builder refused
    all 27 before the model ran (`NO_HITTER_ASSOCIATION`): the court chosen for the video failed
    the project's own court check (flipped and mirrored), so every player mapped onto one half
    and no hitter could be bound to any contact. The report said only "Unknown". This module
    lets the report say what happened, per contact, and why.

ONE OUTCOME PER CONTACT
    PREDICTED               the classifier ran and its top class reached the threshold
    ABSTAINED               the classifier ran; its top class was below the threshold
    ATTRIBUTION_UNRESOLVED  no hitter could be bound to the contact, so the classifier never ran
    INVALID_FEATURES        the feature window could not be built (window or pose evidence missing)
    MODEL_UNAVAILABLE       the stroke model did not load
    NOT_INVOKED             the stroke layer did not run on this contact for any other reason

THE SCORE
    The stroke score is the classifier's softmax maximum. It is NOT calibrated: it is not a
    probability of being right. The 0.5 threshold is set by the dashboard service; the
    checkpoint declares none.
"""
from __future__ import annotations

import collections
import os
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

SERVICE_VERSION = "stroke_report_diagnostics/1"

# ------------------------------------------------------------------ outcome vocabulary
PREDICTED = "PREDICTED"
ABSTAINED = "ABSTAINED"
ATTRIBUTION_UNRESOLVED = "ATTRIBUTION_UNRESOLVED"
INVALID_FEATURES = "INVALID_FEATURES"
MODEL_UNAVAILABLE = "MODEL_UNAVAILABLE"
NOT_INVOKED = "NOT_INVOKED"
OUTCOMES = (PREDICTED, ABSTAINED, ATTRIBUTION_UNRESOLVED, INVALID_FEATURES,
            MODEL_UNAVAILABLE, NOT_INVOKED)

# The stroke inference statuses (src/stroke/stroke_inference.py) and what each one means here.
# Read, never re-decided: the status is the classifier's own record.
STATUS_OUTCOME: Dict[str, str] = {
    "CLASSIFIED": PREDICTED,
    "UNKNOWN_LOW_CONFIDENCE": ABSTAINED,
    "NO_HITTER_ASSOCIATION": ATTRIBUTION_UNRESOLVED,
    "WINDOW_UNAVAILABLE": INVALID_FEATURES,
    "NO_POSE_EVIDENCE": INVALID_FEATURES,
}
# The two statuses after which the model's forward pass actually ran.
RAN = ("CLASSIFIED", "UNKNOWN_LOW_CONFIDENCE")

# The contact/stroke layer states (contact_stroke_service.LAYER_*), copied as strings so this
# module can be read without importing the analysis service.
LAYER_OK, LAYER_MODEL_ABSENT = "OK", "MODEL_ABSENT"

SCORE_MEANING = ("the stroke classifier's softmax maximum; uncalibrated, so it is a ranking "
                 "score and not a probability of being correct")
THRESHOLD_SOURCE = ("set by the dashboard's contact and stroke service; the checkpoint itself "
                    "declares no threshold")

# Hitter association statuses (src/stroke/court_frame.associate_hitter), in reader's words.
ASSOCIATION_DETAIL: Dict[str, str] = {
    "ASSOCIATED": "a single tracked player stood on the contact's side of the court",
    "NO_CANDIDATE_ON_SIDE": ("no tracked player stood on the contact's side of the court in "
                             "the court geometry used"),
    "AMBIGUOUS_SAME_SIDE": ("two tracked players stood on the contact's side of the court in "
                            "the court geometry used, so the hitter could not be told apart"),
    "AMBIGUOUS_MARGIN": ("the players were too close to the net line to tell which side each "
                         "was on"),
    "NO_POSE": "no usable pose was recorded at the contact frame",
    "UNKNOWN_SIDE": "the contact carried no court side",
}

COURT_SOUND = "COURT_SOUND"
COURT_UNSOUND = "COURT_FAILED_CHECK"
COURT_NONE = "NO_COURT_GEOMETRY"
COURT_REASON_WORDS: Dict[str, str] = {
    "DEGENERATE": "collapsed corners",
    "NON_CONVEX": "not a convex shape",
    "TOO_SMALL": "too small for the frame",
    "FLIPPED": "far and near baselines swapped",
    "MIRRORED": "left and right swapped",
    "PERSPECTIVE_INVERTED": "far baseline wider than the near one",
    "MALFORMED": "not four corner points",
    "NON_FINITE": "corner coordinates not finite",
}


# ------------------------------------------------------------------ pure reads
def models_block(result: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """The model description the analysis carries, under whichever key it was stored."""
    result = result or {}
    return dict(result.get("models") or result.get("model") or {})


def stroke_model_version(model: Dict[str, Any]) -> Optional[str]:
    """
    The stroke model's version, wherever the result put it.

    The contact and stroke service nests it at `models.stroke_model.model_version`. The report
    read only top-level keys, so on every live result the field printed as blank whether or not
    the model had run. Top-level keys are still honoured first for older callers.
    """
    nested = model.get("stroke_model") if isinstance(model.get("stroke_model"), dict) else {}
    return (model.get("stroke_model_version") or model.get("model_version")
            or nested.get("model_version"))


def contact_model_version(model: Dict[str, Any]) -> Optional[str]:
    nested = model.get("contact_model") if isinstance(model.get("contact_model"), dict) else {}
    return (model.get("contact_model_version") or model.get("detector_version")
            or nested.get("model_version"))


def stroke_model_available(result: Optional[Dict[str, Any]]) -> Optional[bool]:
    """True / False when the result says, None when it does not."""
    model = models_block(result)
    if "stroke_available" in model:
        return bool(model["stroke_available"])
    state = ((result or {}).get("stroke") or {}).get("state")
    if state == LAYER_MODEL_ABSENT:
        return False
    if state == LAYER_OK:
        return True
    return None


def outcome_for(event: Dict[str, Any], result: Optional[Dict[str, Any]] = None
                ) -> Tuple[str, str]:
    """(outcome, reason code) for one canonical event row. Never guesses a label."""
    if stroke_model_available(result) is False:
        return MODEL_UNAVAILABLE, "STROKE_MODEL_NOT_LOADED"
    status = event.get("stroke_status")
    if not status:
        state = ((result or {}).get("stroke") or {}).get("state")
        return NOT_INVOKED, "STROKE_LAYER_%s" % (state or "DID_NOT_RUN")
    outcome = STATUS_OUTCOME.get(str(status))
    if outcome is None:
        return NOT_INVOKED, "UNRECOGNISED_STATUS_%s" % status
    return outcome, str(status)


def provenance(result: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Which stroke model this result came from, and how its score is to be read."""
    model = models_block(result)
    stroke = model.get("stroke_model") if isinstance(model.get("stroke_model"), dict) else {}
    checkpoint = None
    for event in (result or {}).get("events") or []:
        checkpoint = (event.get("classification") or {}).get("checkpoint")
        if checkpoint:
            break
    return {
        "stroke_model_available": stroke_model_available(result),
        "stroke_model_error": model.get("stroke_error"),
        "stroke_model_version": stroke_model_version(model),
        "architecture": stroke.get("architecture"),
        "source_dataset": stroke.get("source_dataset"),
        "window_mode": stroke.get("window_mode"),
        "checkpoint": checkpoint,
        "classes": len(model.get("stroke_labels") or []) or None,
        "threshold": stroke.get("confidence_threshold"),
        "threshold_source": THRESHOLD_SOURCE,
        "confidence_calibrated": False,
        "score_meaning": SCORE_MEANING,
        "contact_model_version": contact_model_version(model),
    }


def event_trace(result: Optional[Dict[str, Any]],
                diagnostics: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """One traceable record per contact, in the order the analysis lists them."""
    from streamlit_app.services import stroke_display_taxonomy as TAX
    prov = provenance(result)
    association = ((diagnostics or {}).get("hitter_association") or {})
    by_frame = association.get("by_frame") or {}
    verified = association.get("consistent") is True
    out = []
    for event in (result or {}).get("events") or []:
        frame = event.get("frame_id")
        outcome, reason = outcome_for(event, result)
        status = event.get("stroke_status")
        label = event.get("stroke_label") if outcome == PREDICTED else None
        detail = (TAX.STATUS_REASON.get(str(status)) or (None, None))[1]
        assoc = by_frame.get(str(frame)) if verified else None
        if outcome == ATTRIBUTION_UNRESOLVED and assoc and assoc != "ASSOCIATED":
            detail = "%s At this contact, %s." % (
                detail or "No hitter could be bound to this contact.",
                ASSOCIATION_DETAIL.get(assoc, assoc))
        if outcome == MODEL_UNAVAILABLE:
            detail = "The stroke model did not load: %s" % (prov["stroke_model_error"]
                                                             or "no reason was recorded")
        out.append({
            "event_id": "contact_%06d" % int(frame) if isinstance(frame, int) else None,
            "frame": frame,
            "timestamp_seconds": event.get("timestamp_seconds"),
            "clock": event.get("clock"),
            "contact": {"status": "DETECTED",
                        "confidence": event.get("contact_confidence"),
                        "confidence_calibrated": False},
            "hitter": {
                "side": event.get("side"),
                "player": event.get("player_id"),
                "attribution": "ATTRIBUTED" if event.get("player_id") else "UNATTRIBUTED",
                "identity_state": event.get("identity_state"),
                "stroke_layer_association": assoc,
            },
            "features": ("BUILT" if status in RAN else
                         "NOT_BUILT" if outcome in (ATTRIBUTION_UNRESOLVED, INVALID_FEATURES)
                         else None),
            "classifier": "INVOKED" if status in RAN else "NOT_INVOKED",
            "outcome": outcome,
            "reason": reason,
            "reason_detail": detail,
            "label": TAX.display_for(label) if label else None,
            "source_label": label,
            "score": event.get("stroke_confidence"),
            "score_meaning": SCORE_MEANING,
            "model_version": prov["stroke_model_version"],
            "checkpoint": prov["checkpoint"],
        })
    return out


def model_status(result: Optional[Dict[str, Any]],
                 diagnostics: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    The stroke model's status for the whole video, never blank.

    `status` is PREDICTED when at least one contact got a name; otherwise the most common
    outcome (ties in the fixed order of OUTCOMES), so a video where nothing was named says why.
    """
    events = list((result or {}).get("events") or [])
    counts = collections.Counter(outcome_for(e, result)[0] for e in events)
    if stroke_model_available(result) is False:
        status = MODEL_UNAVAILABLE
    elif not events:
        status = NOT_INVOKED
    elif counts.get(PREDICTED):
        status = PREDICTED
    else:
        status = sorted(counts, key=lambda k: (-counts[k], OUTCOMES.index(k)))[0]
    court = (diagnostics or {}).get("court") or {}
    explanation = _explain(status, counts, len(events), court, result)
    return {
        "service_version": SERVICE_VERSION,
        "status": status,
        "contacts": len(events),
        "by_outcome": {k: counts.get(k, 0) for k in OUTCOMES},
        "classifier_ran_on": sum(1 for e in events if e.get("stroke_status") in RAN),
        "explanation": explanation,
        "provenance": provenance(result),
    }


def _explain(status, counts, total, court, result) -> str:
    if status == MODEL_UNAVAILABLE:
        return ("The stroke model did not load, so no contact could be classified: %s"
                % (models_block(result).get("stroke_error") or "no reason was recorded"))
    if not total:
        return ("No contact was detected, so the stroke model had nothing to classify.")
    parts = ["Of %d contact(s), the stroke model named %d and withheld %d below its threshold."
             % (total, counts.get(PREDICTED, 0), counts.get(ABSTAINED, 0))]
    unresolved = counts.get(ATTRIBUTION_UNRESOLVED, 0)
    if unresolved:
        parts.append("%d contact(s) were not classified because no hitter could be bound to "
                     "them, so the model never ran on those." % unresolved)
    if counts.get(INVALID_FEATURES):
        parts.append("%d contact(s) lacked the pose evidence or window the model needs."
                     % counts[INVALID_FEATURES])
    if counts.get(NOT_INVOKED):
        parts.append("%d contact(s) were not passed to the model." % counts[NOT_INVOKED])
    if court.get("state") == COURT_UNSOUND and unresolved:
        parts.append("The court geometry used for this video failed the court check (%s). "
                     "With that geometry every player maps onto one half of the court, which "
                     "is why no hitter could be bound. Strokes cannot be named for this video "
                     "until its court geometry is corrected."
                     % ", ".join(COURT_REASON_WORDS.get(r, r) for r in court.get("reasons")
                                 or []))
    return " ".join(parts)


# ------------------------------------------------------------------ re-checks (need frames)
def court_check(frames: Sequence[dict], analysis: Optional[dict],
                video_id: Optional[str]) -> Dict[str, Any]:
    """
    The court the analysis used, judged by the project's own quad check.

    `contact_stroke_service.court_frame_for` picks the court (first frame flagged valid);
    `src.contact_events.court_policy.check_quad` is the project's existing rule for rejecting a
    court quad. The area test needs the frame size; when the analysis does not declare one the
    area test is skipped rather than run against an assumed size.
    """
    from streamlit_app.services import contact_stroke_service as CSS
    from src.contact_events import court_policy as CP
    court = CSS.court_frame_for(video_id, frames)
    if court is None:
        return {"state": COURT_NONE, "reasons": [], "rule": "court_policy.check_quad"}
    geometry = CP.resolve_frame_size(frames, analysis)
    wh = geometry.get("frame_wh") if geometry.get("status") == CP.GEOM_VALID else None
    reasons = CP.check_quad(court.quad, tuple(wh) if wh else (0.0, 0.0))
    return {
        "state": COURT_UNSOUND if reasons else COURT_SOUND,
        "reasons": list(reasons),
        "rule": "court_policy.check_quad",
        "area_test": "run" if wh else "skipped: the analysis declares no frame size",
        "quad_px": [[round(float(x), 1), round(float(y), 1)] for x, y in court.quad],
    }


def hitter_association(result: Optional[Dict[str, Any]], frames: Sequence[dict],
                       video_id: Optional[str]) -> Dict[str, Any]:
    """
    The hitter-association verdict for each contact, recomputed with the same functions the
    stroke layer used (`court_frame_for`, `_one_player_per_side`, `associate_hitter`).

    Only a cross-check: `consistent` is True when every recomputed verdict agrees with the
    status the classifier recorded. When it is not, the per-contact verdicts are not shown.
    """
    from src.contact import detect as CDET
    from src.stroke import court_frame as CF
    from streamlit_app.services import contact_stroke_service as CSS
    contacts = ((result or {}).get("contact") or {}).get("events") or []
    court = CSS.court_frame_for(video_id, frames)
    if court is None or not contacts:
        return {"by_frame": {}, "counts": {}, "consistent": None}
    poses, _shuttle, _valid = CDET.perception_to_evidence(frames)
    reduced = CSS._one_player_per_side(court, poses)
    by_frame = {}
    for contact in contacts:
        verdict = CF.associate_hitter(reduced.get(contact["frame"]) or [],
                                      contact.get("side"), court)
        by_frame[str(contact["frame"])] = verdict["status"]
    recorded = {str(e.get("frame_id")): e.get("stroke_status")
                for e in (result or {}).get("events") or []}
    consistent = all(
        (recorded.get(frame) == "NO_HITTER_ASSOCIATION") == (status != "ASSOCIATED")
        for frame, status in by_frame.items() if frame in recorded and recorded[frame])
    return {"by_frame": by_frame,
            "counts": dict(collections.Counter(by_frame.values())),
            "consistent": consistent}


def stage_table(result: Optional[Dict[str, Any]], frames: Sequence[dict],
                diagnostics: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Each stage of the chain with what went in, what came out and why anything stopped."""
    result = result or {}
    contact = result.get("contact") or {}
    events = result.get("events") or []
    statuses = collections.Counter(e.get("stroke_status") for e in events)
    court = diagnostics.get("court") or {}
    assoc = diagnostics.get("hitter_association") or {}
    sides = collections.Counter(str(e.get("side")) for e in events)
    ran = sum(statuses.get(s, 0) for s in RAN)
    associated = len(events) - statuses.get("NO_HITTER_ASSOCIATION", 0)
    attributed = sum(1 for e in events if e.get("player_id"))
    named = statuses.get("CLASSIFIED", 0)
    return [
        {"stage": "stored perception records", "in": None, "out": len(frames),
         "note": "per-frame records of the stored analysis; no video is read"},
        {"stage": "court geometry", "in": len(frames), "out": court.get("state"),
         "note": ", ".join(court.get("reasons") or []) or None},
        {"stage": "contact detection", "in": len(frames), "out": len(events),
         "note": contact.get("association_outcomes") or contact.get("message")},
        {"stage": "court side per contact", "in": len(events), "out": dict(sides),
         "note": None},
        {"stage": "hitter association (stroke layer)", "in": len(events), "out": associated,
         "note": (assoc.get("counts") if assoc.get("consistent") else
                  {"NO_HITTER_ASSOCIATION": statuses.get("NO_HITTER_ASSOCIATION", 0)})},
        {"stage": "feature window", "in": associated, "out": ran,
         "note": {k: statuses[k] for k in ("WINDOW_UNAVAILABLE", "NO_POSE_EVIDENCE")
                  if statuses.get(k)} or None},
        {"stage": "stroke classifier", "in": ran, "out": named,
         "note": {"PREDICTED": named,
                  "ABSTAINED_BELOW_THRESHOLD": statuses.get("UNKNOWN_LOW_CONFIDENCE", 0)}},
        {"stage": "player identity", "in": len(events), "out": attributed,
         "note": {"unattributed": len(events) - attributed}},
        {"stage": "report", "in": len(events), "out": named,
         "note": {"named": named, "unknown": len(events) - named}},
    ]


def diagnose(result: Optional[Dict[str, Any]], frames: Sequence[dict],
             analysis: Optional[dict]) -> Dict[str, Any]:
    """Court check, hitter-association cross-check and the stage table, for one analysis."""
    frames = [f for f in (frames or []) if isinstance(f, dict)]
    video_id = (result or {}).get("video_id")
    out: Dict[str, Any] = {"service_version": SERVICE_VERSION}
    if not frames:
        out.update({"court": {"state": COURT_NONE, "reasons": []},
                    "hitter_association": {"by_frame": {}, "counts": {},
                                           "consistent": None}})
    else:
        out["court"] = court_check(frames, analysis, video_id)
        out["hitter_association"] = hitter_association(result, frames, video_id)
    out["stages"] = stage_table(result, frames, out)
    return out
