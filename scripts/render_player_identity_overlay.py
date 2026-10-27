"""
Render the persistent-identity debug overlay for a resolved analysis.

    python scripts/render_player_identity_overlay.py upload_85833c4c32
    python scripts/render_player_identity_overlay.py upload_85833c4c32 --start 700 --end 1600
    python scripts/render_player_identity_overlay.py upload_85833c4c32 --stills 300,800,1450

Writes outputs/player_identity_benchmark/overlay/<session>[_<start>-<end>].mp4, or JPEG
stills. Read-only: the analysis, the records and the video are not modified.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

import cv2

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.identity import player_identity as PI                    # noqa: E402
from src.identity import player_identity_io as IO                 # noqa: E402
from src.identity import player_identity_overlay as OV            # noqa: E402

OUT = os.path.join(ROOT, "outputs", "player_identity_benchmark", "overlay")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("session")
    ap.add_argument("--start", type=int, default=None)
    ap.add_argument("--end", type=int, default=None)
    ap.add_argument("--stills", default=None, help="comma-separated frame indices")
    a = ap.parse_args()
    analysis = json.load(open(os.path.join(ROOT, "outputs", "analysis", f"{a.session}.json"),
                              encoding="utf-8"))
    if analysis.get("player_identity") is None:
        raise SystemExit("this analysis has no persistent identity resolution - run "
                         "scripts/resolve_player_identity.py first")
    res = PI.Resolution(analysis["player_identity"])
    os.makedirs(OUT, exist_ok=True)
    stills = {int(x) for x in a.stills.split(",")} if a.stills else None
    cap = cv2.VideoCapture(analysis["video"])
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    writer, written = None, []
    pos = None
    for rec in IO.iter_jsonl(analysis["jsonl"]):
        fi = rec["frame_index"]
        if a.start is not None and fi < a.start:
            continue
        if a.end is not None and fi > a.end:
            break
        if stills is not None and fi not in stills:
            continue
        if pos != fi:
            cap.set(cv2.CAP_PROP_POS_FRAMES, fi)
        ok, img = cap.read()
        pos = fi + 1
        if not ok:
            break
        drawn = OV.draw(img, rec, res)
        if stills is not None:
            path = os.path.join(OUT, f"{a.session}_f{fi:05d}.jpg")
            cv2.imwrite(path, drawn)
            written.append(path)
            continue
        if writer is None:
            h, w = drawn.shape[:2]
            tag = "" if a.start is None and a.end is None else f"_{a.start}-{a.end}"
            path = os.path.join(OUT, f"{a.session}{tag}.mp4")
            writer = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
            written.append(path)
        writer.write(drawn)
    if writer is not None:
        writer.release()
    print(json.dumps({"written": [os.path.relpath(p, ROOT) for p in written]}, indent=1))


if __name__ == "__main__":
    main()
