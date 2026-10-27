"""
Dry run of the flag-gated doubles contact layers through the flagged entry point.

    python scripts/doubles_contact_dry_run.py      # outputs/contact_stroke/doubles/dry_run.json

WHAT IT RUNS (no training, no calibration, no new weights, no consumed final-test data)
    1. the three stored production uploads under three configurations:
         DEFAULT          every flag at its default         -> must equal the baseline digests
         ADDITIVE         four additive layers, production court -> production keys unchanged
         SHOT_CONSENSUS   per-shot court + the four layers  -> production keys may change
    2. the 21 BFMD doubles DEVELOPMENT rallies already perceived by an earlier round
       (outputs/contact_stroke/diagnostics/perception), each re-checked against the data-usage
       registry first: refused if it overlaps a consumed final test or detector training.

WHAT IT REPORTS
    software behaviour (layer states, schema validation of every feature window, determinism,
    runtime) and DIAGNOSTIC observations on development data that earlier rounds already read.
    The contact precision / recall against the BFMD doubles hits is a development diagnostic:
    single-annotator labels, research-only rights, data seen before. It is NOT an evaluation,
    and nothing was tuned on it. Attribution accuracy cannot be computed: the BFMD doubles
    labels carry no hitter identity.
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

OUT = os.path.join(ROOT, "outputs", "contact_stroke", "doubles")
DEV_PLAN = os.path.join(ROOT, "outputs", "contact_stroke", "diagnostics", "dev_sample_plan.json")
PERC = os.path.join(ROOT, "outputs", "contact_stroke", "diagnostics", "perception")
ADDITIVE = {"shuttle_trajectory": True, "temporal_contact": True,
            "doubles_attribution": True, "contact_diagnostics": True}
CONFIGS = {"DEFAULT": None, "ADDITIVE": ADDITIVE,
           "SHOT_CONSENSUS": {"court_policy": "shot_consensus", **ADDITIVE}}
TOL = 5


def _digest(res):
    import contact_stroke_baseline as B
    core = {k: B._strip(res.get(k)) for k in ("contact", "stroke", "rally", "events")}
    return hashlib.sha256(json.dumps(core, sort_keys=True, default=str).encode()).hexdigest()


def _rss_mb():
    try:
        import psutil
        return round(psutil.Process().memory_info().rss / 2 ** 20, 1)
    except Exception:                                                     # noqa: BLE001
        return None


def _summary(res, lo=None, hi=None):
    def inside(f):
        return (lo is None or f >= lo) and (hi is None or f <= hi)
    out = {"contact_state": (res.get("contact") or {}).get("state"),
           "contacts": [c["frame"] for c in (res.get("contact") or {}).get("events") or []
                        if inside(c["frame"])]}
    plan = res.get("court_plan")
    if plan:
        out["court_plan"] = {"shots": len(plan["shots"]),
                             "with_court": plan["shots_with_court"],
                             "without_court": plan["shots_without_court"],
                             "frame_wh_source": plan["frame_wh_source"],
                             "unavailable_reasons": dict(collections.Counter(
                                 r for s in plan["shots"] for r in s["reasons"])),
                             "rejected": dict(sum((collections.Counter(s["rejected"])
                                                   for s in plan["shots"]),
                                                  collections.Counter()))}
        out["suppressed_frames"] = sum(s["frames"] for s in (res["contact"].get(
            "suppressed_runs") or []))
    da = res.get("doubles_attribution") or {}
    if da.get("state") == "OK":
        recs = [r for r in da["records"] if inside(r["frame"])]
        out["attribution"] = {
            "contacts": len(recs),
            "attributed": sum(1 for r in recs if r["attribution"] == "TRACK"),
            "unknown_reasons": dict(collections.Counter(x for r in recs
                                                        for x in r["unknown_reasons"])),
            "plausible_players": dict(collections.Counter(r["players_in_window"] for r in recs)),
            "capacity_exceeded": sum(1 for r in recs if r["capacity_exceeded"]),
            "tracker_states": dict(collections.Counter(r["tracker_state"]["state"]
                                                       for r in recs)),
            "uncertainty": dict(collections.Counter(r["uncertainty_status"] for r in recs))}
    cc = res.get("contact_candidates") or {}
    if cc.get("state") == "OK":
        out["candidates"] = {"counts": cc["counts"],
                             "served_events_reproduced": cc["served_events_reproduced"],
                             "feature_window_errors": sum(len(c["feature_window_errors"])
                                                          for c in cc["candidates"]),
                             "windows": len(cc["candidates"])}
    st = res.get("shuttle_trajectory") or {}
    if st.get("state") == "OK":
        out["trajectory"] = {"observed_share": st["observed_share"],
                             "status_counts": st["status_counts"],
                             "segments": st["segments"], "segment_starts": st["segment_starts"],
                             "fragments": st["fragments"], "breaks": st["breaks"],
                             "speed_px_per_frame": st["speed_px_per_frame"]}
    sg = res.get("stroke_gate") or {}
    if sg.get("state") == "OK":
        out["stroke_gate"] = sg["counts"]
    for k in ("shuttle_trajectory", "contact_candidates", "doubles_attribution",
              "contact_diagnostics", "stroke_gate"):
        if isinstance(res.get(k), dict) and res[k].get("state") == "LAYER_FAILED":
            out.setdefault("failed_layers", {})[k] = res[k]["message"]
    return out


def main():
    import contact_stroke_baseline as B
    from src.contact_events import data_usage as DU
    from src.contact_events import evaluation as EV
    from src.contact_events import gt_adapters as A
    from src.contact_events import production_flags as PF
    from streamlit_app.services import contact_stroke_service as CSS
    from src.contact_events import flagged_analysis as FA
    from streamlit_app.services import contact_analysis_router as CAR

    bundle = CSS.load_models()
    base = json.load(open(B.BASE, encoding="utf-8"))["analyse_digests"]
    doc = {"generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
           "kind": "DRY_RUN_AND_DEVELOPMENT_DIAGNOSTIC - not an evaluation",
           "production_fixtures": {}, "development_doubles": {}, "totals": {}}
    for name, vals in CONFIGS.items():
        PF.override_for_tests(vals)
        try:
            for aid in B.ANALYSES:
                frames, analysis = B._load(aid)
                t0 = time.perf_counter()
                res = FA.analyse(bundle, frames, analysis,
                                 frame_geometry=CAR.decoded_frame_geometry(analysis))
                dt = time.perf_counter() - t0
                doc["production_fixtures"].setdefault(aid, {})[name] = {
                    "digest_equals_baseline": _digest(res) == base[aid]["sha256"],
                    "seconds": round(dt, 3), "frames": len(frames), **_summary(res)}
        finally:
            PF.override_for_tests(None)

    plan = json.load(open(DEV_PLAN, encoding="utf-8"))
    used = DU.used()
    hits, _ = A.bfmd_doubles()
    by_match = collections.defaultdict(list)
    for h in hits:
        if h["event_type"] == "CONTACT":
            by_match[h["video_key"]].append(int(h["frame"]))
    totals = {n: collections.Counter() for n in CONFIGS}
    rss0 = _rss_mb()
    for u in plan["units"]:
        key = DU.unit_key("BFMD_DOUBLES", u["match"], u["span"])
        uses = DU.usages_of(key, used)
        if "CONSUMED_FINAL_TEST" in uses or "DETECTOR_TRAINING" in uses:
            raise SystemExit(f"refused: {u['unit_id']} overlaps {sorted(uses)}")
        g = json.load(gzip.open(os.path.join(PERC, u["unit_id"] + ".json.gz"), "rt",
                                encoding="utf-8"))
        recs, fps = g["records"], float(g["fps"])
        geometry = CAR.decoded_frame_geometry({"video": g["video"]})   # path read, not written
        lo, hi = u["interval"]
        truth = sorted(f for f in by_match[u["match"]] if lo <= f <= hi)
        row = {"unit_registered_as": sorted(uses), "frames": len(recs),
               "frame_geometry": {k: geometry.get(k) for k in ("status", "width", "height",
                                                              "source", "container_agrees")},
               "scored_interval_frames": hi - lo + 1, "truth_contacts": len(truth)}
        for name, vals in CONFIGS.items():
            PF.override_for_tests(vals)
            try:
                t0 = time.perf_counter()
                res = FA.analyse(bundle, recs, {"fps": fps}, frame_geometry=geometry)
                dt = time.perf_counter() - t0
            finally:
                PF.override_for_tests(None)
            s = _summary(res, lo, hi)
            m = EV.match(truth, s["contacts"], TOL)
            s.update({"tp": m["tp"], "fp": m["fp"], "fn": m["fn"], "seconds": round(dt, 3),
                      "production_digest": _digest(res)})
            totals[name].update({"tp": m["tp"], "fp": m["fp"], "fn": m["fn"],
                                 "seconds_x1000": int(dt * 1000),
                                 "frames": len(recs)})
            if "attribution" in s:
                totals[name].update({"attr_contacts": s["attribution"]["contacts"],
                                     "attr_known": s["attribution"]["attributed"]})
                for r, n in s["attribution"]["unknown_reasons"].items():
                    totals[name]["unknown:" + r] += n
            if "candidates" in s:
                totals[name]["feature_window_errors"] += s["candidates"]["feature_window_errors"]
                totals[name]["feature_windows"] += s["candidates"]["windows"]
            if "court_plan" in s:
                totals[name]["shots"] += s["court_plan"]["shots"]
                totals[name]["shots_without_court"] += s["court_plan"]["without_court"]
                totals[name]["suppressed_frames"] += s["suppressed_frames"]
            s.pop("contacts")
            row[name] = s
        row["additive_layers_left_production_keys_unchanged"] = (
            row["ADDITIVE"]["production_digest"] == row["DEFAULT"]["production_digest"])
        doc["development_doubles"][u["unit_id"]] = row
        print(u["unit_id"], {n: (row[n]["tp"], row[n]["fp"], row[n]["fn"]) for n in CONFIGS},
              flush=True)
    for name, t in totals.items():
        tp, fp, fn = t["tp"], t["fp"], t["fn"]
        doc["totals"][name] = {
            **dict(t),
            "precision_dev_diagnostic": round(tp / (tp + fp), 4) if tp + fp else None,
            "recall_dev_diagnostic": round(tp / (tp + fn), 4) if tp + fn else None,
            "recall_wilson95": EV.wilson(tp, tp + fn),
            "known_player_coverage": (round(t["attr_known"] / t["attr_contacts"], 4)
                                      if t.get("attr_contacts") else None),
            "ms_per_frame": round(t["seconds_x1000"] / t["frames"], 3) if t["frames"] else None}
    doc["rss_mb"] = {"start": rss0, "end": _rss_mb()}
    doc["additive_parity_all_rallies"] = all(
        r["additive_layers_left_production_keys_unchanged"]
        for r in doc["development_doubles"].values())
    doc["note"] = ("precision/recall here: BFMD doubles hits, single annotator, research-only, "
                   "development rallies read in earlier rounds, tolerance 5 frames, contacts "
                   "inside each rally's interval only. A diagnostic, not an evaluation; the "
                   "acceptance bar is not applied to it.")
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "dry_run.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(doc, fh, indent=1, default=str)
    print(json.dumps(doc["totals"], indent=1, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
