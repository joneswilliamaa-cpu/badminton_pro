"""
A resumable, cached scoreboard OCR run over an analysis's video (`scoreboard_ocr/1`).

    run(analysis, calibration, templates, step_s=1.0, full_video=False)  -> the record
    result_path(analysis_id) / load(analysis_id)                            the stored record

ONE ANALYSIS ID. The record is written as `outputs/scoreboard/<analysis id>/scoreboard.json`, keyed
and labelled by the analysis's own session id (not inside outputs/analysis, whose *.json files are
the stored analyses the dashboard lists). Frames are read through the
pipeline's own reader (src/components/video_reader.VideoReader, which also asks the video
eligibility check), so a reading's `frame` and `timestamp` follow the same rule as the analysis's
records (source frame index; index / fps) and every page can line them up.

CACHE AND RESUME. Readings are appended, one JSON line per sampled frame, to
`outputs/scoreboard/<analysis id>/<cache key>/readings.jsonl`, where the key is the fingerprint of
the calibration, the templates, the step and the window. A run with the same key skips the frames
already read (an interrupted run resumes where it stopped); a changed calibration or template set
is a new key and starts afresh. Inspection crops of every UNCERTAIN / UNREADABLE sample (up to
CROP_LIMIT) and of each accepted board change are kept under the same folder for the AI Lab.
"""
from __future__ import annotations

import json
import os
import time
from typing import Any, Callable, Dict, List, Optional

import cv2

from src.scoreboard import ocr as OCR
from src.scoreboard import score_state as SS

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CACHE_DIR = os.path.join(ROOT, "outputs", "scoreboard")
SCHEMA = "scoreboard_ocr/1"
CROP_LIMIT = 80


def result_path(analysis_id: str, cache_dir: Optional[str] = None) -> str:
    return os.path.join(cache_dir or CACHE_DIR, analysis_id, "scoreboard.json")


def load(analysis_id: str, cache_dir: Optional[str] = None) -> Optional[Dict[str, Any]]:
    try:
        with open(result_path(analysis_id, cache_dir), encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return None
    return doc if isinstance(doc, dict) and doc.get("schema") == SCHEMA else None


def _folder(analysis_id: str, cache_dir: Optional[str] = None) -> str:
    return os.path.join(cache_dir or CACHE_DIR, analysis_id)


def calibration_path(analysis_id: str, cache_dir: Optional[str] = None) -> str:
    return os.path.join(_folder(analysis_id, cache_dir), "calibration.json")


def labels_path(analysis_id: str, cache_dir: Optional[str] = None) -> str:
    return os.path.join(_folder(analysis_id, cache_dir), "labelled_frames.json")


def templates_path(analysis_id: str, cache_dir: Optional[str] = None) -> str:
    return os.path.join(_folder(analysis_id, cache_dir), "templates.npz")


def save_calibration(analysis_id: str, calibration: Dict[str, Any],
                     cache_dir: Optional[str] = None) -> str:
    errors = OCR.validate_calibration(calibration)
    if errors:
        raise ValueError("; ".join(errors))
    p = calibration_path(analysis_id, cache_dir)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(calibration, fh, indent=1)
    return p


def load_calibration(analysis_id: str, cache_dir: Optional[str] = None
                     ) -> Optional[Dict[str, Any]]:
    try:
        return OCR.load_calibration(calibration_path(analysis_id, cache_dir))
    except (OSError, ValueError):
        return None


def labelled_frames(analysis_id: str, cache_dir: Optional[str] = None) -> List[Dict[str, Any]]:
    try:
        with open(labels_path(analysis_id, cache_dir), encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return []
    return [d for d in doc.get("frames") or [] if isinstance(d, dict)]


def add_labelled_frame(analysis_id: str, timestamp: float, rows: Dict[str, List[int]],
                       entered_by: str = "owner", cache_dir: Optional[str] = None) -> int:
    """A frame whose score the owner read off the screen and typed in: template material."""
    if not rows or not all(isinstance(v, list) and v and all(isinstance(n, int) and
                                                             0 <= n <= OCR.MAX_POINTS for n in v)
                           for v in rows.values()):
        raise ValueError("each row needs its numbers, 0..%d" % OCR.MAX_POINTS)
    frames = [d for d in labelled_frames(analysis_id, cache_dir)
              if abs(float(d.get("timestamp", -1)) - float(timestamp)) > 1e-6]
    frames.append({"timestamp": round(float(timestamp), 4), "rows": rows,
                   "entered_by": entered_by, "entered_at": time.strftime("%Y-%m-%dT%H:%M:%S")})
    p = labels_path(analysis_id, cache_dir)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as fh:
        json.dump({"schema": "scoreboard_labelled_frames/1", "analysis_id": analysis_id,
                   "frames": sorted(frames, key=lambda d: d["timestamp"])}, fh, indent=1)
    return len(frames)


def frame_at(video: str, seconds: float, reader_factory: Optional[Callable] = None):
    """(frame index, timestamp, BGR image) of the frame at `seconds`, read through the pipeline's
    reader (and so through the video eligibility check), or None."""
    if reader_factory is None:
        from src.components.video_reader import VideoReader as reader_factory  # noqa: N813
    reader = reader_factory(video, start_sec=max(0.0, float(seconds)), seconds=0.5)
    for fr in reader:
        return int(fr.index), float(fr.timestamp), fr.image
    return None


def build_templates(analysis: Dict[str, Any], calibration: Dict[str, Any],
                    reader_factory: Optional[Callable] = None,
                    cache_dir: Optional[str] = None) -> Dict[str, Any]:
    """Templates from the owner's labelled frames of this video, on top of the font templates;
    saved beside the calibration. Returns the templates (with `rows_used`)."""
    samples = []
    for d in labelled_frames(analysis["session_id"], cache_dir):
        got = frame_at(analysis["video"], d["timestamp"], reader_factory)
        if got is not None:
            samples.append((got[2], d["rows"]))
    tpl = OCR.harvest_templates(samples, calibration, base=OCR.font_templates())
    OCR.save_templates(tpl, templates_path(analysis["session_id"], cache_dir))
    return tpl


def templates_for(analysis_id: str, cache_dir: Optional[str] = None) -> Dict[str, Any]:
    """This video's harvested templates when they exist, else the font templates."""
    p = templates_path(analysis_id, cache_dir)
    if os.path.isfile(p):
        try:
            return OCR.load_templates(p)
        except (OSError, ValueError, KeyError):
            pass
    return OCR.font_templates()


def window(analysis: Dict[str, Any], full_video: bool = False) -> Dict[str, float]:
    meta = ((analysis.get("session_entry") or {}).get("metadata") or {})
    if full_video:
        return {"start_s": 0.0, "seconds": 0.0}
    return {"start_s": float(meta.get("start") or 0.0), "seconds": float(meta.get("seconds") or 0.0)}


def _read_cache(path: str) -> List[Dict[str, Any]]:
    if not os.path.isfile(path):
        return []
    out = []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            try:
                out.append(json.loads(line))
            except ValueError:
                continue              # a line cut by an interruption
    return out


def _save_crops(folder: str, frame, calibration, frame_index: int) -> Dict[str, str]:
    out = {}
    os.makedirs(folder, exist_ok=True)
    for row in calibration["rows"]:
        crop = OCR.row_crop(frame, calibration, row)
        if crop is None:
            continue
        p = os.path.join(folder, "%08d_%s.png" % (frame_index, row))
        cv2.imwrite(p, crop)
        out[row] = p
    return out


def run(analysis: Dict[str, Any], calibration: Dict[str, Any], templates: Dict[str, Any],
        step_s: float = 1.0, full_video: bool = False, reader_factory: Optional[Callable] = None,
        progress: Optional[Callable[[Dict[str, Any]], None]] = None,
        cache_dir: Optional[str] = None) -> Dict[str, Any]:
    errors = OCR.validate_calibration(calibration)
    if errors:
        raise ValueError("invalid scoreboard calibration: %s" % "; ".join(errors))
    analysis_id = analysis.get("session_id")
    video = analysis.get("video")
    if not analysis_id or not video:
        raise ValueError("the analysis has no session id or no video")
    win = window(analysis, full_video)
    key = OCR.fingerprint({"calibration": calibration, "templates": templates["fingerprint"],
                           "step_s": step_s, "window": win})
    folder = os.path.join(cache_dir or CACHE_DIR, analysis_id, key)
    os.makedirs(folder, exist_ok=True)
    cache = os.path.join(folder, "readings.jsonl")
    readings = _read_cache(cache)
    done_frames = {r["frame"] for r in readings}
    state_path = os.path.join(folder, "state.json")
    state = {}
    if os.path.isfile(state_path):
        try:
            state = json.load(open(state_path, encoding="utf-8"))
        except ValueError:
            state = {}
    if reader_factory is None:
        from src.components.video_reader import VideoReader as reader_factory  # noqa: N813
    resumed = bool(readings)
    complete = bool(state.get("complete"))
    crops_saved = int(state.get("crops_saved") or 0)
    if not complete:
        probe = reader_factory(video, start_sec=win["start_s"], seconds=win["seconds"])
        fps = probe.fps
        stride = max(1, int(round(step_s * fps)))
        try:
            probe.cap.release()
        except Exception:                                                 # noqa: BLE001
            pass
        start_s, seconds = win["start_s"], win["seconds"]
        if readings:
            last = max(done_frames)
            start_s = (last + stride) / fps
            if seconds:
                seconds = max(0.0, win["start_s"] + win["seconds"] - start_s)
        if not seconds and win["seconds"]:
            complete = True                         # the window was already read to its end
        else:
            reader = reader_factory(video, start_sec=start_s, seconds=seconds, stride=stride)
            last_key = None
            with open(cache, "a", encoding="utf-8", newline="\n") as fh:
                for fr in reader:
                    if fr.index in done_frames:
                        continue
                    r = OCR.read_frame(fr.image, calibration, templates)
                    r = {"frame": int(fr.index), "timestamp": round(float(fr.timestamp), 4), **r}
                    k = (tuple(tuple(v["numbers"]) for v in r["rows"].values())
                         if r["state"] == OCR.READ else None)
                    keep_crop = r["state"] != OCR.READ or (k is not None and k != last_key)
                    if k is not None:
                        last_key = k
                    if keep_crop and crops_saved < CROP_LIMIT:
                        r["crops"] = _save_crops(os.path.join(folder, "crops"), fr.image,
                                                 calibration, fr.index)
                        crops_saved += 1
                    fh.write(json.dumps(r, sort_keys=True) + "\n")
                    fh.flush()
                    readings.append(r)
                    if progress and len(readings) % 10 == 0:
                        progress({"frame": fr.index, "readings": len(readings)})
            complete = True
        with open(state_path, "w", encoding="utf-8") as fh:
            json.dump({"complete": complete, "crops_saved": crops_saved,
                       "finished_at": time.strftime("%Y-%m-%dT%H:%M:%S")}, fh)
    summary = SS.summarise(readings, calibration)
    doc = {"schema": SCHEMA, "analysis_id": analysis_id,
           "video_name": os.path.basename(str(video)),
           "calibration": calibration, "calibration_fingerprint": OCR.fingerprint(calibration),
           "templates": {"source": templates["source"], "fingerprint": templates["fingerprint"],
                         "missing_digits": templates["missing"]},
           "step_s": step_s, "window": win, "cache_key": key, "resumed": resumed,
           "complete": complete,
           "bounds": {"accept_score": OCR.ACCEPT_SCORE, "min_margin": OCR.MIN_MARGIN,
                      "split_accept_score": OCR.SPLIT_ACCEPT_SCORE,
                      "split_min_margin": OCR.SPLIT_MIN_MARGIN, "confirm": SS.CONFIRM,
                      "max_gap_s": SS.MAX_GAP_S},
           **summary,
           "inspection": [{k: r.get(k) for k in ("frame", "timestamp", "state", "reasons",
                                                 "confidence", "min_margin", "crops")}
                          | {"numbers": {row: v.get("numbers") for row, v in
                                         (r.get("rows") or {}).items()}}
                          for r in sorted(readings, key=lambda x: x["frame"]) if r.get("crops")],
           "cache_folder": folder,
           "note": ("Scores come only from READ samples confirmed by consecutive samples; "
                    "UNCERTAIN and UNREADABLE samples are counted and kept for inspection, never "
                    "used. A point's time is when the board changed, which trails the rally.")}
    out = result_path(analysis_id, cache_dir)
    tmp = out + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(doc, fh, indent=1, default=str)
    os.replace(tmp, out)
    return doc
