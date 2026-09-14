"""
INDEPENDENT ATTRIBUTION EVENT MINING on newly registered footage.

    python scripts/mine_attribution_events.py --select     declare the clip sample
    python scripts/mine_attribution_events.py --capture    run the FIXED pipeline
    python scripts/mine_attribution_events.py --mine       group frames into events
    python scripts/mine_attribution_events.py --content    content-role validation

NOTHING HERE TUNES ANYTHING. The miner runs the shipped configuration with the existing
measurement-harness policy, unchanged and re-declared in every artefact. No threshold is
inspected against this footage, and no candidate is chosen by hand.
"""
from __future__ import annotations

import argparse
import collections
import copy
import json
import os
import sys
from typing import Dict, List, Optional

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import yaml                                                              # noqa: E402

from src.components import player_racket_attribution as A                # noqa: E402
from src.eval import attribution_footage as F                            # noqa: E402
from src.eval import attribution_ground_truth as G                       # noqa: E402
from scripts.eval_player_racket_attribution import (                     # noqa: E402
    MEASUREMENT_POLICY, MEASUREMENT_EVENT_POLICY, POLICY_DISCLOSURE)
from scripts.audit_attribution_footage import (                          # noqa: E402
    OUT as FOOT_OUT, REGISTRY_PATH, DECLARED_ROLE)

OUT = os.path.join(HERE, "outputs", "attribution_independent")
CAPTURE = os.path.join(OUT, "capture")

# ---------------------------------------------------------------- declared sample rule
# Declared BEFORE any clip was decoded by the pipeline and before any prediction existed.
SELECTION_RULE = {
    "unit": "RECORDING SESSION, then clip",
    "rule": "every session contributes up to `per_session` clips, taken in CLIP-ID order",
    "why_label_independent":
        "clip ids are built from the shot folder and the file's own numeric suffix, both "
        "fixed by the dataset publisher before this repository existed. The order depends "
        "on nothing this pipeline computes - not a score, not a candidate count, not a "
        "status - so a prefix of it cannot select for easy cases.",
    "per_session": 3,
    "max_clips": 48,
    "breadth_over_depth":
        "three clips from many sessions beats many clips from one. The session is the "
        "independent unit - clips inside one share court, camera and lighting - so a "
        "fourth clip from a session already represented adds almost no independent "
        "evidence, while a first clip from a new session adds a great deal.",
    "declared_before_capture": "revised from 8/96 to 3/48 BEFORE any clip was decoded by "
                               "the pipeline and before any prediction existed. Nothing "
                               "about the footage informed the change.",
}

CONFIG_OVERRIDE = {
    "what": "racket_association.enabled false -> true",
    "why": "the miner needs the association record as one evidence channel, exactly as "
           "the existing capture corpus does",
    "thresholds": "UNCHANGED - the locked validation-selected operating point already in "
                  "config/unified_pipeline.yaml",
    "production_impact": "none. The shipped file still reads enabled: false; the override "
                         "is applied to an in-memory deep copy.",
}


def write(path, doc):
    bad = G.non_finite(doc)
    if bad:
        raise F.FootageError(f"refusing to write {path}: non-finite at {bad[:4]}")
    G.write_json(path, doc)
    print(f"-> {os.path.relpath(path, HERE)}")


def _registry() -> dict:
    doc = G.read_json(REGISTRY_PATH)
    if not doc:
        raise F.FootageError("no footage registry; run audit_attribution_footage --register")
    return doc


# ==================================================================== 1. SELECT
def stage_select(a) -> int:
    reg = _registry()
    audit = G.read_json(os.path.join(HERE, "ATTRIBUTION_FOOTAGE_LEAKAGE_AUDIT.json")) or {}
    ses = G.read_json(os.path.join(FOOT_OUT, "sessions.json")) or {}
    eligible = set(audit.get("frozen_eligible_clips") or reg["videos"])
    by_session: Dict[str, List[str]] = collections.defaultdict(list)
    for cid, sid in (ses.get("clip_to_session") or {}).items():
        if cid in eligible:
            by_session[sid].append(cid)
    if not by_session:                              # sessions not yet computed
        by_session["session_unknown"] = sorted(eligible)

    chosen: List[str] = []
    per_res: Dict[str, int] = collections.Counter()
    for sid in sorted(by_session):
        for cid in sorted(by_session[sid])[:SELECTION_RULE["per_session"]]:
            if len(chosen) >= SELECTION_RULE["max_clips"]:
                break
            chosen.append(cid)
            per_res[reg["videos"][cid]["resolution"]] += 1
    doc = {
        "selection_rule": SELECTION_RULE,
        "declared_before_any_pipeline_run": True,
        "sessions_available": len(by_session),
        "clips_available": len(eligible),
        "clips_selected": len(chosen),
        "selected": chosen,
        "selected_per_session": {s: sorted(set(by_session[s]) & set(chosen))
                                 for s in sorted(by_session)},
        "selected_by_resolution": dict(sorted(per_res.items())),
        "built_at_local_time": F.now_local(),
    }
    write(os.path.join(OUT, "selection.json"), doc)
    print(f"  {len(chosen)} clips from {len(by_session)} sessions  "
          f"{json.dumps(doc['selected_by_resolution'])}")
    return 0


# ==================================================================== 2. CAPTURE
def _load_cfg():
    with open(os.path.join(HERE, "config", "unified_pipeline.yaml"), encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    with open(os.path.join(HERE, cfg["base_config"]), encoding="utf-8") as f:
        base = yaml.safe_load(f)
    cfg = copy.deepcopy(cfg)
    base["detector"]["min_confidence"] = cfg["detector_overrides"]["person_min_confidence"]
    cfg["output"]["annotated_video"] = False
    cfg["benchmark"] = {"enabled": False, "cuda_sync": False, "warmup_frames": 0}
    cfg["racket_association"]["enabled"] = True          # the ONE documented override
    return cfg, base


def stage_capture(a) -> int:
    from src.unified_pipeline import UnifiedPerceptionPipeline
    from src.config_validation import apply_validated_thresholds
    reg = _registry()
    sel = G.read_json(os.path.join(OUT, "selection.json"))
    if not sel:
        raise F.FootageError("run --select first; the sample must be declared before "
                             "anything is decoded")
    os.makedirs(CAPTURE, exist_ok=True)
    cfg, base = _load_cfg()
    stats: Dict[str, dict] = {}
    todo = [c for c in sel["selected"]
            if not os.path.exists(os.path.join(CAPTURE, f"{c}.jsonl"))]
    print(f"  {len(todo)} clip(s) to capture")
    for i, cid in enumerate(todo, 1):
        row = reg["videos"][cid]
        c = copy.deepcopy(cfg)
        apply_validated_thresholds(c)
        pipe = UnifiedPerceptionPipeline(c, copy.deepcopy(base))
        recs: List[dict] = []
        pipe.run(row["path"], on_record=recs.append)
        with open(os.path.join(CAPTURE, f"{cid}.jsonl"), "w", encoding="utf-8") as f:
            for r in recs:
                f.write(json.dumps(r) + "\n")
        stats[cid] = _clip_stats(recs)
        if i % 10 == 0 or i == len(todo):
            print(f"  {i}/{len(todo)}  {cid}  frames {stats[cid]['frames']}")
    old = G.read_json(os.path.join(OUT, "capture_stats.json")) or {}
    old.update(stats)
    write(os.path.join(OUT, "capture_stats.json"), old)
    write(os.path.join(OUT, "capture_manifest.json"), {
        "config_override": CONFIG_OVERRIDE,
        "measurement_policy": dict(MEASUREMENT_POLICY),
        "measurement_policy_disclosure": POLICY_DISCLOSURE,
        "clips": sorted(old),
        "built_at_local_time": F.now_local()})
    return 0


def _clip_stats(recs) -> dict:
    s = collections.Counter()
    players = 0
    for r in recs:
        s["frames"] += 1
        pl = r.get("players") or []
        rk = r.get("rackets") or []
        players += len(pl)
        s["rackets"] += len(rk)
        s["court_valid"] += int(bool((r.get("court") or {}).get("valid")))
        s["frames_with_shuttle"] += int(r.get("shuttle") is not None)
        s["frames_multi_player"] += int(len(pl) > 1)
        for p in pl:
            s[f"prov_{p.get('provenance')}"] += 1
    n = max(1, s["frames"])
    return {**{k: int(v) for k, v in s.items()},
            "mean_players_per_frame": round(players / n, 3),
            "court_valid_rate": round(s["court_valid"] / n, 4)}


# ==================================================================== 3. CONTENT
def stage_content(a) -> int:
    stats = G.read_json(os.path.join(OUT, "capture_stats.json")) or {}
    # `_clip_stats` publishes the racket count as `rackets`; the validator reads
    # `racket_detections`. Reading the wrong key made every clip fail with zero rackets
    # while 2,262 were actually detected - a check that fails vacuously is worse than no
    # check, because it looks like a finding.
    rows = {cid: F.validate_content_role(
        cid, DECLARED_ROLE, {**ev, "racket_detections": ev.get("rackets", 0)})
        for cid, ev in sorted(stats.items())}
    supported = [c for c, r in rows.items() if r["counts_toward_badminton_diversity"]]
    doc = {"declared_role": DECLARED_ROLE, "clips": rows,
           "counts_toward_badminton_diversity": sorted(supported),
           "excluded": sorted(set(rows) - set(supported)),
           "rule": rows[next(iter(rows))]["rule"] if rows else None,
           "built_at_local_time": F.now_local()}
    write(os.path.join(OUT, "content_roles.json"), doc)
    print(f"  {len(supported)}/{len(rows)} clips support the declared badminton role")
    return 0


# ==================================================================== 4. MINE
CORPUS_CONSTANTS = {
    "max_gap_frames": {"value": 5, "origin": "MANUALLY_CONFIGURED",
                       "why": "the attribution layer's own temporal_expiry_frames"},
    "min_incident_spacing_frames": {
        "value": 30, "origin": "MANUALLY_CONFIGURED",
        "why": "one second at 30 fps, applied GLOBALLY across every stratum at once"},
    "context_frames": {"value": 6, "origin": "MANUALLY_CONFIGURED",
                       "why": "0.2 s either side of the peak"},
    "candidate_gap_max_player_heights": {
        "value": 1.0, "origin": "MANUALLY_CONFIGURED",
        "why": "four times looser than the layer's own 0.25 gate, so rackets the layer "
               "rejects stay in the corpus"},
}


def stage_mine(a) -> int:
    import glob
    rows: List[dict] = []
    preds: Dict[str, dict] = {}
    per_clip = collections.Counter()
    for path in sorted(glob.glob(os.path.join(CAPTURE, "*.jsonl"))):
        cid = os.path.splitext(os.path.basename(path))[0]
        at = A.PlayerRacketAttributor(MEASUREMENT_POLICY)
        with open(path, encoding="utf-8") as f:
            for line in f:
                rec = json.loads(line)
                players = rec.get("players") or []
                rackets = rec.get("rackets") or []
                fi = int(rec["frame_index"])
                out = at.attribute(players, rackets, fi)
                if not rackets:
                    continue
                for p, r in zip(players, out):
                    tid = p.get("local_track_id")
                    if tid is None or not isinstance(r, dict):
                        continue
                    gaps = []
                    for j, det in enumerate(rackets):
                        geo = A.geometry_score(det.get("bbox"), p.get("bbox"), 0.6, 0.0)
                        if geo is not None:
                            gaps.append((float(geo.gap_player_heights), j))
                    if not gaps:
                        continue
                    gap, j = min(gaps)
                    if gap > CORPUS_CONSTANTS[
                            "candidate_gap_max_player_heights"]["value"]:
                        continue
                    rows.append({"clip_id": cid, "frame_index": fi,
                                 "player_track_id": int(tid), "status": r["status"],
                                 "racket_index": j, "gap_norm": gap,
                                 "contact_event_id": None})
                    preds[f"{cid}|{tid}|{fi}"] = {
                        "status": r["status"],
                        "player_track_id": r.get("player_track_id"),
                        "racket_detection_id": r.get("racket_detection_id"),
                        "provenance": p.get("provenance"),
                        "confirmed": bool(p.get("confirmed")),
                        "n_players": len(players), "n_rackets": len(rackets),
                        "pose_status": ((p.get("pose") or {}).get("status")),
                        "reason_codes": list(r.get("reason_codes") or []),
                    }
                    per_clip[cid] += 1
    inc = G.group_incidents(rows, CORPUS_CONSTANTS["max_gap_frames"]["value"],
                            CORPUS_CONSTANTS["min_incident_spacing_frames"]["value"],
                            CORPUS_CONSTANTS["context_frames"]["value"])
    checks = G.assert_one_incident_one_group(inc)
    if not checks["ok"]:
        raise F.FootageError(f"invalid event grouping: {checks['problems'][:4]}")
    ses = G.read_json(os.path.join(FOOT_OUT, "sessions.json")) or {}
    c2s = ses.get("clip_to_session") or {}
    doc = {
        "schema_version": G.SCHEMA_VERSION,
        "corpus_constants": CORPUS_CONSTANTS,
        "measurement_policy": dict(MEASUREMENT_POLICY),
        "measurement_policy_disclosure": POLICY_DISCLOSURE,
        "candidate_rows": len(rows),
        "rows_per_clip": dict(sorted(per_clip.items())),
        "events": [{**i.to_dict(), "session_id": c2s.get(i.clip_id, "session_unknown")}
                   for i in inc],
        "event_count": len(inc),
        "events_per_clip": dict(sorted(collections.Counter(
            i.clip_id for i in inc).items())),
        "events_per_session": dict(sorted(collections.Counter(
            c2s.get(i.clip_id, "session_unknown") for i in inc).items())),
        "events_per_stratum": dict(sorted(collections.Counter(
            i.sampling_stratum for i in inc).items())),
        "grouping_checks": checks,
        "cross_stratum_rule":
            "strata are assigned to INCIDENTS, never to frames, and spacing is applied "
            "globally across all strata at once. A model positive and a model negative one "
            "frame apart cannot become two evaluation samples.",
        "built_at_local_time": F.now_local(),
    }
    write(os.path.join(HERE, "ATTRIBUTION_EVENT_GROUPS.json"), doc)
    write(os.path.join(OUT, "predictions.json"), preds)
    print(f"  rows {len(rows)}  events {len(inc)}  clips {len(per_clip)}  "
          f"{json.dumps(doc['events_per_stratum'])}")
    return 0


STAGES = [("select", stage_select), ("capture", stage_capture),
          ("content", stage_content), ("mine", stage_mine)]


def main() -> int:
    ap = argparse.ArgumentParser()
    for n, _ in STAGES:
        ap.add_argument(f"--{n}", action="store_true")
    a = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)
    ran = 0
    for n, fn in STAGES:
        if getattr(a, n):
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
