"""
Training data for a future contact model: the authorization gate and the window builder.

THE GATE COMES FIRST
    `training_gate` decides whether any source may be used to TRAIN. It requires, per source:
      - human contact labels that were independently reviewed (DOUBLE_INDEPENDENT or
        ADJUDICATED review level) - single-annotator labels are not "trustworthy" in the sense
        the brief and the acceptance bar use (2 independent reviewers)
      - a rights basis that permits training: PRODUCTION_ELIGIBLE footage, or an owner-recorded
        training authorization naming the source (`config/contact_training_authorization.json`;
        none exists)
      - no unit registered CONSUMED_FINAL_TEST (never trainable), and the source's live
        perception available (the point is to train on what inference sees)
    BLOCKED is reported with every reason. Nothing here can approve anything.

THE BUILDER (usable today only as a dry run)
    `build_windows` turns one unit's LIVE perception records (RF-DETR shuttle, live pose) and its
    human contacts into samples: positives at contacts; hard negatives at +-2/4/6/8 frames
    (an offset landing within the guard of another contact is DROPPED, never labelled negative);
    event negatives at labelled bounces and net hits; medium negatives at a stride outside a
    guard band. Base features come from the served model's own window builder
    (`src.contact.features.ContactWindowBuilder`), extras from `feature_contract_v2`.
"""
from __future__ import annotations

import json
import os
from typing import Any, Dict, List, Optional, Sequence

from src.contact_events import data_usage as DU
from src.contact_events import feature_contract_v2 as FC

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
AUTHORIZATION = os.path.join(ROOT, "config", "contact_training_authorization.json")
TRUSTED_REVIEW = ("DOUBLE_INDEPENDENT", "ADJUDICATED")
HARD_OFFSETS = (-8, -6, -4, -2, 2, 4, 6, 8)
GUARD = 10
MEDIUM_STRIDE = 7


def authorizations(path: str = AUTHORIZATION) -> List[Dict[str, Any]]:
    if not os.path.exists(path):
        return []
    doc = json.load(open(path, encoding="utf-8"))
    return [a for a in doc.get("authorizations") or []
            if a.get("approved_by") and a.get("approved_at") and a.get("source")]


def training_gate(sources: Dict[str, Dict[str, Any]], table=None,
                  auth: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """
    `sources`: name -> {"review_levels": set, "usages": set (rights usage), "units": [unit
    keys], "live_perception": bool}.
    """
    table = DU.used() if table is None else table
    auth = authorizations() if auth is None else auth
    authorised = {a["source"] for a in auth}
    out = {}
    for name, s in sources.items():
        reasons = []
        levels = set(s.get("review_levels") or [])
        if not levels or levels - set(TRUSTED_REVIEW):
            reasons.append(f"labels not independently reviewed (found {sorted(levels)})")
        if set(s.get("usages") or []) != {"PRODUCTION_ELIGIBLE"} and name not in authorised:
            reasons.append("no rights basis for training: research-only footage and no "
                           "owner training authorization recorded")
        consumed = [u for u in s.get("units") or []
                    if "CONSUMED_FINAL_TEST" in DU.usages_of(u, table)]
        if consumed:
            reasons.append(f"{len(consumed)} unit(s) contain consumed final-test footage "
                           "(those intervals are never trainable)")
        if not s.get("live_perception"):
            reasons.append("no live perception for this source")
        out[name] = {"status": "BLOCKED" if reasons else "ELIGIBLE", "reasons": reasons}
    return {"sources": out, "any_eligible": any(v["status"] == "ELIGIBLE"
                                                for v in out.values()),
            "authorization_file": AUTHORIZATION, "authorizations_recorded": len(auth)}


def sample_frames(truth: Sequence[int], other_events: Dict[int, str],
                  region: Sequence[int]) -> List[Dict[str, Any]]:
    """Which frames become samples, and why. Pure; no features."""
    a, b = int(region[0]), int(region[1])
    truth = sorted(t for t in truth if a <= t <= b)
    out = [{"frame": t, "label": 1, "kind": "POSITIVE"} for t in truth]
    taken = set(truth)
    for t in truth:
        for d in HARD_OFFSETS:
            f = t + d
            if not (a <= f <= b) or f in taken:
                continue
            if any(abs(f - x) <= 1 for x in truth if x != t):
                continue        # lands on (or beside) ANOTHER contact: dropped, not negative
            out.append({"frame": f, "label": 0, "kind": f"HARD_{d:+d}"})
            taken.add(f)
    for f, kind in sorted(other_events.items()):
        if a <= f <= b and f not in taken and all(abs(f - t) > 2 for t in truth):
            out.append({"frame": int(f), "label": 0, "kind": f"AT_{kind}"})
            taken.add(int(f))
    for f in range(a, b + 1, MEDIUM_STRIDE):
        if f not in taken and all(abs(f - t) > GUARD for t in truth):
            out.append({"frame": f, "label": 0, "kind": "MEDIUM"})
            taken.add(f)
    return sorted(out, key=lambda s: s["frame"])


def build_windows(records: Sequence[dict], truth: Sequence[int],
                  other_events: Dict[int, str], region: Sequence[int], fps: float, court,
                  racket_branch: bool = True) -> Dict[str, Any]:
    """Samples with base (v1) + v2 features for one unit. NaN marks missing; never imputed."""
    import numpy as np
    from src.contact import detect as CDET
    from src.contact import features as CF
    by_frame = {r["frame_index"]: r for r in records if isinstance(r.get("frame_index"), int)}
    poses, shuttle, valid = CDET.perception_to_evidence(records)
    builder = CF.ContactWindowBuilder(court, fps, "offline", 15)
    samples, dropped = [], 0
    names = FC.feature_names(racket_branch)
    for s in sample_frames(truth, other_events, region):
        f = s["frame"]
        built = builder.build(f, poses, shuttle, valid)
        if built["features"] is None:
            dropped += 1
            continue
        win = list(range(f - 15, f + 16))
        extra = np.asarray(FC.extra_features(by_frame, win, racket_branch,
                                             perception_start=min(by_frame)), dtype=np.float32)
        x = np.concatenate([np.asarray(built["features"], dtype=np.float32), extra], axis=1)
        if x.shape[1] != len(names):
            raise FC.ContractError(f"built {x.shape[1]} features, the contract has {len(names)}")
        samples.append({**s, "x": x})
    return {"samples": samples, "dropped_no_evidence": dropped,
            "feature_contract": FC.CONTRACT_VERSION, "feature_count": len(names)}
