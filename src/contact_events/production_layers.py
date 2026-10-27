"""
The additive experimental layers on the contact page's result - each behind its own flag.

`flagged_analysis.analyse` calls `attach` ONLY when some flag differs from production. With every
flag at its default this module is never imported and the result gains no key.

    shuttle_trajectory   -> result["shuttle_trajectory"]
    temporal_contact     -> result["contact_candidates"], result["stroke_gate"]
    doubles_attribution  -> result["doubles_attribution"]
    contact_diagnostics  -> result["contact_diagnostics"]
    (any flag)           -> result["contact_flags"]   versions + fingerprint, so a changed output
                                                       is attributable to a configuration

RULES
    - ADDITIVE: no layer writes `contact`, `stroke`, `rally` or `events`. Tests compare those
      four keys against the stored baseline digests with every boolean flag on.
    - FAIL SAFE: a layer that raises becomes {"available": False, "state": "LAYER_FAILED"} and
      the rest of the result is untouched.
    - NO SHARED STATE: everything is computed from this call's records; nothing is cached at
      module level, so consecutive videos (and camera shots) cannot leak into each other.
    - GEOMETRY: the layers' court evidence is the validated per-shot plan (court_policy), never
      production's first-valid court, whichever policy produced the contacts. A shot without a
      court yields court-free evidence only.
    - SCORED ONLY: records that carry `trial_role` (the trial path) contribute warm-up and
      context frames as evidence, but only contacts on SCORED frames are attributed.
"""
from __future__ import annotations

import collections
import traceback
from typing import Any, Dict, List, Optional, Sequence

from src.contact_events import court_policy as CP
from src.contact_events import doubles_attribution as DA
from src.contact_events import player_evidence as PE
from src.contact_events import shuttle_trajectory as ST
from src.contact_events import temporal_contact as TC

LAYERS_VERSION = "contact_production_layers/1"
TIMEBASE_PRODUCTION = "PRODUCTION_READER_INDEX_OVER_FPS"


def _failed(exc: BaseException) -> Dict[str, Any]:
    return {"available": False, "state": "LAYER_FAILED",
            "message": "%s: %s" % (type(exc).__name__, str(exc)[:200]),
            "where": traceback.format_exc(limit=2).strip().splitlines()[-1][:200]}


def _guard(fn):
    try:
        return fn()
    except Exception as exc:                                              # noqa: BLE001
        return _failed(exc)


class Context:
    """Everything the layers share, built once per call from this call's records only."""

    def __init__(self, frames: Sequence[dict], analysis: Optional[dict], result: Dict[str, Any],
                 timebase: Optional[str] = None, frame_geometry: Optional[dict] = None):
        from streamlit_app.services import contact_stroke_service as CSS
        self.frames = [f for f in frames if isinstance(f, dict)]
        self.fps = CSS._fps(analysis)
        self.video_id = CSS._video_id(analysis, self.frames)
        self.by_frame = {}
        for r in self.frames:
            f = r.get("frame_index")
            if isinstance(f, int) and f not in self.by_frame:
                self.by_frame[f] = r
        self.timebase = timebase or (analysis or {}).get("timebase") or TIMEBASE_PRODUCTION
        self.plan = result.get("court_plan") or CP.shot_plan(
            self.frames, geometry=frame_geometry, analysis=analysis)
        self.frame_geometry = self.plan["frame_geometry"]
        self.courts = CP.court_frames(self.video_id, self.plan)
        self.runs = CP.shot_runs(self.frames)
        # ONE timeline for every layer below (frame_timeline/1): presentation timestamps from
        # the analysis's own video when it can be read, else the records' index / fps - labelled
        from src.contact_events import timeline as TL
        a = analysis or {}
        video = a.get("video") if isinstance(a.get("video"), str) else None
        self.timeline = TL.build(self.frames, video, nominal_fps=self.fps,
                                 index_verified=a.get("timebase") == "TRIAL_PTS_READER")
        self.times = self.timeline.times_for(sorted(self.by_frame))
        quads = {s["shot_id"]: s["quad"] for s in self.plan["shots"]
                 if s.get("status") == CP.COURT_AVAILABLE and s.get("quad")}
        self.traj = ST.build(self.frames, cfg={"max_predict_frames": 2},
                             timebase=self.timeline.source, times=self.times,
                             court_quads=quads)
        self.idx = ST.index(self.traj)
        self.contacts = list(((result.get("contact") or {}).get("events")) or [])
        self.versions = {
            "contact_model": ((result.get("models") or {}).get("contact_model") or {}).get(
                "model_version") if isinstance(result.get("models"), dict) else None,
            "service": result.get("service_version"),
            "trajectory": ST.TRAJECTORY_VERSION, "player_evidence": PE.EVIDENCE_VERSION,
            "court_plan": CP.PLAN_VERSION, "feature_contract": TC.CONTRACT_VERSION,
            "timeline": self.timeline.doc["timeline_version"], "layers": LAYERS_VERSION}

    def run_for(self, frame: int):
        return PE.run_of(frame, self.runs)

    def court_for(self, run) -> Any:
        return self.courts.get(run["shot_id"]) if run is not None else None

    def scored(self, frame: int) -> bool:
        role = (self.by_frame.get(frame) or {}).get("trial_role")
        return role in (None, "SCORED")


# ------------------------------------------------------------------ layers
def trajectory_layer(ctx: Context) -> Dict[str, Any]:
    return ST.summary(ctx.traj, [c["frame"] for c in ctx.contacts])


def attribution_layer(ctx: Context) -> Dict[str, Any]:
    records, excluded = [], []
    for c in ctx.contacts:
        f = int(c["frame"])
        if not ctx.scored(f):
            excluded.append({"frame": f, "reason": "NOT_IN_SCORED_INTERVAL",
                             "trial_role": ctx.by_frame[f].get("trial_role")})
            continue
        run = ctx.run_for(f)
        court = ctx.court_for(run)
        win = PE.window(ctx.by_frame, f, run, court)
        tracker = PE.tracker_state(f, run, ctx.fps, times=ctx.times)
        rec = DA.attribute(c, ctx.traj, win, tracker, court is not None, ctx.video_id,
                           ctx.versions, idx=ctx.idx, times=ctx.times)
        rec["players_in_window"] = win["n_plausible"]
        rec["capacity_exceeded"] = win["capacity_exceeded"]
        records.append(rec)
    n = len(records)
    known = sum(1 for r in records if r["attribution"] == DA.TRACK)
    reasons = collections.Counter(x for r in records for x in r["unknown_reasons"])
    return {"available": True, "state": "OK", "schema": DA.ATTRIBUTION_SCHEMA,
            "records": records, "excluded_not_scored": excluded,
            "summary": {"contacts": n, "attributed_to_a_track": known, "unknown": n - known,
                        "known_player_coverage": round(known / n, 4) if n else None,
                        "unknown_reasons": dict(reasons.most_common()),
                        "plausible_players_max": max((r["players_in_window"] for r in records),
                                                     default=0)},
            "metrics": {"contact_precision_recall": "NOT_MEASURED",
                        "attribution_accuracy": "NOT_MEASURED",
                        "why": ("PREDICTIVE_EVALUATION_BLOCKED: no independent reference "
                                "contacts with known hitters exist for this footage "
                                "(reports/CONTACT_EVALUATION_READINESS.md)")},
            "identity_untouched": True,
            "label": "UNVERIFIED"}


def candidates_layer(ctx: Context, bundle) -> Dict[str, Any]:
    from src.contact_events import candidates as C
    from streamlit_app.services import contact_stroke_service as CSS
    if bundle is None or bundle.contact is None:
        return {"available": False, "state": "MODEL_ABSENT",
                "message": "the served contact model is not loaded"}
    policy = getattr(ctx, "court_policy", CP.PRODUCTION)
    cands: List[dict] = []
    if policy == CP.SHOT_CONSENSUS:
        for run in ctx.runs:
            court = ctx.court_for(run)
            if court is None:
                continue
            res = C.build(bundle.contact, run["records"], ctx.fps, ctx.video_id, court,
                          frame_range=(run["first_frame"], run["last_frame"]))
            cands.extend(res["candidates"])
    else:
        court = CSS.court_frame_for(ctx.video_id, ctx.frames)          # the production court
        if court is not None:
            cands = C.build(bundle.contact, ctx.frames, ctx.fps, ctx.video_id,
                            court)["candidates"]
    ctx.candidates_raw = list(cands)
    rows = []
    for c in sorted(cands, key=lambda c: c["frame"]):
        f = c["frame"]
        run = ctx.run_for(f)
        win = PE.window(ctx.by_frame, f, run, ctx.court_for(run))
        tracker = PE.tracker_state(f, run, ctx.fps)
        fw = TC.feature_window(f, ctx.traj, ctx.idx, win, run, tracker,
                               ctx.court_for(run) is not None)
        errs = TC.validate(fw)
        masks = list(zip(*fw["masks"]))
        rows.append({
            "candidate_id": c["candidate_id"], "frame": f,
            "timestamp_s": (ctx.by_frame.get(f) or {}).get("timestamp_seconds"),
            "status": c["status"], "outcome": TC.outcome(c), "reasons": c["reasons"],
            "detector_probability": round(c["detector_probability"], 6),
            "probability_calibrated": False, "detector_threshold": c["detector_threshold"],
            "tracker_state": tracker["state"], "scored": ctx.scored(f),
            "feature_window_errors": errs,
            "mask_share": {n: round(sum(1 for b in m if b) / float(len(m)), 3)
                           for n, m in zip(fw["mask_names"], masks)},
        })
    produced = sorted(r["frame"] for r in rows if r["status"] != C.REJECTED)
    served = sorted(int(c["frame"]) for c in ctx.contacts)
    return {"available": True, "state": "OK", "contract": TC.contract(),
            "model_state": TC.MODEL_STATE, "training_gate": TC.gate_status(),
            "candidates": rows,
            "counts": dict(collections.Counter(r["outcome"] for r in rows)),
            "served_events_reproduced": produced == served,
            "label": "UNVERIFIED"}


def event_detection_layer(ctx: Context) -> Dict[str, Any]:
    """contact_event_detector/1 over the candidates the candidates layer generated."""
    from src.contact_events import event_detector as ED
    cands = getattr(ctx, "candidates_raw", None)
    if cands is None:
        return {"available": False, "state": "NO_CANDIDATES",
                "message": "the candidate layer did not run"}
    courts = ctx.courts if getattr(ctx, "court_policy", CP.PRODUCTION) == CP.SHOT_CONSENSUS \
        else None
    res = ED.detect(cands, ctx.traj, ctx.timeline, ctx.runs, courts, ctx.fps,
                    DA.video_ref(ctx.video_id))
    for e in res["events"]:
        e["scored"] = ctx.scored(e["frame_index"])
    return {"available": True, "state": "OK", **res, "label": "UNVERIFIED",
            "timeline_source": ctx.timeline.source}


def stroke_gate_layer(result: Dict[str, Any], cands: Dict[str, Any]) -> Dict[str, Any]:
    """A verdict per stroke row. The rows themselves are never altered or removed."""
    from src.contact_events import stroke_gate as SG
    by_frame = {r["frame"]: r for r in (cands.get("candidates") or [])} \
        if cands.get("available") else {}
    verdicts = []
    for row in ((result.get("stroke") or {}).get("events")) or []:
        f = row.get("frame")
        c = by_frame.get(f)
        if c is None:
            v, why = "STROKE_UNVERIFIED", "NO_CANDIDATE_RECORD_FOR_CONTACT"
        elif c["outcome"] == TC.OUT_UNCERTAIN:
            v, why = "STROKE_BLOCKED", "CONTACT_EVIDENCE_INSUFFICIENT:" + ",".join(c["reasons"])
        elif c["outcome"] == TC.OUT_BELOW:
            v, why = "STROKE_BLOCKED", "CONTACT_BELOW_THRESHOLD"
        else:
            v, why = "STROKE_UNVERIFIED", "CONTACT_QUALITY_NOT_VALIDATED"
        verdicts.append({"frame": f, "verdict": v, "reason": why,
                         "contact_confidence": c["detector_probability"] if c else None,
                         "tracker_state": c["tracker_state"] if c else None})
    nine = SG.nine_class()
    return {"available": True, "state": "OK", "verdicts": verdicts,
            "counts": dict(collections.Counter(v["verdict"] for v in verdicts)),
            "taxonomy_nine_class": nine,
            "taxonomy_unchanged": tuple(nine) == tuple(SG.NINE_EXPECTED),
            "stroke_training": "NOT_PERFORMED", "stroke_enablement": "UNCHANGED",
            "why": ("contact quality is not validated (CONTACT_EVALUATION_READINESS.md: "
                    "NOT_READY); every stroke is UNVERIFIED, and BLOCKED where the contact "
                    "evidence itself is insufficient")}


def diagnostics_layer(ctx: Context) -> Dict[str, Any]:
    per_contact = []
    for c in ctx.contacts:
        f = int(c["frame"])
        run = ctx.run_for(f)
        win = PE.window(ctx.by_frame, f, run, ctx.court_for(run))
        per_contact.append({
            "frame": f, "timestamp_s": (ctx.by_frame.get(f) or {}).get("timestamp_seconds"),
            "timestamp_s_index_over_fps": round(f / ctx.fps, 4) if ctx.fps else None,
            "camera_shot_id": run["shot_id"] if run else None,
            "run": [run["first_frame"], run["last_frame"]] if run else None,
            "court_status": (CP.COURT_AVAILABLE if ctx.court_for(run) is not None
                             else CP.COURT_UNAVAILABLE),
            "tracker_state": PE.tracker_state(f, run, ctx.fps, times=ctx.times),
            "scored": ctx.scored(f),
            "player_window": PE.compact(win)})
    segs = ctx.traj["segments"]
    return {
        "available": True, "state": "OK",
        "timebase": {"source": ctx.timeline.source, "fps": ctx.fps,
                     "pts_available": ctx.timeline.source == "PTS_PYAV",
                     "timeline": ctx.timeline.describe(),
                     "note": (None if ctx.timeline.source == "PTS_PYAV" else
                              "the video could not be read for presentation timestamps; times "
                              "are the records' index / fps and are UNVERIFIED"),
                     **ctx.traj["accounting"],
                     "segment_starts": dict(collections.Counter(s["starts_because"]
                                                                for s in segs)),
                     "timestamp_gaps": [[s["first_frame"], s["starts_because"]] for s in segs
                                        if s["starts_because"] in
                                        ("TIMESTAMP_GAP", "DUPLICATE_OR_NONMONOTONIC_TIMESTAMP",
                                         "FRAME_GAP")]},
        "court_plan": ctx.plan,
        "frame_geometry": ctx.frame_geometry,
        "analysis_path": getattr(ctx, "analysis_path", None),
        "trajectory_points": [[p["frame"], p["status"],
                               None if p["x"] is None else round(p["x"], 1),
                               None if p["y"] is None else round(p["y"], 1), p["fragment"],
                               p["shot_id"]] for p in ctx.traj["points"]],
        "trajectory_point_fields": ["frame", "status", "x", "y", "fragment", "shot_id"],
        "trajectory_breaks": ctx.traj["breaks"],
        "per_contact": per_contact,
        "versions": ctx.versions, "label": "UNVERIFIED"}


# ------------------------------------------------------------------ entry
def attach(result: Dict[str, Any], bundle, frames: Sequence[dict], analysis: Optional[dict],
           flags, court_policy_effective: str, timebase: Optional[str] = None,
           frame_geometry: Optional[dict] = None, analysis_path: Optional[str] = None
           ) -> Dict[str, Any]:
    result["contact_flags"] = {**flags.describe(), "layers_version": LAYERS_VERSION,
                               "court_policy_effective": court_policy_effective}
    wanted = [k for k in ("shuttle_trajectory", "temporal_contact", "doubles_attribution",
                          "contact_diagnostics") if getattr(flags, k)]
    if not wanted:
        return result
    try:
        ctx = Context(frames or [], analysis, result, timebase, frame_geometry)
        ctx.court_policy = court_policy_effective
        ctx.analysis_path = analysis_path
        result["contact_flags"]["frame_geometry"] = ctx.frame_geometry
    except Exception as exc:                                              # noqa: BLE001
        failed = _failed(exc)
        for k, key in (("shuttle_trajectory", "shuttle_trajectory"),
                       ("temporal_contact", "contact_candidates"),
                       ("doubles_attribution", "doubles_attribution"),
                       ("contact_diagnostics", "contact_diagnostics")):
            if k in wanted:
                result[key] = dict(failed)
        return result
    if flags.shuttle_trajectory:
        result["shuttle_trajectory"] = _guard(lambda: trajectory_layer(ctx))
    result["contact_timeline"] = _guard(lambda: ctx.timeline.describe())
    if flags.temporal_contact:
        result["contact_candidates"] = _guard(lambda: candidates_layer(ctx, bundle))
        result["contact_event_detection"] = _guard(lambda: event_detection_layer(ctx))
        result["stroke_gate"] = _guard(lambda: stroke_gate_layer(result,
                                                                 result["contact_candidates"]))
    if flags.doubles_attribution:
        result["doubles_attribution"] = _guard(lambda: attribution_layer(ctx))
    if flags.contact_diagnostics:
        result["contact_diagnostics"] = _guard(lambda: diagnostics_layer(ctx))
    return result
