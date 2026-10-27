"""
The contact page's analysis under `court_policy: shot_consensus` - reached ONLY through that flag.

`flagged_analysis.analyse` dispatches here when the flag is set; with the default it never
imports this module. It runs the SAME served models with the SAME thresholds, and changes one
thing: the court.

    production_first_valid (default)   one court for the whole video: the first valid-flagged
                                       homography, unvalidated, across every camera cut
    shot_consensus (this module)       one validated court PER CAMERA SHOT (court_policy.
                                       shot_plan), and the detector run once per contiguous run
                                       of that shot, given only that run's evidence - so no
                                       window, court or association chain spans a cut or a gap

A SHOT WITHOUT A RELIABLE COURT
    is a typed COURT_UNAVAILABLE in `court_plan`, and its frames are listed in
    `contact.suppressed_runs`: no contact is claimed there, because every one of the detector's
    96 features is court-referenced. Nothing is borrowed from another shot and nothing is zero-
    filled. What does not need the court is kept: the rally block (from the pipeline's own rally
    records) is produced even when no shot has a court, where production returns early.

Everything else - rows, stroke classification, rallies, the unified feed - goes through the
service's own helpers, so the two policies cannot drift in presentation.
"""
from __future__ import annotations

import collections
from typing import Any, Dict, List, Optional, Sequence

from src.contact_events import court_policy as CP

ANALYSIS_VERSION = "shot_court_analysis/1"


def _restrict(d: Dict[int, Any], frames: Sequence[int]) -> Dict[int, Any]:
    return {f: d[f] for f in frames if f in d}


def _merge_runs(results: List[Dict[str, Any]]) -> Dict[str, Any]:
    """One detect_video-shaped result from several per-run results."""
    if not results:
        return {"events": [], "association": {"chains": []}}
    first = results[0]
    not_scored = collections.Counter()
    outcomes = collections.Counter()
    chains, events = [], []
    for r in results:
        events.extend(r.get("events") or [])
        not_scored.update(r.get("frames_not_scored") or {})
        outcomes.update(r.get("association_outcomes") or {})
        chains.extend(((r.get("association") or {}).get("chains")) or [])
    events.sort(key=lambda e: int(e["frame"]))
    return {"events": events, "threshold": first.get("threshold"),
            "threshold_level": first.get("threshold_level"),
            "threshold_selected_on": first.get("threshold_selected_on"),
            "frames_scored": sum(int(r.get("frames_scored") or 0) for r in results),
            "frames_not_scored": dict(not_scored),
            "candidate_frames": sum(int(r.get("candidate_frames") or 0) for r in results),
            "association_method": first.get("association_method"),
            "association_outcomes": dict(outcomes),
            "association": {"chains": chains}}


def _discipline(CSS, per_run: List[Dict[str, Any]]) -> Dict[str, Any]:
    """The service's discipline measure, summed over shots - each measured with its own court."""
    measured = [d for d in per_run if d.get("resolvable_frames")]
    if not measured:
        return {
            "state": CSS.DISCIPLINE_UNKNOWN, "resolvable_frames": 0, "doubles_share": None,
            "singles_share": None, "models_validated_on": CSS.SINGLES,
            "message": ("No frame resolved a player on either half of any camera shot with a "
                        "court, so the discipline could not be measured."),
            "service_version": CSS.SERVICE_VERSION}
    resolvable = sum(d["resolvable_frames"] for d in measured)
    doubles = sum(d.get("doubles_frames", 0) for d in measured)
    singles = sum(d.get("singles_frames", 0) for d in measured)
    share, s_share = doubles / float(resolvable), singles / float(resolvable)
    if share >= CSS.DOUBLES_FRAME_SHARE:
        state = CSS.DOUBLES
    elif s_share >= CSS.SINGLES_FRAME_SHARE:
        state = CSS.SINGLES
    else:
        state = CSS.DISCIPLINE_UNKNOWN
    template = max(measured, key=lambda d: d["resolvable_frames"])
    return {**template, "state": state, "resolvable_frames": resolvable,
            "doubles_frames": doubles, "singles_frames": singles,
            "doubles_share": round(share, 4), "singles_share": round(s_share, 4),
            "matches_training_discipline": state == CSS.SINGLES,
            "message": (CSS.DOUBLES_WARNING if state == CSS.DOUBLES
                        else CSS.UNKNOWN_FORMAT_WARNING if state == CSS.DISCIPLINE_UNKNOWN
                        else None),
            "detail": ("%.1f%% of %d resolvable frame(s), over %d camera shot(s) each measured "
                       "with its own court, hold two or more in-court players on BOTH halves, "
                       "and %.1f%% hold exactly one on each."
                       % (100.0 * share, resolvable, len(measured), 100.0 * s_share)),
            "measured_per_camera_shot": True}


def analyse(bundle, frames: Sequence[dict], analysis: Optional[dict],
            labels: Optional[Dict[str, str]], flags,
            frame_geometry: Optional[dict] = None, court_provider=None) -> Dict[str, Any]:
    from streamlit_app.services import contact_stroke_service as CSS
    from streamlit_app.services import stroke_display_taxonomy as TAX
    frames = [f for f in (frames or []) if isinstance(f, dict)]
    labels = dict(labels or {})
    fps = CSS._fps(analysis)
    video_id = CSS._video_id(analysis, frames)
    out: Dict[str, Any] = {
        "service_version": CSS.SERVICE_VERSION,
        "generated_at": CSS._now(),
        "video_id": video_id,
        "fps": fps,
        "frames_available": len(frames),
        "evidence_source": ("stored perception records, read through "
                            "perception_to_evidence; perception was not re-run"),
        "computed_at_display_time": True,
        "contact": {"available": False, "state": CSS.LAYER_NO_EVIDENCE, "events": [],
                    "message": None},
        "stroke": {"available": False, "state": CSS.LAYER_NO_EVIDENCE, "events": [],
                   "message": None},
        "events": [],
        "models": bundle.describe() if bundle is not None else None,
        "court_policy": {"policy": CP.SHOT_CONSENSUS, "analysis_version": ANALYSIS_VERSION,
                         "flags_fingerprint": getattr(flags, "fingerprint", None)},
    }
    if not frames:
        msg = ("No per-frame records are stored for this analysis, so there is nothing "
               "to detect contacts in.")
        out["contact"].update({"message": msg})
        out["stroke"].update({"message": msg, "state": CSS.LAYER_NO_EVIDENCE})
        return out
    if bundle is None:
        msg = "The contact and stroke models were not loaded."
        out["contact"].update({"state": CSS.LAYER_MODEL_ABSENT, "message": msg})
        out["stroke"].update({"state": CSS.LAYER_MODEL_ABSENT, "message": msg})
        return out

    try:
        from src.contact import detect as CDET
        poses, shuttle, court_valid = CDET.perception_to_evidence(frames)
        if court_provider is not None:
            # court_alignment/1: ONE shot-scoped representation for every consumer
            plan = court_provider.as_plan()
            courts = court_provider.court_frames()
        else:
            plan = CP.shot_plan(frames, geometry=frame_geometry, analysis=analysis)
            courts = CP.court_frames(video_id, plan)
        runs = CP.shot_runs(frames)
    except Exception as exc:                                              # noqa: BLE001
        msg = "Evidence could not be read: %s: %s" % (type(exc).__name__, str(exc)[:200])
        out["contact"].update({"state": CSS.LAYER_FAILED, "message": msg})
        out["stroke"].update({"state": CSS.LAYER_FAILED, "message": msg})
        return out
    out["court_plan"] = plan
    out["frame_geometry"] = plan["frame_geometry"]

    if not courts:
        msg = ("No camera shot has a court that passes validation (%d shot(s) examined; "
               "reasons: %s). The detector's features are court-referenced, so no contact is "
               "claimed; nothing was borrowed from another shot."
               % (len(plan["shots"]), sorted({r for s in plan["shots"] for r in s["reasons"]})))
        out["contact"].update({"state": CSS.LAYER_NO_COURT, "message": msg})
        out["stroke"].update({"state": CSS.LAYER_NO_COURT, "message":
                              "Stroke classification needs contacts, and none were produced."})
        out["court_available"] = False
        out["rally"] = CSS._rally_block(frames, [], {}, fps)
        out["events"] = CSS._unified([], {}, out["rally"], fps)
        return out
    out["court_available"] = True

    # ---------------- per-run evidence and the discipline measure
    per_run = []
    for i, run in enumerate(runs):
        nums = [r["frame_index"] for r in run["records"]]
        court = courts.get(run["shot_id"])
        per_run.append({"index": i, "shot_id": run["shot_id"], "first": run["first_frame"],
                        "last": run["last_frame"], "frames": nums, "court": court,
                        "poses": _restrict(poses, nums), "shuttle": _restrict(shuttle, nums),
                        "court_valid": _restrict(court_valid, nums)})
    out["discipline"] = _discipline(CSS, [CSS.discipline(r["court"], r["poses"])
                                          for r in per_run if r["court"] is not None])

    # ---------------- contact layer, once per run that has a court
    contacts: List[dict] = []
    run_of_frame: Dict[int, dict] = {}
    suppressed = []
    if bundle.contact is None:
        out["contact"].update({"state": CSS.LAYER_MODEL_ABSENT,
                               "message": bundle.contact_error or
                               "The contact model is unavailable."})
    else:
        try:
            results = []
            for r in per_run:
                if r["court"] is None:
                    shot = next(s for s in plan["shots"] if s["shot_id"] == r["shot_id"])
                    suppressed.append({"shot_id": r["shot_id"], "first_frame": r["first"],
                                       "last_frame": r["last"], "frames": len(r["frames"]),
                                       "reasons": list(shot["reasons"])})
                    continue
                det = bundle.contact.detect_video(video_id, r["court"], r["poses"],
                                                  r["shuttle"], r["court_valid"], fps,
                                                  (r["first"], r["last"]))
                for e in det.get("events") or []:
                    run_of_frame[int(e["frame"])] = r
                results.append(det)
            detected = _merge_runs(results)
            contacts = CSS._contact_rows(detected, labels, fps)
            for row in contacts:
                row["camera_shot_id"] = run_of_frame[row["frame"]]["shot_id"]
            out["contact"] = {
                "available": True, "state": CSS.LAYER_OK, "message": None,
                "events": contacts, "total": len(contacts),
                "total_note": ("measured: the detector ran once per contiguous camera-shot run "
                               "with that shot's own validated court, over %d stored frames, "
                               "and emitted this many events" % len(frames)),
                "threshold": detected.get("threshold"),
                "threshold_level": detected.get("threshold_level"),
                "threshold_selected_on": detected.get("threshold_selected_on"),
                "frames_scored": detected.get("frames_scored"),
                "frames_not_scored": detected.get("frames_not_scored"),
                "candidate_frames": detected.get("candidate_frames"),
                "association_method": detected.get("association_method"),
                "association_outcomes": detected.get("association_outcomes"),
                "chains": detected["association"]["chains"],
                "confidence_calibrated": False,
                "confidence_note": ("the probability is an uncalibrated sigmoid, not a "
                                    "validated frequency of being right"),
                "court_policy": CP.SHOT_CONSENSUS,
                "runs_scored": len(results),
                "suppressed_runs": suppressed,
                "suppressed_note": ("frames of camera shots with no validated court: no "
                                    "contact is claimed there"),
            }
        except Exception as exc:                                          # noqa: BLE001
            out["contact"].update({
                "state": CSS.LAYER_FAILED,
                "message": "Contact detection failed: %s: %s" % (type(exc).__name__,
                                                                 str(exc)[:200])})

    # ---------------- stroke layer: each contact through its own shot's court and evidence
    strokes_by_frame: Dict[int, dict] = {}
    if bundle.stroke is None:
        out["stroke"].update({"state": CSS.LAYER_MODEL_ABSENT,
                              "message": bundle.stroke_error or
                              "The stroke model is unavailable."})
    elif not contacts:
        out["stroke"].update({
            "state": CSS.LAYER_NO_EVIDENCE,
            "message": ("Stroke classification runs on contacts. No contact was "
                        "produced, so there was nothing to classify.")})
    else:
        try:
            reduced: Dict[int, dict] = {}
            records = []
            for contact in contacts:
                r = run_of_frame[contact["frame"]]
                if r["index"] not in reduced:
                    reduced[r["index"]] = CSS._one_player_per_side(r["court"], r["poses"])
                records.append(bundle.stroke.classify_contact(
                    video_id, contact["frame"], contact["side"], r["court"],
                    reduced[r["index"]], r["shuttle"], r["court_valid"],
                    contact["player_id"], fps))
            for rec in records:
                strokes_by_frame[int(rec["contact_frame"])] = rec
            rows = CSS._stroke_rows(records, contacts, fps,
                                    bundle.stroke.confidence_threshold)
            statuses = collections.Counter(r["status"] for r in rows)
            out["stroke"] = {
                "available": True, "state": CSS.LAYER_OK, "message": None,
                "events": rows, "total": len(rows),
                "named": sum(1 for r in rows if r["stroke_display"] != TAX.UNKNOWN_DISPLAY),
                "unknown": sum(1 for r in rows if r["stroke_display"] == TAX.UNKNOWN_DISPLAY),
                "by_status": dict(statuses.most_common()),
                "threshold": bundle.stroke_describe.get("confidence_threshold"),
                "threshold_note": ("the classifier's own declared operating point. Below "
                                   "it the label is withheld and the row reads Unknown."),
                "model_labels": list(bundle.stroke_labels),
                "taxonomy_coverage": TAX.coverage(bundle.stroke_labels or None),
                "confidence_calibrated": False,
                "confidence_note": ("an uncalibrated softmax maximum, not a probability "
                                    "of being correct"),
            }
        except Exception as exc:                                          # noqa: BLE001
            out["stroke"].update({
                "state": CSS.LAYER_FAILED,
                "message": "Stroke classification failed: %s: %s" % (type(exc).__name__,
                                                                     str(exc)[:200])})

    out["rally"] = CSS._rally_block(frames, contacts, strokes_by_frame, fps)
    out["events"] = CSS._unified(contacts, strokes_by_frame, out["rally"], fps)
    return out
