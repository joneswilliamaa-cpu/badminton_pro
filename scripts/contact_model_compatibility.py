"""
Training-inference compatibility of the served contact detector (Phase 4). Read-only;
DEVELOPMENT and held-out-from-fitting data only; never a final-test result.

    python scripts/contact_model_compatibility.py     # outputs/contact_stroke/compatibility/

1. SHUTTLE SOURCES, frame by frame, on the BFMD singles windows of the four videos the detector
   was NOT fitted on (its 2 validation, 1 test and 1 "unseen" videos - each already read in
   earlier studies, so this is diagnostic, not evaluation): TrackNet annotation-layer
   trajectories (what it trained on) vs RF-DETR live detections (what it is served).
   Coverage, positional agreement, temporal displacement, jitter, and both around contacts.
2. SUBSTITUTION, same frames, same LIVE pose and court: the detector fed TrackNet shuttle vs
   RF-DETR shuttle. The difference isolates the shuttle source's contribution. Contacts within
   60 frames of a window's cold start are excluded (player-tracking warm-up).
3. SCORE DISTRIBUTIONS: detector score at human contacts vs at non-contact frames (>= 15 frames
   from any labelled event), on the singles held-out windows (both arms) and on the doubles
   DEVELOPMENT rallies (live only).
Data-usage registry: no CONSUMED_FINAL_TEST unit is read (refused if one were selected).
"""
from __future__ import annotations

import collections
import gzip
import json
import math
import os
import statistics
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.contact_events import data_usage as DU                        # noqa: E402
from src.contact_events import gt_adapters as A                        # noqa: E402

OUT = os.path.join(ROOT, "outputs", "contact_stroke", "compatibility")
SPLITS = os.path.join(ROOT, "badminton_dataset", "unified", "splits")
WARMUP_EXCLUDE = 60
NONCONTACT_GUARD = 15


def heldout_videos():
    out = {}
    for split in ("val", "test", "unseen_video_test"):
        for line in open(os.path.join(SPLITS, split + ".txt"), encoding="utf-8"):
            parts = line.strip().split("\t")
            if len(parts) == 2 and parts[0] == "BFMD":
                out[parts[1]] = split
    return out


def _auroc(pos, neg):
    if not pos or not neg:
        return None
    allv = sorted([(v, 1) for v in pos] + [(v, 0) for v in neg])
    ranks, i = {}, 0
    while i < len(allv):
        j = i
        while j + 1 < len(allv) and allv[j + 1][0] == allv[i][0]:
            j += 1
        for k in range(i, j + 1):
            ranks.setdefault(k, (i + j) / 2.0 + 1)
        i = j + 1
    rp = sum(ranks[k] for k, (_v, lab) in enumerate(allv) if lab == 1)
    return round((rp - len(pos) * (len(pos) + 1) / 2.0) / (len(pos) * len(neg)), 4)


def _q(v):
    if not v:
        return None
    s = sorted(v)
    pick = lambda p: s[min(len(s) - 1, int(p * (len(s) - 1)))]       # noqa: E731
    return {"n": len(s), "p10": round(pick(0.1), 4), "p50": round(pick(0.5), 4),
            "p90": round(pick(0.9), 4)}


def main():
    from src.contact import detect as CDET
    from src.contact import labels as CL
    from src.contact_events import diagnostics as D
    from src.contact_events import evaluation as E
    from streamlit_app.services.contact_stroke_service import CONTACT_CHECKPOINT, court_frame_for
    det = CDET.ContactDetector.load(CONTACT_CHECKPOINT, expect_mode="offline")
    half = int(det.half)
    held = heldout_videos()
    table = DU.used()
    s_recs, _ = A.bfmd_singles()
    by_video = collections.defaultdict(list)
    for r in s_recs:
        by_video[r["video_key"]].append(r)
    plan = json.load(open(os.path.join(ROOT, "outputs", "phase5e", "span_plan.json"),
                          encoding="utf-8"))
    spans = [s for s in plan["spans"] if s["video_id"] in held]
    src = {"frames": 0, "both": 0, "tracknet_only": 0, "rfdetr_only": 0, "neither": 0}
    dist_px, lag, jit = [], collections.Counter(), {"tracknet": [], "rfdetr": []}
    around = {"tracknet": [0, 0], "rfdetr": [0, 0]}
    arms = {"RFDETR_LIVE": collections.defaultdict(list),
            "TRACKNET_SUBSTITUTED": collections.defaultdict(list)}
    scores = {"RFDETR_LIVE": {"contact": [], "noncontact": []},
              "TRACKNET_SUBSTITUTED": {"contact": [], "noncontact": []}}
    used_spans, skipped = 0, collections.Counter()
    t0 = time.time()
    for s in spans:
        if "CONSUMED_FINAL_TEST" in DU.usages_of(DU.unit_key("BFMD_SINGLES", s["video_id"],
                                                             (s["start"], s["end"])), table):
            raise SystemExit("refused: a selected span overlaps a consumed final-test unit")
        p = os.path.join(ROOT, "outputs", "phase5e", "perception", s["span_id"] + ".json.gz")
        if not os.path.exists(p):
            skipped["NO_PERCEPTION"] += 1
            continue
        g = json.load(gzip.open(p, "rt", encoding="utf-8"))
        recs, fps = g["records"], float(g["fps"])
        s0, s1 = g["span"]
        frames = set(range(s0, s1 + 1))
        live = D.shuttle_frames({r["frame_index"]: r for r in recs})
        tn_raw = CL.index_shuttle(s["video_id"], frames)
        tn = {f: (v["x"], v["y"]) for f, v in tn_raw.items()}
        for f in frames:
            a, b = f in tn, f in live
            src["frames"] += 1
            src["both" if a and b else "tracknet_only" if a else "rfdetr_only" if b
                else "neither"] += 1
            if a and b:
                dist_px.append(math.hypot(tn[f][0] - live[f][0], tn[f][1] - live[f][1]))
        for f, (x, y) in live.items():
            best = min(((abs(d), d) for d in range(-3, 4) if f + d in tn and math.hypot(
                tn[f + d][0] - x, tn[f + d][1] - y) <= 12.0), default=None)
            lag[best[1] if best else "none_within_12px"] += 1
        for name, tr in (("tracknet", tn), ("rfdetr", live)):
            for f in sorted(tr):
                if f - 1 in tr and f + 1 in tr:
                    jx = tr[f + 1][0] - 2 * tr[f][0] + tr[f - 1][0]
                    jy = tr[f + 1][1] - 2 * tr[f][1] + tr[f - 1][1]
                    jit[name].append(math.hypot(jx, jy))
        # truth: one rally interval covering the scoreable part of the window
        lo, hi = s0 + max(half, WARMUP_EXCLUDE), s1 - half
        ivs = sorted({tuple(r["coverage_interval"]) for r in by_video[s["video_id"]]
                      if r["coverage_interval"] and r["coverage_interval"][0] <= hi
                      and r["coverage_interval"][1] >= lo})
        if len(ivs) != 1:
            skipped["NOT_INSIDE_ONE_RALLY"] += 1
            continue
        a, b = max(lo, ivs[0][0]), min(hi, ivs[0][1])
        if b < a:
            skipped["EMPTY_REGION"] += 1
            continue
        evs = by_video[s["video_id"]]
        truth = [r["frame"] for r in evs if r["event_type"] == "CONTACT" and a <= r["frame"] <= b]
        other = {r["frame"]: r["event_type"] for r in evs
                 if r["event_type"] != "CONTACT" and a <= r["frame"] <= b}
        if not truth:
            skipped["NO_TRUTH"] += 1
            continue
        for t in truth:
            for name, tr in (("tracknet", tn), ("rfdetr", live)):
                around[name][1] += 1
                around[name][0] += int(any(abs(f - t) <= 2 for f in tr))
        court = court_frame_for(s["span_id"], recs)
        if court is None:
            skipped["NO_COURT"] += 1
            continue
        poses, shuttle_live, valid = CDET.perception_to_evidence(recs)
        shuttle_tn = {f: dict(v) for f, v in tn_raw.items()}
        labelled = set(truth) | set(other)
        for arm, sh in (("RFDETR_LIVE", shuttle_live), ("TRACKNET_SUBSTITUTED", shuttle_tn)):
            run = det.detect_video(s["span_id"], court, poses, sh, valid, fps, (s0, s1))
            events = [int(e["frame"]) for e in run["events"]]
            sc = {int(f): float(p) for f, p in zip(run["scored_frames"],
                                                    run["scored_probabilities"])}
            unit = E.score_unit({"unit_id": s["span_id"], "kind": "EXHAUSTIVE",
                                 "region": [a, b], "truth": truth, "other_events": other},
                                events, fps)
            arms[arm][s["video_id"]].append(unit)
            for t in truth:
                scores[arm]["contact"].append(max([sc.get(f, 0.0) for f in
                                                   range(t - 5, t + 6)]))
            for f in range(a, b + 1):
                if all(abs(f - x) >= NONCONTACT_GUARD for x in labelled):
                    scores[arm]["noncontact"].append(sc.get(f, 0.0))
        used_spans += 1
    results = {}
    for arm, per in arms.items():
        units = [u for v in per.values() for u in v]
        agg = E.aggregate(units, {})
        results[arm] = {"units": len(units), "recall": agg["recall"],
                        "precision": agg["precision"],
                        "false_contacts_per_minute": agg["false_contacts_per_minute"],
                        "false_contacts_by_type": agg["false_contacts_by_type"],
                        "timing": {k: agg["timing"].get(k) for k in (
                            "n", "abs_mean_frames", "abs_median_frames", "signed_median_frames")},
                        "per_video_recall": {
                            v[:40]: round(sum(len(u["matched"]) for u in us) /
                                          max(1, sum(len(u["truth"]) for u in us)), 4)
                            for v, us in per.items()},
                        "score_at_contacts": _q(scores[arm]["contact"]),
                        "score_at_noncontact_frames": _q(scores[arm]["noncontact"]),
                        "frame_auroc_contact_vs_noncontact": _auroc(
                            scores[arm]["contact"], scores[arm]["noncontact"])}
    doc = {"generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
           "heldout_videos": held, "spans_scored": used_spans, "skipped": dict(skipped),
           "shuttle_sources": {**src,
                               "tracknet_coverage": round((src["both"] + src["tracknet_only"])
                                                          / max(1, src["frames"]), 4),
                               "rfdetr_coverage": round((src["both"] + src["rfdetr_only"])
                                                        / max(1, src["frames"]), 4),
                               "position_diff_px_when_both": _q(dist_px),
                               "rfdetr_vs_tracknet_best_lag_frames": dict(lag),
                               "second_difference_jitter_px": {k: _q(v) for k, v in jit.items()},
                               "seen_within_2_frames_of_a_contact": {
                                   k: {"k": v[0], "n": v[1],
                                       "share": round(v[0] / v[1], 4) if v[1] else None}
                                   for k, v in around.items()}},
           "substitution": results,
           "note": ("diagnostic on videos the detector was not fitted on but which earlier "
                    "studies read; live pose and court in both arms; contacts within 60 "
                    "frames of a window's cold start excluded"),
           "seconds": round(time.time() - t0, 1)}
    doubles = doubles_scores(det)
    doc["doubles_development_scores"] = doubles
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "compatibility.json"), "w", encoding="utf-8",
              newline="\n") as fh:
        json.dump(doc, fh, indent=1, default=str)
    print(json.dumps({k: doc[k] for k in ("spans_scored", "skipped")}))
    print(json.dumps(doc["shuttle_sources"], indent=1, default=str)[:2000])
    for arm, r in results.items():
        print(arm, r["recall"], r["precision"], r["false_contacts_per_minute"]["value"],
              r["frame_auroc_contact_vs_noncontact"])
    print("doubles", json.dumps(doubles)[:400])
    print("written", OUT)
    return 0


def doubles_scores(det):
    """Live-only score distributions on the doubles DEVELOPMENT rallies (no TrackNet exists)."""
    from src.contact import detect as CDET
    from streamlit_app.services.contact_stroke_service import court_frame_for
    d_recs, _ = A.bfmd_doubles()
    by = collections.defaultdict(list)
    for r in d_recs:
        by[r["video_key"]].append(r)
    dev = json.load(open(os.path.join(ROOT, "outputs", "contact_stroke", "diagnostics",
                                      "dev_sample_plan.json"), encoding="utf-8"))
    pos, neg = [], []
    for u in dev["units"]:
        p = os.path.join(ROOT, "outputs", "contact_stroke", "diagnostics", "perception",
                         u["unit_id"] + ".json.gz")
        g = json.load(gzip.open(p, "rt", encoding="utf-8"))
        recs, fps = g["records"], float(g["fps"])
        court = court_frame_for(u["unit_id"], recs)
        if court is None:
            continue
        poses, sh, valid = CDET.perception_to_evidence(recs)
        run = det.detect_video(u["unit_id"], court, poses, sh, valid, fps, tuple(g["span"]))
        sc = {int(f): float(p) for f, p in zip(run["scored_frames"],
                                                run["scored_probabilities"])}
        a, b = u["interval"]
        lab = [r["frame"] for r in by[u["match"]] if a <= r["frame"] <= b]
        truth = [r["frame"] for r in by[u["match"]] if r["event_type"] == "CONTACT"
                 and a <= r["frame"] <= b]
        for t in truth:
            pos.append(max([sc.get(f, 0.0) for f in range(t - 5, t + 6)]))
        for f in range(a, b + 1):
            if all(abs(f - x) >= NONCONTACT_GUARD for x in lab):
                neg.append(sc.get(f, 0.0))
    return {"rallies": len(dev["units"]), "score_at_contacts": _q(pos),
            "score_at_noncontact_frames": _q(neg),
            "frame_auroc_contact_vs_noncontact": _auroc(pos, neg),
            "share_of_noncontact_frames_at_or_above_0.80": round(
                sum(1 for v in neg if v >= 0.8) / len(neg), 5) if neg else None}


if __name__ == "__main__":
    raise SystemExit(main())
