"""
The adapter: this project's records and events -> the one view model every drawing reads.

THE RULE
    The visualization invents nothing. Every field is read from an existing output through an
    explicit mapping below; a field the pipeline does not provide is marked UNAVAILABLE, and a
    stroke the classifier did not name is shown by its outcome, never as a label.

    perception record (src/schemas/perception_schema)   -> frame view
        players[].local_track_id   -> track_label "T<id>" (a TRANSIENT tracker id, never a
                                      person; it can change at a cut or a re-detection)
        players[].bbox, confidence, provenance
        players[].pose.keypoints   -> keypoints [(x, y, confidence)] (17, COCO order) or None
        players[].court_position   -> court_xy (project metres) ONLY when this frame's own
                                      court passes `court_policy.check_quad`
        shuttle.bbox               -> shuttle_xy (image pixels). The shuttle has NO court
                                      position in this pipeline: it is an image detection
        court                      -> court state (COURT_SOUND / COURT_FAILED_CHECK / NO_COURT)
    contact/stroke result + stroke_report_diagnostics trace  -> event view
        frame_id, timestamp, rally_id
        player_id                  -> player ONLY when the identity layer resolved one at the
                                      contact; otherwise UNATTRIBUTED (never the nearest box)
        outcome, label, score      -> PREDICTED shows the label and its score; every other
                                      outcome shows itself (ABSTAINED, ATTRIBUTION_UNRESOLVED,
                                      INVALID_FEATURES, MODEL_UNAVAILABLE, NOT_INVOKED)
    side_first_attribution layer (src/contact_events/hitter_attribution; only when it ran)
                                   -> view["side_first_attribution"][frame]: TRACK with the
                                      tracker label, or UNKNOWN with its reasons. Shown BESIDE the
                                      event's `player`, never in place of it: a track is not a
                                      person, and identity stays the identity layer's
    landing_estimate layer (src/contact_events/landing_estimate; only when it ran)
                                   -> view["landings"]: ESTIMATED landings in project metres with
                                      their uncertainty and line call; ABSTAINED ones keep only
                                      their reasons and are never drawn
    A result without those layers gives exactly the view it gave before they existed.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence

from courtside_viz import court as CT

VIEW_VERSION = "courtside_viz_view/1"
UNAVAILABLE = "UNAVAILABLE"
UNATTRIBUTED = "UNATTRIBUTED"


def _keypoints(player: Dict[str, Any]) -> Optional[List[tuple]]:
    pose = player.get("pose")
    kps = pose.get("keypoints") if isinstance(pose, dict) else None
    if not isinstance(kps, list) or len(kps) != 17:
        return None
    out = []
    for k in kps:
        if isinstance(k, dict) and k.get("x") is not None and k.get("y") is not None:
            out.append((float(k["x"]), float(k["y"]), float(k.get("confidence") or 0.0)))
        else:
            out.append((0.0, 0.0, 0.0))      # absent joint: drawn as nothing (confidence 0)
    return out


def frame_view(record: Dict[str, Any],
               frame_wh: Optional[tuple] = None) -> Dict[str, Any]:
    court_state = CT.frame_court_state(record, frame_wh)
    players = []
    for p in record.get("players") or []:
        if not isinstance(p, dict) or not isinstance(p.get("bbox"), list):
            continue
        xy, status = CT.player_position(p, court_state)
        tid = p.get("local_track_id")
        players.append({
            "track_id": tid,
            "track_label": "T%s" % tid if tid is not None else UNAVAILABLE,
            "bbox": [float(v) for v in p["bbox"]],
            "confidence": p.get("confidence"),
            "provenance": p.get("provenance"),
            "keypoints": _keypoints(p),
            "court_xy": xy,
            "court_xy_status": status,
        })
    s = record.get("shuttle")
    shuttle = None
    if isinstance(s, dict) and isinstance(s.get("bbox"), list) and len(s["bbox"]) == 4:
        x0, y0, x1, y1 = (float(v) for v in s["bbox"])
        shuttle = {"xy": ((x0 + x1) / 2.0, (y0 + y1) / 2.0),
                   "confidence": s.get("confidence"), "court_xy": UNAVAILABLE}
    return {"frame": record.get("frame_index"),
            "timestamp_seconds": record.get("timestamp_seconds"),
            "court": {"state": court_state["state"], "reasons": court_state.get("reasons")},
            "players": players,
            "shuttle": shuttle,
            "rackets": [r.get("bbox") for r in record.get("rackets") or []
                        if isinstance(r, dict)]}


def event_views(result: Optional[Dict[str, Any]],
                diagnostics: Optional[Dict[str, Any]] = None) -> Dict[int, Dict[str, Any]]:
    """frame -> the contact drawn on it, from the stroke trace (one record per contact)."""
    from streamlit_app.services import stroke_report_diagnostics as SRD
    events = {e.get("frame_id"): e for e in (result or {}).get("events") or []}
    out = {}
    for row in SRD.event_trace(result, diagnostics):
        frame = row.get("frame")
        if not isinstance(frame, int):
            continue
        event = events.get(frame) or {}
        out[frame] = {
            "event_id": row.get("event_id"),
            "frame": frame,
            "timestamp_seconds": row.get("timestamp_seconds"),
            "rally_id": event.get("rally_id"),
            "side": (row.get("hitter") or {}).get("side"),
            "player": (row.get("hitter") or {}).get("player") or UNATTRIBUTED,
            # the tracklet the identity layer bound the contact to (None when it did not)
            "track_id": event.get("track_id") if (row.get("hitter") or {}).get("player")
            else None,
            "outcome": row.get("outcome"),
            "label": row.get("label") if row.get("outcome") == SRD.PREDICTED else None,
            "score": row.get("score") if row.get("outcome") == SRD.PREDICTED else None,
            "score_meaning": row.get("score_meaning"),
            "reason": row.get("reason"),
        }
    return out


def attribution_views(result: Optional[Dict[str, Any]]) -> Optional[Dict[int, Dict[str, Any]]]:
    """frame -> the side-first attribution's outcome, or None when that layer did not run."""
    block = (result or {}).get("side_first_attribution")
    if not isinstance(block, dict) or block.get("state") != "OK":
        return None
    out = {}
    for r in block.get("records") or []:
        f = r.get("frame")
        if not isinstance(f, int) or isinstance(f, bool):
            continue
        ok = r.get("attribution") == "TRACK" and r.get("track_id") is not None
        out[f] = {"attribution": "TRACK" if ok else "UNKNOWN",
                  "track_label": "T%s" % r["track_id"] if ok else None,
                  "side": r.get("side") if ok else None,
                  "confidence": r.get("confidence") if ok else None,
                  "reasons": list(r.get("reasons") or [])}
    return out


def landing_views(result: Optional[Dict[str, Any]]) -> Optional[List[Dict[str, Any]]]:
    """The landing layer's records as the view draws them, or None when it did not run."""
    block = (result or {}).get("landing_estimate")
    if not isinstance(block, dict) or block.get("state") != "OK":
        return None
    out = []
    for r in block.get("records") or []:
        if r.get("status") == "ESTIMATED":
            xy = r.get("court_xy_m")
            lf = r.get("landing_frame")
            if not (isinstance(xy, list) and len(xy) == 2 and isinstance(lf, int)):
                continue
            out.append({"status": "ESTIMATED", "contact_frame": r.get("contact_frame"),
                        "landing_frame": lf, "court_xy": [float(xy[0]), float(xy[1])],
                        "uncertainty_m": r.get("uncertainty_m"),
                        "call": (r.get("line_call") or {}).get("call"), "half": r.get("half")})
        elif r.get("status") == "ABSTAINED":
            out.append({"status": "ABSTAINED", "contact_frame": r.get("contact_frame"),
                        "reasons": list(r.get("reasons") or [])})
    return out


def build(records: Sequence[Dict[str, Any]], result: Optional[Dict[str, Any]] = None,
          diagnostics: Optional[Dict[str, Any]] = None,
          frame_wh: Optional[tuple] = None) -> Dict[str, Any]:
    """The whole view model: frames by index, events by frame, and how it was built."""
    frames = {}
    for rec in records or []:
        if isinstance(rec, dict) and isinstance(rec.get("frame_index"), int):
            frames[rec["frame_index"]] = frame_view(rec, frame_wh)
    states = [f["court"]["state"] for f in frames.values()]
    view = {
        "view_version": VIEW_VERSION,
        "frames": frames,
        "events": event_views(result, diagnostics),
        "court_states": {s: states.count(s) for s in sorted(set(states))},
        "court_frame": CT.FRAME_PROJECT,
    }
    att = attribution_views(result)
    if att is not None:
        view["side_first_attribution"] = att
    land = landing_views(result)
    if land is not None:
        view["landings"] = land
    return view
