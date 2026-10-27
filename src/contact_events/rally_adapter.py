"""
Explicit adapter from `contact_candidate_event/1` records to the existing rally segmenter
(`src.rally.segmenter`), preserving timestamps, provenance and uncertainty.

WHY AN ADAPTER AND NOT A CHANGE TO THE SEGMENTER
    The segmenter's `FrameEvidence` carries a contact flag, a side and a player id - nothing
    about where the contact came from or how sure anyone is. Rather than widen a frozen
    contract, the adapter hands the segmenter exactly what it reads today and keeps a
    provenance table beside it, joined back onto every rally's contacts afterwards. The
    segmenter itself is unchanged and cannot tell an adapted contact from any other.

WHAT IS PASSED, BY POLICY
    CONFIRMED_ONLY          only CANDIDATE_CONFIRMED events anchor rallies (default)
    PRODUCTION_EQUIVALENT   CONFIRMED and UNRESOLVED - every event the dashboard shows today
    REJECTED candidates are never passed. Excluded events inside a rally are reported on that
    rally as `excluded_candidates`, so an abstention is visible where it mattered instead of
    silently shortening the rally.

DISABLED BY DEFAULT
    `config/contact_candidates.experimental.json` ships `enabled: false`. With it off the
    adapter returns state DISABLED and touches nothing. The file is not read by production.

IDENTITY
    `player_id` handed to the segmenter is None: the candidate carries a LOCAL track reference
    only, and a local track id is not a player. The track id stays in the provenance table.
"""
from __future__ import annotations

import json
import os
from typing import Any, Dict, List, Optional, Sequence, Tuple

from src.contact_events import candidates as C

ADAPTER_VERSION = "contact_rally_adapter/1"
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CONFIG_PATH = os.path.join(ROOT, "config", "contact_candidates.experimental.json")
POLICIES = {"CONFIRMED_ONLY": (C.CONFIRMED,),
            "PRODUCTION_EQUIVALENT": (C.CONFIRMED, C.UNRESOLVED)}
DISABLED = "DISABLED"


class AdapterError(ValueError):
    pass


def load_config(path: str = CONFIG_PATH) -> Dict[str, Any]:
    doc = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else {}
    ra = dict(doc.get("rally_adapter") or {})
    cfg = {"enabled": bool(doc.get("enabled")) and bool(ra.get("enabled")),
           "mode": doc.get("mode"), "policy": ra.get("policy", "CONFIRMED_ONLY"),
           "dedup_window_seconds": float(ra.get("dedup_window_seconds", 0.2))}
    if cfg["mode"] not in (None, "experimental"):
        raise AdapterError(f"mode {cfg['mode']!r}: only 'experimental' exists; there is no "
                           "production mode until the contact acceptance criteria are met")
    if cfg["policy"] not in POLICIES:
        raise AdapterError(f"policy {cfg['policy']!r} not in {sorted(POLICIES)}")
    return cfg


def to_rally_contacts(candidates: Sequence[Dict[str, Any]], fps: float,
                      policy: str = "CONFIRMED_ONLY", dedup_window_seconds: float = 0.2
                      ) -> Tuple[List[dict], Dict[int, dict], Dict[str, Any]]:
    """
    Candidates -> (segmenter contacts, provenance by frame, report). Validates, orders and
    deduplicates; raises on a record whose timestamp disagrees with its frame.
    """
    if policy not in POLICIES:
        raise AdapterError(f"policy {policy!r} not in {sorted(POLICIES)}")
    if not (isinstance(fps, (int, float)) and fps > 0):
        raise AdapterError(f"invalid fps {fps!r}")
    keep = POLICIES[policy]
    passed, excluded = [], []
    for c in candidates:
        if c.get("schema") != C.CANDIDATE_SCHEMA:
            raise AdapterError(f"not a {C.CANDIDATE_SCHEMA} record: {c.get('schema')!r}")
        f = c.get("frame")
        if not isinstance(f, int) or isinstance(f, bool) or f < 0:
            raise AdapterError(f"invalid frame {f!r} on {c.get('candidate_id')}")
        want = C.timestamp_ms(f, fps)
        if abs(float(c.get("timestamp_ms", -1e9)) - want) > 0.5:
            raise AdapterError(f"{c.get('candidate_id')}: timestamp_ms {c.get('timestamp_ms')} "
                               f"disagrees with frame {f} at {fps} fps ({want})")
        (passed if c.get("status") in keep else excluded).append(c)
    passed.sort(key=lambda c: (c["frame"], -float(c.get("detector_probability") or 0.0)))
    win = C.frames_for_seconds(dedup_window_seconds, fps)
    kept: List[dict] = []
    duplicates = []
    for c in passed:
        if kept and c["frame"] - kept[-1]["frame"] <= win:
            a, b = kept[-1], c
            winner = a if float(a.get("detector_probability") or 0) >= float(
                b.get("detector_probability") or 0) else b
            loser = b if winner is a else a
            kept[-1] = winner
            duplicates.append({"kept": winner["candidate_id"],
                               "dropped": loser["candidate_id"],
                               "frames": [a["frame"], b["frame"]]})
            continue
        kept.append(c)
    contacts, prov = [], {}
    for c in kept:
        player = c.get("candidate_player") or {}
        contacts.append({"contact_frame": c["frame"], "side": player.get("side"),
                         "player_id": None})
        prov[c["frame"]] = {
            "candidate_id": c["candidate_id"], "status": c["status"],
            "reasons": list(c.get("reasons") or []), "validated": False,
            "timestamp_ms": c["timestamp_ms"],
            "detector_probability": c.get("detector_probability"),
            "probability_calibrated": False,
            "local_track_id": player.get("local_track_id"),
            "missing_evidence": list((c.get("evidence") or {}).get("missing_evidence") or []),
            "versions": c.get("versions")}
    return contacts, prov, {
        "adapter_version": ADAPTER_VERSION, "policy": policy,
        "passed": len(kept), "excluded_by_policy": len(excluded),
        "duplicates_merged": duplicates, "dedup_window_frames": win,
        "excluded": [{"candidate_id": c["candidate_id"], "frame": c["frame"],
                      "status": c["status"], "reasons": c.get("reasons")} for c in excluded]}


def segment(records: Sequence[dict], candidates: Sequence[Dict[str, Any]], fps: float,
            video_id: str, config: Optional[Dict[str, Any]] = None,
            policy_doc: Optional[dict] = None) -> Dict[str, Any]:
    """Rallies from the existing segmenter over adapted contacts, provenance joined back."""
    cfg = load_config() if config is None else config
    if not cfg.get("enabled"):
        return {"adapter_version": ADAPTER_VERSION, "state": DISABLED, "rallies": [],
                "message": ("the experimental contact-candidate rally adapter is disabled "
                            "(config/contact_candidates.experimental.json)")}
    from src.rally import segmenter as SEG
    if policy_doc is None:
        from src.rally.calibrate import load_policy
        policy_doc = load_policy("BFMD")
    contacts, prov, rep = to_rally_contacts(candidates, fps, cfg["policy"],
                                            cfg["dedup_window_seconds"])
    stream, meta = SEG.evidence_from_perception(list(records), contacts, fps)
    seg = SEG.segment(stream, video_id, policy_doc, fps)
    excluded = rep["excluded"]
    for r in seg["rallies"]:
        for c in r.get("contacts") or []:
            c["provenance"] = prov.get(c.get("contact_frame"))
        a, b = r.get("start_frame"), r.get("end_frame")
        r["excluded_candidates"] = [e for e in excluded
                                    if a is not None and b is not None and a <= e["frame"] <= b]
        r["contact_uncertainty"] = {
            "statuses": sorted({(c.get("provenance") or {}).get("status")
                                for c in r.get("contacts") or []} - {None}),
            "any_unresolved": any((c.get("provenance") or {}).get("status") == C.UNRESOLVED
                                  for c in r.get("contacts") or []),
            "validated_contacts": 0}
    return {"adapter_version": ADAPTER_VERSION, "state": "OK", "video_id": video_id,
            "rallies": seg["rallies"], "rally_count": seg["rally_count"],
            "segmenter_version": seg["segmenter_version"], "evidence": meta, "adapter": rep,
            "contacts_outside_any_rally": [
                f for f in prov if not any(
                    (r.get("start_frame") or 0) <= f <= (r.get("end_frame") or -1)
                    for r in seg["rallies"])]}
