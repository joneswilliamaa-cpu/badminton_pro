"""
Read-only contact-evidence diagnostics on DEVELOPMENT data (Phase 2 / Phase 4).

    python scripts/contact_evidence_diagnostics.py registry   # seed the data-usage registry once
    python scripts/contact_evidence_diagnostics.py plan-dev   # new doubles development sample (write-once)
    python scripts/contact_evidence_diagnostics.py perceive   # live perception for that sample
    python scripts/contact_evidence_diagnostics.py run        # per-contact + per-clip diagnostics

DATA (research-only footage; single-annotator labels)
    DEV_DOUBLES      the 5 DEV rallies of the consumed evaluation's plan (DEV, never final)
    DEV_HIGH_SERVE   its 7 DEV High Serve events
    NEW_DEV_DOUBLES  a new seeded sample of BFMD doubles rallies, disjoint from every unit in
                     the data-usage registry, registered as DEVELOPMENT before perception
    SINGLES_SPANS    BFMD singles windows perceived by Phase 5E - the served detector's own
                     TRAINING domain (its labels fitted it), so detector-response figures there
                     are optimistic; shuttle-coverage figures are not affected (the shuttle
                     detector was not trained on BFMD)
    NOT USED: the consumed FINAL_TEST units (registry usage CONSUMED_FINAL_TEST).

Nothing here changes a model, a threshold, a production file or a frozen artifact.
Outputs: outputs/contact_stroke/diagnostics/.
"""
from __future__ import annotations

import argparse
import collections
import csv
import gzip
import hashlib
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.contact_events import data_usage as DU                        # noqa: E402
from src.contact_events import gt_adapters as A                        # noqa: E402

OUT = os.path.join(ROOT, "outputs", "contact_stroke", "diagnostics")
EVAL = os.path.join(ROOT, "outputs", "contact_stroke", "eval")
DEV_PLAN = os.path.join(OUT, "dev_sample_plan.json")
PERC = os.path.join(OUT, "perception")
DOUBLES_VIDEOS = os.path.join(ROOT, "dataset", "BFMD_data", "videos_doubles")

SEED = "contact-diagnostics-dev-2026-10-10"
PER_MATCH = 3
SPAN_MARGIN = 30
MAX_RALLY_FRAMES = 600
BOUNDARY_GUARD = 60
MIN_HITS = 2
STRUCTURAL_EXCLUDE = ("replay", "hawk_eye_challenge", "11-point interval",
                      "21-point interval", "court_cleaning")


def now():
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def sha_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 22), b""):
            h.update(chunk)
    return h.hexdigest()


def order_key(*parts):
    return hashlib.sha256("|".join([SEED] + [str(p) for p in parts]).encode()).hexdigest()


def rel(p):
    try:
        return os.path.relpath(p, ROOT).replace("\\", "/")
    except ValueError:
        return p


# ==================================================================== registry
def cmd_registry():
    """Seed once, from records already on disk. Refuses if the registry has entries."""
    if DU.entries():
        print("refused: the registry already has entries; it is append-only")
        return 2
    singles = sorted(os.path.splitext(f)[0] for f in os.listdir(
        os.path.join(A.BFMD, "annotations", "hit_inferred")))
    DU.append("DETECTOR_TRAINING", [DU.unit_key("BFMD_SINGLES", m) for m in singles],
              "the 12 BFMD singles matches trained, calibrated and tested the served contact "
              "detector (video-level split, src/contact) and the served stroke model",
              "outputs/contact_models/contact_offline_h15_E_full_training_report.json")
    plan = json.load(open(os.path.join(EVAL, "plan.json"), encoding="utf-8"))
    for split, usage in (("FINAL_TEST", "CONSUMED_FINAL_TEST"), ("DEV", "DEVELOPMENT")):
        units = [DU.unit_key("BFMD_DOUBLES", u["match"], u["interval"])
                 for u in plan["doubles"]["units"] if u["split"] == split]
        units += [DU.unit_key("HIGH_SERVE", u["video_sha256"], u["span"])
                  for u in plan["high_serve"]["units"] if u["split"] == split]
        DU.append(usage, units,
                  f"{split} split of the contact candidate evaluation (protocol a56dd9cb)",
                  "outputs/contact_stroke/eval/plan.json, final_runs.jsonl")
    print(json.dumps([{"seq": e["seq"], "usage": e["usage"], "units": len(e["units"])}
                      for e in DU.entries()], indent=1))
    return 0


# ==================================================================== dev sample
def cmd_plan_dev():
    if os.path.exists(DEV_PLAN):
        print("refused: the development sample plan exists and is written once")
        return 2
    table = DU.used()
    if not table:
        print("refused: seed the data-usage registry first (`registry`)")
        return 2
    d_recs, _ = A.bfmd_doubles()
    rallies = A.bfmd_doubles_rallies()
    hits = collections.defaultdict(list)
    for r in d_recs:
        if r["event_type"] == "CONTACT":
            hits[r["video_key"]].append(r["frame"])
    units, skipped_used = [], 0
    for m in sorted(rallies):
        iv = rallies[m]
        hs = sorted(hits[m])
        structural = [x for k in STRUCTURAL_EXCLUDE for x in iv.get(k) or []]
        elig = []
        for a, b in iv.get("Rally") or []:
            inside = [h for h in hs if a <= h <= b]
            near = [h for h in hs if (a - BOUNDARY_GUARD <= h < a) or (b < h <= b + BOUNDARY_GUARD)]
            if len(inside) < MIN_HITS or near or (b - a) > MAX_RALLY_FRAMES:
                continue
            if any(not (b + SPAN_MARGIN < c or d < a - SPAN_MARGIN) for c, d in structural):
                continue
            # the PERCEIVED span must not overlap any used unit either
            if DU.usages_of(DU.unit_key("BFMD_DOUBLES", m, (a - SPAN_MARGIN, b + SPAN_MARGIN)),
                            table):
                skipped_used += 1
                continue
            elig.append((a, b))
        for a, b in sorted(sorted(elig, key=lambda r: order_key(m, r[0]))[:PER_MATCH]):
            units.append({"unit_id": "dvd_%s_%d" % (order_key("u", m)[:8], a), "match": m,
                          "interval": [a, b], "span": [a - SPAN_MARGIN, b + SPAN_MARGIN]})
    doc = {"created_at": now(), "seed": SEED, "per_match": PER_MATCH,
           "rule": "same eligibility as the consumed plan; any rally whose perceived span "
                   "overlaps a registered unit is skipped", "skipped_already_used": skipped_used,
           "units": units}
    os.makedirs(OUT, exist_ok=True)
    with open(DEV_PLAN, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(doc, fh, indent=1)
    DU.append("DEVELOPMENT", [DU.unit_key("BFMD_DOUBLES", u["match"], u["span"])
                              for u in units],
              "new doubles development sample for read-only evidence diagnostics; "
              "registered BEFORE perception", rel(DEV_PLAN))
    print(json.dumps({"units": len(units), "skipped_already_used": skipped_used}, indent=1))
    return 0


def cmd_perceive():
    from run_unified_pipeline import load_configs
    from src.unified_pipeline import UnifiedPerceptionPipeline
    from player_tracking.schemas import to_jsonable
    import cv2
    plan = json.load(open(DEV_PLAN, encoding="utf-8"))
    todo = [u for u in plan["units"]
            if not os.path.exists(os.path.join(PERC, u["unit_id"] + ".json.gz"))]
    print("units to perceive:", len(todo), flush=True)
    if not todo:
        return 0
    cfg, base, _, _ = load_configs(os.path.join(ROOT, "config", "unified_pipeline.yaml"))
    pipe = UnifiedPerceptionPipeline(cfg, base)
    os.makedirs(PERC, exist_ok=True)
    for i, u in enumerate(todo):
        video = os.path.join(DOUBLES_VIDEOS, u["match"] + ".mp4")
        cap = cv2.VideoCapture(video)
        fps = cap.get(cv2.CAP_PROP_FPS) or 0.0
        cap.release()
        if abs(fps - A.BFMD_FPS) > 0.05:
            print(f"  {u['unit_id']}: fps {fps} != 30: SKIPPED", flush=True)
            continue
        s0, s1 = u["span"]
        pipe.cfg["video"]["start_sec"] = s0 / fps
        pipe.cfg["video"]["seconds"] = (s1 - s0 + 1) / fps
        recs = []
        t0 = time.perf_counter()
        pipe.run(video, on_record=recs.append)
        out = os.path.join(PERC, u["unit_id"] + ".json.gz")
        with gzip.open(out + ".part", "wt", encoding="utf-8") as fh:
            json.dump({"unit_id": u["unit_id"], "video": rel(video), "span": [s0, s1],
                       "fps": fps, "seconds": round(time.perf_counter() - t0, 1),
                       "records": to_jsonable(recs)}, fh)
        os.replace(out + ".part", out)
        print("  [%d/%d] %s %d frames %.0fs" % (i + 1, len(todo), u["unit_id"], len(recs),
                                               time.perf_counter() - t0), flush=True)
    return 0


WARM = os.path.join(OUT, "warmup")
WARM_LEADS = (30, 150)          # frames of perception before the rally interval: cold vs warm
WARM_UNITS = 3                  # the first DEVELOPMENT-sample rallies in plan order


def cmd_warmup():
    """
    Controlled cold-start test on DEVELOPMENT rallies: perceive the same rally twice, starting
    30 and 150 frames before it, and compare the evidence on IDENTICAL frames (the rally
    interval). Answers whether evidence near a perception start is thinner because of the
    start itself, which the span diagnostics cannot separate from what sits near a start.
    """
    from run_unified_pipeline import load_configs
    from src.unified_pipeline import UnifiedPerceptionPipeline
    from src.contact_events import diagnostics as D
    plan = json.load(open(DEV_PLAN, encoding="utf-8"))
    units = plan["units"][:WARM_UNITS]
    cfg, base, _, _ = load_configs(os.path.join(ROOT, "config", "unified_pipeline.yaml"))
    pipe = UnifiedPerceptionPipeline(cfg, base)
    rows = []
    for u in units:
        video = os.path.join(DOUBLES_VIDEOS, u["match"] + ".mp4")
        a, b = u["interval"]
        runs = {}
        for lead in WARM_LEADS:
            s0, s1 = a - lead, b
            pipe.cfg["video"]["start_sec"] = s0 / A.BFMD_FPS
            pipe.cfg["video"]["seconds"] = (s1 - s0 + 1) / A.BFMD_FPS
            recs = []
            pipe.run(video, on_record=recs.append)
            from player_tracking.schemas import to_jsonable
            runs[lead] = {r["frame_index"]: r for r in to_jsonable(recs)}
        cold, warm = runs[WARM_LEADS[0]], runs[WARM_LEADS[1]]
        frames = sorted(set(cold) & set(warm))
        sc, sw = D.shuttle_frames(cold), D.shuttle_frames(warm)
        by_offset = collections.defaultdict(lambda: {"frames": 0, "shuttle_cold": 0,
                                                     "shuttle_warm": 0, "players_cold": 0,
                                                     "players_warm": 0, "pose_cold": 0,
                                                     "pose_warm": 0})
        for f in frames:
            k = "0-29" if f - (a - WARM_LEADS[0]) < 30 else (
                "30-59" if f - (a - WARM_LEADS[0]) < 60 else ">=60")
            x = by_offset[k]
            x["frames"] += 1
            x["shuttle_cold"] += int(f in sc)
            x["shuttle_warm"] += int(f in sw)
            for tag, src in (("cold", cold), ("warm", warm)):
                ps = D._players(src.get(f))
                x["players_" + tag] += len(ps)
                x["pose_" + tag] += sum(1 for p in ps if D._wrists(p))
        rows.append({"unit_id": u["unit_id"], "match": u["match"], "interval": [a, b],
                     "frames_compared": len(frames), "by_frames_after_cold_start":
                         dict(by_offset)})
        print(json.dumps(rows[-1]), flush=True)
    os.makedirs(WARM, exist_ok=True)
    with open(os.path.join(WARM, "warmup_comparison.json"), "w", encoding="utf-8",
              newline="\n") as fh:
        json.dump({"generated_at": now(), "leads_frames": WARM_LEADS, "units": rows,
                   "note": "development rallies; identical frames perceived from two start "
                           "points"}, fh, indent=1)
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    for c in ("registry", "plan-dev", "perceive", "run", "warmup"):
        sub.add_parser(c)
    a = ap.parse_args(argv)
    if a.cmd == "run":
        return cmd_run()
    return {"registry": cmd_registry, "plan-dev": cmd_plan_dev,
            "perceive": cmd_perceive, "warmup": cmd_warmup}[a.cmd]()


def _vfr_table():
    """video path -> VFR flag, from the timestamp validation (None if not probed)."""
    p = os.path.join(ROOT, "outputs", "contact_stroke", "timestamp_validation.json")
    if not os.path.exists(p):
        return {}
    d = json.load(open(p, encoding="utf-8"))
    return {r["video"]: r.get("timing_class") == "VFR_OR_GAPS" for r in d["videos"]
            if "timing_class" in r}


def _units():
    """Every DEVELOPMENT unit, with truth, region and the clock status of its labels."""
    d_recs, _ = A.bfmd_doubles()
    s_recs, _ = A.bfmd_singles()
    by = collections.defaultdict(list)
    for r in d_recs:
        by[("D", r["video_key"])].append(r)
    for r in s_recs:
        by[("S", r["video_key"])].append(r)
    plan = json.load(open(os.path.join(EVAL, "plan.json"), encoding="utf-8"))
    dev = json.load(open(DEV_PLAN, encoding="utf-8"))
    table = DU.used()
    units = []

    def doubles(u, perc, dataset):
        a, b = u["interval"]
        recs = by[("D", u["match"])]
        units.append({"dataset": dataset, "unit_id": u["unit_id"], "perception": perc,
                      "video": rel(os.path.join(DOUBLES_VIDEOS, u["match"] + ".mp4")),
                      "region": [a, b], "exhaustive": True, "clock_verified": True,
                      "truth": [r["frame"] for r in recs if r["event_type"] == "CONTACT"
                                and a <= r["frame"] <= b],
                      "roles": {r["frame"]: r["contact_role"] for r in recs
                                if r["event_type"] == "CONTACT"},
                      "other_events": {r["frame"]: r["event_type"] for r in recs
                                       if r["event_type"] != "CONTACT" and a <= r["frame"] <= b},
                      "usage_check": DU.unit_key("BFMD_DOUBLES", u["match"], u["span"])})

    for u in plan["doubles"]["units"]:
        if u["split"] == "DEV":
            doubles(u, os.path.join(EVAL, "perception", u["unit_id"] + ".json.gz"),
                    "DEV_DOUBLES")
    for u in dev["units"]:
        doubles(u, os.path.join(PERC, u["unit_id"] + ".json.gz"), "NEW_DEV_DOUBLES")
    clock = {r["unit_id"]: r["status"] for r in json.load(open(os.path.join(
        EVAL, "clock_check.json"), encoding="utf-8"))["high_serve"]}
    for u in plan["high_serve"]["units"]:
        if u["split"] != "DEV" or u["observability"] != "OBSERVED":
            continue
        units.append({"dataset": "DEV_HIGH_SERVE", "unit_id": u["unit_id"],
                      "perception": os.path.join(ROOT, u["perception"]),
                      "video": None, "region": None, "exhaustive": False,
                      "clock_verified": clock.get(u["unit_id"]) == "CONSISTENT",
                      "truth": [u["truth_frame"]], "roles": {u["truth_frame"]: "SERVE"},
                      "other_events": {},
                      "usage_check": DU.unit_key("HIGH_SERVE", u["video_sha256"], u["span"])})
    sp = json.load(open(os.path.join(ROOT, "outputs", "phase5e", "span_plan.json"),
                        encoding="utf-8"))
    for s in sp["spans"]:
        perc = os.path.join(ROOT, "outputs", "phase5e", "perception", s["span_id"] + ".json.gz")
        if not os.path.exists(perc):
            continue
        recs = by[("S", s["video_id"])]
        units.append({"dataset": "SINGLES_SPANS", "unit_id": s["span_id"], "perception": perc,
                      "video": None, "region": None, "exhaustive": True, "clock_verified": True,
                      "singles_records": recs,
                      "usage_check": DU.unit_key("BFMD_SINGLES", s["video_id"], None)})
    for u in units:
        uses = DU.usages_of(u["usage_check"], table)
        if "CONSUMED_FINAL_TEST" in uses:
            raise SystemExit(f"refused: {u['unit_id']} overlaps a consumed final-test unit")
        u["registered_usages"] = sorted(uses)
    return units


def cmd_run():
    from src.contact import detect as CDET
    from src.contact_events import candidates as C
    from src.contact_events import diagnostics as D
    from src.contact_events import evaluation as E
    from streamlit_app.services.contact_stroke_service import CONTACT_CHECKPOINT, court_frame_for
    det = CDET.ContactDetector.load(CONTACT_CHECKPOINT, expect_mode="offline")
    half = int(det.half)
    vfr_of = _vfr_table()
    rows, fps_rows, clips, skipped = [], [], [], collections.Counter()
    t0 = time.time()
    for n, u in enumerate(_units()):
        if not os.path.exists(u["perception"]):
            skipped["NO_PERCEPTION"] += 1
            continue
        g = json.load(gzip.open(u["perception"], "rt", encoding="utf-8"))
        recs, fps = g["records"], float(g["fps"])
        s0, s1 = g["span"]
        video = u["video"] or (g.get("video") or "").replace("\\", "/")
        vfr = vfr_of.get(video)
        by_frame = C.index_records(recs)
        sh = D.shuttle_frames(by_frame)
        tol = E.tolerance_frames(fps)
        lo, hi = s0 + half, s1 - half
        if u["dataset"] == "SINGLES_SPANS":
            ivs = sorted({tuple(r["coverage_interval"]) for r in u["singles_records"]
                          if r["coverage_interval"] and r["coverage_interval"][0] <= hi
                          and r["coverage_interval"][1] >= lo})
            if len(ivs) != 1:
                skipped["SINGLES_SPAN_NOT_INSIDE_ONE_RALLY"] += 1
                continue
            a, b = max(lo, ivs[0][0]), min(hi, ivs[0][1])
            recs_s = u["singles_records"]
            truth = [r["frame"] for r in recs_s if r["event_type"] == "CONTACT"
                     and a <= r["frame"] <= b]
            roles = {r["frame"]: r["contact_role"] for r in recs_s
                     if r["event_type"] == "CONTACT"}
            other = {r["frame"]: r["event_type"] for r in recs_s
                     if r["event_type"] != "CONTACT" and a <= r["frame"] <= b}
            region = [a, b]
        elif u["dataset"] == "DEV_HIGH_SERVE":
            truth, roles, other = u["truth"], u["roles"], {}
            region = [lo, hi]
        else:
            truth, roles, other = u["truth"], u["roles"], u["other_events"]
            region = [max(lo, u["region"][0]), min(hi, u["region"][1])]
        if not truth or region[1] < region[0]:
            skipped["NO_TRUTH_IN_SCOREABLE_REGION"] += 1
            continue
        court = court_frame_for(u["unit_id"], recs)
        if court is None:
            skipped["NO_COURT"] += 1
            continue
        res = C.build(det, recs, fps, u["unit_id"], court, keep_scores=True)
        events = C.production_events(res)
        scores = res["scores"]
        thr = res["detector_run"]["threshold"]
        crow = []
        for t in truth:
            r = D.contact_row(t, by_frame, sh, fps, half, events, scores, thr, tol,
                              u["clock_verified"], vfr)
            r.update({"dataset": u["dataset"], "unit_id": u["unit_id"],
                      "role": roles.get(t, "UNKNOWN"), "video": video,
                      "training_domain": u["dataset"] == "SINGLES_SPANS"})
            crow.append(r)
        frows = []
        if u["exhaustive"]:
            s = E.score_unit({"unit_id": u["unit_id"], "kind": "EXHAUSTIVE", "region": region,
                              "truth": truth, "other_events": other}, events, fps)
            for p in s["false_contacts"]:
                fr = D.false_contact_row(p, by_frame, sh, fps, half, truth, other, tol)
                fr.update({"dataset": u["dataset"], "unit_id": u["unit_id"]})
                frows.append(fr)
        elif u["dataset"] == "DEV_HIGH_SERVE":
            t = truth[0]
            s = E.score_unit({"unit_id": u["unit_id"], "kind": "PRE_SERVE",
                              "region": [lo, t - tol - 1], "truth": []}, events, fps)
            for p in s["false_contacts"]:
                fr = D.false_contact_row(p, by_frame, sh, fps, half, truth, {}, tol)
                fr.update({"dataset": u["dataset"], "unit_id": u["unit_id"]})
                frows.append(fr)
        rows += crow
        fps_rows += frows
        cs = D.clip_summary(u["unit_id"], crow, frows, res["candidates"], u["exhaustive"]
                            or u["dataset"] == "DEV_HIGH_SERVE")
        cs.update({"dataset": u["dataset"], "video": video, "fps": fps, "video_vfr": vfr,
                   "seconds_scored": round((region[1] - region[0] + 1) / fps, 3),
                   "registered_usages": u["registered_usages"]})
        clips.append(cs)
        if n % 100 == 0:
            print(f"  {n} units, {len(rows)} contacts, {time.time() - t0:.0f}s", flush=True)
    os.makedirs(OUT, exist_ok=True)
    for name, data in (("contact_rows.jsonl", rows), ("false_contacts.jsonl", fps_rows)):
        with open(os.path.join(OUT, name), "w", encoding="utf-8", newline="\n") as fh:
            for r in data:
                fh.write(json.dumps(r, default=str) + "\n")
    summary = summarise(rows, fps_rows, clips)
    summary.update({"generated_at": now(), "skipped_units": dict(skipped),
                    "seconds": round(time.time() - t0, 1),
                    "consumed_final_test_units_read": 0,
                    "note": ("read-only diagnostics on DEVELOPMENT data; SINGLES_SPANS is the "
                             "served detector's training domain, so its detector outcomes "
                             "are optimistic")})
    with open(os.path.join(OUT, "clip_summaries.json"), "w", encoding="utf-8",
              newline="\n") as fh:
        json.dump(clips, fh, indent=1, default=str)
    with open(os.path.join(OUT, "summary.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(summary, fh, indent=1, default=str)
    _csv(rows)
    print(json.dumps({k: summary["by_dataset"][k]["contacts"] for k in summary["by_dataset"]}))
    print("written", rel(OUT))
    return 0


def _bin(n):
    return "0" if n == 0 else "1-3" if n <= 3 else "4-8" if n <= 8 else ">=9"


def summarise(rows, frows, clips):
    out = {"by_dataset": {}}
    for ds in sorted({r["dataset"] for r in rows}):
        rs = [r for r in rows if r["dataset"] == ds]
        fs = [f for f in frows if f["dataset"] == ds]
        att = collections.Counter(r["attribution"] for r in rs)
        by_near = collections.defaultdict(lambda: [0, 0])
        by_pat = collections.defaultdict(lambda: [0, 0])
        by_role = collections.defaultdict(lambda: [0, 0])
        rack = collections.defaultdict(lambda: [0, 0])
        for r in rs:
            hit = r["attribution"] == "DETECTED"
            for tab, key in ((by_near, _bin(r["shuttle"]["detections_near"])),
                             (by_pat, r["shuttle"]["pattern"]), (by_role, r["role"]),
                             (rack, r["geometry"]["racket_shuttle"])):
                tab[key][0] += int(hit)
                tab[key][1] += 1
        late = [r["detector"]["nearest_event_offset_frames"] for r in rs
                if r["detector"]["outcome"] in ("DETECTED_LATE", "DETECTED_EARLY")]
        first_after = [r["shuttle"]["first_at_or_after_offset_frames"] for r in rs
                       if r["shuttle"]["pattern"] == "LATE_ONLY"]
        secs = sum(c["seconds_scored"] for c in clips if c["dataset"] == ds
                   and c["false_contacts"] is not None)
        out["by_dataset"][ds] = {
            "contacts": len(rs), "clips": sum(1 for c in clips if c["dataset"] == ds),
            "attribution": dict(att.most_common()),
            "recall_by_shuttle_detections_near": {k: {"detected": v[0], "n": v[1]}
                                                 for k, v in sorted(by_near.items())},
            "recall_by_shuttle_pattern": {k: {"detected": v[0], "n": v[1]}
                                          for k, v in sorted(by_pat.items())},
            "recall_by_role": {k: {"detected": v[0], "n": v[1]} for k, v in sorted(by_role.items())},
            "recall_by_racket_shuttle_geometry": {k: {"detected": v[0], "n": v[1]}
                                                  for k, v in sorted(rack.items())},
            "timing_offsets_frames_late_or_early": dict(sorted(collections.Counter(late).items())),
            "late_only_first_detection_offsets": dict(sorted(collections.Counter(
                first_after).items())),
            "false_contacts": len(fs), "false_contact_seconds": round(secs, 2),
            "false_contact_kinds": dict(collections.Counter(f["kind"] for f in fs)),
            "false_contact_flags": dict(collections.Counter(x for f in fs for x in f["flags"])),
            "clock_unverified_contacts": sum(1 for r in rs
                                             if r["annotation"]["clock_verified"] is False),
            "vfr_contacts": sum(1 for r in rs if r["annotation"]["video_vfr"]),
            "training_domain": ds == "SINGLES_SPANS"}
    return out


def _csv(rows):
    cols = ["dataset", "unit_id", "frame", "fps", "role", "attribution",
            "shuttle.pattern", "shuttle.detections_near", "shuttle.nearest_offset_frames",
            "detector.outcome", "detector.nearest_event_offset_frames",
            "detector.peak_probability_within_tolerance", "geometry.racket_shuttle",
            "geometry.nearest_wrist_distance_h", "geometry.wrist_peak_speed_h_per_s",
            "camera.cut_in_window", "camera.people_in_frame", "annotation.clock_verified",
            "annotation.video_vfr"]
    with open(os.path.join(OUT, "contact_rows.csv"), "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(cols)
        for r in rows:
            vals = []
            for c in cols:
                v = r
                for part in c.split("."):
                    v = v.get(part) if isinstance(v, dict) else None
                vals.append(v)
            w.writerow(vals)


if __name__ == "__main__":
    raise SystemExit(main())
