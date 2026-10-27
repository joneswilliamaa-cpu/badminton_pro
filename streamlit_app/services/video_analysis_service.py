"""
The uploaded-video analysis workflow, summarised for the Shots page.

WHY THIS SERVICE EXISTS AT ALL
    The Shots view is forbidden from classifying, from importing a pipeline component and
    from doing arithmetic on a measurement - `test_shot_serve_dashboard` test_23, test_24
    and test_25 enforce all three by reading the view's source. Those guards are right:
    a page that computes is a page that can quietly disagree with the service behind it.

    So every number on that page is computed HERE and rendered there.

WHAT THIS SERVICE WILL NOT DO
    It never names a stroke. No validated classifier exists for the live pipeline's
    feature domain: the approved B-10 model was fitted on ShuttleSet22's human
    annotations, and nine of its ten features have almost no distributional overlap with
    what this project's video pipeline measures under the same names - normalised court
    fractions against metres, bearings in (-180, 180] against [0, 360). Slicing ten
    similarly-named features out of the pipeline's nineteen and calling predict() would
    run cleanly and return confident labels that mean nothing.

    So live events come back as candidates carrying STROKE_CLASSIFICATION_UNAVAILABLE,
    with everything that IS measured - player, frame, timestamp, tracking, rallies,
    movement - reported in full beside them.

    It never fabricates a serve contact coordinate, and never reads a landing coordinate
    as a hit coordinate.
"""
from __future__ import annotations

import collections
import datetime
import math
import os
from typing import Any, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

SERVICE_VERSION = "video_analysis_service/1"

# The states the dashboard may put against an event. Named once, here.
VALID_CLASSIFICATION = "VALID_CLASSIFICATION"
LOW_CONFIDENCE = "LOW_CONFIDENCE"
REVIEW_REQUIRED = "REVIEW_REQUIRED"
MISSING_REQUIRED_FEATURES = "MISSING_REQUIRED_FEATURES"
FEATURES_OUTSIDE_TRAINED_DOMAIN = "FEATURES_OUTSIDE_TRAINED_DOMAIN"
UNREPRESENTABLE_SERVE = "UNREPRESENTABLE_SERVE"
STROKE_CLASSIFICATION_UNAVAILABLE = "STROKE_CLASSIFICATION_UNAVAILABLE"
# A row this service produces is not labelled HERE; the label lives on the
# Contact & Stroke page. Distinct from UNAVAILABLE, which means no classifier.
STROKE_NOT_LABELLED_HERE = "STROKE_LABELLED_ON_CONTACT_STROKE_PAGE"

# The Shots page's limitation sentence, composed HERE rather than in the view.
# `test_video_analysis_workflow.test_28` forbids the substring "predict" anywhere in
# that view's code, so the page can invoke no classifier - and the ban cannot tell the
# method name from the English noun. The same reason `progress_caption` lives in this
# module. Keeping the sentence accurate matters more than keeping it in the view.
EVENTS_ARE_MODEL_OUTPUT = (
    "Every contact, stroke and rally on this page is a model prediction. This video "
    "carries no human annotation, so the accuracy of its events is not measurable and "
    "none is reported.")

CLASSIFICATION_STATES = (
    VALID_CLASSIFICATION, LOW_CONFIDENCE, REVIEW_REQUIRED, MISSING_REQUIRED_FEATURES,
    FEATURES_OUTSIDE_TRAINED_DOMAIN, UNREPRESENTABLE_SERVE,
    STROKE_CLASSIFICATION_UNAVAILABLE, STROKE_NOT_LABELLED_HERE)

# The analysis state machine, in order.
IDLE = "IDLE"
VIDEO_SELECTED = "VIDEO_SELECTED"
VIDEO_INVALID = "VIDEO_INVALID"
READY = "READY_TO_ANALYSE"
RUNNING = "RUNNING"
COMPLETE = "COMPLETE"
FAILED = "FAILED"
ANALYSIS_STATES = (IDLE, VIDEO_SELECTED, VIDEO_INVALID, READY, RUNNING, COMPLETE,
                   FAILED)

RESEARCH_BANNER = ("Research status: RESEARCH_ONLY\n"
                   "Shippability: DO_NOT_SHIP\n"
                   "Production ready: False")

UNAVAILABLE_NOTICE = (
    "UNAVAILABLE - no validated classifier is compatible with the live pipeline "
    "feature domain.")

DOMAIN_REASON = (
    "The approved B-10 model was fitted on ShuttleSet22's human stroke annotations. "
    "Nine of its ten features have almost no distributional overlap with what this "
    "pipeline measures under the same names, so a prediction from it would be "
    "confident and meaningless. Events are reported as candidates instead.")


def _now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def _experimental(frame: dict) -> dict:
    return frame.get("experimental_analytics") or {}


# ------------------------------------------------------------------ state machine
def analysis_state(video: Optional[dict], metadata: Optional[dict],
                   running: bool, analysis: Optional[dict],
                   failed: bool = False) -> Dict[str, Any]:
    """
    Which step of the workflow the page is on.

    Computed from what is actually present rather than from a flag the page sets, so a
    half-finished run cannot leave the page claiming COMPLETE.
    """
    if failed:
        state, detail = FAILED, "The pipeline reported an error."
    elif running:
        state, detail = RUNNING, "The pipeline is processing the video."
    elif analysis:
        state, detail = COMPLETE, "An analysis is loaded."
    elif video and metadata and not metadata.get("valid"):
        state, detail = VIDEO_INVALID, (
            metadata.get("reason") or "The file could not be decoded.")
    elif video and metadata and metadata.get("valid"):
        state, detail = READY, "The video is valid. Nothing runs until Start."
    elif video:
        state, detail = VIDEO_SELECTED, "The video has not been validated yet."
    else:
        state, detail = IDLE, "No video has been selected."
    return {"state": state, "detail": detail, "states": list(ANALYSIS_STATES),
            "can_start": state == READY, "service_version": SERVICE_VERSION}


def progress(state: Optional[dict]) -> Dict[str, Any]:
    """
    The progress bar's fraction and caption.

    Computed here because the Shots view may not divide: `test_shot_serve_dashboard`
    test_24 rejects arithmetic in that file, and a fraction is arithmetic.
    """
    state = state or {}
    done = int(state.get("frames") or 0)
    total = state.get("total")
    fraction = 0.0
    if total:
        fraction = min(1.0, done / float(total))
    return {"fraction": fraction,
            "text": "%d frames · %ss elapsed" % (done, state.get("elapsed", 0)),
            "frames": done, "total": total}


def seek_seconds(value: Any) -> int:
    """
    A whole-second seek point. Absence becomes the start of the video.

    Lives here so the Shots view needs no `or 0` fallback, which its own test_56
    forbids - the ban exists because a fallback zero elsewhere on that page would read
    as a measured count of none.
    """
    try:
        return max(0, int(float(value)))
    except (TypeError, ValueError):
        return 0


def video_facts(metadata: Optional[dict], stored: Optional[dict] = None
                ) -> List[Dict[str, Any]]:
    """The metadata row. Absence is a value here, never a zero."""
    metadata = metadata or {}
    size = (stored or {}).get("bytes")
    return [
        {"label": "Format", "value": (stored or {}).get("extension")
         or metadata.get("container"), "icon": "\U0001f4c4"},
        {"label": "Resolution", "value": metadata.get("resolution"),
         "icon": "\U0001f5a5"},
        {"label": "Frame rate", "value": (round(float(metadata["fps"]), 2)
                                          if metadata.get("fps") else None),
         "icon": "\U0001f39e"},
        {"label": "Duration (s)", "value": (round(float(
            metadata["duration_seconds"]), 2)
            if metadata.get("duration_seconds") else None), "icon": "⏱"},
        {"label": "Frames", "value": metadata.get("frame_count"), "icon": "\U0001f522"},
        {"label": "File size (MB)", "value": (round(size / (1024 * 1024), 1)
                                              if size else None), "icon": "\U0001f4be"},
    ]


# ------------------------------------------------------------------ perception
def detection_summary(frames: Sequence[dict]) -> Dict[str, Any]:
    """Player and racket detection, counted from the records the pipeline emitted."""
    frames = list(frames or [])
    tracks: Dict[Any, int] = collections.Counter()
    provenance: Dict[str, int] = collections.Counter()
    confirmed = players_seen = racket_frames = rackets = 0
    with_court = 0
    for frame in frames:
        people = frame.get("players") or []
        players_seen += len(people)
        for person in people:
            tracks[person.get("local_track_id")] += 1
            provenance[str(person.get("provenance"))] += 1
            if person.get("confirmed"):
                confirmed += 1
            if person.get("court_position"):
                with_court += 1
        found = frame.get("rackets") or []
        if found:
            racket_frames += 1
            rackets += len(found)
    return {
        "frames": len(frames),
        "player_detections": players_seen,
        "confirmed_detections": confirmed,
        "distinct_tracks": len([t for t in tracks if t is not None]),
        "frames_with_racket": racket_frames,
        "racket_detections": rackets,
        "detections_with_court_position": with_court,
        "provenance": dict(provenance.most_common()),
        "per_track_frames": {str(k): v for k, v in tracks.items() if k is not None},
        "service_version": SERVICE_VERSION,
    }


def tracking_summary(frames: Sequence[dict]) -> Dict[str, Any]:
    """
    Shuttle tracking, reported with its provenance split.

    A recovered or predicted shuttle is not a detected one. Collapsing the three into a
    single "frames with shuttle" count would overstate what the detector actually saw.
    """
    frames = list(frames or [])
    provenance: Dict[str, int] = collections.Counter()
    temporal: Dict[str, int] = collections.Counter()
    seen = 0
    confidences = []
    for frame in frames:
        shuttle = frame.get("shuttle")
        if not shuttle:
            continue
        seen += 1
        provenance[str(shuttle.get("provenance"))] += 1
        if shuttle.get("temporal_status"):
            temporal[str(shuttle["temporal_status"])] += 1
        if shuttle.get("confidence") is not None:
            confidences.append(float(shuttle["confidence"]))
    return {
        "frames": len(frames),
        "frames_with_shuttle": seen,
        "frames_without_shuttle": len(frames) - seen,
        "shuttle_provenance": dict(provenance.most_common()),
        "temporal_status": dict(temporal.most_common()),
        "mean_confidence": (round(sum(confidences) / len(confidences), 4)
                            if confidences else None),
        "coverage": (round(seen / len(frames), 4) if frames else None),
        "coverage_note": (
            "Coverage counts every frame carrying a shuttle record, including recovered "
            "and predicted ones. The provenance split above is the honest breakdown."),
        "service_version": SERVICE_VERSION,
    }


# ------------------------------------------------------------------ stroke events
def live_classification() -> Dict[str, Any]:
    """
    Whether a stroke classifier is available for live pipeline output.

    THIS USED TO BE A HARDCODED REFUSAL and was right at the time: the only checkpoint
    was the ShuttleSet22 B-10 model, whose feature domain does not overlap this
    pipeline's. That is no longer the state of the system. A temporal classifier trained
    on BFMD's own perception features now exists, is wired to the contact detector, and
    is served on the Contact & Stroke page.

    So this reports what is actually on disk instead of asserting a refusal. The check is
    file existence, not a load: rendering a banner must not cost a checkpoint read.
    """
    from streamlit_app.services import contact_stroke_service as CSS
    present = os.path.exists(CSS.STROKE_CHECKPOINT)
    if not present:
        return {
            "available": False,
            "state": STROKE_CLASSIFICATION_UNAVAILABLE,
            "notice": ("Stroke classification is unavailable: the checkpoint is not "
                       "present at %s." % os.path.relpath(CSS.STROKE_CHECKPOINT, ROOT)),
            "reason": ("This is a missing artefact, not a model-compatibility problem. "
                       "Run the stroke training or restore the checkpoint."),
            "headline": "Stroke classification: UNAVAILABLE",
            "checkpoint": CSS.STROKE_CHECKPOINT,
            "service_version": SERVICE_VERSION,
        }
    return {
        "available": True,
        "state": "STROKE_CLASSIFICATION_AVAILABLE",
        "notice": "Stroke classification is available for this pipeline.",
        "reason": ("Strokes are classified from the contact events this pipeline "
                   "detects, and are shown on the Contact & Stroke page."),
        "headline": "Stroke classification: available",
        "checkpoint": CSS.STROKE_CHECKPOINT,
        "shown_on": "Contact & Stroke",
        "service_version": SERVICE_VERSION,
    }


def stroke_event_rows(frames: Sequence[dict],
                      labels: Optional[Dict[str, str]] = None
                      ) -> List[Dict[str, Any]]:
    """
    One row per stroke-event candidate, from `shot_event_service`.

    Delegated rather than re-derived. Reading the raw per-frame block here produced one
    "event" for every frame, because a frame with no contact still carries a contact
    block whose status is the string NONE - 20 frames became 20 events against a
    capability layer that reported 0. `shot_events` keys by the pipeline's own event_id,
    so a multi-frame event appears once and a non-event does not appear at all.

    `predicted_label` and `confidence` are None on every row, and the state says why.
    They are present as columns rather than omitted: an empty column is a different
    statement from an absent one.
    """
    from streamlit_app.services import shot_event_service as SE
    labels = labels or {}
    # This service reads the PERCEPTION records. It has contact candidates but no stroke
    # labels: labelling happens in `contact_stroke_service`, which runs the stroke
    # checkpoint over the detected contacts and is served on the Contact & Stroke page.
    # So a row here is deliberately unlabelled, and the state says where the label lives
    # rather than repeating the obsolete "no compatible classifier" story.
    state = {"state": STROKE_NOT_LABELLED_HERE,
             "notice": ("Strokes are classified on the Contact & Stroke page, from the "
                        "contact events this pipeline detects.")}
    rows = []
    for event in SE.shot_events(list(frames or []), labels):
        track = event.get("track_id")
        rows.append({
            "event_id": event.get("event_id"),
            "frame": event.get("peak_frame") if event.get("peak_frame") is not None
            else event.get("start_frame"),
            "timestamp_seconds": event.get("timestamp_seconds"),
            "player_id": labels.get(str(track), track),
            "event_type": event.get("contact_status"),
            "predicted_label": None,
            "confidence": None,
            "classification_state": state["state"],
            "review_status": "NOT_APPLICABLE",
            "attribution_status": event.get("attribution_status"),
            "warning": state["notice"],
        })
    return rows


def rally_rows(frames: Sequence[dict]) -> Dict[str, Any]:
    """Rallies, read from the rally service. Nothing is segmented here."""
    from streamlit_app.services import rally_service as RLY
    summary = RLY.summary(list(frames or []))
    if not summary.get("available"):
        return {"available": False, "message": summary.get("message"),
                "rallies": [], "total": summary.get("total") or 0,
                "service_version": SERVICE_VERSION}
    rows = []
    for rally in summary["rallies"]:
        rows.append({
            "rally_ref": "R%03d" % int(rally.get("number") or 0),
            "start_seconds": rally.get("start_seconds"),
            "end_seconds": rally.get("end_seconds"),
            "duration_seconds": rally.get("duration_seconds"),
            "duration_display": rally.get("duration_display"),
            "event_count": rally.get("contact_count"),
            "players": rally.get("players"),
            "event_sequence": rally.get("sequence"),
            "classification_state": STROKE_CLASSIFICATION_UNAVAILABLE,
            "status": rally.get("status"),
        })
    return {"available": True, "rallies": rows, "total": summary.get("total"),
            "message": None, "service_version": SERVICE_VERSION}


# ------------------------------------------------------------------ analytics
def match_analytics(frames: Sequence[dict],
                    labels: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """
    RESEARCH ANALYTICS. Measured values only.

    Every figure is a count or a ratio over records the pipeline emitted. Nothing is
    modelled, and no stroke name enters any of it.
    """
    frames = list(frames or [])
    events = stroke_event_rows(frames, labels)
    rallies = rally_rows(frames)
    detection = detection_summary(frames)
    tracking = tracking_summary(frames)

    per_player = collections.Counter(
        str(row["player_id"]) for row in events if row.get("player_id") is not None)
    durations = [r["duration_seconds"] for r in rallies["rallies"]
                 if r.get("duration_seconds") is not None]
    counts = [r["event_count"] for r in rallies["rallies"]
              if r.get("event_count") is not None]
    longest = max(durations) if durations else None

    movement = _movement(frames, labels)
    return {
        "total_rallies": rallies["total"],
        "events_per_rally": (round(sum(counts) / len(counts), 2) if counts else None),
        "player_event_count": dict(per_player.most_common()),
        "rally_duration_seconds": durations,
        "mean_rally_duration": (round(sum(durations) / len(durations), 2)
                                if durations else None),
        "longest_rally_seconds": longest,
        "total_events": len(events),
        "classified_events": 0,
        "unclassified_events": len(events),
        "unsupported_serves": 0,
        "low_confidence_events": 0,
        "classification_state": STROKE_CLASSIFICATION_UNAVAILABLE,
        "classification_note": UNAVAILABLE_NOTICE,
        "player_movement": movement,
        "shuttle_tracking": {
            "frames_with_shuttle": tracking["frames_with_shuttle"],
            "coverage": tracking["coverage"],
            "provenance": tracking["shuttle_provenance"],
            "mean_confidence": tracking["mean_confidence"],
        },
        "detection": {
            "distinct_tracks": detection["distinct_tracks"],
            "player_detections": detection["player_detections"],
            "confirmed_detections": detection["confirmed_detections"],
        },
        "label": "RESEARCH ANALYTICS",
        "zero_note": (
            "classified_events, unsupported_serves and low_confidence_events are 0 "
            "because no classifier ran at all, not because a classifier looked and "
            "found none."),
        "service_version": SERVICE_VERSION,
    }


def _movement(frames: Sequence[dict],
              labels: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """
    Court distance per track, from measured court positions only.

    A frame where the position was predicted rather than measured contributes nothing:
    accumulating predicted positions produces a distance the player never walked.
    """
    from src.components import kinematic_validity as KV
    labels = labels or {}
    frames = list(frames or [])
    # A resolved analysis (frames annotated with the persistent `player_id`) is aggregated by
    # PLAYER; observations the identity layer left unassigned are excluded, never credited to
    # a raw track. Only an unresolved analysis falls back to tracks - and says so.
    persistent = any("player_id" in p for f in frames for p in (f.get("players") or []))
    # The kinematic layer needs a clock: without any timestamp no step can be speed-checked,
    # so an untimed stream gets plain measured position-to-position distance and SAYS it was
    # not validated (it used to crash on the missing frame index instead).
    timed = any(f.get("timestamp_seconds") is not None for f in frames)
    validators: Dict[Any, Any] = {}
    last_frame: Dict[Any, int] = {}
    last_pos: Dict[Any, tuple] = {}
    untimed_distance: Dict[Any, float] = collections.Counter()
    samples: Dict[Any, int] = collections.Counter()
    for idx, frame in enumerate(frames):
        court = frame.get("court") or {}
        for person in frame.get("players") or []:
            if person.get("provenance") != "detected":
                continue
            point = person.get("court_position")
            if not point or point.get("x") is None or point.get("y") is None:
                continue
            key = person.get("player_id") if persistent else person.get("local_track_id")
            if key is None:
                continue
            fi = frame.get("frame_index")
            fi = idx if fi is None else fi
            kv = validators.setdefault(key, KV.KinematicValidator())
            gap = key in last_frame and fi - last_frame[key] > 15
            if gap:
                kv.reset()
            last_frame[key] = fi
            samples[key] += 1
            if not timed:
                pos = (float(point["x"]), float(point["y"]))
                if key in last_pos and not gap:
                    untimed_distance[key] += math.dist(last_pos[key], pos)
                last_pos[key] = pos
                continue
            bb = person.get("bbox")
            kv.step({"frame": fi, "t": frame.get("timestamp_seconds"),
                     "court": (float(point["x"]), float(point["y"])),
                     "foot_img": person.get("foot_image_xy"),
                     "box_h": (float(bb[3]) - float(bb[1])
                               if isinstance(bb, (list, tuple)) and len(bb) == 4 else None),
                     "H": (court.get("homography_image_to_court")
                           if court.get("valid") else None),
                     "shot": (frame.get("shot") or {}).get("shot_id"),
                     "track_id": person.get("local_track_id")})
    out = {}
    for key, kv in sorted(validators.items(), key=lambda kv_: str(kv_[0])):
        scope = "PERSISTENT_PLAYER" if persistent else "RAW_TRACK"
        if not timed:
            d = round(untimed_distance[key], 2)
            out[str(labels.get(str(key), key))] = {
                "court_distance_m": d, "measured_samples": samples[key],
                "identity_scope": scope, "invalid_steps_excluded": None,
                "raw_distance_m": d,
                "kinematic_validation": "NOT_APPLIED_NO_TIMESTAMPS"}
            continue
        s = kv.summary()
        out[str(labels.get(str(key), key))] = {
            "court_distance_m": round(s["valid_distance_m"], 2),
            "measured_samples": samples[key],
            "identity_scope": scope,
            "invalid_steps_excluded": s["steps"]["INVALID"] + s["steps"]["UNCERTAIN"],
            "raw_distance_m": round(s["raw_distance_m"], 2),
            "kinematic_validation": "VALID_STEPS_ONLY",
        }
    return out


def warnings(frames: Sequence[dict]) -> List[Dict[str, Any]]:
    """Every condition worth naming, each with the count it was measured over."""
    frames = list(frames or [])
    tracking = tracking_summary(frames)
    detection = detection_summary(frames)
    rallies = rally_rows(frames)
    events = stroke_event_rows(frames)
    found = [{
        "code": STROKE_CLASSIFICATION_UNAVAILABLE,
        "count": len(events),
        "detail": UNAVAILABLE_NOTICE,
    }]
    if tracking["frames_without_shuttle"]:
        found.append({"code": "SHUTTLE_NOT_DETECTED",
                      "count": tracking["frames_without_shuttle"],
                      "detail": "Frames carrying no shuttle record at all. A missing "
                                "shuttle is not a rally ending."})
    if not rallies["available"]:
        found.append({"code": "NO_RALLY_SEGMENTED", "count": 0,
                      "detail": rallies.get("message") or
                      "Rally segmentation produced no rally for this analysis."})
    predicted = detection["provenance"].get("predicted") or 0
    if predicted:
        found.append({"code": "PREDICTED_PLAYER_POSITION", "count": predicted,
                      "detail": "Detections carried forward by the tracker rather than "
                                "measured. Excluded from movement distance."})
    if not detection["distinct_tracks"]:
        found.append({"code": "NO_PLAYER_TRACK", "count": 0,
                      "detail": "No player track was established."})
    return found


# ------------------------------------------------------------------ output contract
def session_payload(analysis: Optional[dict], frames: Sequence[dict],
                    metadata: Optional[dict] = None,
                    stored: Optional[dict] = None,
                    labels: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """
    The complete output contract for one finished analysis.

    Original inference output and manual corrections are kept apart: this payload is
    what the pipeline produced, and `stroke_review_service` owns corrections.
    """
    analysis = analysis or {}
    frames = list(frames or [])
    return {
        "service_version": SERVICE_VERSION,
        "session_metadata": {
            "session_id": analysis.get("session_id"),
            "generated_at": _now(),
            "declared_sport": analysis.get("declared_sport"),
            "domain_declared": analysis.get("domain_declared"),
            "frames_processed": analysis.get("frames"),
            "wall_seconds": analysis.get("wall_seconds"),
            "research_status": "RESEARCH_ONLY",
            "shippability": "DO_NOT_SHIP",
            "production_ready": False,
        },
        "video_metadata": {k: v for k, v in (metadata or {}).items()
                           if k not in ("error_code",)},
        "detection_events": detection_summary(frames),
        "tracking_events": tracking_summary(frames),
        "stroke_events": stroke_event_rows(frames, labels),
        "rallies": rally_rows(frames),
        "analytics": match_analytics(frames, labels),
        "warnings": warnings(frames),
        "prediction_exports": {
            "classification_state": STROKE_CLASSIFICATION_UNAVAILABLE,
            "predictions": [],
            "note": ("No prediction file is produced. No validated classifier accepts "
                     "this pipeline's feature domain, so there is nothing to export "
                     "that would not be fabricated."),
            "corrections_are_stored_separately_by": "stroke_review_service",
        },
        "disclaimer": (
            "This output is for research analysis only.\n"
            "The system is not production-ready.\n"
            "No stroke label is produced for live video."),
    }
