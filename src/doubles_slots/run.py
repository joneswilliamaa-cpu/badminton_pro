"""
The doubles slot layer over a stored analysis's frame records (`doubles_slots/1`).

    resolve(jsonl, analytics_cfg) -> document     two passes over the records, no model run
    load_or_resolve(analysis, analytics_cfg, out_dir) -> document   cached by the records' identity

Pass 1 assigns detections to the four slots (assign), debounces roles (roles) and measures the
tracking (validate); every rejected detection is counted by reason and by tracker id, with
samples. Pass 2 aggregates movement, speed, coverage and duration per SLOT with the project's own
PlayerPerformanceAnalytics, kinematic validation on (as the persistent-player records are): the
resolver maps (frame, tracker id) to the slot that held that id on that frame, so an id that was
rejected, a third player in a half or a passer-by contributes to nobody, and a slot handover is
an identity transition the validator never turns into a step.

The document is persisted beside the analyses, never inside them: outputs/doubles_slots/<id>.json.
"""
from __future__ import annotations

import collections
import hashlib
import json
import os
import time
from typing import Any, Dict, Optional

from src.doubles_slots.assign import ALL_SLOTS, COURT_INVALID, HELD_BLIND, SlotAssigner
from src.doubles_slots.roles import RoleTracker
from src.doubles_slots.validate import SlotValidator

SCHEMA = "doubles_slots/1"
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT_DIR = os.path.join(ROOT, "outputs", "doubles_slots")
LABELS = {"near": "Near 1", "near2": "Near 2", "far": "Far 1", "far2": "Far 2"}
SIDE = {"near": "NEAR", "near2": "NEAR", "far": "FAR", "far2": "FAR"}
# The analytics player key of each slot. NOT "P<n>": the persistent identity layer numbers its
# players P1, P2, ... in the same analysis, and a slot is not one of them (a name typed for P2,
# or a P-number quoted by the coach, must never land on a slot).
PLAYER_KEYS = {"near": "D1", "near2": "D2", "far": "D3", "far2": "D4"}
SLOT_OF_KEY = {v: k for k, v in PLAYER_KEYS.items()}
REJECTION_SAMPLES = 200


def _code_digest() -> str:
    """The layer's own sources: a cached document made by different code is not reused."""
    h = hashlib.sha256()
    here = os.path.dirname(os.path.abspath(__file__))
    for name in sorted(os.listdir(here)):
        if name.endswith(".py"):
            with open(os.path.join(here, name), "rb") as fh:
                h.update(name.encode() + b"\0" + fh.read())
    return h.hexdigest()[:16]


CODE_DIGEST = _code_digest()


def _iter(jsonl: str):
    with open(jsonl, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                yield json.loads(line)


def records_key(jsonl: str) -> dict:
    st = os.stat(jsonl)
    h = hashlib.sha256()
    with open(jsonl, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return {"path": os.path.abspath(jsonl), "bytes": st.st_size, "sha256": h.hexdigest()}


def _segments(timeline: Dict[str, list]) -> Dict[str, list]:
    """Run-length (tid, start, end, frames) per slot from its (frame, tid) list."""
    out = {}
    for s, rows in timeline.items():
        segs = []
        for f, tid in rows:
            if segs and segs[-1]["tid"] == tid:
                segs[-1]["end_frame"] = f
                segs[-1]["frames"] += 1
            else:
                segs.append({"tid": tid, "start_frame": f, "end_frame": f, "frames": 1})
        out[s] = segs
    return out


def _certainty(rows: list, segs: list, cuts: list, quality: dict) -> dict:
    """How much of a slot's time may belong to a different physical player: everything outside
    its largest run between COLD_FILL handovers (a teleport also opens a new run)."""
    breaks = sorted(set(quality["uncertain_from_frames"]))
    total = len(rows)
    runs, cur, bi = [], 0, 0
    for f, _tid in rows:
        while bi < len(breaks) and breaks[bi] <= f:
            runs.append(cur)
            cur, bi = 0, bi + 1
        cur += 1
    runs.append(cur)
    biggest = max(runs) if runs else 0
    uncertain = total - biggest
    share = round(uncertain / total, 4) if total else None
    first = segs[0]["start_frame"] if segs else None
    last = segs[-1]["end_frame"] if segs else None
    return {
        "identity_version": SCHEMA,
        "tracked_frames": total,
        "uncertain_frames": uncertain,
        "uncertain_share": share,
        "status": (None if share is None else "CONFIRMED_THROUGHOUT" if share < 0.05
                   else "PARTLY_UNCERTAIN"),
        "slot_identity_status": quality["identity_status"],
        "uncertain_from_frames": breaks,
        "camera_cuts_in_span": len([c for c in cuts if first is not None and first < c <= last]),
        "cross_cut_links": None,
        "identity_validated": False,
        "validation_note": ("a doubles slot is a persistence tag over tracker ids, not a "
                            "verified person; no doubles identity ground truth exists"),
    }


def resolve(jsonl: str, analytics_cfg: dict, video_id: Optional[str] = None,
            fps: Optional[float] = None) -> Dict[str, Any]:
    from src.components.player_performance import PlayerPerformanceAnalytics
    from src.schemas import perception_schema as S
    t0 = time.perf_counter()
    A, R, V = SlotAssigner(), RoleTracker(), SlotValidator()
    slot_of: Dict[tuple, str] = {}
    timeline: Dict[str, list] = {s: [] for s in ALL_SLOTS}
    track_runs: Dict[int, list] = collections.defaultdict(list)   # tid -> [slot|None, start, end]
    first = second = None
    cuts, prev_shot = [], None
    detections_total = 0
    for rec in _iter(jsonl):
        f = int(rec["frame_index"])
        if first is None:
            first = rec
        elif second is None:
            second = rec
        shot = (rec.get("shot") or {}).get("shot_id")
        if prev_shot is not None and shot is not None and shot != prev_shot:
            cuts.append(f)
        prev_shot = shot if shot is not None else prev_shot
        detections_total += len(rec.get("players") or [])
        blind = not bool((rec.get("court") or {}).get("valid"))
        assigned = A.observe(rec)
        pos_of = {p.get("local_track_id"): (p.get("court_position") or {})
                  for p in rec.get("players") or []}
        positions = {}
        for s, (tid, method) in assigned.items():
            slot_of[(f, tid)] = PLAYER_KEYS[s]
            timeline[s].append((f, tid))
            if method != HELD_BLIND:
                cp = pos_of.get(tid) or {}
                positions[s] = (float(cp["x"]), float(cp["y"]))
        for tid in pos_of:
            if not isinstance(tid, int) or isinstance(tid, bool):
                continue
            k = slot_of.get((f, tid))
            runs = track_runs[tid]
            if runs and runs[-1][0] == k:
                runs[-1][2] = f
            else:
                runs.append([k, f, f])
        R.update(positions)
        V.update(f, blind, assigned, positions)
    if first is None:
        raise ValueError(f"no frame records in {jsonl!r}")
    video_id = str(video_id or first.get("video_id")
                   or os.path.splitext(os.path.basename(jsonl))[0])
    if fps is None:
        fps = 30.0
        if second and second.get("timestamp_seconds") and \
                second["frame_index"] != first["frame_index"]:
            dt = float(second["timestamp_seconds"]) - float(first["timestamp_seconds"] or 0)
            if dt > 0:
                fps = (second["frame_index"] - first["frame_index"]) / dt

    quality = V.summary(A.events)
    roles = R.summary()
    segs = _segments(timeline)

    # ---- pass 2: the project's analytics, per slot
    cfg = dict(analytics_cfg)
    cfg["enabled"] = True
    cfg["kinematic_validation"] = True
    ppa = PlayerPerformanceAnalytics(cfg, video_id=video_id, fps=fps,
                                     identity_resolver=lambda fi, tid: slot_of.get((fi, tid)))
    for rec in _iter(jsonl):
        ppa.observe(rec)
    recs = [S.validate_player_performance_record(r) for r in ppa.finalize()]
    order = {PLAYER_KEYS[s]: i for i, s in enumerate(ALL_SLOTS)}
    recs.sort(key=lambda r: order.get(r["identity"].get("player_id"), 99))
    for r in recs:
        s = SLOT_OF_KEY[r["identity"]["player_id"]]
        q = quality["slots"][s]
        r["identity"]["display_label"] = LABELS[s]
        r["identity"]["identity_certainty"] = _certainty(timeline[s], segs[s], cuts, q)
        r["identity"]["doubles_slot"] = {
            "slot": s, "side": SIDE[s], "track_ids": sorted({g["tid"] for g in segs[s]}),
            "usual_role": roles["slots"][s]["usual_role"],
            "front_share": roles["slots"][s]["front_share"],
            "back_share": roles["slots"][s]["back_share"],
            "tracking_confidence": q["tracking_confidence"],
            "data_coverage": q["recall"],
            "identity_status": q["identity_status"],
        }

    rej = A.rejected
    by_reason = collections.Counter(r["reason"] for r in rej)
    by_tid: Dict[str, Dict[str, int]] = collections.defaultdict(dict)
    for (tid, reason), n in collections.Counter((r["tid"], r["reason"]) for r in rej).items():
        by_tid[str(tid)][reason] = n
    held = sum(len(rows) for rows in timeline.values())
    # (track, frames) -> slot key, as non-overlapping runs per track: a run ends where the
    # track is seen but holds no slot (rejected) or holds another one
    track_segments = sorted(
        ({"track_id": tid, "player_id": k, "start_frame": a, "end_frame": b}
         for tid, runs in track_runs.items() for k, a, b in runs if k is not None),
        key=lambda m: (m["track_id"], m["start_frame"]))
    return {
        "schema": SCHEMA,
        "code_digest": CODE_DIGEST,
        "video_id": video_id,
        "fps": round(float(fps), 4),
        "records": records_key(jsonl),
        "frames": quality["frames"],
        "camera_cuts": cuts,
        "slots": list(ALL_SLOTS),
        "labels": LABELS,
        "player_keys": PLAYER_KEYS,
        "player_records": recs,
        "segments": segs,
        "track_segments": track_segments,
        "events": A.events,
        "quality": quality,
        "roles": roles,
        "detections": {
            "total": detections_total,
            "assigned": held,
            "rejected": len(rej),
            "rejected_by_reason": dict(by_reason),
            "rejected_by_track": dict(by_tid),
            "rejected_samples": rej[:REJECTION_SAMPLES],
            "note": (f"{COURT_INVALID} rejections are detections on frames whose court fit is "
                     "invalid that no slot holder accounts for; a holder on such a frame keeps "
                     "its slot without a position (HELD_BLIND)"),
        },
        "analytics": {"unassigned_observations": ppa.unassigned_observations,
                      "player_observations": ppa.player_observations,
                      # the analytics never raises: a failed frame is counted here instead
                      "failed_frames": ppa.failures},
        "seconds": round(time.perf_counter() - t0, 3),
    }


def cache_path(session_id: str, out_dir: Optional[str] = None) -> str:
    return os.path.join(out_dir or OUT_DIR, f"{session_id}.json")


def load_or_resolve(analysis: dict, analytics_cfg_fn, out_dir: Optional[str] = None
                    ) -> Dict[str, Any]:
    """The cached document when it was made from these exact frame records by this exact code;
    otherwise resolve and persist. `analytics_cfg_fn()` is only called when resolving."""
    jsonl = analysis.get("jsonl")
    if not jsonl or not os.path.exists(jsonl):
        raise FileNotFoundError(f"frame records not found: {jsonl!r}")
    p = cache_path(str(analysis.get("session_id") or os.path.basename(jsonl)), out_dir)
    key = records_key(jsonl)
    if os.path.exists(p):
        try:
            with open(p, encoding="utf-8") as fh:
                doc = json.load(fh)
            if doc.get("schema") == SCHEMA and doc.get("records") == key \
                    and doc.get("code_digest") == CODE_DIGEST:
                return doc
        except (OSError, ValueError):
            pass
    doc = resolve(jsonl, analytics_cfg_fn())
    os.makedirs(os.path.dirname(p), exist_ok=True)
    # one temp name per process: two dashboards (or a test run) may list the same analysis
    tmp = f"{p}.{os.getpid()}.part"
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(doc, fh, indent=1, default=str)
        os.replace(tmp, p)
    except OSError:
        # another process won the race to the same document; the computed one is still valid
        if os.path.exists(tmp):
            os.remove(tmp)
    return doc
