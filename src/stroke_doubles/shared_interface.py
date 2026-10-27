"""
Shared stroke-classifier interface for singles AND doubles (`shared_stroke_classifier_io/1`):
the input one stroke model receives for one contact, the output it must return, validators,
and a JSON round-trip. NO MODEL IS IMPLEMENTED: the only classifier here, NullStrokeClassifier,
returns `NO_VERIFIED_MODEL` with no class and no score.

INPUT (build_input, from a doubles_stroke_event/3 record and the run's frame records)
    contact_window      [first, last] frames (inclusive) and the hit frame / time
    candidate_hitter    the event's tracker id (or null) and its attribution status; the
                        rule score is typed UNCALIBRATED_RULE_SCORE, never a probability
    players             up to four, each its OWN track id's sequence (pipeline.player_sequence,
                        COCO-17) with a per-frame visibility mask (OBSERVED / PREDICTED /
                        MISSING) and court coordinates where the shot's court is validated
    shuttle             shuttle_trajectory points over the window, statuses verbatim
    court               whether the shot has a validated court
    match_format        SINGLES / DOUBLES / UNKNOWN_FORMAT

OUTPUT
    stroke_class        nullable; a class name in the model's declared taxonomy
    stroke_confidence   nullable; null whenever stroke_class is null
    hitter_id           `track:<id>` (a tracker id inside one run) or `unknown`; never a
                        dataset letter (A-D), never near / far, never a person
    hitter_confidence   nullable; null whenever hitter_id is `unknown`
    event_status        one of EVENT_STATUSES; `validated` does not exist
    model_id, model_version, schema_version, reasons

ARCHITECTURE CANDIDATE (documented only; reports/SHARED_STROKE_CLASSIFIER_READINESS.md)
    temporal pose encoder per player -> optional video encoder -> player-conditioned fusion
    (the candidate hitter's token attends over the other players and the shuttle) -> separate
    hitter and stroke heads -> abstention on both. Not built, not trained.
"""
from __future__ import annotations

import json
import math
from typing import Any, Dict, List, Optional, Protocol, Sequence

INPUT_SCHEMA = "shared_stroke_classifier_input/1"
OUTPUT_SCHEMA = "shared_stroke_classifier_output/1"
VERSION = "shared_stroke_classifier_io/1"
MAX_PLAYERS = 4
FORMATS = ("SINGLES", "DOUBLES", "UNKNOWN_FORMAT")
VISIBILITY = ("OBSERVED", "PREDICTED", "MISSING")
NO_VERIFIED_MODEL = "NO_VERIFIED_MODEL"
INSUFFICIENT_INPUT = "INSUFFICIENT_INPUT"
UNSUPPORTED_FORMAT = "UNSUPPORTED_FORMAT"
ABSTAINED = "ABSTAINED"
PREDICTED_UNVALIDATED = "PREDICTED_UNVALIDATED"
ERROR = "ERROR"
EVENT_STATUSES = (NO_VERIFIED_MODEL, INSUFFICIENT_INPUT, UNSUPPORTED_FORMAT, ABSTAINED,
                  PREDICTED_UNVALIDATED, ERROR)
UNKNOWN_HITTER = "unknown"


class StrokeClassifier(Protocol):
    model_id: str
    model_version: str

    def classify(self, inp: Dict[str, Any]) -> Dict[str, Any]: ...


def _int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _prob(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) \
        and 0.0 <= v <= 1.0


def hitter_id(track_id: Any) -> str:
    return "track:%d" % track_id if _int(track_id) else UNKNOWN_HITTER


# ------------------------------------------------------------------ input
def build_input(event: Dict[str, Any], frames: Sequence[dict], video: Dict[str, Any],
                half_window_frames: int, pipeline=None) -> Dict[str, Any]:
    """One contact's classifier input. The window is the hit frame +- `half_window_frames`
    (declared by the caller, no default), clipped to the camera shot's run exactly as
    player_evidence.window clips it."""
    from src.contact_events import player_evidence as PE
    from src.stroke_doubles import hit_event_adapter as HA
    from src.stroke_doubles.pipeline import DoublesStrokePipeline, player_sequence
    if not _int(half_window_frames) or half_window_frames < 0:
        raise ValueError("half_window_frames must be a non-negative integer")
    pipe = pipeline if pipeline is not None else DoublesStrokePipeline()
    ctx = pipe.build_context(frames, video)
    f = event["frame_index"]
    run = ctx.run_for(f)
    court = ctx.court_for(run)
    win = PE.window(ctx.by_frame, f, run, court, half=half_window_frames)
    lo, hi = win["window"]
    players = []
    for p in win["players"]:
        seq = player_sequence(ctx.by_frame, p["track_id"], lo, hi + 1)
        by_f = {o["frame"]: o for o in p["series"]}
        mask, court_xy = [], []
        for g in range(lo, hi + 1):
            o = by_f.get(g)
            mask.append("MISSING" if o is None else
                        ("PREDICTED" if o["provenance"] == "predicted" else "OBSERVED"))
            court_xy.append(o["court_xy"] if o is not None else None)
        players.append({"track_id": p["track_id"], "sequence_status": seq["status"],
                        "keypoints": [o["keypoints"] for o in seq["observations"]],
                        "keypoint_frames": [o["frame"] for o in seq["observations"]],
                        "visibility": mask, "court_xy": court_xy,
                        "flags": sorted(set(p["flags"]) | set(seq.get("flags") or []))})
    known = event.get("hitter_attribution_status") == "candidate" and _int(event.get("track_id"))
    return {
        "schema": INPUT_SCHEMA, "event_id": event.get("event_id"),
        "match_format": video.get("match_format"), "fps": video.get("fps"),
        "contact_window": {"first": lo, "last": hi, "hit_frame": f,
                           "hit_timestamp_ms": event.get("timestamp_ms"),
                           "clipped": win["clipped"]},
        "candidate_hitter": {"track_id": event.get("track_id") if known else None,
                             "status": event.get("hitter_attribution_status"),
                             "score": event.get("attribution_score") if known else None,
                             "score_type": "UNCALIBRATED_RULE_SCORE" if known else None},
        "players": players, "players_over_capacity": win["capacity_exceeded"],
        "shuttle": HA.shuttle_window(ctx, lo, hi),
        "court": {"available": court is not None, "status": win["court_status"]},
        "versions": {"io": VERSION, "player_evidence": PE.EVIDENCE_VERSION,
                     "trajectory": ctx.versions.get("trajectory")}}


def validate_input(inp: Dict[str, Any]) -> List[str]:
    out = []
    if not isinstance(inp, dict) or inp.get("schema") != INPUT_SCHEMA:
        return ["NOT_A_%s" % INPUT_SCHEMA]
    if inp.get("match_format") not in FORMATS:
        out.append("MATCH_FORMAT_INVALID")
    w = inp.get("contact_window") or {}
    if not (_int(w.get("first")) and _int(w.get("last")) and _int(w.get("hit_frame"))
            and w["first"] <= w["hit_frame"] <= w["last"]):
        out.append("CONTACT_WINDOW_INVALID")
        return out
    n = w["last"] - w["first"] + 1
    ps = inp.get("players") or []
    if len(ps) > MAX_PLAYERS:
        out.append("MORE_THAN_FOUR_PLAYERS")
    ids = [p.get("track_id") for p in ps]
    if len(set(ids)) != len(ids) or not all(_int(i) for i in ids):
        out.append("PLAYER_TRACK_IDS_NOT_UNIQUE_INTEGERS")
    for p in ps:
        if len(p.get("visibility") or []) != n or \
                any(v not in VISIBILITY for v in p.get("visibility") or []):
            out.append("VISIBILITY_MASK_INVALID:%s" % p.get("track_id"))
        if len(p.get("keypoints") or []) != len(p.get("keypoint_frames") or []):
            out.append("KEYPOINT_FRAMES_MISMATCH:%s" % p.get("track_id"))
    if inp.get("match_format") == "SINGLES" and len(ps) > 2:
        out.append("SINGLES_WITH_MORE_THAN_TWO_PLAYERS")
    h = inp.get("candidate_hitter") or {}
    if h.get("track_id") is not None and h["track_id"] not in ids:
        out.append("CANDIDATE_HITTER_NOT_AMONG_PLAYERS")
    if len(inp.get("shuttle") or []) != n:
        out.append("SHUTTLE_POINTS_DO_NOT_COVER_WINDOW")
    return out


# ------------------------------------------------------------------ output
def make_output(*, event_id: Any, event_status: str, model_id: Optional[str],
                model_version: Optional[str], stroke_class: Optional[str] = None,
                stroke_confidence: Optional[float] = None, hitter_track_id: Any = None,
                hitter_confidence: Optional[float] = None, taxonomy: Optional[str] = None,
                reasons: Sequence[str] = ()) -> Dict[str, Any]:
    out = {"schema": OUTPUT_SCHEMA, "schema_version": VERSION, "event_id": event_id,
           "stroke_class": stroke_class, "stroke_confidence": stroke_confidence,
           "stroke_confidence_type": "uncalibrated" if stroke_confidence is not None else None,
           "taxonomy": taxonomy, "hitter_id": hitter_id(hitter_track_id),
           "hitter_confidence": hitter_confidence if _int(hitter_track_id) else None,
           "event_status": event_status, "model_id": model_id, "model_version": model_version,
           "validated": False, "reasons": list(reasons)}
    bad = validate_output(out)
    if bad:
        raise ValueError("invalid classifier output: %s" % ", ".join(bad))
    return out


def validate_output(out: Dict[str, Any]) -> List[str]:
    if not isinstance(out, dict) or out.get("schema") != OUTPUT_SCHEMA:
        return ["NOT_A_%s" % OUTPUT_SCHEMA]
    bad = []
    st = out.get("event_status")
    if st not in EVENT_STATUSES:
        bad.append("EVENT_STATUS_INVALID:%s" % st)
    if out.get("validated") is not False:
        bad.append("VALIDATED_MUST_BE_FALSE")
    sc, conf = out.get("stroke_class"), out.get("stroke_confidence")
    if sc is None and conf is not None:
        bad.append("CONFIDENCE_WITHOUT_CLASS")
    if conf is not None and not _prob(conf):
        bad.append("STROKE_CONFIDENCE_NOT_A_PROBABILITY")
    if st == PREDICTED_UNVALIDATED:
        if not isinstance(sc, str) or not sc or conf is None:
            bad.append("PREDICTION_WITHOUT_CLASS_AND_SCORE")
        if not out.get("model_id") or not out.get("taxonomy"):
            bad.append("PREDICTION_WITHOUT_MODEL_OR_TAXONOMY")
    elif sc is not None:
        bad.append("CLASS_ON_A_NON_PREDICTION_STATUS")
    hid = out.get("hitter_id")
    if hid != UNKNOWN_HITTER and not (isinstance(hid, str) and hid.startswith("track:")
                                      and hid[6:].isdigit()):
        bad.append("HITTER_ID_NOT_A_TRACK_OR_UNKNOWN")
    hc = out.get("hitter_confidence")
    if hid == UNKNOWN_HITTER and hc is not None:
        bad.append("HITTER_CONFIDENCE_WITHOUT_HITTER")
    if hc is not None and not _prob(hc):
        bad.append("HITTER_CONFIDENCE_NOT_A_PROBABILITY")
    return bad


def to_json(obj: Dict[str, Any]) -> str:
    return json.dumps(obj, sort_keys=True, allow_nan=False)


def from_json(text: str) -> Dict[str, Any]:
    obj = json.loads(text)
    probs = (validate_output(obj) if obj.get("schema") == OUTPUT_SCHEMA
             else validate_input(obj) if obj.get("schema") == INPUT_SCHEMA
             else ["UNKNOWN_SCHEMA:%s" % obj.get("schema")])
    if probs:
        raise ValueError("invalid document: %s" % ", ".join(probs))
    return obj


# ------------------------------------------------------------------ the only classifier
class NullStrokeClassifier:
    """No verified singles or doubles stroke model exists, so this never produces a class or a
    score. The hitter is the input's candidate (the existing attribution rule), passed through
    with no confidence: the rule score is not a probability."""
    model_id = "none"
    model_version = "none"

    def classify(self, inp: Dict[str, Any]) -> Dict[str, Any]:
        problems = validate_input(inp)
        eid = inp.get("event_id") if isinstance(inp, dict) else None
        if problems:
            return make_output(event_id=eid, event_status=INSUFFICIENT_INPUT, model_id=None,
                               model_version=None, reasons=problems)
        h = (inp.get("candidate_hitter") or {}).get("track_id")
        if inp["match_format"] == "UNKNOWN_FORMAT":
            return make_output(event_id=eid, event_status=UNSUPPORTED_FORMAT, model_id=None,
                               model_version=None, hitter_track_id=h,
                               reasons=["MATCH_FORMAT_NOT_ESTABLISHED_FAIL_CLOSED"])
        return make_output(event_id=eid, event_status=NO_VERIFIED_MODEL, model_id=None,
                           model_version=None, hitter_track_id=h,
                           reasons=["NO_VERIFIED_%s_STROKE_MODEL" % inp["match_format"]])
