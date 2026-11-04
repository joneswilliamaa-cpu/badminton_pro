"""
Run the full stack on ONE video and stream per-stage progress.

    python scripts/analyse_video.py --video path.mp4 --seconds 10 --sport badminton

Emits two line protocols on stdout so a UI can follow along:

    @@PROGRESS@@ {"frames": 120, "total": 600, "stages": {...}}
    @@RESULT@@   {"frames": 600, "stages": {...}, "players": [...]}

ONE PASS, NOT FOURTEEN
    Every stage runs on each frame in turn; the pipeline traverses the video once. The
    per-stage counters below are therefore an account of what each stage produced, and the
    progress bar tracks FRAMES rather than stages, because a stage-shaped progress bar
    would imply fourteen traversals and mislead about both cost and failure modes.

PRE-REGISTRATION
    The video is registered as a session BEFORE the pipeline touches it, with its file
    digest. Running the detectors is an inspection, and a session registered afterwards can
    never be told apart from one chosen because its results looked good.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from typing import Any, Dict, List, Optional

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

OUT_DIR = os.path.join(HERE, "outputs", "analysis")

# Which record fields each stage of the user-facing flow reads from.
PERCEPTION_STAGES = ("court_detection", "player_tracking", "pose", "racket_detection",
                     "shuttle_detection")
DOWNSTREAM_STAGES = ("contact_events", "attribution", "shot_analysis", "rally_analysis")


def emit(tag: str, doc: Any) -> None:
    sys.stdout.write(f"@@{tag}@@" + json.dumps(doc, default=str) + "\n")
    sys.stdout.flush()


class StageCounters:
    """
    Per-stage tallies, kept BY STATUS.

    There is deliberately no combined total for any downstream stage: one candidate plus
    seven ambiguous plus four rejected is not twelve contacts, and a single number cannot
    be un-collapsed by whoever reads it.
    """

    def __init__(self) -> None:
        self.frames = 0
        self.court_valid = 0
        self.court_homography = 0
        self.player_frames = 0
        self.tracks: set = set()
        self.pose_people = 0
        self.pose_frames = 0
        self.racket_boxes = 0
        self.racket_frames = 0
        self.shuttle_frames = 0
        self.by_status: Dict[str, Dict[str, int]] = {}
        self.rally_ids: set = set()
        self.event_ids: set = set()

    def observe(self, rec: dict) -> None:
        self.frames += 1
        court = rec.get("court") or {}
        system = rec.get("system") or {}
        if system.get("court_valid"):
            self.court_valid += 1
        if court.get("homography_image_to_court"):
            self.court_homography += 1

        players = rec.get("players") or []
        if players:
            self.player_frames += 1
        posed = 0
        for p in players:
            if p.get("local_track_id") is not None:
                self.tracks.add(p["local_track_id"])
            if p.get("pose"):
                posed += 1
        if posed:
            self.pose_frames += 1
            self.pose_people += posed

        rackets = rec.get("rackets") or []
        if rackets:
            self.racket_frames += 1
            self.racket_boxes += len(rackets)
        if rec.get("shuttle"):
            self.shuttle_frames += 1

        exp = rec.get("experimental_analytics") or {}
        for node, body in exp.items():
            if not isinstance(body, dict):
                continue
            st = str(body.get("status") or body.get("feature_status") or "ABSENT")
            self.by_status.setdefault(node, {})
            self.by_status[node][st] = self.by_status[node].get(st, 0) + 1
            if node == "rally" and body.get("rally_id"):
                self.rally_ids.add(body["rally_id"])
            if node == "contact_event" and body.get("event_id"):
                self.event_ids.add(body["event_id"])

    def _statuses(self, node: str) -> Dict[str, int]:
        return {k: v for k, v in (self.by_status.get(node) or {}).items()
                if k not in ("ABSENT", "NONE", "NO_RALLY")}

    def snapshot(self) -> Dict[str, Any]:
        return {
            "court_detection": {
                "status": "MEASURED",
                "counts": {"frames_with_valid_court": self.court_valid,
                           "frames_with_homography": self.court_homography},
                "reached": self.court_valid > 0 or self.frames > 0},
            "player_tracking": {
                "status": "MEASURED",
                "counts": {"frames_with_players": self.player_frames,
                           "distinct_local_track_ids": len(self.tracks)},
                "reached": self.player_frames > 0},
            "pose": {
                "status": "MEASURED",
                "counts": {"frames_with_pose": self.pose_frames,
                           "people_posed": self.pose_people},
                "reached": self.pose_frames > 0},
            "racket_detection": {
                "status": "MEASURED",
                "counts": {"frames_with_rackets": self.racket_frames,
                           "racket_boxes": self.racket_boxes},
                "reached": self.racket_frames > 0},
            "shuttle_detection": {
                "status": "MEASURED",
                "counts": {"frames_with_shuttle": self.shuttle_frames},
                "reached": self.shuttle_frames > 0,
                "note": "shuttle recall in this pipeline plateaus near 0.68, and is worse "
                        "on broadcast framing. A low count here is expected, not a fault "
                        "of this clip."},
            "contact_events": {
                "status": "NOT_VALIDATED",
                "counts": {**{f"candidate_{k}": v
                              for k, v in self._statuses("contact_candidate").items()},
                           **{f"event_{k}": v
                              for k, v in self._statuses("contact_event").items()},
                           "distinct_event_ids": len(self.event_ids)},
                "reached": bool(self._statuses("contact_candidate")
                                or self._statuses("contact_event"))},
            "attribution": {
                "status": "NOT_VALIDATED",
                "counts": {**{f"player_racket_{k}": v for k, v in
                              self._statuses("player_racket_attribution").items()},
                           **{f"event_{k}": v for k, v in
                              self._statuses("contact_event_attribution").items()}},
                "reached": bool(self._statuses("player_racket_attribution")
                                or self._statuses("contact_event_attribution"))},
            "shot_analysis": {
                "status": "NOT_VALIDATED",
                "counts": {**{f"features_{k}": v
                              for k, v in self._statuses("shot_features").items()},
                           **{f"class_{k}": v
                              for k, v in self._statuses("shot_classification").items()}},
                "reached": bool(self._statuses("shot_features")
                                or self._statuses("shot_classification"))},
            "rally_analysis": {
                "status": "NOT_VALIDATED",
                "counts": {**{k: v for k, v in self._statuses("rally").items()},
                           "distinct_rally_candidate_ids": len(self.rally_ids)},
                "reached": bool(self.rally_ids)},
        }


CHILD_NOTE = ("counts are kept by status and never summed. A count here is what the "
              "component EMITTED, never what happened.")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", required=True)
    ap.add_argument("--seconds", type=float, default=10.0)
    ap.add_argument("--start", type=float, default=0.0)
    ap.add_argument("--sport", default="badminton")
    ap.add_argument("--declared", default="1")
    # Annotation is delegated to the pipeline's own renderer. The dashboard never draws.
    ap.add_argument("--annotate", default=None,
                    help="write an annotated video to this path")
    for _layer in ("court", "players", "rackets", "shuttle"):
        ap.add_argument(f"--draw-{_layer}", default="1",
                        dest=f"draw_{_layer}")
    # identity: legacy (the shipped default), candidate (V4) or v5. Omitted = the configuration.
    ap.add_argument("--identity-mode", choices=("legacy", "candidate", "v5", "v5_1", "v6",
                                                "v6_production", "persistent"),
                    default=None)
    a = ap.parse_args()

    # Before the session registers the file's digest, before anything opens it.
    from streamlit_app.services import video_eligibility_service as VE
    answer = VE.check_path(a.video)
    if answer["state"] != VE.CLEARED:
        emit("REFUSED", {"code": "VIDEO_NOT_ELIGIBLE", "reasons": answer.get("reasons")})
        print("VIDEO_NOT_ELIGIBLE: %s" % ", ".join(answer.get("reasons") or []), file=sys.stderr)
        return 3

    import yaml
    from src import experimental_full_stack as EFS
    from src.config_validation import apply_validated_thresholds
    from src.eval import session_registry as SR
    from src.unified_pipeline import UnifiedPerceptionPipeline

    declared = a.declared == "1"

    # ---- pre-registration, BEFORE any detector sees a pixel
    reg = SR.SessionRegistry()
    session_id = "upload_" + (SR.digest({"p": os.path.basename(a.video)}, 10))
    entry = reg.register(
        session_id, source=f"operator upload: {os.path.basename(a.video)}",
        clip_paths=[a.video],
        declared_badminton_status=(SR.DECLARED_BADMINTON if declared and
                                   a.sport == "badminton" else SR.NOT_DECLARED),
        provenance_status=SR.PRE_REGISTERED_UNINSPECTED,
        selection_history=[], evaluation_role=SR.UNASSIGNED,
        metadata={"declared_sport": a.sport, "seconds": a.seconds, "start": a.start})
    reg.mark_inspected(session_id, "full stack analysis run from the dashboard")
    emit("PROGRESS", {"phase": "registered", "session_id": session_id,
                      "frames": 0, "total": None})

    with open(os.path.join(HERE, "config", "unified_pipeline.yaml"), encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    with open(os.path.join(HERE, cfg["base_config"]), encoding="utf-8") as f:
        base = yaml.safe_load(f)

    # A sport may only be named when something was actually declared. Passing both a
    # sport and declared=False is a contradiction the pipeline validator refuses, and it
    # is right to: naming a sport is not declaring one.
    cfg = EFS.build_production_config(cfg,
                                      domain_sport=(a.sport if declared else None),
                                      domain_declared=declared, enable_llm=False)
    cfg["video"] = {"start_sec": a.start, "seconds": a.seconds}
    if a.annotate:
        os.makedirs(os.path.dirname(a.annotate), exist_ok=True)
        cfg["output"]["annotated_video"] = True
        cfg["output"]["annotated_path"] = a.annotate
        # These are the renderer's own switches, passed straight through.
        cfg["output"]["draw_court"] = a.draw_court == "1"
        cfg["output"]["draw_players"] = a.draw_players == "1"
        cfg["output"]["draw_rackets"] = a.draw_rackets == "1"
        cfg["output"]["draw_shuttle"] = a.draw_shuttle == "1"
    else:
        cfg["output"]["annotated_video"] = False
    cfg["benchmark"] = {"enabled": False, "cuda_sync": False, "warmup_frames": 0}
    apply_validated_thresholds(cfg)

    total = None
    try:
        import cv2
        cap = cv2.VideoCapture(a.video)
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 0)
        cap.release()
        if fps > 0:
            total = int(round(a.seconds * fps))
    except Exception:                                                     # noqa: BLE001
        total = None

    os.makedirs(OUT_DIR, exist_ok=True)
    jsonl = os.path.join(OUT_DIR, f"{session_id}.jsonl")
    counters = StageCounters()
    t0 = time.perf_counter()

    # ---- annotated output, drawn by the PIPELINE'S renderer.
    # The pipeline hands each decoded frame to `on_frame`; writing it is the caller's job.
    # Drawing stays in src/components/renderer.py so there is exactly one definition of
    # what an annotated frame looks like.
    writer = {"vw": None, "frames": 0, "error": None}

    def write_annotated(fr, rec):
        if not a.annotate:
            return
        try:
            import cv2
            from src.components import renderer as RD
            drawn = RD.draw(fr.image, rec, cfg)
            if writer["vw"] is None:
                h, w = drawn.shape[:2]
                fps_out = float(base.get("runtime", {}).get("fps")
                                or cfg.get("video", {}).get("fps") or 30.0)
                writer["vw"] = cv2.VideoWriter(
                    a.annotate, cv2.VideoWriter_fourcc(*"mp4v"), fps_out, (w, h))
                if not writer["vw"].isOpened():
                    writer["error"] = "VideoWriter could not open the output path"
                    writer["vw"] = None
                    return
            writer["vw"].write(drawn)
            writer["frames"] += 1
        except Exception as exc:                                          # noqa: BLE001
            # Annotation is a convenience. Losing it must never lose the analysis.
            writer["error"] = f"{type(exc).__name__}: {exc}"[:200]

    pipe = UnifiedPerceptionPipeline(cfg, base)
    with open(jsonl, "w", encoding="utf-8") as fh:
        def on_record(rec):
            fh.write(json.dumps(rec, sort_keys=True, default=str) + "\n")
            counters.observe(rec)
            if counters.frames % 10 == 0 or counters.frames == 1:
                emit("PROGRESS", {"phase": "running", "frames": counters.frames,
                                  "total": total,
                                  "elapsed": round(time.perf_counter() - t0, 1),
                                  "stages": counters.snapshot()})
        meta = pipe.run(a.video, on_record=on_record,
                        on_frame=(write_annotated if a.annotate else None))
    if writer["vw"] is not None:
        writer["vw"].release()

    ppa = (meta.get("player_performance_analytics") or {}).get("records") or []
    players = [r for r in ppa if isinstance(r, dict) and "movement" in r]
    match = (meta.get("match_analytics") or {}).get("record")

    stages = counters.snapshot()
    stages["player_performance"] = {
        "status": "MEASURED",
        "counts": {"player_records": len(players)},
        "reached": bool(players),
        "note": "movement and observation are MEASURED. Any contact- or shot-derived "
                "figure on the same player stays NOT_VALIDATED."}
    stages["match_analytics"] = {
        "status": "NOT_VALIDATED",
        "counts": {"record_emitted": 1 if match else 0},
        "reached": bool(match),
        "note": "aggregation cannot upgrade the evidence it aggregates"}

    result = {
        "session_id": session_id,
        "video": a.video,
        "declared_sport": a.sport,
        "domain_declared": declared,
        "frames": counters.frames,
        "wall_seconds": round(time.perf_counter() - t0, 2),
        "fps_end_to_end": (round(counters.frames / (time.perf_counter() - t0), 3)
                           if counters.frames else None),
        "peak_vram_mb": meta.get("peak_vram_mb"),
        "stage_timing": {k: v.get("ms_per_frame")
                         for k, v in (meta.get("stage_timing") or {}).items()},
        "component_failures": (meta.get("component_failures") or {}).get(
            "failure_counts", {}),
        "stages": stages,
        "players": players,
        "match": match,
        "jsonl": jsonl,
        "annotated_video": (a.annotate
                            if a.annotate and os.path.exists(a.annotate)
                            and writer["frames"] > 0 else None),
        "annotated_frames": writer["frames"],
        "annotated_error": writer["error"],
        "annotated_overlays": ({"court": a.draw_court == "1",
                                "players": a.draw_players == "1",
                                "rackets": a.draw_rackets == "1",
                                "shuttle": a.draw_shuttle == "1"}
                               if a.annotate else None),
        "session_entry": entry,
        "counting_rule": CHILD_NOTE,
        "one_pass_note":
            "the pipeline traversed the video ONCE and ran every stage on each frame. The "
            "stage list is an account of what each produced, not fourteen passes.",
    }
    # ---- PERSISTENT PLAYER IDENTITY. Runs over the frame records just written, BEFORE the
    # result is published, so no consumer ever sees raw tracker ids as players. The per-track
    # records are kept as `track_players` for debugging. A failure here never loses the
    # analysis: the per-track result is published with the failure recorded instead.
    emit("PROGRESS", {"phase": "player_identity", "session_id": session_id,
                      "frames": counters.frames, "total": total})
    try:
        from src.components import player_identity as CPI
        result = CPI.resolve_analysis(result, CPI.with_identity_mode(cfg, a.identity_mode))
    except Exception as exc:                                              # noqa: BLE001
        result["player_identity_error"] = f"{type(exc).__name__}: {exc}"[:300]
    # ---- HYBRID IDENTITY (config/hybrid_identity.yaml). OFF by default: returns at once and
    # reads nothing. In shadow / hybrid it writes outputs/hybrid_identity/shadow/<video>.json
    # only - `result` is never modified, and a failure never fails the analysis.
    try:
        from src.identity.hybrid import shadow as HYB
        HYB.after_identity(result)
    except Exception:                                                     # noqa: BLE001
        pass

    with open(os.path.join(OUT_DIR, f"{session_id}.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, default=str)
    emit("RESULT", result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
