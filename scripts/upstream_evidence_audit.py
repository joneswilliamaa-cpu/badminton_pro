"""
Upstream evidence audit for four-player stroke inference: read-only, label-free, model-free.

    python scripts/upstream_evidence_audit.py [--out PATH]
        default PATH: outputs/upstream_evidence_audit/audit.json

WHAT IT READS (nothing else)
    outputs/contact_stroke/diagnostics/dev_sample_plan.json        the 21 units
    outputs/contact_stroke/diagnostics/perception/<unit>.json.gz   their stored perception
        records (BFMD doubles DEVELOPMENT rallies, registered in the data-usage registry as
        DEVELOPMENT "for read-only evidence diagnostics"). The file's `video` path is never
        read: no video is opened or decoded.
    outputs/contact_stroke/doubles/dry_run.json                    the stored frame size of
        each unit (measured once by the dry run); a unit without it is refused
    outputs/contact_stroke/data_usage_registry.jsonl               a unit that overlaps a
        consumed final test or detector training is refused

WHAT IT NEVER USES
    no label (the BFMD hit and rally annotations are never loaded: anchors are label-free and
    the window is the whole stored span), no model and no checkpoint (the served contact
    detector is not run), no video.

ANCHORS: label-free proxies of contacts, not contacts
    OBSERVED shuttle points whose own trajectory turn (shuttle_trajectory direction_change_deg,
    from observed neighbours in the same fragment) is at least ANCHOR_MIN_TURN_DEG, one per
    event tolerance (5 frames at 30 fps), the sharpest kept. Coverage measured on anchors is
    NOT coverage on contacts, and the served detector's side is absent, so SIDE_CONFLICT
    cannot occur on an anchor.

WHAT IT REPORTS, per unit and pooled (every number with its denominator)
    attribution   doubles_attribution, unchanged, at each anchor: TRACK / UNKNOWN and reasons;
                  the overlap refusals decomposed by the overlapping player's court half and
                  provenance; two COVERAGE-ONLY counterfactuals (never applied, accuracy
                  NOT_EVALUATED): overlap with opposite-half players only, overlap with
                  Kalman-predicted boxes only
    tracks        track count, lengths, box jumps above half a box height per frame (possible
                  switches), duplicated ids, provenance shares
    shuttle       trajectory status counts (PREDICTED and INTERPOLATED are never evidence),
                  missing-run lengths, detected box size in the detector's 640x640 frame
                  against the measured small-shuttle collapse point
    racket        rackets per frame, raw confidence, the research per-frame wrist link
                  (LINKED / AMBIGUOUS / MISSING) of every measured player row, and temporal
                  stability of linked rackets; orientation is UNAVAILABLE
    court         camera shots with and without a validated court, frames and anchors in them

    Accuracy of anything here is NOT_EVALUATED: no eligible ground truth exists.

BASELINE REPRODUCTION (`reproduce`)
    Re-derives the four earlier headline figures from their ORIGINAL stored artifacts
    (attribution coverage and court coverage from the doubles dry run; shuttle recall from the
    small-shuttle audit's per-annotation rows; racket association from its revalidation
    detail; contact precision/recall verified by its results hash), counts only, with each
    figure's denominator, data, and comparability notes.
"""
from __future__ import annotations

import argparse
import collections
import gzip
import json
import math
import os
import statistics
import sys
from typing import Any, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

VERSION = "upstream_evidence_audit/1"
DIAG = os.path.join(ROOT, "outputs", "contact_stroke", "diagnostics")
DEV_PLAN = os.path.join(DIAG, "dev_sample_plan.json")
PERC = os.path.join(DIAG, "perception")
DRY_RUN = os.path.join(ROOT, "outputs", "contact_stroke", "doubles", "dry_run.json")
OUT = os.path.join(ROOT, "outputs", "upstream_evidence_audit", "audit.json")
REFUSED_USAGES = ("CONSUMED_FINAL_TEST", "DETECTOR_TRAINING")
ANCHOR_MIN_TURN_DEG = 45.0          # = research_rules contact_min_direction_change_deg
DETECTOR_FRAME = 640.0              # production resizes every frame to 640 x 640
COLLAPSE_PX_640 = 5.0               # SMALL_OBJECT_RECALL_COLLAPSE_POINT (640-space px)
STEEP_BAND_640 = (4.0, 7.0)         # the measured steep rise of recall with size
JUMP_BOX_HEIGHTS = 0.5              # = research_features max_step_box_heights
NOT_EVALUATED = "NOT_EVALUATED"
# frames without an OBSERVED shuttle, in a row; 1-2 = what the trajectory may interpolate
GAP_BUCKETS = {"1-2": (1, 2), "3-5": (3, 5), "6-10": (6, 10), "11-30": (11, 30),
               "31+": (31, 10 ** 9)}
REACH_BUCKETS = {"<=0.6": (0.0, 0.6), "0.6-1.0": (0.6, 1.0), "1.0-2.0": (1.0, 2.0),
                 ">2.0": (2.0, float("inf"))}


def wilson(k: int, n: int, z: float = 1.96) -> Optional[List[float]]:
    if not n:
        return None
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return [round((c - h) / d, 4), round((c + h) / d, 4)]


def ratio(k: int, n: int) -> Dict[str, Any]:
    return {"k": k, "n": n, "value": round(k / n, 4) if n else None,
            "wilson95_item_level": wilson(k, n)}


def _q(values: Sequence[float], qs=(0.1, 0.5, 0.9)) -> Optional[Dict[str, float]]:
    v = sorted(values)
    if not v:
        return None
    return {"p%d" % int(q * 100): round(v[min(len(v) - 1, int(q * (len(v) - 1) + 0.5))], 3)
            for q in qs}


# ------------------------------------------------------------------ inputs
def load_units(plan_path: str = DEV_PLAN, dry_run_path: str = DRY_RUN,
               used: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """The plan's units with their stored frame size, each checked against the registry."""
    from src.contact_events import data_usage as DU
    plan = json.load(open(plan_path, encoding="utf-8"))
    dry = json.load(open(dry_run_path, encoding="utf-8")).get("development_doubles") or {}
    used = DU.used() if used is None else used
    units, refused = [], []
    for u in plan["units"]:
        key = DU.unit_key("BFMD_DOUBLES", u["match"], u["span"])
        uses = DU.usages_of(key, used)
        bad = sorted(set(uses) & set(REFUSED_USAGES))
        geo = (dry.get(u["unit_id"]) or {}).get("frame_geometry") or {}
        if bad:
            refused.append({"unit_id": u["unit_id"], "reason": "REGISTRY:" + ",".join(bad)})
        elif not (isinstance(geo.get("width"), int) and isinstance(geo.get("height"), int)):
            refused.append({"unit_id": u["unit_id"], "reason": "NO_STORED_FRAME_SIZE"})
        else:
            units.append({"unit_id": u["unit_id"], "match_ref": u["unit_id"].split("_")[1],
                          "registered_as": sorted(uses), "width": geo["width"],
                          "height": geo["height"]})
    return {"units": units, "refused": refused}


def read_records(unit_id: str, perc: str = PERC) -> Dict[str, Any]:
    """Records and fps only. The stored `video` path is dropped unread."""
    g = json.load(gzip.open(os.path.join(perc, unit_id + ".json.gz"), "rt", encoding="utf-8"))
    return {"records": g["records"], "fps": float(g["fps"])}


# ------------------------------------------------------------------ anchors
def anchors(traj: Dict[str, Any], tol: int, min_turn: float = ANCHOR_MIN_TURN_DEG
            ) -> List[Dict[str, Any]]:
    """Label-free contact proxies: sharp turns at OBSERVED points, one per tolerance."""
    cands = sorted(((p["frame"], p["direction_change_deg"]) for p in traj["points"]
                    if p["status"] == "OBSERVED" and isinstance(p.get("direction_change_deg"),
                                                                (int, float))
                    and p["direction_change_deg"] >= min_turn), key=lambda c: (-c[1], c[0]))
    kept: List[tuple] = []
    for f, deg in cands:
        if all(abs(f - k[0]) > tol for k in kept):
            kept.append((f, deg))
    return [{"frame": f, "turn_deg": deg} for f, deg in sorted(kept)]


# ------------------------------------------------------------------ attribution
def overlap_partners(win: Dict[str, Any], chosen: int, frame: int, reach: int
                     ) -> List[Dict[str, Any]]:
    """The players whose boxes touch the chosen player's within +-reach frames (the
    doubles_attribution overlap rule, reproduced to say WHO overlapped)."""
    from src.contact_events import player_evidence as PE
    mine = {o["frame"]: o["bbox"] for p in win["players"] if p["track_id"] == chosen
            for o in p["series"]}
    out = []
    for p in win["players"]:
        if p["track_id"] == chosen:
            continue
        hits = [o for o in p["series"] if abs(o["frame"] - frame) <= reach
                and PE._iou(mine.get(o["frame"]), o["bbox"]) > 0.0]
        if hits:
            out.append({"track_id": p["track_id"],
                        "provenances": sorted({o["provenance"] for o in hits})})
    return out


def attribution_at(pipe, ctx, a: Dict[str, Any]) -> Dict[str, Any]:
    from src.contact_events import doubles_attribution as DA
    from src.contact_events import player_evidence as PE
    f = a["frame"]
    hit = {"event_id": "anchor_%d" % f, "frame_index": f, "contact_status": "TURN_ANCHOR",
           "side": None, "contact_time_s": None}
    rec = pipe.attribute_hitter(hit, ctx)
    reasons = list(rec["unknown_reasons"])
    considered = rec["evidence_refs"]["players_considered"]
    eligible = sorted((r for r in considered if r["eligible"]),
                      key=lambda r: (r["reach_ratio"], r["track_id"]))
    out = {"frame": f, "attribution": rec["attribution"], "reasons": reasons,
           "court": bool(rec["court"]["available"]),
           "tracker": (rec.get("tracker_state") or {}).get("state"),
           "players_in_window": rec["players_in_window"],
           "eligible": len(eligible), "overlap": None,
           "nearest_reach_ratio": min((r["reach_ratio"] for r in considered
                                       if r["reach_ratio"] is not None), default=None),
           "counterfactual_opposite_half_overlap_ignored": False,
           "counterfactual_predicted_overlap_ignored": False}
    if DA.U_OVERLAP in reasons and eligible:
        run = ctx.run_for(f)
        win = PE.window(ctx.by_frame, f, run, ctx.court_for(run))
        chosen = eligible[0]
        partners = overlap_partners(win, chosen["track_id"], f,
                                    DA.DEFAULT_CONFIG["overlap_reach_frames"])
        half = {r["track_id"]: r["court_half"] for r in considered}
        for p in partners:
            h = half.get(p["track_id"])
            p["half"] = ("UNKNOWN" if h is None or chosen["court_half"] is None
                         else "SAME" if h == chosen["court_half"] else "OPPOSITE")
        out["overlap"] = {"partners": partners,
                          "chosen_half_known": chosen["court_half"] is not None}
        only = set(reasons) == {DA.U_OVERLAP}
        out["counterfactual_opposite_half_overlap_ignored"] = bool(
            only and partners and all(p["half"] == "OPPOSITE" for p in partners))
        out["counterfactual_predicted_overlap_ignored"] = bool(
            only and partners and all(p["provenances"] == ["predicted"] for p in partners))
    return out


# ------------------------------------------------------------------ tracks
def track_stats(records: Sequence[dict]) -> Dict[str, Any]:
    rows = collections.defaultdict(dict)
    dup = 0
    prov = collections.Counter()
    for r in records:
        seen = collections.Counter()
        for p in r.get("players") or []:
            tid = p.get("local_track_id")
            if not isinstance(tid, int) or isinstance(tid, bool):
                continue
            seen[tid] += 1
            prov[p.get("provenance")] += 1
            rows[tid][r["frame_index"]] = p
        dup += sum(1 for n in seen.values() if n > 1)
    jumps, lengths = 0, []
    for tid, fr in rows.items():
        fs = sorted(fr)
        lengths.append(len(fs))
        for a, b in zip(fs, fs[1:]):
            ba, bb = fr[a].get("bbox"), fr[b].get("bbox")
            if not (isinstance(ba, list) and isinstance(bb, list) and len(ba) == len(bb) == 4):
                continue
            h = max(ba[3] - ba[1], bb[3] - bb[1])
            step = math.hypot((bb[0] + bb[2] - ba[0] - ba[2]) / 2.0,
                              (bb[1] + bb[3] - ba[1] - ba[3]) / 2.0) / max(1, b - a)
            jumps += int(h > 0 and step > JUMP_BOX_HEIGHTS * h)
    return {"tracks": len(rows), "track_length_frames": _q(lengths),
            "box_jumps_above_half_box_height": jumps, "duplicate_id_frames": dup,
            "row_provenance": dict(prov)}


# ------------------------------------------------------------------ shuttle
def shuttle_stats(ctx, records: Sequence[dict], width: int, height: int) -> Dict[str, Any]:
    pts = ctx.traj["points"]
    status = collections.Counter(p["status"] for p in pts)
    leaks = sum(1 for p in pts if p["status"] != "OBSERVED" and p.get("evidence"))
    runs, run, last_seg = [], 0, None
    for p in pts:
        if p["segment"] != last_seg:
            if run:
                runs.append(run)
            run, last_seg = 0, p["segment"]
        if p["status"] == "OBSERVED":
            if run:
                runs.append(run)
            run = 0
        else:
            run += 1
    if run:
        runs.append(run)
    sx, sy = DETECTOR_FRAME / width, DETECTOR_FRAME / height
    d640 = []
    for p in pts:
        if p["status"] == "OBSERVED" and p.get("bbox"):
            x1, y1, x2, y2 = p["bbox"]
            d640.append(math.sqrt(max(0.0, (x2 - x1) * sx) * max(0.0, (y2 - y1) * sy)))
    lo, hi = STEEP_BAND_640
    return {"points": len(pts), "status_counts": dict(status),
            "observed": ratio(status.get("OBSERVED", 0), len(pts)),
            "non_observed_points_marked_evidence": leaks,
            "missing_run_lengths": _q(runs), "missing_runs": len(runs),
            "missing_runs_by_length": {b: sum(1 for r in runs if lo_ <= r <= hi_)
                                       for b, (lo_, hi_) in GAP_BUCKETS.items()},
            "missing_runs_over_10_frames": sum(1 for r in runs if r > 10),
            "detected_diameter_640px": _q(d640),
            "detected_below_collapse_point": ratio(sum(1 for d in d640
                                                       if d < COLLAPSE_PX_640), len(d640)),
            "detected_in_steep_band": ratio(sum(1 for d in d640 if lo <= d < hi), len(d640)),
            "detection_recall": NOT_EVALUATED,
            "detection_recall_why": "no shuttle ground truth exists for these frames; the 0.68 "
                                    "is a frame-corpus figure (SMALL_SHUTTLE_FAILURE_AUDIT)"}


# ------------------------------------------------------------------ racket
def racket_stats(ctx, measured_rows, fps: float) -> Dict[str, Any]:
    from src.stroke_doubles import research_features as RF
    cfg = RF.DEFAULT_CONFIG
    per_frame = collections.Counter()
    conf = []
    for f, rec in ctx.by_frame.items():
        rk = [r for r in rec.get("rackets") or [] if isinstance(r, dict)]
        per_frame[min(len(rk), 5)] += 1
        conf += [r["confidence"] for r in rk if isinstance(r.get("confidence"), (int, float))]
    states, reasons = collections.Counter(), collections.Counter()
    linked = collections.defaultdict(dict)
    for (tid, f), row in measured_rows.items():
        bb = row["bbox"]
        h = bb[3] - bb[1]
        if h <= 0:
            continue
        L = RF._link(ctx.by_frame.get(f) or {}, row, tid, h, cfg)
        states[L["state"]] += 1
        if L["state"] != RF.LINKED:
            reasons[L["reason"]] += 1
        else:
            linked[tid][f] = (L["centre"], h, L["racket_index"], len(
                (ctx.by_frame.get(f) or {}).get("rackets") or []))
    steps, unstable, flips, pairs = [], 0, 0, 0
    for tid, fr in linked.items():
        fs = sorted(fr)
        for a, b in zip(fs, fs[1:]):
            if b - a != 1:
                continue
            (ca, ha, ia, na), (cb, hb, ib, nb) = fr[a], fr[b]
            s = math.hypot(cb[0] - ca[0], cb[1] - ca[1]) / max(ha, hb)
            steps.append(s)
            unstable += int(s > JUMP_BOX_HEIGHTS)
            pairs += 1
            flips += int(ia != ib and na == nb)
    return {"frames_by_racket_count": {str(k): v for k, v in sorted(per_frame.items())},
            "raw_confidence": _q(conf), "confidence_calibrated": False,
            "player_frames": sum(states.values()), "link_states": dict(states),
            "not_linked_reasons": dict(reasons.most_common()),
            "linked_share": ratio(states.get(RF.LINKED, 0), sum(states.values())),
            "consecutive_linked_pairs": pairs,
            "centre_step_box_heights": _q(steps),
            "steps_above_half_box_height": ratio(unstable, pairs),
            "racket_index_changes_same_count": ratio(flips, pairs),
            "orientation": "UNAVAILABLE: axis-aligned boxes have no orientation",
            "association_accuracy": NOT_EVALUATED}


# ------------------------------------------------------------------ one unit
def audit_unit(unit: Dict[str, Any], records: Sequence[dict], fps: float) -> Dict[str, Any]:
    from src.contact_events.evaluation import tolerance_frames
    from src.stroke_doubles import pipeline as P
    from src.stroke_doubles import research_features as RF
    video = {"fps": fps, "width": unit["width"], "height": unit["height"],
             "match_format": P.DOUBLES}
    pipe = P.DoublesStrokePipeline(config=dict(P.DEFAULTS), backend=None)
    ctx = pipe.build_context(records, video)
    tol = tolerance_frames(fps)
    anc = anchors(ctx.traj, tol)
    att = [attribution_at(pipe, ctx, a) for a in anc]
    measured = {}
    for f, rec in ctx.by_frame.items():
        for p in rec.get("players") or []:
            tid = p.get("local_track_id")
            if isinstance(tid, int) and not isinstance(tid, bool) and \
                    p.get("provenance") in RF.MEASURED_PROVENANCE and RF._box_ok(p.get("bbox")):
                measured[(tid, f)] = p
    shots = ctx.plan["shots"]
    with_court = {s["shot_id"] for s in shots if s.get("status") == "COURT_AVAILABLE"}
    frames_in_court = sum(1 for r in ctx.frames if ((r.get("shot") or {}).get("shot_id")
                                                    in with_court))
    return {"unit_id": unit["unit_id"], "match_ref": unit["match_ref"],
            "registered_as": unit["registered_as"], "frames": len(ctx.by_frame),
            "anchors": att,
            "court": {"shots": len(shots), "shots_with_court": len(with_court),
                      "frames_in_court_shots": frames_in_court,
                      "anchors_with_court": sum(1 for a in att if a["court"])},
            "tracks": track_stats(records),
            "shuttle": shuttle_stats(ctx, records, unit["width"], unit["height"]),
            "racket": racket_stats(ctx, measured, fps)}


# ------------------------------------------------------------------ pooling
def pool(units: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    from src.contact_events import doubles_attribution as DA
    anc = [a for u in units for a in u["anchors"]]
    n = len(anc)
    known = sum(1 for a in anc if a["attribution"] == DA.TRACK)
    reasons = collections.Counter(r for a in anc for r in a["reasons"])
    sole = collections.Counter(a["reasons"][0] for a in anc if len(a["reasons"]) == 1)
    halves = collections.Counter(p["half"] for a in anc if a["overlap"]
                                 for p in a["overlap"]["partners"])
    provs = collections.Counter(",".join(p["provenances"]) for a in anc if a["overlap"]
                                for p in a["overlap"]["partners"])
    no_reach = [a["nearest_reach_ratio"] for a in anc
                if a["reasons"] == [DA.U_NO_REACH] and a["nearest_reach_ratio"] is not None]
    reach_hist = {b: sum(1 for r in no_reach if (lo < r <= hi if lo else r <= hi))
                  for b, (lo, hi) in REACH_BUCKETS.items()}
    cf_half = sum(1 for a in anc if a["counterfactual_opposite_half_overlap_ignored"])
    cf_pred = sum(1 for a in anc if a["counterfactual_predicted_overlap_ignored"])
    by_match = collections.defaultdict(lambda: [0, 0])
    for u in units:
        for a in u["anchors"]:
            by_match[u["match_ref"]][0] += int(a["attribution"] == DA.TRACK)
            by_match[u["match_ref"]][1] += 1
    sh = collections.Counter()
    for u in units:
        sh.update(u["shuttle"]["status_counts"])
    rk, rk_why, gaps = collections.Counter(), collections.Counter(), collections.Counter()
    pairs = unstable = flips = 0
    for u in units:
        rk.update(u["racket"]["link_states"])
        rk_why.update(u["racket"]["not_linked_reasons"])
        gaps.update(u["shuttle"]["missing_runs_by_length"])
        pairs += u["racket"]["consecutive_linked_pairs"]
        unstable += u["racket"]["steps_above_half_box_height"]["k"]
        flips += u["racket"]["racket_index_changes_same_count"]["k"]
    shots = sum(u["court"]["shots"] for u in units)
    wc = sum(u["court"]["shots_with_court"] for u in units)
    frames = sum(u["frames"] for u in units)
    fic = sum(u["court"]["frames_in_court_shots"] for u in units)
    anc_court = sum(u["court"]["anchors_with_court"] for u in units)
    below = sum(u["shuttle"]["detected_below_collapse_point"]["k"] for u in units)
    steep = sum(u["shuttle"]["detected_in_steep_band"]["k"] for u in units)
    ndet = sum(u["shuttle"]["detected_below_collapse_point"]["n"] for u in units)
    return {
        "units": len(units), "matches": len(by_match), "anchors": n,
        "attribution": {
            "coverage_on_anchors": ratio(known, n),
            "coverage_by_match": {m: ratio(k, t) for m, (k, t) in sorted(by_match.items())},
            "abstention_reasons": dict(reasons.most_common()),
            "sole_reason": dict(sole.most_common()),
            "overlap_partner_half": dict(halves), "overlap_partner_provenance": dict(provs),
            "no_reach_only_nearest_reach_ratio": reach_hist,
            "counterfactual_opposite_half_overlap_ignored": {
                **ratio(known + cf_half, n), "added": cf_half,
                "accuracy": NOT_EVALUATED, "applied": False},
            "counterfactual_predicted_overlap_ignored": {
                **ratio(known + cf_pred, n), "added": cf_pred,
                "accuracy": NOT_EVALUATED, "applied": False},
            "identity_accuracy": NOT_EVALUATED,
            "why_not_evaluated": "no eligible hitter ground truth exists for any doubles footage"},
        "shuttle": {"status_counts": dict(sh),
                    "observed": ratio(sh.get("OBSERVED", 0), sum(sh.values())),
                    "non_observed_points_marked_evidence": sum(
                        u["shuttle"]["non_observed_points_marked_evidence"] for u in units),
                    "detected_below_collapse_point": ratio(below, ndet),
                    "detected_in_steep_band": ratio(steep, ndet),
                    "missing_runs_by_length": dict(gaps),
                    "detection_recall": NOT_EVALUATED, "contact_timing_accuracy": NOT_EVALUATED},
        "racket": {"link_states": dict(rk), "not_linked_reasons": dict(rk_why.most_common()),
                   "linked_share": ratio(rk.get("LINKED", 0), sum(rk.values())),
                   "steps_above_half_box_height": ratio(unstable, pairs),
                   "racket_index_changes_same_count": ratio(flips, pairs),
                   "association_accuracy": NOT_EVALUATED},
        "court": {"shots_with_court": ratio(wc, shots),
                  "frames_in_court_shots": ratio(fic, frames),
                  "anchors_with_court": ratio(anc_court, n)},
    }


# ------------------------------------------------------------------ the earlier figures
STORED = {
    "dry_run": DRY_RUN,
    "shuttle_audit": os.path.join(ROOT, "outputs", "small_shuttle_audit",
                                  "audit_frozen_test.json"),
    "shuttle_per_gt": os.path.join(ROOT, "outputs", "small_shuttle_audit",
                                   "size_distribution_test.csv"),
    "shuttle_per_clip": os.path.join(ROOT, "outputs", "small_shuttle_audit",
                                     "domain_per_clip_test.csv"),
    "racket_revalidation": os.path.join(ROOT, "outputs", "racket_association", "revalidation",
                                        "revalidation.json"),
    "contact_final": os.path.join(ROOT, "outputs", "contact_stroke", "eval",
                                  "final_results.json"),
    "contact_final_runs": os.path.join(ROOT, "outputs", "contact_stroke", "eval",
                                       "final_runs.jsonl"),
}
MOTION_RULE_DATE = "2026-10-11"     # doubles_attribution "NOT DISTANCE ALONE" rule added


def reproduce(paths: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """Re-derive the four headline figures from their ORIGINAL stored artifacts, counts only.
    Nothing is re-run on video and no label is used as ground truth for a new number: where a
    figure could only be recomputed against reference labels, the stored value is checked for
    internal consistency and marked VERIFIED_STORED_ONLY."""
    import csv
    import hashlib
    from src.contact_events import doubles_attribution as DA
    p = {**STORED, **(paths or {})}
    out: Dict[str, Any] = {}
    dry = json.load(open(p["dry_run"], encoding="utf-8"))
    dev, arm = dry["development_doubles"], "SHOT_CONSENSUS"
    tot = dry["totals"][arm]
    k = sum(u[arm]["attribution"]["attributed"] for u in dev.values())
    n = sum(u[arm]["attribution"]["contacts"] for u in dev.values())
    tp = sum(u[arm]["tp"] for u in dev.values())
    fp = sum(u[arm]["fp"] for u in dev.values())
    by_match = collections.defaultdict(lambda: [0, 0])
    for key, u in dev.items():
        by_match[key.split("_")[1]][0] += u[arm]["attribution"]["attributed"]
        by_match[key.split("_")[1]][1] += u[arm]["attribution"]["contacts"]
    stale = str(dry.get("generated_at", ""))[:10] < MOTION_RULE_DATE and \
        DA.DEFAULT_CONFIG.get("require_motion_agreement") is True
    out["attribution_coverage"] = {
        "status": "REPRODUCED" if (k, n) == (tot["attr_known"], tot["attr_contacts"])
        else "MISMATCH", **ratio(k, n), "stored": [tot["attr_known"], tot["attr_contacts"]],
        "denominator": "every predicted contact (TP %d + FP %d = %d)" % (tp, fp, tp + fp),
        "denominator_includes_false_contacts": n == tp + fp,
        "by_match": {m: ratio(a, b) for m, (a, b) in sorted(by_match.items())},
        "rule_changed_since": stale,
        "rule_change": "doubles_attribution gained require_motion_agreement on %s, after this "
                       "run (%s): the stored figure describes the earlier rule"
                       % (MOTION_RULE_DATE, dry.get("generated_at")) if stale else None,
        "data": "21 BFMD doubles DEVELOPMENT rallies, 7 matches; BFMD footage LICENSE_BLOCKED",
        "accuracy": NOT_EVALUATED}
    shots = sum(u[arm]["court_plan"]["shots"] for u in dev.values())
    wc = sum(u[arm]["court_plan"]["with_court"] for u in dev.values())
    out["court_coverage"] = {
        "status": "REPRODUCED" if (shots, shots - wc) == (tot["shots"], tot["shots_without_court"])
        else "MISMATCH", "shots": shots, "shots_without_court": shots - wc,
        "rallies_with_exactly_one_court_shot": sum(
            1 for u in dev.values() if u[arm]["court_plan"]["with_court"] == 1),
        "rallies": len(dev),
        "unit": "camera shots, replays and cutaways included",
        "contact_level": "UNVERIFIED: the artifact holds no per-contact court state"}
    sa = json.load(open(p["shuttle_audit"], encoding="utf-8"))
    rows = list(csv.DictReader(open(p["shuttle_per_gt"], encoding="utf-8")))
    det = sum(1 for r in rows if r["detected"] == "True")
    emi = sum(1 for r in rows if r["emitted_by_production"] == "True")
    clips = list(csv.DictReader(open(p["shuttle_per_clip"], encoding="utf-8")))
    rec = sorted(float(c["recall"]) for c in clips)
    out["shuttle_recall"] = {
        "status": "REPRODUCED" if (round(det / len(rows), 4), round(emi / len(rows), 4)) ==
        (sa["detector_candidate_recall"], sa["production_emitted_recall"]) else "MISMATCH",
        "detector_candidate": ratio(det, len(rows)), "production_emitted": ratio(emi, len(rows)),
        "frames": sa["frames"], "per_clip_table_gt": sum(int(c["gt"]) for c in clips),
        "per_clip_recall_min_median_max": [rec[0], statistics.median(rec), rec[-1]]
        if rec else None, "clips_in_table": len(clips),
        "data": "shuttle_merged frozen test (Roboflow sets declared CC BY 4.0, source video "
                "unrecorded); frame-level detection, NOT doubles contact windows"}
    rv = json.load(open(p["racket_revalidation"], encoding="utf-8"))
    kinds = collections.Counter(d["kind"] for d in rv["detail"])
    scored = [d for d in rv["detail"] if d["kind"] != "gt_excluded"]
    pos = sum(1 for d in scored if d["truth"] is not None)
    wrong = sum(1 for d in scored if d["kind"] == "false_association"
                and d["truth"] is not None)
    assoc = kinds["correct"] + kinds["false_association"]
    out["racket_association"] = {
        "status": "REPRODUCED_WITH_CORRECTION", "counts": dict(kinds),
        "precision": ratio(kinds["correct"], assoc),
        "recall_as_stored": ratio(kinds["correct"], kinds["correct"] + kinds["miss"]),
        "recall_corrected": ratio(kinds["correct"], pos),
        "wrong_player_associations": wrong,
        "correction": "the stored recall left wrong-player answers out of the positives "
                      "(scripts/eval_racket_association.py, fixed 2026-10-22)",
        "component": "src/components/racket_association.py (disabled); NOT the research "
                     "wrist link, which is unmeasured",
        "labels": "one blind reviewer, identity not recorded, no second pass: not eligible "
                  "ground truth under the current rules"}
    raw = open(p["contact_final"], "rb").read()
    runs = [json.loads(line) for line in open(p["contact_final_runs"], encoding="utf-8")
            if line.strip()]
    sha_ok = any(r.get("results_sha256") == hashlib.sha256(raw).hexdigest() for r in runs)
    dbl = json.loads(raw)["results"]["DOUBLES"]["PRODUCTION"]
    out["contact_detection"] = {
        "status": "VERIFIED_STORED_ONLY" if sha_ok else "UNVERIFIED",
        "results_sha256_matches_run_log": sha_ok,
        "precision": [dbl["precision"]["k"], dbl["precision"]["n"]],
        "recall": [dbl["recall"]["k"], dbl["recall"]["n"]],
        "why_not_recomputed": "recomputing needs the BFMD doubles hit labels as ground truth "
                              "(reference labels, single annotator); the FINAL_TEST is "
                              "consumed"}
    return out


def _rel(path: str) -> str:
    """The path relative to the repository, or its base name when it lies elsewhere."""
    try:
        rel = os.path.relpath(path, ROOT)
    except ValueError:                                 # another drive
        return os.path.basename(path)
    return os.path.basename(path) if rel.startswith("..") else rel.replace("\\", "/")


def run(out_path: str = OUT, plan_path: str = DEV_PLAN, dry_run_path: str = DRY_RUN,
        perc: str = PERC, used: Optional[Dict[str, Any]] = None,
        stored: Any = None) -> Dict[str, Any]:
    """`stored`: None = the original artifacts (STORED), a dict = other paths, False = skip."""
    sel = load_units(plan_path, dry_run_path, used)
    units = []
    for u in sel["units"]:
        g = read_records(u["unit_id"], perc)
        units.append(audit_unit(u, g["records"], g["fps"]))
    doc = {"version": VERSION, "kind": "READ_ONLY_LABEL_FREE_DIAGNOSTIC - not an evaluation",
           "inputs": {"plan": _rel(plan_path), "perception": _rel(perc),
                      "frame_size_from": _rel(dry_run_path)},
           "labels_used": False, "models_loaded": False, "videos_opened": False,
           "anchor_rule": {"min_turn_deg": ANCHOR_MIN_TURN_DEG,
                           "one_per_tolerance_frames": True, "are_contacts": False},
           "refused_units": sel["refused"],
           "baseline_reproduction": reproduce(stored) if stored is not False else None,
           "pooled": pool(units), "per_unit": units}
    if out_path:
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        with open(out_path, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(doc, fh, indent=1)
            fh.write("\n")
    return doc


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    ap.add_argument("--out", default=OUT)
    a = ap.parse_args(argv)
    doc = run(a.out)
    p = doc["pooled"]
    print(json.dumps({k: p[k] for k in ("units", "matches", "anchors")}))
    print("attribution coverage on anchors:", p["attribution"]["coverage_on_anchors"])
    for name, r in (doc["baseline_reproduction"] or {}).items():
        print("baseline %-22s %s" % (name, r["status"]))
    print("written", a.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
