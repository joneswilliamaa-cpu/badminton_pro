"""
The project's stored perception outputs, read-only: `<analysis_dir>/<session>.json` (summary)
and `<session>.jsonl` (one record per frame). Only fields actually present in those files are
read; nothing is assumed, repaired or fabricated.

Per frame: players (tracker id, box, provenance, 17-point pose with per-point confidence),
shuttle box, the camera shot's court validity. AI contact events
(`experimental_analytics.contact_event`, one per event id) become UNVERIFIED suggestions; the
records themselves say they are not confirmed contacts.

The records' `video_id` can contain player names. It is never returned, shown or stored.
"""
from __future__ import annotations

import collections
import glob
import json
import math
import os
from typing import Any, Dict, List, Optional, Sequence, Tuple

PROVENANCE = ("detected", "recovered", "predicted")
N_KEYPOINTS = 17
COCO_NAMES = ("nose", "left_eye", "right_eye", "left_ear", "right_ear", "left_shoulder",
              "right_shoulder", "left_elbow", "right_elbow", "left_wrist", "right_wrist",
              "left_hip", "right_hip", "left_knee", "right_knee", "left_ankle", "right_ankle")
AI_CONTACT_EVENT = "AI_CONTACT_EVENT"


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _box(v) -> Optional[List[float]]:
    if isinstance(v, (list, tuple)) and len(v) == 4 and all(_num(x) for x in v) and \
            v[2] > v[0] and v[3] > v[1]:
        return [float(x) for x in v]
    return None


# ------------------------------------------------------------------ discovery
def find_analyses(analysis_dir: str) -> List[Dict[str, Any]]:
    """Every `<session>.jsonl` with its summary, if any. Paths are returned for opening only."""
    out = []
    for jl in sorted(glob.glob(os.path.join(analysis_dir, "*.jsonl"))):
        session = os.path.splitext(os.path.basename(jl))[0]
        summary = os.path.join(analysis_dir, session + ".json")
        doc = None
        if os.path.isfile(summary):
            try:
                with open(summary, encoding="utf-8") as fh:
                    doc = json.load(fh)
            except (OSError, ValueError):
                doc = None
        video = (doc or {}).get("video") if isinstance(doc, dict) else None
        out.append({"session": session, "jsonl": jl,
                    "summary": summary if os.path.isfile(summary) else None,
                    "video_path": video if isinstance(video, str) else None,
                    "video_exists": isinstance(video, str) and os.path.isfile(video),
                    "frames": (doc or {}).get("frames") if isinstance(doc, dict) else None})
    return out


# ------------------------------------------------------------------ one record
def clean_record(rec: Any) -> Tuple[Optional[Dict[str, Any]], List[str]]:
    """The parts of one frame record the app uses, validated, and every problem found. Invalid
    parts are left out, never corrected."""
    if not isinstance(rec, dict):
        return None, ["RECORD_NOT_AN_OBJECT"]
    probs = []
    f = rec.get("frame_index")
    if not _int(f) or f < 0:
        return None, ["FRAME_INDEX_INVALID"]
    t = rec.get("timestamp_seconds")
    if t is None:
        probs.append("TIMESTAMP_MISSING")
        t = None
    elif not _num(t) or t < 0:
        probs.append("TIMESTAMP_INVALID")
        t = None
    players = []
    raw_players = rec.get("players")
    if raw_players is not None and not isinstance(raw_players, list):
        probs.append("PLAYERS_NOT_A_LIST")
        raw_players = []
    for p in raw_players or []:
        if not isinstance(p, dict):
            probs.append("PLAYER_NOT_AN_OBJECT")
            continue
        box = _box(p.get("bbox"))
        if box is None:
            probs.append("PLAYER_BOX_INVALID")
            continue
        tid = p.get("local_track_id")
        if not _int(tid):
            probs.append("PLAYER_WITHOUT_TRACK_ID")
            tid = None
        prov = p.get("provenance")
        if prov not in PROVENANCE:
            probs.append("PLAYER_PROVENANCE_UNKNOWN")
            prov = None
        pose = p.get("pose") if isinstance(p.get("pose"), dict) else {}
        kps = pose.get("keypoints")
        keypoints = None
        if isinstance(kps, list) and len(kps) == N_KEYPOINTS and all(
                isinstance(k, dict) and _num(k.get("x")) and _num(k.get("y"))
                and _num(k.get("confidence")) for k in kps):
            keypoints = [(float(k["x"]), float(k["y"]), float(k["confidence"])) for k in kps]
        elif kps not in (None, []):
            probs.append("POSE_MALFORMED")
        players.append({"track_id": tid, "bbox": box, "provenance": prov,
                        "detection_confidence": p.get("confidence") if _num(p.get("confidence"))
                        else None, "pose_status": pose.get("status"), "keypoints": keypoints})
    sh = rec.get("shuttle")
    shuttle = None
    if isinstance(sh, dict):
        b = _box(sh.get("bbox"))
        if b is None:
            probs.append("SHUTTLE_BOX_INVALID")
        else:
            shuttle = {"bbox": b, "confidence": sh.get("confidence")
                       if _num(sh.get("confidence")) else None}
    elif sh is not None:
        probs.append("SHUTTLE_NOT_AN_OBJECT")
    court = rec.get("court") if isinstance(rec.get("court"), dict) else {}
    shot = rec.get("shot") if isinstance(rec.get("shot"), dict) else {}
    return {"frame_index": f, "timestamp_seconds": t, "players": players, "shuttle": shuttle,
            "court_valid": court.get("valid") is True,
            "camera_shot_id": shot.get("shot_id") if _int(shot.get("shot_id")) else None,
            "camera_cut": shot.get("is_boundary") is True}, probs


def contact_event_of(rec: Any) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """One AI contact event carried by a record, or (None, problem / None)."""
    ce = ((rec.get("experimental_analytics") or {}).get("contact_event")
          if isinstance(rec, dict) and isinstance(rec.get("experimental_analytics"), dict)
          else None)
    if not isinstance(ce, dict):
        return None, None
    key = ce.get("event_key") or ce.get("event_id")
    if key is None:
        return None, None                          # an empty slot: the segmenter's idle state
    if not isinstance(key, str) or not key:
        return None, "AI_EVENT_KEY_INVALID"
    peak = ce.get("peak_frame")
    if not _int(peak) or peak < 0:
        return None, "AI_EVENT_WITHOUT_PEAK_FRAME"
    lo, hi = ce.get("start_frame"), ce.get("end_frame")
    interval = [lo, hi] if (_int(lo) and _int(hi) and 0 <= lo <= peak <= hi) else None
    return {"source": AI_CONTACT_EVENT, "source_ref": key, "frame": peak, "interval": interval,
            "ai_status": ce.get("status") if isinstance(ce.get("status"), str) else None,
            "ai_lifecycle": ce.get("lifecycle") if isinstance(ce.get("lifecycle"), str) else None,
            "ai_reasons": [r for r in (ce.get("reasons") or []) if isinstance(r, str)][:8],
            "policy_version": ce.get("policy_version")}, None


# ------------------------------------------------------------------ an analysis
class Analysis:
    def __init__(self, jsonl_path: str, summary_path: Optional[str] = None):
        self.jsonl_path = jsonl_path
        self.summary_path = summary_path
        self.by_frame: Dict[int, Dict[str, Any]] = {}
        self.problems: collections.Counter = collections.Counter()
        self.problem_examples: List[Tuple[Any, str]] = []
        self.candidates: List[Dict[str, Any]] = []
        self.summary: Dict[str, Any] = {}
        if summary_path and os.path.isfile(summary_path):
            try:
                with open(summary_path, encoding="utf-8") as fh:
                    doc = json.load(fh)
                self.summary = {k: doc.get(k) for k in ("session_id", "frames") if
                                isinstance(doc, dict)}
                self.summary["video_path"] = doc.get("video") if isinstance(doc, dict) and \
                    isinstance(doc.get("video"), str) else None
            except (OSError, ValueError):
                self._problem("SUMMARY_UNREADABLE", None)
        seen_events = set()
        with open(jsonl_path, encoding="utf-8") as fh:
            for n, line in enumerate(fh, 1):
                if not line.strip():
                    continue
                try:
                    rec = json.loads(line)
                except ValueError:
                    self._problem("LINE_NOT_JSON", n)
                    continue
                clean, probs = clean_record(rec)
                for p in probs:
                    self._problem(p, n)
                if clean is None:
                    continue
                if clean["frame_index"] in self.by_frame:
                    self._problem("DUPLICATE_FRAME_INDEX", n)
                    continue
                self.by_frame[clean["frame_index"]] = clean
                ev, why = contact_event_of(rec)
                if why:
                    self._problem(why, n)
                if ev and ev["source_ref"] not in seen_events:
                    seen_events.add(ev["source_ref"])
                    self.candidates.append(ev)
        self.candidates.sort(key=lambda c: (c["frame"], c["source_ref"]))
        frames = sorted(self.by_frame)
        self.frame_range = (frames[0], frames[-1]) if frames else None
        self.missing_frames = (frames[-1] - frames[0] + 1 - len(frames)) if frames else 0

    def _problem(self, kind: str, line: Optional[int]) -> None:
        self.problems[kind] += 1
        if len(self.problem_examples) < 50:
            self.problem_examples.append((line, kind))

    def record(self, frame: int) -> Optional[Dict[str, Any]]:
        return self.by_frame.get(int(frame))

    def track_ids(self) -> List[int]:
        return sorted({p["track_id"] for r in self.by_frame.values() for p in r["players"]
                       if p["track_id"] is not None})

    def describe(self) -> Dict[str, Any]:
        return {"records": len(self.by_frame), "frame_range": self.frame_range,
                "missing_frames_inside_range": self.missing_frames,
                "problems": dict(self.problems), "ai_contact_candidates": len(self.candidates),
                "track_ids": len(self.track_ids()),
                "summary_frames": self.summary.get("frames")}

    # ---- alignment with the video
    def alignment(self, video, video_sha256: str) -> Dict[str, Any]:
        """Do these outputs belong to this video, and do their frames line up?"""
        from four_player_annotation import rights as R
        reasons = []
        binding = "UNVERIFIED_NO_VIDEO_PATH_IN_SUMMARY"
        vp = self.summary.get("video_path")
        if vp and os.path.isfile(vp):
            try:
                binding = "MATCH_BY_SHA256" if R.fingerprint(vp) == video_sha256 \
                    else "MISMATCH_BY_SHA256"
            except OSError:
                binding = "UNVERIFIED_VIDEO_PATH_UNREADABLE"
        elif vp:
            binding = "UNVERIFIED_SUMMARY_VIDEO_MISSING"
        if binding == "MISMATCH_BY_SHA256":
            reasons.append("AI_OUTPUTS_ARE_FOR_A_DIFFERENT_VIDEO")
        elif binding != "MATCH_BY_SHA256":
            reasons.append("CANNOT_CONFIRM_THESE_AI_OUTPUTS_BELONG_TO_THIS_VIDEO")
        n = video.frame_count
        out_of_range = [f for f in self.by_frame if f >= n]
        if out_of_range:
            reasons.append("AI_FRAMES_BEYOND_THE_VIDEO:%d" % len(out_of_range))
        drift = []
        for f, r in self.by_frame.items():
            if f < n and r["timestamp_seconds"] is not None:
                drift.append(abs(r["timestamp_seconds"] - video.time_of(f)))
        max_drift = round(max(drift), 6) if drift else None
        fps = video.meta.get("fps") or 30.0
        if max_drift is not None and max_drift > 0.5 / fps:
            reasons.append("AI_TIMESTAMPS_DRIFT_FROM_THE_VIDEO_BY_UP_TO_%.3fs" % max_drift)
        if self.problems:
            reasons.append("AI_RECORDS_WITH_PROBLEMS:%d" % sum(self.problems.values()))
        status = ("MISALIGNED" if (binding == "MISMATCH_BY_SHA256" or out_of_range or
                                   (max_drift is not None and max_drift > 0.5 / fps))
                  else "ALIGNED" if binding == "MATCH_BY_SHA256" else "UNVERIFIED")
        return {"status": status, "binding": binding, "video_frames": n,
                "ai_frame_range": self.frame_range, "frames_beyond_video": len(out_of_range),
                "max_timestamp_drift_s": max_drift, "reasons": reasons}

    # ---- warnings for a window of frames
    def window_warnings(self, lo: int, hi: int) -> List[str]:
        """What a person should know before deciding a contact in [lo, hi]. Shown, never used to
        decide anything."""
        out = []
        frames = range(max(0, lo), hi + 1)
        absent = [f for f in frames if f not in self.by_frame]
        if absent:
            out.append("NO_AI_RECORD_FOR_%d_FRAMES" % len(absent))
        seen: Dict[int, List[int]] = collections.defaultdict(list)
        boxes: Dict[Tuple[int, int], List[float]] = {}
        for f in frames:
            r = self.by_frame.get(f)
            if not r:
                continue
            ids = [p["track_id"] for p in r["players"] if p["track_id"] is not None]
            if len(ids) != len(set(ids)):
                out.append("DUPLICATE_TRACK_ID_AT_FRAME_%d" % f)
            if r["camera_cut"]:
                out.append("CAMERA_CUT_AT_FRAME_%d" % f)
            for p in r["players"]:
                if p["track_id"] is None:
                    continue
                if (p["track_id"], f) not in boxes:      # a duplicated id counts once per frame
                    seen[p["track_id"]].append(f)
                    boxes[(p["track_id"], f)] = p["bbox"]
                if p["provenance"] == "predicted":
                    out.append("TRACK_%d_PREDICTED_NOT_DETECTED_AT_%d" % (p["track_id"], f))
            pts = [(p["track_id"], p["bbox"]) for p in r["players"] if p["track_id"] is not None]
            for i in range(len(pts)):
                for j in range(i + 1, len(pts)):
                    if _overlap(pts[i][1], pts[j][1]):
                        out.append("TRACKS_%d_AND_%d_OVERLAP_AT_%d" % (pts[i][0], pts[j][0], f))
        for tid, fs in sorted(seen.items()):
            if fs[0] > lo and lo >= (self.frame_range or (0, 0))[0]:
                out.append("TRACK_%d_STARTS_INSIDE_WINDOW_AT_%d" % (tid, fs[0]))
            if fs[-1] < hi and hi <= (self.frame_range or (0, 0))[1]:
                out.append("TRACK_%d_ENDS_INSIDE_WINDOW_AT_%d" % (tid, fs[-1]))
            for a, b in zip(fs, fs[1:]):
                ba, bb = boxes[(tid, a)], boxes[(tid, b)]
                h = max(ba[3] - ba[1], bb[3] - bb[1])
                step = math.hypot((ba[0] + ba[2] - bb[0] - bb[2]) / 2.0,
                                  (ba[1] + ba[3] - bb[1] - bb[3]) / 2.0)
                if h > 0 and step / h / (b - a) > 0.5:
                    out.append("TRACK_%d_JUMPS_AT_%d_POSSIBLE_ID_SWITCH" % (tid, b))
                    break
        no_shuttle = sum(1 for f in frames if f in self.by_frame and
                         self.by_frame[f]["shuttle"] is None)
        if no_shuttle:
            out.append("NO_SHUTTLE_DETECTION_IN_%d_FRAMES" % no_shuttle)
        return _dedupe_capped(out)


def _overlap(a: Sequence[float], b: Sequence[float]) -> bool:
    return min(a[2], b[2]) > max(a[0], b[0]) and min(a[3], b[3]) > max(a[1], b[1])


def _dedupe_capped(items: List[str], cap: int = 40) -> List[str]:
    out = list(dict.fromkeys(items))
    return out[:cap] + (["... %d more" % (len(out) - cap)] if len(out) > cap else [])
