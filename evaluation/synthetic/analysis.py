"""
A complete SYNTHETIC stored analysis (records JSONL + analysis JSON) with known facts, for the AI
Coach and dashboard checks.

The frames are the spliced rally stream of evaluation/benchmarks/rally_segmentation.py (players
with pose, shuttle, court), with each player's COURT POSITION replaced by a smooth generated path
so that movement is non-trivial. Pose and image boxes are untouched, so the contact and stroke
models see the same evidence as in the rally benchmark. Everything is written under a folder the
caller supplies (a temporary folder), never under outputs/analysis.

`isolate(folder)` points the services' storage folders at that folder for the current process,
so caches the dashboard writes (slot documents, scoreboard) land there as well.
"""
from __future__ import annotations

import json
import os
from typing import Any, Dict, Tuple

import numpy as np

from evaluation.synthetic import players as SP

SESSION_ID = "fullval_synthetic_singles"
FPS = 30.0


def isolate(folder: str) -> None:
    from src.doubles_slots import run as DR
    from streamlit_app.services import pipeline_service as PS
    PS.ANALYSIS_DIR = folder
    DR.OUT_DIR = os.path.join(folder, "doubles_slots")
    try:
        from src.scoreboard import store as SB
        SB.CACHE_DIR = os.path.join(folder, "scoreboard")
    except Exception:                                                      # noqa: BLE001
        pass


def build(folder: str, seed: int = 20261112, rallies: int = 8) -> Tuple[Dict[str, Any], Dict]:
    from evaluation.benchmarks import rally_segmentation as RB
    os.makedirs(folder, exist_ok=True)
    rng = np.random.default_rng(seed)
    records, gt, _w = RB.stream(rallies, rng)
    n = len(records)
    sc = SP.scenario("singles_clean", rng, frames=n, fps=FPS)
    paths = {p.half: p.xy for p in sc["people"] if p.kind == "player"}
    # synthetic_rally: track 1 = far (top) half, track 2 = near (bottom) half
    track_half = {1: "far", 2: "near"}
    for i, r in enumerate(records):
        r["video_id"] = SESSION_ID
        for p in r.get("players") or []:
            half = track_half.get(p.get("local_track_id"))
            if half:
                x, y = paths[half][i]
                p["court_position"] = {"x": float(x), "y": float(y)}
    jsonl = os.path.join(folder, SESSION_ID + ".jsonl")
    with open(jsonl, "w", encoding="utf-8", newline="\n") as f:
        for r in records:
            f.write(json.dumps(r, sort_keys=True) + "\n")
    truth = {"frames": n, "seconds": n / FPS, "rallies_generated": len(gt),
             "contacts_generated": sum(g["shots"] for g in gt),
             "distance_m": {}, "zone_shares": {}}
    for half, xy in paths.items():
        step = np.linalg.norm(np.diff(xy, axis=0), axis=1)
        truth["distance_m"][half] = float(step.sum())
        d_net = np.abs(xy[:, 1] - SP.NET)
        truth["zone_shares"][half] = {"front": float(np.mean(d_net < 1.98)),
                                      "mid": float(np.mean((d_net >= 1.98) & (d_net < 4.7))),
                                      "back": float(np.mean(d_net >= 4.7))}
    analysis = {"session_id": SESSION_ID, "video": None, "declared_sport": "badminton",
                "domain_declared": True, "frames": n, "fps": FPS, "match_mode": "singles",
                "width": 1280, "height": 720, "jsonl": jsonl, "players": [], "match": None,
                "stages": {}, "component_failures": {}, "annotated_video": None,
                "synthetic": True,
                "counting_rule": "synthetic evaluation analysis (evaluation/synthetic/analysis.py)"}
    with open(os.path.join(folder, SESSION_ID + ".json"), "w", encoding="utf-8") as f:
        json.dump(analysis, f, indent=1)
    return analysis, truth
