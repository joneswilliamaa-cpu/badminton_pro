"""
One rally record set per analysis, for every page.

THE DEFECT THIS REMOVES (O18)
    Three pages answered "how many rallies?" from three sources and disagreed on the same
    analysis: Contact & Stroke and Performance said 8, Rallies and Overview said none was
    produced, Shots said 0.

      * `rally_service.summary`            only the pipeline's own rally layer
      * `contact_stroke_service` result    the pipeline layer if it published, otherwise the
                                           segmenter over the detected contacts
      * the Shots card                     rendered a missing total as the number 0

THE RULE
    The contact/stroke result's rally block is the authority, because it already prefers
    the pipeline's records and names which source answered. This module turns that block
    into canonical records with stable ids and an explicit state, and every reader goes
    through `for_frames` / `summary` / `table`.

A COUNT IS A NUMBER ONLY WHEN IT WAS MEASURED
    `total` is None unless the state is AVAILABLE. Zero means a segmenter ran and found no
    rally; None means nothing can be said. No reader may print None as 0.

HOW READERS FIND IT
    The page that holds the analysis publishes the canonical set once per render
    (`publish`), keyed by the analysis the frames belong to. Services that are handed only
    the frame records look it up with `for_frames`. If nothing was published for those
    frames the answer is the pipeline layer alone, labelled as such, and still never 0 for
    "not measured".
"""
from __future__ import annotations

import hashlib
import threading
from typing import Any, Dict, List, Optional, Sequence, Tuple

SERVICE_VERSION = "canonical_rally_service/2"
# The record contract. Bumped when a field is added or its meaning changes.
SCHEMA_VERSION = "canonical_rally/2"
RECORD_FIELDS = ("schema_version", "rally_id", "analysis_id", "number", "start_frame",
                 "end_frame", "start_timestamp", "end_timestamp", "duration_seconds",
                 "event_ids", "event_count", "hitter_refs", "winner_player_id", "confidence",
                 "status", "provenance")

AVAILABLE, UNAVAILABLE = "AVAILABLE", "UNAVAILABLE"
UNCERTAIN, INCOMPLETE, NOT_EVALUATED = "UNCERTAIN", "INCOMPLETE", "NOT_EVALUATED"
STATES = (AVAILABLE, UNAVAILABLE, UNCERTAIN, INCOMPLETE, NOT_EVALUATED)

SOURCE_PIPELINE = "pipeline_rally_records"
SOURCE_SEGMENTER = "rally_segmenter_over_detected_contacts"
SOURCE_PIPELINE_ONLY = "pipeline_rally_records_only"

NOT_AVAILABLE_TEXT = "Not available"
NO_RESULT_MESSAGE = ("Rally information is not available for this analysis: the contact and "
                     "rally stage has not produced a result.")

_LOCK = threading.Lock()
_PUBLISHED: Dict[Tuple, Dict[str, Any]] = {}
_MAX_PUBLISHED = 64


# ------------------------------------------------------------------ identity
def frames_key(frames: Optional[Sequence[dict]]) -> Optional[Tuple]:
    """Which analysis a frame list belongs to: its video id, length and frame span."""
    frames = frames or []
    if not frames:
        return None
    first, last = frames[0], frames[-1]
    video = next((str(r["video_id"]) for r in frames
                  if isinstance(r, dict) and r.get("video_id")), None)
    if video is None:
        return None

    def index(record):
        return record.get("frame_index", record.get("frame")) if isinstance(record, dict) \
            else None
    return (video, len(frames), index(first), index(last))


def rally_id(analysis_id: str, number: int, start_frame, end_frame, source: str) -> str:
    """Stable for the same analysis and the same rally, whichever page asks."""
    text = "|".join(str(part) for part in (analysis_id, number, start_frame, end_frame, source))
    return "rally_" + hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


# ------------------------------------------------------------------ construction
def _frame(seconds, fps) -> Optional[int]:
    if seconds is None or not fps:
        return None
    return int(round(float(seconds) * float(fps)))


def _record(row: Dict[str, Any], analysis_id: str, source: str, fps) -> Dict[str, Any]:
    start, end = row.get("start_seconds"), row.get("end_seconds")
    start_frame = row.get("start_frame", _frame(start, fps))
    end_frame = row.get("end_frame", _frame(end, fps))
    number = int(row.get("number") or 0)
    duration = row.get("duration_seconds")
    sequence = list(row.get("sequence") or [])
    measured = start is not None and end is not None and duration is not None
    return {
        "schema_version": SCHEMA_VERSION,
        "rally_id": rally_id(analysis_id, number, start_frame, end_frame, source),
        "analysis_id": analysis_id,
        "number": number,
        "rally_ref": row.get("rally_ref") or "RALLY_%02d" % number,
        "start_frame": start_frame,
        "end_frame": end_frame,
        "start_timestamp": start,
        "end_timestamp": end,
        "duration_seconds": duration,
        "event_ids": ["contact_f%s" % item.get("frame") for item in sequence
                      if item.get("frame") is not None],
        "event_count": row.get("stroke_count", len(sequence)) if measured else None,
        # Who hit each contact, where the evidence layer committed to an answer. `player_id`
        # is None for a contact whose hitter is UNCERTAIN or HITTER_UNKNOWN; the decoder's
        # own answer stays on the sequence step and is never promoted here. When the hitter
        # evidence layer did not run, the state is NOT_EVALUATED and no hitter is named.
        "hitter_refs": [{"event_id": "contact_f%s" % item.get("frame"),
                         "frame": item.get("frame"),
                         "hitter_state": item.get("hitter_state") or NOT_EVALUATED,
                         "player_id": (item.get("hitter_player_id")
                                       if item.get("hitter_state") in ("CONFIRMED", "INFERRED")
                                       else None)}
                        for item in sequence if item.get("frame") is not None],
        "sequence": sequence,
        # No layer observes who won a point. Never inferred.
        "winner_player_id": None,
        "confidence": None,
        "status": AVAILABLE if measured else UNCERTAIN,
        "source_status": row.get("status"),
        "provenance": source,
    }


def from_result(result: Optional[Dict[str, Any]],
                analysis: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """The canonical set for one analysis, from the contact/stroke result."""
    analysis = analysis or {}
    analysis_id = str(analysis.get("session_id") or "unknown_analysis")
    out: Dict[str, Any] = {"service_version": SERVICE_VERSION, "analysis_id": analysis_id,
                           "status": UNAVAILABLE, "rallies": [], "total": None,
                           "source": None, "source_note": None, "message": NO_RESULT_MESSAGE}
    if analysis.get("status") in ("INCOMPLETE", "FAILED", "STOPPED") \
            or analysis.get("complete") is False:
        out.update(status=INCOMPLETE,
                   message="The analysis did not finish, so its rallies are incomplete "
                           "and no count is shown.")
        return out
    if not isinstance(result, dict):
        return out
    # the contact/stroke result publishes its rally block under "rally"
    block = result.get("rally")
    if block is None:
        block = result.get("rallies")
    if isinstance(block, list):                       # an older result shape
        block = {"available": bool(block), "rallies": block, "total": len(block),
                 "source": result.get("rally_source")}
    if not isinstance(block, dict):
        return out
    source = block.get("source")
    fps = result.get("fps") or (result.get("video") or {}).get("fps")
    rows = list(block.get("rallies") or [])
    if block.get("available") and rows:
        records = [_record(row, analysis_id, source or "unknown", fps) for row in rows]
        ids = [r["rally_id"] for r in records]
        if len(set(ids)) != len(ids):                 # never publish duplicates
            seen, unique = set(), []
            for record in records:
                if record["rally_id"] not in seen:
                    seen.add(record["rally_id"])
                    unique.append(record)
            records = unique
        out.update(status=AVAILABLE, rallies=records, total=len(records), source=source,
                   source_note=block.get("source_note"), message=None)
        return out
    if source == SOURCE_SEGMENTER and not rows:
        # the segmenter ran over real contacts and closed no rally: a measured zero
        out.update(status=AVAILABLE, total=0, source=source,
                   source_note=block.get("source_note"),
                   message=block.get("message") or "The segmenter produced no rally.")
        return out
    out.update(source=source, message=block.get("message") or NO_RESULT_MESSAGE)
    return out


def from_pipeline_only(frames: Optional[Sequence[dict]]) -> Dict[str, Any]:
    """
    The pipeline's own rally layer and nothing else. Used when no page has published a
    canonical set for these frames. An empty layer is UNAVAILABLE, not zero: the layer is
    experimental and the contact-based segmenter may still find rallies.
    """
    from streamlit_app.services import rally_service as RLY
    summary = RLY.summary(list(frames or []))
    key = frames_key(frames)
    analysis_id = key[0] if key else "unknown_analysis"
    out = {"service_version": SERVICE_VERSION, "analysis_id": analysis_id,
           "status": UNAVAILABLE, "rallies": [], "total": None,
           "source": SOURCE_PIPELINE_ONLY,
           "source_note": "only the pipeline's rally layer was consulted",
           "message": summary.get("message") or NO_RESULT_MESSAGE}
    rows = summary.get("rallies") or []
    if summary.get("available") and rows:
        shaped = [{"number": r.get("number"), "start_seconds": r.get("start_seconds"),
                   "end_seconds": r.get("end_seconds"),
                   "start_frame": r.get("start_frame"), "end_frame": r.get("end_frame"),
                   "duration_seconds": r.get("duration_seconds"), "status": r.get("status"),
                   "stroke_count": r.get("contact_count"), "sequence": []} for r in rows]
        records = [_record(row, analysis_id, SOURCE_PIPELINE_ONLY, None) for row in shaped]
        for record, row in zip(records, rows):
            record["event_count"] = row.get("contact_count")
        out.update(status=AVAILABLE, rallies=records, total=len(records), message=None)
    return out


# ------------------------------------------------------------------ publication
def publish(frames: Optional[Sequence[dict]], canonical: Dict[str, Any]) -> None:
    key = frames_key(frames)
    if key is None:
        return
    with _LOCK:
        _PUBLISHED.pop(key, None)
        _PUBLISHED[key] = canonical
        while len(_PUBLISHED) > _MAX_PUBLISHED:
            _PUBLISHED.pop(next(iter(_PUBLISHED)))


def invalidate(frames: Optional[Sequence[dict]] = None) -> None:
    """Forget the published set for these frames (or all), e.g. after a re-analysis."""
    with _LOCK:
        if frames is None:
            _PUBLISHED.clear()
        else:
            _PUBLISHED.pop(frames_key(frames), None)


def for_frames(frames: Optional[Sequence[dict]]) -> Dict[str, Any]:
    """The canonical set for the analysis these frames belong to."""
    key = frames_key(frames)
    if key is not None:
        with _LOCK:
            found = _PUBLISHED.get(key)
        if found is not None:
            return found
    return from_pipeline_only(frames)


# ------------------------------------------------------------------ reader shapes
def _clock(seconds) -> str:
    if seconds is None:
        return NOT_AVAILABLE_TEXT
    seconds = float(seconds)
    return "%d:%04.1f" % (int(seconds // 60), seconds % 60)


def _duration_text(seconds) -> str:
    return NOT_AVAILABLE_TEXT if seconds is None else "%.1f s" % float(seconds)


def count_text(canonical: Dict[str, Any]) -> str:
    """The rally count as a page prints it. Never "0" for "not measured"."""
    total = canonical.get("total")
    if canonical.get("status") != AVAILABLE or total is None:
        return NOT_AVAILABLE_TEXT
    return str(int(total))


def summary(frames: Optional[Sequence[dict]] = None,
            canonical: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """The shape `rally_service.summary` returns, fed from the canonical set."""
    from streamlit_app.services import rally_service as RLY
    canonical = canonical or for_frames(frames)
    base = {"service_version": SERVICE_VERSION, "status": canonical["status"],
            "source": canonical.get("source"), "source_note": canonical.get("source_note"),
            "analysis_id": canonical.get("analysis_id")}
    if canonical["status"] != AVAILABLE or not canonical["rallies"]:
        return {**base, "available": False, "rallies": [], "total": canonical.get("total"),
                "measured_durations": None, "longest": None, "average": None,
                "excluded": None,
                "message": canonical.get("message") or NO_RESULT_MESSAGE}
    rows = []
    for record in canonical["rallies"]:
        duration = record["duration_seconds"]
        rows.append({
            "number": record["number"], "rally_id": record["rally_id"],
            "start_seconds": record["start_timestamp"], "end_seconds": record["end_timestamp"],
            "start_frame": record["start_frame"], "end_frame": record["end_frame"],
            "duration_seconds": duration, "duration_display": _duration_text(duration),
            "contact_count": record["event_count"], "sequence": record["sequence"],
            "status": "MEASURED" if duration is not None else "END_NOT_OBSERVED",
            "players": None})
    measured = [r for r in rows if r["duration_seconds"] is not None]
    excluded = len(rows) - len(measured)
    # `max` selects an existing measurement. No average is computed: no layer publishes one.
    longest = max(measured, key=lambda r: r["duration_seconds"]) if measured else None
    return {**base, "available": True, "rallies": rows, "total": len(rows),
            "measured_durations": len(measured), "excluded": excluded,
            "longest": longest,
            "longest_display": longest["duration_display"] if longest else None,
            "average_seconds": None, "average_display": None,
            "average_note": RLY.AVERAGE_NOT_PUBLISHED, "subset_rule": RLY.SUBSET_RULE,
            "exclusion_note": ("%d rall%s excluded because the duration could not be "
                               "measured." % (excluded, "y was" if excluded == 1
                                              else "ies were")) if excluded else "",
            "message": ""}


def segments(frames: Optional[Sequence[dict]] = None,
             canonical: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """The shape `rally_service.segments` returns, fed from the canonical set."""
    from streamlit_app.services import rally_service as RLY
    canonical = canonical or for_frames(frames)
    out = []
    for record in canonical["rallies"]:
        duration = record["duration_seconds"]
        out.append({
            "number": record["number"], "rally_id": record["rally_id"],
            "status": record.get("source_status") or record["status"],
            "start_frame": record["start_frame"], "start_seconds": record["start_timestamp"],
            "end_frame": record["end_frame"], "end_seconds": record["end_timestamp"],
            "observation_frames": None,
            "duration_seconds": duration,
            "duration_status": RLY.MEASURED if duration is not None else RLY.MISSING_DURATION,
            "duration_display": _duration_text(duration) if duration is not None
            else "Duration not measured"})
    return out


def participation(frames: Optional[Sequence[dict]] = None, track_id: Optional[str] = None,
                  canonical: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Which canonical rallies a player was tracked during (a tracking fact, not a result)."""
    from streamlit_app.services import rally_service as RLY
    return RLY.participation(frames, track_id, found=segments(frames, canonical))


def winner(frames: Optional[Sequence[dict]] = None, rally_ref: Optional[str] = None):
    """No layer observes a point outcome, so this is always the refusal, never a name."""
    from streamlit_app.services import rally_service as RLY
    return RLY.winner(frames, rally_ref)


def details(frames: Optional[Sequence[dict]], number,
            canonical: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """One rally with the contacts inside its own window, from the canonical set."""
    canonical = canonical or for_frames(frames)
    if canonical.get("source") == SOURCE_PIPELINE_ONLY:
        # No contact/stroke result was published for these frames, so the set IS the
        # pipeline's rally layer. That layer's own reader counts the contact events inside
        # each rally window from the frames; the same records, with their detail.
        from streamlit_app.services import rally_service as RLY
        return RLY.rally_details(frames, number)
    record = next((r for r in canonical["rallies"] if r["number"] == number), None)
    if record is None:
        return {"service_version": SERVICE_VERSION, "available": False, "rally": None,
                "contacts": [], "contact_count": None,
                "message": "That rally is not present in this analysis."}
    bounded = record["start_timestamp"] is not None and record["end_timestamp"] is not None
    named = [item for item in record["sequence"]
             if item.get("stroke_display") not in (None, "", "Unknown")]
    return {
        "service_version": SERVICE_VERSION, "available": True, "bounded": bounded,
        "rally": {**record, "duration_display": _duration_text(record["duration_seconds"])},
        "contacts": [{"glyph": "◉", "timestamp_seconds": None, "clock": item.get("clock"),
                      "status": "DETECTED", "frame": item.get("frame"),
                      "player_id": item.get("player_id"),
                      "hitter_state": item.get("hitter_state") or NOT_EVALUATED,
                      "hitter_player_id": item.get("hitter_player_id"),
                      "stroke_display": item.get("stroke_display")}
                     for item in record["sequence"]] if bounded else [],
        "contact_count": record["event_count"] if bounded else None,
        "window_note": "" if bounded else ("This rally has no measured end, so contact "
                                           "events cannot be attributed to it."),
        "stroke_status": "Predicted labels, not validated" if named
        else "Not currently available",
        "stroke_reason": ("Stroke names on a contact are model predictions. Their accuracy "
                          "has not been measured on eligible footage."),
        "never_named": ("A contact without a classified stroke is shown as a contact, never "
                        "as a smash, drop, clear or drive."),
        "message": ""}


def table(frames: Optional[Sequence[dict]] = None,
          canonical: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """The shape `video_analysis_service.rally_rows` returns. `total` is None, not 0, when
    nothing was measured."""
    canonical = canonical or for_frames(frames)
    if canonical["status"] != AVAILABLE or not canonical["rallies"]:
        return {"available": False, "message": canonical.get("message") or NO_RESULT_MESSAGE,
                "rallies": [], "total": canonical.get("total"),
                "status": canonical["status"], "source": canonical.get("source"),
                "service_version": SERVICE_VERSION}
    rows = []
    for record in canonical["rallies"]:
        players = sorted({str(item.get("player_id")) for item in record["sequence"]
                          if item.get("player_id")})
        rows.append({
            "rally_ref": "R%03d" % record["number"], "rally_id": record["rally_id"],
            "start_seconds": record["start_timestamp"],
            "end_seconds": record["end_timestamp"],
            "duration_seconds": record["duration_seconds"],
            "duration_display": _duration_text(record["duration_seconds"]),
            "event_count": record["event_count"],
            "players": ", ".join(players) if players else None,
            "event_sequence": " → ".join(str(item.get("stroke_display") or "?")
                                         for item in record["sequence"]) or None,
            "status": "MEASURED" if record["duration_seconds"] is not None
            else "END_NOT_OBSERVED"})
    return {"available": True, "rallies": rows, "total": len(rows), "message": None,
            "status": AVAILABLE, "source": canonical.get("source"),
            "service_version": SERVICE_VERSION}
