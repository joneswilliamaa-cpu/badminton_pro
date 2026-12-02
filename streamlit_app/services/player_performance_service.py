"""
Player performance: ONE evidence bundle, consumed by the charts and by the LLM alike.

WHY A SINGLE BUNDLE
    If the chart layer computed its own numbers and the LLM received a different set, the
    two would drift and the drift would be invisible: a bar showing 16.98 m beside a
    sentence saying 25.4 m, both rendered confidently. So there is exactly one function
    that turns an analysis into evidence cells, and everything downstream reads its output.
    A chart that recomputes a metric is a bug, and a test checks for it.

WHAT THE CHARTS MAY PLOT
    Only value-bearing cells. A bar of height zero for an UNAVAILABLE metric is the single
    most misleading thing a dashboard can draw, because a bar reads as a quantity and zero
    reads as "none", when the truth is "not observed".
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import evidence_service as EV                # noqa: E402

SERVICE_VERSION = "player_performance_service/1"

# The cards section 1 requires, in reading order: (key, group, metric, label, unit hint).
# Each maps to a metric the analytics layer already emitted. Nothing here is derived.
CARD_METRICS: Tuple[Tuple[str, str, str, str], ...] = (
    ("tracking_duration", "tracking_quality", "track_duration_seconds",
     "Tracking Duration"),
    ("frames_observed", "observation", "frames_observed", "Frames Observed"),
    ("visibility", "observation", "visibility_fraction", "Visibility"),
    ("movement_distance", "movement", "cumulative_court_distance_m",
     "Movement Distance"),
    ("average_speed", "movement", "mean_court_speed_mps", "Average Court Speed"),
    ("maximum_speed", "movement", "peak_court_speed_mps", "Maximum Measured Speed"),
    ("court_coverage", "court_coverage", "coverage_fraction", "Court Coverage"),
    ("track_fragments", "tracking_quality", "fragmentation", "Track Fragments"),
    ("predicted_share", "tracking_quality", "predicted_frame_fraction",
     "Predicted Frame Share"),
    ("detection_availability", "tracking_quality", "observed_frame_fraction",
     "Detection Availability"),
    ("pose_availability", "pose_availability", "pose_available_fraction",
     "Pose Availability"),
    ("racket_availability", "experimental_evidence", "racket_association_frames",
     "Racket Availability"),
    ("shuttle_association", "experimental_evidence", "attributed_contact_candidates",
     "Shuttle Association Availability"),
)

# Metrics a bar chart may compare across players. Each must be a scalar with a unit, and
# every one of them is MEASURED or it is not plotted at all.
CHART_METRICS: Tuple[Tuple[str, str, str], ...] = (
    ("movement_distance", "Movement Distance by Player", "meters"),
    ("average_speed", "Average Court Speed by Player", "meters_per_second"),
    ("maximum_speed", "Maximum Measured Speed by Player", "meters_per_second"),
    ("court_coverage", "Court Coverage by Player", "fraction"),
    ("visibility", "Visibility by Player", "fraction"),
    ("tracking_duration", "Tracking Duration by Player", "seconds"),
)

HUMAN_SPRINT_RECORD_MPS = 12.42


# ============================================================ names
def display_name(analysis: Dict[str, Any], player_id: str,
                 identity_records: Optional[Sequence[dict]] = None) -> Dict[str, Any]:
    """
    A player's label, resolved from identity, then jersey, then track id.

    NEVER invented. A track with no readable number is "Track 2", not "Player 2": the
    second is a claim about a person and the first is a fact about a tracker.
    """
    from streamlit_app.services import player_identity_service as PIDS
    key = PIDS.player_key_of(player_id)
    if key is not None:
        # A PERSISTENT player: a set of tracklet segments resolved by the identity layer.
        # "Player N" here is that participant's position in first-appearance order - an
        # ordering, not a name - and the tracks behind it are carried for the debug view.
        res = PIDS.resolution(analysis)
        rec = (res.players.get(key) if res is not None else None) or {}
        return {"display": (res.label(key) if res is not None else key),
                "source": "PERSISTENT_PLAYER", "track_id": key, "player_id": key,
                "track_ids": rec.get("track_ids") or [], "jersey_number": None,
                "evidence_id": None, "identity_status": rec.get("identity_state"),
                "identity_confidence": rec.get("identity_confidence")}
    track = str(player_id).rsplit(":", 1)[-1]
    for rec in identity_records or []:
        if str(rec.get("scoped_track_id", "")).rsplit(":", 1)[-1] != track:
            continue
        jersey = (rec.get("attributes") or {}).get("jersey_number") or {}
        if jersey.get("status") == "MEASURED" and jersey.get("value") is not None:
            return {"display": f"Player #{jersey['value']}", "source": "JERSEY_NUMBER",
                    "track_id": track, "jersey_number": jersey["value"],
                    "evidence_id": jersey.get("evidence_id"),
                    "identity_status": rec.get("identity_status")}
        return {"display": f"Track {track}", "source": "TRACK_ID", "track_id": track,
                "jersey_number": None, "evidence_id": None,
                "identity_status": rec.get("identity_status"),
                "why_not_a_player_number": (
                    "no jersey number was read for this track. 'Player 2' would be a "
                    "claim about a person; 'Track 2' is a fact about a tracker.")}
    return {"display": f"Track {track}", "source": "TRACK_ID", "track_id": track,
            "jersey_number": None, "evidence_id": None, "identity_status": None}


# ============================================================ the bundle
def player_bundle(analysis: Dict[str, Any], player_id: str,
                  identity_records: Optional[Sequence[dict]] = None) -> Dict[str, Any]:
    """
    Every card metric for one player as an evidence cell. The single source.

    Statuses come from the analytics layer untouched: a cell that arrived UNAVAILABLE
    leaves UNAVAILABLE, carrying null.
    """
    player = None
    for p in analysis.get("players") or []:
        if p.get("analytics_player_id") == player_id:
            player = p
            break
    if player is None:
        return {"player_id": player_id, "found": False, "cells": {},
                "reason": "no analytics record for this player"}

    clip = (player.get("identity") or {}).get("source_clip") or \
        analysis.get("session_id")
    cells: Dict[str, Dict[str, Any]] = {}
    for key, group, metric, label in CARD_METRICS:
        raw = (player.get(group) or {}).get(metric)
        cell = EV.cell(f"{group}.{metric}", raw if isinstance(raw, dict) else None,
                       "player_performance_analytics", clip, player_id)
        cell["card_key"] = key
        cell["label"] = label
        cells[key] = cell

    name = display_name(analysis, player_id, identity_records)
    over = ((player.get("movement") or {})
            .get("court_speed_samples_above_human_sprint_record") or {}).get("value")
    return {
        "service_version": SERVICE_VERSION,
        "player_id": player_id,
        "found": True,
        "name": name,
        "cells": cells,
        "identity": player.get("identity") or {},
        "impossible_speed_samples": over,
        # present only for records built behind the kinematic validity layer; its speeds
        # and distance are then VALID steps only (raw values stay in this block)
        "kinematic_validity": player.get("kinematic_validity"),
        "bundle_digest": EV.digest([c["evidence_id"] for c in cells.values()]),
        "source": "player_performance_analytics",
        "single_source_rule":
            "charts and the language model read THESE cells. A chart that recomputes a "
            "metric can disagree with the sentence beside it, and the disagreement would "
            "be invisible.",
    }


def all_bundles(analysis: Dict[str, Any],
                identity_records: Optional[Sequence[dict]] = None
                ) -> List[Dict[str, Any]]:
    # The canonical players (doubles_slot_service.view: four doubles / two singles slots; an
    # analysis with no match mode is unchanged). Idempotent, so a caller holding the raw stored
    # analysis and the dashboard holding the viewed one get the same bundles.
    from streamlit_app.services import doubles_slot_service as DSS
    analysis = DSS.view(analysis)
    return [player_bundle(analysis, p.get("analytics_player_id"), identity_records)
            for p in (analysis.get("players") or [])
            if p.get("analytics_player_id")]


# ============================================================ charts
def chart_series(bundles: Sequence[Dict[str, Any]], card_key: str) -> Dict[str, Any]:
    """
    One bar chart's data, drawn ONLY from value-bearing cells.

    Players whose metric is not measured are EXCLUDED and listed separately. Plotting them
    at zero would draw a bar that reads as "none" when the truth is "not observed", which
    is the single most misleading thing this dashboard could do.
    """
    label = next((lab for k, _g, _m, lab in CARD_METRICS if k == card_key), card_key)
    points, excluded = [], []
    unit = None
    for b in bundles:
        if not b.get("found"):
            continue
        cell = (b.get("cells") or {}).get(card_key)
        name = (b.get("name") or {}).get("display", b.get("player_id"))
        if not cell:
            excluded.append({"player": name, "status": "NOT_MEASURED"})
            continue
        if cell["evidence_status"] not in EV.VALUE_BEARING or cell["value"] is None:
            excluded.append({"player": name, "status": cell["evidence_status"],
                             "evidence_id": cell["evidence_id"]})
            continue
        if not isinstance(cell["value"], (int, float)):
            excluded.append({"player": name, "status": "NOT_COMPARABLE",
                             "reason": "value is not numeric"})
            continue
        unit = unit or cell.get("unit")
        points.append({"player": name, "value": float(cell["value"]),
                       "unit": cell.get("unit"), "status": cell["evidence_status"],
                       "evidence_id": cell["evidence_id"]})
    return {
        "card_key": card_key, "title": label, "unit": unit,
        "points": points, "excluded": excluded,
        "renderable": bool(points),
        "status": "MEASURED" if points else "DATA_UNAVAILABLE",
        "exclusion_rule":
            "a player whose metric is not MEASURED is omitted, never plotted at zero. A "
            "zero bar reads as 'none' when the truth is 'not observed'.",
        "evidence_ids": [p["evidence_id"] for p in points],
    }


def all_chart_series(bundles: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [chart_series(bundles, key) for key, _t, _u in CHART_METRICS]


# ============================================================ movement timeline
# a displacement across a longer gap is not a measured path (the analytics layer's
# max_displacement_gap_frames default)
_MAX_GAP_FRAMES = 15


def movement_timeline(records: Sequence[dict], player_id: str,
                      start_s: Optional[float] = None,
                      end_s: Optional[float] = None) -> Dict[str, Any]:
    """
    Court position over time for one player, from the frame records.

    NOT smoothed and NOT interpolated. A gap in the series is a frame where the player was
    not tracked or the court was invalid, and filling it would invent a position; smoothing
    it would erase the lunge that made it interesting.
    """
    from streamlit_app.services import player_identity_service as PIDS
    pkey = PIDS.player_key_of(player_id)
    track = str(player_id).rsplit(":", 1)[-1]
    try:
        want = None if pkey is not None else int(track.replace("track_", ""))
    except ValueError:
        want = None

    samples, gaps = [], 0
    for rec in records:
        ts = rec.get("timestamp_seconds")
        if ts is None:
            continue
        if start_s is not None and ts < start_s:
            continue
        if end_s is not None and ts > end_s:
            continue
        hit = None
        for p in rec.get("players") or []:
            # persistent players match on the resolved `player_id` the frame loader attached;
            # raw-track analyses keep matching on the tracker id
            if pkey is not None and p.get("player_id") == pkey:
                hit = p
                break
            if want is not None and p.get("local_track_id") == want:
                hit = p
                break
        if hit is None:
            gaps += 1
            continue
        cp = hit.get("court_position")
        if not cp or cp.get("x") is None or cp.get("y") is None:
            gaps += 1
            continue
        court = rec.get("court") or {}
        bb = hit.get("bbox")
        samples.append({"timestamp": round(float(ts), 3),
                        "frame_index": rec.get("frame_index"),
                        "x": cp.get("x"), "y": cp.get("y"),
                        "status": "MEASURED",
                        "_kv": {"frame": rec.get("frame_index"), "t": float(ts),
                                "court": (float(cp["x"]), float(cp["y"])),
                                "foot_img": hit.get("foot_image_xy"),
                                "box_h": (float(bb[3]) - float(bb[1])
                                          if isinstance(bb, (list, tuple)) and len(bb) == 4
                                          else None),
                                "H": (court.get("homography_image_to_court")
                                      if court.get("valid") else None),
                                "shot": (rec.get("shot") or {}).get("shot_id"),
                                "track_id": hit.get("local_track_id")}})

    # KINEMATIC VALIDITY (src/components/kinematic_validity.py): every step is VALID,
    # INVALID or UNCERTAIN. Raw values stay visible (`raw_speed_mps`, the sample's x/y) but an
    # invalid step has `speed_mps = None` and an invalid position `status = "INVALID"`, so no
    # chart, heatmap, report or coach answer that reads MEASURED values can pick them up.
    from src.components import kinematic_validity as KV
    verdicts = KV.validate_series([s_["_kv"] for s_ in samples],
                                  max_gap_frames=_MAX_GAP_FRAMES)
    speeds = []
    for s_, r in zip(samples, verdicts):
        s_.pop("_kv", None)
        position_ok = r["validity_state"] in (None, KV.VALID) or             r["invalid_reason"] == KV.K_IDENTITY_TRANSITION
        if not position_ok:
            s_["status"] = "INVALID"
            s_["invalid_reason"] = r["invalid_reason"]
        if r["raw_distance_m"] is None:
            continue
        speeds.append({"timestamp": s_["timestamp"],
                       "speed_mps": r["speed_mps"],
                       "raw_speed_mps": r["raw_speed_mps"],
                       "speed_state": r["validity_state"],
                       "invalid_reason": r["invalid_reason"],
                       "status": "MEASURED" if r["validity_state"] == KV.VALID
                       else r["validity_state"]})
    return {
        "player_id": player_id, "samples": samples, "speeds": speeds,
        "sample_count": len(samples), "gap_frames": gaps,
        "status": "MEASURED" if samples else "DATA_UNAVAILABLE",
        "no_interpolation": ("gaps are left as gaps. A frame where the player was not "
                             "tracked, or the court was invalid, has no position, and "
                             "inventing one would put a player where nothing saw them."),
        "no_smoothing": ("the series is raw. Smoothing would erase the lunge that made "
                         "the spike interesting."),
        "impossible_speed_note": (f"steps faster than {HUMAN_SPRINT_RECORD_MPS} m/s (the "
                                  f"human sprint record), steps where the court fit jumped "
                                  f"under a still player, tracker jumps and off-court "
                                  f"positions are INVALID: their speed is withheld "
                                  f"(speed_mps = null) and the raw value is kept as "
                                  f"raw_speed_mps. Nothing is clamped."),
        "kinematic_validity": {
            "steps": {k: sum(1 for x in speeds if x["speed_state"] == k)
                      for k in ("VALID", "INVALID", "UNCERTAIN")},
            "invalid_positions": sum(1 for x in samples if x["status"] == "INVALID")},
    }


# ============================================================ comparison
COMPARABLE = frozenset({"MEASURED", "VALIDATED"})


def compare(bundle_a: Dict[str, Any], bundle_b: Dict[str, Any]) -> Dict[str, Any]:
    """
    Two players, metric by metric, with a WORDING that states the measurement.

    "Player A recorded greater measured movement distance" is a fact about a number.
    "Player A is better" is a judgement, and no validated criterion in this system
    supports one, so no verdict field exists to hold it.
    """
    rows = []
    for key, _group, _metric, label in CARD_METRICS:
        ca = (bundle_a.get("cells") or {}).get(key)
        cb = (bundle_b.get("cells") or {}).get(key)
        na = (bundle_a.get("name") or {}).get("display", "A")
        nb = (bundle_b.get("name") or {}).get("display", "B")
        if not ca or not cb:
            rows.append({"metric": label, "comparison": "NOT_COMPARABLE",
                         "reason": "the metric exists for only one player"})
            continue
        if ca["evidence_status"] not in COMPARABLE or cb["evidence_status"] not in COMPARABLE:
            rows.append({"metric": label, "a": ca, "b": cb,
                         "comparison": "DATA_UNAVAILABLE",
                         "reason": f"statuses {ca['evidence_status']} and "
                                   f"{cb['evidence_status']} are not both measured"})
            continue
        if ca["unit"] != cb["unit"]:
            rows.append({"metric": label, "a": ca, "b": cb,
                         "comparison": "NOT_COMPARABLE",
                         "reason": f"units differ: {ca['unit']} vs {cb['unit']}"})
            continue
        if not isinstance(ca["value"], (int, float)) or \
                not isinstance(cb["value"], (int, float)):
            rows.append({"metric": label, "a": ca, "b": cb,
                         "comparison": "NOT_COMPARABLE",
                         "reason": "values are not numeric"})
            continue
        diff = round(float(ca["value"]) - float(cb["value"]), 6)
        greater = na if diff > 0 else (nb if diff < 0 else None)
        rows.append({
            "metric": label, "a": ca, "b": cb, "comparison": "COMPARABLE",
            "difference": diff,
            "statement": (f"{greater} recorded greater measured "
                          f"{label.lower()}." if greater else
                          f"{na} and {nb} recorded the same measured {label.lower()}."),
        })
    comparable = [r for r in rows if r["comparison"] == "COMPARABLE"]
    return {
        "player_a": (bundle_a.get("name") or {}).get("display"),
        "player_b": (bundle_b.get("name") or {}).get("display"),
        "rows": rows,
        "comparable_count": len(comparable),
        "refused_count": len(rows) - len(comparable),
        "verdict": "NOT_PRODUCED",
        "verdict_reason":
            "a difference between two measured quantities is arithmetic. Concluding that "
            "one player is better is a judgement, and no validated performance criterion "
            "in this system supports one.",
        "wording_rule":
            "statements say what was MEASURED and greater. They never say who is better.",
    }
