"""
The evidence contract for every identity and appearance attribute.

ONE RULE ABOVE ALL OTHERS
    MEASURED is not VALIDATED, and no amount of confidence bridges them. Seeing the same
    jersey number on forty frames at 0.99 confidence establishes that the extractor is
    consistent; it establishes nothing about whether the number is 18. Only a comparison
    against an independent human label does that, and this module makes VALIDATED
    unreachable by any other route.

WHY UNAVAILABLE CARRIES NULL
    A shoe colour that could not be seen is not black. A jersey number that was never
    legible is not 0. Every non-value-bearing status carries null, and construction with a
    value raises, because the alternative is a table of plausible zeros that reads as
    measurement.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any, Dict, List, Optional, Sequence, Tuple

SCHEMA_VERSION = "player_identity_evidence/1"

# ---- the closed status set for every attribute
MEASURED = "MEASURED"
VALIDATED = "VALIDATED"
NOT_VALIDATED = "NOT_VALIDATED"
AMBIGUOUS = "AMBIGUOUS"
UNAVAILABLE = "UNAVAILABLE"
REJECTED = "REJECTED"
NOT_MEASURED = "NOT_MEASURED"

STATUSES: Tuple[str, ...] = (MEASURED, VALIDATED, NOT_VALIDATED, AMBIGUOUS,
                             UNAVAILABLE, REJECTED, NOT_MEASURED)

# Only these may carry a value. Everything else describes the ABSENCE of a usable
# observation, and a value beside one of them would be read as the observation itself.
VALUE_BEARING: Tuple[str, ...] = (MEASURED, VALIDATED)

# Ordering for propagation. A derived attribute is never stronger than its weakest input.
_ORDER = {VALIDATED: 5, MEASURED: 4, NOT_VALIDATED: 3, AMBIGUOUS: 2,
          UNAVAILABLE: 1, REJECTED: 1, NOT_MEASURED: 0}

REQUIRED_FIELDS: Tuple[str, ...] = (
    "value", "status", "confidence", "evidence_id", "source_track",
    "source_frame_range", "extraction_method", "model_version", "provenance")

# The controlled colour vocabulary. Nothing outside this list may be emitted: an
# extractor that invents "teal" has made a claim no downstream consumer can interpret.
COLOR_VOCABULARY: Tuple[str, ...] = (
    "BLACK", "WHITE", "RED", "BLUE", "GREEN", "YELLOW", "ORANGE", "PURPLE",
    "PINK", "GREY", "BROWN", "MULTICOLOR")

# Identity states for a track.
IDENTITY_RESOLVED = "RESOLVED"
IDENTITY_AMBIGUOUS = "AMBIGUOUS"
IDENTITY_UNAVAILABLE = "UNAVAILABLE"
IDENTITY_TEMPORARY = "TEMPORARY"
IDENTITY_CONFLICTED = "CONFLICTED"
IDENTITY_STATES: Tuple[str, ...] = (IDENTITY_RESOLVED, IDENTITY_AMBIGUOUS,
                                    IDENTITY_UNAVAILABLE, IDENTITY_TEMPORARY,
                                    IDENTITY_CONFLICTED)


class EvidenceError(ValueError):
    """Refusal to construct or promote evidence the observation does not support."""


def digest(obj: Any, n: int = 16) -> str:
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:n]


def scoped_track(video_id: str, track_id: Any) -> str:
    """
    `<video_id>:<track_id>`. The ONLY form a track id may take once it leaves the tracker.

    track_1 in one video and track_1 in another are different people, and a bare id makes
    that impossible to see. Scoping is not decoration; it is what stops one video's
    appearance evidence being attached to another's player.
    """
    return f"{video_id}:{track_id}"


def split_scoped(scoped: str) -> Tuple[str, str]:
    if ":" not in str(scoped):
        raise EvidenceError(f"{scoped!r} is not a scoped track id; expected "
                            f"'<video_id>:<track_id>'")
    vid, _, tid = str(scoped).rpartition(":")
    return vid, tid


def attribute(name: str, value: Any, status: str, confidence: Optional[float],
              source_track: str, frame_range: Optional[Sequence[int]],
              extraction_method: str, model_version: str,
              provenance: Optional[Dict[str, Any]] = None,
              observations: Optional[int] = None,
              note: Optional[str] = None) -> Dict[str, Any]:
    """
    Build one attribute, refusing every combination the vocabulary forbids.

    `VALIDATED` cannot be passed here at all: it is conferred by comparison against
    independent ground truth, and an extractor asserting it about its own output would be
    the whole failure this subsystem exists to avoid.
    """
    if status not in STATUSES:
        raise EvidenceError(f"unknown status {status!r}; permitted {STATUSES}")
    if status == VALIDATED:
        raise EvidenceError(
            "VALIDATED cannot be constructed by an extractor. It requires a comparison "
            "against an independent human label; consistency and confidence are evidence "
            "about the extractor, not about the world.")
    if status not in VALUE_BEARING and value is not None:
        raise EvidenceError(
            f"{status} carries no value, got {value!r} for {name!r}. A shoe colour that "
            f"could not be seen is not black, and a jersey number that was never legible "
            f"is not 0.")
    if status in VALUE_BEARING and value is None:
        raise EvidenceError(f"{status} must carry a value; {name!r} got null")
    if confidence is not None and not (0.0 <= float(confidence) <= 1.0):
        raise EvidenceError(f"confidence must be in [0,1], got {confidence!r}")
    if status not in VALUE_BEARING and confidence is not None:
        # A confidence attached to an absence invites it being read as a probability that
        # the absent thing is true.
        confidence = None
    if ":" not in str(source_track):
        raise EvidenceError(
            f"source_track {source_track!r} is not scoped. Use "
            f"'<video_id>:<track_id>': an unscoped id lets one video's appearance "
            f"evidence attach to another video's player.")

    rng = list(frame_range) if frame_range else None
    if rng is not None and (len(rng) != 2 or rng[0] > rng[1]):
        raise EvidenceError(f"frame_range must be [first, last] with first <= last, "
                            f"got {rng!r}")
    out = {
        "attribute": name,
        "value": value,
        "status": status,
        "confidence": (round(float(confidence), 4) if confidence is not None else None),
        "source_track": source_track,
        "source_frame_range": rng,
        "extraction_method": extraction_method,
        "model_version": model_version,
        "observations": observations,
        "provenance": dict(provenance or {}),
        "note": note,
    }
    out["provenance"].setdefault("schema", SCHEMA_VERSION)
    out["provenance"].setdefault("validated", False)
    out["evidence_id"] = "pia_" + digest(
        {k: out[k] for k in ("attribute", "value", "status", "source_track",
                             "source_frame_range", "extraction_method",
                             "model_version")}, 12)
    return out


def check(attr: Dict[str, Any]) -> List[str]:
    """Every way one attribute can be malformed. Empty means well-formed."""
    bad: List[str] = []
    for f in REQUIRED_FIELDS:
        if f not in attr:
            bad.append(f"missing {f}")
    st = attr.get("status")
    if st not in STATUSES:
        bad.append(f"unknown status {st!r}")
        return bad
    if st not in VALUE_BEARING and attr.get("value") is not None:
        bad.append(f"{st} carries a value")
    if st in VALUE_BEARING and attr.get("value") is None:
        bad.append(f"{st} carries no value")
    if not attr.get("evidence_id"):
        bad.append("no evidence_id: the value cannot be published")
    if (attr.get("provenance") or {}).get("validated") and st != VALIDATED:
        bad.append("provenance says validated on a non-VALIDATED attribute")
    if attr.get("value") is not None and attr.get("attribute", "").endswith("_color"):
        if attr["value"] not in COLOR_VOCABULARY:
            bad.append(f"colour {attr['value']!r} is outside the controlled vocabulary")
    return bad


def unavailable(name: str, source_track: str, reason: str,
                extraction_method: str, model_version: str,
                frame_range: Optional[Sequence[int]] = None) -> Dict[str, Any]:
    """The honest default. Used whenever the evidence needed was not there."""
    return attribute(name, None, UNAVAILABLE, None, source_track, frame_range,
                     extraction_method, model_version, note=reason)


def ambiguous(name: str, source_track: str, reason: str, extraction_method: str,
              model_version: str, candidates: Optional[Sequence[Any]] = None,
              frame_range: Optional[Sequence[int]] = None) -> Dict[str, Any]:
    """
    An unresolved disagreement, kept unresolved.

    The candidates are carried so a reader can see WHAT disagreed. "18 or 16" is far more
    useful than "ambiguous", and hiding the candidates makes the ambiguity look like a
    failure to compute rather than a genuine property of the footage.
    """
    a = attribute(name, None, AMBIGUOUS, None, source_track, frame_range,
                  extraction_method, model_version, note=reason)
    a["candidates"] = list(candidates or [])
    return a


def propagate(upstream: Sequence[str], own: str) -> str:
    """A derived attribute is at most as strong as its weakest input."""
    for s in list(upstream) + [own]:
        if s not in STATUSES:
            raise EvidenceError(f"unknown status {s!r}")
    if not upstream:
        return own
    weakest = min(upstream, key=lambda s: _ORDER[s])
    return weakest if _ORDER[weakest] < _ORDER[own] else own


def assert_no_upgrade(before: str, after: str, where: str = "") -> None:
    if before not in STATUSES or after not in STATUSES:
        raise EvidenceError(f"unknown status in {before!r} -> {after!r}")
    if _ORDER[after] > _ORDER[before]:
        raise EvidenceError(
            f"status upgrade {before} -> {after}{' at ' + where if where else ''}. "
            f"Confidence and agreement across frames are evidence about the extractor, "
            f"not grounds for promotion.")


def validate_against_ground_truth(attr: Dict[str, Any],
                                  ground_truth: Dict[str, Any],
                                  policy_locked: bool,
                                  matches: bool) -> Dict[str, Any]:
    """
    The ONLY route to VALIDATED, and it requires all of it.

    A ground-truth reference must name human reviewers, a protocol and an adjudication,
    and must not be derived from any model output. Anything less returns NOT_VALIDATED
    with the reasons attached rather than silently leaving the attribute unchanged.
    """
    problems: List[str] = []
    if attr.get("status") not in (MEASURED, NOT_VALIDATED):
        problems.append(f"cannot validate a {attr.get('status')} attribute")
    for f in ("reviewers", "protocol_version", "adjudication"):
        if not ground_truth.get(f):
            problems.append(f"ground truth missing {f}")
    revs = ground_truth.get("reviewers") or []
    if len(set(revs)) < 2:
        problems.append(f"needs >=2 independent reviewers, got {len(set(revs))}")
    blob = json.dumps(ground_truth, default=str).lower()
    for marker in ("prediction", "model_output", "extractor", "inferred", "llm",
                   "qwen"):
        if marker in blob:
            problems.append(f"ground truth names a model artefact ({marker!r}): a label "
                            f"derived from the extractor cannot test the extractor")
            break
    if not policy_locked:
        problems.append("no locked evaluation policy")
    if not matches:
        problems.append("the measured value did not match the human label")

    out = dict(attr)
    if problems:
        out["status"] = NOT_VALIDATED
        out["value"] = None
        out["provenance"] = {**(attr.get("provenance") or {}), "validated": False}
        out["validation_refused"] = problems
        return out
    out["status"] = VALIDATED
    out["provenance"] = {**(attr.get("provenance") or {}), "validated": True}
    out["validation"] = {"reviewers": sorted(set(revs)),
                         "protocol_version": ground_truth.get("protocol_version"),
                         "ground_truth_digest": digest(ground_truth)}
    return out


def record(video_id: str, track_id: Any,
           attributes: Dict[str, Dict[str, Any]],
           identity_status: str,
           provenance: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """One track's identity record. Every attribute keeps its own independent status."""
    if identity_status not in IDENTITY_STATES:
        raise EvidenceError(f"unknown identity status {identity_status!r}")
    scoped = scoped_track(video_id, track_id)
    for name, a in attributes.items():
        bad = check(a)
        if bad:
            raise EvidenceError(f"attribute {name!r} is malformed: {bad}")
        if a["source_track"] != scoped:
            raise EvidenceError(
                f"attribute {name!r} carries source_track {a['source_track']!r} but "
                f"belongs to {scoped!r}. Cross-track evidence is how one player's "
                f"appearance ends up on another.")
    return {
        "schema_version": SCHEMA_VERSION,
        "video_id": video_id,
        "track_id": str(track_id),
        "scoped_track_id": scoped,
        "attributes": attributes,
        "identity_status": identity_status,
        "validated_attributes": 0,
        "accuracy": NOT_MEASURED,
        "provenance": dict(provenance or {}),
        "reading_rule":
            "every attribute carries its own status. MEASURED means the extractor "
            "observed it; it does not mean anyone has checked it. UNAVAILABLE carries "
            "null and is not zero.",
    }
