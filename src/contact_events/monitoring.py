"""
Privacy-safe monitoring summary of one contact-analysis result (`contact_monitoring/1`).

Counts only: no file name, no path, no player name, no per-frame data. The video is a sha256
prefix of its stored id. What it counts is what a rollout must watch (reports/PRODUCTION_ROLLOUT_
AND_ROLLBACK.md section 5):
    contacts emitted, and how many were CONTACT_UNCERTAIN or abstained on evidence
    court-policy abstentions by reason, and frames suppressed for lack of a court
    timebase class and timestamp gaps; the timeline's source, mapping and gaps; frame-size
    status and why it failed (decode failures); camera shots (cuts)
    shuttle observed share, trajectory breaks; event outcomes and their abstention share
    attribution: attributed / UNKNOWN by reason and the UNKNOWN share; identity-alignment
    abstentions; latency and frame count (under `timing` / `frames`, added by the router)
    fallbacks and failed layers
These are SIGNALS for a human to review, not accuracy: no figure here says a contact was right.
"""
from __future__ import annotations

import collections
import hashlib
from typing import Any, Dict

MONITORING_VERSION = "contact_monitoring/1"


def video_ref(video_id: Any) -> str:
    return "vid_" + hashlib.sha256(str(video_id).encode("utf-8")).hexdigest()[:12]


def summarise(result: Dict[str, Any]) -> Dict[str, Any]:
    flags = result.get("contact_flags") or {}
    contact = result.get("contact") or {}
    out: Dict[str, Any] = {
        "monitoring_version": MONITORING_VERSION,
        "video": video_ref(result.get("video_id")),
        "analysis_path": flags.get("analysis_path") or "legacy",
        "flags_fingerprint": flags.get("fingerprint"),
        "contact_state": contact.get("state"),
        "contacts": len(contact.get("events") or []),
        "court_policy_effective": flags.get("court_policy_effective") or "production_first_valid",
        "court_policy_fallback": bool(flags.get("court_policy_fallback")),
        "is_signal_not_accuracy": True,
    }
    plan = result.get("court_plan") or {}
    if plan:
        out["camera_shots"] = len(plan.get("shots") or [])
        out["court_abstentions"] = dict(collections.Counter(
            r for s in plan.get("shots") or [] if s.get("status") != "COURT_AVAILABLE"
            for r in (s.get("reasons") or [])[:1]))
        out["frames_suppressed_no_court"] = sum(r.get("frames", 0) for r in
                                                contact.get("suppressed_runs") or [])
    geom = flags.get("frame_geometry") or plan.get("frame_geometry") or {}
    if geom:
        out["frame_geometry_status"] = geom.get("status")
        if geom.get("reasons"):
            out["frame_geometry_reasons"] = list(geom.get("reasons"))[:4]
    diag = result.get("contact_diagnostics") or {}
    if diag.get("state") == "OK":
        tb = diag.get("timebase") or {}
        out["timebase"] = {"source": tb.get("source"),
                           "timestamp_gaps": len(tb.get("timestamp_gaps") or [])}
    cands = result.get("contact_candidates") or {}
    if cands.get("state") == "OK":
        out["candidate_outcomes"] = dict(cands.get("counts") or {})
    att = result.get("doubles_attribution") or {}
    if att.get("state") == "OK":
        summ = att.get("summary") or {}
        n_att = (summ.get("attributed_to_a_track") or 0) + (summ.get("unknown") or 0)
        out["attribution"] = {"attributed": summ.get("attributed_to_a_track"),
                              "unknown": summ.get("unknown"),
                              "unknown_share": (round((summ.get("unknown") or 0) / n_att, 4)
                                                if n_att else None),
                              "unknown_reasons": dict(summ.get("unknown_reasons") or {}),
                              "needs_human_review": summ.get("unknown")}
    ia = result.get("identity_alignment") or {}
    if ia:
        out["identity_alignment"] = {k: ia.get(k) for k in (
            "status", "attributed_to_a_participant", "abstained_no_aligned_court")}
    tl = result.get("contact_timeline") or {}
    if tl.get("timeline_version"):
        out["timeline"] = {"source": tl.get("source"), "timing_class": tl.get("timing_class"),
                           "mapping": tl.get("mapping"), "gaps": len(tl.get("gaps") or []),
                           "flags": tl.get("flags")}
    traj = result.get("shuttle_trajectory") or {}
    if traj.get("state") == "OK":
        out["shuttle"] = {"observed_share": traj.get("observed_share"),
                          "trajectory_breaks": sum((traj.get("breaks") or {}).values()),
                          "fragments": traj.get("fragments")}
    ed = result.get("contact_event_detection") or {}
    if ed.get("state") == "OK":
        counts = dict(ed.get("counts") or {})
        supported = sum(v for k, v in counts.items() if k != "CANDIDATE_REJECTED")
        out["contact_events"] = {"counts": counts,
                                 "duplicates_merged": ed.get("duplicates_merged"),
                                 "abstention_share": (round(
                                     (counts.get("CONTACT_CANDIDATE", 0)
                                      + counts.get("CONTACT_UNVERIFIABLE", 0)) / supported, 4)
                                     if supported else None)}
    cic = result.get("court_identity_consistency") or {}
    if cic:
        out["court_identity_consistency"] = cic.get("status")
    sv = result.get("stroke_classification_v2") or {}
    if sv:
        strokes = sv.get("strokes") or []
        out["stroke_v2"] = {"state": sv.get("state"),
                            "model_state": (sv.get("model") or {}).get("state"),
                            "contact_source": sv.get("contact_source"),
                            "counts": dict(sv.get("counts") or {}),
                            "abstention_share": (round(sum(
                                1 for s in strokes if s.get("status") != "CLASSIFIED")
                                / len(strokes), 4) if strokes else None)}
    out["failed_layers"] = sorted(k for k in ("shuttle_trajectory", "contact_candidates",
                                              "doubles_attribution", "contact_diagnostics",
                                              "stroke_gate", "stroke_classification_v2")
                                  if isinstance(result.get(k), dict)
                                  and result[k].get("state") == "LAYER_FAILED")
    return out
