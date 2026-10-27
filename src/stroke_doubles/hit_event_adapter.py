"""
Four-player hit-event adapter (`four_player_hit_event/1`): external hit PREDICTIONS -> the
project's doubles event contract (`doubles_stroke_event/3`), with no new detector, attribution
rule, de-duplication policy or service.

    predictions  external_sources.parse_hit_predictions (frame, nohit / hit_near / hit_far, score)
    anchors      external_sources.to_contacts: CONTACT_CANDIDATE anchors carrying the near / far
                 half as a SIDE HINT (hit_near -> `bottom`, hit_far -> `top`)
    events       DoublesStrokePipeline.predict_events - the pipeline's own near-duplicate
                 suppression, doubles_attribution hitter rule and stroke refusal, unchanged
    wrapping     every event keeps its source prediction, the players at the hit frame (all of
                 them, each with its own track id, box, provenance and pose visibility), the
                 shuttle trajectory over the attribution window, and the hint's agreement with
                 the attributed half

NEAR / FAR IS NEVER A PLAYER
    The hint enters attribution the way the served detector's side does: in a shot with a
    validated court, a candidate on the other half is ineligible (doubles_attribution
    OTHER_HALF). It never selects a track, and nothing here maps it to A / B / C / D. With
    two players per half, the half alone names nobody, so an ambiguous hit stays
    `unknown_hitter`.

PROVENANCE
    hit           PREDICTED (a model output) - never OBSERVED; only a human annotation is
    players       the tracker's `detected` / `recovered` / `predicted` per row, kept verbatim
    shuttle       shuttle_trajectory statuses (OBSERVED / INTERPOLATED / PREDICTED / MISSING /
                  REJECTED_*), kept verbatim; only OBSERVED points are evidence

FIELDS REJECTED (never carried into the event)
    any source field other than frame / label / score; a score is kept beside the event as an
    uncalibrated source softmax, never as the event's confidence

GATES
    external_sources.require_use('hit_detection', purpose) runs first, so today only synthetic
    tests can call adapt(). The pipeline's own `enabled` switch (config, off) is respected: a
    disabled pipeline returns DISABLED and nothing is read.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence

from src.stroke_doubles import contract as K
from src.stroke_doubles import external_sources as ES

VERSION = "four_player_hit_event/1"
HIT_PREDICTED = "PREDICTED"
HIT_OBSERVED = "OBSERVED"
SOURCE_FIELDS_KEPT = ("frame", "label", "score")


def _rejected_fields(rows: Sequence[Any]) -> Dict[str, int]:
    out: Dict[str, int] = {}
    for r in rows or []:
        if isinstance(r, dict):
            for k in r:
                if k not in SOURCE_FIELDS_KEPT:
                    out[str(k)] = out.get(str(k), 0) + 1
    return dict(sorted(out.items()))


def players_at(ctx, frame: int) -> Dict[str, Any]:
    """Every player row at `frame`, each separately: track id, box, provenance, pose status, the
    upper-body keypoints (an invisible joint is None, never a guess) and the shot's court
    position if validated - player_evidence.observation, unchanged. Full COCO-17 sequences over
    the window are the shared interface's job (shared_interface.build_input)."""
    from src.contact_events import player_evidence as PE
    run = ctx.run_for(frame)
    court = ctx.court_for(run)
    rows = []
    for row in ((ctx.by_frame.get(frame) or {}).get("players") or []):
        if not isinstance(row, dict):
            continue
        ob = PE.observation(row, court)
        rows.append({"track_id": ob["track_id"], "bbox": ob["bbox"],
                     "provenance": ob["provenance"],
                     "detection_confidence": ob["detection_confidence"],
                     "pose_status": ob["pose_status"],
                     "pose_keypoints": ob["keypoints"],
                     "visible_upper_body_keypoints": sum(1 for v in ob["keypoint_mask"].values()
                                                          if v),
                     "court_xy": ob["court_xy"], "court_status": ob["court_status"]})
    rows.sort(key=lambda r: (r["track_id"] is None, r["track_id"] or 0))
    ids = [r["track_id"] for r in rows if r["track_id"] is not None]
    return {"frame_index": frame, "players": rows, "count": len(rows),
            "four_players_present": len(rows) == 4,
            "over_capacity": len(rows) > 4,
            "duplicate_track_ids": sorted({i for i in ids if ids.count(i) > 1})}


def shuttle_window(ctx, first: int, last: int) -> List[Dict[str, Any]]:
    from src.contact_events import shuttle_trajectory as ST
    out = []
    for f in range(first, last + 1):
        p = ST.point(ctx.traj, f, ctx.idx)
        out.append({"frame": f, "status": p.get("status"), "x": p.get("x"), "y": p.get("y"),
                    "confidence": p.get("confidence"), "evidence": bool(p.get("evidence"))})
    return out


def side_hint_agreement(hint: Optional[str], player_side: Optional[str]) -> str:
    if hint not in K.SIDE_OF_HALF or player_side is None:
        return "NOT_COMPARABLE"
    return "AGREES" if K.SIDE_OF_HALF[hint] == player_side else "DISAGREES"


def adapt(rows: Sequence[Dict[str, Any]], frames: Sequence[dict], video: Dict[str, Any], *,
          purpose: str, pipeline=None, frame_offset: int = 0,
          source_ref: str = "kwyoke_hit_detection") -> Dict[str, Any]:
    """External hit predictions for ONE video -> doubles events. `frame_offset` is declared by
    the caller (source frame + offset = record frame_index); it is never estimated."""
    ES.require_use("hit_detection", purpose)
    from src.stroke_doubles.pipeline import DoublesStrokePipeline, validate_video
    pipe = pipeline if pipeline is not None else DoublesStrokePipeline()
    base = {"version": VERSION, "source": source_ref, "purpose": purpose,
            "frame_offset": frame_offset, "rejected_fields": _rejected_fields(rows)}
    if not isinstance(frame_offset, int) or isinstance(frame_offset, bool):
        return {**base, "status": "INSUFFICIENT_INPUT", "events": [], "skipped": [],
                "reasons": ["FRAME_OFFSET_NOT_AN_INTEGER"]}
    bad = validate_video(video)
    if bad:
        return {**base, "status": "INSUFFICIENT_INPUT", "events": [], "skipped": [],
                "reasons": bad}
    parsed = ES.parse_hit_predictions(rows)
    contacts = ES.to_contacts(parsed, video["fps"], frame_offset, source_ref)
    known = {r.get("frame_index") for r in frames if isinstance(r, dict)}
    usable, skipped = [], []
    for c in contacts:
        if c["frame_index"] in known:
            usable.append(c)
        else:
            skipped.append({"event_id": c["event_id"], "frame_index": c["frame_index"],
                            "reason": "FRAME_NOT_IN_RECORDS"})
    accounting = {"rows": len(rows or []), "hits": len(parsed["hits"]),
                  "nohit_rows": parsed["nohit_rows"], "rejected_rows": parsed["rejected"]}
    res = pipe.predict_events(frames, usable, video)
    if res["status"] != "OK":
        return {**base, "status": res["status"], "events": [], "skipped": skipped,
                "reasons": res.get("reasons") or [], "accounting": accounting}
    ctx = pipe.build_context(frames, video)
    by_src = {c["event_id"]: c for c in usable}
    events = []
    for e in res["events"]:
        c = by_src.get(e["source_contact_event_id"]) or {}
        f = e["frame_index"]
        lo, hi = (e.get("frame_range") or [f, f])[:2]
        hint = c.get("side")
        events.append({
            "schema": VERSION, "event": e,
            "hit_provenance": HIT_PREDICTED,
            "source_prediction": c.get("source_prediction"),
            "side_hint": {"value": hint, "court_half": K.SIDE_OF_HALF.get(hint),
                          "used_as": "ATTRIBUTION_HALF_CONSTRAINT_ONLY"},
            "side_hint_agreement": side_hint_agreement(hint, e.get("player_side")),
            "players_at_hit": players_at(ctx, f),
            "shuttle": {"window": [lo, hi], "points": shuttle_window(ctx, lo, hi),
                        "version": ctx.versions.get("trajectory")},
            "hitter_is_dataset_identity": False})
    return {**base, "status": "OK", "match_format": video["match_format"], "events": events,
            "skipped": skipped + list(res["skipped"]), "accounting": accounting,
            "pipeline_version": res["version"], "label": "UNVERIFIED"}
