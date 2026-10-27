"""
Contact evaluation harness: legacy baseline vs each experimental component (arms A-H).

    python scripts/contact_evaluation_harness.py freeze   # write the protocol ONCE (arms, matching,
                                                          # strata, bootstrap); refuses to change it
    python scripts/contact_evaluation_harness.py dev      # DEVELOPMENT diagnostic run
    python scripts/contact_evaluation_harness.py final    # the independent evaluation - REFUSES
                                                          # unless the dataset check is READY and
                                                          # the owner's authorisation is recorded

DEVELOPMENT UNITS (all read in earlier rounds; never the consumed final test)
    singles  BFMD singles windows of the served detector's 4 held-out videos (Phase 5E live
             perception), scored inside one labelled rally, 60+ frames after the window start;
             registered DETECTOR_TRAINING at video level - diagnostic use only
    doubles  the 21 BFMD doubles DEVELOPMENT rallies (registered DEVELOPMENT), scored inside the
             rally interval; each re-checked against the data-usage registry before reading
Labels are BFMD's single-annotator hits: research-only, never independently reviewed. Every
number this script prints is a DEVELOPMENT_DIAGNOSTIC; none can satisfy a release gate.
Outputs: outputs/contact_stroke/evaluation_harness/{protocol,dev_results,dev_units}.json
(no match names - groups are sha256 prefixes - and no paths).
"""
from __future__ import annotations

import collections
import gzip
import hashlib
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, "scripts")):
    if p not in sys.path:
        sys.path.insert(0, p)
OUT = os.path.join(ROOT, "outputs", "contact_stroke", "evaluation_harness")
PLAN = os.path.join(ROOT, "outputs", "contact_stroke", "next_eval",
                    "contact_evaluation_plan.v1.json")
AUTH = os.path.join(ROOT, "config", "contact_evaluation_authorization.json")
WARMUP_EXCLUDE = 60


def _grp(key: str) -> str:
    return "grp_" + hashlib.sha256(str(key).encode()).hexdigest()[:10]


def _plan_settings():
    plan = json.load(open(PLAN, encoding="utf-8"))
    text = json.dumps(plan)
    tol = None
    for path in (("scoring", "tolerance_ms"), ("matching", "tolerance_ms"),
                 ("tolerance_ms",)):
        d = plan
        for k in path:
            d = d.get(k) if isinstance(d, dict) else None
        if isinstance(d, (int, float)):
            tol = float(d)
            break
    if tol is None:
        tol = 5000.0 / 30.0                       # evaluation.TOLERANCE_MS, registered in plan v1
    bs = {"resamples": 10000, "seed": 20261010}
    return tol, bs, hashlib.sha256(text.encode()).hexdigest()


def cmd_freeze():
    from src.contact_events import evaluation_harness as EH
    tol, bs, plan_sha = _plan_settings()
    doc = EH.protocol(tol, bs)
    doc["plan_v1_sha256"] = plan_sha
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, "protocol.json")
    if os.path.exists(path):
        old = json.load(open(path, encoding="utf-8"))
        if old["protocol_sha256"] != doc["protocol_sha256"]:
            raise SystemExit("refused: a different protocol is already frozen")
        print("protocol already frozen:", old["protocol_sha256"][:16])
        return 0
    doc["frozen_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(doc, fh, indent=1)
    print("frozen:", doc["protocol_sha256"][:16])
    return 0


# ==================================================================== one unit
def run_unit(bundle, recs, fps, truth, lo, hi, video, group, discipline, half):
    from src.contact_events import candidates as C
    from src.contact_events import court_alignment as CAL
    from src.contact_events import court_policy as CP
    from src.contact_events import doubles_attribution as DA
    from src.contact_events import event_detector as ED
    from src.contact_events import evaluation_harness as EH
    from src.contact_events import player_evidence as PE
    from src.contact_events import shuttle_trajectory as ST
    from src.contact_events import timeline as TL
    from streamlit_app.services import contact_analysis_router as CAR
    from streamlit_app.services import contact_stroke_service as CSS
    vid = group
    t0 = time.perf_counter()
    geometry = CAR.decoded_frame_geometry({"video": video})
    tl = TL.build(recs, video, nominal_fps=fps)
    by_frame = {r["frame_index"]: r for r in recs}
    times = tl.times_for(sorted(by_frame))
    runs = CP.shot_runs(recs)
    plan = CP.shot_plan(recs, geometry=geometry)
    courts_plan = CP.court_frames(vid, plan)
    provider = CAL.build(recs, geometry, None, vid)
    courts_al = provider.court_frames()
    quads = {s["shot_id"]: s["quad"] for s in plan["shots"] if s.get("quad")}
    traj = ST.build(recs, cfg={"max_predict_frames": 2}, times=times, court_quads=quads)
    idx = ST.index(traj)

    def per_run(courts):
        out = []
        for run in CP.shot_runs(recs):
            court = courts.get(run["shot_id"])
            if court is None:
                continue
            out += C.build(bundle.contact, run["records"], fps, vid, court,
                           frame_range=(run["first_frame"], run["last_frame"]))["candidates"]
        return out
    legacy_court = CSS.court_frame_for(vid, recs)
    cands = {"legacy": (C.build(bundle.contact, recs, fps, vid, legacy_court)["candidates"]
                        if legacy_court is not None else []),
             "shot": per_run(courts_plan), "aligned": per_run(courts_al)}
    courts_for = {"legacy": None, "shot": courts_plan, "aligned": courts_al}

    def inside(frames):
        return sorted(f for f in frames if lo <= f <= hi)

    def served(c):
        return [x["frame"] for x in c if x["status"] != C.REJECTED]

    def gate(frames):
        return [f for f in frames if ST.observed_near(traj, f, EH.SHUTTLE_GATE_FRAMES, idx)]

    def time_of(f):
        return tl.time_of(f)["t"]
    tol = EH.tolerance_frames(TOL_MS, fps)
    arms = {}
    detector_runs = {}
    for name, spec in EH.ARMS.items():
        mode = spec["court"]
        abst = det_n = 0
        if spec["temporal"]:
            res = ED.detect(cands[mode], traj, tl, runs, courts_for[mode], fps, vid,
                            cfg={"use_trajectory_evidence": spec["trajectory_gate"],
                                 "trajectory_candidates": spec["trajectory_gate"]},
                            half_window=half)
            detector_runs[name] = res
            pred = inside(ED.confirmed_frames(res))
            evs = [e for e in res["events"] if e["kind"] == "DETECTOR"
                   and lo <= e["frame_index"] <= hi]
            det_n = len(evs)
            abst = sum(1 for e in evs if e["status"] in (ED.CANDIDATE, ED.UNVERIFIABLE))
        else:
            pred = served(cands[mode])
            if spec["trajectory_gate"]:
                pred = gate(pred)
            pred = inside(pred)
        r = EH.score(truth, pred, tol, time_of)
        r.update({"abstained": abst, "detector_events": det_n})
        arms[name] = r
    # H: attribution on G's confirmed events (coverage only: no hitter labels exist)
    att = None
    if discipline == "DOUBLES":
        att = collections.Counter()
        side_of = {c["frame"]: (c.get("candidate_player") or {}).get("side")
                   for c in cands["aligned"]}
        for f in inside(ED.confirmed_frames(detector_runs["G_full"])):
            run = PE.run_of(f, runs)
            court = courts_al.get(run["shot_id"]) if run else None
            win = PE.window(by_frame, f, run, court)
            rec = DA.attribute({"frame": f, "side": side_of.get(f)}, traj, win,
                               PE.tracker_state(f, run, fps, times=times), court is not None,
                               vid, {}, idx=idx, times=times)
            att["events"] += 1
            att["attributed"] += rec["attribution"] == DA.TRACK
            for x in rec["unknown_reasons"]:
                att["unknown:" + x] += 1
        att = dict(att)
    # truth-side strata
    meta = []
    cut_frames = {r["frame_index"] for r in recs if (r.get("shot") or {}).get("is_boundary")}
    for f in truth:
        win = [idx.get(x) for x in range(f - EH.COVERAGE_HALF_WINDOW,
                                         f + EH.COVERAGE_HALF_WINDOW + 1)]
        obs = sum(1 for p in win if p is not None and p["status"] == ST.OBSERVED)
        share = obs / float(2 * EH.COVERAGE_HALF_WINDOW + 1)
        n_players = sum(1 for p in (by_frame.get(f) or {}).get("players") or []
                        if p.get("is_player"))
        meta.append({"frame": f, "discipline": discipline,
                     "camera_cut": any(abs(c - f) <= EH.CUT_WINDOW_FRAMES for c in cut_frames),
                     "shuttle_coverage": "HIGH(>=0.5)" if share >= 0.5 else "LOW(<0.5)",
                     "player_count": ("<=2" if n_players <= 2 else
                                      "3-4" if n_players <= 4 else ">4")})
    return {"group": group, "discipline": discipline, "fps": fps,
            "minutes": (hi - lo + 1) / fps / 60.0, "scored": [lo, hi], "truth": len(truth),
            "arms": arms, "attribution": att, "truth_meta": meta,
            "timeline": {k: tl.describe().get(k) for k in ("source", "timing_class",
                                                          "mapping", "flags")},
            "frame_geometry": geometry.get("status"),
            "plan_shots_with_court": plan["shots_with_court"],
            "aligned_shots": provider.describe()["aligned_shots"],
            "seconds": round(time.perf_counter() - t0, 3)}


TOL_MS = 5000.0 / 30.0


def singles_units():
    from src.contact_events import data_usage as DU
    from src.contact_events import gt_adapters as A
    import contact_model_compatibility as CMC
    held = CMC.heldout_videos()
    table = DU.used()
    plan = json.load(open(os.path.join(ROOT, "outputs", "phase5e", "span_plan.json"),
                          encoding="utf-8"))
    s_recs, _ = A.bfmd_singles()
    by_video = collections.defaultdict(list)
    for r in s_recs:
        by_video[r["video_key"]].append(r)
    for s in plan["spans"]:
        if s["video_id"] not in held:
            continue
        uses = DU.usages_of(DU.unit_key("BFMD_SINGLES", s["video_id"], (s["start"], s["end"])),
                            table)
        if "CONSUMED_FINAL_TEST" in uses:
            raise SystemExit("refused: a singles span overlaps a consumed final-test unit")
        p = os.path.join(ROOT, "outputs", "phase5e", "perception", s["span_id"] + ".json.gz")
        if not os.path.exists(p):
            continue
        yield s, p, by_video[s["video_id"]]


def doubles_units():
    from src.contact_events import data_usage as DU
    from src.contact_events import gt_adapters as A
    table = DU.used()
    plan = json.load(open(os.path.join(ROOT, "outputs", "contact_stroke", "diagnostics",
                                       "dev_sample_plan.json"), encoding="utf-8"))
    hits, _ = A.bfmd_doubles()
    by_match = collections.defaultdict(list)
    for h in hits:
        if h["event_type"] == "CONTACT":
            by_match[h["video_key"]].append(int(h["frame"]))
    for u in plan["units"]:
        uses = DU.usages_of(DU.unit_key("BFMD_DOUBLES", u["match"], u["span"]), table)
        if "CONSUMED_FINAL_TEST" in uses or "DEVELOPMENT" not in uses:
            raise SystemExit(f"refused: {u['unit_id']} is not a clean DEVELOPMENT unit")
        yield u, os.path.join(ROOT, "outputs", "contact_stroke", "diagnostics", "perception",
                              u["unit_id"] + ".json.gz"), by_match[u["match"]]


def cmd_dev(limit_singles=None):
    from src.contact_events import evaluation_harness as EH
    from streamlit_app.services import contact_stroke_service as CSS
    frozen = json.load(open(os.path.join(OUT, "protocol.json"), encoding="utf-8"))
    tol, bs, plan_sha = _plan_settings()
    check = EH.protocol(tol, bs)
    if check["protocol_sha256"] != frozen["protocol_sha256"] or plan_sha != \
            frozen["plan_v1_sha256"]:
        raise SystemExit("refused: the protocol or plan v1 changed after freezing")
    global TOL_MS
    TOL_MS = tol
    bundle = CSS.load_models()
    half = int(bundle.contact.half)
    units, skipped = [], collections.Counter()
    for u, path, hits in doubles_units():
        g = json.load(gzip.open(path, "rt", encoding="utf-8"))
        lo, hi = u["interval"]
        truth = sorted(f for f in hits if lo <= f <= hi)
        units.append(run_unit(bundle, g["records"], float(g["fps"]), truth, lo, hi,
                              g.get("video"), _grp(u["match"]), "DOUBLES", half))
        print("D", len(units), units[-1]["arms"]["A_legacy"]["tp"],
              units[-1]["arms"]["G_full"]["tp"], units[-1]["truth"], flush=True)
    n_s = 0
    for s, path, evs in singles_units():
        if limit_singles is not None and n_s >= limit_singles:
            break
        g = json.load(gzip.open(path, "rt", encoding="utf-8"))
        s0, s1 = g["span"]
        lo, hi = s0 + max(half, WARMUP_EXCLUDE), s1 - half
        ivs = sorted({tuple(r["coverage_interval"]) for r in evs
                      if r["coverage_interval"] and r["coverage_interval"][0] <= hi
                      and r["coverage_interval"][1] >= lo})
        if len(ivs) != 1:
            skipped["NOT_INSIDE_ONE_RALLY"] += 1
            continue
        a, b = max(lo, ivs[0][0]), min(hi, ivs[0][1])
        truth = sorted(r["frame"] for r in evs if r["event_type"] == "CONTACT"
                       and a <= r["frame"] <= b)
        if b < a or not truth:
            skipped["NO_TRUTH"] += 1
            continue
        units.append(run_unit(bundle, g["records"], float(g["fps"]), truth, a, b,
                              g.get("video"), _grp(s["video_id"]), "SINGLES", half))
        n_s += 1
        if n_s % 50 == 0:
            print("S", n_s, flush=True)
    results = {"kind": "DEVELOPMENT_DIAGNOSTIC - not independent, not rights-cleared, labels "
                       "single-annotator research-only; cannot satisfy a release gate",
               "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
               "protocol_sha256": frozen["protocol_sha256"], "units": len(units),
               "skipped": dict(skipped), "by_discipline": {}}
    for disc in ("SINGLES", "DOUBLES", "ALL"):
        us = [u for u in units if disc == "ALL" or u["discipline"] == disc]
        if not us:
            continue
        results["by_discipline"][disc] = {
            "units": len(us), "truth_contacts": sum(u["truth"] for u in us),
            "arms": {a: EH.aggregate(us, a, b=bs["resamples"], seed=bs["seed"])
                     for a in EH.ARMS},
            "paired_vs_A": {a: EH.paired_difference(us, a, b=bs["resamples"], seed=bs["seed"])
                            for a in EH.ARMS if a != "A_legacy"},
            "strata_recall": {a: EH.strata_recall(us, a) for a in ("A_legacy", "G_full")},
            "ms_per_unit": round(sum(u["seconds"] for u in us) * 1000 / len(us), 1)}
        if disc == "DOUBLES":
            att = collections.Counter()
            for u in us:
                att.update(u["attribution"] or {})
            results["by_discipline"][disc]["H_attribution"] = {
                **dict(att), "known_player_coverage": (round(att["attributed"] / att["events"], 4)
                                                       if att["events"] else None),
                "accuracy": "NOT_MEASURABLE: the BFMD doubles labels carry no hitter identity"}
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "dev_results.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(results, fh, indent=1, default=str)
    with open(os.path.join(OUT, "dev_units.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump([{k: v for k, v in u.items() if k != "truth_meta"} for u in units], fh,
                  indent=1, default=str)
    for disc, r in results["by_discipline"].items():
        print(disc, r["units"], r["truth_contacts"])
        for a, m in r["arms"].items():
            print("  %-20s P %s R %s FP/min %s dup %s" % (
                a, m["precision"]["value"], m["recall"]["value"],
                m["false_contacts_per_minute"]["value"], m["duplicate_rate"]["value"]))
    return 0


def cmd_final():
    """The independent evaluation. Refuses until every prerequisite is recorded."""
    import contact_evaluation_dataset_check as DC
    reasons = []
    if DC.main([]) != 0:
        reasons.append("EVALUATION_DATASET_NOT_READY (scripts/contact_evaluation_dataset_check.py)")
    if not os.path.exists(AUTH):
        reasons.append("NO_OWNER_AUTHORISATION_TO_CONSUME_THE_HELD_OUT_SET")
    if reasons:
        print(json.dumps({"status": "BLOCKED", "reasons": reasons}, indent=1))
        return 2
    raise SystemExit("not implemented beyond the gate: the held-out run is wired only when a "
                     "frozen dataset exists (no such dataset exists in this repository)")


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    cmd = argv[0] if argv else "dev"
    if cmd == "freeze":
        return cmd_freeze()
    if cmd == "dev":
        lim = int(argv[1]) if len(argv) > 1 else None
        return cmd_dev(lim)
    if cmd == "final":
        return cmd_final()
    raise SystemExit("usage: freeze | dev [limit_singles] | final")


if __name__ == "__main__":
    raise SystemExit(main())
