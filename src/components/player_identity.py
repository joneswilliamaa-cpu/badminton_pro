"""
Integration of the persistent player identity layer with an analysis.

    frame records (jsonl) --> PlayerIdentityManager --> resolution
                          +--> PlayerPerformanceAnalytics(identity_resolver) --> players

WHY A POST-PASS OVER THE STORED RECORDS
    Identity is resolved over the whole video (a tracklet is only judged once it has ended),
    analytics are aggregated at finalize anyway, and the perception pass is the expensive
    part (2,654 s for a 120 s clip). Running here means identity can be re-resolved - after a
    config change, or for an analysis made before this layer existed - without re-running a
    single detector, and it means the dashboard and the benchmark resolve identity with the
    SAME code path.

WHAT CHANGES IN THE ANALYSIS DOCUMENT
    players               persistent PARTICIPANTS only, aggregated by player_id
    non_participant_identities
                          persistent identities that are not participants (provisional,
                          too little evidence) - debug and audit, never a dashboard card
    track_players         the previous per-track records, kept untouched for debugging
    player_identity       the resolution: players, track_map, match mode, player count,
                          stats, timing (schema player_identity/1)
"""
from __future__ import annotations

import copy
import json
import os
import time
from typing import Any, Dict, Iterable, List, Optional

from src.identity import player_identity as PI
from src.identity import player_identity_io as IO


def first_record(jsonl: str) -> Optional[dict]:
    for rec in IO.iter_jsonl(jsonl):
        return rec
    return None


def video_fps(jsonl: str, video_path: Optional[str]) -> float:
    if video_path and os.path.exists(video_path):
        try:
            return IO.cap_fps(video_path)
        except Exception:                                                 # noqa: BLE001
            pass
    a = b = None
    for rec in IO.iter_jsonl(jsonl):
        if a is None:
            a = rec
        else:
            b = rec
            break
    if a and b and b.get("timestamp_seconds") and b["frame_index"] != a["frame_index"]:
        dt = float(b["timestamp_seconds"]) - float(a["timestamp_seconds"])
        if dt > 0:
            return (b["frame_index"] - a["frame_index"]) / dt
    return 30.0


IDENTITY_MODE_CHOICES = (PI.MODE_LEGACY, PI.MODE_CANDIDATE, PI.MODE_V5, PI.MODE_V51,
                         PI.MODE_V6, PI.MODE_V6P, PI.MODE_PERSISTENT)


def with_identity_mode(cfg: dict, mode: Optional[str]) -> dict:
    """`--identity-mode`: the configured player_identity section with only its `mode`
    replaced. None keeps the configuration as it is (the shipped default is legacy). V4 is
    `candidate`; it runs only when asked for, and a failure is reported, never replaced by
    legacy output (the resolution's `identity_version` says which version ran)."""
    if mode is None:
        return cfg
    if mode not in IDENTITY_MODE_CHOICES:
        raise ValueError(f"--identity-mode must be one of {IDENTITY_MODE_CHOICES}, got {mode!r}")
    section = cfg.get("player_identity")
    if section is None:
        import yaml
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__)))), "config", "player_identity.yaml")
        with open(path, encoding="utf-8") as handle:
            section = (yaml.safe_load(handle) or {}).get("player_identity") or {}
    out = dict(cfg)
    out["player_identity"] = dict(copy.deepcopy(section), mode=mode)
    return out


def resolve_jsonl(jsonl: str, video_path: Optional[str], identity_cfg: dict,
                  match_mode: Optional[str] = None) -> dict:
    rec = first_record(jsonl) or {}
    video_id = str(rec.get("video_id") or os.path.splitext(os.path.basename(jsonl))[0])
    fps = video_fps(jsonl, video_path)
    return IO.resolve(IO.iter_jsonl(jsonl), identity_cfg, video_id, fps,
                      video_path=video_path, match_mode=match_mode)


def persistent_player_records(jsonl: str, resolution: dict, analytics_cfg: dict) -> dict:
    """Analytics aggregated by persistent player. Returns {participants, others, stats}."""
    from src.components.player_performance import PlayerPerformanceAnalytics
    from src.schemas import perception_schema as S
    res = PI.Resolution(resolution)

    def key(frame, tid):
        return res.player_id(tid, frame, participants_only=False)

    cfg = dict(analytics_cfg)
    cfg["enabled"] = True
    # The published player records: an impossible step (homography flip, tracker jump,
    # off-court projection, > human sprint record) never becomes a speed or a distance.
    cfg["kinematic_validation"] = True
    ppa = PlayerPerformanceAnalytics(cfg, video_id=resolution["video_id"],
                                     fps=resolution["fps"], identity_resolver=key)
    t0 = time.perf_counter()
    for rec in IO.iter_jsonl(jsonl):
        ppa.observe(rec)
    recs = [S.validate_player_performance_record(r) for r in ppa.finalize()]
    parts = {p["player_id"] for p in res.participants()}
    part, other = [], []
    for r in recs:
        (part if r["identity"]["player_id"] in parts else other).append(r)
    order = {p["player_id"]: p.get("display_index") or 10 ** 6 for p in res.participants()}
    part.sort(key=lambda r: order.get(r["identity"]["player_id"], 10 ** 6))
    for r in part:
        r["identity"]["display_label"] = res.label(r["identity"]["player_id"])
        r["identity"]["identity_certainty"] = identity_certainty(resolution,
                                                                 r["identity"]["player_id"])
    return {"participants": part, "others": other,
            "stats": {"unassigned_observations": ppa.unassigned_observations,
                      "player_observations": ppa.player_observations,
                      "seconds": round(time.perf_counter() - t0, 3)}}


UNCERTAIN_STATES = (PI.IDENTITY_UNCERTAIN, PI.RECOVERY_PENDING, PI.IDENTITY_CONFLICT)


def identity_certainty(resolution: dict, player_id: str) -> dict:
    """
    How much of one persistent player's tracked time the identity layer is NOT sure of -
    interval frames (a V4 crossing it could not verify, a V5 post-cut confirmation still
    pending) and tracklets in an uncertain state - plus the camera cuts inside its span and
    how its cross-cut links were made. Frame spans, not observations: an estimate the AI
    Coach and the dashboard can quote, never a validated accuracy.
    """
    rows = [e for e in resolution.get("track_map") or [] if e.get("player_id") == player_id]
    total = uncertain = 0
    decisions: Dict[str, int] = {}
    first = last = None
    for e in rows:
        span = e["end_frame"] - e["start_frame"] + 1
        total += span
        first = e["start_frame"] if first is None else min(first, e["start_frame"])
        last = e["end_frame"] if last is None else max(last, e["end_frame"])
        if e.get("canonical_state") in UNCERTAIN_STATES:
            uncertain += span
            continue
        covered = set()
        for iv in e.get("intervals") or []:
            if iv.get("state") in UNCERTAIN_STATES:
                lo, hi = max(iv["start_frame"], e["start_frame"]), min(iv["end_frame"],
                                                                       e["end_frame"])
                covered.update(range(lo, hi + 1))
        uncertain += len(covered)
        d = (e.get("cross_cut") or {}).get("decision")
        if d:
            decisions[d] = decisions.get(d, 0) + 1
    cuts = [c for c in resolution.get("camera_cuts") or []
            if first is not None and first < c["frame"] <= last]
    share = round(uncertain / total, 4) if total else None
    return {
        "identity_version": resolution.get("identity_version"),
        "tracked_frames": total,
        "uncertain_frames": uncertain,
        "uncertain_share": share,
        "status": (None if share is None else "CONFIRMED_THROUGHOUT" if share < 0.05
                   else "PARTLY_UNCERTAIN"),
        "camera_cuts_in_span": len(cuts),
        "cross_cut_links": decisions or None,
        "identity_validated": False,
        "validation_note": "the identity layer has not been validated against "
                           "independently human-verified ground truth",
    }


def apply_to_analysis(analysis: dict, resolution: dict, aggregated: dict) -> dict:
    """Return a NEW analysis dict with persistent players; the per-track records are kept."""
    out = copy.deepcopy(analysis)
    if "track_players" not in out:
        out["track_players"] = out.get("players") or []
    out["players"] = aggregated["participants"]
    out["non_participant_identities"] = aggregated["others"]
    out["player_identity"] = resolution
    out["player_identity_summary"] = summary(resolution, aggregated)
    return out


def summary(resolution: dict, aggregated: Optional[dict] = None) -> dict:
    st = resolution["stats"]
    return {
        "schema": resolution["schema"],
        "raw_tracks": st["raw_tracks"],
        "tracklets": st["tracklets"],
        "tracks_split_for_purity": st["tracks_split_for_purity"],
        "stitched_tracklets": st["stitched_tracklets"],
        "background_tracklets": st["background_tracklets"],
        "uncertain_tracklets": st["uncertain_tracklets"],
        "unassigned_tracklets": st["unassigned_tracklets"],
        "identities": st["identities"],
        "participants": st["participants"],
        "match_mode": resolution["match_mode"]["used"],
        "player_count_status": resolution["player_count"]["status"],
        "player_count_reason": resolution["player_count"]["reason"],
        "signals": resolution["signals"],
        "mode": resolution.get("mode"),
        "identity_version": resolution.get("identity_version"),
        "validation_status": resolution.get("validation_status"),
        "kinematic_validation": "VALID_STEPS_ONLY",
        "unassigned_observations": (aggregated or {}).get("stats", {}).get(
            "unassigned_observations"),
        "timing_seconds": resolution["timing_seconds"],
    }


def resolve_analysis(analysis: dict, cfg: dict, match_mode: Optional[str] = None) -> dict:
    """The one call the analysis runner and the backfill script make."""
    from src.config_validation import (resolve_player_identity_config,
                                       resolve_player_performance_analytics_config)
    icfg = resolve_player_identity_config(cfg)
    if not icfg["enabled"]:
        return analysis
    jsonl = analysis.get("jsonl")
    if not jsonl or not os.path.exists(jsonl):
        raise FileNotFoundError(f"frame records not found: {jsonl!r}")
    t0 = time.perf_counter()
    resolution = resolve_jsonl(jsonl, analysis.get("video"), icfg, match_mode)
    acfg = resolve_player_performance_analytics_config(cfg)
    aggregated = persistent_player_records(jsonl, resolution, acfg)
    out = apply_to_analysis(analysis, resolution, aggregated)
    out["player_identity_summary"]["post_pass_seconds"] = round(time.perf_counter() - t0, 3)
    return out
