"""
DoublesStrokePipeline (`doubles_stroke_pipeline/1`): hit -> hitter -> stroke for up to FOUR
tracked players, built only from components that already exist. DISABLED by default.

    detect_candidate_hit()     the existing contact events, normalised and de-duplicated; never
                               re-detected (src/stroke_temporal/contact_adapter)
    attribute_hitter()         src/contact_events/doubles_attribution.attribute over the
                               four-player evidence window (player_evidence.window), the per-shot
                               court plan and the observed shuttle trajectory - all through
                               production_layers.Context, exactly as the contact page builds them
    prepare_player_sequence()  ONE track's own observations, full COCO-17 pose; never another id
    classify_stroke()          a classifier BACKEND, or an explicit refusal
    predict_event()            one doubles_stroke_event/1 record (contract.py)
    load_model(), validate_checkpoint(), health_check()

WHY DOUBLES STROKES ARE NOT CLASSIFIED (audit, reports/DOUBLES_STROKE_CLASSIFICATION.md)
    No candidate model accepts four players with a verified checkpoint:
      - BST_CG_AP (src/stroke_bst): two player slots; its upstream frame rule zeroes every frame
        without EXACTLY two in-court players, so a doubles frame is not a valid input. Picking
        two of the four would be an unvalidated change of the training distribution.
      - TemPose: `num_people` is an architecture parameter, trained with 2; no weights published.
      - BSDPose: single-person features; no weights published.
      - Badminton-hit-detection: hit / near-hit / far-hit only, no stroke type; no licence.
    So `classify_stroke` returns `unsupported` for DOUBLES and for an UNKNOWN format (fail
    closed, as match_format_service does). For SINGLES the only backend is BST, itself disabled
    with no verified checkpoint, so today every classification is a refusal.

THE HITTER IS NOT "THE NEAREST PLAYER"
    doubles_attribution requires an observed (never interpolated) shuttle, a visible wrist in the
    same frame, reach relative to box height, the contact's court half when the shot has a
    validated court, a margin over the runner-up, no overlap at the contact, a warm tracker and
    agreeing wrist motion. Any failure is `unknown_hitter` with every reason.
"""
from __future__ import annotations

import json
import math
import os
from typing import Any, Dict, Iterable, List, Optional, Sequence

from src.stroke_doubles import contract as K

VERSION = "doubles_stroke_pipeline/1"
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CONFIG_PATH = os.path.join(ROOT, "config", "doubles_stroke_classification.json")
SINGLES, DOUBLES = "SINGLES", "DOUBLES"
FORMATS = (SINGLES, DOUBLES, "UNKNOWN_FORMAT")
BACKENDS = (None, "bst")
ANCHOR_STATUSES = ("CONTACT_CONFIRMED", "CONTACT_CANDIDATE", "SERVED_UNVERIFIED")
N_KEYPOINTS = 17
MAX_SEQUENCE_FRAMES = 300            # a request beyond 10 s at 30 fps is refused, not truncated

DEFAULTS = {"enabled": False, "classifier_backend": None, "device": "cpu",
            "abstain_below_score": None}


# ------------------------------------------------------------------ configuration
def load_config(path: str = CONFIG_PATH) -> Dict[str, Any]:
    """Fail CLOSED: an unreadable or inconsistent file means disabled, with the reasons."""
    try:
        with open(path, encoding="utf-8") as fh:
            raw = json.load(fh)
        if not isinstance(raw, dict):
            raise ValueError("not an object")
    except (OSError, ValueError) as exc:
        return {**DEFAULTS, "config_problems": ["CONFIG_UNREADABLE:%s" % type(exc).__name__]}
    cfg = {**DEFAULTS, **raw}
    problems = []
    if not isinstance(cfg.get("enabled"), bool):
        problems.append("ENABLED_NOT_A_BOOLEAN")
    if cfg.get("classifier_backend") not in BACKENDS:
        problems.append("CLASSIFIER_BACKEND_NOT_SUPPORTED:%s" % cfg.get("classifier_backend"))
    if cfg.get("device") not in ("cpu", "cuda", "auto"):
        problems.append("DEVICE_NOT_SUPPORTED:%s" % cfg.get("device"))
    t = cfg.get("abstain_below_score")
    if t is not None and (not isinstance(t, (int, float)) or isinstance(t, bool)
                          or not 0 < t < 1):
        problems.append("ABSTAIN_THRESHOLD_INVALID")
    if problems:
        cfg["enabled"] = False
    cfg["config_problems"] = problems
    return cfg


def validate_video(video: Dict[str, Any]) -> List[str]:
    if not isinstance(video, dict):
        return ["VIDEO_CONTEXT_MISSING"]
    out = []
    fps = video.get("fps")
    if not isinstance(fps, (int, float)) or isinstance(fps, bool) or not math.isfinite(fps) \
            or fps <= 0:
        out.append("INVALID_FPS")
    for k in ("width", "height"):
        v = video.get(k)
        if not isinstance(v, int) or isinstance(v, bool) or v <= 0:
            out.append("INVALID_FRAME_SIZE:%s" % k)
    if video.get("match_format") not in FORMATS:
        out.append("MATCH_FORMAT_INVALID:%s" % video.get("match_format"))
    return out


def player_sequence(by_frame: Dict[int, dict], track_id: int, start: int,
                    end: int) -> Dict[str, Any]:
    """[start, end) observations of ONE tracker id. A frame where that id is absent is
    missing; a `predicted` box carries no measured pose. Another id is never taken in, even
    at the same place or after a switch - joining tracks is the identity system's job.
    Shared by the batch path and the live buffers (buffers.FourPlayerBuffers)."""
    if not isinstance(track_id, int) or isinstance(track_id, bool):
        return {"track_id": track_id, "status": "INVALID_TRACK_ID", "observations": []}
    if not (isinstance(start, int) and isinstance(end, int)) or end <= start or \
            end - start > MAX_SEQUENCE_FRAMES:
        return {"track_id": track_id, "status": "INVALID_WINDOW", "observations": []}
    obs, missing, predicted, flags = [], [], [], set()
    for f in range(start, end):
        rows = [p for p in ((by_frame.get(f) or {}).get("players") or [])
                if isinstance(p, dict) and p.get("local_track_id") == track_id]
        if not rows:
            missing.append(f)
            continue
        if len(rows) > 1:
            flags.add("DUPLICATE_TRACK_ID_IN_FRAME")
            missing.append(f)
            continue
        p = rows[0]
        if p.get("provenance") == "predicted":
            predicted.append(f)
            continue
        kps = ((p.get("pose") or {}).get("keypoints")) or []
        pts = [[k.get("x"), k.get("y"), k.get("confidence")] if isinstance(k, dict)
               else [None, None, None] for k in kps]
        if len(pts) != N_KEYPOINTS:
            pts = [[None, None, None]] * N_KEYPOINTS
            flags.add("POSE_MISSING_OR_MALFORMED")
        obs.append({"frame": f, "bbox": p.get("bbox"), "keypoints": pts,
                    "pose_status": (p.get("pose") or {}).get("status"),
                    "timestamp_s": (by_frame.get(f) or {}).get("timestamp_seconds")})
    n = end - start
    gaps, run = 0, 0
    present = {o["frame"] for o in obs}
    for f in range(start, end):
        run = 0 if f in present else run + 1
        gaps = max(gaps, run)
    return {"track_id": track_id, "start": start, "end": end, "frames": n,
            "observed_frames": len(obs), "missing_frames": len(missing),
            "predicted_frames": len(predicted), "longest_gap": gaps,
            "coverage": round(len(obs) / n, 4), "flags": sorted(flags),
            "status": "OK" if obs else "NO_OBSERVATIONS", "observations": obs}


# ------------------------------------------------------------------ classifier backends
class BSTSinglesBackend:
    """BST for SINGLES only, through its own disabled-by-default adapter (src/stroke_bst).
    The BST config decides whether it may run; this backend never enables it."""

    model_id = "bst"
    requires_court_geometry = True      # BST's frame rule needs a valid court homography

    def __init__(self, classifier=None):
        if classifier is None:
            from src.stroke_bst.classifier import BSTStrokeClassifier
            classifier = BSTStrokeClassifier()
        self.clf = classifier

    def validate_checkpoint(self) -> Dict[str, Any]:
        return self.clf.validate_checkpoint()

    def load_model(self) -> bool:
        return self.clf.load_model()

    def classify(self, hit, attribution, ctx, video) -> Dict[str, Any]:
        from src.stroke_bst import classifier as BC
        from src.stroke_bst import segmentation as SEG
        v = self.clf.cfg.get("variant") or {}
        strategy = v.get("segmentation") or "middle_in_a_sec"
        w = {**SEG.window(hit["frame_index"], video["fps"], strategy),
             "event_id": hit["event_id"], "frame_index": hit["frame_index"],
             "contact_status": hit["contact_status"], "strategy": strategy}
        r = self.clf.classify_event(ctx.by_frame, w, {**video, "match_format": SINGLES})
        base = {"model_id": self.model_id, "taxonomy": r.get("taxonomy"),
                "reasons": ["BST:%s" % x for x in r.get("reasons") or []]}
        st = r["status"]
        if st in (BC.DISABLED, BC.MODEL_UNAVAILABLE):
            return {**base, "status": K.C_MODEL_UNAVAILABLE,
                    "reasons": base["reasons"] + ["BST_%s" % st]}
        if st == BC.INSUFFICIENT_INPUT:
            q = r.get("input_quality") or {}
            if q.get("court_geometry_valid") is False:
                return {**base, "status": K.C_INVALID_GEOMETRY}
            return {**base, "status": K.C_INSUFFICIENT}
        if st == BC.ERROR:
            return {**base, "status": K.C_ERROR}
        if st in (BC.UNKNOWN, BC.AMBIGUOUS):
            return {**base, "status": K.C_UNKNOWN, "reasons": base["reasons"] + ["BST_%s" % st]}
        if r.get("hitter_track_id") != attribution.get("track_id"):
            return {**base, "status": K.C_UNKNOWN,
                    "reasons": base["reasons"] + ["BST_HITTER_DISAGREES_WITH_ATTRIBUTION"]}
        from src.stroke_bst import preprocessing as BPP
        return {**base, "status": K.C_CLASSIFIED, "stroke_label": r.get("stroke_label"),
                "class_id": r.get("class_id"), "confidence": r.get("confidence"),
                "checkpoint_sha256": r.get("checkpoint_sha256"),
                "class_scores": r.get("top3"), "preprocessing_version": BPP.VERSION,
                "model_version": BC.VERSION}


# ------------------------------------------------------------------ the pipeline
class DoublesStrokePipeline:
    def __init__(self, config: Optional[Dict[str, Any]] = None,
                 config_path: str = CONFIG_PATH, backend=None):
        self.cfg = config if config is not None else load_config(config_path)
        self._backend = backend
        self.load_problem: Optional[str] = None

    # ---- model
    def backend(self):
        if self._backend is None and self.cfg.get("classifier_backend") == "bst":
            self._backend = BSTSinglesBackend()
        return self._backend

    def validate_checkpoint(self) -> Dict[str, Any]:
        b = self.backend()
        if b is None:
            return {"ok": False, "reasons": ["NO_CLASSIFIER_BACKEND_CONFIGURED"]}
        return b.validate_checkpoint()

    def load_model(self) -> bool:
        """Once per worker, through the backend's own cache. Never raises."""
        if not self.cfg.get("enabled"):
            self.load_problem = "DISABLED"
            return False
        b = self.backend()
        if b is None:
            self.load_problem = "NO_CLASSIFIER_BACKEND_CONFIGURED"
            return False
        try:
            ok = b.load_model()
        except Exception as exc:                                      # noqa: BLE001
            self.load_problem = "LOAD_FAILED:%s" % type(exc).__name__
            return False
        self.load_problem = None if ok else ",".join(b.validate_checkpoint().get("reasons")
                                                     or ["BACKEND_NOT_LOADED"])
        return ok

    def health_check(self) -> Dict[str, Any]:
        loaded = self.load_model() if self.cfg.get("enabled") else False
        return {"version": VERSION, "enabled": bool(self.cfg.get("enabled")),
                "config_problems": list(self.cfg.get("config_problems") or []),
                "classifier_backend": self.cfg.get("classifier_backend"),
                "classifier_loaded": loaded,
                "load_problem": None if loaded else (self.load_problem or "DISABLED"),
                "doubles_classification": "UNSUPPORTED_NO_VALIDATED_FOUR_PLAYER_MODEL",
                "hitter_attribution": "AVAILABLE_UNVALIDATED (doubles_attribution)",
                "status": "NOT_OPERATIONAL" if not self.cfg.get("enabled")
                else ("CLASSIFIER_OPERATIONAL" if loaded else "ATTRIBUTION_ONLY")}

    # ---- shared evidence for one video
    def build_context(self, frames: Sequence[dict], video: Dict[str, Any]):
        """The contact page's own per-video evidence (court plan per camera shot, contiguous
        runs, timeline, observed trajectory), from this call's records only."""
        from src.contact_events import production_layers as PL
        geometry = {"width": video["width"], "height": video["height"],
                    "source": "VIDEO_CONTEXT"}
        return PL.Context(list(frames), {"fps": float(video["fps"])}, {"contact": {"events": []}},
                          frame_geometry=geometry)

    # ---- hits
    def detect_candidate_hit(self, contacts: Iterable[Dict[str, Any]], video_id: Any,
                             fps: Optional[float] = None) -> Dict[str, Any]:
        """Anchor hits from EXISTING contact events. Accepts contact_adapter's normalised form
        (`frame_index`, `status`) or the served rows (`frame`). One event per frame and per
        source event id; with `fps`, a hit within the project's declared event tolerance
        (src/contact_events/evaluation.TOLERANCE_MS, 5/30 s) of the previous KEPT hit is the same
        hit seen twice - two real strokes cannot be that close. Everything set aside is reported
        in `skipped`, never dropped silently."""
        from src.contact_events import doubles_attribution as DA
        from src.stroke_temporal import contact_adapter as CA
        rows, skipped = [], []
        for c in contacts or []:
            if not isinstance(c, dict):
                continue
            f = c.get("frame_index", c.get("frame"))
            status = c.get("status") or ("SERVED_UNVERIFIED" if "frame" in c else None)
            if not isinstance(f, int) or isinstance(f, bool):
                skipped.append({"event_id": c.get("event_id"), "frame_index": f,
                                "reason": "NO_INTEGER_FRAME"})
                continue
            if status not in ANCHOR_STATUSES:
                skipped.append({"event_id": c.get("event_id"), "frame_index": f,
                                "reason": "NOT_A_HIT_ANCHOR:%s" % status})
                continue
            t = (c.get("time") or {}).get("t") if isinstance(c.get("time"), dict) \
                else c.get("timestamp_seconds")
            rows.append({"event_id": c.get("event_id"), "frame_index": f, "status": status,
                         "side": c.get("side") if c.get("side") in ("top", "bottom") else None,
                         "t": t})
        rows.sort(key=lambda r: r["frame_index"])
        kept, dropped = CA.dedupe(rows)
        if fps:
            from src.contact_events.evaluation import tolerance_frames
            tol, merged, last = tolerance_frames(float(fps)), [], None
            for r in kept:
                if last is not None and r["frame_index"] - last["frame_index"] <= tol:
                    dropped.append({"event_id": r["event_id"], "frame_index": r["frame_index"],
                                    "reason": "WITHIN_EVENT_TOLERANCE_OF_FRAME_%d"
                                    % last["frame_index"]})
                    continue
                merged.append(r)
                last = r
            kept = merged
        hits = [{"event_id": DA.candidate_event_id(video_id, r["frame_index"]),
                 "source_event_id": r["event_id"], "frame_index": r["frame_index"],
                 "contact_status": r["status"], "side": r["side"], "contact_time_s": r["t"]}
                for r in kept]
        return {"hits": hits, "skipped": skipped + dropped}

    # ---- hitter
    def attribute_hitter(self, hit: Dict[str, Any], ctx) -> Dict[str, Any]:
        from src.contact_events import doubles_attribution as DA
        from src.contact_events import player_evidence as PE
        f = hit["frame_index"]
        run = ctx.run_for(f)
        court = ctx.court_for(run)
        win = PE.window(ctx.by_frame, f, run, court)
        tracker = PE.tracker_state(f, run, ctx.fps, times=ctx.times)
        rec = DA.attribute({"frame": f, "side": hit.get("side"),
                            "candidate_event_id": hit["event_id"],
                            "timestamp_seconds": hit.get("contact_time_s")},
                           ctx.traj, win, tracker, court is not None, ctx.video_id, ctx.versions,
                           idx=ctx.idx, times=ctx.times)
        half = None
        if rec["attribution"] == DA.TRACK:
            row = next((r for r in rec["evidence_refs"]["players_considered"]
                        if r["track_id"] == rec["track_id"]), {})
            half = row.get("court_half")
        rec["_player_side"] = K.SIDE_OF_HALF.get(half)
        rec["_window"] = list(win["window"])
        rec["players_in_window"] = win["n_plausible"]
        rec["capacity_exceeded"] = win["capacity_exceeded"]
        rec["overlapping_pairs"] = [list(p) for p in win["overlapping_pairs"]]
        return rec

    # ---- one player's sequence
    def prepare_player_sequence(self, by_frame: Dict[int, dict], track_id: int, start: int,
                                end: int) -> Dict[str, Any]:
        return player_sequence(by_frame, track_id, start, end)

    # ---- stroke
    def classify_stroke(self, hit: Dict[str, Any], attribution: Dict[str, Any], ctx,
                        video: Dict[str, Any]) -> Dict[str, Any]:
        fmt = video.get("match_format")
        if fmt != SINGLES:
            return {"status": K.C_UNSUPPORTED, "reasons": [
                "NO_VALIDATED_FOUR_PLAYER_STROKE_CLASSIFIER" if fmt == DOUBLES
                else "MATCH_FORMAT_NOT_ESTABLISHED_FAIL_CLOSED"]}
        if attribution.get("attribution") != "TRACK":
            return {"status": K.C_NOT_ATTEMPTED, "reasons": ["HITTER_UNKNOWN"]}
        b = self.backend()
        if b is None:
            return {"status": K.C_NO_CLASSIFIER, "reasons": ["NO_CLASSIFIER_BACKEND_CONFIGURED"]}
        if getattr(b, "requires_court_geometry", False) and \
                not (attribution.get("court") or {}).get("available"):
            return {"status": K.C_INVALID_GEOMETRY,
                    "reasons": ["CLASSIFIER_NEEDS_A_VALID_COURT_FOR_THE_SHOT"]}
        try:
            out = b.classify(hit, attribution, ctx, video)
        except Exception as exc:                                      # noqa: BLE001
            return {"status": K.C_ERROR, "reasons": ["%s:%s" % (type(exc).__name__,
                                                                 str(exc)[:120])]}
        t = self.cfg.get("abstain_below_score")
        if out.get("status") == K.C_CLASSIFIED:
            c = out.get("confidence")
            if not isinstance(c, (int, float)) or not math.isfinite(c):
                return {**out, "status": K.C_ERROR, "stroke_label": None, "class_id": None,
                        "confidence": None, "reasons": list(out.get("reasons") or [])
                        + ["NO_FINITE_SCORE_FROM_BACKEND"]}
            if t is not None and c < t:
                return {**out, "status": K.C_UNKNOWN, "stroke_label": None, "class_id": None,
                        "confidence": None, "reasons": list(out.get("reasons") or [])
                        + ["SCORE_BELOW_OWNER_THRESHOLD"]}
        return out

    # ---- one event
    def predict_event(self, hit: Dict[str, Any], ctx, video: Dict[str, Any]) -> Dict[str, Any]:
        reasons: List[str] = ["CONTACT_DETECTION_NOT_VALIDATED"]
        try:
            att = self.attribute_hitter(hit, ctx)
        except Exception as exc:                                      # noqa: BLE001
            att, reasons = None, reasons + ["ATTRIBUTION_FAILED:%s" % type(exc).__name__]
        cls = self.classify_stroke(hit, att or {}, ctx, video) if att is not None else \
            {"status": K.C_NOT_ATTEMPTED, "reasons": ["HITTER_UNKNOWN"]}
        considered = ((att or {}).get("evidence_refs") or {}).get("players_considered") or []
        chosen = next((r for r in considered if att and r["track_id"] == att.get("track_id")),
                      None)
        quality = {
            "pose_valid": (chosen or {}).get("reach_ratio") is not None if chosen
            else any(r.get("reach_ratio") is not None for r in considered),
            "shuttle_valid": bool(((att or {}).get("evidence_refs") or {}).get(
                "observed_shuttle_frames")),
            "court_geometry_valid": bool(((att or {}).get("court") or {}).get("available")),
            "players_in_window": (att or {}).get("players_in_window"),
            "capacity_exceeded": (att or {}).get("capacity_exceeded"),
            "overlapping_pairs": (att or {}).get("overlapping_pairs"),
            "tracker_state": ((att or {}).get("tracker_state") or {}).get("state")}
        t = (att or {}).get("timestamp_s")
        if t is None:
            t = hit.get("contact_time_s")
        from src.contact_events import doubles_attribution as DA
        rally = ((ctx.by_frame.get(hit["frame_index"]) or {}).get("experimental_analytics")
                 or {}).get("rally") or {}
        return K.event(event_id=hit["event_id"], frame_index=hit["frame_index"],
                       timestamp_s=t, timestamp_source=getattr(getattr(ctx, "timeline", None),
                                                               "source", None),
                       contact={"event_id": hit.get("source_event_id"),
                                "status": hit.get("contact_status")},
                       attribution=att, classification=cls, input_quality=quality,
                       match_format=video.get("match_format"),
                       versions={"pipeline": VERSION, **((att or {}).get("versions") or {})},
                       reasons=reasons, match_ref=DA.video_ref(ctx.video_id),
                       rally_id=rally.get("rally_id") if isinstance(rally, dict) else None,
                       frame_range=(att or {}).get("_window"))

    # ---- a whole video
    def predict_events(self, frames: Sequence[dict], contacts: Sequence[Dict[str, Any]],
                       video: Dict[str, Any]) -> Dict[str, Any]:
        """Every anchor contact of one video, each once. Disabled: nothing is read."""
        if not self.cfg.get("enabled"):
            return {"version": VERSION, "status": "DISABLED", "events": [], "skipped": [],
                    "reasons": list(self.cfg.get("config_problems") or [])}
        bad = validate_video(video)
        if bad:
            return {"version": VERSION, "status": "INSUFFICIENT_INPUT", "events": [],
                    "skipped": [], "reasons": bad}
        ctx = self.build_context(frames, video)
        found = self.detect_candidate_hit(contacts, ctx.video_id, fps=video["fps"])
        events, seen = [], set()
        for hit in found["hits"]:
            if hit["event_id"] in seen:                                # belt and braces
                found["skipped"].append({"event_id": hit["source_event_id"],
                                         "frame_index": hit["frame_index"],
                                         "reason": "DUPLICATE_EVENT_ID"})
                continue
            seen.add(hit["event_id"])
            events.append(self.predict_event(hit, ctx, video))
        return {"version": VERSION, "status": "OK", "match_format": video["match_format"],
                "events": events, "skipped": found["skipped"],
                "court_plan": {"shots_with_court": ctx.plan["shots_with_court"],
                               "shots_without_court": ctx.plan["shots_without_court"]},
                "label": "UNVERIFIED"}
