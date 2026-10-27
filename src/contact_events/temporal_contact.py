"""
Temporal contact model - a VERSIONED EXPERIMENTAL CONTRACT, its feature pipeline, and nothing
trained.

WHY THERE ARE NO WEIGHTS
    The training-data gate (training_data.training_gate; outputs/contact_stroke/training/
    gate.json) is BLOCKED for every source: single-annotator labels, research-only rights, and
    consumed final-test intervals inside two sources. So this module defines the contract,
    builds and validates feature windows (dry run), and maps the served detector's candidates to
    explicit outcomes. `train` refuses. No code path here writes a model file.

THE CONTRACT (`contact_temporal_contract/1`)
    A 31-frame window centred on a candidate (the served model's offline window), clipped to the
    candidate's contiguous run - frames outside the run are rows with every mask False. Per frame:
    the trajectory (observed / interpolated / missing, speed, turning angle, fragment break),
    the plausible players (count, nearest and runner-up wrist reach, best continuity), court
    availability for the shot, timing (dt, gap flag), distance to the run's cut or gap, and the
    tracker state. Missing evidence is None WITH a mask, never a number: an interpolated shuttle
    point has `mask.shuttle_observed` False, so it can never be read as a detection.
    The served model's 96 features (contact_temporal_features/1) and the v2 additions
    (feature_contract_v2, 109) are UNCHANGED and referenced, not copied.

OUTCOMES, per candidate, beside the served events (which are not altered)
    CONTACT_CANDIDATE            the served model emitted it and the window evidence suffices
    CONTACT_UNCERTAIN            the served model emitted it, but an abstention reason applies
                                 (no court fit, cut in window, truncated window, sparse
                                 shuttle, no pose) - the candidates layer's UNRESOLVED
    NO_CONTACT_BELOW_THRESHOLD   a sub-threshold peak kept for audit (the layer's REJECTED)
    Candidates are generated from the detector's scores independently of the event threshold,
    so timing (this layer) and attribution (doubles_attribution) stay separately measurable.
"""
from __future__ import annotations

import json
import math
import os
from typing import Any, Dict, List, Optional, Sequence

from src.contact_events import player_evidence as PE
from src.contact_events import shuttle_trajectory as ST

CONTRACT_VERSION = "contact_temporal_contract/1"
BASE_CONTRACTS = ("contact_temporal_features/1", "contact_features/2")
HALF = 15
MODEL_STATE = "MODEL_ABSENT_TRAINING_GATE_BLOCKED"

OUT_CANDIDATE = "CONTACT_CANDIDATE"
OUT_UNCERTAIN = "CONTACT_UNCERTAIN"
OUT_BELOW = "NO_CONTACT_BELOW_THRESHOLD"
OUTCOMES = (OUT_CANDIDATE, OUT_UNCERTAIN, OUT_BELOW)

FEATURES = [
    "traj.observed", "traj.interpolated", "traj.speed_px_per_frame",
    "traj.direction_change_deg", "traj.fragment_break",
    "players.n_plausible", "players.nearest_reach_ratio", "players.second_reach_ratio",
    "players.best_continuity",
    "court.available", "timing.dt_s", "timing.gap_before",
    "cut.frames_from_run_start", "cut.frames_to_run_end",
    "tracker.cold", "tracker.partial", "tracker.reinitialised", "tracker.warm",
]
MASKS = ["mask.in_run", "mask.shuttle_observed", "mask.kinematics", "mask.reach",
         "mask.court", "mask.timing"]

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
GATE_FILE = os.path.join(ROOT, "outputs", "contact_stroke", "training", "gate.json")


class GateBlocked(RuntimeError):
    pass


def contract() -> Dict[str, Any]:
    return {"contract_version": CONTRACT_VERSION, "experimental": True,
            "base_contracts_unchanged": list(BASE_CONTRACTS), "window_frames": 2 * HALF + 1,
            "features": list(FEATURES), "masks": list(MASKS), "outcomes": list(OUTCOMES),
            "missing_value": None, "model_state": MODEL_STATE,
            "calibrated": False}


def _reach(win: Dict[str, Any], f: int, shuttle_xy) -> List[float]:
    out = []
    for p in win["players"]:
        o = next((o for o in p["series"] if o["frame"] == f), None)
        if o is None or not o["bbox"] or shuttle_xy is None:
            continue
        h = o["bbox"][3] - o["bbox"][1]
        ds = [math.hypot(kp["x"] - shuttle_xy[0], kp["y"] - shuttle_xy[1])
              for kp in (o["keypoints"].get("left_wrist"), o["keypoints"].get("right_wrist"))
              if kp is not None]
        if ds and h > 0:
            out.append(min(ds) / h)
    return sorted(out)


def feature_window(frame: int, traj: Dict[str, Any], idx: Dict[int, Dict],
                   win: Dict[str, Any], run: Optional[Dict[str, Any]],
                   tracker: Dict[str, Any], court_available: bool) -> Dict[str, Any]:
    """One candidate's window under the contract. Values None where the mask is False."""
    breaks = {b["frame"] for b in traj["breaks"]}
    st = tracker.get("state")
    best_cont = max((p["continuity"] for p in win["players"]), default=None)
    rows, masks = [], []
    prev_t = None
    for f in range(frame - HALF, frame + HALF + 1):
        in_run = run is not None and run["first_frame"] <= f <= run["last_frame"]
        p = idx.get(f) if in_run else None
        obs = p is not None and p["status"] == ST.OBSERVED
        kin = obs and p.get("speed_px_per_frame") is not None
        xy = (p["x"], p["y"]) if obs else None
        reach = _reach(win, f, xy) if obs else []
        t = p.get("t") if p is not None else None
        dt = (t - prev_t) if (isinstance(t, (int, float)) and isinstance(prev_t, (int, float))
                              and t > prev_t) else None
        prev_t = t if in_run else None
        row = [
            (1.0 if obs else 0.0) if in_run else None,
            (1.0 if (p is not None and p["status"] == ST.INTERPOLATED) else 0.0)
            if in_run else None,
            p.get("speed_px_per_frame") if kin else None,
            p.get("direction_change_deg") if kin else None,
            (1.0 if f in breaks else 0.0) if in_run else None,
            float(win["n_plausible"]) if in_run else None,
            reach[0] if reach else None,
            reach[1] if len(reach) > 1 else None,
            best_cont if in_run else None,
            (1.0 if court_available else 0.0) if in_run else None,
            dt,
            (1.0 if (p is not None and f == run["first_frame"]
                     and run.get("starts_because") not in (None, "START")) else 0.0)
            if in_run else None,
            float(f - run["first_frame"]) if in_run else None,
            float(run["last_frame"] - f) if in_run else None,
            *([1.0 if st == s else 0.0 for s in (PE.COLD, PE.PARTIAL, PE.REINIT, PE.WARM)]
              if in_run else [None] * 4),
        ]
        rows.append(row)
        masks.append([in_run, obs, bool(kin), bool(reach), bool(in_run and court_available),
                      dt is not None])
    return {"contract_version": CONTRACT_VERSION, "frame": frame,
            "frames": list(range(frame - HALF, frame + HALF + 1)),
            "names": list(FEATURES), "values": rows, "mask_names": list(MASKS),
            "masks": masks}


def validate(window: Dict[str, Any]) -> List[str]:
    """Schema problems in one window (empty list = valid)."""
    errors = []
    if window.get("contract_version") != CONTRACT_VERSION:
        errors.append("contract_version")
    if window.get("names") != FEATURES or window.get("mask_names") != MASKS:
        errors.append("names")
    vals, masks = window.get("values") or [], window.get("masks") or []
    if len(vals) != 2 * HALF + 1 or len(masks) != 2 * HALF + 1:
        errors.append("window_length")
    for i, (row, m) in enumerate(zip(vals, masks)):
        if len(row) != len(FEATURES) or len(m) != len(MASKS):
            errors.append(f"row_width@{i}")
            continue
        if any(v is not None and not (isinstance(v, (int, float)) and math.isfinite(v))
               for v in row):
            errors.append(f"non_finite@{i}")
        if not all(isinstance(b, bool) for b in m):
            errors.append(f"mask_type@{i}")
        if not m[0] and any(v is not None for v in row):
            errors.append(f"value_outside_run@{i}")
        if not m[1] and row[0] not in (0.0, None):
            errors.append(f"unobserved_shuttle_marked_observed@{i}")
    return errors


def outcome(candidate: Dict[str, Any]) -> str:
    from src.contact_events import candidates as C
    s = candidate.get("status")
    return {C.CONFIRMED: OUT_CANDIDATE, C.UNRESOLVED: OUT_UNCERTAIN,
            C.REJECTED: OUT_BELOW}[s]


def gate_status(path: str = GATE_FILE) -> Dict[str, Any]:
    """The recorded training-data gate. Absent or unreadable counts as BLOCKED."""
    try:
        with open(path, encoding="utf-8") as fh:
            g = json.load(fh)
    except (OSError, ValueError):
        return {"status": "BLOCKED", "reason": "no recorded gate result"}
    return {"status": "OPEN" if g.get("any_eligible") else "BLOCKED",
            "sources": {k: v.get("status") for k, v in (g.get("sources") or {}).items()},
            "generated_at": g.get("generated_at")}


def train(*_args, **_kwargs):
    """Refuses. With the gate blocked it cannot run; with it open it still needs the owner's
    separate authorisation, which this round does not have. No weights are ever written here."""
    g = gate_status()
    if g["status"] != "OPEN":
        raise GateBlocked("training refused: the training-data gate is BLOCKED (%s)"
                          % json.dumps(g.get("sources") or g.get("reason")))
    raise GateBlocked("training refused: no owner authorisation to train or save weights "
                      "in this round")
