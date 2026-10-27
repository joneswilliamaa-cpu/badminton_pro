"""
Drive the rally state machine over a video and emit Phase 13 rally records.

THE PHASE 13 RECORD
    {
      "rally_id": "", "video_id": "", "start_frame": 0, "end_frame": 0,
      "start_timestamp_ms": 0, "end_timestamp_ms": 0, "duration_ms": 0,
      "stroke_count": 0, "contacts": [], "players": [],
      "winner": null, "ending_shot": null, "boundary_source": ""
    }

`boundary_source` IS ALWAYS ONE OF THREE VALUES
    ground_truth  a human/source annotation stated this boundary
    predicted     this state machine produced it
    derived       computed from something else (e.g. first/last stroke frame)

    A record emitted by this segmenter is `predicted`. It never claims `ground_truth`, and
    Phase 14 forbids scoring a derived boundary as if it were an annotated one.

`winner` IS NULL UNLESS A SOURCE STATED IT (Phase 15)
    The record carries `winner`, `winner_ground_truth`, `winner_predicted` and
    `winner_derived` as separate fields. `winner_predicted` is always None: nothing in this
    package predicts a winner. `winner` mirrors `winner_ground_truth` only, so a consumer
    reading the short field cannot pick up an inference. There is no code path that infers a
    winner from the last player to touch the shuttle, from court position, or from the
    stroke classifier.

TWO INPUT ROUTES, ONE MACHINE
    from_annotations  contacts and shuttle from the annotation corpus. Used for calibration
                      and for measuring the segmenter against real boundaries with the
                      contact stream held fixed.
    from_perception   contacts and shuttle from live pipeline records. Used for the
                      end-to-end test.
    Both build the same `FrameEvidence` stream, so a difference in results is a difference
    in the evidence and not in the segmenter.
"""
from __future__ import annotations

import collections
import io
import json
import os
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from src.rally import (BOUNDARY_DERIVED, BOUNDARY_GROUND_TRUTH, BOUNDARY_PREDICTED)
from src.rally import rally_corpus_loader as RC
from src.rally import state_machine as SM

SEGMENTER_VERSION = "rally_segmenter/1"


class RallySegmentationError(ValueError):
    """The segmenter could not run as specified."""


def _empty_record(video_id: str) -> Dict[str, Any]:
    return {
        "rally_id": None, "video_id": video_id,
        "start_frame": None, "end_frame": None,
        "start_timestamp_ms": None, "end_timestamp_ms": None, "duration_ms": None,
        "stroke_count": 0, "contacts": [], "players": [],
        "winner": None, "ending_shot": None, "boundary_source": BOUNDARY_PREDICTED,
    }


def to_phase13(rec: Dict[str, Any], outcome: Optional[dict] = None,
               boundary_source: str = BOUNDARY_PREDICTED) -> Dict[str, Any]:
    """
    Shape one completed machine record into the Phase 13 contract.

    `outcome` is an explicit source outcome when one could be joined. Its winner lands in
    `winner_ground_truth` (or `winner_derived` when the corpus computed it), and `winner`
    mirrors the ground-truth field ONLY.
    """
    o = outcome or {}
    gt = o.get("winner_ground_truth")
    out = {
        "rally_id": rec["rally_id"],
        "video_id": rec["video_id"],
        "start_frame": rec["start_frame"],
        "end_frame": rec["end_frame"],
        "start_timestamp_ms": rec["start_timestamp_ms"],
        "end_timestamp_ms": rec["end_timestamp_ms"],
        "duration_ms": rec["duration_ms"],
        "stroke_count": rec["stroke_count"],
        "contacts": rec["contacts"],
        "players": rec["players"],
        # Phase 15: the short field carries ONLY an explicitly stated winner.
        "winner": gt,
        "ending_shot": o.get("ending_shot"),
        "boundary_source": boundary_source,
        # ---- kept separate, never merged
        "winner_ground_truth": gt,
        "winner_predicted": None,
        "winner_derived": o.get("winner_derived"),
        "winner_source": o.get("winner_source"),
        "winner_note": ("winner_predicted is always null: nothing in this package infers a "
                        "winner. No rule reads the last player to touch the shuttle."),
        # ---- provenance and diagnostics
        "segmenter_version": SEGMENTER_VERSION,
        "policy_version": rec.get("policy_version", SM.POLICY_VERSION),
        "sequence": rec.get("sequence"),
        "end_reason": rec.get("end_reason"),
        "reason_codes": rec.get("reason_codes", []),
        "frames_seen": rec.get("frames_seen"),
        "shuttle_frames": rec.get("shuttle_frames"),
        "end_candidate_entries": rec.get("end_candidate_entries"),
        "recoveries": rec.get("recoveries"),
        "below_minimum_duration": rec.get("below_minimum_duration"),
        "validation_status": "NOT_VALIDATED",
        "boundary_accuracy": "SEE_reports/rally_segmentation_report.md",
    }
    return out


# ==================================================================== evidence assembly
def evidence_from_annotations(video_id: str, dataset: str = "BFMD",
                              fps: float = 30.0,
                              stroke_labels: Optional[Dict[int, dict]] = None,
                              frame_range: Optional[Tuple[int, int]] = None
                              ) -> Tuple[List[SM.FrameEvidence], Dict[str, Any]]:
    """
    Build a frame-by-frame evidence stream from the annotation corpus.

    Only frames that carry SOMETHING are emitted - a contact, a shuttle detection, or a
    frame inside a shuttle run. Emitting every frame of a 145,000-frame match would cost
    minutes and add nothing: a frame with no evidence at all cannot change a transition
    except by advancing the clock, and the clock is driven by timestamps rather than by
    frame count.

    To keep the quiet-period clocks honest, a coarse HEARTBEAT frame is emitted on a fixed
    stride through gaps, so a long silence is actually observed rather than skipped over.
    """
    from src.stroke import temporal_dataset as TD

    contacts = RC.load_contacts(dataset, video_id)
    if frame_range:
        lo, hi = frame_range
        contacts = [c for c in contacts if lo <= c["contact_frame"] <= hi]
    if not contacts:
        raise RallySegmentationError(
            f"no labelled contacts for {video_id!r} in {dataset}")

    lo = min(c["contact_frame"] for c in contacts)
    hi = max(c["contact_frame"] for c in contacts)
    pad = int(round(fps * 5))
    lo, hi = max(0, lo - pad), hi + pad
    if frame_range:
        lo = max(lo, frame_range[0])
        hi = min(hi, frame_range[1])

    shuttle_frames = set()
    for r in RC._jsonl(TD.SHUTTLE, video_id):
        f = r.get("frame_id")
        if isinstance(f, int) and lo <= f <= hi and r.get("visible") is not False:
            shuttle_frames.add(f)

    contact_at = {c["contact_frame"]: c for c in contacts}
    heartbeat = max(1, int(round(fps / 6.0)))       # ~6 observations per second
    keep = set(contact_at) | shuttle_frames
    keep |= set(range(lo, hi + 1, heartbeat))
    frames = sorted(f for f in keep if lo <= f <= hi)

    labels = stroke_labels or {}
    stream: List[SM.FrameEvidence] = []
    for f in frames:
        c = contact_at.get(f)
        lab = labels.get(f) or {}
        stream.append(SM.FrameEvidence(
            frame_index=f,
            timestamp_seconds=f / fps,
            contact=c is not None,
            shuttle_present=f in shuttle_frames,
            players_present=2,
            camera_cut=False,
            court_valid=True,
            player_id=(c or {}).get("player_id"),
            stroke_label=lab.get("stroke_label", (c or {}).get("source_stroke_label")),
            stroke_confidence=lab.get("confidence"),
            side=(c or {}).get("side")))
    meta = {
        "evidence_source": "annotation_corpus",
        "video_id": video_id, "dataset": dataset, "fps": fps,
        "frames_emitted": len(stream),
        "frame_range": [lo, hi],
        "contacts": len(contacts),
        "shuttle_frames": len(shuttle_frames),
        "heartbeat_stride_frames": heartbeat,
        "camera_cut_available": False,
        "camera_cut_note": ("the annotation corpus carries no shot-boundary track, so "
                            "camera_cut is False on every frame here. It is available "
                            "from the live pipeline."),
    }
    return stream, meta


def evidence_from_perception(records: Sequence[dict], contacts: Sequence[dict],
                             fps: float = 30.0,
                             stroke_labels: Optional[Dict[int, dict]] = None
                             ) -> Tuple[List[SM.FrameEvidence], Dict[str, Any]]:
    """
    Build the evidence stream from live perception records.

    Reads only what the working layers publish: `frame_index`, `shuttle.bbox`, `players`,
    `court.valid`, `shot.is_boundary` / `is_dissolve`. Writes nothing back.
    """
    contact_at: Dict[int, dict] = {}
    for c in contacts:
        f = c.get("contact_frame", c.get("frame_index"))
        if isinstance(f, int):
            contact_at[f] = c
    labels = stroke_labels or {}
    stream: List[SM.FrameEvidence] = []
    cuts = 0
    for rec in records:
        fi = rec.get("frame_index")
        if not isinstance(fi, int):
            continue
        ts = rec.get("timestamp_seconds")
        if not isinstance(ts, (int, float)):
            ts = fi / fps
        shuttle = rec.get("shuttle")
        has_shuttle = isinstance(shuttle, dict) and shuttle.get("bbox") is not None
        players = [p for p in (rec.get("players") or []) if isinstance(p, dict)]
        shot = rec.get("shot") or {}
        cut = bool(shot.get("is_boundary")) or bool(shot.get("is_dissolve"))
        cuts += 1 if cut else 0
        c = contact_at.get(fi)
        lab = labels.get(fi) or {}
        stream.append(SM.FrameEvidence(
            frame_index=fi, timestamp_seconds=float(ts),
            contact=c is not None,
            shuttle_present=has_shuttle,
            players_present=len(players),
            camera_cut=cut,
            court_valid=bool((rec.get("court") or {}).get("valid")),
            player_id=(c or {}).get("player_id"),
            stroke_label=lab.get("stroke_label"),
            stroke_confidence=lab.get("confidence"),
            side=(c or {}).get("side")))
    return stream, {
        "evidence_source": "live_perception",
        "frames_emitted": len(stream),
        "contacts": len(contact_at),
        "camera_cuts": cuts,
        "camera_cut_available": True,
        "fps": fps,
    }


# ==================================================================== the segmenter
def segment(stream: Sequence[SM.FrameEvidence], video_id: str,
            policy: Optional[dict] = None, fps: float = 30.0,
            outcomes: Optional[Dict[Tuple[str, str], dict]] = None,
            intervals: Optional[Sequence[RC.RallyInterval]] = None
            ) -> Dict[str, Any]:
    """
    Run the machine over one video's evidence and return Phase 13 records plus stats.

    When annotated `intervals` are supplied, each predicted rally is additionally joined to
    the interval containing its midpoint so an explicit outcome can be attached. That join
    is used ONLY to populate `winner_ground_truth` and `ending_shot`; it never moves a
    predicted boundary, because a boundary corrected by ground truth is not a prediction.
    """
    machine = SM.RallyStateMachine(policy, video_id=video_id, fps=fps)
    per_frame: List[dict] = []
    for ev in stream:
        per_frame.append(machine.observe(ev))
    machine.flush()

    by_mid: List[Tuple[int, int, RC.RallyInterval]] = []
    for iv in (intervals or []):
        if iv.video_id == video_id and iv.frames:
            by_mid.append((iv.frames[0], iv.frames[1], iv))

    records: List[Dict[str, Any]] = []
    for rec in machine.completed:
        outcome = None
        if by_mid and outcomes:
            mid = (rec["start_frame"] + rec["end_frame"]) // 2
            hit = next((iv for a, b, iv in by_mid if a <= mid <= b), None)
            if hit is not None:
                outcome = outcomes.get((video_id, hit.rally_id))
        records.append(to_phase13(rec, outcome, BOUNDARY_PREDICTED))

    return {
        "segmenter_version": SEGMENTER_VERSION,
        "video_id": video_id,
        "rallies": records,
        "rally_count": len(records),
        "per_frame": per_frame,
        "stats": machine.stats(),
        "boundary_source": BOUNDARY_PREDICTED,
        "winner_policy": ("explicit source winners only; winner_predicted is always null "
                          "and no rule infers a winner"),
    }


def segment_from_annotations(video_id: str, dataset: str = "BFMD",
                             policy: Optional[dict] = None, fps: float = 30.0,
                             stroke_labels: Optional[Dict[int, dict]] = None
                             ) -> Dict[str, Any]:
    """Convenience path: annotation-corpus evidence straight through the machine."""
    stream, meta = evidence_from_annotations(video_id, dataset, fps, stroke_labels)
    intervals = RC.load_rally_intervals(dataset, video_id)
    outcomes = RC.load_rally_outcomes(dataset, video_id)
    out = segment(stream, video_id, policy, fps, outcomes, intervals)
    out["evidence"] = meta
    out["annotated_rallies"] = len(intervals)
    out["annotated_boundary_source"] = (intervals[0].boundary_source if intervals
                                        else None)
    return out


def ground_truth_records(video_id: str, dataset: str = "BFMD",
                         fps: float = 30.0) -> List[Dict[str, Any]]:
    """
    The ANNOTATED rallies, in the same Phase 13 shape, for side-by-side comparison.

    `boundary_source` is the row's own provenance - `ground_truth` for BFMD and S2,
    `derived` for ShuttleSet22 - so a consumer holding both lists can never mistake one for
    the other.
    """
    intervals = RC.load_rally_intervals(dataset, video_id)
    outcomes = RC.load_rally_outcomes(dataset, video_id)
    contacts = RC.load_contacts(dataset, video_id)
    binding = RC.bind_contacts_to_rallies(contacts, intervals)
    out = []
    for iv in intervals:
        cs = binding["bound"].get(iv.rally_id, [])
        o = outcomes.get((video_id, iv.rally_id)) or {}
        gt = o.get("winner_ground_truth")
        out.append({
            "rally_id": iv.rally_id,
            "video_id": iv.video_id,
            "start_frame": iv.start_frame,
            "end_frame": iv.end_frame,
            "start_timestamp_ms": iv.start_ms,
            "end_timestamp_ms": iv.end_ms,
            "duration_ms": iv.duration_ms(fps),
            "stroke_count": len(cs),
            "contacts": [{"contact_frame": c["contact_frame"],
                          "player_id": c["player_id"],
                          "stroke_label": c["source_stroke_label"],
                          "side": c["side"]} for c in cs],
            "players": sorted({c["player_id"] for c in cs if c["player_id"]}),
            "winner": gt,
            "ending_shot": o.get("ending_shot"),
            "boundary_source": iv.boundary_source,
            "winner_ground_truth": gt,
            "winner_predicted": None,
            "winner_derived": o.get("winner_derived"),
            "winner_source": o.get("winner_source"),
            "source": iv.source,
        })
    return out
