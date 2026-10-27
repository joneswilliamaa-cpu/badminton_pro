"""
Court-selection policy diagnostics (Phase 4/5): production's first-valid court vs the isolated
`shot_consensus` policy (src/contact_events/court_policy.py), with LIVE shuttle and LIVE pose.

    python scripts/contact_court_policy_diagnostics.py   # outputs/contact_stroke/compatibility/court_policy.json

1. BFMD singles windows of the detector's held-out videos (read by earlier studies): arms
   PRODUCTION court / SHOT_CONSENSUS court / ANNOTATION court (BFMD calibration, the training
   court). Contacts within 60 frames of a window's cold start excluded.
2. BFMD doubles DEVELOPMENT rallies (no annotated court exists): PRODUCTION vs SHOT_CONSENSUS.
DIAGNOSTIC ONLY. The data has been read before (singles) or is development (doubles); nothing
here is a final-test result, and the policy is not enabled anywhere.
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


def _corr(a, b):
    import numpy as np
    a, b = np.asarray(a), np.asarray(b)
    ok = np.isfinite(a) & np.isfinite(b)
    if ok.sum() < 10 or np.std(a[ok]) == 0 or np.std(b[ok]) == 0:
        return None
    return float(np.corrcoef(a[ok], b[ok])[0, 1])


def main():
    from src.contact import detect as CDET
    from src.contact_events import court_policy as CP
    from src.contact_events import evaluation as E
    from src.stroke import court_frame as SCF
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import contact_model_compatibility as CMC
    det = CDET.ContactDetector.load(
        os.path.join(ROOT, "outputs", "contact_models", "contact_offline_h15_tcn_E_full.pt"),
        expect_mode="offline")
    half = int(det.half)
    prod_fn, cons_fn = CP.court_fn(CP.PRODUCTION), CP.court_fn(CP.SHOT_CONSENSUS)
    table = DU.used()
    t0 = time.time()
    # ---- 1. singles held-out windows
    held = CMC.heldout_videos()
    ann = {v: SCF.load_court_frame(v) for v in held}
    s_recs, _ = A.bfmd_singles()
    by_video = collections.defaultdict(list)
    for r in s_recs:
        by_video[r["video_key"]].append(r)
    plan = json.load(open(os.path.join(ROOT, "outputs", "phase5e", "span_plan.json"),
                          encoding="utf-8"))
    arms = {"PRODUCTION": [], "SHOT_CONSENSUS": [], "ANNOTATION": []}
    declined = collections.Counter()
    rejected = collections.Counter()
    orient = {"PRODUCTION": [], "SHOT_CONSENSUS": []}
    for s in [s for s in plan["spans"] if s["video_id"] in held]:
        if "CONSUMED_FINAL_TEST" in DU.usages_of(DU.unit_key("BFMD_SINGLES", s["video_id"],
                                                             (s["start"], s["end"])), table):
            raise SystemExit("refused: overlaps a consumed final-test unit")
        p = os.path.join(ROOT, "outputs", "phase5e", "perception", s["span_id"] + ".json.gz")
        if not os.path.exists(p):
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
            continue
        a, b = max(lo, ivs[0][0]), min(hi, ivs[0][1])
        truth = [r["frame"] for r in evs if r["event_type"] == "CONTACT" and a <= r["frame"] <= b]
        other = {r["frame"]: r["event_type"] for r in evs
                 if r["event_type"] != "CONTACT" and a <= r["frame"] <= b}
        if b < a or not truth:
            continue
        poses, sh, valid = CDET.perception_to_evidence(recs)
        sel = CP.select(recs)
        for k, v in sel["rejected"].items():
            rejected[k] += v
        courts = {"PRODUCTION": prod_fn(s["span_id"], recs),
                  "SHOT_CONSENSUS": cons_fn(s["span_id"], recs),
                  "ANNOTATION": ann[s["video_id"]]}
        pts = [p_["foot_image_xy"] for r in recs for p_ in (r.get("players") or [])
               if isinstance(p_, dict) and isinstance(p_.get("foot_image_xy"), (list, tuple))]
        for name in ("PRODUCTION", "SHOT_CONSENSUS"):
            if courts[name] is not None and pts:
                c = _corr(courts[name].to_court_many(pts)[:, 1],
                          courts["ANNOTATION"].to_court_many(pts)[:, 1])
                if c is not None:
                    orient[name].append(c)
        for name, court in courts.items():
            if court is None:
                declined[name] += 1
                events = []
            else:
                run = det.detect_video(s["span_id"], court, poses, sh, valid, fps, (s0, s1))
                events = [int(e["frame"]) for e in run["events"]]
            arms[name].append(E.score_unit({"unit_id": s["span_id"], "kind": "EXHAUSTIVE",
                                            "region": [a, b], "truth": truth,
                                            "other_events": other}, events, fps))
    singles = {}
    for name, units in arms.items():
        agg = E.aggregate(units, {})
        singles[name] = {"windows": len(units), "declined_no_court": declined[name],
                         "recall": agg["recall"], "precision": agg["precision"],
                         "false_contacts_per_minute": agg["false_contacts_per_minute"]["value"]}
    for name, c in orient.items():
        singles[name]["court_y_corr_with_annotation"] = {
            "windows": len(c), "median": round(sorted(c)[len(c) // 2], 4) if c else None,
            "share_negative": round(sum(1 for x in c if x < 0) / len(c), 4) if c else None}
    # ---- 2. doubles development rallies
    d_recs, _ = A.bfmd_doubles()
    byd = collections.defaultdict(list)
    for r in d_recs:
        byd[r["video_key"]].append(r)
    dev = json.load(open(os.path.join(ROOT, "outputs", "contact_stroke", "diagnostics",
                                      "dev_sample_plan.json"), encoding="utf-8"))
    eval_plan = json.load(open(os.path.join(ROOT, "outputs", "contact_stroke", "eval",
                                            "plan.json"), encoding="utf-8"))
    units = [(u, os.path.join(ROOT, "outputs", "contact_stroke", "diagnostics", "perception",
                              u["unit_id"] + ".json.gz")) for u in dev["units"]]
    units += [(u, os.path.join(ROOT, "outputs", "contact_stroke", "eval", "perception",
                               u["unit_id"] + ".json.gz"))
              for u in eval_plan["doubles"]["units"] if u["split"] == "DEV"]
    darms = {"PRODUCTION": [], "SHOT_CONSENSUS": []}
    ddecl = collections.Counter()
    per_rally = []
    for u, p in units:
        if "CONSUMED_FINAL_TEST" in DU.usages_of(DU.unit_key("BFMD_DOUBLES", u["match"],
                                                             u["span"]), table):
            raise SystemExit("refused: overlaps a consumed final-test unit")
        g = json.load(gzip.open(p, "rt", encoding="utf-8"))
        recs, fps = g["records"], float(g["fps"])
        s0, s1 = g["span"]
        a, b = max(u["interval"][0], s0 + half), min(u["interval"][1], s1 - half)
        truth = [r["frame"] for r in byd[u["match"]] if r["event_type"] == "CONTACT"
                 and a <= r["frame"] <= b]
        other = {r["frame"]: r["event_type"] for r in byd[u["match"]]
                 if r["event_type"] != "CONTACT" and a <= r["frame"] <= b}
        poses, sh, valid = CDET.perception_to_evidence(recs)
        row = {"unit_id": u["unit_id"], "truth": len(truth)}
        for name, fn in (("PRODUCTION", prod_fn), ("SHOT_CONSENSUS", cons_fn)):
            court = fn(u["unit_id"], recs)
            if court is None:
                ddecl[name] += 1
                events = []
            else:
                run = det.detect_video(u["unit_id"], court, poses, sh, valid, fps, (s0, s1))
                events = [int(e["frame"]) for e in run["events"]]
            sc = E.score_unit({"unit_id": u["unit_id"], "kind": "EXHAUSTIVE", "region": [a, b],
                               "truth": truth, "other_events": other}, events, fps)
            darms[name].append(sc)
            row[name] = {"matched": len(sc["matched"]), "false": len(sc["false_contacts"])}
        per_rally.append(row)
    doubles = {}
    for name, us in darms.items():
        agg = E.aggregate(us, {})
        doubles[name] = {"rallies": len(us), "declined_no_court": ddecl[name],
                         "recall": agg["recall"], "precision": agg["precision"],
                         "false_contacts_per_minute": agg["false_contacts_per_minute"]["value"]}
    doc = {"generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
           "policy_version": CP.POLICY_VERSION, "singles_heldout_windows": singles,
           "consensus_rejections_singles": dict(rejected), "doubles_development": doubles,
           "doubles_per_rally": per_rally, "seconds": round(time.time() - t0, 1),
           "note": ("DIAGNOSTIC on previously read held-out windows and development rallies; "
                    "live shuttle and live pose in every arm; not a final-test result; the "
                    "policy is not enabled anywhere")}
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "court_policy.json"), "w", encoding="utf-8",
              newline="\n") as fh:
        json.dump(doc, fh, indent=1)
    print(json.dumps({"singles": singles, "doubles": doubles,
                      "rejections": dict(rejected)}, indent=1, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
