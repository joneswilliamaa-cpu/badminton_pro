"""
Tracking quality metrics derived from the event log — WITHOUT ground truth.

What this module deliberately does NOT do
    It does not compute MOTA, IDF1 or HOTA. Those require frame-by-frame ground-truth
    identities, which do not exist for this footage. Computing them against the
    tracker's own output would measure the tracker against itself and produce a
    meaningless number that looks authoritative. Every figure here is labelled by how it
    was obtained, and the ones that need a human say so.

What it does compute
    - counts of each logged event
    - track fragmentation: how many separate LOST episodes a track survived
    - possible ID switches: the heuristic signature, for a human to confirm or reject
    - track lifetime distribution, which exposes phantom tracks (very short) and
      identifies the stable player tracks (spanning most of the clip)
    - player-count stability against the expected 2 (singles) or 4 (doubles)

MOTA/IDF1/HOTA become computable the moment ground truth exists; make_gt_template()
writes the annotation skeleton for that.
"""
from __future__ import annotations

import collections
import json
from typing import Optional


def summarise(meta, records, events, expected_players: Optional[int] = None):
    ev = collections.Counter(e["event"] for e in events)

    lost_episodes = collections.Counter()
    for e in events:
        if e["event"] == "track_lost":
            lost_episodes[e["track_id"]] += 1
    recovered = collections.Counter()
    for e in events:
        if e["event"] == "track_recovered":
            recovered[e["track_id"]] += 1

    # lifetime and player status per track, straight from the per-frame records
    first_seen, last_seen, frames_seen = {}, {}, collections.Counter()
    as_player = collections.Counter()
    conf_sum = collections.Counter()
    for fr in records:
        for p in fr["players"]:
            tid = p["track_id"]
            first_seen.setdefault(tid, fr["frame_index"])
            last_seen[tid] = fr["frame_index"]
            frames_seen[tid] += 1
            conf_sum[tid] += p["confidence"]
            if p["is_player"]:
                as_player[tid] += 1

    n_proc = max(len(records), 1)
    tracks = []
    for tid in sorted(frames_seen):
        span = last_seen[tid] - first_seen[tid] + 1
        tracks.append({
            "track_id": int(tid),
            "first_frame": int(first_seen[tid]),
            "last_frame": int(last_seen[tid]),
            "frames_seen": int(frames_seen[tid]),
            "span_frames": int(span),
            "coverage_of_clip": round(frames_seen[tid] / n_proc, 4),
            "frames_as_player": int(as_player[tid]),
            "is_player_track": bool(as_player[tid] >= 0.5 * frames_seen[tid]),
            "mean_confidence": round(conf_sum[tid] / max(frames_seen[tid], 1), 4),
            "lost_episodes": int(lost_episodes[tid]),
            "recoveries": int(recovered[tid]),
        })

    player_tracks = [t for t in tracks if t["is_player_track"]]
    # MT/ML follow the MOT convention (>=80% / <=20% covered) but are computed against
    # CLIP LENGTH rather than a ground-truth trajectory, so they are named differently
    # to avoid being mistaken for the standard metric.
    mostly_tracked = [t for t in player_tracks if t["coverage_of_clip"] >= 0.80]
    mostly_lost = [t for t in player_tracks if t["coverage_of_clip"] <= 0.20]

    per_frame_players = [sum(1 for p in fr["players"] if p["is_player"])
                         for fr in records]
    counts = collections.Counter(per_frame_players)
    court_valid = sum(1 for fr in records if fr["court"]["valid"])

    switches = [e for e in events if e["event"] == "possible_id_switch"]

    out = {
        "method": "event-log derived, NO ground truth. MOTA/IDF1/HOTA not computed - "
                  "see module docstring.",
        "frames_processed": len(records),
        "court": {
            "valid_frames": int(court_valid),
            "valid_rate": round(court_valid / n_proc, 4),
        },
        "tracks": {
            "total_created": int(ev.get("track_created", 0)),
            "confirmed": int(ev.get("track_confirmed", 0)),
            "player_tracks": len(player_tracks),
            "non_player_tracks": len(tracks) - len(player_tracks),
            "clip_covering_player_tracks_ge80pct": len(mostly_tracked),
            "player_tracks_le20pct_coverage": len(mostly_lost),
        },
        "stability": {
            "possible_id_switches": len(switches),
            "possible_id_switch_detail": switches,
            "track_lost_events": int(ev.get("track_lost", 0)),
            "track_recovered_events": int(ev.get("track_recovered", 0)),
            "track_removed_events": int(ev.get("track_removed", 0)),
            "fragmentation_total_lost_episodes": int(sum(lost_episodes.values())),
            "fragmentation_per_player_track": {
                str(t["track_id"]): t["lost_episodes"] for t in player_tracks},
        },
        "player_count": {
            "expected": expected_players,
            "per_frame_distribution": {str(k): int(v)
                                       for k, v in sorted(counts.items())},
            "mean": round(sum(per_frame_players) / n_proc, 3),
            "frames_at_expected": (None if expected_players is None
                                   else int(counts.get(expected_players, 0))),
            "rate_at_expected": (None if expected_players is None
                                 else round(counts.get(expected_players, 0) / n_proc, 4)),
            "changes_logged": int(ev.get("player_count_changed", 0)),
        },
        "event_counts": {k: int(v) for k, v in sorted(ev.items())},
        "track_detail": tracks,
    }
    return out


def make_gt_template(records, path, every_n=15):
    """
    Write an annotation skeleton so MOTA/IDF1/HOTA become computable later.

    Sampling every_n frames rather than all of them: labelling 1800 frames by hand is
    not going to happen, and a uniformly sampled subset supports ID-switch counting,
    which is the metric that actually matters here.
    """
    rows = []
    for fr in records[::every_n]:
        rows.append({
            "frame_index": fr["frame_index"],
            "timestamp_sec": fr["timestamp_sec"],
            "predicted": [{"track_id": p["track_id"],
                           "bbox_xyxy": p["bbox_xyxy"],
                           "is_player": p["is_player"]}
                          for p in fr["players"] if p["is_player"]],
            "ground_truth": [],          # fill: [{"player_id": 1, "bbox_xyxy": [...]}]
        })
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"instructions":
                   "For each frame add ground_truth entries with a STABLE player_id. "
                   "Then MOTA/IDF1/ID-switches can be computed against 'predicted'.",
                   "frames": rows}, f, indent=1)
    return len(rows)
