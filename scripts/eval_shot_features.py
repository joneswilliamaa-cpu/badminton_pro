"""
Validation harness for SHOT_FEATURE_EXTRACTION.

    python scripts/eval_shot_features.py --ab           ARM A / B / C on real clips
    python scripts/eval_shot_features.py --determinism  identical input twice
    python scripts/eval_shot_features.py --soak         54,000-frame bounded state
    python scripts/eval_shot_features.py --benchmark    720p and 1080p stage cost
    python scripts/eval_shot_features.py --control      non-badminton negative control

Measures EXTRACTOR BEHAVIOUR only. No stage here reports feature accuracy, and none may be
read as evidence that an extracted value describes a real shot.
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import subprocess
import sys
import time
from typing import Dict, List, Optional

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from src.components import shot_features as SF                           # noqa: E402

OUT = os.path.join(HERE, "outputs", "shot_features")

# The policy every measurement stage runs under. NOT a calibration and NOT a promotion:
# these are the smallest values that let the extractor run so its behaviour can be
# observed. They are never written to config/unified_pipeline.yaml, which ships every one
# of them as null.
MEASUREMENT_POLICY = {
    "enabled": True, "pre_window_seconds": 0.2, "post_window_seconds": 0.2,
    "min_pre_observations": 2, "min_post_observations": 2, "min_temporal_coverage": 0.5,
    "max_retained_frames": 120, "max_active_events": 8,
}
POLICY_DISCLOSURE = (
    "a MEASUREMENT HARNESS policy, not a calibration and not a promotion. These are the "
    "smallest values that let the extractor run so its behaviour can be observed; they "
    "were not selected against any label, they are not written to the production "
    "configuration, and SHOT_FEATURE_MODEL.json ships every one of them as null.")

CLIPS = {
    "video2_edwin": (r"C:\Users\Welcome\Desktop\EDWIN JOY _ KERALA STATE SENIOR RANKING "
                     r"BADMINTON 2026.mp4", 300.0, "720p60 badminton"),
    "video1_kff": (r"C:\Users\Welcome\Downloads\KFF Singapore Badminton Open 2026  "
                   r"Rankireddy_Shetty (IND) [4] vs Lee_Yang (TPE)  R16 - BWF TV (1080p, "
                   r"h264) - Trim.mp4", 200.0, "1080p broadcast badminton"),
    "video4_allindia": (r"C:\Users\Welcome\Downloads\s Ashith & Amrutha - ALL INDIA SENIOR "
                        r"RANKING TOURNAMENT - Trim.mp4", 40.0,
                        "720p multi-player badminton"),
    "video21_amateur": (r"C:\Users\Welcome\Downloads\21_ Video.mp4", 30.0,
                        "NEGATIVE CONTROL - football, not badminton"),
}


def write(path, doc):
    os.makedirs(os.path.dirname(path) or HERE, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1)
    print(f"-> {os.path.relpath(path, HERE)}")


def _rss_mb() -> Optional[float]:
    try:
        import psutil
        return psutil.Process(os.getpid()).memory_info().rss / (1024 * 1024)
    except Exception:                                                    # noqa: BLE001
        return None


# ==================================================================== fixtures
def _rec(frame, ts, shuttle=None, rackets=(), players=(), court=False, H=None):
    return {"schema_version": "1.0", "video_id": "soak", "frame_index": frame,
            "timestamp_seconds": ts,
            "court": {"valid": court, "homography_image_to_court": H},
            "players": list(players),
            "rackets": [{"bbox": list(b)} for b in rackets],
            "shuttle": None if shuttle is None else {"bbox": list(shuttle),
                                                     "confidence": 0.6},
            "system": {}, "diagnostics": {}}


def _player(tid=1, x=100.0, pose="HIGH"):
    return {"local_track_id": tid, "bbox": [x, 100.0, x + 40.0, 200.0],
            "provenance": "detected", "confirmed": True,
            "pose": {"status": pose,
                     "keypoints": [{"x": x + i, "y": 100.0 + i, "confidence": 0.9}
                                   for i in range(17)]}}


IDENT_H = [[0.01, 0.0, 0.0], [0.0, 0.01, 0.0], [0.0, 0.0, 1.0]]


def _feed(ex, i, fps=60.0):
    """One synthetic frame. Cycles through every degradation the layer must survive."""
    phase = i % 900
    ex.observe(_rec(
        i, i / fps,
        shuttle=[100.0 + (i % 50), 50.0, 108.0 + (i % 50), 58.0] if phase < 700 else None,
        rackets=[(140.0, 40.0, 170.0, 90.0)] if phase < 800 else (),
        players=[_player(tid=1 + (i // 900) % 4,
                         pose="HIGH" if phase < 600 else "LOW")] if phase < 850 else (),
        court=(phase < 500), H=IDENT_H if phase < 500 else None))
    return phase


# ==================================================================== soak
def stage_soak(a) -> int:
    frames = int(a.frames)
    ex = SF.ShotFeatureExtractor(MEASUREMENT_POLICY)
    rss0 = _rss_mb()
    samples: List[dict] = []
    t0 = time.perf_counter()
    events = 0
    for i in range(frames):
        phase = _feed(ex, i)
        if phase in (300, 600):
            ex.extract({"status": SF.CONTACT_EVENT_CANDIDATE, "event_id": f"ce_{i}",
                        "start_frame": i - 1, "peak_frame": i, "end_frame": i + 1,
                        "attribution": {"status": "ATTRIBUTED", "player_track_id":
                                        1 + (i // 900) % 4}}, 60.0)
            events += 1
        if i % 9000 == 0:
            samples.append({"frame": i, "rss_mb": _rss_mb(),
                            "retained": len(ex._obs), "events": len(ex._events)})
    wall = time.perf_counter() - t0
    rss1 = _rss_mb()
    st = ex.stats()
    doc = {"shot_feature_accuracy": "NOT_MEASURED",
           "measurement_policy": dict(MEASUREMENT_POLICY),
           "measurement_policy_disclosure": POLICY_DISCLOSURE,
           "frames": frames, "events_extracted": events,
           "wall_seconds": round(wall, 3),
           "ms_per_frame": round(wall * 1000.0 / max(1, frames), 5),
           "rss_start_mb": rss0, "rss_end_mb": rss1,
           "rss_drift_mb": (None if rss0 is None or rss1 is None
                            else round(rss1 - rss0, 3)),
           "samples": samples,
           "max_retained_observations": st["max_retained_observations"],
           "retained_capacity": st["retained_capacity"],
           "observations_bounded": st["observations_bounded"],
           "max_active_events": st["max_active_events"],
           "active_event_capacity": st["active_event_capacity"],
           "events_bounded": st["events_bounded"],
           "extraction_failures": st["extraction_failures"],
           "status_counts": st["status_counts"],
           "shot_classification_performed": st["shot_classification_performed"],
           "verdict": ("PASS" if st["observations_bounded"] and st["events_bounded"]
                       and st["extraction_failures"] == 0 else "FAIL")}
    write(os.path.join(OUT, "soak.json"), doc)
    print(f"  frames {frames}  retained {st['max_retained_observations']}/"
          f"{st['retained_capacity']}  events {st['max_active_events']}/"
          f"{st['active_event_capacity']}  RSS drift {doc['rss_drift_mb']} MB")
    print(f"  VERDICT: {doc['verdict']}")
    return 0 if doc["verdict"] == "PASS" else 3


# ==================================================================== determinism
def stage_determinism(a) -> int:
    def run():
        ex = SF.ShotFeatureExtractor(MEASUREMENT_POLICY)
        outs = []
        for i in range(2000):
            phase = _feed(ex, i)
            if phase in (300, 600) or i % 47 == 0:
                outs.append(ex.extract(
                    {"status": SF.CONTACT_EVENT_CANDIDATE, "event_id": f"ce_{i}",
                     "start_frame": max(0, i - 1), "peak_frame": i, "end_frame": i + 1,
                     "attribution": {"status": "ATTRIBUTED", "player_track_id": 1}},
                    60.0))
        return outs, ex.stats()
    a_out, a_st = run()
    b_out, b_st = run()
    serial_a = json.dumps(a_out)          # NOT sort_keys: key ORDER must match too
    serial_b = json.dumps(b_out)
    doc = {"shot_feature_accuracy": "NOT_MEASURED",
           "records": len(a_out),
           "serialized_records_identical": serial_a == serial_b,
           "feature_ordering_identical": all(
               list(x[f]) == list(y[f]) for x, y in zip(a_out, b_out)
               for f in ("temporal", "spatial", "motion", "racket_geometry",
                         "shuttle_geometry", "player_geometry", "court_geometry")),
           "event_mapping_identical": [x["event_id"] for x in a_out] ==
                                      [y["event_id"] for y in b_out],
           "statuses_identical": [x["feature_status"] for x in a_out] ==
                                 [y["feature_status"] for y in b_out],
           "reason_code_ordering_identical": all(
               x["reason_codes"] == y["reason_codes"] for x, y in zip(a_out, b_out)),
           "unavailable_ordering_identical": all(
               x["unavailable_features"] == y["unavailable_features"]
               for x, y in zip(a_out, b_out)),
           "provenance_identical": all(
               x["feature_provenance"] == y["feature_provenance"]
               for x, y in zip(a_out, b_out)),
           "stats_identical": json.dumps(a_st, sort_keys=True) ==
                              json.dumps(b_st, sort_keys=True),
           "numeric_serialization_identical": serial_a == serial_b}
    doc["verdict"] = "PASS" if all(v for k, v in doc.items()
                                   if isinstance(v, bool)) else "FAIL"
    write(os.path.join(OUT, "determinism.json"), doc)
    print(f"  records {doc['records']}  VERDICT: {doc['verdict']}")
    return 0 if doc["verdict"] == "PASS" else 3


# ==================================================================== benchmark
def stage_benchmark(a) -> int:
    """
    Stage cost only, on synthetic frames at two resolutions.

    The extractor loads no model and touches no pixel, so the resolutions differ here only
    in coordinate magnitude - which is the honest thing to report rather than implying a
    resolution-dependent cost the layer does not have.
    """
    rows = {}
    for name, scale, n in (("720p", 1.0, 20000), ("1080p", 1.5, 20000)):
        ex = SF.ShotFeatureExtractor(MEASUREMENT_POLICY)
        # The two costs are timed SEPARATELY. Dividing total wall time by the event count
        # would charge 20,000 observe calls to a handful of extractions and report an
        # extraction cost roughly 450x the real one.
        t_obs = 0.0
        t_ext = 0.0
        t0 = time.perf_counter()
        n_ev = 0
        for i in range(n):
            phase = i % 900
            _t = time.perf_counter()
            ex.observe(_rec(
                i, i / 60.0,
                shuttle=[100.0 * scale + (i % 50), 50.0 * scale,
                         108.0 * scale + (i % 50), 58.0 * scale] if phase < 700 else None,
                rackets=[(140.0 * scale, 40.0 * scale, 170.0 * scale, 90.0 * scale)]
                if phase < 800 else (),
                players=[_player(tid=1, x=100.0 * scale)] if phase < 850 else (),
                court=(phase < 500), H=IDENT_H if phase < 500 else None))
            t_obs += time.perf_counter() - _t
            if phase in (300, 600):
                _t = time.perf_counter()
                ex.extract({"status": SF.CONTACT_EVENT_CANDIDATE, "event_id": f"e{i}",
                            "start_frame": i - 1, "peak_frame": i, "end_frame": i + 1},
                           60.0)
                t_ext += time.perf_counter() - _t
                n_ev += 1
        wall = time.perf_counter() - t0
        rows[name] = {
            "frames": n, "events": n_ev,
            "observe_ms_per_frame": round(t_obs * 1000.0 / n, 5),
            "extract_ms_per_event": round(t_ext * 1000.0 / max(1, n_ev), 5),
            "combined_ms_per_frame": round(wall * 1000.0 / n, 5),
            "fps_equivalent": round(n / max(wall, 1e-9), 1),
            "vram_delta_mb": 0,
            "device": "CPU",
        }
        print(f"  {name:<7} observe {rows[name]['observe_ms_per_frame']} ms/frame  "
              f"extract {rows[name]['extract_ms_per_event']} ms/event  "
              f"combined {rows[name]['combined_ms_per_frame']} ms/frame")
    doc = {"shot_feature_accuracy": "NOT_MEASURED",
           "measurement_policy": dict(MEASUREMENT_POLICY),
           "measurement_policy_disclosure": POLICY_DISCLOSURE,
           "stages": rows,
           "vram_delta_mb": 0,
           "device": "CPU only - the extractor loads no model and reads no pixel",
           "end_to_end_claim": "NONE. At this cost the delta is far inside GPU variance "
                               "and the harness runs no detector, so no end-to-end speed "
                               "difference is claimed in either direction.",
           "resolution_note": "the two rows differ only in coordinate magnitude. The "
                              "extractor is resolution-independent by construction, and "
                              "reporting a resolution-dependent cost it does not have "
                              "would be inventing a number."}
    write(os.path.join(OUT, "benchmark.json"), doc)
    return 0


# ==================================================================== ARM A/B/C
CHILD = r'''
import json, os, sys
sys.path.insert(0, r"{here}")
from src.unified_pipeline import UnifiedPerceptionPipeline
from src.config_validation import apply_validated_thresholds
import yaml
payload = json.loads(sys.argv[1])
with open(os.path.join(r"{here}", "config", "unified_pipeline.yaml"), encoding="utf-8") as f:
    cfg = yaml.safe_load(f)
with open(os.path.join(r"{here}", cfg["base_config"]), encoding="utf-8") as f:
    base = yaml.safe_load(f)
cfg["video"] = {{"start_sec": payload["start"], "seconds": payload["seconds"]}}
cfg["output"]["annotated_video"] = False
cfg["benchmark"] = {{"enabled": False, "cuda_sync": False, "warmup_frames": 0}}
# The ONLY difference between the arms.
block = payload["block"]
if block is None:
    cfg.pop("shot_feature_extraction", None)
else:
    cfg["shot_feature_extraction"] = block
apply_validated_thresholds(cfg)
pipe = UnifiedPerceptionPipeline(cfg, base)
out = os.path.join(payload["outdir"], payload["arm"] + ".jsonl")
os.makedirs(payload["outdir"], exist_ok=True)
n = {{"c": 0}}
with open(out, "w", encoding="utf-8") as fh:
    def keep(rec):
        fh.write(json.dumps(rec, sort_keys=True, default=str) + "\n")
        n["c"] += 1
    meta = pipe.run(payload["video"], on_record=keep)
print("@@RESULT@@" + json.dumps({{"records": n["c"], "jsonl": out,
                                  "shot_features": meta.get("shot_features")}},
                                default=str))
'''

ARMS = {
    "A_absent": None,
    "B_disabled": {"enabled": False},
    # ARM C needs the measurement policy: with the shipped nulls, enabling raises.
    "C_observe": {**MEASUREMENT_POLICY, "mode": "experimental", "action": "observe"},
}
ALLOWED_SYSTEM_KEY = "shot_features"


def _run_arm(arm, video, start, seconds, outdir):
    payload = {"arm": arm, "video": video, "start": start, "seconds": seconds,
               "outdir": outdir, "block": ARMS[arm]}
    p = subprocess.run([sys.executable, "-c", CHILD.format(here=HERE),
                        json.dumps(payload)], cwd=HERE, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    text = (p.stdout or "") + (p.stderr or "")
    for line in text.splitlines():
        if line.startswith("@@RESULT@@"):
            return json.loads(line[len("@@RESULT@@"):])
    print(text[-2500:])
    raise SystemExit(f"arm {arm} produced no result")


def _load(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(ln) for ln in f]


def stage_ab(a) -> int:
    seconds = float(a.seconds)
    out: Dict[str, dict] = {}
    for clip, (video, start, why) in CLIPS.items():
        if not os.path.exists(video):
            out[clip] = {"why": why, "skipped": "source video not reachable"}
            print(f"  {clip:<18} SKIPPED")
            continue
        rows = {}
        for arm in ("A_absent", "B_disabled", "C_observe"):
            d = os.path.join(OUT, "ab", clip, arm)
            res = _run_arm(arm, video, start, seconds, d)
            rows[arm] = _load(res["jsonl"])
            if arm == "C_observe":
                rows["C_stats"] = res.get("shot_features")
        A_, B_, C_ = rows["A_absent"], rows["B_disabled"], rows["C_observe"]
        ident = json.dumps(A_, sort_keys=True) == json.dumps(B_, sort_keys=True)
        differing = [i for i, (x, y) in enumerate(zip(A_, B_))
                     if json.dumps(x, sort_keys=True) != json.dumps(y, sort_keys=True)]
        changed, extra = 0, set()
        forbidden_hits = []
        for b, c in zip(B_, C_):
            cc = json.loads(json.dumps(c))
            extra |= set(cc.get("system", {})) - set(b.get("system", {}))
            node = cc.get("system", {}).pop(ALLOWED_SYSTEM_KEY, None)
            if node is not None:
                blob = json.dumps(node)
                for lab in SF.FORBIDDEN_SHOT_LABELS:
                    if f'"{lab}"' in blob:
                        forbidden_hits.append(lab)
            if json.dumps(cc, sort_keys=True) != json.dumps(b, sort_keys=True):
                changed += 1
        out[clip] = {
            "why": why, "frames": len(A_),
            "A_absent_equals_B_disabled": ident,
            "differing_frames": differing[:10],
            "C_existing_production_fields_changed": changed,
            "C_extra_system_keys": sorted(extra),
            "C_extra_keys_permitted": set(extra) <= {ALLOWED_SYSTEM_KEY},
            "C_forbidden_shot_labels": sorted(set(forbidden_hits)),
            "C_shot_feature_stats": rows.get("C_stats"),
            "frame_counts_equal": len({len(A_), len(B_), len(C_)}) == 1,
            "ok": (ident and changed == 0 and set(extra) <= {ALLOWED_SYSTEM_KEY}
                   and not forbidden_hits and len({len(A_), len(B_), len(C_)}) == 1),
        }
        print(f"  {clip:<18} A==B {ident}  C fields changed {changed}  extra "
              f"{sorted(extra)}  forbidden {sorted(set(forbidden_hits))}")
    doc = {"shot_feature_accuracy": "NOT_MEASURED",
           "arms": {"A": "shot_feature_extraction block ABSENT",
                    "B": "block present, enabled: false",
                    "C": "enabled, mode experimental, action observe"},
           "measurement_policy": dict(MEASUREMENT_POLICY),
           "measurement_policy_disclosure": POLICY_DISCLOSURE,
           "permitted_additive_system_key": ALLOWED_SYSTEM_KEY,
           "clips": out,
           "verdict": ("PASS" if all(c.get("ok") for c in out.values()
                                     if "skipped" not in c)
                       and any("skipped" not in c for c in out.values()) else "FAIL")}
    write(os.path.join(OUT, "arm_abc.json"), doc)
    print(f"  VERDICT: {doc['verdict']}")
    return 0 if doc["verdict"] == "PASS" else 3


# ==================================================================== negative control
def stage_control(a) -> int:
    """
    The football clip, through ARM C. Nothing badminton may be fabricated from it.
    """
    clip = "video21_amateur"
    video, start, why = CLIPS[clip]
    if not os.path.exists(video):
        write(os.path.join(OUT, "negative_control.json"),
              {"skipped": "source video not reachable"})
        return 0
    d = os.path.join(OUT, "control", clip)
    res = _run_arm("C_observe", video, start, float(a.seconds), d)
    recs = _load(res["jsonl"])
    nodes = [r["system"]["shot_features"] for r in recs
             if "shot_features" in (r.get("system") or {})]
    blob = json.dumps(nodes)
    court_values = sum(1 for n in nodes
                       for c in (n.get("court_geometry") or {}).values()
                       if c.get("value") is not None)
    doc = {
        "clip": clip, "why": why, "frames": len(recs),
        "shot_feature_records": len(nodes),
        "status_counts": {s: sum(1 for n in nodes if n["feature_status"] == s)
                          for s in SF.FEATURE_STATUSES},
        "forbidden_shot_labels_present": sorted(
            {lab for lab in SF.FORBIDDEN_SHOT_LABELS if f'"{lab}"' in blob}),
        "hitter_claim_present": "hitter" in blob,
        "confirmed_contact_present": "confirmed_contact" in blob,
        "court_geometry_values_emitted": court_values,
        "unavailable_features_reported": sum(
            len(n.get("unavailable_features") or []) for n in nodes),
        "stats": res.get("shot_features"),
        "expectation": "no badminton semantics, no shot type, no hitter claim, no court "
                       "coordinates without a validated homography, and unavailable "
                       "features reported explicitly",
    }
    doc["verdict"] = ("PASS" if not doc["forbidden_shot_labels_present"]
                      and not doc["hitter_claim_present"]
                      and not doc["confirmed_contact_present"] else "FAIL")
    write(os.path.join(OUT, "negative_control.json"), doc)
    print(f"  records {len(nodes)}  forbidden {doc['forbidden_shot_labels_present']}  "
          f"court values {court_values}  VERDICT: {doc['verdict']}")
    return 0 if doc["verdict"] == "PASS" else 3


def stage_ab_summarise(a) -> int:
    """
    Recompute the ARM verdict from arm output ALREADY ON DISK.

    The arms are the expensive part and they really ran; this stage only performs the
    comparison, so a parent process that dies after the last arm does not cost another
    forty minutes of detector time. It refuses to summarise a clip whose three arms are
    not all present, rather than quietly reporting a verdict over two of them.
    """
    out: Dict[str, dict] = {}
    for clip, (video, start, why) in CLIPS.items():
        d = os.path.join(OUT, "ab", clip)
        paths = {arm: os.path.join(d, arm, arm + ".jsonl")
                 for arm in ("A_absent", "B_disabled", "C_observe")}
        if not all(os.path.exists(p) for p in paths.values()):
            out[clip] = {"why": why, "skipped": "arms not all present on disk"}
            print(f"  {clip:<18} SKIPPED (incomplete)")
            continue
        A_, B_, C_ = (_load(paths[k]) for k in ("A_absent", "B_disabled", "C_observe"))
        ident = json.dumps(A_, sort_keys=True) == json.dumps(B_, sort_keys=True)
        differing = [i for i, (x, y) in enumerate(zip(A_, B_))
                     if json.dumps(x, sort_keys=True) != json.dumps(y, sort_keys=True)]
        changed, extra, forbidden_hits, statuses = 0, set(), [], {}
        for b, c in zip(B_, C_):
            cc = json.loads(json.dumps(c))
            extra |= set(cc.get("system", {})) - set(b.get("system", {}))
            node = cc.get("system", {}).pop(ALLOWED_SYSTEM_KEY, None)
            if node is not None:
                statuses[node["feature_status"]] = statuses.get(
                    node["feature_status"], 0) + 1
                blob = json.dumps(node)
                for lab in SF.FORBIDDEN_SHOT_LABELS:
                    if f'"{lab}"' in blob:
                        forbidden_hits.append(lab)
            if json.dumps(cc, sort_keys=True) != json.dumps(b, sort_keys=True):
                changed += 1
        out[clip] = {
            "why": why, "frames": len(A_),
            "A_absent_equals_B_disabled": ident,
            "differing_frames": differing[:10],
            "C_existing_production_fields_changed": changed,
            "C_extra_system_keys": sorted(extra),
            "C_extra_keys_permitted": set(extra) <= {ALLOWED_SYSTEM_KEY},
            "C_forbidden_shot_labels": sorted(set(forbidden_hits)),
            "C_shot_feature_stats": {"status_counts": statuses},
            "frame_counts_equal": len({len(A_), len(B_), len(C_)}) == 1,
            "ok": (ident and changed == 0 and set(extra) <= {ALLOWED_SYSTEM_KEY}
                   and not forbidden_hits and len({len(A_), len(B_), len(C_)}) == 1),
        }
        print(f"  {clip:<18} A==B {ident}  C fields changed {changed}  extra "
              f"{sorted(extra)}  forbidden {sorted(set(forbidden_hits))}  {statuses}")
    doc = {"shot_feature_accuracy": "NOT_MEASURED",
           "arms": {"A": "shot_feature_extraction block ABSENT",
                    "B": "block present, enabled: false",
                    "C": "enabled, mode experimental, action observe"},
           "measurement_policy": dict(MEASUREMENT_POLICY),
           "measurement_policy_disclosure": POLICY_DISCLOSURE,
           "permitted_additive_system_key": ALLOWED_SYSTEM_KEY,
           "summarised_from_disk": True,
           "clips": out,
           "verdict": ("PASS" if all(c.get("ok") for c in out.values()
                                     if "skipped" not in c)
                       and any("skipped" not in c for c in out.values()) else "FAIL")}
    write(os.path.join(OUT, "arm_abc.json"), doc)
    print(f"  VERDICT: {doc['verdict']}")
    return 0 if doc["verdict"] == "PASS" else 3


STAGES = [("ab", stage_ab), ("ab-summarise", stage_ab_summarise), ("determinism", stage_determinism), ("soak", stage_soak),
          ("benchmark", stage_benchmark), ("control", stage_control)]


def main() -> int:
    ap = argparse.ArgumentParser()
    for n, _ in STAGES:
        ap.add_argument(f"--{n}", action="store_true", dest=n.replace("-", "_"))
    ap.add_argument("--frames", type=int, default=54000)
    ap.add_argument("--seconds", type=float, default=4.0)
    a = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)
    ran = 0
    for n, fn in STAGES:
        if getattr(a, n.replace("-", "_")):
            print(f"\n== {n} ==")
            rc = fn(a)
            ran += 1
            if rc:
                return rc
    if not ran:
        ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
