"""
Produce trial-display results (Phase 6 input): the trial path over a few DEVELOPMENT intervals.

    python scripts/contact_trial_run.py      # outputs/contact_stroke/trial/results/<id>.json

Runs `trial_inference.run_trial` (exact-pts frames, deterministic warm-up, the experimental
`shot_consensus` court - recorded as `court_policy` in every result) on:
  - three development doubles rallies (registered DEVELOPMENT sample), 2 s warm-up
  - one interval of a VFR FineBadminton video chosen to overlap NO registered unit (so no
    consumed final-test window is read), registered DEVELOPMENT before perception - it exists to
    exercise the timestamp-gap warnings, and carries no labels
Writes display-ready JSON: no per-frame records, no file names or player names (the video is
referenced by its sha256 prefix). Every candidate is an UNVERIFIED model prediction.
"""
from __future__ import annotations

import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.contact_events import data_usage as DU                        # noqa: E402

OUT = os.path.join(ROOT, "outputs", "contact_stroke", "trial", "results")
DEV_PLAN = os.path.join(ROOT, "outputs", "contact_stroke", "diagnostics", "dev_sample_plan.json")
DOUBLES = os.path.join(ROOT, "dataset", "BFMD_data", "videos_doubles")
VFR_VIDEO = os.path.join(ROOT, "badminton_dataset", "raw", "finebadminton", "videos", "0025.mp4")
WARMUP_S = 2.0


import re                                                               # noqa: E402

# a video extension, a drive or UNC prefix, any backslash, or a known footage directory
_PATHLIKE = re.compile(r"\.(mp4|mov|mkv|avi|webm)\b|[A-Za-z]:[\\/]|\\|"
                       r"(^|[\\/])(dataset|badminton_dataset|videos|uploads|outputs)[\\/]",
                       re.IGNORECASE)


def scrub(doc):
    """Mask the reader's file path and refuse any remaining file name or path in the result."""
    if isinstance(doc.get("reader"), dict) and "video" in doc["reader"]:
        doc["reader"]["video"] = doc.get("video")
    leaks = []

    def walk(o, path=""):
        if isinstance(o, dict):
            for k, v in o.items():
                walk(v, f"{path}.{k}")
        elif isinstance(o, list):
            for i, v in enumerate(o):
                walk(v, f"{path}[{i}]")
        elif isinstance(o, str) and _PATHLIKE.search(o):
            leaks.append(path)
    walk(doc)
    if leaks:
        raise SystemExit(f"refused: the result still carries a file path at {leaks}")
    return doc


def _display(res, trial_id, source):
    keep = {k: v for k, v in res.items() if not k.startswith("_") and k != "records_by_frame"}
    keep["trial_id"] = trial_id
    keep["source_kind"] = source
    keep["video"] = "sha256:" + res["video_sha256"][:12]
    keep.pop("scores_in_scored_interval", None)
    for c in keep.get("candidates") or []:
        c.pop("video_id", None)
        if c.get("candidate_player"):
            c["candidate_player"] = {k: c["candidate_player"].get(k) for k in (
                "local_track_id", "side", "association_status", "score_calibrated")}
    return keep


def main():
    from run_unified_pipeline import load_configs
    from src.unified_pipeline import UnifiedPerceptionPipeline
    from src.contact import detect as CDET
    from src.contact_events import timebase as TB
    from src.contact_events import court_policy as CP
    from src.contact_events import trial_inference as TI
    from streamlit_app.services.contact_stroke_service import CONTACT_CHECKPOINT
    cfg, base, _, _ = load_configs(os.path.join(ROOT, "config", "unified_pipeline.yaml"))
    pipe = UnifiedPerceptionPipeline(cfg, base)
    det = CDET.ContactDetector.load(CONTACT_CHECKPOINT, expect_mode="offline")
    os.makedirs(OUT, exist_ok=True)
    jobs = []
    plan = json.load(open(DEV_PLAN, encoding="utf-8"))
    for u in plan["units"][3:6]:
        jobs.append(("dev_doubles_" + u["unit_id"], os.path.join(DOUBLES, u["match"] + ".mp4"),
                     u["interval"], "BFMD_DOUBLES_DEVELOPMENT"))
    # a VFR interval clear of every registered unit, chosen by the registry, not by eye
    table = TB.frame_table(VFR_VIDEO)
    sha = TB.file_sha256(VFR_VIDEO)
    used = DU.used()
    times = table.times
    gaps = [i for i in range(1, len(times)) if times[i] - times[i - 1] > 0.1]
    chosen = None
    for g in gaps:
        a, b = g - 75, g + 75
        span = DU.unit_key("HIGH_SERVE", sha, (a - 60, b + 15))
        if a > 60 and b + 15 < len(times) and not DU.usages_of(span, used):
            chosen = (a, b)
            break
    if chosen:
        DU.append("DEVELOPMENT", [DU.unit_key("HIGH_SERVE", sha, (chosen[0] - 60,
                                                                  chosen[1] + 15))],
                  "trial-display VFR interval (no labels); clear of every registered unit; "
                  "registered before perception", "scripts/contact_trial_run.py")
        jobs.append(("vfr_interval_" + sha[:8], VFR_VIDEO, list(chosen), "FINEBADMINTON_VFR"))
    index = []
    for trial_id, video, (a, b), kind in jobs:
        t = TB.frame_table(video)
        t0 = time.perf_counter()
        res = TI.run_trial(video, t.index_to_time(a), t.index_to_time(b), WARMUP_S, det, pipe,
                           CP.court_fn(CP.SHOT_CONSENSUS), table=t, gap_policy="inside",
                           court_policy=CP.SHOT_CONSENSUS)
        res.pop("_records", None)
        doc = scrub(_display(res, trial_id, kind))
        with open(os.path.join(OUT, trial_id + ".json"), "w", encoding="utf-8",
                  newline="\n") as fh:
            json.dump(doc, fh, indent=1, default=str)
        index.append({"trial_id": trial_id, "candidates": len(doc["candidates"]),
                      "state": doc["tracker_state"]["state"],
                      "timing_class": doc["timebase"]["timing_class"],
                      "seconds": round(time.perf_counter() - t0, 1)})
        print(json.dumps(index[-1]), flush=True)
    with open(os.path.join(OUT, "index.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump({"generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "trials": index},
                  fh, indent=1)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
