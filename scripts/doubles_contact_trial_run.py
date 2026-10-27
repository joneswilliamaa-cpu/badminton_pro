"""
Trial-display results for the doubles contact layers (Phase 9 input) - DEVELOPMENT data only.

    python scripts/doubles_contact_trial_run.py     # outputs/contact_stroke/trial/doubles_results/

Re-runs the hardening round's trial path (`trial_inference.run_trial`: exact presentation
timestamps, deterministic warm-up, scored / context roles) on the SAME four intervals it used -
three development doubles rallies and one interval of a VFR FineBadminton video - all already
registered DEVELOPMENT in the data-usage registry, and checked against it again before any frame
is decoded. The kept records are then analysed by the flagged entry point
(`flagged_analysis.analyse`, which with default flags IS `contact_stroke_service.analyse`) with the experimental flags installed for this process only:
court_policy shot_consensus + trajectory + temporal contact + attribution + diagnostics.

PRIVACY: a video is its sha256 prefix, a player a local track number, a contact a hashed id.
`check_private` refuses any result that still carries a file path or a raw name from the source
metadata (match keys and the name tokens inside them).
Every prediction is UNVERIFIED.
"""
from __future__ import annotations

import json
import os
import re
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, "scripts")):
    if p not in sys.path:
        sys.path.insert(0, p)

OUT = os.path.join(ROOT, "outputs", "contact_stroke", "trial", "doubles_results")
OLD = os.path.join(ROOT, "outputs", "contact_stroke", "trial", "results")
DEV_PLAN = os.path.join(ROOT, "outputs", "contact_stroke", "diagnostics", "dev_sample_plan.json")
DOUBLES = os.path.join(ROOT, "dataset", "BFMD_data", "videos_doubles")
VFR_VIDEO = os.path.join(ROOT, "badminton_dataset", "raw", "finebadminton", "videos", "0025.mp4")
WARMUP_S = 2.0
FLAGS = {"court_policy": "shot_consensus", "shuttle_trajectory": True, "temporal_contact": True,
         "doubles_attribution": True, "contact_diagnostics": True}

_PATHLIKE = re.compile(r"\.(mp4|mov|mkv|avi|webm)\b|[A-Za-z]:[\\/]|\\|"
                       r"(^|[\\/])(dataset|badminton_dataset|videos|uploads|outputs)[\\/]",
                       re.IGNORECASE)
_STOP = {"Open", "Masters", "Finals", "Final", "World", "Championships", "Tour", "Super",
         "PETRONAS", "Malaysia", "Indonesia", "India", "Japan", "China", "Korea", "Denmark",
         "France", "Thailand", "Singapore", "German", "Swiss", "Badminton", "YONEX", "Daihatsu",
         "Victor", "HSBC", "BWF"}


def known_raw_names():
    """Raw strings no trial output may carry: every match key and the name tokens in it."""
    names = set()
    try:
        plan = json.load(open(DEV_PLAN, encoding="utf-8"))
    except (OSError, ValueError):
        return []
    for u in plan.get("units") or []:
        key = u.get("match") or ""
        if key:
            names.add(key)
        for tok in re.split(r"[-_. ]+", key):
            if len(tok) >= 4 and tok.isalpha() and tok not in _STOP and not tok.isupper():
                names.add(tok)
    return sorted(names)


def check_private(doc, names):
    """Refuse a document that carries a file path, a raw name, or a name-bearing key."""
    leaks = []

    def walk(o, path=""):
        if isinstance(o, dict):
            for k, v in o.items():
                if k in ("stable_player_id", "match", "video_path"):
                    leaks.append(("key", f"{path}.{k}"))
                walk(v, f"{path}.{k}")
        elif isinstance(o, list):
            for i, v in enumerate(o):
                walk(v, f"{path}[{i}]")
        elif isinstance(o, str):
            if _PATHLIKE.search(o):
                leaks.append(("path", path))
            for n in names:
                if n in o:
                    leaks.append(("raw name", path))
                    break
    walk(doc)
    if leaks:
        kinds = sorted({k for k, _ in leaks})
        raise SystemExit(f"refused: the result carries a {' / '.join(kinds)} at "
                         f"{[p for _, p in leaks][:5]}")
    return doc


def _display(res, trial, records, flags_desc):
    """The display document: no per-frame records, no video_id, no model paths."""
    by = {r["frame_index"]: r for r in records}
    role = {f: r.get("trial_role") for f, r in by.items()}
    contacts = []
    for c in (res.get("contact") or {}).get("events") or []:
        f = c["frame"]
        contacts.append({"frame": f, "timestamp_s_pts": (by.get(f) or {}).get(
            "timestamp_seconds"), "timestamp_s_index_over_fps": c.get("timestamp_seconds"),
            "camera_shot_id": c.get("camera_shot_id"), "confidence": c.get("confidence"),
            "probability_calibrated": False, "side": c.get("side"),
            "role": role.get(f), "scored": role.get(f) == "SCORED"})
    diag = res.get("contact_diagnostics") or {}
    tracks = []
    for r in records:
        for p in r.get("players") or []:
            bb = p.get("bbox")
            if not (isinstance(bb, list) and len(bb) == 4):
                continue
            kps = ((p.get("pose") or {}).get("keypoints")) or []
            wv = any(isinstance(kps[i], dict) and (kps[i].get("confidence") or 0) >= 0.3
                     for i in (9, 10) if i < len(kps))
            tracks.append([r["frame_index"], p.get("local_track_id"),
                           *[round(float(v), 1) for v in bb], p.get("provenance"),
                           bool(p.get("is_player")), wv])
    keep = {k: res.get(k) for k in ("court_plan", "shuttle_trajectory", "contact_candidates",
                                    "doubles_attribution", "stroke_gate", "discipline")}
    keep["court_plan"] = res.get("court_plan")
    return {
        "trial_id": trial["trial_id"], "source_kind": trial["kind"],
        "video": "sha256:" + trial["video_sha256"][:12],
        "label": "UNVERIFIED - experimental layers on development data; not validated",
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "flags": flags_desc, "timebase": trial["timebase"], "plan": trial["plan"],
        "trial_tracker_state": trial["tracker_state"],
        "contact_state": (res.get("contact") or {}).get("state"),
        "frame_geometry": {k: (res.get("frame_geometry") or {}).get(k) for k in (
            "status", "frame_wh", "source", "reasons", "records_extent")},
        "contacts": contacts, **keep,
        "diagnostics": {k: diag.get(k) for k in ("timebase", "per_contact",
                                                 "trajectory_points",
                                                 "trajectory_point_fields",
                                                 "trajectory_breaks", "versions")},
        "player_tracks": tracks,
        "player_track_fields": ["frame", "track_id", "x1", "y1", "x2", "y2", "provenance",
                                "is_player", "wrist_visible"],
        "frames": [[r["frame_index"], r.get("timestamp_seconds"),
                    (r.get("shot") or {}).get("shot_id"), r.get("trial_role")]
                   for r in sorted(records, key=lambda r: r["frame_index"])],
        "frame_fields": ["frame", "timestamp_s_pts", "camera_shot_id", "role"],
    }


def main():
    from run_unified_pipeline import load_configs
    from src.unified_pipeline import UnifiedPerceptionPipeline
    from src.contact_events import court_policy as CP
    from src.contact_events import data_usage as DU
    from src.contact_events import production_flags as PF
    from src.contact_events import timebase as TB
    from src.contact_events import trial_inference as TI
    from src.contact_events import trial_reader as TR
    from streamlit_app.services import contact_stroke_service as CSS
    from src.contact_events import flagged_analysis as FA
    from streamlit_app.services import contact_analysis_router as CAR

    names = known_raw_names()
    plan = json.load(open(DEV_PLAN, encoding="utf-8"))
    jobs = []
    for u in plan["units"][3:6]:
        jobs.append({"trial_id": "dev_doubles_" + u["unit_id"], "kind":
                     "BFMD_DOUBLES_DEVELOPMENT", "video": os.path.join(DOUBLES, u["match"] +
                                                                       ".mp4"),
                     "unit": DU.unit_key("BFMD_DOUBLES", u["match"], u["span"])})
    old = json.load(open(os.path.join(OLD, "vfr_interval_b1ee3f15.json"), encoding="utf-8"))
    jobs.append({"trial_id": "vfr_interval_b1ee3f15", "kind": "FINEBADMINTON_VFR",
                 "video": VFR_VIDEO, "requested_s": old["requested_s"]})
    table_used = DU.used()
    cfg, base, _, _ = load_configs(os.path.join(ROOT, "config", "unified_pipeline.yaml"))
    pipe = UnifiedPerceptionPipeline(cfg, base)
    bundle = CSS.load_models()
    os.makedirs(OUT, exist_ok=True)
    index = []
    for job in jobs:
        t = TB.frame_table(job["video"])
        sha = TB.file_sha256(job["video"])
        if job["kind"] == "FINEBADMINTON_VFR":
            a, b = old["plan"]["scored_first"], old["plan"]["scored_last"]
            unit = DU.unit_key("HIGH_SERVE", sha, (a - 60, b + 15))
            start_s, end_s = t.index_to_time(a), t.index_to_time(b)
        else:
            unit = job["unit"]
            prev = json.load(open(os.path.join(OLD, job["trial_id"] + ".json"),
                                  encoding="utf-8"))
            start_s = t.index_to_time(prev["plan"]["scored_first"])
            end_s = t.index_to_time(prev["plan"]["scored_last"])
        uses = DU.usages_of(unit, table_used)
        if "CONSUMED_FINAL_TEST" in uses or "DETECTOR_TRAINING" in uses:
            raise SystemExit(f"refused: {job['trial_id']} overlaps {sorted(uses)}")
        if "DEVELOPMENT" not in uses:
            raise SystemExit(f"refused: {job['trial_id']} is not a registered DEVELOPMENT unit")
        t0 = time.perf_counter()
        res = TI.run_trial(job["video"], start_s, end_s, WARMUP_S, bundle.contact, pipe,
                           CP.court_fn(CP.SHOT_CONSENSUS), table=t, gap_policy="inside",
                           court_policy=CP.SHOT_CONSENSUS)
        records = res.pop("_records")
        flags = PF.override_for_tests(FLAGS)       # this process only; the file is untouched
        try:
            out = FA.analyse(bundle, records, {"fps": 1.0 / TR.modal_interval_s(t),
                                                "timebase": "TRIAL_PTS_READER"},
                             frame_geometry=CAR.decoded_frame_geometry({"video": job["video"]}))
        finally:
            PF.override_for_tests(None)
        trial = {"trial_id": job["trial_id"], "kind": job["kind"], "video_sha256": sha,
                 "timebase": res["timebase"], "plan": res["plan"],
                 "tracker_state": res["tracker_state"]}
        doc = check_private(_display(out, trial, records, flags.describe()), names)
        with open(os.path.join(OUT, job["trial_id"] + ".json"), "w", encoding="utf-8",
                  newline="\n") as fh:
            json.dump(doc, fh, indent=1, default=str)
        att = (doc.get("doubles_attribution") or {}).get("summary") or {}
        index.append({"trial_id": job["trial_id"], "contacts": len(doc["contacts"]),
                      "scored": sum(1 for c in doc["contacts"] if c["scored"]),
                      "attributed": att.get("attributed_to_a_track"),
                      "unknown": att.get("unknown"),
                      "shots_with_court": (doc.get("court_plan") or {}).get("shots_with_court"),
                      "timing_class": doc["timebase"].get("timing_class"),
                      "seconds": round(time.perf_counter() - t0, 1)})
        print(json.dumps(index[-1]), flush=True)
    with open(os.path.join(OUT, "index.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump({"generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "trials": index}, fh,
                  indent=1)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
