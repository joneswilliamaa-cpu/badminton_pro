"""
The benchmark manifest: exactly which tracker segments reviewers annotate. Built from TRACKER
output only, frozen (sha256) before any annotation, immutable afterwards (brief sections 7, 19).

What is read from a perception record, and nothing else:
    frame_index, timestamp_seconds, shot.shot_id            (camera shots)
    players[].local_track_id, .bbox                          (the tracker box)
    players[].provenance + frames_since_real_detection       (a REAL box: detected / recovered;
                                                              Kalman-predicted boxes are dropped)
    players[].pose.keypoints  -> one boolean, "back to camera", used only to choose the
                                 JERSEY_VISIBLE frame and then discarded
Every player entry also carries the in-pipeline identity (`identity`, `global_player_id`,
`is_player`, `court_half`, ...). None of it is read, and `assert_blind` refuses a manifest in
which any such field appears.

Tracker segment = one raw track id within one camera shot, split again where the track has no
real box for more than `max_gap_frames`. Camera shots are bounded by the perception record's shot
changes UNION the pixel cuts of cuts.py (the stored shot ids can be constant over a whole
compilation). No identity layer is involved, so building the manifest of the final-test clip
runs no identity layer on it.
"""
from __future__ import annotations

import bisect
import io
import json
import os
import re
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from src.identity_gt import schema as S

BUILD_DEFAULTS: Dict[str, Any] = {
    "min_observations": 15,         # real boxes; shorter pieces are listed as excluded
    "max_gap_frames": 60,           # a longer gap without a real box starts a new segment
    "pixel_cuts": True,             # also detect camera cuts from the pixels (cuts.py)
    "pixel_cut_floor": 5.0,
    "pixel_cut_ratio": 4.0,
    "post_cut_settle_s": 0.5,       # POST_CUT skips the first half second after a cut
    "context_s": 2.0,               # frames this far outside the segment may be viewed
    "back_keypoint_min": 0.5,       # shoulders + hips at least this confident ...
    "face_keypoint_max": 0.3,       # ... and nose + eyes below this: back to camera
}

ROLE_ORDER: Tuple[str, ...] = ("BEGINNING", "MIDDLE", "END", "HIGH_QUALITY",
                               "JERSEY_VISIBLE", "POST_CUT")

SELECTION_RULES: Dict[str, str] = {
    "BEGINNING": "first real tracker box of the segment",
    "MIDDLE": "the middle real box (index n // 2 in frame order)",
    "END": "last real tracker box of the segment",
    "HIGH_QUALITY": "largest box not touching the image border (ties: earliest frame)",
    "JERSEY_VISIBLE": ("largest box where the pose model sees both shoulders and both hips "
                       "confidently and neither the nose nor the eyes (back to camera); "
                       "absent when no such box exists"),
    "POST_CUT": ("when the segment begins in a shot that starts with a camera cut: the first "
                 "real box at least post_cut_settle_s after the cut"),
}
MODEL_ASSISTED_DISCLOSURE = (
    "Frame CHOICE is model-assisted: boxes come from the detector/tracker, JERSEY_VISIBLE uses "
    "pose keypoint confidences, and HIGH_QUALITY uses box size. These decide only which frames "
    "are shown. No score, keypoint, confidence or identity value is stored in the manifest or "
    "shown to a reviewer; the label is the reviewer's.")

# Field names that must never appear anywhere in a manifest (identity or model output).
FORBIDDEN_KEYS = frozenset({
    "identity", "global_player_id", "stable_player_id", "player_id", "player_identity",
    "is_player", "court_half", "court_position", "confidence", "pose", "keypoints",
    "purity", "purity_score", "reid", "jersey", "jersey_number", "ocr", "score",
    "prediction", "predicted", "identity_state", "canonical_state", "display_index",
    "association_confidence", "track_map", "gallery"})

_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,95}$")
_COCO = {"nose": 0, "l_eye": 1, "r_eye": 2, "l_shoulder": 5, "r_shoulder": 6,
         "l_hip": 11, "r_hip": 12}


def check_name(value: str, what: str) -> str:
    if not isinstance(value, str) or not _NAME_RE.match(value):
        raise S.ValidationError(f"{what} {value!r} must match {_NAME_RE.pattern}")
    return value


# ---------------------------------------------------------------------------- reading
def _back_facing(pose: Any, params: Dict[str, Any]) -> bool:
    kps = (pose or {}).get("keypoints") if isinstance(pose, dict) else None
    if not kps or len(kps) < 13:
        return False

    def c(i):
        k = kps[i]
        return float((k or {}).get("confidence") or 0.0) if isinstance(k, dict) else 0.0

    body = all(c(_COCO[k]) >= params["back_keypoint_min"]
               for k in ("l_shoulder", "r_shoulder", "l_hip", "r_hip"))
    face = max(c(_COCO[k]) for k in ("nose", "l_eye", "r_eye"))
    return body and face < params["face_keypoint_max"]


def _is_real(p: Dict[str, Any]) -> bool:
    return (p.get("frames_since_real_detection") == 0
            and p.get("provenance") in ("detected", "recovered")
            and isinstance(p.get("bbox"), (list, tuple)) and len(p["bbox"]) == 4)


def iter_records(path: str) -> Iterable[Dict[str, Any]]:
    with io.open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                yield json.loads(line)


def read_tracker(records: Iterable[Dict[str, Any]], params: Dict[str, Any]) -> Dict[str, Any]:
    """Tracker-only view of a perception run: real boxes per track, shots, timestamps."""
    obs: Dict[int, List[Dict[str, Any]]] = {}
    shot_of: Dict[int, Any] = {}
    ts_of: Dict[int, float] = {}
    first = last = None
    for r in records:
        f = int(r["frame_index"])
        first = f if first is None else min(first, f)
        last = f if last is None else max(last, f)
        shot_of[f] = (r.get("shot") or {}).get("shot_id")
        if r.get("timestamp_seconds") is not None:
            ts_of[f] = float(r["timestamp_seconds"])
        for p in r.get("players") or []:
            tid = p.get("local_track_id")
            if tid is None or not _is_real(p):
                continue
            x1, y1, x2, y2 = [float(v) for v in p["bbox"]]
            obs.setdefault(int(tid), []).append({
                "frame": f, "bbox": [int(round(x1)), int(round(y1)), int(round(x2)),
                                     int(round(y2))],
                "back": _back_facing(p.get("pose"), params)})
    frames = sorted(shot_of)
    cuts = [f for prev, f in zip(frames, frames[1:]) if shot_of[f] != shot_of[prev]]
    for v in obs.values():
        v.sort(key=lambda o: o["frame"])
    return {"observations": obs, "shot_of": shot_of, "ts_of": ts_of, "cuts": cuts,
            "first_frame": first, "last_frame": last}


def shot_index(cuts: Sequence[int], frame: int) -> int:
    """Which shot a frame is in: the number of cuts at or before it."""
    return bisect.bisect_right(cuts, frame)


def segment_tracks(tracker: Dict[str, Any], params: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Split each raw track at camera cuts (tracker["cuts"]) and at gaps; number pieces per
    track in frame order. Ids are zero-padded so string order is stable."""
    out = []
    cuts = tracker["cuts"]
    for tid in sorted(tracker["observations"]):
        pieces: List[List[Dict[str, Any]]] = []
        cur: List[Dict[str, Any]] = []
        for o in tracker["observations"][tid]:
            if cur and (shot_index(cuts, o["frame"]) != shot_index(cuts, cur[-1]["frame"])
                        or o["frame"] - cur[-1]["frame"] > params["max_gap_frames"]):
                pieces.append(cur)
                cur = []
            cur.append(o)
        if cur:
            pieces.append(cur)
        for k, piece in enumerate(pieces):
            out.append({"track_id": tid, "track_segment_id": f"T{tid:04d}.S{k:03d}",
                        "shot_id": shot_index(cuts, piece[0]["frame"]), "obs": piece})
    return out


def _touches_border(b: Sequence[int], size: Optional[Tuple[int, int]]) -> bool:
    if not size:
        return False
    w, h = size
    return b[0] <= 1 or b[1] <= 1 or b[2] >= w - 2 or b[3] >= h - 2


def representative_frames(obs: Sequence[Dict[str, Any]], fps: float,
                          frame_size: Optional[Tuple[int, int]],
                          cut_frame: Optional[int], params: Dict[str, Any]
                          ) -> List[Dict[str, Any]]:
    """Deterministic: the same observations always give the same frames, in frame order."""
    def area(o):
        b = o["bbox"]
        return (b[2] - b[0]) * (b[3] - b[1])

    picks: List[Tuple[str, Dict[str, Any]]] = [
        ("BEGINNING", obs[0]), ("MIDDLE", obs[len(obs) // 2]), ("END", obs[-1])]
    clean = [o for o in obs if not _touches_border(o["bbox"], frame_size)] or list(obs)
    picks.append(("HIGH_QUALITY", max(clean, key=lambda o: (area(o), -o["frame"]))))
    back = [o for o in obs if o.get("back")]
    if back:
        picks.append(("JERSEY_VISIBLE", max(back, key=lambda o: (area(o), -o["frame"]))))
    if cut_frame is not None:
        settle = cut_frame + int(round(params["post_cut_settle_s"] * fps))
        after = [o for o in obs if o["frame"] >= settle]
        picks.append(("POST_CUT", after[0] if after else obs[0]))
    # Only the SAME frame merges: a reason must be true of the frame it is attached to (merging
    # a nearby back-to-camera frame into BEGINNING would label a face-on frame JERSEY_VISIBLE).
    chosen: Dict[int, Dict[str, Any]] = {}
    for role, o in sorted(picks, key=lambda p: ROLE_ORDER.index(p[0])):
        if o["frame"] in chosen:
            chosen[o["frame"]]["reasons"].append(role)
        else:
            chosen[o["frame"]] = {"frame": o["frame"], "bbox": list(o["bbox"]),
                                  "reasons": [role]}
    return [chosen[f] for f in sorted(chosen)]


def _evenly_spaced(items: List[Dict[str, Any]], n: Optional[int]) -> List[Dict[str, Any]]:
    if not n or n >= len(items):
        return items
    if n == 1:
        return [items[0]]
    idx = sorted({int(round(i * (len(items) - 1) / (n - 1))) for i in range(n)})
    return [items[i] for i in idx]


# ----------------------------------------------------------------------------- building
def build_video(spec: Dict[str, Any], params: Dict[str, Any], decode: bool = True
                ) -> Dict[str, Any]:
    """One manifest video entry. `spec`: video_id, perception_jsonl, video_path,
    player_label_count, player_label_basis, optional max_items, frame_size, fps."""
    video_id = check_name(spec["video_id"], "video_id")
    count = int(spec["player_label_count"])
    S.player_labels(count)                                          # validates the range
    tracker = read_tracker(iter_records(spec["perception_jsonl"]), params)
    fsrc = None
    frame_size = tuple(spec["frame_size"]) if spec.get("frame_size") else None
    fps = spec.get("fps")
    if decode:
        from src.identity_gt import frames as FR
        fsrc = FR.FrameSource(spec["video_path"])
        info = fsrc.info()
        frame_size = frame_size or (info["width"], info["height"])
        fps = fps or info["fps"]
    if not fps:
        raise S.ValidationError(f"{video_id}: fps unknown (no video decode and no fps given)")
    fps = float(fps)
    ts_of = tracker["ts_of"]

    def ts(f: int) -> float:
        return round(ts_of[f], 3) if f in ts_of else round(f / fps, 3)

    perception_cuts = list(tracker["cuts"])
    pixel_cuts: List[int] = []
    if decode and params.get("pixel_cuts"):
        from src.identity_gt import cuts as CU
        pixel_cuts = CU.scene_cuts(
            CU.thumbnail_diffs(spec["video_path"], tracker["first_frame"],
                               tracker["last_frame"]),
            fps, floor=params["pixel_cut_floor"], ratio=params["pixel_cut_ratio"])
    cuts = sorted(set(perception_cuts) | set(pixel_cuts))
    tracker["cuts"] = cuts
    segments = segment_tracks(tracker, params)
    kept, excluded = [], {"segments": 0, "observations": 0}
    for seg in segments:
        if len(seg["obs"]) < params["min_observations"]:
            excluded["segments"] += 1
            excluded["observations"] += len(seg["obs"])
            continue
        kept.append(seg)
    kept.sort(key=lambda s: (s["obs"][0]["frame"], s["track_id"], s["track_segment_id"]))
    selected = _evenly_spaced(kept, spec.get("max_items"))
    items = []
    for seg in selected:
        obs = seg["obs"]
        start, end = obs[0]["frame"], obs[-1]["frame"]
        # the cut that opened the shot this segment begins in (none in the span's first shot)
        cut_frame = cuts[seg["shot_id"] - 1] if seg["shot_id"] > 0 else None
        rep = representative_frames(obs, fps, frame_size, cut_frame, params)
        for r in rep:
            r["timestamp_s"] = ts(r["frame"])
            r["image_sha256"] = None
        items.append({
            "item_id": f"{video_id}:{seg['track_segment_id']}",
            "track_segment_id": seg["track_segment_id"], "track_id": seg["track_id"],
            "shot_id": seg["shot_id"], "frame_start": start, "frame_end": end,
            "time_start_s": ts(start), "time_end_s": ts(end),
            "observation_count": len(obs),
            "observations": [[o["frame"]] + o["bbox"] for o in obs],
            "starts_after_cut": cut_frame is not None, "cut_frame": cut_frame,
            "representative_frames": rep})
    if fsrc is not None:
        for it in items:
            for r in it["representative_frames"]:
                img = fsrc.read(r["frame"])
                from src.identity_gt import frames as FR
                r["image_sha256"] = FR.frame_sha256(img) if img is not None else None
                if img is None:
                    r["decode_failed"] = True
        fsrc.close()
    entry = {
        "video_id": video_id,
        "video_sha256": spec.get("video_sha256") or (S.sha256_file(spec["video_path"])
                                                     if decode else None),
        "video_path": os.path.abspath(spec["video_path"]) if spec.get("video_path") else None,
        "perception_sha256": S.sha256_file(spec["perception_jsonl"]),
        "fps": fps, "frame_size": list(frame_size) if frame_size else None,
        "span": {"first_frame": tracker["first_frame"], "last_frame": tracker["last_frame"],
                 "start_s": ts(tracker["first_frame"]), "end_s": ts(tracker["last_frame"])},
        "camera_cuts": cuts,
        "camera_cuts_from": {"perception_shot_ids": perception_cuts,
                             "pixel_thumbnail_spikes": pixel_cuts},
        "player_label_count": count,
        "player_label_basis": spec.get("player_label_basis") or "",
        "item_selection": ("all tracker segments with >= min_observations real boxes"
                           if not spec.get("max_items") else
                           f"{len(items)} of {len(kept)} eligible segments, evenly spaced in "
                           f"frame order"),
        "eligible_segments": len(kept),
        "excluded_short_segments": excluded,
        "items": items,
    }
    return entry


def build_manifest(benchmark_version: str, dataset_version: str,
                   videos: Sequence[Dict[str, Any]], params: Optional[Dict[str, Any]] = None,
                   decode: bool = True, created_at: Optional[str] = None,
                   purpose: str = "") -> Dict[str, Any]:
    check_name(benchmark_version, "benchmark_version")
    check_name(dataset_version, "dataset_version")
    p = dict(BUILD_DEFAULTS, **(params or {}))
    entries = [build_video(v, p, decode=decode) for v in videos]
    entries.sort(key=lambda e: e["video_id"])
    if len({e["video_id"] for e in entries}) != len(entries):
        raise S.ValidationError("video_id values must be unique in one manifest")
    m = {
        "schema": S.MANIFEST_SCHEMA,
        "benchmark_version": benchmark_version,
        "dataset_version": dataset_version,
        "annotation_version": S.ANNOTATION_VERSION,
        "purpose": purpose,
        "created_at": created_at or _now(),
        "build_parameters": p,
        "ordering": "videos by video_id; items by (frame_start, track_id, track_segment_id)",
        "selection_rules": SELECTION_RULES,
        "model_assisted_selection": MODEL_ASSISTED_DISCLOSURE,
        "vocabulary_note": ("PLAYER_1..PLAYER_<player_label_count>, UNKNOWN, OFF_COURT, "
                            "TRANSITION; uncertainty CONFIDENT | UNSURE"),
        "videos": entries,
    }
    assert_blind(m)
    return m


def _now() -> str:
    import datetime
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def assert_blind(obj: Any, path: str = "manifest") -> None:
    """Refuse a manifest that carries any identity or model-output field."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in FORBIDDEN_KEYS:
                raise S.IntegrityError(f"{path}.{k}: identity/model field in a blind manifest")
            assert_blind(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            assert_blind(v, f"{path}[{i}]")


# ------------------------------------------------------------------------------ freezing
def manifest_sha256(m: Dict[str, Any]) -> str:
    return S.sha256_obj(m)


def manifest_dir(root: str, benchmark_version: str) -> str:
    return os.path.join(root, "manifests", check_name(benchmark_version, "benchmark_version"))


def freeze_manifest(m: Dict[str, Any], root: str) -> Dict[str, str]:
    """Write manifests/<benchmark_version>/manifest.json once. Re-freezing identical content is
    a no-op; different content under the same version is refused (make a new version)."""
    assert_blind(m)
    sha = manifest_sha256(m)
    d = manifest_dir(root, m["benchmark_version"])
    path = os.path.join(d, "manifest.json")
    if os.path.exists(path):
        old = load_manifest(path)
        if manifest_sha256(old) != sha:
            raise S.Conflict(f"benchmark {m['benchmark_version']} is already frozen with "
                             f"different content; freeze a new benchmark_version instead")
        return {"path": path, "manifest_sha256": sha, "status": "ALREADY_FROZEN_IDENTICAL"}
    os.makedirs(d, exist_ok=True)
    tmp = path + ".tmp"
    with io.open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(m, fh, indent=1, sort_keys=True, ensure_ascii=False)
    os.replace(tmp, path)
    with io.open(os.path.join(d, "manifest.sha256"), "w", encoding="utf-8",
                 newline="\n") as fh:
        fh.write(f"{sha}  manifest.json (sha256 of the canonical JSON content)\n")
    return {"path": path, "manifest_sha256": sha, "status": "FROZEN"}


def load_manifest(path: str, expected_sha256: Optional[str] = None) -> Dict[str, Any]:
    with io.open(path, encoding="utf-8") as fh:
        m = json.load(fh)
    if expected_sha256 is not None and manifest_sha256(m) != expected_sha256:
        raise S.IntegrityError(f"manifest {path} does not match its frozen sha256: it was "
                               f"modified after freezing")
    return m


def video_entry(m: Dict[str, Any], video_id: str) -> Dict[str, Any]:
    for v in m["videos"]:
        if v["video_id"] == video_id:
            return v
    raise S.NotFound(f"video {video_id!r} is not in the manifest")
