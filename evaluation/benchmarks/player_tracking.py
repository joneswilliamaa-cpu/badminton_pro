"""
Player tracking and canonical identity benchmark (SYNTHETIC_ONLY).

Each scenario's detector output (evaluation/synthetic/players.py) is stepped through the REAL
production chain, frame by frame:

    PlayerTrackerComponent (ByteTrackCourt + RecoveryGate + PlayerFilter)   raw tracker ids
      -> player records as src/unified_pipeline.py:_player_record builds them
      -> src/doubles_slots SlotAssigner (singles: S1/S2 = near/far, doubles: D1-D4)  canonical slots

and scored against the generator's identities, separately for:
  1. detector output      (recall of visible players)
  2. raw tracker ids      (MOTA / IDF1 / HOTA, ID switches, fragmentation), OBSERVED records only
                           (Kalman predictions are counted separately, never as detections)
  3. canonical slots      (IDF1 over slot labels, slots held per player, duplicate slots,
                           non-players given a slot)
  4. team / court half    (slot half vs the player's true half; tracker court_half likewise)

The project names singles slots S1 (near) / S2 (far); the brief's P1/P2 correspond to them.
"""
from __future__ import annotations

import time
import zlib
from collections import Counter, defaultdict
from typing import Dict, List

import numpy as np

from evaluation import core as C
from evaluation.metrics import tracking_metrics as TM
from evaluation.metrics.detection_metrics import iou
from evaluation.synthetic import players as SP

SLOT_NAMES = {"doubles": {"near": "D1", "near2": "D2", "far": "D3", "far2": "D4"},
              "singles": {"near": "S1", "far": "S2"}}


def _run_scenario(name: str, base_cfg: Dict, tcfg: Dict, rng) -> Dict:
    from player_tracking.court_mapper import CourtFrame
    from player_tracking.schemas import Detection
    from src.components.player_tracker import PlayerTrackerComponent
    from src.doubles_slots.assign import LAYOUTS, SlotAssigner

    sc = SP.scenario(name, rng, frames=tcfg["frames_per_scenario"], fps=tcfg["fps"])
    mode = "doubles" if sc["doubles"] else "singles"
    trk = PlayerTrackerComponent(base_cfg, fps=sc["fps"], frame_wh=sc["frame_wh"],
                                 enable_recovery=True, enable_continuity=False)
    slots = SlotAssigner(layout=LAYOUTS[mode])
    gt_players, det_frames, obs, rep, canon = {}, {}, {}, {}, {}
    kinds, halves = {}, {}
    n_pred_records = n_obs_records = 0
    tracker_half_ok = tracker_half_n = 0
    nonplayer_slot_frames = 0
    dup_slot_frames = 0
    t0 = time.perf_counter()
    for f, H, dets, gt in SP.frames(sc, rng, box_noise_px=tcfg["detector_box_noise_px"]):
        Hi = np.linalg.inv(H)
        court = CourtFrame(True, 0.03, 24, 0.9, Hi, H, "")
        for g in gt:
            kinds[g["pid"]] = g["kind"]
            halves[g["pid"]] = g["half"]
        gt_players[f] = [(g["pid"], g["box"]) for g in gt if g["kind"] == "player"]
        det_frames[f] = [(0, d[0]) for d in dets]
        detections = [Detection(tuple(b), c) for b, c in dets]
        tracks = trk.update(detections, f, court, is_shot_boundary=False)
        trk.filter_players(tracks, court_valid=True)
        reported = trk.reportable(tracks, include_non_players=False)
        players = []
        obs[f], rep[f] = [], []
        for t in reported:
            box = list(map(float, t.last_bbox if t.time_since_update == 0 else t.bbox))
            predicted = t.time_since_update > 0
            n_pred_records += predicted
            n_obs_records += (not predicted)
            rep[f].append((int(t.track_id), box))
            if not predicted:
                obs[f].append((int(t.track_id), box))
            foot = ((box[0] + box[2]) / 2, box[3])
            cxy = court.image_to_court(foot)
            players.append({"local_track_id": int(t.track_id), "bbox": box,
                            "confidence": None if predicted else t.detector_confidence,
                            "is_player": PlayerTrackerComponent.classification(t),
                            "court_position": {"x": cxy[0], "y": cxy[1]} if cxy else None})
            if getattr(t, "court_half", None) and not predicted:
                m = max(gt, key=lambda g: iou(g["box"], box), default=None)
                if m and m["kind"] == "player" and iou(m["box"], box) >= 0.5:
                    tracker_half_n += 1
                    tracker_half_ok += (t.court_half == m["half"])
        assigned = slots.observe({"frame_index": f, "court": {"valid": True},
                                  "players": players})
        by_tid = {p["local_track_id"]: p["bbox"] for p in players}
        canon[f] = []
        tids = Counter(tid for tid, _ in assigned.values())
        dup_slot_frames += any(c > 1 for c in tids.values())
        for slot, (tid, _method) in assigned.items():
            b = by_tid.get(tid)
            if b is None:
                continue
            canon[f].append((SLOT_NAMES[mode][slot], b))
            m = max(gt, key=lambda g: iou(g["box"], b), default=None)
            if m and iou(m["box"], b) >= 0.5 and m["kind"] != "player":
                nonplayer_slot_frames += 1
    seconds = time.perf_counter() - t0
    # 1. detector
    det = TM.clear_mot(gt_players, {f: [(i, b) for i, (_, b) in enumerate(v)]
                                    for f, v in det_frames.items()})
    # 2. raw tracker, observed only; and as reported (predictions included)
    raw_obs = TM.all_metrics(gt_players, obs)
    raw_rep = TM.all_metrics(gt_players, rep)
    # 3. canonical slots: label ids for the metric
    lab = {s: k for k, s in enumerate(sorted({s for v in canon.values() for s, _ in v}))}
    canon_ids = {f: [(lab[s], b) for s, b in v] for f, v in canon.items()}
    can = TM.all_metrics(gt_players, canon_ids)
    held = defaultdict(Counter)                      # player -> slot -> frames
    half_ok = half_n = 0
    for f, v in canon.items():
        for s, b in v:
            m = max(gt_players.get(f, []), key=lambda g: iou(g[1], b), default=None)
            if m and iou(m[1], b) >= 0.5:
                held[m[0]][s] += 1
                half_n += 1
                slot_half = "near" if s in ("D1", "D2", "S1") else "far"
                half_ok += (slot_half == halves[m[0]])
    players_n = len({p for v in gt_players.values() for p, _ in v})
    return {
        "scenario": name, "mode": mode, "frames": sc["frames"], "seconds": round(seconds, 3),
        "ms_per_frame": round(1000 * seconds / sc["frames"], 3),
        "people": {k: sum(1 for x in kinds.values() if x == k) for k in set(kinds.values())},
        "detector": {"recall_visible_players": det["coverage"], "missed_boxes": det["fn"]},
        "raw_tracker_observed": _pick(raw_obs),
        "raw_tracker_reported_incl_predictions": _pick(raw_rep),
        "kalman_predicted_records": int(n_pred_records),
        "observed_records": int(n_obs_records),
        "canonical_slots": dict(_pick(can),
                                slots_held_per_player={str(k): dict(v) for k, v in held.items()},
                                players_with_more_than_one_slot=sum(
                                    1 for v in held.values() if len(v) > 1),
                                players_never_slotted=players_n - len(held),
                                duplicate_slot_frames=int(dup_slot_frames),
                                nonplayer_slot_frames=int(nonplayer_slot_frames)),
        "team_half_accuracy_slots": half_ok / half_n if half_n else None,
        "tracker_court_half_accuracy": (tracker_half_ok / tracker_half_n
                                        if tracker_half_n else None),
        "slot_rejections": dict(Counter(r["reason"] for r in slots.rejected)),
    }


def _pick(m):
    keys = ("MOTA", "IDF1", "HOTA", "DetA", "AssA", "id_switches", "fragmentations", "fp", "fn",
            "coverage", "gt_identities", "pred_identities")
    return {k: (round(m[k], 4) if isinstance(m.get(k), float) else m.get(k)) for k in keys}


def run(cfg: Dict) -> List[Dict]:
    from player_tracking.config import load_config
    base = load_config()
    tcfg = cfg["tracking"]
    out = []
    for name in tcfg["scenarios"]:
        rng = np.random.default_rng([int(cfg["seed"]), zlib.crc32(name.encode())])
        m = _run_scenario(name, base, tcfg, rng)
        rec = C.new_record("player_tracking", model_id=None, model_sha256=None,
                           config=dict(tcfg, scenario=name),
                           dataset_id="synthetic:players/" + name,
                           dataset_provenance="SYNTHETIC_GENERATED (evaluation/synthetic/players.py)",
                           data_kind="SYNTHETIC", ground_truth_version=SP.GENERATOR_VERSION,
                           include_torch=False)
        rec["metrics"] = m
        rec["frame_count"] = m["frames"]
        rec["resolution"] = [1280, 720]
        rec["processing_seconds"] = m["seconds"]
        rec["failure_count"] = (m["canonical_slots"]["duplicate_slot_frames"] +
                                m["canonical_slots"]["nonplayer_slot_frames"])
        rec["acceptance"] = C.acceptance(
            {"duplicate_slot_frames": m["canonical_slots"]["duplicate_slot_frames"]},
            "player_tracking")
        rec["limitations"] = [
            "synthetic detector output (no appearance, no real detector errors); measures the "
            "tracker, player filter and slot logic, not the person detector",
            "court calibration is supplied exact (court model not in the loop)",
            "real singles/doubles footage: NOT_EVALUATED_NO_ELIGIBLE_DATA",
            "identity-mode layers (V4-V6, persistent, jersey) are not in this chain; the slot "
            "layer is what every dashboard page uses"]
        rec["evidence"] = ["src/components/player_tracker.py", "src/doubles_slots/assign.py"]
        C.decide(rec, "SYNTHETIC_ONLY")
        out.append(rec)
    return out
