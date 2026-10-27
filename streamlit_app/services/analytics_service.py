"""
Analytics service: turn one completed pipeline run into what the pages display.

THIS LAYER COMPUTES NOTHING ANALYTICAL.
    Every number here was produced by `src.components.player_performance`,
    `match_analytics`, the rally segmenter and the rest. This module reshapes their output
    for display and attaches evidence cells. It never derives a metric the pipeline did
    not emit, because a metric invented in the presentation layer has no provenance and
    no status.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import evidence_service as EV                # noqa: E402

HUMAN_SPRINT_RECORD_MPS = 12.42

# The metrics a person actually wants first, in reading order.
HEADLINE_METRICS: Tuple[Tuple[str, str, str], ...] = (
    ("movement", "cumulative_court_distance_m", "Distance covered"),
    ("movement", "mean_court_speed_mps", "Average speed"),
    ("movement", "peak_court_speed_mps", "Peak speed"),
    ("observation", "observation_duration_seconds", "Track duration"),
    ("observation", "frames_observed", "Frames observed"),
    ("observation", "visibility_fraction", "Visibility"),
    ("court_coverage", "coverage_fraction", "Court coverage"),
    ("tracking_quality", "fragmentation", "Fragmentation"),
    ("tracking_quality", "predicted_frames", "Predicted frames"),
)

METRIC_GROUPS = ("observation", "movement", "court_coverage", "movement_intensity",
                 "pose_availability", "tracking_quality", "experimental_evidence")


# ============================================================ players
def player_ids(analysis: Dict[str, Any]) -> List[str]:
    return [p.get("analytics_player_id") for p in (analysis.get("players") or [])]


def player_label(pid: str) -> str:
    """A short label. The full id embeds the clip name and is unreadable in a dropdown."""
    return str(pid).rsplit(":", 1)[-1] if pid else "unknown"


def get_player(analysis: Dict[str, Any], pid: str) -> Optional[Dict[str, Any]]:
    for p in analysis.get("players") or []:
        if p.get("analytics_player_id") == pid:
            return p
    return None


def player_cells(analysis: Dict[str, Any], pid: str) -> List[Dict[str, Any]]:
    """Every metric for one player as an evidence cell, statuses intact."""
    p = get_player(analysis, pid)
    if not p:
        return []
    clip = (p.get("identity") or {}).get("source_clip") or analysis.get("session_id")
    cells: List[Dict[str, Any]] = []
    for group in METRIC_GROUPS:
        for name, raw in (p.get(group) or {}).items():
            if not isinstance(raw, dict) or "status" not in raw:
                continue
            cells.append(EV.cell(f"{group}.{name}", raw,
                                 "player_performance_analytics", clip, pid))
    return cells


def player_headline(analysis: Dict[str, Any], pid: str) -> List[Dict[str, Any]]:
    p = get_player(analysis, pid)
    if not p:
        return []
    clip = (p.get("identity") or {}).get("source_clip") or analysis.get("session_id")
    out = []
    for group, metric, label in HEADLINE_METRICS:
        raw = (p.get(group) or {}).get(metric)
        if not isinstance(raw, dict):
            continue
        c = EV.cell(f"{group}.{metric}", raw, "player_performance_analytics", clip, pid)
        out.append({**c, "label": label})
    return out


def player_identity(analysis: Dict[str, Any], pid: str) -> Dict[str, Any]:
    p = get_player(analysis, pid) or {}
    return p.get("identity") or {}


def speed_histogram(analysis: Dict[str, Any], pid: str) -> Dict[str, Any]:
    """
    The speed distribution the analytics layer already quantised.

    The bin width is carried alongside, because a quantised median presented as an exact
    figure is a precision claim the measurement does not support.
    """
    p = get_player(analysis, pid) or {}
    mv = p.get("movement") or {}
    rows = []
    for key, label in (("median_court_speed_mps", "median"),
                       ("p95_court_speed_mps", "p95"),
                       ("mean_court_speed_mps", "mean"),
                       ("peak_court_speed_mps", "peak")):
        raw = mv.get(key)
        if isinstance(raw, dict):
            rows.append({"label": label, "value": raw.get("value"),
                         "unit": raw.get("unit"), "status": raw.get("status"),
                         "quantisation": raw.get("quantisation"),
                         "note": raw.get("note")})
    return {"rows": rows,
            "quantisation_note":
                "median and p95 are quantised to the bin width shown. Reporting them to "
                "more precision than the bin would overstate the measurement."}


# ============================================================ comparison
COMPARABLE_STATUSES = frozenset({"MEASURED", "VALIDATED"})


def compare_players(analysis: Dict[str, Any], a: str, b: str) -> Dict[str, Any]:
    """
    Compare two players metric by metric, refusing where a comparison is not valid.

    NO RANKING IS PRODUCED. Comparing two numbers is arithmetic; concluding that one
    player is better is a judgement that would need validated event data this system does
    not have. The difference is reported; the verdict is not.
    """
    ca = {c["metric_name"]: c for c in player_cells(analysis, a)}
    cb = {c["metric_name"]: c for c in player_cells(analysis, b)}
    rows: List[Dict[str, Any]] = []
    for metric in sorted(set(ca) | set(cb)):
        x, y = ca.get(metric), cb.get(metric)
        if x is None or y is None:
            rows.append({"metric": metric, "a": x, "b": y,
                         "comparison": "NOT_COMPARABLE",
                         "reason": "the metric exists for only one of the two"})
            continue
        if (x["evidence_status"] not in COMPARABLE_STATUSES
                or y["evidence_status"] not in COMPARABLE_STATUSES):
            rows.append({"metric": metric, "a": x, "b": y,
                         "comparison": "DATA_UNAVAILABLE",
                         "reason": f"statuses {x['evidence_status']} and "
                                   f"{y['evidence_status']} are not both measured"})
            continue
        if x["unit"] != y["unit"]:
            rows.append({"metric": metric, "a": x, "b": y,
                         "comparison": "NOT_COMPARABLE",
                         "reason": f"units differ: {x['unit']} vs {y['unit']}"})
            continue
        if not isinstance(x["value"], (int, float)) or \
                not isinstance(y["value"], (int, float)):
            rows.append({"metric": metric, "a": x, "b": y,
                         "comparison": "NOT_COMPARABLE",
                         "reason": "values are not numeric"})
            continue
        rows.append({"metric": metric, "a": x, "b": y, "comparison": "COMPARABLE",
                     "difference": round(float(x["value"]) - float(y["value"]), 6)})
    comparable = [r for r in rows if r["comparison"] == "COMPARABLE"]
    return {
        "player_a": a, "player_b": b, "rows": rows,
        "comparable_count": len(comparable),
        "refused_count": len(rows) - len(comparable),
        "ranking": "NOT_PRODUCED",
        "ranking_reason":
            "a difference between two measured quantities is arithmetic. Concluding that "
            "one player performed better is a judgement, and it would need validated "
            "contact, shot and rally data that this system does not have.",
    }


# ============================================================ events
def contact_events(records: Sequence[dict]) -> List[Dict[str, Any]]:
    """Distinct contact events with their timestamps and statuses. Never deduplicated."""
    seen: Dict[str, Dict[str, Any]] = {}
    for rec in records:
        node = (rec.get("experimental_analytics") or {}).get("contact_event") or {}
        eid = node.get("event_id")
        if not eid or eid in seen:
            continue
        seen[eid] = {
            "event_id": eid,
            "status": node.get("status", "NOT_MEASURED"),
            "start_frame": node.get("start_frame"),
            "end_frame": node.get("end_frame"),
            "timestamp_seconds": node.get("end_timestamp_s")
                                 or rec.get("timestamp_seconds"),
            "duration_frames": node.get("duration_frames"),
            "evidence": node.get("evidence") or {},
        }
    return sorted(seen.values(), key=lambda r: (r["start_frame"] or 0))


def contact_candidates(records: Sequence[dict]) -> List[Dict[str, Any]]:
    out = []
    for rec in records:
        node = (rec.get("experimental_analytics") or {}).get("contact_candidate") or {}
        st = node.get("status")
        if not st or st in ("NONE", "ABSENT"):
            continue
        out.append({"frame_index": rec.get("frame_index"),
                    "timestamp_seconds": rec.get("timestamp_seconds"),
                    "status": st,
                    "racket": node.get("candidate_racket"),
                    "player": node.get("candidate_player")})
    return out


def shot_predictions(records: Sequence[dict]) -> List[Dict[str, Any]]:
    """
    Shot predictions with their labels and statuses.

    A predicted label is carried with its status attached and is never rendered as a
    confirmed shot: no validation contract in this system permits CONFIRMED_SMASH.
    """
    out = []
    for rec in records:
        node = (rec.get("experimental_analytics") or {}).get("shot_classification") or {}
        st = node.get("status")
        if not st or st in ("NONE", "ABSENT", "UNAVAILABLE"):
            continue
        out.append({
            "frame_index": rec.get("frame_index"),
            "timestamp_seconds": rec.get("timestamp_seconds"),
            "status": st,
            "predicted_label": node.get("decision") or node.get("predicted_label"),
            "score": node.get("score") or node.get("confidence"),
            "event_id": node.get("event_id"),
        })
    return out


def shot_distribution(shots: Sequence[dict]) -> List[Dict[str, Any]]:
    counts: Dict[str, int] = {}
    for s in shots:
        counts[str(s.get("predicted_label") or "UNLABELLED")] = counts.get(
            str(s.get("predicted_label") or "UNLABELLED"), 0) + 1
    return [{"label": k, "predicted_count": v, "evidence_status": "NOT_VALIDATED"}
            for k, v in sorted(counts.items(), key=lambda x: -x[1])]


def rallies(records: Sequence[dict]) -> List[Dict[str, Any]]:
    """Rally candidate intervals. `RALLY_CANDIDATE`, never `RALLY`."""
    by_id: Dict[str, Dict[str, Any]] = {}
    for rec in records:
        node = (rec.get("experimental_analytics") or {}).get("rally") or {}
        rid = node.get("rally_id")
        if not rid:
            continue
        r = by_id.setdefault(rid, {
            "rally_id": rid, "status": node.get("status", "NOT_MEASURED"),
            "start_frame": rec.get("frame_index"),
            "start_seconds": rec.get("timestamp_seconds"),
            "end_frame": rec.get("frame_index"),
            "end_seconds": rec.get("timestamp_seconds"),
            "observation_frames": 0})
        r["end_frame"] = rec.get("frame_index")
        r["end_seconds"] = rec.get("timestamp_seconds")
        r["observation_frames"] += 1
        if node.get("status"):
            r["status"] = node["status"]
    for r in by_id.values():
        if r["start_seconds"] is not None and r["end_seconds"] is not None:
            r["duration_seconds"] = round(r["end_seconds"] - r["start_seconds"], 3)
        else:
            r["duration_seconds"] = None
    return sorted(by_id.values(), key=lambda r: r["start_frame"] or 0)


def frame_status_series(records: Sequence[dict], node: str) -> List[Dict[str, Any]]:
    out = []
    for rec in records:
        n = (rec.get("experimental_analytics") or {}).get(node) or {}
        out.append({"frame_index": rec.get("frame_index"),
                    "timestamp_seconds": rec.get("timestamp_seconds"),
                    "status": n.get("status") or n.get("feature_status") or "ABSENT"})
    return out


# ============================================================ match
def match_cells(analysis: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Match-level metrics as evidence cells. Aggregation never upgrades a status."""
    match = analysis.get("match")
    if not isinstance(match, dict):
        return []
    clip = analysis.get("session_id")
    cells: List[Dict[str, Any]] = []
    for group, body in match.items():
        if not isinstance(body, dict):
            continue
        for name, raw in body.items():
            if isinstance(raw, dict) and "status" in raw:
                cells.append(EV.cell(f"{group}.{name}", raw, "match_analytics", clip))
    return cells


def data_quality_flags(analysis: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    What a reader should know before trusting a number on this run.

    Surfaced, never filtered. A speed above the human sprint record is counted and shown
    rather than removed, because a filter chosen to hide a known bad case is fitted to it.
    """
    flags: List[Dict[str, Any]] = []
    for p in analysis.get("players") or []:
        pid = p.get("analytics_player_id")
        mv = p.get("movement") or {}
        over = (mv.get("court_speed_samples_above_human_sprint_record") or {}).get("value")
        peak = (mv.get("peak_court_speed_mps") or {}).get("value")
        kv = p.get("kinematic_validity") or {}
        if kv.get("enabled"):
            bad = (kv.get("steps") or {}).get("INVALID", 0) + \
                (kv.get("steps") or {}).get("UNCERTAIN", 0)
            if bad:
                flags.append({
                    "severity": "MEDIUM", "player": pid, "flag": "INVALID_KINEMATICS_EXCLUDED",
                    "detail": (f"{bad} court step(s) were INVALID or UNCERTAIN "
                               f"({', '.join(f'{k} {v}' for k, v in (kv.get('invalid_reasons') or {}).items())}); "
                               f"raw peak {kv.get('raw_peak_speed_mps')} m/s"),
                    "meaning": "these steps are EXCLUDED from distance, speed, duration and "
                               "the heatmap (never clamped); the published speeds use VALID "
                               "steps only. The raw values are kept in the record's "
                               "kinematic_validity block."})
        if over and not kv.get("enabled"):
            flags.append({
                "severity": "HIGH", "player": pid, "flag": "IMPOSSIBLE_SPEED_SAMPLES",
                "detail": (f"{over} sample(s) exceed the {HUMAN_SPRINT_RECORD_MPS} m/s "
                           f"human sprint record"
                           + (f"; peak {peak} m/s" if peak else "")),
                "meaning": "tracking or homography artefacts, not athletic performance. "
                           "They are counted and shown rather than filtered, because a "
                           "filter chosen to remove a known bad case is fitted to it."})
        frag = ((p.get("tracking_quality") or {}).get("fragmentation") or {}).get("value")
        if frag and frag > 1:
            flags.append({
                "severity": "MEDIUM", "player": pid, "flag": "FRAGMENTED_TRACK",
                "detail": f"the track breaks into {frag} fragments",
                "meaning": "movement summed across a fragmented track can double-count "
                           "or miss motion at the joins"})
        vis = ((p.get("observation") or {}).get("visibility_fraction") or {}).get("value")
        if vis is not None and vis < 0.6:
            flags.append({
                "severity": "MEDIUM", "player": pid, "flag": "LOW_VISIBILITY",
                "detail": f"visible in {vis:.0%} of the tracked span",
                "meaning": "metrics summed over a partly visible track understate motion"})

    stages = analysis.get("stages") or {}
    shut = ((stages.get("shuttle_detection") or {}).get("counts") or {}).get(
        "frames_with_shuttle", 0)
    frames = analysis.get("frames") or 0
    if frames and shut / max(frames, 1) < 0.5:
        flags.append({
            "severity": "MEDIUM", "player": None, "flag": "SPARSE_SHUTTLE",
            "detail": f"the shuttle was found in {shut} of {frames} frames "
                      f"({shut / frames:.0%})",
            "meaning": "shuttle recall plateaus near 0.68 and is worse on broadcast "
                       "framing. Contact detection depends on it, so a low count here "
                       "explains a low contact count downstream."})
    n = len(analysis.get("players") or [])
    if n > 4:
        flags.append({
            "severity": "MEDIUM", "player": None, "flag": "MORE_TRACKS_THAN_PLAYERS",
            "detail": f"{n} analytics records for what is at most 4 people",
            "meaning": "tracker ids are local and split on occlusion or camera cuts. A "
                       "record is a track, not a person."})
    court = ((stages.get("court_detection") or {}).get("counts") or {}).get(
        "frames_with_valid_court", 0)
    if frames and court == 0:
        flags.append({
            "severity": "HIGH", "player": None, "flag": "COURT_INVALID",
            "detail": "no frame produced valid court geometry",
            "meaning": "every court-referenced metric is UNAVAILABLE on this footage; "
                       "distances in metres cannot be computed without a homography."})
    return flags
