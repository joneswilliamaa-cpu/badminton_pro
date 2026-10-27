"""
`contact_features/2`: a versioned feature contract for a FUTURE contact model. Nothing trained
uses it yet; the served model stays on `contact_temporal_features/1` (96 features, no racket).

WHAT IT ADDS TO v1 (src/contact/features.py, unchanged and kept first, in order)
    racket branch    racket presence, nearest racket box to the shuttle and to a wrist, in
                     player heights; whether the shuttle sits inside a racket box. OPTIONAL:
                     a model may be trained with the branch masked off.
    evidence density shuttle detections in the window, frames since the last shuttle detection,
                     frames since a camera cut, frames since perception started (tracker
                     warm-up), people in frame - the conditions measured to govern recall
                     (reports/SHUTTLE_CONTACT_COVERAGE_DIAGNOSTICS.md)
    explicit masks   one 0/1 channel per evidence group, so "missing" is never a value

MISSING EVIDENCE
    A missing value is NaN with its mask channel 0. The contract forbids imputation: the only
    NaN -> number conversion allowed is at the tensor boundary, after the mask exists (the same
    rule src/stroke/feature_builder.py follows).

COMPATIBILITY
    `check_compatible(payload)` refuses a checkpoint whose feature list or contract version
    differs - a v1 checkpoint cannot be served v2 features, nor the reverse.
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence

CONTRACT_VERSION = "contact_features/2"
BASE_CONTRACT = "contact_temporal_features/1"
RACKET = ["racket.count", "racket.min_dist_to_shuttle_h", "racket.shuttle_inside",
          "racket.wrist_to_racket_min_h"]
DENSITY = ["evidence.shuttle_detections_in_window", "evidence.frames_since_shuttle",
           "evidence.frames_since_cut", "evidence.frames_since_perception_start",
           "evidence.people_in_frame"]
MASKS = ["mask.shuttle", "mask.pose", "mask.court", "mask.racket"]
CAPS = {"evidence.frames_since_shuttle": 30, "evidence.frames_since_cut": 120,
        "evidence.frames_since_perception_start": 120}
WRISTS = (9, 10)


class ContractError(ValueError):
    pass


def base_names() -> List[str]:
    from src.contact import features as CF
    return list(CF.FEATURE_NAMES)


def feature_names(racket_branch: bool = True) -> List[str]:
    extra = (RACKET if racket_branch else []) + DENSITY + MASKS
    return base_names() + extra


def contract(racket_branch: bool = True) -> Dict[str, Any]:
    names = feature_names(racket_branch)
    if len(names) != len(set(names)):
        raise ContractError("duplicate feature names")
    return {"contract_version": CONTRACT_VERSION, "extends": BASE_CONTRACT,
            "racket_branch": bool(racket_branch), "feature_names": names,
            "feature_count": len(names), "groups": {
                "base_v1": len(base_names()), "racket": len(RACKET) if racket_branch else 0,
                "evidence_density": len(DENSITY), "masks": len(MASKS)},
            "missing": "NaN with the group's mask channel = 0; never imputed",
            "normalisation": "fitted on TRAINING units only, travels with the weights",
            "units": {"distances": "player heights (median player box height in frame)",
                      "counts": "raw counts; frames capped per CAPS"}}


def check_compatible(payload: Dict[str, Any]) -> None:
    if payload.get("feature_contract") != CONTRACT_VERSION:
        raise ContractError(f"checkpoint contract {payload.get('feature_contract')!r} is not "
                            f"{CONTRACT_VERSION}")
    want = feature_names(bool(payload.get("racket_branch", True)))
    if list(payload.get("feature_names") or []) != want:
        raise ContractError("the checkpoint's feature list differs from contact_features/2")


def _players(rec):
    return [p for p in (rec or {}).get("players") or [] if isinstance(p, dict)
            and isinstance(p.get("bbox"), (list, tuple)) and len(p["bbox"]) == 4]


def _wrists(p, min_vis=0.3):
    k = ((p.get("pose") or {}).get("keypoints")) or []
    out = []
    for i in WRISTS:
        if i < len(k) and isinstance(k[i], dict) and k[i].get("x") is not None \
                and float(k[i].get("confidence", 0) or 0) >= min_vis:
            out.append((float(k[i]["x"]), float(k[i]["y"])))
    return out


def _centre(bb):
    return ((float(bb[0]) + float(bb[2])) / 2.0, (float(bb[1]) + float(bb[3])) / 2.0)


def _box_dist(pt, bb):
    dx = max(float(bb[0]) - pt[0], 0.0, pt[0] - float(bb[2]))
    dy = max(float(bb[1]) - pt[1], 0.0, pt[1] - float(bb[3]))
    return math.hypot(dx, dy)


def extra_features(by_frame: Dict[int, dict], frames: Sequence[int],
                   racket_branch: bool = True, perception_start: Optional[int] = None,
                   window_half: int = 15) -> List[List[float]]:
    """Per-frame v2 extra features for `frames` (in order). NaN = missing; masks say so."""
    nan = float("nan")
    first = min(by_frame) if perception_start is None else perception_start
    shuttle_frames = sorted(f for f, r in by_frame.items()
                            if isinstance((r.get("shuttle") or {}).get("bbox"), (list, tuple)))
    cut_frames = sorted(f for f, r in by_frame.items()
                        if (r.get("shot") or {}).get("is_boundary")
                        or (r.get("shot") or {}).get("is_dissolve"))
    rows = []
    import bisect
    for f in frames:
        rec = by_frame.get(f)
        players = _players(rec)
        hs = sorted(float(p["bbox"][3]) - float(p["bbox"][1]) for p in players)
        h = max(1.0, hs[len(hs) // 2]) if hs else None
        s = (rec or {}).get("shuttle")
        sh = _centre(s["bbox"]) if isinstance(s, dict) and isinstance(s.get("bbox"),
                                                                    (list, tuple)) else None
        rackets = [r["bbox"] for r in ((rec or {}).get("rackets") or [])
                   if isinstance(r, dict) and isinstance(r.get("bbox"), (list, tuple))]
        wr = [w for p in players for w in _wrists(p)]
        row = []
        if racket_branch:
            row.append(float(len(rackets)) if rec is not None else nan)
            row.append(min(_box_dist(sh, bb) for bb in rackets) / h
                       if rackets and sh and h else nan)
            row.append((1.0 if any(_box_dist(sh, bb) == 0.0 for bb in rackets) else 0.0)
                       if rackets and sh else nan)
            row.append(min(_box_dist(w, bb) for w in wr for bb in rackets) / h
                       if rackets and wr and h else nan)
        lo, hi = f - window_half, f + window_half
        i0, i1 = bisect.bisect_left(shuttle_frames, lo), bisect.bisect_right(shuttle_frames, hi)
        row.append(float(i1 - i0))
        j = bisect.bisect_right(shuttle_frames, f) - 1
        row.append(float(min(CAPS["evidence.frames_since_shuttle"], f - shuttle_frames[j]))
                   if j >= 0 else float(CAPS["evidence.frames_since_shuttle"]))
        k = bisect.bisect_right(cut_frames, f) - 1
        row.append(float(min(CAPS["evidence.frames_since_cut"], f - cut_frames[k]))
                   if k >= 0 else float(CAPS["evidence.frames_since_cut"]))
        row.append(float(min(CAPS["evidence.frames_since_perception_start"], f - first)))
        row.append(float(len(players)) if rec is not None else nan)
        row.append(1.0 if sh else 0.0)
        row.append(1.0 if wr else 0.0)
        row.append(1.0 if bool(((rec or {}).get("court") or {}).get("valid")) else 0.0)
        row.append(1.0 if rackets else 0.0)
        rows.append(row)
    return rows
