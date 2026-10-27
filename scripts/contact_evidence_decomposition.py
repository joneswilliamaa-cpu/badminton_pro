"""
Which evidence source explains the served contact model's live shortfall? A 2x2 decomposition
on the same frames (Phase 4). Read-only; diagnostic, never a final-test result.

    python scripts/contact_evidence_decomposition.py   # outputs/contact_stroke/compatibility/decomposition.json

On the BFMD singles windows of the four videos the detector was NOT fitted on (its validation,
test and "unseen" videos - each read by earlier studies), the served detector is run eight
times over three evidence sources:

    court:   live (production's court_frame_for) | BFMD annotation calibration (+ its validity)
    shuttle: RF-DETR live                        | TrackNet annotation layer
    pose:    ViTPose live                        | BFMD annotation layer

ANNOTATION x TRACKNET x ANNOTATION is the evidence the model was trained on; LIVE x RF-DETR x
VITPOSE is what production serves. Court orientation is also compared directly: the correlation
of court y between the two courts over the same image points (negative = flipped). Contacts within 60 frames of a window's cold start are excluded (tracker
warm-up), exactly as in contact_model_compatibility.py.
"""
from __future__ import annotations

import collections
import gzip
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.contact_events import data_usage as DU                        # noqa: E402
from src.contact_events import gt_adapters as A                        # noqa: E402

OUT = os.path.join(ROOT, "outputs", "contact_stroke", "compatibility")
WARMUP_EXCLUDE = 60


def _index_jsonl(path, videos, frames_by_video, kind):
    """One pass over a large jsonl: per video, per frame, the rows the detector reads."""
    from src.contact import labels as CL
    out = {v: collections.defaultdict(list) for v in videos}
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            if '"video_id"' not in line:
                continue
            r = json.loads(line)
            v, f = r.get("video_id"), r.get("frame_id")
            if v not in out or f not in frames_by_video[v]:
                continue
            if kind == "pose":
                out[v][f].append({k: r.get(k) for k in CL._POSE_FIELDS})
            elif r.get("visible") is not False and isinstance(r.get("x"), (int, float)):
                out[v][f] = {"x": float(r["x"]), "y": float(r["y"]), "frame_id": f}
    if kind == "pose":
        for v in out:
            for f in out[v]:
                out[v][f].sort(key=lambda row: row.get("player_index_in_frame") or 0)
    return {v: dict(d) for v, d in out.items()}


def main():
    from src.contact import detect as CDET
    from src.contact import labels as CL
    from src.contact_events import evaluation as E
    from streamlit_app.services.contact_stroke_service import CONTACT_CHECKPOINT, court_frame_for
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import contact_model_compatibility as CMC
    det = CDET.ContactDetector.load(CONTACT_CHECKPOINT, expect_mode="offline")
    half = int(det.half)
    held = CMC.heldout_videos()
    table = DU.used()
    plan = json.load(open(os.path.join(ROOT, "outputs", "phase5e", "span_plan.json"),
                          encoding="utf-8"))
    spans = [s for s in plan["spans"] if s["video_id"] in held]
    frames_by_video = collections.defaultdict(set)
    for s in spans:
        frames_by_video[s["video_id"]].update(range(s["start"], s["end"] + 1))
    t0 = time.time()
    tn = _index_jsonl(CL.SHUTTLE, set(held), frames_by_video, "shuttle")
    pose_ann = _index_jsonl(CL.POSE, set(held), frames_by_video, "pose")
    load_s = round(time.time() - t0, 1)
    s_recs, _ = A.bfmd_singles()
    by_video = collections.defaultdict(list)
    for r in s_recs:
        by_video[r["video_key"]].append(r)
    arms = {(ct, sh, po): [] for ct in ("LIVE", "ANNOTATION") for sh in ("RFDETR", "TRACKNET")
            for po in ("VITPOSE", "ANNOTATION")}
    from src.stroke import court_frame as SCF
    import bisect
    import numpy as np
    ann_court = {v: SCF.load_court_frame(v) for v in held}
    ann_valid = {}
    for v in held:
        val = SCF.load_perframe_validity(v)
        keys = sorted(val)
        ann_valid[v] = (keys, val)
    orient = collections.defaultdict(list)
    skipped = collections.Counter()
    for s in spans:
        if "CONSUMED_FINAL_TEST" in DU.usages_of(DU.unit_key("BFMD_SINGLES", s["video_id"],
                                                             (s["start"], s["end"])), table):
            raise SystemExit("refused: overlaps a consumed final-test unit")
        p = os.path.join(ROOT, "outputs", "phase5e", "perception", s["span_id"] + ".json.gz")
        if not os.path.exists(p):
            skipped["NO_PERCEPTION"] += 1
            continue
        g = json.load(gzip.open(p, "rt", encoding="utf-8"))
        recs, fps = g["records"], float(g["fps"])
        s0, s1 = g["span"]
        lo, hi = s0 + max(half, WARMUP_EXCLUDE), s1 - half
        evs = by_video[s["video_id"]]
        ivs = sorted({tuple(r["coverage_interval"]) for r in evs
                      if r["coverage_interval"] and r["coverage_interval"][0] <= hi
                      and r["coverage_interval"][1] >= lo})
        if len(ivs) != 1:
            skipped["NOT_INSIDE_ONE_RALLY"] += 1
            continue
        a, b = max(lo, ivs[0][0]), min(hi, ivs[0][1])
        truth = [r["frame"] for r in evs if r["event_type"] == "CONTACT" and a <= r["frame"] <= b]
        other = {r["frame"]: r["event_type"] for r in evs
                 if r["event_type"] != "CONTACT" and a <= r["frame"] <= b}
        if b < a or not truth:
            skipped["NO_TRUTH"] += 1
            continue
        court = court_frame_for(s["span_id"], recs)
        if court is None:
            skipped["NO_COURT"] += 1
            continue
        poses_live, sh_live, valid = CDET.perception_to_evidence(recs)
        keys, val = ann_valid[s["video_id"]]
        valid_ann = {}
        for f in range(s0, s1 + 1):
            i = bisect.bisect_right(keys, f) - 1
            valid_ann[f] = False if i < 0 else bool(val[keys[i]]["valid"])
        # orientation: the same image points (every live player's foot point) through both
        pts = [p.get("foot_image_xy") for r in recs for p in (r.get("players") or [])
               if isinstance(p, dict) and isinstance(p.get("foot_image_xy"), (list, tuple))]
        if len(pts) >= 10:
            live_y = court.to_court_many(pts)[:, 1]
            ann_y = ann_court[s["video_id"]].to_court_many(pts)[:, 1]
            ok = np.isfinite(live_y) & np.isfinite(ann_y)
            if ok.sum() >= 10 and np.std(live_y[ok]) > 0 and np.std(ann_y[ok]) > 0:
                orient[s["video_id"]].append(float(np.corrcoef(live_y[ok], ann_y[ok])[0, 1]))
        frames = set(range(s0, s1 + 1))
        sh_tn = {f: dict(v) for f, v in tn[s["video_id"]].items() if f in frames}
        po_ann = {f: v for f, v in pose_ann[s["video_id"]].items() if f in frames}
        for (ct_name, sh_name, po_name), units in arms.items():
            sh = sh_live if sh_name == "RFDETR" else sh_tn
            po = poses_live if po_name == "VITPOSE" else po_ann
            ct = court if ct_name == "LIVE" else ann_court[s["video_id"]]
            vd = valid if ct_name == "LIVE" else valid_ann
            run = det.detect_video(s["span_id"], ct, po, sh, vd, fps, (s0, s1))
            units.append(E.score_unit({"unit_id": s["span_id"], "kind": "EXHAUSTIVE",
                                       "region": [a, b], "truth": truth,
                                       "other_events": other},
                                      [int(e["frame"]) for e in run["events"]], fps))
    res = {}
    for (ct, sh, po), units in arms.items():
        agg = E.aggregate(units, {})
        res[f"{ct}_COURT__{sh}_SHUTTLE__{po}_POSE"] = {
            "units": len(units), "recall": agg["recall"], "precision": agg["precision"],
            "false_contacts_per_minute": agg["false_contacts_per_minute"]["value"],
            "timing_abs_mean_frames": agg["timing"].get("abs_mean_frames")}
    doc = {"generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "heldout_videos": held,
           "skipped": dict(skipped), "annotation_load_seconds": load_s, "arms": res,
           "court_orientation_live_vs_annotation_corr_of_court_y": {
               v[:40]: {"spans": len(c), "median": round(float(np.median(c)), 4) if c else None,
                        "share_negative": round(sum(1 for x in c if x < 0) / len(c), 4)
                        if c else None} for v, c in orient.items()},
           "note": ("same frames, same live court; served detector unchanged; diagnostic on "
                    "videos earlier studies read; contacts within 60 frames of a cold start "
                    "excluded")}
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "decomposition.json"), "w", encoding="utf-8",
              newline="\n") as fh:
        json.dump(doc, fh, indent=1)
    for k, v in res.items():
        print(f"{k:<52} recall {v['recall']['value']} {v['recall']['ci95']}  precision "
              f"{v['precision']['value']}  FP/min {v['false_contacts_per_minute']}")
    print(json.dumps(doc["court_orientation_live_vs_annotation_corr_of_court_y"], indent=1))
    print("written", os.path.join(OUT, "decomposition.json"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
