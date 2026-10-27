"""
The doubles stroke event (`doubles_stroke_event/1`): one record per anchor contact.

FOUR THINGS KEPT APART (never merged into one flag)
    hit_detected                the existing contact detector produced an anchor event here
    hitter_attribution_status   which TRACK hit it: `candidate` or `unknown_hitter`
    classification_status       which STROKE it was (see CLASSIFICATION_STATUSES)
    validated_stroke_event      always False: no hit, hitter or stroke output in this project is
                                validated, so no event is ever a confirmed stroke

VERSION 2 (2026-10-12, same day as v1, before any consumer existed)
    the classification status for a real class is `classified` (v1 said `candidate`, the same
    word as the hitter status - two meanings for one word); `invalid_geometry` added for a
    classifier that needs the shot's court when the shot has none; `score_calibrated` added

VERSION 3 (2026-10-12, evening; additive, still no consumer)
    match_ref        the pseudonymous video reference (doubles_attribution.video_ref)
    rally_id         the rally segmenter's OBSERVED rally id at the hit frame (rally/1 in the
                     frame record), with `rally_id_status` - never validated
    frame_range      the evidence window [first, last] the hitter decision looked at
    class_scores     a backend's per-class scores (top-k), uncalibrated; None without one
    preprocessing_version, model_version   from the backend, when one ran
    classification_reason   the first reason code when no class is given

PROJECT CONVENTIONS, NOT A PARALLEL FORMAT
    event_id        doubles_attribution.candidate_event_id: pseudonymous video ref + frame +
                    layer version (stable across runs; independent of the track id)
    track_id        the tracker's `local_track_id` AT THE CONTACT FRAME - a tracker number inside
                    one run, never a person, never the persistent identity
    player_side     FAR / NEAR half (match_format_service's vocabulary; the court half measured
                    by doubles_attribution, `top` = FAR, `bottom` = NEAR). Never LEFT / RIGHT
    confidence      only from a classifier's real output, typed `uncalibrated`; else None
    attribution_score  doubles_attribution's UNCALIBRATED_RULE_SCORE, never called a probability
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

EVENT_SCHEMA = "doubles_stroke_event/3"

# hitter attribution
HITTER_CANDIDATE = "candidate"
HITTER_UNKNOWN = "unknown_hitter"

# classification
C_DISABLED = "disabled"                    # the layer is off
C_UNSUPPORTED = "unsupported"              # no validated model for this match format
C_NO_CLASSIFIER = "no_classifier"          # no classifier backend configured
C_MODEL_UNAVAILABLE = "model_unavailable"  # a backend is configured but no verified checkpoint
C_NOT_ATTEMPTED = "not_attempted"          # the hitter is unknown, so no stroke is assigned
C_INSUFFICIENT = "insufficient_input"      # the model's documented input requirements fail
C_INVALID_GEOMETRY = "invalid_geometry"    # the classifier needs the shot's court; it has none
C_UNKNOWN = "unknown_stroke"               # valid inference, but no usable class
C_CLASSIFIED = "classified"                # valid inference on an unvalidated hit
C_ERROR = "error"
CLASSIFICATION_STATUSES = (C_DISABLED, C_UNSUPPORTED, C_NO_CLASSIFIER, C_MODEL_UNAVAILABLE,
                           C_NOT_ATTEMPTED, C_INSUFFICIENT, C_INVALID_GEOMETRY, C_UNKNOWN,
                           C_CLASSIFIED, C_ERROR)
NEVER_EMITTED = ("confirmed", "validated")

SIDE_OF_HALF = {"top": "FAR", "bottom": "NEAR"}


def timestamp_ms(t: Optional[float]) -> Optional[int]:
    return int(round(float(t) * 1000)) if isinstance(t, (int, float)) and \
        not isinstance(t, bool) else None


def event(*, event_id: str, frame_index: int, timestamp_s: Optional[float],
          timestamp_source: Optional[str], contact: Dict[str, Any],
          attribution: Optional[Dict[str, Any]], classification: Dict[str, Any],
          input_quality: Dict[str, Any], match_format: Optional[str],
          versions: Dict[str, Any], reasons: List[str], match_ref: Optional[str] = None,
          rally_id: Any = None, frame_range: Optional[List[int]] = None) -> Dict[str, Any]:
    att = attribution or {}
    known = att.get("attribution") == "TRACK"
    return {
        "schema": EVENT_SCHEMA,
        "event_id": event_id,
        "source_contact_event_id": contact.get("event_id"),
        "match_ref": match_ref,
        "rally_id": rally_id,
        "rally_id_status": "OBSERVED_NOT_VALIDATED" if rally_id is not None
        else "NO_RALLY_ID_AT_FRAME",
        "frame_index": frame_index,
        "frame_range": frame_range,
        "timestamp_ms": timestamp_ms(timestamp_s),
        "timestamp_source": timestamp_source,
        "match_format": match_format,
        "hit_detected": True,
        "contact_status": contact.get("status"),
        "contact_validated": False,
        "track_id": att.get("track_id") if known else None,
        "player_side": att.get("_player_side") if known else None,
        "hitter_attribution_status": HITTER_CANDIDATE if known else HITTER_UNKNOWN,
        "hitter_unknown_reasons": list(att.get("unknown_reasons") or []) if att else
        ["ATTRIBUTION_NOT_RUN"],
        "attribution_score": (att.get("confidence") or {}).get("value") if known else None,
        "attribution_score_type": "UNCALIBRATED_RULE_SCORE" if known else None,
        "classification_status": classification["status"],
        "classification_reason": None if classification["status"] == C_CLASSIFIED else
        next(iter(classification.get("reasons") or []), classification["status"]),
        "stroke_label": classification.get("stroke_label"),
        "class_id": classification.get("class_id"),
        "taxonomy": classification.get("taxonomy"),
        "confidence": classification.get("confidence"),
        "confidence_type": "uncalibrated" if classification.get("confidence") is not None
        else None,
        "score_calibrated": False if classification.get("confidence") is not None else None,
        "class_scores": classification.get("class_scores"),
        "preprocessing_version": classification.get("preprocessing_version"),
        "model_version": classification.get("model_version"),
        "model_id": classification.get("model_id"),
        "checkpoint_sha256": classification.get("checkpoint_sha256"),
        "production_taxonomy_label": None,
        "validated_stroke_event": False,
        "input_quality": input_quality,
        "reasons": list(dict.fromkeys(list(reasons) + list(classification.get("reasons") or []))),
        "versions": versions,
    }


# ====================================================================== version 4 (PROPOSED)
# 2026-10-26. ADDITIVE and NOT EMITTED by anything: `event()` above still builds v3 and the
# pipeline still emits v3. A v4 record is a v3 record plus the fields below, built only by
# `extend_to_v4` from a valid v3 record; `to_v3` returns the v3 record unchanged, so a v3
# consumer reading a v4 record sees exactly what it saw before. Treat as a proposal until review.
#
#   player_identity      {"player_id": P1..P4 | None, "source": IDENTITY_SOURCE | None,
#                         "status": one of IDENTITY_STATUSES}. Supplied ONLY by the identity stage
#                         (never by a classifier, never derived from track_id or a stroke label).
#                         A player_id needs a candidate hitter and status RESOLVED.
#   score_semantics      {"kind": one of SCORE_KINDS, "class_order": [labels] | None}. `confidence`
#                         and `class_scores` are only meaningful under their kind: logits are never
#                         a confidence; similarities are not probabilities.
#   taxonomy_status      DRAFT_NOT_APPROVED | APPROVED | None. While DRAFT, no label is a
#                         production label (production_taxonomy_label stays None).
#   unresolved_label     a source label kept verbatim when it has no approved target (for example
#                         push, rush, block, net_kill, return_of_serve); never placed in stroke_label
#   training_eligibility {"eligible": bool, "reasons": [...]}: a MODEL OUTPUT is never a training
#                         label; eligibility comes only from human-reviewed annotation exports.
#   provenance           {"checkpoint_status": VERIFIED_AGAINST_TRUSTED_SHA256 | NOT_LOADED |
#                         NOT_APPLICABLE, "validation_status": "UNVALIDATED"}
EVENT_SCHEMA_V4 = "doubles_stroke_event/4"
IDENTITY_SOURCE = "IDENTITY_STAGE"
PLAYER_IDS = ("P1", "P2", "P3", "P4")
IDENTITY_RESOLVED, IDENTITY_UNRESOLVED, IDENTITY_NOT_RUN = "RESOLVED", "UNRESOLVED", "NOT_RUN"
IDENTITY_STATUSES = (IDENTITY_RESOLVED, IDENTITY_UNRESOLVED, IDENTITY_NOT_RUN)
SCORE_SOFTMAX, SCORE_LOGITS, SCORE_SIMILARITY, SCORE_NONE = (
    "softmax_uncalibrated", "logits", "similarity", "none")
SCORE_KINDS = (SCORE_SOFTMAX, SCORE_LOGITS, SCORE_SIMILARITY, SCORE_NONE)
TAXONOMY_DRAFT, TAXONOMY_APPROVED = "DRAFT_NOT_APPROVED", "APPROVED"
DRAFT_LABELS = ("smash", "clear", "drop", "drive", "net_shot", "lift", "serve")
KNOWN_UNRESOLVED = ("return_of_serve", "push", "rush", "block", "net_kill")
CHECKPOINT_VERIFIED, CHECKPOINT_NOT_LOADED, CHECKPOINT_NA = (
    "VERIFIED_AGAINST_TRUSTED_SHA256", "NOT_LOADED", "NOT_APPLICABLE")
MODEL_OUTPUT_NEVER_TRAINING = "MODEL_OUTPUT_IS_NEVER_A_TRAINING_LABEL"
V4_FIELDS = ("player_identity", "score_semantics", "taxonomy_status", "unresolved_label",
             "training_eligibility", "provenance")
V3_REQUIRED = ("schema", "event_id", "frame_index", "hit_detected", "contact_validated",
               "hitter_attribution_status", "classification_status", "stroke_label",
               "validated_stroke_event", "production_taxonomy_label", "track_id")


def _hex64(v: Any) -> bool:
    return isinstance(v, str) and len(v) == 64 and all(c in "0123456789abcdef" for c in v)


def validate_v3(ev: Any) -> List[str]:
    """The v3 invariants a v4 extension relies on."""
    if not isinstance(ev, dict):
        return ["EVENT_NOT_AN_OBJECT"]
    out = ["V3_FIELD_MISSING:%s" % k for k in V3_REQUIRED if k not in ev]
    if out:
        return out
    if ev["schema"] != EVENT_SCHEMA:
        out.append("NOT_A_V3_EVENT:%s" % ev["schema"])
    if ev["classification_status"] not in CLASSIFICATION_STATUSES:
        out.append("CLASSIFICATION_STATUS_UNKNOWN")
    if ev["hitter_attribution_status"] not in (HITTER_CANDIDATE, HITTER_UNKNOWN):
        out.append("HITTER_ATTRIBUTION_STATUS_UNKNOWN")
    if ev["validated_stroke_event"] is not False or ev["contact_validated"] is not False:
        out.append("VALIDATED_FLAG_SET")
    if ev["production_taxonomy_label"] is not None:
        out.append("PRODUCTION_LABEL_SET")
    if (ev["stroke_label"] is not None) != (ev["classification_status"] == C_CLASSIFIED):
        out.append("STROKE_LABEL_AND_STATUS_DISAGREE")
    return out


def extend_to_v4(ev: Dict[str, Any], *, identity: Optional[Dict[str, Any]],
                 score_kind: str, class_order: Optional[List[str]],
                 taxonomy_status: Optional[str], unresolved_label: Optional[str] = None,
                 checkpoint_status: str = CHECKPOINT_NA) -> Dict[str, Any]:
    """A v4 record from a valid v3 record. The v3 fields are copied unchanged; nothing here can
    change the hitter, the track or the stroke. Raises ValueError on any violation."""
    problems = validate_v3(ev)
    if problems:
        raise ValueError("not a valid v3 event: %s" % ", ".join(problems))
    ident = identity or {"player_id": None, "source": None, "status": IDENTITY_NOT_RUN}
    out = dict(ev)
    out.update({
        "schema": EVENT_SCHEMA_V4,
        "player_identity": {"player_id": ident.get("player_id"), "source": ident.get("source"),
                            "status": ident.get("status")},
        "score_semantics": {"kind": score_kind,
                            "class_order": list(class_order) if class_order is not None else None},
        "taxonomy_status": taxonomy_status,
        "unresolved_label": unresolved_label,
        "training_eligibility": {"eligible": False, "reasons": [MODEL_OUTPUT_NEVER_TRAINING]},
        "provenance": {"checkpoint_status": checkpoint_status,
                       "validation_status": "UNVALIDATED"}})
    problems = validate_v4(out)
    if problems:
        raise ValueError("invalid v4 event: %s" % ", ".join(problems))
    return out


def validate_v4(ev: Any) -> List[str]:
    """Every rule of the v4 proposal; [] when the record is valid."""
    if not isinstance(ev, dict):
        return ["EVENT_NOT_AN_OBJECT"]
    if ev.get("schema") != EVENT_SCHEMA_V4:
        return ["NOT_A_V4_EVENT:%s" % ev.get("schema")]
    out = ["V4_FIELD_MISSING:%s" % k for k in V4_FIELDS if k not in ev]
    if out:
        return out
    out += [p for p in validate_v3(to_v3(ev)) if p != "NOT_A_V3_EVENT:%s" % EVENT_SCHEMA_V4]
    pi = ev["player_identity"]
    if not isinstance(pi, dict) or pi.get("status") not in IDENTITY_STATUSES:
        out.append("IDENTITY_STATUS_INVALID")
    else:
        pid = pi.get("player_id")
        if pid is not None:
            if pid not in PLAYER_IDS:
                out.append("PLAYER_ID_NOT_P1_TO_P4")
            if pi.get("source") != IDENTITY_SOURCE:
                out.append("PLAYER_ID_NOT_FROM_THE_IDENTITY_STAGE")
            if pi.get("status") != IDENTITY_RESOLVED:
                out.append("PLAYER_ID_WITHOUT_RESOLVED_IDENTITY")
            if ev["hitter_attribution_status"] != HITTER_CANDIDATE:
                out.append("PLAYER_ID_WITHOUT_A_CANDIDATE_HITTER")
            if pid == ev.get("track_id"):
                out.append("PLAYER_ID_COPIED_FROM_TRACK_ID")
        elif pi.get("status") == IDENTITY_RESOLVED:
            out.append("RESOLVED_IDENTITY_WITHOUT_PLAYER_ID")
    ss = ev["score_semantics"]
    kind = (ss or {}).get("kind") if isinstance(ss, dict) else None
    order = (ss or {}).get("class_order") if isinstance(ss, dict) else None
    if kind not in SCORE_KINDS:
        out.append("SCORE_KIND_INVALID")
    if order is not None and (not isinstance(order, list) or len(set(order)) != len(order)
                              or not all(isinstance(c, str) and c for c in order)):
        out.append("CLASS_ORDER_INVALID")
    conf, scores = ev.get("confidence"), ev.get("class_scores")
    if kind == SCORE_LOGITS and conf is not None:
        out.append("LOGITS_ARE_NOT_A_CONFIDENCE")
    if kind in (SCORE_SIMILARITY, SCORE_NONE) and conf is not None:
        out.append("CONFIDENCE_WITHOUT_A_PROBABILITY")
    if conf is not None and (not isinstance(conf, (int, float)) or isinstance(conf, bool)
                             or not 0.0 <= conf <= 1.0):
        out.append("CONFIDENCE_OUT_OF_RANGE")
    if kind == SCORE_NONE and scores is not None:
        out.append("SCORES_WITHOUT_A_KIND")
    if (conf is not None or scores is not None) and order is None:
        out.append("SCORES_WITHOUT_A_CLASS_ORDER")
    if isinstance(scores, dict) and order is not None and any(k not in order for k in scores):
        out.append("SCORE_FOR_A_CLASS_OUTSIDE_THE_ORDER")
    label = ev.get("stroke_label")
    if label is not None:
        if order is not None and label not in order:
            out.append("STROKE_LABEL_OUTSIDE_THE_CLASS_ORDER")
        if label in KNOWN_UNRESOLVED:
            out.append("UNRESOLVED_LABEL_USED_AS_A_STROKE")
    if ev["unresolved_label"] is not None and label is not None:
        out.append("UNRESOLVED_LABEL_WITH_A_STROKE")
    if ev["taxonomy_status"] not in (TAXONOMY_DRAFT, TAXONOMY_APPROVED, None):
        out.append("TAXONOMY_STATUS_INVALID")
    te = ev["training_eligibility"]
    if not isinstance(te, dict) or te.get("eligible") is not False or \
            MODEL_OUTPUT_NEVER_TRAINING not in (te.get("reasons") or []):
        out.append("MODEL_EVENT_MARKED_TRAINING_ELIGIBLE")
    pv = ev["provenance"]
    cs = (pv or {}).get("checkpoint_status") if isinstance(pv, dict) else None
    if cs not in (CHECKPOINT_VERIFIED, CHECKPOINT_NOT_LOADED, CHECKPOINT_NA):
        out.append("CHECKPOINT_STATUS_INVALID")
    if ev.get("checkpoint_sha256") is not None and not _hex64(ev["checkpoint_sha256"]):
        out.append("CHECKPOINT_SHA256_MALFORMED")
    if cs == CHECKPOINT_VERIFIED and not _hex64(ev.get("checkpoint_sha256")):
        out.append("VERIFIED_CHECKPOINT_WITHOUT_ITS_SHA256")
    if ev["classification_status"] == C_CLASSIFIED and cs != CHECKPOINT_VERIFIED:
        out.append("CLASSIFIED_WITHOUT_A_VERIFIED_CHECKPOINT")
    if (pv or {}).get("validation_status") != "UNVALIDATED":
        out.append("VALIDATION_STATUS_NOT_UNVALIDATED")
    return out


def to_v3(ev: Dict[str, Any]) -> Dict[str, Any]:
    """The v3 view of a v4 record: exactly the v3 fields, unchanged (backward compatibility)."""
    out = {k: v for k, v in ev.items() if k not in V4_FIELDS}
    out["schema"] = EVENT_SCHEMA
    return out
