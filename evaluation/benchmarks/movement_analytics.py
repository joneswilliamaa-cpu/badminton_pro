"""
Movement and court analytics benchmark (SYNTHETIC_ONLY).

The dashboard's per-player movement figures come from src/doubles_slots/run.py:resolve, which
assigns canonical slots and runs the project's PlayerPerformanceAnalytics (kinematic validation
on) over the stored frame records. This benchmark writes generated records whose player paths are
known exactly to a temporary JSONL (never under outputs/analysis) and compares what resolve
reports with the true values:

  distance travelled, average and peak speed, court-zone shares (front/mid/back by distance from
  the net), with exact positions, with position jitter (the homography's frame-to-frame noise),
  with missing frames, at 25 fps, and with an invalid court on every frame. The invariant: an
  invalid court must yield no physical distance or speed.
"""
from __future__ import annotations

import copy
import json
import os
import shutil
import tempfile
import time
from typing import Dict, List

import numpy as np

from evaluation import core as C
from evaluation.synthetic import players as SP

ZONES = (("front", 0.0, 1.98), ("mid", 1.98, 4.7), ("back", 4.7, 99.0))   # metres from the net


def _template():
    from src.contact_events import synthetic_rally as SR
    w = SR.rally()
    rec = copy.deepcopy(w["records"][5])
    player = copy.deepcopy(rec["players"][0])
    player["pose"] = rec["players"][0].get("pose")
    rec["shuttle"] = None
    rec["rackets"] = []
    return rec, player


def _truth(xy: np.ndarray, fps: float) -> Dict:
    step = np.linalg.norm(np.diff(xy, axis=0), axis=1)
    d_net = np.abs(xy[:, 1] - SP.NET)
    zones = {z: float(np.mean((d_net >= lo) & (d_net < hi))) for z, lo, hi in ZONES}
    return {"distance_m": float(step.sum()), "mean_speed_mps": float(step.mean() * fps),
            "peak_speed_mps": float(step.max() * fps), "zone_shares": zones}


def _write(path, xys, fps, *, noise=0.0, drop=0.0, court_valid=True, rng=None, video_id="x"):
    rec0, p0 = _template()
    n = len(next(iter(xys.values())))
    with open(path, "w", encoding="utf-8") as f:
        for i in range(n):
            if drop and rng.random() < drop:
                continue
            r = copy.deepcopy(rec0)
            r["frame_index"] = i
            r["timestamp_seconds"] = i / fps
            r["video_id"] = video_id
            r["court"]["valid"] = bool(court_valid)
            r["system"]["court_valid"] = bool(court_valid)
            r["players"] = []
            for tid, xy in xys.items():
                p = copy.deepcopy(p0)
                x, y = xy[i] + (rng.normal(0, noise, 2) if noise else 0)
                p["local_track_id"] = tid
                p["court_position"] = ({"x": float(x), "y": float(y)} if court_valid else None)
                p["track_age_frames"] = i + 1
                r["players"].append(p)
            f.write(json.dumps(r) + "\n")


def _measured(doc):
    out = {}
    for r in doc["player_records"]:
        mv = r.get("movement") or {}

        def val(k):
            m = mv.get(k)
            return m.get("value") if isinstance(m, dict) else m
        out[r["identity"]["doubles_slot"]["slot"]] = {
            "track_ids": r["identity"]["doubles_slot"]["track_ids"],
            "distance_m": val("cumulative_court_distance_m"),
            "mean_speed_mps": val("mean_court_speed_mps"),
            "median_speed_mps": val("median_court_speed_mps"),
            "peak_speed_mps": val("peak_court_speed_mps"),
            "samples_above_sprint_record": val("court_speed_samples_above_human_sprint_record"),
            "raw_movement_keys": sorted(mv.keys())[:40],
            "statuses": {k: (v.get("status") if isinstance(v, dict) else None)
                         for k, v in mv.items()}}
    return out


def run(cfg: Dict) -> List[Dict]:
    from src.doubles_slots import run as DR
    from streamlit_app.services import doubles_slot_service as DSS
    mc = cfg["movement"]
    acfg = DSS._analytics_cfg()
    tmp = tempfile.mkdtemp(prefix="fullval_movement_")
    results, invariant_violations = {}, 0
    t0 = time.perf_counter()
    try:
        scenarios = [("singles_exact", 30.0, {}), ("singles_jitter_5cm", 30.0, {"noise": 0.05}),
                     ("singles_jitter_15cm", 30.0, {"noise": 0.15}),
                     ("singles_missing_10pct", 30.0, {"drop": 0.10}),
                     ("singles_25fps", 25.0, {}), ("doubles_exact", 30.0, {}),
                     ("singles_invalid_court", 30.0, {"court_valid": False})]
        for name, fps, kw in scenarios:
            rng = np.random.default_rng(int(cfg["seed"]) + len(results))
            sc = SP.scenario("doubles_clean" if name.startswith("doubles") else "singles_clean",
                             rng, frames=int(mc["seconds"] * fps), fps=fps)
            xys = {p.pid: p.xy for p in sc["people"] if p.kind == "player"}
            path = os.path.join(tmp, name + ".jsonl")
            _write(path, xys, fps, rng=rng, video_id=name, **kw)
            mode = "doubles" if name.startswith("doubles") else "singles"
            doc = DR.resolve(path, acfg, video_id=name, mode=mode)
            meas = _measured(doc)
            truth = {}
            for p in sc["people"]:
                if p.kind != "player":
                    continue
                slot = p.half if mode == "singles" else None
                truth[p.pid] = dict(_truth(p.xy, fps), half=p.half)
            rows = []
            for slot, m in meas.items():
                # the records' track id IS the generator's person id, so the slot's own track
                # ids say which true player it measured (one id per slot when identity held)
                tids = m["track_ids"]
                if len(tids) != 1 or tids[0] not in truth:
                    rows.append({"slot": slot, "track_ids": tids,
                                 "note": "slot held by more than one track: not comparable"})
                    continue
                t = truth[tids[0]]
                rel = ((m["distance_m"] - t["distance_m"]) / t["distance_m"]
                       if m["distance_m"] is not None else None)
                rows.append({"slot": slot, "true_distance_m": round(t["distance_m"], 3),
                             "reported_distance_m": m["distance_m"],
                             "distance_relative_error": None if rel is None else round(rel, 4),
                             "true_mean_speed": round(t["mean_speed_mps"], 3),
                             "reported_mean_speed": m["mean_speed_mps"],
                             "true_peak_speed": round(t["peak_speed_mps"], 3),
                             "reported_median_speed": m["median_speed_mps"],
                             "samples_above_sprint_record": m["samples_above_sprint_record"],
                             "reported_peak_speed": m["peak_speed_mps"],
                             "true_zone_shares": {k: round(v, 3) for k, v in t["zone_shares"].items()},
                             "statuses": m["statuses"], "movement_keys": m["raw_movement_keys"]})
                if not kw.get("court_valid", True) and m["distance_m"] is not None:
                    invariant_violations += 1
            results[name] = {"fps": fps, "mode": mode, "players": rows,
                             "fps_detected_by_resolver": doc["fps"],
                             "analytics_failed_frames": doc["analytics"]["failed_frames"],
                             "slot_identity_status": {s: q.get("identity_status") for s, q in
                                                      doc["quality"]["slots"].items()}}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    rec = C.new_record("movement_analytics", model_id=None, model_sha256=None, config=mc,
                       dataset_id="synthetic:movement_paths",
                       dataset_provenance="SYNTHETIC_GENERATED (evaluation/synthetic/players.py)",
                       data_kind="SYNTHETIC", ground_truth_version=SP.GENERATOR_VERSION,
                       include_torch=False)
    rec["metrics"] = {"scenarios": results,
                      "distance_reported_on_invalid_court": invariant_violations}
    rec["frame_count"] = int(sum(mc["seconds"] * r["fps"] for r in results.values()))
    rec["processing_seconds"] = round(time.perf_counter() - t0, 2)
    rec["failure_count"] = invariant_violations
    rec["acceptance"] = C.acceptance(
        {"distance_reported_on_invalid_court": invariant_violations}, "movement_analytics")
    rec["limitations"] = [
        "court positions are given directly: homography error is modelled only as jitter",
        "real movement accuracy (against motion capture or measured marks): "
        "NOT_EVALUATED_NO_ELIGIBLE_DATA"]
    rec["evidence"] = ["src/doubles_slots/run.py:resolve", "src/components/player_performance.py"]
    C.decide(rec, "SYNTHETIC_ONLY")
    return [rec]
