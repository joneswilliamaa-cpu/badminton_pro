"""
The structured context the coach model receives — and everything it does not.

THE MODEL SEES MEASUREMENTS, NOT MACHINERY
    No evidence ids, no file paths, no raw JSON from the pipeline, no cross-video data,
    no detections. A model handed an evidence id will quote it to a user; a model handed
    a pipeline path will read it as something to mention. Both have happened in this
    project, so the context is built by allow-list rather than by filtering.

THE DIFFERENCE IS COMPUTED BEFORE THE MODEL SEES IT
    Comparison values and their difference come from the deterministic engine and enter
    the context as finished strings. A model asked to subtract produces a plausible
    number cited exactly as confidently as a correct one.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services.ai_coach import coaching_modes as MODES        # noqa: E402
from streamlit_app.services.ai_coach import limitations as LIM             # noqa: E402

CONTEXT_VERSION = "coach_context/1"

# The only metrics a coach context may carry. An allow-list, so a new pipeline metric
# does not silently become something the model can talk about.
PERMITTED_METRICS = ("tracking_duration", "movement_distance", "average_speed",
                     "maximum_speed", "court_coverage", "visibility",
                     "frames_observed")

# Keys that must never appear anywhere in a serialised context.
FORBIDDEN_KEYS = ("evidence_id", "evidence_ids", "provenance", "source_clip",
                  "player_id", "scoped_track_id", "crop_digest", "appearance_vector",
                  "jsonl", "path", "video_path")


def _metric_entries(bundle: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Permitted metrics for one player: name, display value and status, nothing else.

    Formatted through `report_service.measurement`, the public metric map, rather than
    `display_service`. The two round seconds differently - 7.90 s against 7.9 s - and a
    coach answer disagreeing with the metric card beside it about the same measurement is
    the kind of inconsistency a reader notices and cannot explain.
    """
    from streamlit_app.services.report_service import formatters as F
    cells = bundle.get("cells") or {}
    out = []
    for key in PERMITTED_METRICS:
        cell = cells.get(key)
        if cell is None:
            continue
        measurement = F.measurement(cell, key)
        out.append({
            "name": measurement["display_name"],
            "display_value": (measurement["display_value"]
                              if measurement["available"] else "Not available"),
            "status": measurement["status"],
            "available": measurement["available"],
        })
    return out


def _identity_status(bundle: Dict[str, Any]) -> str:
    """KNOWN identity vs a raw tracker id - the model must be able to tell them apart."""
    ident = (bundle or {}).get("identity") or {}
    scope = ident.get("identity_scope")
    if scope == "PERSISTENT_PLAYER":
        base = ("CONFIRMED_PERSISTENT_PLAYER: one physical participant within this video, "
                "assembled from tracklets the identity layer could attribute; tracklets it "
                "could not attribute are excluded, not credited to anybody")
        cert = ident.get("identity_certainty") or {}
        share = cert.get("uncertain_share")
        if cert.get("status") == "PARTLY_UNCERTAIN" and share is not None:
            cuts = cert.get("camera_cuts_in_span") or 0
            base = ("PERSISTENT_PLAYER_IDENTITY_PARTLY_UNCERTAIN: one physical participant "
                    f"within this video, but for {round(100 * share)}% of its tracked time the "
                    "identity is uncertain or still being confirmed (after a camera cut or an "
                    "unverifiable crossing" + (f"; {cuts} camera cut(s) fall inside its span"
                                                if cuts else "") +
                    "), so player-level statistics for those intervals are not reliable")
        if cert and not cert.get("identity_validated", False):
            base += ("; the identity itself is NOT validated against human-verified ground "
                     "truth")
        return base
    return ("RAW_TRACK_ONLY: a temporary tracker trajectory, NOT a confirmed person - it may "
            "be part of a player, or follow two people")


def _measurement_validity(bundle: Dict[str, Any]) -> str:
    """VALIDATED-STEP measurement vs raw measurement vs missing evidence."""
    kv = (bundle or {}).get("kinematic_validity")
    if isinstance(kv, dict) and kv.get("enabled"):
        steps = kv.get("steps") or {}
        bad = int(steps.get("INVALID", 0)) + int(steps.get("UNCERTAIN", 0))
        return (f"speed and distance use VALID court steps only; {bad} physically impossible "
                f"or unverifiable step(s) were excluded and must not be described as "
                f"movement")
    return ("speed and distance are RAW: they can contain tracking and court-fit artefacts "
            "and must be described as unverified")


def build(question: str, mode: str,
          players: Optional[Sequence[Dict[str, Any]]] = None,
          bundles: Optional[Sequence[Dict[str, Any]]] = None,
          comparison: Optional[Dict[str, Any]] = None,
          comparability: Optional[Dict[str, Any]] = None,
          quality: Optional[Dict[str, Any]] = None,
          positions: Optional[Dict[str, Any]] = None,
          analysis: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    The complete coaching context. Everything the model may use, and nothing else.

    `players` carries labels and track ids only. A label is a visual descriptor scoped to
    this video; there is no field here for a name, and none can be added by a caller.
    """
    from streamlit_app.services import measurement_quality as MQ

    entries = []
    for player, bundle in zip(players or [], bundles or []):
        entries.append({
            "label": player.get("label") or player.get("track_label"),
            "track_id": player.get("track_id"),
            "identity_status": _identity_status(bundle),
            "measurement_validity": _measurement_validity(bundle),
            "metrics": _metric_entries(bundle),
        })

    context: Dict[str, Any] = {
        "context_version": CONTEXT_VERSION,
        "question": str(question or ""),
        "mode": mode,
        "mode_purpose": MODES.MODE_PURPOSE.get(mode, ""),
        "players": entries,
        "metrics": entries[0]["metrics"] if len(entries) == 1 else [],
        "measurement_quality": {
            "status": (quality or MQ.policy_state()).get("mode", "DIAGNOSTIC_ONLY"),
            "policy_status": (quality or MQ.policy_state()).get("policy_status"),
        },
        "validation_status": "NOT_VALIDATED",
        "limitations": LIM.collect(bundles, comparability, quality, analysis),
    }

    if comparison is not None:
        context["comparison"] = comparison
    if comparability is not None:
        context["comparability_status"] = comparability.get("status")
        context["comparability_reason"] = comparability.get("reason")
    if positions:
        context["court_positions"] = positions
    return context


def comparison_block(report: Dict[str, Any], card_key: str,
                     comparability: Optional[Dict[str, Any]] = None,
                     label_a: Optional[str] = None,
                     label_b: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """
    One metric's comparison, already computed, as finished display strings.

    The difference is taken from the deterministic engine's own field. Nothing here
    subtracts, and nothing downstream is asked to.
    """
    row = next((r for r in report.get("rows", []) if r.get("card_key") == card_key),
               None)
    if row is None:
        return None
    # Appearance labels replace the track names when the caller supplies them. Only the
    # names change: the values, the difference and the case all come from the report.
    name_a = label_a or report.get("player_a")
    name_b = label_b or report.get("player_b")
    sentence = row.get("sentence") or ""
    if label_a:
        sentence = sentence.replace(report.get("player_a", ""), label_a)
    if label_b:
        sentence = sentence.replace(report.get("player_b", ""), label_b)

    return {
        "metric": row["metric"],
        "player_a": name_a,
        "player_b": name_b,
        "player_a_value": row["a"]["display_value"],
        "player_b_value": row["b"]["display_value"],
        "difference": row.get("difference_display"),
        "case": row.get("case"),
        "comparable": row.get("comparable"),
        "comparability_status": (comparability or {}).get("status"),
        "deterministic_sentence": sentence,
    }


def numeric_values(context: Dict[str, Any]) -> Dict[str, List[str]]:
    """
    Every number the model is allowed to use, indexed by the metric it belongs to.

    Built from the same context the model receives, so the validator checks against
    exactly what was offered rather than against a separate view that could drift.
    """
    index: Dict[str, List[str]] = {}
    for player in context.get("players") or []:
        for metric in player.get("metrics") or []:
            if metric.get("available"):
                index.setdefault(metric["name"], []).append(metric["display_value"])
    comparison = context.get("comparison") or {}
    if comparison:
        metric = comparison.get("metric")
        for field in ("player_a_value", "player_b_value", "difference"):
            value = comparison.get(field)
            if value and value != "Not available":
                index.setdefault(metric, []).append(value)
    return index


def permitted_labels(context: Dict[str, Any]) -> List[str]:
    """Labels and track ids the model may name. Anything else is an invention."""
    out: List[str] = []
    for player in context.get("players") or []:
        for field in ("label", "track_id"):
            if player.get(field):
                out.append(str(player[field]))
    comparison = context.get("comparison") or {}
    for field in ("player_a", "player_b"):
        if comparison.get(field):
            out.append(str(comparison[field]))
    return sorted(set(out))


def audit(context: Dict[str, Any]) -> Dict[str, Any]:
    """Confirm the context leaks nothing it should not, before it is serialised."""
    import json
    blob = json.dumps(context, default=str)
    leaked = [k for k in FORBIDDEN_KEYS if f'"{k}"' in blob]
    ids = "ev_" in blob or "pia_" in blob
    return {"clean": not leaked and not ids,
            "leaked_keys": leaked,
            "contains_evidence_ids": ids,
            "rule": ("the context is built by allow-list. A model handed an evidence id "
                     "will quote it to a user.")}
