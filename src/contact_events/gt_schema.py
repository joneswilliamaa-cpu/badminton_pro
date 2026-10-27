"""
`contact_ground_truth/1`: one versioned shape for every source of contact labels.

AN ADAPTER, NOT A REPLACEMENT
    The sources keep their own frozen contracts (`high_serve_contact/1`,
    `external_validation_ground_truth/1`, the BFMD Label Studio exports, the contact GT corpus).
    This schema is what the evaluation reads; adapters in `gt_adapters` translate into it and
    never write back.

WHAT A RECORD MUST SAY ABOUT ITSELF
    who labelled it      `labeller_type` HUMAN or MODEL. A MODEL record is never truth: the
                         validator refuses it, so a model-made event cannot become a test label.
    how it was reviewed  SINGLE_ANNOTATOR / DOUBLE_INDEPENDENT / ADJUDICATED. Every source in
                         the repository today is SINGLE_ANNOTATOR.
    how precise in time  `temporal_precision_frames`: the annotation's own resolution. A
                         timing error below it measures the annotation, not the detector.
    what it can see      `observability`. Uncertain, occluded, ambiguous and unobservable
                         contacts are states, not omissions.
    what it covers       POSITIVES_ONLY (a missing label is not a "no contact") or
                         EXHAUSTIVE_IN_INTERVAL (every contact inside `coverage_interval` is
                         labelled, so an unmatched detection there IS a false contact).
    may it be used       `rights.usage`. RESEARCH_ONLY_EVALUATION is engineering evidence and
                         never production validation.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

SCHEMA = "contact_ground_truth/1"

LABELLER_TYPES = ("HUMAN", "MODEL")
REVIEW_LEVELS = ("SINGLE_ANNOTATOR", "DOUBLE_INDEPENDENT", "ADJUDICATED")
EVENT_TYPES = ("CONTACT", "BOUNCE", "NET_HIT")
CONTACT_ROLES = ("SERVE", "RALLY", "UNKNOWN")
OBSERVABILITY = ("OBSERVED", "UNCERTAIN", "OCCLUDED", "AMBIGUOUS", "UNOBSERVABLE",
                 "NOT_RECORDED")
COVERAGE_KINDS = ("POSITIVES_ONLY", "EXHAUSTIVE_IN_INTERVAL")
SIDE_ORIGINS = ("HUMAN", "INFERRED")
USAGES = ("RESEARCH_ONLY_EVALUATION", "NOT_USABLE")

# Model-made or non-contact sources that must never be read as contact truth, with why.
REFUSED_SOURCES = {
    "phase5b_flight_onset": (
        "scripts/phase5b_serve_seed.flight_onset estimates the first frame the shuttle is seen "
        "at the server and then moving away - a shuttle-departure estimate from the "
        "pipeline's own detections, not a racket contact. Against BFMD human contacts it "
        "placed 28.5 % within +-3 frames and gave no estimate for 44.8 % "
        "(outputs/phase5g/contact_validation.json): it failed its pre-registered gate."),
    "high_serve_automatic_suggestion": (
        "the automatic suggestion stored beside each high-serve mark is the same flight-onset "
        "estimate, stored for audit only (used_as_contact: false)."),
    "shuttleset_frame_num": (
        "ShuttleSet22's frame_num is the stroke's frame, placed on this project's copies to "
        "about 1 s; it does not mark a contact instant (src/contact/labels.py)."),
    "shuttleset_flight_onset_verified": (
        "ShuttleSet contacts 'verified' by flight-onset corroboration were accepted BY the "
        "estimator: measuring anything against them is circular."),
    "finebadminton_hit_span": (
        "FineBadminton `hitting[].start_frame` / `end_frame` bound a stroke span; the start "
        "is not a contact instant (outputs/phase5g: spans, not contacts)."),
    "contact_detector_output": (
        "an event emitted by any contact detector in this repository is a prediction."),
}

_MODEL_ANNOTATOR_TOKENS = ("claude", "gpt", "qwen", "model", "detector", "pseudo", "auto")


class GroundTruthError(ValueError):
    pass


def record_id(source: str, video_key: str, frame: Optional[int], event_type: str,
              n: int = 0) -> str:
    h = hashlib.sha256(f"{source}|{video_key}|{frame}|{event_type}|{n}".encode()).hexdigest()
    return f"cgt_{h[:20]}"


def make(**kw) -> Dict[str, Any]:
    """A record with every field present (absent values are explicit None)."""
    rec = {
        "schema": SCHEMA, "record_id": None, "source": None, "source_ref": None,
        "video_key": None, "video_sha256": None, "fps": None, "frame": None,
        "timestamp_ms": None, "event_type": "CONTACT", "contact_role": "UNKNOWN",
        "source_stroke_label": None, "observability": "NOT_RECORDED",
        "labeller_type": None, "review_level": None, "annotator_ref": None,
        "temporal_precision_frames": None, "side": None, "side_origin": None,
        "coverage_kind": None, "coverage_interval": None, "rights": None, "revision": None,
        "notes": None,
    }
    unknown = set(kw) - set(rec)
    if unknown:
        raise GroundTruthError(f"unknown field(s) {sorted(unknown)}")
    rec.update(kw)
    if rec["record_id"] is None:
        rec["record_id"] = record_id(rec["source"], rec["video_key"], rec["frame"],
                                     rec["event_type"])
    return rec


def _is_model_annotator(ref: Optional[str]) -> bool:
    low = str(ref or "").lower()
    return any(t in low for t in _MODEL_ANNOTATOR_TOKENS)


def validate(records: Sequence[Dict[str, Any]],
             video_frames: Optional[Dict[str, int]] = None,
             near_duplicate_frames: int = 1) -> Dict[str, Any]:
    """
    Validate a batch. Returns {"problems": [...], "warnings": [...], "counts": {...}}.

    Problems make a record unusable; warnings are reported and kept. Nothing is dropped
    silently: the caller decides from the returned lists.
    """
    problems: List[Dict[str, Any]] = []
    warnings: List[Dict[str, Any]] = []

    def bad(rec, why, kind="problem"):
        (problems if kind == "problem" else warnings).append(
            {"record_id": rec.get("record_id"), "source": rec.get("source"),
             "video_key": rec.get("video_key"), "frame": rec.get("frame"), "why": why})

    seen: Dict[Tuple[str, str, int], str] = {}
    by_video: Dict[Tuple[str, str], List[int]] = {}
    ids = set()
    for r in records:
        if r.get("schema") != SCHEMA:
            bad(r, f"schema is {r.get('schema')!r}, not {SCHEMA}")
            continue
        if r.get("record_id") in ids:
            bad(r, "duplicate record_id")
        ids.add(r.get("record_id"))
        if r.get("labeller_type") not in LABELLER_TYPES:
            bad(r, f"labeller_type {r.get('labeller_type')!r} not in {LABELLER_TYPES}")
        if r.get("labeller_type") == "MODEL" or _is_model_annotator(r.get("annotator_ref")):
            bad(r, "model-generated: never contact truth")
        if r.get("source") in REFUSED_SOURCES:
            bad(r, f"refused source: {REFUSED_SOURCES[r['source']]}")
        if r.get("review_level") not in REVIEW_LEVELS:
            bad(r, f"review_level {r.get('review_level')!r} not in {REVIEW_LEVELS}")
        for field, vocab in (("event_type", EVENT_TYPES), ("contact_role", CONTACT_ROLES),
                             ("observability", OBSERVABILITY),
                             ("coverage_kind", COVERAGE_KINDS)):
            if r.get(field) not in vocab:
                bad(r, f"{field} {r.get(field)!r} not in {vocab}")
        if r.get("side_origin") is not None and r["side_origin"] not in SIDE_ORIGINS:
            bad(r, f"side_origin {r['side_origin']!r} not in {SIDE_ORIGINS}")
        if r.get("side") is not None and r.get("side_origin") is None:
            bad(r, "side given without side_origin (HUMAN or INFERRED)")
        usage = (r.get("rights") or {}).get("usage")
        if usage not in USAGES:
            bad(r, f"rights.usage {usage!r} not in {USAGES}")
        if not r.get("video_key"):
            bad(r, "missing video reference")
        f = r.get("frame")
        if r.get("observability") in ("OBSERVED", "UNCERTAIN", "OCCLUDED", "AMBIGUOUS"):
            if not isinstance(f, int) or isinstance(f, bool) or f < 0:
                bad(r, f"invalid frame {f!r}")
                continue
        elif f is not None and (not isinstance(f, int) or f < 0):
            bad(r, f"invalid frame {f!r}")
            continue
        fps = r.get("fps")
        if f is not None:
            if not isinstance(fps, (int, float)) or fps <= 0:
                bad(r, f"invalid fps {fps!r}: a frame cannot be converted to time")
            ts = r.get("timestamp_ms")
            if isinstance(ts, (int, float)) and isinstance(fps, (int, float)) and fps > 0:
                if abs(ts - f * 1000.0 / fps) > 1000.0 / fps + 1e-6:
                    bad(r, f"timestamp_ms {ts} disagrees with frame {f} at {fps} fps")
            if video_frames and r["video_key"] in video_frames \
                    and f >= video_frames[r["video_key"]]:
                bad(r, f"frame {f} beyond the video's {video_frames[r['video_key']]} frames")
        tp = r.get("temporal_precision_frames")
        if tp is not None and (not isinstance(tp, int) or tp < 0):
            bad(r, f"invalid temporal_precision_frames {tp!r}")
        ci = r.get("coverage_interval")
        if r.get("coverage_kind") == "EXHAUSTIVE_IN_INTERVAL":
            if not (isinstance(ci, (list, tuple)) and len(ci) == 2 and ci[0] <= ci[1]):
                bad(r, "EXHAUSTIVE_IN_INTERVAL needs a valid coverage_interval")
            elif f is not None and not (ci[0] <= f <= ci[1]):
                bad(r, f"frame {f} outside its coverage_interval {ci}")
        if f is not None:
            key = (r.get("source"), r.get("video_key"), r.get("event_type"))
            if (key + (f,)) in seen:
                bad(r, f"duplicate of {seen[key + (f,)]} (same video, frame and type)")
            seen[key + (f,)] = r.get("record_id")
            by_video.setdefault(key, []).append(f)
    for key, frames in by_video.items():
        frames = sorted(frames)
        for a, b in zip(frames, frames[1:]):
            if 0 < b - a <= near_duplicate_frames:
                warnings.append({"source": key[0], "video_key": key[1], "frame": b,
                                 "why": f"two {key[2]} labels {b - a} frame(s) apart"})
    return {"problems": problems, "warnings": warnings,
            "counts": {"records": len(records), "problems": len(problems),
                       "warnings": len(warnings)}}


def fingerprint(records: Iterable[Dict[str, Any]]) -> str:
    rows = sorted(json.dumps(r, sort_keys=True, default=str) for r in records)
    return hashlib.sha256("\n".join(rows).encode()).hexdigest()
