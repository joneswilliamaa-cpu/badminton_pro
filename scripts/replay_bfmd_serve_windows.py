"""
Identify exactly which BFMD generic serves produced a (31, 104) window, and keep those windows.

    .venv313/Scripts/python.exe scripts/replay_bfmd_serve_windows.py

WHY A REPLAY
    outputs/stroke_windows/BFMD_offline.npz holds 549 'serve' windows but no per-window contact
    frame, so it cannot say WHICH serves they are. This runs the project's own
    src/stroke/temporal_dataset.build_dataset unchanged, into a SCRATCH cache directory, and
    observes each WindowBuilder.build call. Nothing in src/ is modified and the real cache is
    not touched - the observation is a runtime wrapper around the unchanged method.

OUTPUT
    reports/bfmd_serve_windows.npz        the serve windows, keyed by (video, contact_frame)
    reports/bfmd_serve_windows.json       per-serve outcome: built or the rejection reason
"""
from __future__ import annotations

import io
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import numpy as np                                                    # noqa: E402

from src.stroke import feature_builder as FB                          # noqa: E402
from src.stroke import temporal_dataset as TD                         # noqa: E402

OUT_NPZ = os.path.join(ROOT, "reports", "bfmd_serve_windows.npz")
OUT_JSON = os.path.join(ROOT, "reports", "bfmd_serve_windows.json")


def main():
    contacts = TD.load_contacts("BFMD")
    serve_frames = {v: {int(c["contact_frame"]): c for c in cs
                        if c.get("stroke_label") == "serve" and c.get("contact_frame") is not None}
                    for v, cs in contacts.items()}

    state = {"video": None}
    outcomes, windows = [], {}

    real_court = TD.load_court_frame

    def court_spy(video_id):
        state["video"] = video_id
        return real_court(video_id)

    real_build = FB.WindowBuilder.build

    def build_spy(self, contact_frame, side, poses, shuttle, court_valid=None):
        out = real_build(self, contact_frame, side, poses, shuttle, court_valid)
        v = state["video"]
        c = serve_frames.get(v, {}).get(int(contact_frame))
        if c is not None:
            ok = out["features"] is not None and out["pose_frames"] > 0
            outcomes.append({
                "video_id": v, "contact_frame": int(contact_frame),
                "player_id": c.get("player_id"), "rally_id": c.get("rally_id"),
                "timestamp_ms": c.get("timestamp_ms"), "side": side,
                "window_built": ok,
                "reject_reason": None if ok else (out.get("reject_reason")
                                                  or "NO_POSE_IN_WINDOW"),
                "pose_frames": out.get("pose_frames"), "shuttle_frames": out.get("shuttle_frames"),
            })
            if ok:
                windows["%s|%d" % (v, int(contact_frame))] = out["features"]
        return out

    TD.load_court_frame = court_spy
    FB.WindowBuilder.build = build_spy
    # The scratch cache must be on the SAME drive as the repo: build_dataset ends with
    # os.path.relpath(npz, ROOT), which raises across Windows drive letters. A %TEMP% dir on
    # C: with the repo on E: ran the whole build and then crashed on its last line. The
    # directory is removed afterwards; the real outputs/stroke_windows cache is never touched.
    scratch = tempfile.mkdtemp(prefix="_bfmd_replay_", dir=os.path.join(ROOT, "outputs"))
    try:
        TD.build_dataset("BFMD", mode=FB.MODE_OFFLINE, cache_dir=scratch, verbose=True)
    finally:
        TD.load_court_frame = real_court
        FB.WindowBuilder.build = real_build
        import shutil
        shutil.rmtree(scratch, ignore_errors=True)

    keys = sorted(windows)
    np.savez_compressed(OUT_NPZ, keys=np.array(keys),
                        X=np.stack([windows[k] for k in keys]).astype(np.float32)
                        if keys else np.zeros((0, 31, 104), np.float32))
    total_serves = sum(len(v) for v in serve_frames.values())
    doc = {"generated_by": "scripts/replay_bfmd_serve_windows.py",
           "method": ("the project's unchanged build_dataset, run into a scratch cache, with a "
                      "runtime observer on WindowBuilder.build"),
           "generic_serves_in_contacts": total_serves,
           "serves_reaching_the_builder": len(outcomes),
           "windows_built": sum(1 for o in outcomes if o["window_built"]),
           "outcomes": outcomes}
    io.open(OUT_JSON, "w", encoding="utf-8").write(json.dumps(doc, ensure_ascii=False, indent=1))
    print("generic serves: %d | reached builder: %d | windows built: %d"
          % (total_serves, len(outcomes), doc["windows_built"]))


if __name__ == "__main__":
    main()
