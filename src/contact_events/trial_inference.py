"""
Trial contact inference over an exact time interval, with deterministic tracker warm-up.

    result = run_trial(video, start_s, end_s, warmup_s=..., detector=..., pipeline=...)

WHAT RUNS
    The UNCHANGED unified perception pipeline, fed by `trial_reader.PtsFrameReader` (exact
    frames, presentation-time stamps), over
        [warm-up frames] [SCORED frames = the requested interval] [trailing context frames]
    in one chronological pass, so the tracker state carries from warm-up into scoring exactly
    as it would in a whole-video run. Then the served contact detector, wrapped by
    `candidates.build`, over all of them.

WHAT IS COUNTED
    Only candidates whose frame lies in the SCORED interval are results. Warm-up frames exist
    to initialise tracking, trailing frames to give the offline detector its post-window; an
    event in either is reported as `excluded_outside_scored_interval`, never as a result.

TRACKER STATE AT THE START OF SCORING (`tracker_state`)
    COLD                    no warm-up frame was processed
    PARTIAL                 the video starts too soon to cover the requested warm-up TIME
                            (a timestamp gap inside the warm-up does not make it partial)
    REINITIALISED_BY_CUT    a camera cut fell within the warm-up, so tracking restarted
                            fewer than the requested warm-up frames before scoring
    WARM                    the requested warm-up ran with no cut inside it
    It is a statement about what was processed, not a claim that tracking is good: whether a
    warm-up length is ADEQUATE is measured separately (`reports/CONTACT_TRACKER_WARMUP_EVALUATION.md`).

NOT PRODUCTION
    Nothing here is reachable from a production entry point, and nothing changes a default.
"""
from __future__ import annotations

import hashlib
import math
import time
from typing import Any, Dict, List, Optional

from src.contact_events import timebase as TB
from src.contact_events import trial_reader as TR

TRIAL_VERSION = "contact_trial_inference/1"
COLD, PARTIAL, REINIT, WARM = "COLD", "PARTIAL", "REINITIALISED_BY_CUT", "WARM"


def plan_frames(table: TB.FrameTable, start_s: float, end_s: float, warmup_s: float,
                context_frames: int, gap_policy: str = "refuse") -> Dict[str, Any]:
    """Which frame indices are warm-up, scored and trailing context. Pure; no decoding."""
    if warmup_s < 0 or context_frames < 0:
        raise TR.TrialReaderError("warm-up and context must be non-negative")
    iv = TR.interval_to_indices(table, start_s, end_s, gap_policy)
    first, last = iv["first_index"], iv["last_index"]
    times = table.times
    wanted_from = times[first] - float(warmup_s)
    w0 = first
    while w0 > 0 and times[w0 - 1] >= wanted_from - 1e-9:
        w0 -= 1
    modal = TR.modal_interval_s(table)
    requested_warmup_frames = int(round(float(warmup_s) / modal))
    covered_s = times[first] - times[w0] + (modal if w0 < first else 0.0)
    # Truncated only when the VIDEO START stopped the warm-up short. Fewer frames because a
    # timestamp gap fell inside the warm-up still covers the requested TIME.
    truncated = w0 == 0 and float(warmup_s) > 0 and covered_s + modal / 2.0 < float(warmup_s)
    c1 = min(len(table) - 1, last + int(context_frames))
    return {"interval": iv, "warmup_first": w0, "scored_first": first, "scored_last": last,
            "context_last": c1, "warmup_frames": first - w0,
            "requested_warmup_frames": requested_warmup_frames,
            "requested_warmup_s": float(warmup_s), "warmup_covered_s": round(covered_s, 6),
            "warmup_truncated_by_video_start": truncated, "context_frames": c1 - last}


def tracker_state(plan: Dict[str, Any], records: List[dict]) -> Dict[str, Any]:
    first = plan["scored_first"]
    by = {r["frame_index"]: r for r in records}
    cuts = [f for f in range(plan["warmup_first"], first + 1)
            if ((by.get(f) or {}).get("shot") or {}).get("is_boundary")]
    since_cut = (first - max(cuts)) if cuts else None
    warm = plan["warmup_frames"]
    if warm == 0:
        state = COLD
    elif cuts and since_cut is not None and since_cut < plan["requested_warmup_frames"]:
        state = REINIT
    elif plan.get("warmup_truncated_by_video_start"):
        state = PARTIAL
    else:
        state = WARM
    rec = by.get(first) or {}
    players = [p for p in rec.get("players") or [] if isinstance(p, dict)]
    ages = [p.get("track_age_frames") for p in players
            if isinstance(p.get("track_age_frames"), (int, float))]
    return {"state": state, "warmup_frames_processed": warm,
            "requested_warmup_frames": plan["requested_warmup_frames"],
            "camera_cuts_in_warmup": cuts, "frames_since_last_cut": since_cut,
            "players_at_first_scored_frame": len(players),
            "confirmed_players_at_first_scored_frame": sum(1 for p in players
                                                          if p.get("confirmed")),
            "min_track_age_frames": min(ages) if ages else None}


def nearby_shuttle(records_by_frame: Dict[int, dict], frame: int, table: TB.FrameTable,
                   radius: int) -> List[Dict[str, Any]]:
    out = []
    t0 = table.index_to_time(frame)
    for f in range(frame - radius, frame + radius + 1):
        s = (records_by_frame.get(f) or {}).get("shuttle")
        if isinstance(s, dict) and s.get("bbox") is not None:
            out.append({"frame_offset": f - frame,
                        "time_offset_ms": round((table.index_to_time(f) - t0) * 1000.0, 1)
                        if 0 <= f < len(table) else None,
                        "provenance": s.get("provenance"),
                        "confidence": s.get("confidence")})
    return out


def run_trial(video: str, start_s: float, end_s: float, warmup_s: float, detector,
              pipeline, court_fn, gap_policy: str = "refuse",
              cfg: Optional[Dict[str, Any]] = None,
              table: Optional[TB.FrameTable] = None,
              court_policy: str = "production_first_valid") -> Dict[str, Any]:
    """
    `pipeline`: a constructed UnifiedPerceptionPipeline. `court_fn(video_id, records)`: the
    production court path (`contact_stroke_service.court_frame_for`) or an experimental one
    (`court_policy.court_fn(...)`), named by `court_policy` in the result. `detector`: the served
    ContactDetector.
    """
    from src.contact_events import candidates as C
    t0 = time.perf_counter()
    table = table or TB.frame_table(video)
    info = TB.probe(video)
    half = int(detector.half)
    plan = plan_frames(table, start_s, end_s, warmup_s, half, gap_policy)
    recs: List[dict] = []
    with TR.use_pts_reader(video, plan["warmup_first"], plan["context_last"], table) as made:
        pipeline.run(video, on_record=recs.append)
    from player_tracking.schemas import to_jsonable
    recs = to_jsonable(recs)
    reader = made[0] if made else None
    for r in recs:
        f = r["frame_index"]
        r["trial_role"] = ("WARMUP" if f < plan["scored_first"] else
                           "SCORED" if f <= plan["scored_last"] else "CONTEXT")
    by = {r["frame_index"]: r for r in recs}
    fps = 1.0 / TR.modal_interval_s(table)
    court = court_fn(f"trial_{hashlib.sha256(video.encode()).hexdigest()[:8]}", recs)
    state = tracker_state(plan, recs)
    out: Dict[str, Any] = {
        "trial_version": TRIAL_VERSION, "video_sha256": TB.file_sha256(video),
        "timebase": {"version": TB.TIMEBASE_VERSION, "timing_class": info["timing_class"],
                     "nominal_fps": info["nominal_fps"], "opencv_fps": info.get("opencv_fps"),
                     "max_deviation_from_cfr_grid_s": info["max_deviation_from_cfr_grid_s"],
                     "gaps_inside_scored_interval": plan["interval"]["gaps_inside"],
                     "interval_notes": plan["interval"]["notes"]},
        "plan": {k: v for k, v in plan.items() if k != "interval"},
        "requested_s": plan["interval"]["requested_s"],
        "realised_s": plan["interval"]["realised_s"],
        "reader": reader.meta() if reader else None,
        "tracker_state": state, "records": len(recs),
        "roles": {k: sum(1 for r in recs if r["trial_role"] == k)
                  for k in ("WARMUP", "SCORED", "CONTEXT")},
        "court_policy": court_policy,
        "candidates": [], "excluded_outside_scored_interval": [],
        "unverified": True,
        "label": "MODEL PREDICTIONS - UNVERIFIED. Not a validated contact.",
    }
    if court is None:
        out["contact_state"] = "NO_COURT"
        out["seconds"] = round(time.perf_counter() - t0, 3)
        return out
    res = C.build(detector, recs, fps, out["video_sha256"][:16], court, cfg,
                  keep_scores=True)
    out["detector_run"] = res["detector_run"]
    out["candidate_config_sha256"] = res["config_sha256"]
    for c in res["candidates"]:
        f = c["frame"]
        c = dict(c)
        c["timestamp_s_pts"] = round(table.index_to_time(f), 6)
        c["timestamp_s_index_over_fps"] = round(f / fps, 6)
        c["timestamp_note"] = ("timestamp_ms in the candidate record is index/fps (the "
                               "production convention); timestamp_s_pts is authoritative")
        c["nearby_shuttle"] = nearby_shuttle(by, f, table, half // 2)
        c["tracker_state_at_scoring_start"] = state["state"]
        if plan["scored_first"] <= f <= plan["scored_last"]:
            out["candidates"].append(c)
        else:
            out["excluded_outside_scored_interval"].append(
                {"frame": f, "status": c["status"],
                 "role": "WARMUP" if f < plan["scored_first"] else "CONTEXT"})
    out["scores_in_scored_interval"] = {str(f): round(p, 6) for f, p in res["scores"].items()
                                        if plan["scored_first"] <= f <= plan["scored_last"]}
    out["contact_state"] = "OK"
    out["seconds"] = round(time.perf_counter() - t0, 3)
    out["records_by_frame"] = None          # not serialised; callers keep `recs` if needed
    out["_records"] = recs
    return out
