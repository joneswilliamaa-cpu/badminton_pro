"""
Match-level evidence: the same discipline one level up.

AGGREGATION NEVER UPGRADES
    A match total assembled from unvalidated events is unvalidated, however large the
    sample. Summing uncertain things does not make them certain, and no sample size
    changes that.

WHAT THE COUNTS ARE COUNTS OF
    "247 contact candidates" is a measured fact about the pipeline's output. It is not
    247 contacts. Every count on this page is labelled by what it counts - emissions - and
    the distinction is carried into the chart titles, because a bar labelled "Contacts"
    is read as contacts however careful the caption is.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import analytics_service as AS                # noqa: E402
from streamlit_app.services import evidence_service as EV                 # noqa: E402
from streamlit_app.services import player_performance_service as PPS      # noqa: E402

SERVICE_VERSION = "match_analytics_service/1"

# Quantities this pipeline does not observe at all. UNAVAILABLE, never zero: it observes
# no score, no serve order and no point outcome, so these do not exist here.
NOT_OBSERVED: Tuple[str, ...] = ("score", "winner", "points", "rallies_won",
                                 "unforced_errors", "tactics")


def overview(analysis: Dict[str, Any], records: Sequence[dict],
             video_meta: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    Match overview cells, each with the status the evidence actually supports.

    Frame and track counts are MEASURED - they are facts about what the pipeline did.
    Event counts are MEASURED as emissions and NOT_VALIDATED as events, and the two are
    kept in separate cells rather than one number with a hedge attached.
    """
    clip = analysis.get("session_id") or "match"
    players = AS.player_ids(analysis)
    rallies = AS.rallies(records)
    events = AS.contact_events(records)
    shots = AS.shot_predictions(records)
    candidates = AS.contact_candidates(records)

    def measured(name, value, unit):
        return EV.cell(name, {"value": value, "unit": unit, "status": "MEASURED"},
                       "match_analytics", clip)

    def unvalidated(name, emitted, unit):
        c = EV.cell(name, {"value": None, "unit": unit, "status": "NOT_VALIDATED"},
                    "match_analytics", clip)
        c["emitted_count"] = emitted
        c["emitted_note"] = ("a count of what the component EMITTED. It is not a count of "
                             "what happened.")
        return c

    def unavailable(name):
        c = EV.cell(name, {"value": None, "unit": None, "status": "UNAVAILABLE"},
                    "match_analytics", clip)
        c["reason"] = ("this pipeline observes no score, serve order or point outcome, so "
                       "the quantity does not exist here. UNAVAILABLE, not zero.")
        return c

    cells: Dict[str, Dict[str, Any]] = {
        "video_duration": measured("video_duration_seconds",
                                   (video_meta or {}).get("duration_seconds"),
                                   "seconds")
        if (video_meta or {}).get("duration_seconds") is not None
        else EV.cell("video_duration_seconds",
                     {"value": None, "unit": "seconds", "status": "UNAVAILABLE"},
                     "match_analytics", clip),
        "frames_processed": measured("frames_processed", analysis.get("frames"),
                                     "frames"),
        "players_detected": measured("players_detected", len(players), "count"),
        "player_tracks": measured("player_tracks", len(players), "count"),
        "rally_candidates": unvalidated("rally_candidates", len(rallies), "count"),
        "contact_candidates": unvalidated("contact_candidates", len(candidates),
                                          "count"),
        "contact_events": unvalidated("contact_events", len(events), "count"),
        "shot_candidates": unvalidated("shot_candidates", len(shots), "count"),
    }
    for name in NOT_OBSERVED:
        cells[name] = unavailable(name)

    return {
        "service_version": SERVICE_VERSION,
        "cells": cells,
        "counts": {"rallies": len(rallies), "contact_events": len(events),
                   "contact_candidates": len(candidates), "shots": len(shots),
                   "players": len(players)},
        "match_analytics_status": ("NOT_VALIDATED" if analysis.get("match")
                                   else "UNAVAILABLE"),
        "aggregation_rule":
            "aggregation cannot upgrade the evidence it aggregates. A match total built "
            "from unvalidated events is unvalidated.",
        "bundle_digest": EV.digest([c["evidence_id"] for c in cells.values()]),
    }


def rally_durations(records: Sequence[dict]) -> Dict[str, Any]:
    """Rally candidate durations for the distribution chart. Candidates, not rallies."""
    rl = AS.rallies(records)
    points = [{"rally_id": r["rally_id"][:12],
               "duration": r["duration_seconds"], "status": r.get("status")}
              for r in rl if isinstance(r.get("duration_seconds"), (int, float))]
    return {"title": "Rally candidate durations — NOT_VALIDATED",
            "points": points, "renderable": bool(points),
            "status": "MEASURED" if points else "DATA_UNAVAILABLE",
            "note": ("durations are measured from the candidate intervals. Whether those "
                     "intervals are rallies is not validated.")}


def event_timeline(records: Sequence[dict]) -> Dict[str, Any]:
    """
    Every event in chronological order, each keeping its id, status and provenance.

    Nothing here is labelled confirmed. The vocabulary the pipeline emitted is carried
    through unchanged, so a CONTACT_EVENT_AMBIGUOUS stays ambiguous on the timeline.
    """
    out: List[Dict[str, Any]] = []
    for c in AS.contact_candidates(records):
        out.append({"kind": "CONTACT_CANDIDATE", "event_id": None,
                    "timestamp": c.get("timestamp_seconds"),
                    "frame_index": c.get("frame_index"),
                    "evidence_status": c.get("status"),
                    "provenance": {"component": "contact_detection",
                                   "validated": False}})
    for e in AS.contact_events(records):
        out.append({"kind": "CONTACT_EVENT", "event_id": e.get("event_id"),
                    "timestamp": e.get("timestamp_seconds"),
                    "frame_index": e.get("start_frame"),
                    "evidence_status": e.get("status"),
                    "provenance": {"component": "contact_event_segmentation",
                                   "validated": False}})
    for s in AS.shot_predictions(records):
        out.append({"kind": "SHOT_CANDIDATE", "event_id": s.get("event_id"),
                    "timestamp": s.get("timestamp_seconds"),
                    "frame_index": s.get("frame_index"),
                    "predicted_label": s.get("predicted_label"),
                    "evidence_status": s.get("status"),
                    "provenance": {"component": "shot_classification",
                                   "validated": False}})
    for r in AS.rallies(records):
        out.append({"kind": "RALLY_START", "event_id": r.get("rally_id"),
                    "timestamp": r.get("start_seconds"),
                    "frame_index": r.get("start_frame"),
                    "evidence_status": r.get("status"),
                    "provenance": {"component": "rally_segmentation",
                                   "validated": False}})
        out.append({"kind": "RALLY_END", "event_id": r.get("rally_id"),
                    "timestamp": r.get("end_seconds"),
                    "frame_index": r.get("end_frame"),
                    "evidence_status": r.get("status"),
                    "provenance": {"component": "rally_segmentation",
                                   "validated": False}})
    out = [e for e in out if e.get("timestamp") is not None]
    out.sort(key=lambda e: (float(e["timestamp"]), e["kind"]))
    return {
        "events": out, "count": len(out),
        "kinds": sorted({e["kind"] for e in out}),
        "status": "MEASURED" if out else "DATA_UNAVAILABLE",
        "confirmed_rule":
            "no event here is labelled confirmed. The status the pipeline emitted is "
            "carried through unchanged, so an ambiguous contact stays ambiguous.",
    }


def match_bundle(analysis: Dict[str, Any], records: Sequence[dict],
                 identity_records: Optional[Sequence[dict]] = None,
                 video_meta: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    The whole match bundle: overview, per-player bundles, timeline, distributions.

    This is what the LLM receives and what the charts read. One structure, one set of
    numbers.
    """
    players = PPS.all_bundles(analysis, identity_records)
    ov = overview(analysis, records, video_meta)
    return {
        "service_version": SERVICE_VERSION,
        "session_id": analysis.get("session_id"),
        "declared_sport": analysis.get("declared_sport"),
        "sport_provenance": "DECLARED_BY_OPERATOR_NOT_INFERRED",
        "overview": ov,
        "players": players,
        "player_charts": PPS.all_chart_series(players),
        "rally_durations": rally_durations(records),
        "shot_distribution": AS.shot_distribution(AS.shot_predictions(records)),
        "timeline": event_timeline(records),
        "quality_flags": AS.data_quality_flags(analysis),
        "validated_metrics": 0,
        "accuracy": "NOT_MEASURED",
        "single_source_rule":
            "the charts and the language model both read this bundle. Nothing recomputes "
            "a metric independently.",
    }


def evidence_summary(bundle: Dict[str, Any]) -> Dict[str, Any]:
    """Count every cell in the bundle by status. Never merged into one total."""
    counts: Dict[str, int] = {}
    cells: List[Dict[str, Any]] = list((bundle.get("overview") or {})
                                       .get("cells", {}).values())
    for p in bundle.get("players") or []:
        cells.extend((p.get("cells") or {}).values())
    for c in cells:
        st = c.get("evidence_status", "NOT_MEASURED")
        counts[st] = counts.get(st, 0) + 1
    return {"counts": counts, "total": len(cells),
            "validated": counts.get("VALIDATED", 0),
            "all_cells": cells,
            "note": ("a MEASURED frame count and a NOT_VALIDATED rally count are not "
                     "interchangeable, so they are counted separately and never summed.")}
