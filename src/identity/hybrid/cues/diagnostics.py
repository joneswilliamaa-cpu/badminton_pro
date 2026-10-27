"""
The structured diagnostic record of every identity decision (why two pieces were linked, or why
the system abstained). Built from the hybrid decision itself plus the multi-cue evidence of the
piece(s) it covers. No raw crop is stored: evidence is referenced by frame, crop sha256 and
crop coordinates; read text (a printed name is personal data) stays in this record and the cue
index, and never reaches telemetry.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence

from src.identity.hybrid.cues import common as C

AUTOMATIC, HUMAN_CONFIRMED, UNRESOLVED = "AUTOMATIC", "HUMAN_CONFIRMED", "UNRESOLVED"


def decision_status(d: Dict[str, Any]) -> str:
    src = str(d.get("source") or "")
    if d.get("player_id") and src.startswith("USER"):
        return HUMAN_CONFIRMED
    if d.get("player_id") and d.get("state") == "AUTO_CONFIRMED":
        return AUTOMATIC
    return UNRESOLVED


def _cue_summary(e: Dict[str, Any]) -> Dict[str, Any]:
    out = {"state": e.get("state"),
           "available": e.get("state") not in (C.UNAVAILABLE, None),
           "readable": e.get("state") in (C.MEASURED, C.AMBIGUOUS, C.CONFLICT)}
    for k in ("value", "views", "support_views", "agreement", "roster_status",
              "roster_players", "alternatives", "excluded", "providers"):
        if e.get(k) not in (None, [], {}):
            out[k] = e[k]
    if e.get("cue") == "shoes":
        out.update(views=e.get("views"), left_right_similarity=e.get("left_right_similarity"))
    return out


def record(d: Dict[str, Any], pieces: Sequence[Dict[str, Any]],
           events: Dict[str, Dict[str, Any]], context: Dict[str, Any]) -> Dict[str, Any]:
    supporting, contradicting, frames, reasons, crops = [], [], set(), [], []
    cues: Dict[str, List[Dict[str, Any]]] = {c: [] for c in C.CUES}
    for p in pieces:
        for c in C.CUES:
            cues[c].append(dict(_cue_summary(p[c]), frames=p["frames"]))
        ti = p["text_identity"]
        if ti.get("state") == C.MEASURED:
            supporting.append({"cue": "text", "key": ti["key"], "sources": ti["sources"],
                               "roster_status": ti.get("roster_status"),
                               "frames": p["frames"]})
        elif ti.get("state") == C.CONFLICT:
            contradicting.append({"cue": "text", "reasons": ti.get("reasons"),
                                  "frames": p["frames"]})
        for c in ("jersey_number", "player_name"):
            for ev in p[c].get("evidence") or []:
                frames.add(int(ev["frame"]))
                crops.append({"cue": c, "frame": int(ev["frame"]),
                              "crop_sha256": ev.get("crop_sha256"), "bbox": ev.get("bbox")})
    near = int(context.get("event_link_frames") or 60)
    for e in events.values():
        f0, f1 = e.get("frames") or (None, None)
        if d.get("track_segment_id") not in (e.get("track_segment_ids") or ()) or f0 is None:
            continue
        if abs(f0 - d["frame_end"]) <= near or abs(f1 - d["frame_start"]) <= near:
            reasons.append(f"{e['event_id']}:{e.get('status')}")
            reasons.extend(f"{e['event_id']}:{r}" for r in e.get("reasons") or [])
    for chk in context.get("identity_checks") or []:
        if d["identity_segment_id"] in chk.get("segments", []):
            contradicting.append({"cue": "text", "check": chk["status"], "keys": chk["keys"]})
            reasons.append(chk["status"])
    reasons = [f"RULE:{d.get('rule')}", f"STATE:{d.get('state')}"] + \
        ([f"REASON:{d['reason']}"] if d.get("reason") else []) + reasons
    return {"identity_segment_id": d["identity_segment_id"],
            "track_segment_id": d.get("track_segment_id"), "track_id": d.get("track_id"),
            "frames": [d.get("frame_start"), d.get("frame_end")],
            "candidate_player_id": d.get("player_id") or d.get("candidate_player_id"),
            "decision_status": decision_status(d), "decision_source": d.get("source"),
            "jersey_number": cues["jersey_number"], "player_name": cues["player_name"],
            "shoes": cues["shoes"], "supporting_cues": supporting,
            "contradicting_cues": contradicting, "evidence_frames": sorted(frames),
            "evidence_crops": crops,
            "correlated_evidence_groups": [
                {"group": "printed_text", "cues": ["jersey_number", "player_name"],
                 "why": "read from the same crops in one provider call: one source, "
                        "counted once"},
                {"group": "views", "why": "adjacent frames of one view are one vote "
                                          "(view_gap_frames)"}],
            "review_required": bool(contradicting),
            "roster_version": context.get("roster_version"),
            "calibration_status": context.get("calibration_status"),
            "resolver_version": context.get("resolver_version"),
            "fusion_rules_version": context.get("fusion_rules_version"),
            "config_sha256": context.get("config_sha256"),
            "reason_codes": reasons}


def build(decisions: Sequence[Dict[str, Any]], E, event_decisions: Dict[str, Dict[str, Any]],
          context: Dict[str, Any]) -> List[Dict[str, Any]]:
    """One record per decision. `E` is the fusion Evidence (or None: cues disabled)."""
    out = []
    for d in decisions:
        pcs = []
        sid = d.get("track_segment_id")
        if E is not None and sid in (E.segments or {}):
            tid = E.segments[sid]["track_id"]
            for s, e in E.pieces.get(sid) or []:
                if e >= d["frame_start"] and s <= d["frame_end"]:
                    pcs.append(E.at(tid, max(s, d["frame_start"]), min(e, d["frame_end"])))
        out.append(record(d, pcs, event_decisions, context))
    return out
