"""
Warm-up adequacy and decoder equivalence on DEVELOPMENT rallies (Phase 3).

    python scripts/contact_trial_warmup_sweep.py      # outputs/contact_stroke/trial/warmup_sweep.json

For each selected development rally (BFMD doubles, the registered development sample): run the
trial path (`trial_inference.run_trial`, exact-pts frames) over the SAME scored interval with
warm-ups of 0, 0.5, 1, 2 and 4 s, and with an 8 s REFERENCE. On every scored frame, compare the
evidence (players, players with a visible wrist, confirmed players, shuttle) and the contact
detector's score with the reference. A warm-up is adequate for a rally when its scored frames
match the reference. Whether one length is adequate everywhere is what this measures, not
assumes.

Decoder equivalence: for two rallies, the production `VideoReader` (OpenCV seek-then-read;
exact on these constant-rate videos) and the trial `PtsFrameReader` are run with the same 2 s
warm-up and compared frame by frame.

Every perceived span (warm-up included) is checked against the data-usage registry first: a
span overlapping a CONSUMED_FINAL_TEST unit is skipped; the rest are registered DEVELOPMENT
before any perception.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.contact_events import data_usage as DU                        # noqa: E402
from src.contact_events import gt_adapters as A                        # noqa: E402

OUT = os.path.join(ROOT, "outputs", "contact_stroke", "trial")
DEV_PLAN = os.path.join(ROOT, "outputs", "contact_stroke", "diagnostics", "dev_sample_plan.json")
DOUBLES_VIDEOS = os.path.join(ROOT, "dataset", "BFMD_data", "videos_doubles")
WARMUPS_S = (0.0, 0.5, 1.0, 2.0, 4.0)
REFERENCE_S = 8.0
UNITS = 5
DECODER_UNITS = 2
SEED = "contact-warmup-sweep-2026-10-10"


def _key(*p):
    return hashlib.sha256("|".join((SEED,) + tuple(str(x) for x in p)).encode()).hexdigest()


def _frame_evidence(r):
    from src.contact_events import diagnostics as D
    ps = D._players(r)
    return {"players": len(ps), "wrist_players": sum(1 for p in ps if D._wrists(p)),
            "confirmed": sum(1 for p in ps if p.get("confirmed")),
            "shuttle": bool((r.get("shuttle") or {}).get("bbox"))}


def main():
    from run_unified_pipeline import load_configs
    from src.unified_pipeline import UnifiedPerceptionPipeline
    from src.contact import detect as CDET
    from src.contact_events import timebase as TB
    from src.contact_events import trial_inference as TI
    from streamlit_app.services.contact_stroke_service import CONTACT_CHECKPOINT, court_frame_for
    plan = json.load(open(DEV_PLAN, encoding="utf-8"))
    table_reg = DU.used()
    units = sorted(plan["units"], key=lambda u: _key(u["unit_id"]))
    chosen, skipped = [], []
    lead = int(REFERENCE_S * A.BFMD_FPS) + 1
    for u in units:
        a, b = u["interval"]
        span = DU.unit_key("BFMD_DOUBLES", u["match"], (a - lead, b + 30))
        if "CONSUMED_FINAL_TEST" in DU.usages_of(span, table_reg):
            skipped.append(u["unit_id"])
            continue
        chosen.append(dict(u, sweep_span=[a - lead, b + 30]))
        if len(chosen) == UNITS:
            break
    DU.append("DEVELOPMENT", [DU.unit_key("BFMD_DOUBLES", u["match"], u["sweep_span"])
                              for u in chosen],
              "warm-up sweep spans (warm-up frames included); registered before perception",
              "scripts/contact_trial_warmup_sweep.py")
    cfg, base, _, _ = load_configs(os.path.join(ROOT, "config", "unified_pipeline.yaml"))
    det = CDET.ContactDetector.load(CONTACT_CHECKPOINT, expect_mode="offline")
    # One pipeline for every run: `run()` builds all per-video state (tracker included) at
    # its start, so no tracker state carries between runs, and the models load once.
    pipe = UnifiedPerceptionPipeline(cfg, base)
    d_recs, _ = A.bfmd_doubles()
    rows = []
    for n, u in enumerate(chosen):
        video = os.path.join(DOUBLES_VIDEOS, u["match"] + ".mp4")
        table = TB.frame_table(video)
        a, b = u["interval"]
        start_s, end_s = table.index_to_time(a), table.index_to_time(b)
        truth = [r["frame"] for r in d_recs if r["video_key"] == u["match"]
                 and r["event_type"] == "CONTACT" and a <= r["frame"] <= b]
        runs = {}
        for w in WARMUPS_S + (REFERENCE_S,):
            t0 = time.perf_counter()
            res = TI.run_trial(video, start_s, end_s, w, det, pipe, court_frame_for,
                               table=table)
            recs = res.pop("_records")
            runs[w] = {"res": res, "ev": {r["frame_index"]: _frame_evidence(r) for r in recs
                                           if r["trial_role"] == "SCORED"},
                       "seconds": round(time.perf_counter() - t0, 1)}
            print(f"  {u['unit_id']} warm-up {w:>4}s: {res['tracker_state']['state']:<22} "
                  f"{res['roles']} {runs[w]['seconds']}s", flush=True)
        ref = runs[REFERENCE_S]
        per_w = {}
        for w in WARMUPS_S:
            r = runs[w]
            frames = sorted(set(r["ev"]) & set(ref["ev"]))
            same = sum(1 for f in frames if r["ev"][f] == ref["ev"][f])
            first_diff = next((f - a for f in frames if r["ev"][f] != ref["ev"][f]), None)
            last_diff = max((f - a for f in frames if r["ev"][f] != ref["ev"][f]), default=None)
            rs = r["res"].get("scores_in_scored_interval") or {}
            fs = ref["res"].get("scores_in_scored_interval") or {}
            near = [(abs(float(rs.get(str(f), 0)) - float(fs.get(str(f), 0))))
                    for t in truth for f in range(t - 5, t + 6) if str(f) in fs or str(f) in rs]
            ev_r = sorted(c["frame"] for c in r["res"]["candidates"]
                          if c["status"] != "CANDIDATE_REJECTED")
            ev_f = sorted(c["frame"] for c in ref["res"]["candidates"]
                          if c["status"] != "CANDIDATE_REJECTED")
            per_w[str(w)] = {
                "tracker_state": r["res"]["tracker_state"]["state"],
                "warmup_frames_processed": r["res"]["tracker_state"]["warmup_frames_processed"],
                "cuts_in_warmup": r["res"]["tracker_state"]["camera_cuts_in_warmup"],
                "scored_frames_compared": len(frames),
                "frames_identical_evidence": same,
                "share_identical": round(same / len(frames), 4) if frames else None,
                "first_differing_frame_after_start": first_diff,
                "last_differing_frame_after_start": last_diff,
                "max_abs_score_diff_near_contacts": round(max(near), 4) if near else None,
                "production_events_identical_to_reference": ev_r == ev_f,
                "events": ev_r, "reference_events": ev_f}
        rows.append({"unit_id": u["unit_id"], "interval": [a, b], "truth_contacts": len(truth),
                     "timing_class": ref["res"]["timebase"]["timing_class"],
                     "reference_tracker_state": ref["res"]["tracker_state"],
                     "by_warmup_s": per_w,
                     "reader_verification": ref["res"]["reader"]["verification"]})
    # ---- decoder equivalence: production OpenCV reader vs trial pts reader, same frames
    dec = []
    for u in chosen[:DECODER_UNITS]:
        video = os.path.join(DOUBLES_VIDEOS, u["match"] + ".mp4")
        table = TB.frame_table(video)
        a, b = u["interval"]
        res = TI.run_trial(video, table.index_to_time(a), table.index_to_time(b), 2.0, det,
                           pipe, court_frame_for, table=table)
        trial = {r["frame_index"]: r for r in res.pop("_records")}
        f0, f1 = min(trial), max(trial)
        pipe.cfg["video"]["start_sec"] = f0 / A.BFMD_FPS
        pipe.cfg["video"]["seconds"] = (f1 - f0 + 1) / A.BFMD_FPS
        prod = []
        pipe.run(video, on_record=prod.append)            # the production VideoReader
        pipe.cfg["video"]["start_sec"] = 0.0
        pipe.cfg["video"]["seconds"] = 0.0
        from player_tracking.schemas import to_jsonable
        prod = {r["frame_index"]: r for r in to_jsonable(prod)}
        frames = sorted(set(prod) & set(trial))
        sh_same = sum(1 for f in frames if bool((prod[f].get("shuttle") or {}).get("bbox"))
                      == bool((trial[f].get("shuttle") or {}).get("bbox")))
        pl_same = sum(1 for f in frames if len(prod[f].get("players") or [])
                      == len(trial[f].get("players") or []))
        dev = [abs(a_ - b_) for f in frames
               for a_, b_ in [((prod[f].get("shuttle") or {}).get("bbox") or [None])[0:1] +
                              ((trial[f].get("shuttle") or {}).get("bbox") or [None])[0:1]]
               if a_ is not None and b_ is not None]
        dec.append({"unit_id": u["unit_id"], "frames_compared": len(frames),
                    "first_index_equal": min(prod) == min(trial),
                    "shuttle_presence_agreement": round(sh_same / len(frames), 4),
                    "player_count_agreement": round(pl_same / len(frames), 4),
                    "shuttle_x_abs_diff_px_median": (sorted(dev)[len(dev) // 2] if dev
                                                     else None)})
        print("  decoder", json.dumps(dec[-1]), flush=True)
    os.makedirs(OUT, exist_ok=True)
    doc = {"generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "warmups_s": list(WARMUPS_S),
           "reference_s": REFERENCE_S, "units": rows, "skipped_overlapping_consumed": skipped,
           "decoder_equivalence": dec,
           "note": "DEVELOPMENT rallies; evidence and scores are compared, nothing is scored "
                   "against labels for performance"}
    with open(os.path.join(OUT, "warmup_sweep.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(doc, fh, indent=1, default=str)
    print("written", os.path.join(OUT, "warmup_sweep.json"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
