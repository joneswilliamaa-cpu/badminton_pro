"""
Timestamp validation on the real videos behind the contact data (Phase 3).

    python scripts/video_timestamp_validation.py      # writes outputs/contact_stroke/timestamp_validation.json

For every source video of the contact labels (High Serve marks, BFMD doubles, BFMD singles) and
of the stored analyses: packet-level probe (CFR or VFR, gaps, OpenCV's reported rate). For a VFR
video, also how far `index / opencv_fps` - the assumption production makes - drifts from the
presentation time, and whether OpenCV's `CAP_PROP_POS_FRAMES` seek lands on the frame a
sequential decode calls N, checked at indices just after the first timestamp gaps. For a CFR
video, the seek is checked at three early indices. Read-only.
"""
from __future__ import annotations

import glob
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.contact_events import timebase as TB                          # noqa: E402

OUT = os.path.join(ROOT, "outputs", "contact_stroke", "timestamp_validation.json")
MAX_SEEK_INDEX = 12000          # sequential decode up to here stays affordable


def rel(p):
    try:
        return os.path.relpath(p, ROOT).replace("\\", "/")
    except ValueError:
        return p


def videos():
    out = {}
    store = os.path.join(ROOT, "data", "annotations", "high_serve_contact", "annotations.jsonl")
    for line in open(store, encoding="utf-8"):
        if line.strip():
            p = (json.loads(line).get("provenance") or {}).get("video_path")
            if p:
                out[os.path.join(ROOT, p)] = "HIGH_SERVE"
    for p in glob.glob(os.path.join(ROOT, "dataset", "BFMD_data", "videos_doubles", "*.mp4")):
        out[p] = "BFMD_DOUBLES"
    # flat in videos/ on disk (the package README's <tournament>/ folders do not exist here)
    for p in glob.glob(os.path.join(ROOT, "dataset", "BFMD_data", "videos", "*.mp4")) + \
            glob.glob(os.path.join(ROOT, "dataset", "BFMD_data", "videos", "*", "*.mp4")):
        out[p] = "BFMD_SINGLES"
    for p in glob.glob(os.path.join(ROOT, "outputs", "uploads", "*.mp4")):
        out[p] = "STORED_ANALYSIS_UPLOAD"
    return {p: k for p, k in out.items() if os.path.exists(p)}


def gap_indices(path, limit=3):
    t = TB.frame_table(path)
    times = t.times
    modal = sorted(b - a for a, b in zip(times, times[1:]))[len(times) // 2]
    return [i + 1 for i, (a, b) in enumerate(zip(times, times[1:]))
            if (b - a) > 1.5 * modal][:limit], t


def main():
    rows = []
    t0 = time.time()
    for path, kind in sorted(videos().items(), key=lambda kv: (kv[1], kv[0])):
        row = {"video": rel(path), "kind": kind}
        try:
            info = TB.probe(path)
            row.update(info)
            if info["timing_class"] == "VFR_OR_GAPS":
                gaps, table = gap_indices(path)
                fps = info.get("opencv_fps") or info["nominal_fps"]
                row["production_fps_assumption"] = table.fps_assumption_error(fps)
                idx = [g for g in gaps if g + 6 < MAX_SEEK_INDEX]
                row["first_gap_indices"] = gaps
                row["opencv_seek_after_gaps"] = TB.verify_opencv_seek(path, idx) if idx else []
                row["cross_decoder_after_gaps"] = (TB.cross_decoder_offset(path, idx[:2])
                                                   if idx else [])
            else:
                early = [i for i in (90, 450, 1200) if i + 6 < (info["frames"] or 0)]
                row["opencv_seek_early"] = TB.verify_opencv_seek(path, early) if early else []
        except Exception as exc:                                          # noqa: BLE001
            row["error"] = f"{type(exc).__name__}: {exc}"
        rows.append(row)
        print(json.dumps({k: row.get(k) for k in ("video", "kind", "timing_class", "nominal_fps",
                                                   "opencv_fps", "irregular_intervals",
                                                   "error")}), flush=True)
    summary = {}
    for r in rows:
        s = summary.setdefault(r["kind"], {"videos": 0, "CFR": 0,
                                           "CFR_WITH_TIMESTAMP_JITTER": 0, "VFR_OR_GAPS": 0,
                                           "errors": 0, "seek_inexact": 0, "seek_checked": 0})
        s["videos"] += 1
        if "error" in r:
            s["errors"] += 1
            continue
        s[r["timing_class"]] += 1
        checks = r.get("opencv_seek_after_gaps") or r.get("opencv_seek_early") or []
        s["seek_checked"] += len(checks)
        s["seek_inexact"] += sum(1 for c in checks if not c["exact"])
    doc = {"generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
           "timebase_version": TB.TIMEBASE_VERSION, "summary": summary, "videos": rows,
           "seconds": round(time.time() - t0, 1)}
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(doc, fh, indent=1, default=str)
    print(json.dumps(summary, indent=1))
    print("written", OUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
