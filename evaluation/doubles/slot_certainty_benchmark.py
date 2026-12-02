"""
Doubles slot identity under occlusion (defect O2). SYNTHETIC_ONLY.

Runs the real tracker and the real slot assigner on generated doubles scenes with exact
identities (evaluation/synthetic/players.py), with `src/doubles_slots/certainty.py` watching.

A slot's ORIGINAL player is whoever it held over its first frames. A later slot-frame is
WRONG when the slot holds a different true player. Today every wrong slot-frame is shown as
if it were right (SILENT). The certainty layer cannot make a wrong frame right; what it can
change is whether a wrong frame is flagged. So the numbers that matter are:

    silent wrong slot-frames      wrong and still marked CERTAIN   (lower is better)
    flagged share                 slot-frames marked UNCERTAIN     (the cost)
    accuracy on CERTAIN frames

    python evaluation/doubles/slot_certainty_benchmark.py
"""
from __future__ import annotations

import collections
import json
import os
import sys
import time
import zlib

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

SEEDS = tuple(range(10))
ANCHOR_FRAMES = 15


def _iou(a, b):
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


def run_scenario(name, seed, base_cfg, tcfg):
    from evaluation.synthetic import players as SP
    from player_tracking.court_mapper import CourtFrame
    from player_tracking.schemas import Detection
    from src.components.player_tracker import PlayerTrackerComponent
    from src.doubles_slots.assign import LAYOUTS, SlotAssigner
    from src.doubles_slots.certainty import SlotCertainty, UNCERTAIN
    rng = np.random.default_rng(zlib.crc32(("%s|%d" % (name, seed)).encode()))
    sc = SP.scenario(name, rng, frames=tcfg["frames_per_scenario"], fps=tcfg["fps"])
    tracker = PlayerTrackerComponent(base_cfg, fps=sc["fps"], frame_wh=sc["frame_wh"],
                                     enable_recovery=True, enable_continuity=False)
    slots, watch = SlotAssigner(layout=LAYOUTS["doubles"]), SlotCertainty()
    rows = []                                   # (frame, slot, true player, uncertain)
    for f, H, dets, gt in SP.frames(sc, rng, box_noise_px=tcfg["detector_box_noise_px"]):
        court = CourtFrame(True, 0.03, 24, 0.9, np.linalg.inv(H), H, "")
        tracks = tracker.update([Detection(tuple(b), c) for b, c in dets], f, court,
                                is_shot_boundary=False)
        tracker.filter_players(tracks, court_valid=True)
        players = []
        for t in tracker.reportable(tracks, include_non_players=False):
            predicted = t.time_since_update > 0
            box = list(map(float, t.last_bbox if not predicted else t.bbox))
            cxy = court.image_to_court(((box[0] + box[2]) / 2, box[3]))
            players.append({"local_track_id": int(t.track_id), "bbox": box,
                            "confidence": None if predicted else t.detector_confidence,
                            "is_player": PlayerTrackerComponent.classification(t),
                            "court_position": {"x": cxy[0], "y": cxy[1]} if cxy else None})
        assigned = slots.observe({"frame_index": f, "court": {"valid": True},
                                  "players": players})
        states = watch.observe(f, assigned, players)
        by_tid = {p["local_track_id"]: p for p in players}
        for slot, (tid, _method) in assigned.items():
            player = by_tid.get(tid)
            if player is None or player["confidence"] is None:
                continue
            best = max((g for g in gt if g["kind"] == "player"),
                       key=lambda g: _iou(g["box"], player["bbox"]), default=None)
            if best is None or _iou(best["box"], player["bbox"]) < 0.5:
                continue
            rows.append((f, slot, best["pid"],
                         states[slot]["identity_state"] == UNCERTAIN))
    first = collections.defaultdict(collections.Counter)
    for f, slot, pid, _u in rows:
        if sum(first[slot].values()) < ANCHOR_FRAMES:
            first[slot][pid] += 1
    original = {slot: counts.most_common(1)[0][0] for slot, counts in first.items()}
    total = wrong = silent = flagged = certain = certain_ok = 0
    for f, slot, pid, uncertain in rows:
        total += 1
        is_wrong = pid != original[slot]
        wrong += is_wrong
        flagged += uncertain
        if not uncertain:
            certain += 1
            certain_ok += (not is_wrong)
            silent += is_wrong
    first_event = watch.events[0]["frame"] if watch.events else None
    return {"slot_frames": total, "wrong": wrong, "silent_wrong_with_layer": silent,
            "flagged": flagged, "certain": certain, "certain_ok": certain_ok,
            "events": [e["reason"] for e in watch.events], "first_event_frame": first_event,
            "frames": sc["frames"]}


def main():
    import yaml
    from evaluation.synthetic import players as SP
    with open(os.path.join(ROOT, "evaluation", "config", "benchmark_config.yaml"),
              encoding="utf-8") as handle:
        cfg = yaml.safe_load(handle)
    tcfg = cfg["tracking"]
    from player_tracking.config import load_config
    base_cfg = load_config()
    names = [n for n in tcfg.get("scenarios", []) if str(n).startswith("doubles")] or \
        [n for n in getattr(SP, "SCENARIOS", []) if str(n).startswith("doubles")]
    started = time.time()
    table = {}
    for name in names:
        runs = [run_scenario(name, seed, base_cfg, tcfg) for seed in SEEDS]
        agg = {k: sum(r[k] for r in runs) for k in ("slot_frames", "wrong",
                                                    "silent_wrong_with_layer", "flagged",
                                                    "certain", "certain_ok")}
        reasons = collections.Counter(e for r in runs for e in r["events"])
        table[name] = {
            "runs": len(runs), "slot_frames": agg["slot_frames"],
            "wrong_slot_frames": agg["wrong"],
            "silent_wrong_without_layer": agg["wrong"],
            "silent_wrong_with_layer": agg["silent_wrong_with_layer"],
            "slot_accuracy_all_frames": round(1 - agg["wrong"] / agg["slot_frames"], 4)
            if agg["slot_frames"] else None,
            "slot_accuracy_on_certain_frames": round(agg["certain_ok"] / agg["certain"], 4)
            if agg["certain"] else None,
            "flagged_share": round(agg["flagged"] / agg["slot_frames"], 4)
            if agg["slot_frames"] else None,
            "runs_with_a_wrong_slot": sum(1 for r in runs if r["wrong"]),
            "runs_flagged": sum(1 for r in runs if r["events"]),
            "runs_wrong_and_never_flagged": sum(1 for r in runs
                                                if r["wrong"] and not r["events"]),
            "uncertainty_reasons": dict(reasons),
            "mean_uncertain_seconds": round(float(np.mean(
                [(r["frames"] - r["first_event_frame"]) / float(tcfg["fps"])
                 for r in runs if r["first_event_frame"] is not None])), 2)
            if any(r["first_event_frame"] is not None for r in runs) else 0.0}
        print(name, json.dumps(table[name]))
    out = {"benchmark": "doubles_slot_certainty", "label": "SYNTHETIC_ONLY",
           "data_kind": "SYNTHETIC", "seeds": list(SEEDS), "scenarios": table,
           "identity_recovery": "NOT_IMPLEMENTED: needs independent (appearance or human) "
                                "evidence; position and motion are not accepted",
           "thresholds_tuned_on_this_benchmark": False,
           "seconds": round(time.time() - started, 1),
           "measured_at": time.strftime("%Y-%m-%dT%H:%M:%S")}
    with open(os.path.join(ROOT, "evaluation", "results", "doubles_slot_certainty.json"), "w",
              encoding="utf-8") as handle:
        json.dump(out, handle, indent=1)
    return out


if __name__ == "__main__":
    main()
