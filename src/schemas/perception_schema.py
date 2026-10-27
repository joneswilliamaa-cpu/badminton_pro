"""
Versioned unified perception record — the single data contract every consumer reads.

WHY VALIDATION IS ENFORCED HERE, NOT TRUSTED
    This record is the boundary between perception and everything built on top of it.
    A NaN, a fabricated court coordinate, or a bbox in the wrong coordinate space does
    not fail here - it fails hours later inside a consumer, where the cause is invisible.
    `validate()` therefore runs on every record before serialisation and raises, and the
    run script counts what it rejected rather than dropping it quietly.

THE TWO RULES THAT CARRY THE MOST WEIGHT
    1. `court_position` is None unless the court validated THIS frame. There is no
       interpolation, no last-known-good, no extrapolation. A stale homography is not
       evidence, and four false ID-switch flags in an earlier audit came from treating a
       44-frame-old court position as current.
    2. `global_player_id` is ALWAYS None. `local_track_id` is a tracker id, not a person.
       The identity continuity classifier that would populate it scores SAME_PLAYER
       F1 = 0.0, so presenting a track id as a stable player identity would be a claim
       the measurement does not support.

COORDINATE SPACES
    bbox, keypoints_image, foot_image_xy   SOURCE VIDEO PIXELS
    court_position                         COURT METRES (x across, y along)
    Nothing is ever in the 640x640 detector space by the time it reaches this module.
"""
from __future__ import annotations

import dataclasses
import json
import math
from typing import Any, Dict, List, Optional

SCHEMA_VERSION = "1.0"

# provenance vocabulary of this schema, and the one-way map from the tracker's own
# vocabulary. Kept explicit so a rename on either side is a test failure, not a silent
# relabel.
DETECTED = "detected"
RECOVERED = "recovered"
PREDICTED = "predicted"
PROVENANCE = (DETECTED, RECOVERED, PREDICTED)

TRACKER_PROVENANCE = {
    "high_confidence": DETECTED,
    "recovered_low_confidence": RECOVERED,
    "predicted": PREDICTED,
}

STATUS_OK = "ok"
STATUS_FAILED = "failed"
STATUS_SKIPPED = "skipped"
STATUS_INVALID = "invalid"
COMPONENTS = ("court_status", "player_status", "racket_status", "shuttle_status")


class SchemaError(ValueError):
    """Raised by validate(). Never caught inside the schema module itself."""


def _finite(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _clean(v):
    """float -> rounded float, non-finite -> None. Mirrors player_tracking.to_jsonable."""
    if v is None:
        return None
    f = float(v)
    return None if not math.isfinite(f) else round(f, 4)


def _bbox(b) -> List[float]:
    return [round(float(x), 2) for x in b]


# --------------------------------------------------------------------------- records
def make_court(valid: bool, confidence=None, keypoints_image=None, homography=None,
               reason_invalid=None, fit_residual_m=None, n_points=0) -> dict:
    """
    Court geometry for one frame.

    `homography` is IMAGE -> COURT (metres), the direction a consumer needs to place a
    detection on the ground plane. The court model also produces the inverse; only the
    useful direction is published, so no consumer has to guess which way it points.
    """
    return {
        "valid": bool(valid),
        "confidence": _clean(confidence),
        "keypoints_image": ([[round(float(x), 2), round(float(y), 2)]
                             for x, y in keypoints_image] if keypoints_image is not None
                            else None),
        "homography_image_to_court": ([[round(float(v), 8) for v in row]
                                       for row in homography]
                                      if homography is not None else None),
        "fit_residual_m": _clean(fit_residual_m),
        "n_points": int(n_points),
        "reason_invalid": reason_invalid or None,
    }


# ------------------------------------------------------------------------------ pose
# ADDITIVE. SCHEMA_VERSION stays "1.0": no existing key changes meaning, no existing key
# is removed, and when the pose module is disabled the `pose` key is ABSENT entirely, so
# a run with pose off is byte-identical to a run from before pose existed.
#
# Three states, deliberately distinguishable:
#     key absent   pose estimation was not run at all (module disabled)
#     pose = null  it was run, and this player has no measurement
#     pose = {...} a real measurement of THIS player on THIS frame
#
# `source` exists so that a future interpolated or carried-forward pose cannot be
# mistaken for an observation. "measured" is currently the only legal value; anything
# reused across frames would have to declare itself, and validate() would reject it
# until the vocabulary is deliberately widened.
POSE_SOURCE_MEASURED = "measured"
POSE_SOURCES = (POSE_SOURCE_MEASURED,)
POSE_N_KEYPOINTS = 17

# ------------------------------------------------------------------- quality gate
# ADDITIVE AGAIN, AND ONLY INSIDE `pose`. SCHEMA_VERSION stays "1.0".
#
# With the gate DISABLED (the code default when the key is absent) the `pose` value keeps
# exactly the shape above - null, or {keypoints, model, source} - so a run is byte-for-byte
# what it was. With the gate ENABLED `pose` is ALWAYS an object and carries the extra
# keys below. Nothing moves out of `pose`, and no new player-level or diagnostics key is
# introduced, because both of those key sets are frozen by existing tests and by every
# existing consumer.
#
# WHY THE GATED FORM IS AN OBJECT EVEN WHEN THERE IS NO SKELETON
#   The gate's whole purpose is to distinguish "never looked" from "looked and failed"
#   from "looked, succeeded, and the result is not good enough to publish". A bare null
#   collapses all three. So `keypoints` may be null while `status` and `quality.reasons`
#   say precisely which of them happened.
POSE_STATUS_HIGH = "HIGH"
POSE_STATUS_MEDIUM = "MEDIUM"
POSE_STATUS_LOW = "LOW"
POSE_STATUS_MISSING = "MISSING"
POSE_STATUS_NOT_ATTEMPTED = "NOT_ATTEMPTED"
POSE_STATUSES = (POSE_STATUS_HIGH, POSE_STATUS_MEDIUM, POSE_STATUS_LOW,
                 POSE_STATUS_MISSING, POSE_STATUS_NOT_ATTEMPTED)
# The three that mean "a skeleton was produced and graded".
POSE_GRADED_STATUSES = (POSE_STATUS_HIGH, POSE_STATUS_MEDIUM, POSE_STATUS_LOW)
POSE_COURT_DISTANCES = ("NEAR", "FAR", "UNKNOWN")


class _Omit:
    """Sentinel: 'pose was never attempted', distinct from 'attempted, no result'."""

    __repr__ = lambda self: "POSE_OMITTED"          # noqa: E731


POSE_OMITTED = _Omit()


# ------------------------------------------------------------------------ identity
# ADDITIVE, and only under `players[].identity`. SCHEMA_VERSION stays "1.0": the key is
# ABSENT unless the identity layer is enabled, so a run without it is byte-identical to a
# run made before it existed.
#
# THREE IDS, NEVER ALIASED
#     local_track_id     the tracker's. Short-lived. Already published.
#     stable_player_id   survives fragmentation WITHIN this video when evidence supports
#                        it. May be null.
#     global_player_id   survives shot boundaries and videos. ALWAYS NULL - see below.
#
# `global_player_id` keeps its existing top-level field and its existing hard invariant
# (`validate` rejects a non-null value). That invariant is now backed by a measurement
# rather than by caution: the frozen 56-episode corpus contains ZERO cross-shot episodes,
# because the candidate generator required both tracks to share a shot id. Cross-shot
# identity behaviour is therefore entirely unmeasured, and an id that survives a camera
# cut would be a claim with no evidence behind it. Lifting the invariant must be a
# deliberate edit that a cross-shot evaluation justifies.
#
# CROSS-SHOT ADDITIONS. Two source values and one state value are added for the
# cross-shot candidate path. They are ADDITIVE - every previously legal value stays
# legal, so a record written before the cross-shot path existed still validates - and
# both new sources are reachable only when `identity.cross_shot.enabled` is true, which
# it is not in the shipped configuration.
#
# `CROSS_SHOT_COURT_MATCH` names the EVIDENCE that carried the identity across the cut,
# not just the fact that it crossed one. A consumer that wants to treat court-only
# cross-shot matches differently from same-shot multi-evidence matches can therefore do
# so by reading one field.
#
# NOTE ON `NEW_IDENTITY` vs the state machine's `NEW`. The cross-shot state machine names
# its terminal "no match" state NEW_IDENTITY; this schema has always called that state
# `NEW` and calls the SOURCE `NEW_IDENTITY`. The two are the same outcome and the names
# are deliberately not churned: renaming a published enum value to match a document
# would break every existing consumer for no behavioural gain.
IDENTITY_STATES = ("NEW", "ACTIVE", "LOST", "CANDIDATE_FOR_CONTINUATION", "MATCHED",
                   "AMBIGUOUS", "CLOSED", "CROSS_SHOT_CANDIDATE")
IDENTITY_SOURCES = ("TRACK_CONTINUITY", "TEMPORAL_SPATIAL_MATCH", "APPEARANCE_MATCH",
                    "MULTI_EVIDENCE_MATCH", "NEW_IDENTITY", "AMBIGUOUS", "UNKNOWN",
                    "CROSS_SHOT_COURT_MATCH", "CROSS_SHOT_REJECTED")
IDENTITY_EVIDENCE_COMPONENTS = ("temporal", "spatial", "court_position", "motion",
                                "appearance", "pose", "shot_context")


# ---------------------------------------------------------------- racket association
# ADDITIVE, and only under `players[].racket_association`. SCHEMA_VERSION stays "1.0":
# the key is ABSENT unless the association layer is enabled, so a run without it is
# byte-identical to a run made before the layer existed.
#
# WHAT AN ASSOCIATION MEANS, AND WHAT IT DOES NOT
#     It names the LOCAL TRACK that a racket detection on THIS FRAME is most plausibly
#     associated with. `local_track_id` is valid only inside its tracking continuity
#     scope, so the association inherits exactly that scope and no more. It is NOT a
#     claim about who owns the racket globally, which hand holds it, who hit the shuttle,
#     or the stroke - and `racket_detection_id` indexes the SAME frame's `rackets` array,
#     so it is meaningless anywhere else.
ASSOCIATION_STATUSES = ("ASSOCIATED", "NONE", "AMBIGUOUS", "REJECTED", "NOT_EVALUATED")
ASSOCIATION_EVIDENCE_KEYS = ("bbox_geometry", "pose_geometry", "temporal_consistency")


class _OmitAssociation:
    __repr__ = lambda self: "ASSOCIATION_OMITTED"   # noqa: E731


ASSOCIATION_OMITTED = _OmitAssociation()


# -------------------------------------------------- player-racket-shuttle association
# ADDITIVE, and only under `system.player_racket_shuttle_association`. SCHEMA_VERSION
# stays "1.0": the key is ABSENT unless the layer is enabled, so a run without it is
# byte-identical to a run made before the layer existed.
#
# WHY IT IS FRAME-LEVEL AND NOT PER PLAYER
#     There is at most ONE shuttle per frame (`keep_best_only: true`), so the question
#     "which player-racket pair is this shuttle associated with" has exactly one answer
#     per frame. A copy on every player record would be N homes for one fact and N chances
#     for them to disagree; the record names the associated track instead.
#
# WHY IT LIVES IN `system` AND NOT AT THE TOP LEVEL
#     The record's top-level key set is asserted by an existing test
#     (`test_jsonl_schema_is_unchanged`) and by every existing consumer. `system` is the
#     meta/decision block and is where `shuttle_temporal` already lives, for the same
#     reason.
#
# WHAT AN ASSOCIATION MEANS, AND WHAT IT DOES NOT
#     It is a HYPOTHESIS that this frame's shuttle detection goes with this frame's
#     player-racket pair. It is NOT a claim that the racket touched the shuttle, NOT a hit,
#     NOT a stroke, and NOT an identity beyond the local track's own lifetime.
#     `associated_racket_id` indexes THIS frame's `rackets` array and is meaningless
#     anywhere else.
SHUTTLE_ASSOCIATION_STATUSES = ("ASSOCIATED", "REJECTED", "AMBIGUOUS", "NONE",
                                "NOT_EVALUATED")
# Exactly the six the brief specifies. Each is a float in [0, 1] or null; a component that
# was not computed must be PRESENT AND NULL, because an absent key and a zero are both
# lies about what happened.
SHUTTLE_ASSOCIATION_EVIDENCE_KEYS = ("racket_shuttle_score", "player_shuttle_score",
                                     "temporal_score", "pose_score", "runner_up_score",
                                     "score_margin")
# Statuses that name a specific pair and may therefore carry a score. A REJECTED record
# legitimately reports the score it achieved against a NAMED pair - that number is the
# evidence FOR the rejection. AMBIGUOUS carries none by construction: the point of the
# status is that no single score decided.
SHUTTLE_ASSOCIATION_NAMED_STATUSES = ("ASSOCIATED", "REJECTED")


class _OmitIdentity:
    __repr__ = lambda self: "IDENTITY_OMITTED"      # noqa: E731


IDENTITY_OMITTED = _OmitIdentity()


# ADDITIVE sentinel for `players[].player_racket_attribution`. Declared here, beside the other
# omission sentinels and BEFORE make_player, because a default argument is evaluated at function
# definition time. The full attribution contract lives at the end of this module.
class _OmitAttribution:
    __repr__ = lambda self: "ATTRIBUTION_OMITTED"   # noqa: E731


ATTRIBUTION_OMITTED = _OmitAttribution()


def make_player(local_track_id: int, bbox, confidence, provenance: str, confirmed: bool,
                court_position=None, foot_image_xy=None, frames_since_seen=0,
                track_age_frames=0, frames_since_real_detection=0,
                is_player: Optional[bool] = True, court_half=None,
                pose=POSE_OMITTED, identity=IDENTITY_OMITTED,
                racket_association=ASSOCIATION_OMITTED,
                player_racket_attribution=ATTRIBUTION_OMITTED) -> dict:
    rec = {
        "local_track_id": int(local_track_id),
        # NEVER populated by this pipeline - see module docstring
        "global_player_id": None,
        "bbox": _bbox(bbox),
        "confidence": _clean(confidence),
        "provenance": provenance,
        "confirmed": bool(confirmed),
        "court_position": (None if court_position is None else
                           {"x": _clean(court_position[0]),
                            "y": _clean(court_position[1])}),
        "foot_image_xy": (None if foot_image_xy is None else
                          [round(float(foot_image_xy[0]), 2),
                           round(float(foot_image_xy[1]), 2)]),
        "track_age_frames": int(track_age_frames),
        "frames_since_seen": int(frames_since_seen),
        "frames_since_real_detection": int(frames_since_real_detection),
        # True / False / None. None means the court never validated for this track, so
        # the player-vs-official question has no answer yet. Coercing it to False would
        # make "unclassified" indistinguishable from "classified as an official".
        "is_player": (None if is_player is None else bool(is_player)),
        "court_half": court_half,
    }
    if pose is not POSE_OMITTED:
        rec["pose"] = pose
    if identity is not IDENTITY_OMITTED:
        rec["identity"] = identity
    if racket_association is not ASSOCIATION_OMITTED:
        rec["racket_association"] = racket_association
    # ADDITIVE and absent by default. `ATTRIBUTION_OMITTED` rather than None is what keeps a
    # disabled run byte-identical: `null` would be a new key with a value, not an absent key.
    if player_racket_attribution is not ATTRIBUTION_OMITTED:
        rec["player_racket_attribution"] = player_racket_attribution
    return rec


def make_object(bbox, confidence) -> dict:
    return {"bbox": _bbox(bbox), "confidence": _clean(confidence)}


# ---------------------------------------------------------------- shuttle temporal
# ADDITIVE, schema-compatible. `shuttle` keeps its existing shape ({bbox, confidence} or
# null); the three temporal keys are added to it, and the frame-level decision - including
# a candidate the filter REJECTED - goes under `system.shuttle_temporal`.
#
# Why not a new top-level key: the record's top-level key set is asserted by existing
# tests, and the brief requires those to stay unchanged and passing. `system` is the
# meta/diagnostics block and is the correct home for a decision record.
TEMPORAL_STATUSES = ("ACCEPTED", "REJECTED_TEMPORAL", "INSUFFICIENT_HISTORY")


def make_shuttle(bbox, confidence, temporal_status=None, temporal_support=None,
                 temporal_reason=None) -> dict:
    """The production shuttle observation. Always a REAL detector box, never a
    prediction: `provenance` is fixed to DETECTOR because nothing else can appear here."""
    o = make_object(bbox, confidence)
    o["provenance"] = "DETECTOR"
    o["temporal_status"] = temporal_status
    o["temporal_support"] = (None if temporal_support is None
                             else int(temporal_support))
    o["temporal_reason"] = temporal_reason
    return o


def make_shuttle_temporal(status=None, reason=None, support=None,
                          rejected_candidate=None, enabled=False) -> dict:
    """Frame-level record of the temporal decision, for `system.shuttle_temporal`."""
    return {"enabled": bool(enabled), "status": status, "reason": reason,
            "support": (None if support is None else int(support)),
            # a candidate the filter suppressed. Kept for debugging ONLY; it is not a
            # production shuttle observation and `shuttle` is null when this is set.
            "rejected_candidate": rejected_candidate}


# ---------------------------------------------------------------- shuttle validity
# ADDITIVE, schema-compatible. The frame-level confounder verdict goes under
# `system.shuttle_validity` and the key is present ONLY when the layer is enabled, so a
# disabled run is field-for-field identical to one made before the layer existed.
#
# WHY IT LIVES IN `system`: identical reasoning to `shuttle_temporal` and
# `player_racket_shuttle_association` above - the record's top-level key set is asserted by
# an existing test and by every existing consumer.
#
# WHAT A VERDICT MEANS, AND WHAT IT DOES NOT
#     VALID_SHUTTLE is NOT a claim that the object is definitely a shuttlecock. It means
#     "this layer found no confounder evidence against it". The layer only ever has
#     evidence about RACKET confounders, so a VALID_SHUTTLE verdict on a frame with no
#     racket is an ABSENCE of evidence, not a clean bill of health, and the reason code
#     says exactly that.
SHUTTLE_VALIDITY_STATUSES = ("VALID_SHUTTLE", "REJECTED_RACKET_CONFOUNDER",
                             "REJECTED_OTHER_CONFOUNDER", "AMBIGUOUS", "NOT_EVALUATED")
# Statuses that assert a confounder was identified and may therefore carry a score. A
# rejection legitimately reports the attachment evidence it achieved - that number is the
# evidence FOR the rejection. AMBIGUOUS may also carry one, because the score is what was
# measured and the status says only that it did not clear either bar.
SHUTTLE_VALIDITY_REJECTIONS = ("REJECTED_RACKET_CONFOUNDER",
                               "REJECTED_OTHER_CONFOUNDER")
# The only statuses a downstream consumer may treat as a usable shuttle. AMBIGUOUS is
# deliberately NOT one of them and is deliberately NOT discarded either: it is published as
# itself so a consumer decides, and so the rate is measurable.
SHUTTLE_VALIDITY_USABLE = ("VALID_SHUTTLE",)
SHUTTLE_VALIDITY_ACTIONS = ("observe", "gate")


def make_shuttle_validity(status: str, reason: str, policy_version: str,
                          score=None, evidence=None, enabled: bool = False,
                          action: str = "observe",
                          suppressed_candidate=None) -> dict:
    """
    Frame-level record of the validity decision, for `system.shuttle_validity`.

    `suppressed_candidate` holds a detection the gate removed from the downstream path,
    for debugging ONLY. It is not a production shuttle observation and `shuttle` is null
    whenever it is set - the same invariant `shuttle_temporal.rejected_candidate` carries,
    and it is enforced in `validate()` rather than trusted.
    """
    return {"enabled": bool(enabled),
            "action": action,
            "shuttle_validity_status": status,
            "shuttle_validity_score": (None if score is None else round(float(score), 4)),
            "shuttle_validity_evidence": evidence,
            "decision_reason": reason,
            "policy_version": policy_version,
            "suppressed_candidate": suppressed_candidate}


def _validate_shuttle_validity(rec: dict, bad) -> None:
    """
    Enforce the shuttle-validity contract. Called only when the key is present.

    THE INVARIANTS THAT MATTER, and what each one prevents:

      1. NO DOUBLE PUBLICATION. A candidate the gate suppressed may not also appear as the
         production `shuttle`. Without this a consumer could act on a detection the gate
         had already judged a confounder.
      2. A SCORE IS NOT A PROBABILITY, AND MUST STILL BE A NUMBER IN RANGE. The score is
         `exp(-relative motion / racket diagonal)`; it is bounded by construction, so a
         value outside [0, 1] means the extractor is broken.
      3. NO CONFOUNDER VERDICT WITHOUT EVIDENCE. A REJECTED_* status must carry the
         evidence block that produced it, or the refusal is unauditable.
      4. THE VOCABULARY IS CLOSED. An unknown status or a missing reason is a bug, not a
         degradation to be tolerated.
      5. NO CALIBRATION LANGUAGE. `probability`, `confidence` and hit/contact keys are
         banned outright - the score is explicitly NOT a calibrated probability and the
         schema refuses to let a future caller imply otherwise.
    """
    sv = rec["system"]["shuttle_validity"]
    if sv is None:
        return                      # explicit null: the layer failed for this frame
    if not isinstance(sv, dict):
        bad(f"system.shuttle_validity must be an object or null, got "
            f"{type(sv).__name__}")
        return
    st = sv.get("shuttle_validity_status")
    if st not in SHUTTLE_VALIDITY_STATUSES:
        bad(f"shuttle_validity.shuttle_validity_status must be one of "
            f"{SHUTTLE_VALIDITY_STATUSES}, got {st!r}")
    if not sv.get("decision_reason"):
        bad("shuttle_validity carries no decision_reason")
    if not sv.get("policy_version"):
        bad("shuttle_validity carries no policy_version")
    if sv.get("action") not in SHUTTLE_VALIDITY_ACTIONS:
        bad(f"shuttle_validity.action must be one of {SHUTTLE_VALIDITY_ACTIONS}, got "
            f"{sv.get('action')!r}")
    score = sv.get("shuttle_validity_score")
    if score is not None and (not _finite(score) or not 0.0 <= float(score) <= 1.0):
        bad(f"shuttle_validity.shuttle_validity_score must be null or within [0, 1], got "
            f"{score!r}")
    if st in SHUTTLE_VALIDITY_REJECTIONS and sv.get("shuttle_validity_evidence") is None:
        bad(f"shuttle_validity is {st} but publishes no evidence - a confounder verdict "
            f"without the evidence that produced it is unauditable")
    if sv.get("suppressed_candidate") is not None and rec["shuttle"] is not None:
        bad("a suppressed shuttle-validity candidate is recorded while shuttle is "
            "non-null - a suppressed candidate must never also be emitted as production "
            "output")
    for banned in ("probability", "confidence", "calibrated_probability", "hit",
                   "contact", "is_shuttle"):
        if banned in sv:
            bad(f"shuttle_validity must not publish {banned!r} - the score is not a "
                f"calibrated probability and this layer makes no hit/contact claim")
    ev = sv.get("shuttle_validity_evidence")
    if ev is not None:
        if not isinstance(ev, dict):
            bad(f"shuttle_validity_evidence must be an object or null, got "
                f"{type(ev).__name__}")
        else:
            for k, v in ev.items():
                if isinstance(v, float) and not _finite(v):
                    bad(f"shuttle_validity_evidence.{k} is non-finite ({v!r})")


# ------------------------------------------------- multi-frame contact candidate
# ADDITIVE, schema-compatible. The frame-level contact record goes under
# `system.contact_candidate` and the key is present ONLY when the layer is enabled, so a
# disabled run is field-for-field identical to one made before the layer existed.
#
# WHY IT LIVES IN `system`: identical reasoning to `shuttle_temporal`, `shuttle_validity`
# and `player_racket_shuttle_association` - the record's top-level key set is asserted by an
# existing test and by every existing consumer.
#
# WHAT A CANDIDATE MEANS, AND WHAT IT DOES NOT
#     CANDIDATE and HIGH_EVIDENCE mean "the observed multi-frame evidence is consistent with
#     a racket contact at this timestamp, for these measured reasons". They are NOT a claim
#     that a hit occurred, NOT a claim that a named player hit the shuttle, and NOT a
#     calibrated probability of anything. There is no contact ground truth in this
#     repository, so contact precision and recall are NOT MEASURED, and the banned-key list
#     below exists to stop a future caller implying otherwise.
#
# THE DELAYED-CONFIRMATION CONTRACT, WHICH IS THE UNUSUAL PART
#     A contact candidate needs frames AFTER the event, and the JSONL is written once per
#     frame and never rewritten. So the record for event frame `e` is emitted on a LATER
#     frame and names `e` explicitly:
#         frame_index             the EVENT frame          <- the true event timing
#         emitted_on_frame_index  where the record landed
#         latency_frames          the difference, bounded and published
#     `frame_index` is therefore deliberately NOT the record's own `frame_index`, and
#     `validate()` enforces that it is never in the future.
CONTACT_STATUSES = ("NONE", "CANDIDATE", "HIGH_EVIDENCE", "AMBIGUOUS", "REJECTED")
# Statuses that assert a candidate was FORMED and may therefore name an event, a racket or a
# score. NONE means no candidate existed on that frame, and it must not pretend otherwise.
CONTACT_EVENT_STATUSES = ("CANDIDATE", "HIGH_EVIDENCE", "AMBIGUOUS", "REJECTED")
# The only statuses a downstream consumer may read as positive evidence. AMBIGUOUS is
# deliberately NOT one of them and deliberately NOT discarded either: it is published as
# itself so a consumer decides, and so the rate stays measurable.
CONTACT_POSITIVE_STATUSES = ("CANDIDATE", "HIGH_EVIDENCE")
CONTACT_ACTIONS = ("observe",)
# Exactly the seven the brief specifies. Each is a float in [0, 1] or null; a term that was
# not computed must be PRESENT AND NULL, because an absent key and a zero are both lies
# about what happened.
CONTACT_EVIDENCE_KEYS = ("proximity", "trajectory_change", "direction_change",
                         "speed_change", "temporal_support", "pose_support",
                         "association_support")
CONTACT_EVIDENCE_PROVENANCE = ("PRESENT", "ABSENT_NOT_MEASURABLE", "NOT_PERMITTED",
                               "LAYER_DISABLED")
CONTACT_OBSERVATION_STATES = ("DETECTED", "NO_DETECTION", "COMPONENT_FAILED", "INVALID",
                              "WITHHELD_UPSTREAM")
CONTACT_PLAYER_EVIDENCE_SOURCES = ("DISABLED", "EXPERIMENTAL_ASSOCIATION")


class _OmitContact:
    __repr__ = lambda self: "CONTACT_OMITTED"       # noqa: E731


CONTACT_OMITTED = _OmitContact()


def _validate_contact_candidate(rec: dict, bad) -> None:
    """
    Enforce the contact-candidate contract. Called only when the key is present.

    THE INVARIANTS THAT MATTER, and what each one prevents:

      1. NO FUTURE EVENT. `frame_index` (the event) must be <= the record's own frame index.
         A candidate that named a frame the pipeline had not reached would be a prediction
         dressed as an observation, and `latency_frames` must equal the difference so the
         delay cannot be misreported.
      2. NONE ASSERTS NOTHING. A NONE record may not name an event, a racket, a player, a
         score or a member frame. "We looked and found nothing" and "we found something and
         will not say what" are different statements.
      3. NO ORPHAN EVENT FIELDS. An event id requires an event frame and vice versa; a score
         requires a status that formed a candidate. A number with nothing to refer to reads
         as a confidence in nothing.
      4. THE RACKET INDEX IS SCOPED. Because the record is emitted on a LATER frame, an
         unscoped within-frame index would resolve against the wrong frame's `rackets`
         array. `index_scope_frame` is mandatory whenever the index is set, and the index is
         deliberately NOT range-checked against the emitting frame.
      5. A PREDICTED PLAYER IS NEVER NAMED. A Kalman prediction is not an observation, so a
         contact candidate must not attribute itself to a box nobody saw.
      6. MISSING EVIDENCE IS NULL AND EXPLAINED. All seven evidence keys must be present;
         every one that is null carries a provenance saying why.
      7. POSE EVIDENCE IS STRUCTURALLY FORBIDDEN. `pose_quality.ALWAYS_RESTRICTED` contains
         `shuttle_contact_determination` and `wrist_trajectory` at EVERY quality level,
         including HIGH, so the already-shipped pose policy forbids exactly the feature this
         layer would want. `pose_support` must be null and its provenance NOT_PERMITTED.
      8. NO CALIBRATION AND NO CONTACT LANGUAGE. `hit`, `contact`, `is_contact`,
         `probability` and `confidence` are banned outright: the score is not calibrated to
         an outcome frequency, and no contact ground truth exists to calibrate it against.
    """
    cc = rec["system"]["contact_candidate"]
    if cc is None:
        return                      # explicit null: the layer failed for this frame
    if not isinstance(cc, dict):
        bad(f"system.contact_candidate must be an object or null, got "
            f"{type(cc).__name__}")
        return

    st = cc.get("status")
    if st not in CONTACT_STATUSES:
        bad(f"contact_candidate.status must be one of {CONTACT_STATUSES}, got {st!r}")
    if not cc.get("policy_version"):
        bad("contact_candidate carries no policy_version")
    if cc.get("action") not in CONTACT_ACTIONS:
        bad(f"contact_candidate.action must be one of {CONTACT_ACTIONS}, got "
            f"{cc.get('action')!r} - no other action is implemented, so accepting one "
            f"would be a promise the code does not keep")
    reasons = cc.get("reasons")
    if not isinstance(reasons, list) or not all(isinstance(r, str) for r in reasons):
        bad("contact_candidate.reasons must be a list of strings")
    elif not reasons:
        bad("contact_candidate publishes no reasons - a status without a reason is an "
            "assertion")

    for banned in ("hit", "contact", "is_contact", "is_hit", "probability", "confidence",
                   "contact_probability", "calibrated_probability"):
        if banned in cc:
            bad(f"contact_candidate must not publish {banned!r} - the score is not a "
                f"calibrated probability and this layer makes no hit claim")

    ev_frame = cc.get("frame_index")
    emitted_on = cc.get("emitted_on_frame_index")
    latency = cc.get("latency_frames")
    event_id = cc.get("event_id")
    score = cc.get("score")
    named = st in CONTACT_EVENT_STATUSES

    # ---- 1. no future event, and the declared latency must be the real one
    if emitted_on is not None:
        if not isinstance(emitted_on, int) or isinstance(emitted_on, bool):
            bad(f"contact_candidate.emitted_on_frame_index must be an int, got "
                f"{emitted_on!r}")
        elif emitted_on != rec["frame_index"]:
            bad(f"contact_candidate.emitted_on_frame_index {emitted_on} is not this "
                f"record's frame_index {rec['frame_index']} - the field names where the "
                f"record landed and cannot name another frame")
    if ev_frame is not None:
        if not isinstance(ev_frame, int) or isinstance(ev_frame, bool) or ev_frame < 0:
            bad(f"contact_candidate.frame_index must be a non-negative int, got "
                f"{ev_frame!r}")
        elif ev_frame > rec["frame_index"]:
            bad(f"contact_candidate names event frame {ev_frame} on record frame "
                f"{rec['frame_index']} - a candidate must never reference a future frame")
        if latency is None:
            bad("contact_candidate names an event frame but publishes no latency_frames")
        elif latency != rec["frame_index"] - ev_frame:
            bad(f"contact_candidate.latency_frames {latency!r} does not equal "
                f"{rec['frame_index']} - {ev_frame} - the delay must not be misreported")
        ts = cc.get("timestamp_s")
        if ts is None or not _finite(ts) or float(ts) < 0:
            bad(f"contact_candidate names an event frame but timestamp_s is {ts!r}")

    # ---- 2 / 3. NONE asserts nothing; an event field never appears alone
    if not named:
        for k in ("event_id", "event_key", "frame_index", "timestamp_s",
                  "latency_frames", "score"):
            if cc.get(k) is not None:
                bad(f"contact_candidate.status is {st} but publishes {k}={cc[k]!r} - "
                    f"NONE means no candidate existed, not that one was found and "
                    f"withheld")
        if cc.get("member_frames"):
            bad(f"contact_candidate.status is {st} but names member frames")
        cr = cc.get("candidate_racket") or {}
        if cr.get("detection_index") is not None or cr.get("bbox") is not None:
            bad(f"contact_candidate.status is {st} but names a racket")
        cp = cc.get("candidate_player") or {}
        if cp.get("track_id") is not None:
            bad(f"contact_candidate.status is {st} but names a player")
    else:
        if event_id is None:
            bad(f"contact_candidate.status is {st} but publishes no event_id - a formed "
                f"candidate must be identifiable")
        if ev_frame is None:
            bad(f"contact_candidate.status is {st} but names no event frame_index")
    if event_id is not None and ev_frame is None:
        bad("contact_candidate publishes an event_id with no event frame_index - the id "
            "refers to nothing")
    if score is not None:
        if not _finite(score) or not 0.0 <= float(score) <= 1.0:
            bad(f"contact_candidate.score must be null or within [0, 1], got {score!r}")
        if ev_frame is None:
            bad("contact_candidate publishes a score with no event frame - an orphan "
                "score refers to nothing")

    mf = cc.get("member_frames")
    if not isinstance(mf, list) or not all(
            isinstance(v, int) and not isinstance(v, bool) for v in mf):
        bad("contact_candidate.member_frames must be a list of ints")
    elif mf:
        if ev_frame is not None and ev_frame not in mf:
            bad(f"contact_candidate event frame {ev_frame} is not among its own member "
                f"frames {mf} - the published event must be one of the frames that formed "
                f"it")
        if any(v > rec["frame_index"] for v in mf):
            bad("contact_candidate.member_frames contains a future frame")

    # ---- 4. the racket index is scoped, and is not range-checked against THIS frame
    cr = cc.get("candidate_racket")
    if not isinstance(cr, dict):
        bad("contact_candidate.candidate_racket must be an object")
    else:
        idx, scope, bb = (cr.get("detection_index"), cr.get("index_scope_frame"),
                          cr.get("bbox"))
        if idx is not None:
            if not isinstance(idx, int) or isinstance(idx, bool) or idx < 0:
                bad(f"candidate_racket.detection_index must be a non-negative int, got "
                    f"{idx!r}")
            if scope is None:
                bad("candidate_racket.detection_index is set but index_scope_frame is "
                    "null - a within-frame index with no frame is unresolvable, and this "
                    "record is emitted on a different frame than the event")
        if scope is not None and (not isinstance(scope, int) or isinstance(scope, bool)
                                  or scope > rec["frame_index"]):
            bad(f"candidate_racket.index_scope_frame must be an int no later than this "
                f"frame, got {scope!r}")
        if bb is not None and (len(bb) != 4 or any(not _finite(v) for v in bb)):
            bad(f"candidate_racket.bbox is not 4 finite numbers: {bb!r}")

    # ---- 5. a PREDICTED player is never named
    cp = cc.get("candidate_player")
    if not isinstance(cp, dict):
        bad("contact_candidate.candidate_player must be an object")
    else:
        if cp.get("provenance") == PREDICTED:
            bad("contact_candidate names a PREDICTED player - a Kalman prediction is not "
                "an observation, so a contact candidate must not attribute itself to a "
                "box nobody saw")
        if cp.get("provenance") not in (None, DETECTED, RECOVERED):
            bad(f"candidate_player.provenance must be null, {DETECTED!r} or "
                f"{RECOVERED!r}, got {cp.get('provenance')!r}")
        src = cp.get("evidence_source")
        if src is not None and src not in CONTACT_PLAYER_EVIDENCE_SOURCES:
            bad(f"candidate_player.evidence_source must be null or one of "
                f"{CONTACT_PLAYER_EVIDENCE_SOURCES}, got {src!r}")
        if cp.get("track_id") is not None and src != "EXPERIMENTAL_ASSOCIATION":
            bad("contact_candidate names a player track without declaring the evidence "
                "as EXPERIMENTAL_ASSOCIATION - the association layer is not promoted and "
                "its provenance must travel with the claim")

    # ---- 6 / 7. every evidence term present, every null explained, pose never used
    ev = cc.get("evidence")
    pv = cc.get("evidence_provenance")
    if not isinstance(ev, dict) or not isinstance(pv, dict):
        bad("contact_candidate.evidence and .evidence_provenance must both be objects")
        return
    for name, block, allowed in (("evidence", ev, None),
                                 ("evidence_provenance", pv, None)):
        unknown = set(block) - set(CONTACT_EVIDENCE_KEYS)
        if unknown:
            bad(f"contact_candidate.{name} has unknown key(s) {sorted(unknown)}")
    for k in CONTACT_EVIDENCE_KEYS:
        if k not in ev:
            bad(f"contact_candidate.evidence is missing {k!r} - a term that was not "
                f"computed must be present and null, not absent")
        if k not in pv:
            bad(f"contact_candidate.evidence_provenance is missing {k!r} - a null with no "
                f"explanation cannot be told apart from a bug")
        elif pv[k] not in CONTACT_EVIDENCE_PROVENANCE:
            bad(f"contact_candidate.evidence_provenance.{k} must be one of "
                f"{CONTACT_EVIDENCE_PROVENANCE}, got {pv[k]!r}")
        v = ev.get(k)
        if v is None:
            if k in pv and pv[k] == "PRESENT":
                bad(f"contact_candidate.evidence.{k} is null but its provenance says "
                    f"PRESENT")
            continue
        if not _finite(v) or not 0.0 <= float(v) <= 1.0:
            bad(f"contact_candidate.evidence.{k} must be null or within [0, 1], got {v!r}")
        elif pv.get(k) != "PRESENT":
            bad(f"contact_candidate.evidence.{k} carries a value but its provenance is "
                f"{pv.get(k)!r}")
    if ev.get("pose_support") is not None:
        bad("contact_candidate.evidence.pose_support must be null - the pose quality gate "
            "restricts shuttle_contact_determination and wrist_trajectory at EVERY "
            "quality level, so no pose evidence is permitted for this layer")
    if pv.get("pose_support") != "NOT_PERMITTED":
        bad(f"contact_candidate.evidence_provenance.pose_support must be NOT_PERMITTED, "
            f"got {pv.get('pose_support')!r} - the restriction is structural, not a "
            f"per-frame measurement outcome")

    # ---- the window census: every state legal, no future frame, nothing non-finite
    win = cc.get("shuttle_track_window")
    if not isinstance(win, dict) or not isinstance(win.get("frames"), list):
        bad("contact_candidate.shuttle_track_window must be an object with a frames list")
    else:
        for fr in win["frames"]:
            if not isinstance(fr, dict):
                bad("shuttle_track_window.frames entries must be objects")
                continue
            if fr.get("state") not in CONTACT_OBSERVATION_STATES:
                bad(f"shuttle_track_window frame state must be one of "
                    f"{CONTACT_OBSERVATION_STATES}, got {fr.get('state')!r}")
            fi = fr.get("frame_index")
            if not isinstance(fi, int) or isinstance(fi, bool) or fi > rec["frame_index"]:
                bad(f"shuttle_track_window frame_index {fi!r} is not an int at or before "
                    f"this record's frame {rec['frame_index']}")
            b = fr.get("bbox")
            if b is not None and (len(b) != 4 or any(not _finite(v) for v in b)):
                bad(f"shuttle_track_window bbox is not 4 finite numbers: {b!r}")
            if fr.get("bbox") is None and fr.get("state") == "DETECTED":
                bad("a DETECTED window frame carries no bbox")
            if fr.get("bbox") is not None and fr.get("state") != "DETECTED":
                bad(f"a {fr.get('state')} window frame carries a bbox - only DETECTED "
                    f"means a real observation exists")

    raw = cc.get("evidence_raw")
    if not isinstance(raw, dict):
        bad("contact_candidate.evidence_raw must be an object")
    else:
        for k, v in raw.items():
            if v is not None and isinstance(v, float) and not _finite(v):
                bad(f"contact_candidate.evidence_raw.{k} is non-finite ({v!r})")


# ---------------------------------------------- temporal contact event segmentation
# ADDITIVE, schema-compatible. The segmented event record goes under `system.contact_event`
# and the key is present ONLY when the layer is enabled, so a disabled run is field-for-field
# identical to one made before the layer existed. Same home and same reasoning as
# `shuttle_temporal`, `shuttle_validity`, `player_racket_shuttle_association` and
# `contact_candidate`: the record's top-level key set is asserted by an existing test.
#
# WHAT A SEGMENTED EVENT MEANS, AND WHAT IT CANNOT MEAN
#     It means "these frame-level contact OBSERVATIONS belong to one temporal incident, which
#     started here, peaked here and ended here". It is NOT a confirmed shuttle-racket contact.
#     The upstream layer's evidence boundary is CONTACT_CLASSIFICATION = NOT_MEASURED, and
#     grouping unlabelled observations more tidily creates no evidence about correctness.
#
#     Two invariants below turn that boundary into a schema rule rather than a convention:
#       * a status of CONTACT_EVENT_CANDIDATE is REFUSED when the event contains any rejected
#         observation - so contradictory evidence can never be hidden by aggregation;
#       * every emitted event must carry the standing no-ground-truth reason code.
CONTACT_EVENT_STATUSES_PUBLISHED = ("NONE", "CONTACT_EVENT_CANDIDATE",
                                    "CONTACT_EVENT_AMBIGUOUS", "CONTACT_EVENT_REJECTED")
# Statuses that describe an actual segmented event and may therefore carry boundaries.
CONTACT_EVENT_EMITTED_STATUSES = ("CONTACT_EVENT_CANDIDATE", "CONTACT_EVENT_AMBIGUOUS",
                                  "CONTACT_EVENT_REJECTED")
# The only status a consumer may read as positive evidence - and even that is a CANDIDATE.
CONTACT_EVENT_USABLE_STATUSES = ("CONTACT_EVENT_CANDIDATE",)
CONTACT_EVENT_ACTIONS = ("observe",)
CONTACT_EVENT_LIFECYCLE_STATES = ("NO_ACTIVE_EVENT", "OPEN", "ACCUMULATING", "CLOSED")
CONTACT_EVENT_EVIDENCE_KEYS = ("candidate_count", "high_evidence_count", "ambiguous_count",
                               "rejected_count", "peak_gap_over_racket_diagonal",
                               "peak_score", "peak_temporal_support",
                               "max_observation_gap_frames", "max_observation_gap_seconds")
# The upstream frame-level vocabulary this layer is allowed to have consumed. Kept here so a
# drift between the two components fails at the boundary rather than downstream.
CONTACT_EVENT_SOURCE_STATUSES = ("NONE", "CANDIDATE", "HIGH_EVIDENCE", "AMBIGUOUS",
                                 "REJECTED")
CONTACT_EVENT_POSITIVE_SOURCE_STATUSES = ("CANDIDATE", "HIGH_EVIDENCE")
# The standing evidence boundary. Every emitted event must carry it.
CONTACT_EVENT_NO_GROUND_TRUTH_REASON = ("SEGMENTATION_ONLY_NO_CONTACT_GROUND_TRUTH_EXISTS_"
                                        "SO_THIS_IS_NOT_A_CONFIRMED_CONTACT")
# Words that must never appear as keys. The first four are the exact terms the brief forbids;
# the rest are the calibration language already banned elsewhere in this schema.
CONTACT_EVENT_BANNED_KEYS = ("confirmed_contact", "true_contact", "hit_confirmed",
                             "shot_confirmed", "confirmed", "hit", "contact", "is_contact",
                             "is_hit", "shot", "probability", "confidence",
                             "contact_probability", "calibrated_probability")


def _validate_contact_event(rec: dict, bad) -> None:
    """
    Enforce the contact-event contract. Called only when the key is present.

    THE INVARIANTS THAT MATTER, and what each one prevents:

      1. NO CONFIRMED-CONTACT LANGUAGE, AT ALL. `confirmed_contact`, `true_contact`,
         `hit_confirmed` and `shot_confirmed` are refused as keys, and so is the calibration
         vocabulary. No contact ground truth exists, so a field name asserting one would be a
         claim with nothing behind it.
      2. A CANDIDATE EVENT MAY NOT CONTAIN A REJECTED OBSERVATION. This is the anti-status-
         hiding rule, and it is enforced HERE and not only in the component: the upstream
         de-duplication takes `max` over a status rank, which lets a CANDIDATE observation
         outvote the racket-head confounder verdict in the same group. A future caller must
         not be able to reintroduce that by writing a record directly.
      3. EVERY EMITTED EVENT CARRIES THE NO-GROUND-TRUTH REASON. A consumer reading one record
         in isolation still learns this is a segmentation result.
      4. NO FUTURE FRAME, AND ORDERED BOUNDARIES. start <= peak <= end, all at or before the
         record's own frame, and the declared latency must equal the real difference.
      5. THE PEAK IS ONE OF THE EVENT'S OWN OBSERVATIONS. A peak outside the source frames
         would attach the event's timing to evidence the event is not made of.
      6. THE COUNTS MUST ADD UP. candidate + high_evidence + ambiguous + rejected ==
         support_count == len(source frames). A count that disagreed with the provenance
         would let evidence disappear between the two.
      7. NONE ASSERTS NOTHING. No id, no boundary, no support, no provenance frames.
      8. NO NaN, NO INFINITY, and a non-negative duration.
    """
    ce = rec["system"]["contact_event"]
    if ce is None:
        return                      # explicit null: the layer failed for this frame
    if not isinstance(ce, dict):
        bad(f"system.contact_event must be an object or null, got {type(ce).__name__}")
        return

    for banned in CONTACT_EVENT_BANNED_KEYS:
        if banned in ce:
            bad(f"contact_event must not publish {banned!r} - this layer segments contact "
                f"CANDIDATES and no contact ground truth exists, so no confirmed-contact or "
                f"calibrated field may be published")

    st = ce.get("status")
    if st not in CONTACT_EVENT_STATUSES_PUBLISHED:
        bad(f"contact_event.status must be one of {CONTACT_EVENT_STATUSES_PUBLISHED}, got "
            f"{st!r}")
    if ce.get("action") not in CONTACT_EVENT_ACTIONS:
        bad(f"contact_event.action must be one of {CONTACT_EVENT_ACTIONS}, got "
            f"{ce.get('action')!r} - no other action is implemented")
    if not ce.get("policy_version"):
        bad("contact_event carries no policy_version")
    if ce.get("lifecycle") not in CONTACT_EVENT_LIFECYCLE_STATES:
        bad(f"contact_event.lifecycle must be one of {CONTACT_EVENT_LIFECYCLE_STATES}, got "
            f"{ce.get('lifecycle')!r}")
    reasons = ce.get("reasons")
    if not isinstance(reasons, list) or not all(isinstance(r, str) for r in reasons):
        bad("contact_event.reasons must be a list of strings")
        return
    if not reasons:
        bad("contact_event publishes no reasons - a status without a reason is an assertion")

    emitted = st in CONTACT_EVENT_EMITTED_STATUSES
    start, peak, end = ce.get("start_frame"), ce.get("peak_frame"), ce.get("end_frame")
    support = ce.get("support_count")
    prov = ce.get("provenance") or {}
    frames = prov.get("source_observation_frames")
    statuses = prov.get("source_observation_statuses")

    # ---- 7. NONE asserts nothing
    if not emitted:
        for k in ("event_id", "event_key", "start_frame", "peak_frame", "end_frame",
                  "start_timestamp_s", "peak_timestamp_s", "end_timestamp_s",
                  "duration_frames", "duration_seconds", "support_count",
                  "latency_frames"):
            if ce.get(k) is not None:
                bad(f"contact_event.status is {st} but publishes {k}={ce[k]!r} - NONE means "
                    f"no event was segmented, not that one was found and withheld")
        if frames:
            bad(f"contact_event.status is {st} but names source observation frames")
        return

    # ---- 3. the standing evidence boundary
    if CONTACT_EVENT_NO_GROUND_TRUTH_REASON not in reasons:
        bad("an emitted contact_event does not carry the no-contact-ground-truth reason "
            "code - every event must say, in its own record, that it is a segmentation "
            "result and not a confirmed contact")

    if ce.get("event_id") is None:
        bad(f"contact_event.status is {st} but publishes no event_id")
    elif not (isinstance(ce["event_id"], str) and ce["event_id"].startswith("ce_")):
        bad(f"contact_event.event_id must be a 'ce_' scoped id, got {ce['event_id']!r} - the "
            f"upstream contact layer mints 'ct_' ids for a DIFFERENT partition of the same "
            f"observations and the two must not be joinable by id")

    # ---- 4. ordered boundaries, no future frame, honest latency
    for name, v in (("start_frame", start), ("peak_frame", peak), ("end_frame", end)):
        if not isinstance(v, int) or isinstance(v, bool) or v < 0:
            bad(f"contact_event.{name} must be a non-negative int, got {v!r}")
            return
        if v > rec["frame_index"]:
            bad(f"contact_event.{name} is {v} on record frame {rec['frame_index']} - an "
                f"event must never reference a future frame")
    if not (start <= peak <= end):
        bad(f"contact_event boundaries are not ordered: start {start} <= peak {peak} <= end "
            f"{end} is false")
    dur_f = ce.get("duration_frames")
    if dur_f != (end - start + 1):
        bad(f"contact_event.duration_frames {dur_f!r} != end - start + 1 "
            f"({end - start + 1})")
    dur_s = ce.get("duration_seconds")
    if dur_s is None or not _finite(dur_s) or float(dur_s) < 0:
        bad(f"contact_event.duration_seconds must be finite and >= 0, got {dur_s!r}")
    for name in ("start_timestamp_s", "peak_timestamp_s", "end_timestamp_s"):
        v = ce.get(name)
        if v is None or not _finite(v) or float(v) < 0:
            bad(f"contact_event.{name} must be finite and >= 0, got {v!r}")
    emitted_on = ce.get("emitted_on_frame_index")
    if emitted_on is not None:
        if emitted_on != rec["frame_index"]:
            bad(f"contact_event.emitted_on_frame_index {emitted_on} is not this record's "
                f"frame_index {rec['frame_index']}")
        if ce.get("latency_frames") != rec["frame_index"] - peak:
            bad(f"contact_event.latency_frames {ce.get('latency_frames')!r} does not equal "
                f"{rec['frame_index']} - {peak}")
    ul = ce.get("upstream_latency_frames")
    if ul is not None and (not isinstance(ul, int) or isinstance(ul, bool) or ul < 0):
        bad(f"contact_event.upstream_latency_frames must be a non-negative int, got {ul!r}")

    # ---- 5 / 6. provenance and the counts
    if not isinstance(frames, list) or not all(
            isinstance(v, int) and not isinstance(v, bool) for v in frames):
        bad("contact_event.provenance.source_observation_frames must be a list of ints")
        return
    if not isinstance(statuses, list) or len(statuses) != len(frames):
        bad("contact_event.provenance.source_observation_statuses must be a list the same "
            "length as source_observation_frames")
        return
    unknown = set(statuses) - set(CONTACT_EVENT_SOURCE_STATUSES)
    if unknown:
        bad(f"contact_event provenance contains source status(es) outside the upstream "
            f"vocabulary: {sorted(unknown)}")
    if frames != sorted(frames) or len(set(frames)) != len(frames):
        bad("contact_event.provenance.source_observation_frames must be strictly increasing "
            "- a duplicate or out-of-order source frame means the event was assembled from a "
            "corrupted sequence")
    if frames and (frames[0] != start or frames[-1] != end):
        bad(f"contact_event boundaries {start}..{end} disagree with their own source frames "
            f"{frames[0]}..{frames[-1]}")
    if peak not in frames:
        bad(f"contact_event.peak_frame {peak} is not one of its own source observation "
            f"frames - the event's timing must rest on evidence the event is made of")
    if any(v > rec["frame_index"] for v in frames):
        bad("contact_event.provenance.source_observation_frames contains a future frame")
    if support != len(frames):
        bad(f"contact_event.support_count {support!r} != {len(frames)} source observations")
    if prov.get("segmentation_policy_version") != ce.get("policy_version"):
        bad("contact_event.provenance.segmentation_policy_version disagrees with "
            "contact_event.policy_version")
    if prov.get("contact_classification") != "NOT_MEASURED":
        bad("contact_event.provenance.contact_classification must be NOT_MEASURED - no "
            "shuttle-contact ground truth exists in this repository")

    ev = ce.get("evidence")
    if not isinstance(ev, dict):
        bad("contact_event.evidence must be an object")
        return
    unknown = set(ev) - set(CONTACT_EVENT_EVIDENCE_KEYS)
    if unknown:
        bad(f"contact_event.evidence has unknown key(s) {sorted(unknown)}")
    for k in CONTACT_EVENT_EVIDENCE_KEYS:
        if k not in ev:
            bad(f"contact_event.evidence is missing {k!r} - a component that was not "
                f"computed must be present and null, not absent")
        v = ev.get(k)
        if v is not None and not _finite(v):
            bad(f"contact_event.evidence.{k} is not finite: {v!r}")
    counts = [ev.get(k) for k in ("candidate_count", "high_evidence_count",
                                  "ambiguous_count", "rejected_count")]
    if all(isinstance(c, int) and not isinstance(c, bool) and c >= 0 for c in counts):
        if sum(counts) != support:
            bad(f"contact_event evidence counts sum to {sum(counts)} but support_count is "
                f"{support} - evidence must not disappear between the counts and the "
                f"provenance")
        by_status = {s: statuses.count(s) for s in CONTACT_EVENT_SOURCE_STATUSES}
        if (ev["candidate_count"] != by_status["CANDIDATE"]
                or ev["high_evidence_count"] != by_status["HIGH_EVIDENCE"]
                or ev["ambiguous_count"] != by_status["AMBIGUOUS"]
                or ev["rejected_count"] != by_status["REJECTED"]):
            bad("contact_event evidence counts disagree with "
                "provenance.source_observation_statuses")
    else:
        bad("contact_event.evidence counts must be non-negative ints on an emitted event")

    # ---- 2. THE ANTI-STATUS-HIDING RULE
    n_rej = ev.get("rejected_count") or 0
    n_pos = (ev.get("candidate_count") or 0) + (ev.get("high_evidence_count") or 0)
    if st == "CONTACT_EVENT_CANDIDATE" and n_rej > 0:
        bad(f"contact_event is CONTACT_EVENT_CANDIDATE while containing {n_rej} REJECTED "
            f"observation(s). Contradictory evidence must DEMOTE the event to "
            f"CONTACT_EVENT_AMBIGUOUS, never be outvoted - a REJECTED observation is the "
            f"racket-head confounder verdict, which is the most important negative signal "
            f"this pipeline has")
    if st == "CONTACT_EVENT_REJECTED" and n_pos > 0:
        bad(f"contact_event is CONTACT_EVENT_REJECTED while containing {n_pos} positive "
            f"observation(s) - a rejection must not erase supporting evidence either")


def make_frame_record(video_id: str, frame_index: int, timestamp_seconds: float,
                      court: dict, players: List[dict], rackets: List[dict],
                      shuttle: Optional[dict], diagnostics: Dict[str, str],
                      shot: Optional[dict] = None) -> dict:
    """Assemble one frame. Call validate() before serialising."""
    return {
        "schema_version": SCHEMA_VERSION,
        "video_id": video_id,
        "frame_index": int(frame_index),
        "timestamp_seconds": round(float(timestamp_seconds), 4),
        "court": court,
        "players": players,
        "rackets": rackets,
        # explicit null rather than an empty list: there is at most one shuttle
        "shuttle": shuttle,
        "shot": shot or {"shot_id": 0, "is_boundary": False, "is_dissolve": False},
        "system": {
            "court_valid": bool(court["valid"]),
            "geometry_available": bool(
                court["valid"] and court["homography_image_to_court"] is not None),
        },
        "diagnostics": diagnostics,
    }


# ------------------------------------------------------------------------- validation
def _validate_keypoints(kps, tid, bad) -> None:
    if not isinstance(kps, list) or len(kps) != POSE_N_KEYPOINTS:
        bad(f"player {tid} pose must carry exactly {POSE_N_KEYPOINTS} keypoints, got "
            f"{len(kps) if isinstance(kps, list) else type(kps).__name__}")
    for j, k in enumerate(kps):
        if not isinstance(k, dict):
            bad(f"player {tid} keypoint {j} is not an object")
        for f in ("x", "y", "confidence"):
            if f not in k:
                bad(f"player {tid} keypoint {j} missing {f!r}")
            if not _finite(k[f]):
                bad(f"player {tid} keypoint {j} {f} is not finite: {k[f]!r}")


def _validate_quality(q, tid, status, bad) -> None:
    """The quality block. Two of these checks are load-bearing policy, not hygiene."""
    if not isinstance(q, dict):
        bad(f"player {tid} pose.quality must be an object, got {type(q).__name__}")
    if q.get("court_distance") not in POSE_COURT_DISTANCES:
        bad(f"player {tid} pose.quality.court_distance must be one of "
            f"{POSE_COURT_DISTANCES}, got {q.get('court_distance')!r} - near/far is "
            f"published only from a validated homography and is otherwise UNKNOWN")
    # POLICY, ENFORCED AT THE BOUNDARY. ~13.5% of persons are whole-person left/right
    # mirrored and pose confidence does not separate them (0.883 vs 0.895 measured), so
    # there is no validated basis on which this could ever be true. A future module that
    # tried to set it would fail here rather than quietly licensing racket-hand analytics.
    if q.get("left_right_reliable") is not False:
        bad(f"player {tid} pose.quality.left_right_reliable must be false - no validated "
            f"method establishes physical sides from this model")
    if q.get("occlusion_measured") is not False:
        bad(f"player {tid} pose.quality.occlusion_measured must be false - every "
            f"ground-truth visibility flag in the evaluation corpus is v=2, so occlusion "
            f"correctness has never been measured")
    for key in ("reliable_features", "restricted_features", "reasons"):
        v = q.get(key)
        if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
            bad(f"player {tid} pose.quality.{key} must be a list of strings")
    if status not in POSE_GRADED_STATUSES and q.get("reliable_features"):
        bad(f"player {tid} pose.status is {status} but quality.reliable_features is "
            f"non-empty - a pose that was not graded permits nothing")
    for key in ("overall_score", "mean_keypoint_confidence",
                "median_keypoint_confidence", "minimum_keypoint_confidence",
                "critical_lower_body_confidence", "wrist_confidence"):
        v = q.get(key)
        if v is not None and not _finite(v):
            bad(f"player {tid} pose.quality.{key} is not finite: {v!r}")
    if q.get("geometry_valid") not in (True, False, None):
        bad(f"player {tid} pose.quality.geometry_valid must be true, false or null")


def _validate_pose(p: dict, tid, bad) -> None:
    """
    Enforce the pose contract. Called only when the `pose` key is present.

    THE INVARIANT THAT MATTERS: a Kalman-predicted player must never carry KEYPOINTS. The
    detector did not see that person on this frame, so seventeen coordinates with
    confidences would be evidence of an observation that never happened. This is
    checked here, at the serialisation boundary, and not only where pose is produced -
    a config change or a future caller must not be able to route around it.

    Two shapes are accepted, and which one is in force is decided by the presence of
    `status`:

        LEGACY (quality gate off)  null, or {keypoints, model, source}
        GATED  (quality gate on)   always an object, with `status`, `attempted`,
                                   `quality`, and `keypoints` that MAY be null

    The gated form was widened from "a predicted player must have pose null" to "a
    predicted player must have no keypoints", because under the gate a predicted player
    carries an explicit NOT_ATTEMPTED record instead of a bare null. The thing being
    prevented - fabricated observations - is unchanged, and a keypoint-bearing pose on a
    prediction is still rejected.
    """
    pose = p["pose"]
    if pose is None:
        return
    if not isinstance(pose, dict):
        bad(f"player {tid} pose must be an object or null, got {type(pose).__name__}")

    if "status" not in pose:                                    # ---- LEGACY shape
        if p["provenance"] == PREDICTED:
            bad(f"player {tid} is a Kalman prediction but carries a pose - a predicted "
                f"box is not an observation and must never produce keypoints")
        if pose.get("source") not in POSE_SOURCES:
            bad(f"player {tid} pose.source must be one of {POSE_SOURCES}, got "
                f"{pose.get('source')!r} - a reused or interpolated pose may not be "
                f"published as a measurement")
        if not isinstance(pose.get("model"), str) or not pose["model"]:
            bad(f"player {tid} pose.model must be a non-empty string")
        _validate_keypoints(pose.get("keypoints"), tid, bad)
        return

    # ------------------------------------------------------------------ GATED shape
    status = pose["status"]
    if status not in POSE_STATUSES:
        bad(f"player {tid} pose.status must be one of {POSE_STATUSES}, got {status!r}")
    if not isinstance(pose.get("attempted"), bool):
        bad(f"player {tid} pose.attempted must be a bool")
    if status == POSE_STATUS_NOT_ATTEMPTED and pose["attempted"]:
        bad(f"player {tid} pose.status is NOT_ATTEMPTED but attempted is true")
    if status in POSE_GRADED_STATUSES and not pose["attempted"]:
        bad(f"player {tid} pose.status is {status} but attempted is false - a graded "
            f"pose is by definition one that was attempted")

    kps = pose.get("keypoints")
    if kps is None:
        # No skeleton: nothing may claim to be a measurement of one.
        if pose.get("source") is not None:
            bad(f"player {tid} pose has no keypoints but declares source "
                f"{pose.get('source')!r}")
        if status in (POSE_STATUS_HIGH, POSE_STATUS_MEDIUM):
            bad(f"player {tid} pose.status is {status} with no keypoints - only LOW may "
                f"withhold a graded skeleton, and only when the output policy says so")
    else:
        if p["provenance"] == PREDICTED:
            bad(f"player {tid} is a Kalman prediction but carries pose keypoints - a "
                f"predicted box is not an observation")
        if status not in POSE_GRADED_STATUSES:
            bad(f"player {tid} pose.status is {status} but keypoints are present - "
                f"MISSING and NOT_ATTEMPTED mean there is no skeleton")
        if pose.get("source") not in POSE_SOURCES:
            bad(f"player {tid} pose.source must be one of {POSE_SOURCES}, got "
                f"{pose.get('source')!r} - a reused or interpolated pose may not be "
                f"published as a measurement")
        if not isinstance(pose.get("model"), str) or not pose["model"]:
            bad(f"player {tid} pose.model must be a non-empty string")
        _validate_keypoints(kps, tid, bad)

    if "quality" in pose:
        _validate_quality(pose["quality"], tid, status, bad)


def _validate_association(p: dict, tid, bad, n_rackets: int) -> None:
    """
    Enforce the racket-association contract. Called only when the key is present.

    THE INVARIANTS THAT MATTER
      1. A status of ASSOCIATED must carry BOTH a racket id and a score. A score may
         appear on any other status ONLY alongside a racket id - a REJECTED record
         legitimately reports the score it achieved against a NAMED racket, because that
         number is the evidence for the rejection ("scored 0.72 against a 0.86 bar").
         What is forbidden is an ORPHAN score: a number with no racket it refers to, which
         a consumer could read as a confidence in nothing. AMBIGUOUS carries no score by
         construction - the point of that status is that no single score decided.
      2. `racket_detection_id` must index THIS frame's `rackets` array. It is a
         within-frame index, not a persistent id, and an out-of-range value would point a
         consumer at a different racket than the one the decision was made about.
      3. The score is bounded and finite, and is never called a confidence or a
         probability - nothing has been calibrated to an outcome frequency.
    """
    ra = p["racket_association"]
    if ra is None:
        return                        # an explicit null: the layer failed for this frame
    if not isinstance(ra, dict):
        bad(f"player {tid} racket_association must be an object or null, got "
            f"{type(ra).__name__}")
        return
    st = ra.get("status")
    if st not in ASSOCIATION_STATUSES:
        bad(f"player {tid} racket_association.status must be one of "
            f"{ASSOCIATION_STATUSES}, got {st!r}")
    rid, score = ra.get("racket_detection_id"), ra.get("association_score")
    if st == "ASSOCIATED":
        if rid is None:
            bad(f"player {tid} is ASSOCIATED but carries no racket_detection_id")
        if score is None:
            bad(f"player {tid} is ASSOCIATED but carries no association_score")
    elif st == "AMBIGUOUS" and score is not None:
        bad(f"player {tid} is AMBIGUOUS but publishes an association_score - the status "
            f"means no single score decided")
    elif score is not None and rid is None:
        bad(f"player {tid} publishes an association_score with no racket_detection_id - "
            f"an orphan score refers to nothing")
    if rid is not None:
        if not isinstance(rid, int) or isinstance(rid, bool):
            bad(f"player {tid} racket_detection_id must be an int, got {rid!r}")
        elif rid < 0 or rid >= n_rackets:
            bad(f"player {tid} racket_detection_id {rid} is outside this frame's "
                f"{n_rackets} racket detections - it is a within-frame index")
    if score is not None and (not _finite(score) or not 0.0 <= float(score) <= 1.0):
        bad(f"player {tid} association_score must be null or within [0, 1], got {score!r}")
    if "association_confidence" in ra or "probability" in ra:
        bad(f"player {tid} publishes a calibrated-sounding association field - the score "
            f"is NOT calibrated to a probability and must stay 'association_score'")
    if not ra.get("reason"):
        bad(f"player {tid} racket_association carries no reason")
    ev = ra.get("evidence")
    if not isinstance(ev, dict):
        bad(f"player {tid} racket_association.evidence must be an object")
        return
    unknown = set(ev) - set(ASSOCIATION_EVIDENCE_KEYS)
    if unknown:
        bad(f"player {tid} racket_association.evidence has unknown key(s) "
            f"{sorted(unknown)}")
    for k in ASSOCIATION_EVIDENCE_KEYS:
        if k not in ev:
            bad(f"player {tid} racket_association.evidence is missing {k!r} - a "
                f"component that was not computed must be present and null")


def _validate_shuttle_association(rec: dict, bad) -> None:
    """
    Enforce the player-racket-shuttle contract. Called only when the key is present.

    THE FIVE INVARIANTS THAT MATTER, and what each one prevents:

      1. NO STALE CARRY-FORWARD. A frame with `shuttle: null` may not name a pair. This is
         the boundary check for the rule that no shuttle is ever carried from an earlier
         frame or synthesised - if it were, the association would outlive the observation
         that justified it and nothing downstream could tell.
      2. THE NAMED PLAYER MUST BE A REAL, ELIGIBLE PLAYER ON THIS FRAME. Checked by
         looking the track up in `players`: it must exist, must not be a Kalman PREDICTION,
         and must itself carry `racket_association.status == "ASSOCIATED"`. This is
         enforced HERE and not only where the decision is made, so no future caller and no
         config change can route around it.
      3. NO ORPHAN SCORE. A score is publishable only alongside the pair it refers to. A
         number with nothing to refer to reads as a confidence in nothing.
      4. AMBIGUOUS MUST PRESERVE WHY. The runner-up score and the margin are the evidence
         that the candidates did not separate; without them the status is an assertion.
      5. NONE MUST NOT PRETEND. A NONE record carries no ids, no score and no evidence
         values - it means no candidate existed, not that one was weighed and lost.
    """
    sa = rec["system"]["player_racket_shuttle_association"]
    if sa is None:
        return                      # explicit null: the layer failed for this frame
    if not isinstance(sa, dict):
        bad(f"system.player_racket_shuttle_association must be an object or null, got "
            f"{type(sa).__name__}")
        return
    st = sa.get("status")
    if st not in SHUTTLE_ASSOCIATION_STATUSES:
        bad(f"player_racket_shuttle_association.status must be one of "
            f"{SHUTTLE_ASSOCIATION_STATUSES}, got {st!r}")
    if not sa.get("reason"):
        bad("player_racket_shuttle_association carries no reason")
    tid = sa.get("associated_local_track_id")
    rid = sa.get("associated_racket_id")
    score = sa.get("score")

    named = st in SHUTTLE_ASSOCIATION_NAMED_STATUSES
    if st == "ASSOCIATED":
        if tid is None:
            bad("player_racket_shuttle_association is ASSOCIATED but names no "
                "associated_local_track_id")
        if rid is None:
            bad("player_racket_shuttle_association is ASSOCIATED but names no "
                "associated_racket_id")
        if score is None:
            bad("player_racket_shuttle_association is ASSOCIATED but publishes no score")
    if not named and (tid is not None or rid is not None):
        bad(f"player_racket_shuttle_association.status is {st} but still names a pair "
            f"(track {tid!r}, racket {rid!r}) - only "
            f"{SHUTTLE_ASSOCIATION_NAMED_STATUSES} may name one")
    if score is not None and (tid is None or rid is None):
        bad("player_racket_shuttle_association publishes a score with no associated pair "
            "- an orphan score refers to nothing")
    if score is not None and (not _finite(score) or not 0.0 <= float(score) <= 1.0):
        bad(f"player_racket_shuttle_association.score must be null or within [0, 1], got "
            f"{score!r}")
    for banned in ("confidence", "association_confidence", "probability", "hit",
                   "contact"):
        if banned in sa:
            bad(f"player_racket_shuttle_association publishes {banned!r} - this layer "
                f"makes no calibrated and no physical-contact claim; the value is an "
                f"uncalibrated 'score' and nothing else")

    # ---- 1. no stale carry-forward
    if rec.get("shuttle") is None and (named or tid is not None or rid is not None):
        bad(f"player_racket_shuttle_association.status is {st} on a frame with no "
            f"shuttle - an association may never outlive the detection that justified it")
    if rec.get("shuttle") is None and st not in ("NONE", "NOT_EVALUATED"):
        bad(f"player_racket_shuttle_association.status is {st} but this frame has no "
            f"shuttle; only NONE and NOT_EVALUATED are reachable without one")

    # ---- 2. the named pair must exist, be observed, and be upstream-ASSOCIATED
    if rid is not None:
        n_rk = len(rec.get("rackets") or [])
        if not isinstance(rid, int) or isinstance(rid, bool):
            bad(f"associated_racket_id must be an int, got {rid!r}")
        elif rid < 0 or rid >= n_rk:
            bad(f"associated_racket_id {rid} is outside this frame's {n_rk} racket "
                f"detections - it is a within-frame index")
    if tid is not None:
        match = [p for p in rec.get("players") or []
                 if p.get("local_track_id") == tid]
        if not match:
            bad(f"associated_local_track_id {tid} is not a player on this frame")
        else:
            p = match[0]
            if p["provenance"] == PREDICTED:
                bad(f"player_racket_shuttle_association names track {tid}, which is a "
                    f"Kalman PREDICTION - the detector did not see that player on this "
                    f"frame, so no shuttle may be associated with them")
            ra = p.get("racket_association")
            if not isinstance(ra, dict) or ra.get("status") != "ASSOCIATED":
                bad(f"player_racket_shuttle_association names track {tid}, whose "
                    f"racket_association is "
                    f"{(ra or {}).get('status') if isinstance(ra, dict) else 'absent'} - "
                    f"only an ASSOCIATED racket is eligible, and an upstream refusal must "
                    f"not be promoted into a downstream claim")
            if rid is not None and isinstance(ra, dict) \
                    and ra.get("racket_detection_id") != rid:
                bad(f"player_racket_shuttle_association names racket {rid} for track "
                    f"{tid}, but that player's racket_association names "
                    f"{ra.get('racket_detection_id')!r} - this layer must not reassign "
                    f"rackets")

    cc = sa.get("candidate_count")
    if not isinstance(cc, int) or isinstance(cc, bool) or cc < 0:
        bad(f"player_racket_shuttle_association.candidate_count must be a non-negative "
            f"int, got {cc!r}")

    ev = sa.get("evidence")
    if not isinstance(ev, dict):
        bad("player_racket_shuttle_association.evidence must be an object")
        return
    unknown = set(ev) - set(SHUTTLE_ASSOCIATION_EVIDENCE_KEYS)
    if unknown:
        bad(f"player_racket_shuttle_association.evidence has unknown key(s) "
            f"{sorted(unknown)}")
    for k in SHUTTLE_ASSOCIATION_EVIDENCE_KEYS:
        if k not in ev:
            bad(f"player_racket_shuttle_association.evidence is missing {k!r} - a "
                f"component that was not computed must be present and null, not absent")
        v = ev[k]
        if v is None:
            continue
        if not _finite(v):
            bad(f"player_racket_shuttle_association.evidence.{k} is not finite: {v!r}")
        elif k == "score_margin":
            if not (-1.0 <= float(v) <= 1.0):
                bad(f"evidence.score_margin must be within [-1, 1], got {v!r}")
        elif not (0.0 <= float(v) <= 1.0):
            bad(f"player_racket_shuttle_association.evidence.{k} must be null or within "
                f"[0, 1], got {v!r}")

    # ---- 4. AMBIGUOUS keeps the reason it was ambiguous
    if st == "AMBIGUOUS":
        if score is not None:
            bad("player_racket_shuttle_association is AMBIGUOUS but publishes a score - "
                "the status means no single score decided")
        if ev.get("runner_up_score") is None or ev.get("score_margin") is None:
            bad("player_racket_shuttle_association is AMBIGUOUS but publishes no "
                "runner_up_score / score_margin - those ARE the reason for the ambiguity")

    # ---- 5. NONE weighed nothing
    if st == "NONE" and any(ev.get(k) is not None
                            for k in SHUTTLE_ASSOCIATION_EVIDENCE_KEYS):
        bad("player_racket_shuttle_association is NONE but publishes evidence values - "
            "NONE means no candidate existed, not that one was weighed and lost")


def _validate_identity(p: dict, tid, bad) -> None:
    """
    Enforce the identity contract.

    THE TWO INVARIANTS THAT MATTER
      1. `global_player_id` inside the identity block must be null, for the same reason
         the top-level one must: no cross-shot evaluation exists, so a global id would be
         an unmeasured claim. Checked here so a future manager cannot route around it.
      2. Missing evidence is NULL, never zero. A component that was not computed and a
         component that scored 0.0 are different facts, and a schema that accepted a
         silently-zeroed vector would let the distinction evaporate at the boundary.
    """
    ident = p["identity"]
    if ident is None:
        return
    if not isinstance(ident, dict):
        bad(f"player {tid} identity must be an object or null, got "
            f"{type(ident).__name__}")
    sid = ident.get("stable_player_id")
    if sid is not None and (not isinstance(sid, str) or not sid):
        bad(f"player {tid} stable_player_id must be a non-empty string or null")
    if ident.get("global_player_id") is not None:
        bad(f"player {tid} identity.global_player_id must be null - no cross-shot "
            f"identity evaluation exists, so a global id would be an unmeasured claim")
    if ident.get("identity_status") not in IDENTITY_STATES:
        bad(f"player {tid} identity_status must be one of {IDENTITY_STATES}, got "
            f"{ident.get('identity_status')!r}")
    if ident.get("identity_source") not in IDENTITY_SOURCES:
        bad(f"player {tid} identity_source must be one of {IDENTITY_SOURCES}, got "
            f"{ident.get('identity_source')!r}")
    # NEVER named `identity_confidence`: the score is not calibrated to a probability.
    if "identity_confidence" in ident:
        bad(f"player {tid} publishes 'identity_confidence' - the score is NOT calibrated "
            f"to a probability and must be named 'identity_score'")
    sc = ident.get("identity_score")
    if sc is not None and (not _finite(sc) or not (0.0 <= float(sc) <= 1.0)):
        bad(f"player {tid} identity_score must be null or within [0, 1], got {sc!r}")
    ev = ident.get("identity_evidence")
    if not isinstance(ev, dict):
        bad(f"player {tid} identity_evidence must be an object")
    unknown = set(ev) - set(IDENTITY_EVIDENCE_COMPONENTS)
    if unknown:
        bad(f"player {tid} identity_evidence has unknown component(s) {sorted(unknown)}")
    for k in IDENTITY_EVIDENCE_COMPONENTS:
        if k not in ev:
            bad(f"player {tid} identity_evidence is missing {k!r} - a component that was "
                f"not computed must be present and null, not absent")
        v = ev[k]
        if v is None:
            continue
        if not _finite(v) or not (0.0 <= float(v) <= 1.0):
            bad(f"player {tid} identity_evidence.{k} must be null or within [0, 1], "
                f"got {v!r}")
    if sid is None and ident["identity_status"] == "MATCHED":
        bad(f"player {tid} identity_status is MATCHED but carries no stable_player_id")


def validate(rec: dict) -> dict:
    """
    Reject a record that would poison a downstream consumer. Returns the record.

    Checks the invariants that are cheap here and expensive to debug anywhere else.
    """
    def bad(msg):
        raise SchemaError(f"frame {rec.get('frame_index')}: {msg}")

    if rec.get("schema_version") != SCHEMA_VERSION:
        bad(f"schema_version {rec.get('schema_version')!r} != {SCHEMA_VERSION!r}")
    for k in ("video_id", "frame_index", "timestamp_seconds", "court", "players",
              "rackets", "shuttle", "system", "diagnostics"):
        if k not in rec:
            bad(f"missing key {k!r}")
    if not isinstance(rec["frame_index"], int) or rec["frame_index"] < 0:
        bad(f"frame_index must be a non-negative int, got {rec['frame_index']!r}")
    if not _finite(rec["timestamp_seconds"]) or rec["timestamp_seconds"] < 0:
        bad(f"timestamp_seconds must be finite and >= 0, got "
            f"{rec['timestamp_seconds']!r}")

    c = rec["court"]
    if not isinstance(c.get("valid"), bool):
        bad("court.valid must be a bool")
    if c["valid"]:
        if c["homography_image_to_court"] is None:
            bad("court.valid is true but no homography is published")
        H = c["homography_image_to_court"]
        if len(H) != 3 or any(len(r) != 3 for r in H):
            bad("homography must be 3x3")
        if any(not _finite(v) for r in H for v in r):
            bad("homography contains a non-finite value")
    else:
        # a court that did not validate must not publish geometry that looks usable
        if c["homography_image_to_court"] is not None:
            bad("court.valid is false but a homography is published")

    seen = set()
    for p in rec["players"]:
        if p.get("global_player_id") is not None:
            bad("global_player_id must be null - identity continuity is not validated")
        if p["provenance"] not in PROVENANCE:
            bad(f"unknown provenance {p['provenance']!r}")
        tid = p["local_track_id"]
        if tid in seen:
            bad(f"duplicate local_track_id {tid} within one frame")
        seen.add(tid)
        if len(p["bbox"]) != 4 or any(not _finite(v) for v in p["bbox"]):
            bad(f"player {tid} bbox is not 4 finite numbers: {p['bbox']}")
        x1, y1, x2, y2 = p["bbox"]
        if x2 <= x1 or y2 <= y1:
            bad(f"player {tid} bbox is degenerate: {p['bbox']}")
        # THE rule: no court coordinate without a validated court this frame
        if p["court_position"] is not None and not c["valid"]:
            bad(f"player {tid} has a court_position while court.valid is false")
        if p["court_position"] is not None:
            if not (_finite(p["court_position"]["x"]) and _finite(p["court_position"]["y"])):
                bad(f"player {tid} court_position is not finite")
        # provenance/confidence invariant, inherited from the tracker
        if p["provenance"] == PREDICTED and p["confidence"] is not None:
            bad(f"player {tid} is a Kalman prediction but carries a detector confidence")
        if "pose" in p:
            _validate_pose(p, tid, bad)
        if "identity" in p:
            _validate_identity(p, tid, bad)
        if "racket_association" in p:
            _validate_association(p, tid, bad, len(rec.get("rackets") or []))
        # ADDITIVE: dispatched only when the key is present, exactly like the association
        # check above, so a disabled run never reaches it.
        if "player_racket_attribution" in p:
            _validate_player_attribution(p, tid, bad, len(rec.get("rackets") or []))

    for name in ("rackets",):
        for o in rec[name]:
            if len(o["bbox"]) != 4 or any(not _finite(v) for v in o["bbox"]):
                bad(f"{name} bbox is not 4 finite numbers: {o['bbox']}")
            if o["confidence"] is None or not _finite(o["confidence"]):
                bad(f"{name} confidence must be finite")
    if "player_racket_shuttle_association" in (rec.get("system") or {}):
        _validate_shuttle_association(rec, bad)
    # ADDITIVE: present ONLY when the shuttle validity layer is enabled, so a disabled run
    # never reaches this check and its output is unchanged.
    if "shuttle_validity" in (rec.get("system") or {}):
        _validate_shuttle_validity(rec, bad)
    # ADDITIVE: present ONLY when the multi-frame contact layer is enabled, for the same
    # reason - a disabled run never reaches this check.
    if "contact_candidate" in (rec.get("system") or {}):
        _validate_contact_candidate(rec, bad)
    # ADDITIVE: present ONLY when the temporal contact event segmentation layer is enabled,
    # for the same reason - a disabled run never reaches this check.
    if "contact_event" in (rec.get("system") or {}):
        _validate_contact_event(rec, bad)
    # ADDITIVE, same discipline: present only when the layer is enabled.
    if "contact_event_attribution" in (rec.get("system") or {}):
        _validate_contact_event_attribution(rec, bad)
    # ADDITIVE, same discipline: present only when the layer is enabled, so a disabled run
    # never reaches this check and is field-for-field identical to one made before the
    # layer existed.
    if "shot_features" in (rec.get("system") or {}):
        _validate_shot_features(rec, bad)
    # ADDITIVE, same discipline: present only when the layer is enabled, which in this
    # build requires the research harness flag. A production run never reaches this check.
    if "shot_classification" in (rec.get("system") or {}):
        _validate_shot_classification(rec, bad)
    # ADDITIVE, same discipline: present only when the layer is enabled, so a disabled run
    # never reaches this check and is field-for-field identical to one made before the
    # layer existed.
    if "rally" in (rec.get("system") or {}):
        _validate_rally(rec, bad)
    # ADDITIVE, same discipline: present only when the analytics layer is enabled, so a
    # disabled run never reaches this check and is field-for-field identical to one made
    # before the layer existed. Only the PER-FRAME node travels here; the aggregate
    # records are validated by `validate_player_performance_record`.
    if "player_performance_analytics" in (rec.get("system") or {}):
        _validate_player_performance(rec, bad)
    # ADDITIVE, same discipline: present only when the match analytics layer is enabled, so
    # a disabled run never reaches this check. Only the PER-FRAME node travels here; the
    # match record is validated by `validate_match_analytics_record`.
    if "match_analytics" in (rec.get("system") or {}):
        _validate_match_analytics(rec, bad)
    # ADDITIVE NAMESPACE. In experimental_full_stack mode the downstream layers publish to a
    # NEW top-level key instead of `system`, so no production key is touched. The SAME
    # validators run against it - a shim record whose `system` is the experimental block -
    # rather than a second, weaker copy of the rules that could drift.
    exp = rec.get("experimental_analytics")
    if isinstance(exp, dict) and exp:
        shim = dict(rec)
        shim["system"] = {**(rec.get("system") or {}), **exp}
        for key, fn in (("player_racket_shuttle_association",
                         _validate_shuttle_association),
                        ("shuttle_validity", _validate_shuttle_validity),
                        ("contact_candidate", _validate_contact_candidate),
                        ("contact_event", _validate_contact_event),
                        ("contact_event_attribution", _validate_contact_event_attribution),
                        ("shot_features", _validate_shot_features),
                        ("shot_classification", _validate_shot_classification),
                        ("rally", _validate_rally),
                        ("player_performance_analytics", _validate_player_performance),
                        ("match_analytics", _validate_match_analytics)):
            if key in exp:
                fn(shim, bad)

    st = (rec.get("system") or {}).get("shuttle_temporal")
    if st is not None:
        if st.get("status") is not None and st["status"] not in TEMPORAL_STATUSES:
            bad(f"unknown temporal status {st['status']!r}")
        if st.get("rejected_candidate") is not None and rec["shuttle"] is not None:
            bad("a rejected temporal candidate is recorded while shuttle is non-null - "
                "a suppressed candidate must never also be emitted as production output")

    s = rec["shuttle"]
    if s is not None:
        if s.get("temporal_status") is not None and                 s["temporal_status"] not in TEMPORAL_STATUSES:
            bad(f"unknown temporal status {s['temporal_status']!r}")
        if s.get("temporal_status") == "REJECTED_TEMPORAL":
            bad("a REJECTED_TEMPORAL candidate must not be emitted as the production "
                "shuttle - it belongs in system.shuttle_temporal.rejected_candidate")
        if s.get("provenance") not in (None, "DETECTOR"):
            bad(f"shuttle provenance must be DETECTOR, got {s['provenance']!r}")
        if len(s["bbox"]) != 4 or any(not _finite(v) for v in s["bbox"]):
            bad(f"shuttle bbox is not 4 finite numbers: {s['bbox']}")
        if s["confidence"] is None or not _finite(s["confidence"]):
            bad("shuttle confidence must be finite")

    d = rec["diagnostics"]
    for k in COMPONENTS:
        if k not in d:
            bad(f"diagnostics missing {k!r}")
    if rec["system"]["court_valid"] != c["valid"]:
        bad("system.court_valid disagrees with court.valid")
    return rec


def assert_no_nan(obj, path="record"):
    """Deep check that nothing non-finite reaches JSON. Used by tests and the writer."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            assert_no_nan(v, f"{path}.{k}")
    elif isinstance(obj, (list, tuple)):
        for i, v in enumerate(obj):
            assert_no_nan(v, f"{path}[{i}]")
    elif isinstance(obj, float) and not math.isfinite(obj):
        raise SchemaError(f"non-finite value at {path}: {obj!r}")
    return obj


def model_metadata(person=None, racket=None, shuttle=None, court=None) -> dict:
    """STEP 14 - what produced these records. Written once into the run manifest."""
    return {k: v for k, v in
            (("person_model", person), ("racket_model", racket),
             ("shuttle_model", shuttle), ("court_model", court)) if v is not None}


# ------------------------------------------------- player-racket / contact-event attribution
# ADDITIVE. `players[].player_racket_attribution` and `system.contact_event_attribution`.
# SCHEMA_VERSION stays "1.0": both keys are ABSENT unless their layer is enabled, so a run
# without them is byte-identical to a run made before the layers existed.
#
# WHAT AN ATTRIBUTION MEANS, AND WHAT IT DOES NOT
#     It names the LOCAL TRACK that a racket detection on THIS FRAME is most plausibly
#     attributed to under a stated policy. `local_track_id` is valid only inside its tracking
#     continuity scope, so the attribution inherits exactly that scope and no more. It is NOT a
#     claim about who hit the shuttle, which hand held the racket, or the stroke.
#
#     ATTRIBUTED IS NOT VALIDATED_CORRECT. No attribution ground truth exists in this
#     repository, so attribution accuracy is NOT_MEASURED and no field here may be read as a
#     correctness claim.
#
# WHY UNAVAILABLE AND REJECTED ARE BOTH IN THE VOCABULARY
#     Absence of evidence is not rejection. UNAVAILABLE means the layer could not attempt
#     attribution; REJECTED means it attempted and every candidate failed a hard rule. Merging
#     them would make both rates meaningless, so the validator keeps them distinct and refuses a
#     record that names a player under any status except ATTRIBUTED.
ATTRIBUTION_STATUSES = ("ATTRIBUTED", "AMBIGUOUS", "REJECTED", "UNAVAILABLE")
# The only status that may name a player. AMBIGUOUS deliberately may not: the point of the
# status is that the evidence did not select one, and naming one anyway would let a consumer
# read the runner-up as a decision.
ATTRIBUTION_NAMED_STATUSES = ("ATTRIBUTED",)
ATTRIBUTION_EVIDENCE_KEYS = ("raw_score", "geometric_score", "temporal_support",
                             "ambiguity_margin", "runner_up_raw_score", "candidate_count",
                             "player_provenance", "existing_association_status",
                             "evidence_level", "evidence_provenance")
CONTACT_EVENT_ATTRIBUTION_EVIDENCE_KEYS = (
    "primary_join_frame", "primary_join_frame_index", "attribution_at_join_frame",
    "frames_in_span", "frames_with_attribution", "distinct_players_in_span",
    "interval_overlap_frames", "consecutive_support_at_join", "runner_up_player_track_id",
    "evidence_level", "raw_score_at_join")
ATTRIBUTION_EVIDENCE_LEVELS = ("L0_NO_EVIDENCE", "L1_SINGLE_FRAME_GEOMETRY",
                               "L2_TEMPORAL_CONSISTENCY", "L3_EVENT_TEMPORAL_OVERLAP")
CONTACT_EVENT_ATTRIBUTION_ACTIONS = ("observe",)
CONTACT_EVENT_ATTRIBUTION_JOIN_FRAMES = ("EVENT_PEAK_FRAME", "EVENT_START_FRAME",
                                         "EVENT_END_FRAME")
# Words that must never appear as keys or as values. `hitter`, `confirmed_player`,
# `actual_player` and `shot_owner` are the exact terms the brief forbids; the rest is the
# calibration language already banned elsewhere in this schema.
ATTRIBUTION_BANNED_KEYS = ("hitter", "confirmed_player", "actual_player", "shot_owner",
                           "verified_player", "true_player", "confirmed", "hit", "shot",
                           "probability", "confidence", "calibrated_probability",
                           "attribution_confidence", "attribution_probability")


def _validate_attribution_common(node, label: str, bad, statuses, evidence_keys) -> bool:
    """Shared checks. Returns False when the caller should stop."""
    if node is None:
        return False                  # explicit null: the layer failed for this frame
    if not isinstance(node, dict):
        bad(f"{label} must be an object or null, got {type(node).__name__}")
        return False
    for banned in ATTRIBUTION_BANNED_KEYS:
        if banned in node:
            bad(f"{label} must not publish {banned!r} - this layer attributes a CANDIDATE and "
                f"no attribution ground truth exists, so no confirmed-owner or calibrated field "
                f"may be published")
    st = node.get("status")
    if st not in statuses:
        bad(f"{label}.status must be one of {statuses}, got {st!r}")
    if not node.get("policy_version"):
        bad(f"{label} carries no policy_version")
    codes = node.get("reason_codes")
    if not isinstance(codes, list) or not all(isinstance(c, str) for c in codes):
        bad(f"{label}.reason_codes must be a list of strings")
        return False
    if not codes:
        bad(f"{label} publishes no reason_codes - a status without a reason is an assertion")
    ev = node.get("evidence")
    if not isinstance(ev, dict):
        bad(f"{label}.evidence must be an object")
        return False
    unknown = set(ev) - set(evidence_keys)
    if unknown:
        bad(f"{label}.evidence has unknown key(s) {sorted(unknown)}")
    for k in evidence_keys:
        if k not in ev:
            bad(f"{label}.evidence is missing {k!r} - a component that was not computed must be "
                f"present and null, not absent")
    lvl = ev.get("evidence_level")
    if lvl is not None and lvl not in ATTRIBUTION_EVIDENCE_LEVELS:
        bad(f"{label}.evidence.evidence_level must be one of {ATTRIBUTION_EVIDENCE_LEVELS}, got "
            f"{lvl!r} - there is deliberately no VALIDATED level")
    return True


def _validate_player_attribution(p: dict, tid, bad, n_rackets: int) -> None:
    """
    Enforce the player-racket attribution contract. Called only when the key is present.

    THE INVARIANTS THAT MATTER, and what each one prevents:

      1. ONLY ATTRIBUTED MAY NAME A PLAYER. An AMBIGUOUS or REJECTED record naming a track would
         let a consumer read a refusal as a decision, which is the exact failure the four-state
         vocabulary exists to prevent.
      2. A PREDICTED PLAYER MAY NEVER BE ATTRIBUTED. Enforced HERE and not only in the
         component, so no future caller and no config change can route around it: a Kalman box
         is the detector's absence, not its observation.
      3. AMBIGUOUS CARRIES NO RAW SCORE, and must carry the margin and the runner-up. The status
         means no single score decided; publishing one would invite its use, and withholding the
         runner-up would make the status an assertion.
      4. `racket_detection_id` INDEXES THIS FRAME'S `rackets` ARRAY. A within-frame index, so an
         out-of-range value would point a consumer at a different racket.
      5. NO SCORE IS CALLED A CONFIDENCE OR A PROBABILITY, and no NaN or Infinity survives.
    """
    a = p["player_racket_attribution"]
    if not _validate_attribution_common(a, f"player {tid} player_racket_attribution", bad,
                                        ATTRIBUTION_STATUSES, ATTRIBUTION_EVIDENCE_KEYS):
        return
    st = a.get("status")
    ev = a.get("evidence") or {}
    ptid, rid = a.get("player_track_id"), a.get("racket_detection_id")

    # ---- 1. only ATTRIBUTED may name a player
    if st not in ATTRIBUTION_NAMED_STATUSES and ptid is not None:
        bad(f"player {tid} player_racket_attribution.status is {st} but names "
            f"player_track_id {ptid!r} - only {ATTRIBUTION_NAMED_STATUSES} may name a player, "
            f"because a refusal that names someone reads as a decision")
    if st == "ATTRIBUTED":
        if ptid is None:
            bad(f"player {tid} is ATTRIBUTED but carries no player_track_id")
        if rid is None:
            bad(f"player {tid} is ATTRIBUTED but carries no racket_detection_id")
        if ev.get("raw_score") is None:
            bad(f"player {tid} is ATTRIBUTED but carries no raw_score - the number that cleared "
                f"the threshold is the evidence for the decision")
        # ---- 2. a predicted player may never be attributed
        if ev.get("player_provenance") == PREDICTED:
            bad(f"player {tid} is ATTRIBUTED with player_provenance {PREDICTED!r} - a Kalman "
                f"prediction is never positive attribution evidence, so this combination must "
                f"be unreachable")
        if p.get("provenance") == PREDICTED:
            bad(f"player {tid} record provenance is {PREDICTED!r} but the attribution is "
                f"ATTRIBUTED - a predicted player must never inherit an attributed racket")
    # ---- 3. AMBIGUOUS withholds the score and keeps the reason
    if st == "AMBIGUOUS":
        if ev.get("raw_score") is not None:
            bad(f"player {tid} is AMBIGUOUS but publishes a raw_score - the status means no "
                f"single score decided")
        if ev.get("ambiguity_margin") is None:
            bad(f"player {tid} is AMBIGUOUS but publishes no ambiguity_margin - without it the "
                f"status is an assertion")
    # ---- 4. within-frame racket index
    if rid is not None:
        if not isinstance(rid, int) or isinstance(rid, bool):
            bad(f"player {tid} player_racket_attribution.racket_detection_id must be an int, "
                f"got {rid!r}")
        elif rid < 0 or rid >= n_rackets:
            bad(f"player {tid} player_racket_attribution.racket_detection_id {rid} is outside "
                f"this frame's {n_rackets} racket detections - it is a within-frame index")
    if ptid is not None and (not isinstance(ptid, int) or isinstance(ptid, bool)):
        bad(f"player {tid} player_racket_attribution.player_track_id must be an int, got "
            f"{ptid!r}")
    # ---- 5. bounded, finite scores
    for k in ("raw_score", "geometric_score", "runner_up_raw_score", "ambiguity_margin"):
        v = ev.get(k)
        if v is None:
            continue
        if not _finite(v):
            bad(f"player {tid} player_racket_attribution.evidence.{k} is not finite: {v!r}")
        elif not 0.0 <= float(v) <= 1.0:
            bad(f"player {tid} player_racket_attribution.evidence.{k} must be within [0, 1], "
                f"got {v!r}")
    prov = ev.get("player_provenance")
    if prov is not None and prov not in PROVENANCE:
        bad(f"player {tid} player_racket_attribution.evidence.player_provenance must be one of "
            f"{PROVENANCE} or null, got {prov!r}")
    assoc = ev.get("existing_association_status")
    if assoc is not None and assoc not in ASSOCIATION_STATUSES:
        bad(f"player {tid} player_racket_attribution.evidence.existing_association_status must "
            f"be one of {ASSOCIATION_STATUSES} or null, got {assoc!r}")


def _validate_contact_event_attribution(rec: dict, bad) -> None:
    """
    Enforce the contact-event attribution contract. Called only when the key is present.

    THE INVARIANTS THAT MATTER:

      1. ONLY ATTRIBUTED MAY NAME A PLAYER, exactly as for the per-player record.
      2. THE STANDING EVIDENCE BOUNDARY IS ON EVERY RECORD. A consumer reading one record in
         isolation still learns that this attributes a contact event CANDIDATE and that neither
         contact nor attribution ground truth exists.
      3. THE PRIMARY JOIN FRAME IS DECLARED, and its index is inside the event span. A join
         reference that could be implicit would let the layer silently pick whichever frame
         happened to carry an attribution.
      4. NO FUTURE FRAME. The join index may not exceed the record's own frame_index.
      5. AN ATTRIBUTED RECORD NAMES AN EVENT. Attributing nothing to a player is not an
         attribution.
    """
    a = rec["system"]["contact_event_attribution"]
    if not _validate_attribution_common(a, "system.contact_event_attribution", bad,
                                        ATTRIBUTION_STATUSES,
                                        CONTACT_EVENT_ATTRIBUTION_EVIDENCE_KEYS):
        return
    st = a.get("status")
    ev = a.get("evidence") or {}
    ptid = a.get("player_track_id")
    if a.get("action") not in CONTACT_EVENT_ATTRIBUTION_ACTIONS:
        bad(f"contact_event_attribution.action must be one of "
            f"{CONTACT_EVENT_ATTRIBUTION_ACTIONS}, got {a.get('action')!r} - no other action is "
            f"implemented")

    # ---- 1. only ATTRIBUTED may name a player
    if st not in ATTRIBUTION_NAMED_STATUSES and ptid is not None:
        bad(f"contact_event_attribution.status is {st} but names player_track_id {ptid!r}")
    # ---- 2. the standing evidence boundary
    boundary = [c for c in (a.get("reason_codes") or [])
                if c.startswith("ATTRIBUTION_OF_A_CONTACT_EVENT_CANDIDATE_ONLY")]
    if not boundary:
        bad("contact_event_attribution does not carry the candidate-only reason code - every "
            "record must say, in itself, that it attributes a contact event CANDIDATE and that "
            "no contact ground truth and no attribution ground truth exist")
    # ---- 3 / 4. the declared join reference
    jf = ev.get("primary_join_frame")
    if jf is not None and jf not in CONTACT_EVENT_ATTRIBUTION_JOIN_FRAMES:
        bad(f"contact_event_attribution.evidence.primary_join_frame must be one of "
            f"{CONTACT_EVENT_ATTRIBUTION_JOIN_FRAMES}, got {jf!r}")
    ji = ev.get("primary_join_frame_index")
    if ji is not None:
        if not isinstance(ji, int) or isinstance(ji, bool) or ji < 0:
            bad(f"contact_event_attribution.evidence.primary_join_frame_index must be a "
                f"non-negative int, got {ji!r}")
        elif ji > rec["frame_index"]:
            bad(f"contact_event_attribution join frame {ji} is after this record's frame "
                f"{rec['frame_index']} - an attribution must never reference a future frame")
    # ---- 5. an ATTRIBUTED record names an event
    if st == "ATTRIBUTED":
        if ptid is None:
            bad("contact_event_attribution is ATTRIBUTED but names no player_track_id")
        if not a.get("event_id"):
            bad("contact_event_attribution is ATTRIBUTED but names no event_id")
        elif not str(a["event_id"]).startswith("ce_"):
            bad(f"contact_event_attribution.event_id must be a 'ce_' scoped id, got "
                f"{a['event_id']!r} - it must refer to a segmented contact event")
        if jf is None:
            bad("contact_event_attribution is ATTRIBUTED but declares no primary_join_frame")
    for k in ("frames_in_span", "frames_with_attribution", "distinct_players_in_span",
              "interval_overlap_frames", "consecutive_support_at_join"):
        v = ev.get(k)
        if v is not None and (not isinstance(v, int) or isinstance(v, bool) or v < 0):
            bad(f"contact_event_attribution.evidence.{k} must be a non-negative int or null, "
                f"got {v!r}")
    v = ev.get("raw_score_at_join")
    if v is not None and (not _finite(v) or not 0.0 <= float(v) <= 1.0):
        bad(f"contact_event_attribution.evidence.raw_score_at_join must be null or within "
            f"[0, 1], got {v!r}")


# ============================================================ SHOT FEATURE EXTRACTION
SHOT_FEATURE_STATUSES = ("AVAILABLE", "PARTIAL", "UNAVAILABLE")
SHOT_FEATURE_VALUE_STATES = ("MEASURED", "MISSING", "UNAVAILABLE", "AMBIGUOUS",
                             "NOT_VALIDATED")
SHOT_FEATURE_FAMILIES = ("temporal", "spatial", "motion", "racket_geometry",
                         "shuttle_geometry", "player_geometry", "court_geometry")
# Shot-type vocabulary. This layer extracts features and never names a shot, so none of
# these may appear as a value anywhere in the record.
SHOT_FEATURE_FORBIDDEN_LABELS = ("CLEAR", "DROP", "SMASH", "DRIVE", "LIFT", "NET_SHOT",
                                 "FOREHAND", "BACKHAND", "SERVE")
SHOT_FEATURE_FORBIDDEN_KEYS = ("confirmed_contact", "shot_type", "shot_label",
                               "predicted_shot", "stroke_type", "racket_hand",
                               "is_forehand", "is_backhand", "hitter")


def _validate_shot_features(rec: dict, bad) -> None:
    """
    The invariants that keep a measured geometry record from being read as a shot.

    Five of them, and each exists because collapsing it would let a consumer believe
    something nobody measured:

      1. no value carries a unit this build does not publish
      2. a non-MEASURED feature never carries a number - that is how an imputed value
         becomes an observation
      3. a court-space feature never exists without a validated homography this frame
      4. no shot-type label and no `confirmed_contact` anywhere in the tree
      5. UNAVAILABLE means nothing was measured, so no family may hold a measured value
    """
    node = (rec.get("system") or {}).get("shot_features")
    if node is None:
        return
    if not isinstance(node, dict):
        bad("system.shot_features must be a mapping")
    st = node.get("feature_status")
    if st not in SHOT_FEATURE_STATUSES:
        bad(f"shot_features.feature_status {st!r} not in {SHOT_FEATURE_STATUSES}")
    for k in ("feature_provenance", "quality", "unavailable_features", "ambiguities",
              "reason_codes"):
        if k not in node:
            bad(f"shot_features missing {k!r}")

    measured = 0
    for fam in SHOT_FEATURE_FAMILIES:
        block = node.get(fam)
        if block is None:
            continue
        if not isinstance(block, dict):
            bad(f"shot_features.{fam} must be a mapping")
        for name, cell in block.items():
            if not isinstance(cell, dict):
                bad(f"shot_features.{fam}.{name} must be a feature cell")
            if "unit" not in cell:
                bad(f"shot_features.{fam}.{name} has no unit - every feature must declare "
                    f"a unit or an explicit null")
            state = cell.get("state")
            if state not in SHOT_FEATURE_VALUE_STATES:
                bad(f"shot_features.{fam}.{name} state {state!r} is not one of "
                    f"{SHOT_FEATURE_VALUE_STATES}")
            v = cell.get("value")
            if state != "MEASURED" and v is not None:
                bad(f"shot_features.{fam}.{name} is {state} but carries a value {v!r} - a "
                    f"non-measured feature with a number in it is how an imputed value "
                    f"gets consumed as an observation")
            if v is not None and not _finite(v):
                bad(f"shot_features.{fam}.{name} value is not finite")
            if cell.get("metric_value") is not None and not _finite(cell["metric_value"]):
                bad(f"shot_features.{fam}.{name} metric_value is not finite")
            if state == "MEASURED":
                measured += 1
    # THE rule, inherited from the record-level court invariant: no metric court feature
    # without a validated court this frame.
    if not (rec.get("court") or {}).get("valid"):
        for name, cell in (node.get("court_geometry") or {}).items():
            if isinstance(cell, dict) and cell.get("value") is not None:
                bad(f"shot_features.court_geometry.{name} has a value while court.valid "
                    f"is false")
        for fam in SHOT_FEATURE_FAMILIES:
            for name, cell in (node.get(fam) or {}).items():
                if isinstance(cell, dict) and cell.get("metric_value") is not None:
                    bad(f"shot_features.{fam}.{name} carries a metric value while "
                        f"court.valid is false")
    if st == "UNAVAILABLE" and measured:
        bad(f"shot_features.feature_status is UNAVAILABLE but {measured} feature(s) are "
            f"MEASURED - UNAVAILABLE means nothing safe could be measured")
    if st == "AVAILABLE" and not measured:
        bad("shot_features.feature_status is AVAILABLE but nothing was measured")

    # THE SELF-REFERENCE TRAP. `restricted_features` exists to NAME the quantities this
    # layer refuses to compute - `racket_hand` among them - so scanning it for those very
    # names rejects the declaration that makes the restriction visible. It is excised
    # first, and only after that does the ban apply to the rest of the tree.
    scanned = {k: v for k, v in node.items() if k != "restricted_features"}
    declared = node.get("restricted_features")
    if declared is not None:
        if not isinstance(declared, dict):
            bad("shot_features.restricted_features must be a mapping of name -> tag")
        for name, tag in declared.items():
            if tag != "NOT_RELIABLE_LEFT_RIGHT":
                bad(f"shot_features.restricted_features[{name!r}] must carry the tag "
                    f"NOT_RELIABLE_LEFT_RIGHT, got {tag!r}")
        for fam in SHOT_FEATURE_FAMILIES:
            for name in (node.get(fam) or {}):
                if name in declared:
                    bad(f"shot_features.{fam}.{name} is declared restricted and was "
                        f"computed anyway")
    blob = json.dumps(scanned, sort_keys=True, default=str)
    for k in SHOT_FEATURE_FORBIDDEN_KEYS:
        if f'"{k}"' in blob:
            bad(f"shot_features carries the forbidden key {k!r} - this layer extracts "
                f"geometry and never names a shot or asserts a contact")
    for lab in SHOT_FEATURE_FORBIDDEN_LABELS:
        if f'"{lab}"' in blob:
            bad(f"shot_features carries the shot-type label {lab!r} as a value - shot "
                f"classification is not this layer's output and must not appear in it")


# ============================================================ SHOT CLASSIFICATION
SHOT_CLASSIFICATION_STATUSES = ("UNAVAILABLE", "MISSING_FEATURES", "AMBIGUOUS", "REJECTED",
                                "CANDIDATE", "NOT_VALIDATED")
SHOT_CLASSIFICATION_DECISIONS = ("SHOT_CLASSIFICATION_UNAVAILABLE",
                                 "SHOT_CLASSIFICATION_AMBIGUOUS", "NO_SHOT_DECISION",
                                 "SHOT_CANDIDATE_NOT_VALIDATED")
SHOT_CLASSIFICATION_ACTIVE_LABELS = ("SHOT_CANDIDATE",)
SHOT_CLASSIFICATION_VALUE_STATES = ("MEASURED", "MISSING", "UNAVAILABLE", "AMBIGUOUS",
                                    "NOT_VALIDATED")
# Shot-type vocabulary. None may appear as a value; the layer classifies candidacy, never
# a shot.
SHOT_CLASSIFICATION_FORBIDDEN_LABELS = ("CLEAR", "DROP", "SMASH", "DRIVE", "LIFT",
                                        "NET_SHOT", "FOREHAND", "BACKHAND", "SERVE")
SHOT_CLASSIFICATION_FORBIDDEN_KEYS = ("confirmed_shot_type", "confirmed_contact",
                                      "confirmed_hitter", "shot_type", "stroke_type",
                                      "racket_hand", "handedness", "is_forehand",
                                      "is_backhand", "hitter", "probability",
                                      "shot_probability")


def _validate_shot_classification(rec: dict, bad) -> None:
    """
    The ten invariants that keep a candidate record from being read as a shot claim.

    Each exists because collapsing it would let a consumer believe something nobody
    measured:

       1. UNAVAILABLE carries no candidate label - "we could not look" is not a prediction
       2. MISSING_FEATURES carries no numeric feature value, so nothing imputed can hide
       3. AMBIGUOUS keeps its reason, so an unresolved case cannot be silently resolved
       4. a CANDIDATE never claims validation
       5. confidence is never a probability unless calibrated, and none is
       6/7. candidate and label ordering are deterministic
       8. no non-finite value anywhere
       9. NOT_VALIDATED is explicit while upstream evidence is only measured
      10. no field implies a confirmed hitter, contact, racket hand, side or shot
    """
    node = (rec.get("system") or {}).get("shot_classification")
    if node is None:
        return
    if not isinstance(node, dict):
        bad("system.shot_classification must be a mapping")
        return
    st = node.get("status")
    if st not in SHOT_CLASSIFICATION_STATUSES:
        bad(f"shot_classification.status {st!r} not in {SHOT_CLASSIFICATION_STATUSES}")
    dec = node.get("decision")
    if dec not in SHOT_CLASSIFICATION_DECISIONS:
        bad(f"shot_classification.decision {dec!r} not in {SHOT_CLASSIFICATION_DECISIONS}")
    for k in ("event_id", "observation_state", "model_state", "validation_state",
              "taxonomy_version", "label_set_version", "model_version",
              "feature_contract_status", "feature_availability", "candidate_labels",
              "top_candidate", "confidence", "provenance", "reasons", "error_codes"):
        if k not in node:
            bad(f"shot_classification missing {k!r}")

    # ---- 9. the experimental stamp is not optional
    if node.get("validation_state") != "NOT_VALIDATED":
        bad(f"shot_classification.validation_state must be NOT_VALIDATED while no "
            f"validated contact event or validated hitter exists, got "
            f"{node.get('validation_state')!r}")
    if node.get("observation_state") != "OBSERVE_ONLY":
        bad(f"shot_classification.observation_state must be OBSERVE_ONLY, got "
            f"{node.get('observation_state')!r}")

    # ---- 1, 4, 6, 7, 8. candidates
    cands = node.get("candidate_labels")
    if not isinstance(cands, list):
        bad("shot_classification.candidate_labels must be a list")
        cands = []
    if st in ("UNAVAILABLE", "MISSING_FEATURES", "REJECTED") and cands:
        bad(f"shot_classification.status is {st} but carries {len(cands)} candidate "
            f"label(s) - a record that could not classify must not carry a prediction")
    order = []
    for c in cands:
        if not isinstance(c, dict):
            bad("shot_classification.candidate_labels entries must be mappings")
            continue
        lab = c.get("label")
        if lab not in SHOT_CLASSIFICATION_ACTIVE_LABELS:
            bad(f"shot_classification candidate label {lab!r} is not in the active label "
                f"set {SHOT_CLASSIFICATION_ACTIVE_LABELS}")
        if c.get("validated") is not False:
            bad(f"shot_classification candidate {lab!r} claims validated="
                f"{c.get('validated')!r} - a candidate never implies correctness")
        sc = c.get("score")
        if not _finite(sc):
            bad(f"shot_classification candidate {lab!r} score {sc!r} is not finite")
            continue
        if c.get("score_kind") != "MODEL_SCORE_UNCALIBRATED":
            bad(f"shot_classification candidate {lab!r} must declare score_kind "
                f"MODEL_SCORE_UNCALIBRATED, got {c.get('score_kind')!r}")
        order.append((-float(sc), str(lab)))
    if order != sorted(order):
        bad("shot_classification.candidate_labels is not in deterministic order "
            "(descending score, then ascending label)")

    top = node.get("top_candidate")
    if st == "CANDIDATE" and not isinstance(top, dict):
        bad("shot_classification.status is CANDIDATE but there is no top_candidate")
    if st != "CANDIDATE" and top is not None:
        bad(f"shot_classification.status is {st} but a top_candidate is present")
    if isinstance(top, dict):
        if top.get("validated") is not False:
            bad("shot_classification.top_candidate claims validation")
        if not _finite(top.get("score")):
            bad("shot_classification.top_candidate score is not finite")

    # ---- 5. confidence is a score, never a probability
    conf = node.get("confidence")
    if not isinstance(conf, dict):
        bad("shot_classification.confidence must be a mapping carrying its kind")
    else:
        if conf.get("calibrated") is not False:
            bad("shot_classification.confidence claims calibration; no calibration has "
                "been performed")
        if conf.get("is_probability") is not False:
            bad("shot_classification.confidence claims to be a probability")
        if conf.get("kind") != "MODEL_SCORE_UNCALIBRATED":
            bad(f"shot_classification.confidence.kind must be MODEL_SCORE_UNCALIBRATED, "
                f"got {conf.get('kind')!r}")
        if conf.get("value") is not None and not _finite(conf["value"]):
            bad("shot_classification.confidence.value is not finite")
        if st != "CANDIDATE" and conf.get("value") is not None:
            bad(f"shot_classification.status is {st} but a confidence value is present")

    # ---- 2. feature availability carries STATES ONLY. This is what makes a
    # MISSING_FEATURES record structurally incapable of holding an imputed number.
    avail = node.get("feature_availability")
    if not isinstance(avail, dict):
        bad("shot_classification.feature_availability must be a mapping")
    else:
        for name, state in avail.items():
            if not isinstance(state, str):
                bad(f"shot_classification.feature_availability[{name!r}] must be a state "
                    f"string, got {state!r} - carrying a value here is how an imputed "
                    f"number re-enters the record")
            elif state not in SHOT_CLASSIFICATION_VALUE_STATES:
                bad(f"shot_classification.feature_availability[{name!r}] state {state!r} "
                    f"is not one of {SHOT_CLASSIFICATION_VALUE_STATES}")

    # ---- 3. an ambiguity keeps its reason
    if st == "AMBIGUOUS" and not node.get("ambiguity_reason"):
        bad("shot_classification.status is AMBIGUOUS but no ambiguity_reason is preserved")

    # ---- the trust ladder must not have been climbed
    trust = node.get("upstream_trust") or {}
    if trust.get("contact_rung") == "VALIDATED_CONTACT_EVENT":
        bad("shot_classification claims a VALIDATED_CONTACT_EVENT; no layer in this build "
            "produces one")
    if trust.get("attribution_rung") == "VALIDATED_HITTER":
        bad("shot_classification claims a VALIDATED_HITTER; no layer in this build "
            "produces one")

    # ---- 10. THE SELF-REFERENCE TRAP, eighth occurrence in this project.
    # `refused_outputs` exists to NAME the labels this layer refuses to emit, so scanning
    # it for those very names rejects the declaration that makes the refusal visible. It is
    # excised first, and only then does the ban apply to the rest of the tree.
    refused = node.get("refused_outputs")
    if refused is not None:
        if not isinstance(refused, dict):
            bad("shot_classification.refused_outputs must be a mapping")
        else:
            declared = set(refused.get("shot_type_labels") or [])
            missing = set(SHOT_CLASSIFICATION_FORBIDDEN_LABELS) - declared
            if missing:
                bad(f"shot_classification.refused_outputs omits {sorted(missing)} - the "
                    f"refusal must name every label it refuses, or the omission reads as "
                    f"permission")
    scanned = {k: v for k, v in node.items() if k != "refused_outputs"}
    blob = json.dumps(scanned, sort_keys=True, default=str)
    for k in SHOT_CLASSIFICATION_FORBIDDEN_KEYS:
        if f'"{k}"' in blob:
            bad(f"shot_classification carries the forbidden key {k!r} - this layer "
                f"classifies candidacy and never confirms a shot, a contact or a hitter")
    for lab in SHOT_CLASSIFICATION_FORBIDDEN_LABELS:
        if f'"{lab}"' in blob:
            bad(f"shot_classification carries the shot-type label {lab!r} as a value - no "
                f"badminton shot name is in the active label set")


# ============================================================ RALLY SEGMENTATION
RALLY_LIFECYCLE_STATES = ("NO_RALLY", "RALLY_CANDIDATE", "RALLY_ACTIVE", "RALLY_AMBIGUOUS",
                          "RALLY_ENDED", "RALLY_UNAVAILABLE")
RALLY_STATUSES = ("RALLY_CANDIDATE", "RALLY_OBSERVATION", "NO_RALLY", "RALLY_UNAVAILABLE")
RALLY_OPEN_STATES = ("RALLY_CANDIDATE", "RALLY_ACTIVE", "RALLY_AMBIGUOUS")
RALLY_AVAILABILITY_STATES = ("MEASURED", "MISSING", "UNAVAILABLE", "AMBIGUOUS")
RALLY_START_STATUSES = ("START_CANDIDATE", "START_OBSERVED", "START_VALIDATED")
RALLY_END_STATUSES = ("END_CANDIDATE", "END_OBSERVED", "END_VALIDATED", "ONGOING")
# Boundaries that assert somebody checked. Unreachable in this build; rejected if seen.
RALLY_VALIDATED_BOUNDARIES = ("START_VALIDATED", "END_VALIDATED")
# Analytics claims this layer must never make.
RALLY_FORBIDDEN_KEYS = ("confirmed", "confirmed_rally", "rally_winner", "point_winner",
                        "score", "player_shot_count", "player_hit_count", "smash_count",
                        "rally_winner_probability", "player_possession",
                        "validated_rally_duration", "rally_duration", "point", "winner",
                        "serve", "hitter")


def _validate_rally(rec: dict, bad) -> None:
    """
    The invariants that keep a temporally coherent segment from being read as a rally.

    Each exists because collapsing it would let a consumer believe something nobody
    measured:

      1. the published status can never assert a confirmation
      2. a validated boundary cannot appear while no validated contact event exists
      3. an open rally carries no final duration - a partial interval is not a completed one
      4. a closed rally carries an end reason - a boundary with no cause is unauditable
      5. NO_RALLY carries no rally id, and an open state must carry one
      6. no analytics claim - winner, point, score, shot count - anywhere in the tree
      7. non-MEASURED evidence never carries a fabricated number
    """
    node = (rec.get("system") or {}).get("rally")
    if node is None:
        return
    if not isinstance(node, dict):
        bad("system.rally must be a mapping")
        return

    st = node.get("lifecycle_state")
    if st not in RALLY_LIFECYCLE_STATES:
        bad(f"rally.lifecycle_state {st!r} not in {RALLY_LIFECYCLE_STATES}")
    status = node.get("status")
    if status not in RALLY_STATUSES:
        bad(f"rally.status {status!r} not in {RALLY_STATUSES}")
    for k in ("rally_id", "start", "end", "evidence", "evidence_provenance",
              "validation_status", "reason_codes"):
        if k not in node:
            bad(f"rally missing {k!r}")

    # ---- 1. the experimental stamp is not optional
    if node.get("validation_status") != "NOT_VALIDATED":
        bad(f"rally.validation_status must be NOT_VALIDATED while no rally ground truth "
            f"and no validated contact event exist, got "
            f"{node.get('validation_status')!r}")

    # ---- 2. boundaries are OBSERVED, never VALIDATED
    start = node.get("start") or {}
    end = node.get("end") or {}
    if not isinstance(start, dict) or not isinstance(end, dict):
        bad("rally.start and rally.end must be mappings")
        start, end = (start if isinstance(start, dict) else {}), \
                     (end if isinstance(end, dict) else {})
    if start.get("status") is not None and start["status"] not in RALLY_START_STATUSES:
        bad(f"rally.start.status {start['status']!r} not in {RALLY_START_STATUSES}")
    if end.get("status") is not None and end["status"] not in RALLY_END_STATUSES:
        bad(f"rally.end.status {end['status']!r} not in {RALLY_END_STATUSES}")
    if start.get("status") in RALLY_VALIDATED_BOUNDARIES:
        bad("rally.start.status is VALIDATED but no validated contact event exists - "
            "temporal persistence is not validation")
    if end.get("status") in RALLY_VALIDATED_BOUNDARIES:
        bad("rally.end.status is VALIDATED but no validated contact event exists")

    # ---- 3/5. open vs closed consistency
    if st in RALLY_OPEN_STATES:
        if node.get("rally_id") is None:
            bad(f"rally.lifecycle_state is {st} but no rally_id is present")
        if node.get("duration_seconds") is not None:
            bad(f"rally.lifecycle_state is {st} but a final duration_seconds is present - "
                f"an open rally has no final duration")
    if st == "NO_RALLY" and node.get("rally_id") is not None:
        bad("rally.lifecycle_state is NO_RALLY but a rally_id is present")

    # ---- 4. a duration must declare what kind of duration it is
    if node.get("duration_seconds") is not None:
        if node.get("duration_status") != "MEASURED_RALLY_CANDIDATE":
            bad("rally.duration_seconds is present without duration_status "
                "MEASURED_RALLY_CANDIDATE - an undeclared duration reads as a validated "
                "match statistic")

    # ---- 7. evidence availability, and no fabricated numbers
    ev = node.get("evidence")
    if not isinstance(ev, dict):
        bad("rally.evidence must be a mapping of signal -> availability")
    else:
        for name, avail in ev.items():
            if avail not in RALLY_AVAILABILITY_STATES:
                bad(f"rally.evidence[{name!r}] availability {avail!r} is not one of "
                    f"{RALLY_AVAILABILITY_STATES}")
    prov = node.get("evidence_provenance")
    if prov is not None and not isinstance(prov, list):
        bad("rally.evidence_provenance must be a list")
    elif isinstance(prov, list):
        for p in prov:
            if not isinstance(p, dict):
                bad("rally.evidence_provenance entries must be mappings")
                continue
            for k in ("signal", "availability", "source_layer", "validated"):
                if k not in p:
                    bad(f"rally.evidence_provenance entry missing {k!r} - a signal without "
                        f"provenance cannot be audited")
            if p.get("validated") not in (True, False):
                bad("rally.evidence_provenance validated must be an explicit boolean")

    sc = node.get("evidence_score")
    if sc is not None and not _finite(sc):
        bad("rally.evidence_score is not finite")
    if sc is not None and node.get("evidence_score_kind") != \
            "UNCALIBRATED_EVIDENCE_COVERAGE":
        bad("rally.evidence_score is present without evidence_score_kind "
            "UNCALIBRATED_EVIDENCE_COVERAGE - an undeclared scalar reads as a confidence")

    # ---- 6. no analytics claim anywhere
    blob = json.dumps(node, sort_keys=True, default=str)
    for k in RALLY_FORBIDDEN_KEYS:
        if f'"{k}"' in blob:
            bad(f"rally carries the forbidden key {k!r} - this layer segments candidate "
                f"intervals and never emits a point, a winner, a score or a shot count")


# ------------------------------------------------------- player performance analytics
# ADDITIVE, and only under `system.player_performance_analytics` for the per-frame node.
# SCHEMA_VERSION stays "1.0": the key is ABSENT unless the layer is enabled, so a run
# without it is byte-identical to a run made before it existed.
#
# The AGGREGATE records do not travel in a frame record at all - they are produced once per
# video by `finalize()` and land in the manifest - so they get their own public validator
# below rather than being smuggled through the frame path.
PPA_EVIDENCE_STATES = ("MEASURED", "VALIDATED", "CANDIDATE", "AMBIGUOUS", "MISSING",
                       "UNAVAILABLE", "NOT_VALIDATED")
PPA_VALUE_BEARING_STATES = ("MEASURED", "VALIDATED", "CANDIDATE")
PPA_FRAME_STATUSES = ("OBSERVED", "UNAVAILABLE")
PPA_IDENTITY_SCOPES = ("LOCAL_TRACK", "PERSISTENT_PLAYER")
PPA_IDENTITY_STATUSES = ("NOT_GLOBAL",)
PPA_DOMAIN_STATUSES = ("BADMINTON_DECLARED", "NON_BADMINTON_OR_UNSUPPORTED",
                       "BADMINTON_SEMANTICS_UNAVAILABLE")
PPA_METRIC_GROUPS = ("observation", "movement", "court_coverage", "movement_intensity",
                     "pose_availability", "tracking_quality", "experimental_evidence")
PPA_COMPARISON_OUTCOMES = ("PLAYER_A_HIGHER", "PLAYER_B_HIGHER", "TIE", "NOT_COMPARABLE")
# Sports intelligence this layer must never manufacture. Scanned in the emitted record,
# which is the boundary a future caller cannot route around.
PPA_FORBIDDEN_KEYS = (
    "winner", "unforced_error", "unforced_errors", "smash_count", "clear_count",
    "drop_count", "serve_count", "serve_statistics", "hit_count", "shot_accuracy",
    "rally_wins", "rallies_won", "points_won", "point_won", "tactical_superiority",
    "fatigue", "fatigue_index", "skill_level", "player_ranking", "rank", "score",
    "player_better", "better_player", "performance_score", "performance_rating",
    "efficiency_rating", "technique_quality", "balance_quality", "injury_risk",
    "confirmed_shot_count", "confirmed_hit_count", "validated_performance")
# `technique_quality` is deliberately BOTH forbidden as a claim and published as an
# explicitly UNAVAILABLE cell, because "we do not infer technique" is a fact worth stating
# in the record. The scan below therefore excludes the keys of cells whose status proves
# they carry nothing - see `_ppa_forbidden_hits`.


def _validate_player_performance(rec: dict, bad) -> None:
    """
    The per-frame node. Small on purpose: the aggregate lives in the manifest.

    Each check exists because collapsing it would let a consumer believe something nobody
    measured:

      1. the frame node never asserts a validated analytic
      2. the identity scope is LOCAL_TRACK and the global analytics answer is NOT_AVAILABLE
      3. the observed id list is scoped - every id names the clip it came from
      4. no sports-intelligence key anywhere in the node
    """
    node = (rec.get("system") or {}).get("player_performance_analytics")
    if node is None:
        return
    if not isinstance(node, dict):
        bad("system.player_performance_analytics must be a mapping")
        return
    for k in ("schema_version", "policy_version", "status", "validation_status",
              "domain_status", "identity_scope", "global_player_analytics",
              "observed_analytics_player_ids", "observed_player_count", "reason_codes"):
        if k not in node:
            bad(f"player_performance_analytics missing {k!r}")
    if node.get("status") not in PPA_FRAME_STATUSES:
        bad(f"player_performance_analytics.status {node.get('status')!r} not in "
            f"{PPA_FRAME_STATUSES}")
    # ---- 1
    if node.get("validation_status") != "NOT_VALIDATED":
        bad(f"player_performance_analytics.validation_status must be NOT_VALIDATED while "
            f"no metric has been validated against ground truth, got "
            f"{node.get('validation_status')!r}")
    # ---- 2
    if node.get("identity_scope") not in PPA_IDENTITY_SCOPES:
        bad(f"player_performance_analytics.identity_scope {node.get('identity_scope')!r} "
            f"not in {PPA_IDENTITY_SCOPES}")
    if node.get("global_player_analytics") != "NOT_AVAILABLE":
        bad("player_performance_analytics.global_player_analytics must be NOT_AVAILABLE - "
            "cross-shot identity is unmeasured and global_player_id is always null")
    if node.get("domain_status") not in PPA_DOMAIN_STATUSES:
        bad(f"player_performance_analytics.domain_status "
            f"{node.get('domain_status')!r} not in {PPA_DOMAIN_STATUSES}")
    # ---- 3
    ids = node.get("observed_analytics_player_ids")
    if not isinstance(ids, list):
        bad("player_performance_analytics.observed_analytics_player_ids must be a list")
    else:
        if node.get("observed_player_count") != len(ids):
            bad("player_performance_analytics.observed_player_count disagrees with the id "
                "list length")
        for pid in ids:
            if not isinstance(pid, str) or ":track_" not in pid:
                bad(f"analytics_player_id {pid!r} is not clip-scoped - an unscoped id "
                    f"lets two videos collide on one player")
    # ---- 4
    hits = _ppa_forbidden_hits(node)
    if hits:
        bad(f"player_performance_analytics carries the forbidden key(s) {hits} - this "
            f"layer measures observation and movement and never emits a shot count, a "
            f"point, a winner, a skill level or a ranking")


def _ppa_forbidden_hits(node: dict) -> list:
    """
    Forbidden keys actually present as CLAIMS.

    A cell that exists solely to say "this is UNAVAILABLE and here is why" is not a claim,
    so a key whose value is a metric cell with a null value under a non-value-bearing status
    does not count. Without this carve-out the layer could not state, in the record itself,
    that it does not infer technique quality - it would have to stay silent about it, and
    silence is what a consumer misreads.
    """
    hits = []

    def walk(obj, key=None):
        if isinstance(obj, dict):
            if key in PPA_FORBIDDEN_KEYS:
                declared_absent = (obj.get("value") is None
                                   and obj.get("status") in PPA_EVIDENCE_STATES
                                   and obj.get("status") not in PPA_VALUE_BEARING_STATES)
                if not declared_absent:
                    hits.append(key)
                return
            for k, v in obj.items():
                walk(v, k)
        elif isinstance(obj, list):
            for v in obj:
                walk(v, key)
        else:
            if key in PPA_FORBIDDEN_KEYS and obj is not None:
                hits.append(key)

    walk(node)
    return sorted(set(hits))


def validate_player_performance_record(rec: dict) -> dict:
    """
    PUBLIC. Validate one aggregate PLAYER_PERFORMANCE_RECORD. Returns the record.

    Called by the layer before it publishes and by the harness after it reads from disk, so
    a record that was safe when built and unsafe after a round trip is caught either way.

    THE FIVE INVARIANTS THAT CARRY THE CONTRACT
      1. global_player_id is null and the scope is LOCAL_TRACK
      2. no cell may carry a value under MISSING, UNAVAILABLE, AMBIGUOUS or NOT_VALIDATED -
         zero is a measurement and null is not
      3. nothing is VALIDATED, because no upstream component has been validated
      4. `generated_at` is null - a wall clock would make two identical runs differ
      5. no sports-intelligence claim anywhere in the tree
    """
    def bad(msg):
        raise SchemaError(f"player_performance_record "
                          f"{rec.get('analytics_player_id')!r}: {msg}")

    if not isinstance(rec, dict):
        raise SchemaError("player_performance_record must be a mapping")
    for k in ("schema_version", "policy_version", "analytics_player_id", "identity",
              "domain", "metric_summary", "provenance", "reason_codes",
              "validation_status", "generated_at", *PPA_METRIC_GROUPS):
        if k not in rec:
            bad(f"missing key {k!r}")

    pid = rec.get("analytics_player_id")
    scope = (rec.get("identity") or {}).get("identity_scope") \
        if isinstance(rec.get("identity"), dict) else None
    id_kind = ":player_" if scope == "PERSISTENT_PLAYER" else ":track_"
    if not isinstance(pid, str) or id_kind not in pid:
        bad(f"analytics_player_id {pid!r} is not clip-scoped")

    # ---- 1
    ident = rec.get("identity")
    if not isinstance(ident, dict):
        bad("identity must be a mapping")
        ident = {}
    if ident.get("global_player_id") is not None:
        bad("identity.global_player_id must be null - cross-shot identity is unmeasured "
            "and the frozen 56-episode corpus contains zero cross-shot episodes")
    if ident.get("identity_scope") not in PPA_IDENTITY_SCOPES:
        bad(f"identity.identity_scope {ident.get('identity_scope')!r} not in "
            f"{PPA_IDENTITY_SCOPES}")
    if ident.get("identity_status") not in PPA_IDENTITY_STATUSES:
        bad(f"identity.identity_status {ident.get('identity_status')!r} not in "
            f"{PPA_IDENTITY_STATUSES}")
    if ident.get("source_clip") is None:
        bad("identity.source_clip is required - an unscoped record cannot be compared "
            "safely")
    if isinstance(pid, str) and ident.get("source_clip") is not None:
        if not pid.startswith(f"{ident['source_clip']}{id_kind}"):
            bad(f"analytics_player_id {pid!r} does not match source_clip "
                f"{ident.get('source_clip')!r} - the id IS the scope, and a mismatch means "
                f"one of the two is wrong")

    # ---- 5, CHECKED EARLY AND ON ITS OWN TERMS.
    # This scan used to sit at the end, after the metric-summary reconciliation. An injected
    # `smash_count` was then caught - but by the summary count disagreeing, which reports
    # "the summary is stale" for what is actually "this record claims a smash count". A
    # forbidden claim must be refused for being a forbidden claim, and it must still be
    # refused by a caller who was careful enough to update the summary too.
    hits = _ppa_forbidden_hits(rec)
    if hits:
        bad(f"record carries the forbidden key(s) {hits} - this layer never emits a shot "
            f"count, a point, a winner, a skill level, a fatigue index or a ranking")

    if rec.get("validation_status") != "NOT_VALIDATED":
        bad("validation_status must be NOT_VALIDATED")
    # ---- 4
    if rec.get("generated_at") is not None:
        bad("generated_at must be null - a wall-clock stamp makes two identical runs "
            "produce different bytes")

    domain = rec.get("domain") or {}
    if domain.get("domain_status") not in PPA_DOMAIN_STATUSES:
        bad(f"domain.domain_status {domain.get('domain_status')!r} not in "
            f"{PPA_DOMAIN_STATUSES}")
    badminton = domain.get("badminton_semantics_permitted")
    if badminton not in (True, False):
        bad("domain.badminton_semantics_permitted must be an explicit boolean")

    # ---- 2 and 3, plus court gating
    counts = {s: 0 for s in PPA_EVIDENCE_STATES}
    for group in PPA_METRIC_GROUPS:
        g = rec.get(group)
        if not isinstance(g, dict):
            bad(f"{group} must be a mapping of metric name -> cell")
            continue
        for name, cell in g.items():
            if not isinstance(cell, dict) or "status" not in cell or "value" not in cell \
                    or "unit" not in cell:
                bad(f"{group}.{name} is not a metric cell (needs value, unit, status)")
                continue
            st = cell["status"]
            if st not in PPA_EVIDENCE_STATES:
                bad(f"{group}.{name} status {st!r} not in {PPA_EVIDENCE_STATES}")
                continue
            counts[st] += 1
            if st not in PPA_VALUE_BEARING_STATES:
                if cell["value"] is not None:
                    bad(f"{group}.{name} is {st} but carries the value "
                        f"{cell['value']!r} - zero is a measurement, null is not, and an "
                        f"unavailable metric holding a number is how an absence becomes a "
                        f"statistic")
                if cell.get("reason") is None:
                    bad(f"{group}.{name} is {st} without a reason - a metric that is "
                        f"absent with no stated cause cannot be audited")
            else:
                if cell["value"] is None:
                    bad(f"{group}.{name} claims {st} but carries no value")
                _ppa_assert_finite(cell["value"], f"{group}.{name}", bad)
    # ---- 3
    if counts["VALIDATED"]:
        bad(f"{counts['VALIDATED']} metric(s) are stamped VALIDATED, but no upstream "
            f"component in this repository has had its correctness established")

    if badminton is False:
        for group, name in (("court_coverage", "coverage_fraction"),
                            ("court_coverage", "mean_court_position"),
                            ("movement", "cumulative_court_distance_m"),
                            ("movement", "mean_court_speed_mps")):
            cell = (rec.get(group) or {}).get(name)
            if isinstance(cell, dict) and cell.get("value") is not None:
                bad(f"{group}.{name} carries a value while badminton semantics are not "
                    f"permitted - court coverage on non-badminton input is a badminton "
                    f"claim about something that is not badminton")

    summary = rec.get("metric_summary") or {}
    for k in ("measured_count", "validated_count", "candidate_count", "ambiguous_count",
              "unavailable_count", "not_validated_count"):
        if k not in summary:
            bad(f"metric_summary missing {k!r}")
    if summary.get("validated_count") != counts["VALIDATED"]:
        bad("metric_summary.validated_count disagrees with the record it summarises")
    if summary.get("measured_count") != counts["MEASURED"]:
        bad("metric_summary.measured_count disagrees with the record it summarises")

    prov = rec.get("provenance") or {}
    for k in ("source_clip", "frame_range", "coordinate_spaces", "court_status",
              "upstream_sources"):
        if k not in prov:
            bad(f"provenance missing {k!r} - a metric whose origin cannot be traced "
                f"cannot be audited")
    if prov.get("validated_sources_consumed"):
        bad("provenance.validated_sources_consumed is non-empty, but nothing upstream is "
            "validated - provenance must not imply a validated contact or shot")
    return rec


def _ppa_assert_finite(value, path, bad) -> None:
    if isinstance(value, bool) or isinstance(value, str):
        return
    if isinstance(value, (int, float)):
        if not _finite(value):
            bad(f"{path} value is not finite: {value!r}")
        return
    if isinstance(value, dict):
        for k, v in value.items():
            _ppa_assert_finite(v, f"{path}.{k}", bad)
        return
    if isinstance(value, (list, tuple)):
        for i, v in enumerate(value):
            _ppa_assert_finite(v, f"{path}[{i}]", bad)
        return
    bad(f"{path} value of type {type(value).__name__} is not serialisable as a metric")


def validate_player_comparison(cmp_rec: dict) -> dict:
    """
    PUBLIC. Validate a comparison result.

    The invariant that matters: no ranking. Every per-metric outcome is HIGHER, TIE or
    NOT_COMPARABLE, and the top-level `ranking` is null. A comparison that ordered two
    players would be asserting a definition of "better" that no validated evaluation policy
    supplies.
    """
    def bad(msg):
        raise SchemaError(f"player_comparison: {msg}")

    if not isinstance(cmp_rec, dict):
        raise SchemaError("player_comparison must be a mapping")
    if cmp_rec.get("validation_status") != "NOT_VALIDATED":
        bad("validation_status must be NOT_VALIDATED")
    if cmp_rec.get("ranking") is not None:
        bad("a comparison must not rank players - `ranking` must be null while no "
            "validated performance evaluation policy defines what 'better' means")
    rows = cmp_rec.get("comparisons")
    if rows is None or not isinstance(rows, list):
        bad("comparisons must be a list")
        rows = []
    for r in rows:
        if not isinstance(r, dict):
            bad("each comparison must be a mapping")
            continue
        if r.get("comparison_status") not in PPA_COMPARISON_OUTCOMES:
            bad(f"comparison_status {r.get('comparison_status')!r} not in "
                f"{PPA_COMPARISON_OUTCOMES} - PLAYER_A_BETTER is not an available outcome")
    hits = _ppa_forbidden_hits(cmp_rec)
    if hits:
        bad(f"comparison carries the forbidden key(s) {hits}")
    return cmp_rec


# ------------------------------------------------------------------- match analytics
# ADDITIVE, and only under `system.match_analytics` for the per-frame node. SCHEMA_VERSION
# stays "1.0": the key is ABSENT unless the layer is enabled, so a run without it is
# byte-identical to a run made before it existed.
#
# The MATCH record itself does not travel in a frame record - it is produced once per video
# by `finalize()` and lands in the manifest - so it gets its own public validator below
# rather than being smuggled through the frame path.
MA_MEASUREMENT_STATUSES = ("MEASURED", "MISSING", "UNAVAILABLE", "AMBIGUOUS",
                           "NOT_VALIDATED", "NOT_COMPARABLE")
# ONLY MEASURED may carry a value. This is the single most load-bearing rule in the layer.
MA_VALUE_BEARING_STATUSES = ("MEASURED",)
MA_FRAME_STATUSES = ("OBSERVING", "UNAVAILABLE")
MA_DOMAIN_STATUSES = ("BADMINTON", "NON_BADMINTON", "DOMAIN_NOT_DECLARED")
MA_SECTIONS = ("observation_summary", "rally_summary", "player_track_summary",
               "court_observation_summary", "player_movement_summary", "contact_summary",
               "attribution_summary", "shot_summary", "match_observability",
               "match_interpretation")
# Match facts this layer must never manufacture.
MA_FORBIDDEN_KEYS = (
    "rally_winner", "point_winner", "match_winner", "shot_winner", "winner", "score",
    "point_score", "games_won", "sets_won", "player_shot_count", "player_hit_count",
    "player_contact_count", "player_possession", "shot_distribution", "smash_count",
    "clear_count", "drop_count", "serve_count", "unforced_error", "unforced_errors",
    "forced_error", "tactical_effectiveness", "tactical_pattern", "dominance",
    "player_dominance", "fatigue", "endurance_ranking", "match_quality", "quality_score",
    "player_ranking", "cross_clip_comparison")
# Court-space metrics that require BOTH a validated court AND a declared badminton domain.
MA_COURT_METRICS = (("player_movement_summary", "court_distance_summary"),
                    ("player_movement_summary", "court_speed_summary"))


def _validate_match_analytics(rec: dict, bad) -> None:
    """
    The per-frame node. Small on purpose: the match record lives in the manifest.

      1. the frame node never asserts a validated match analytic
      2. the domain status is one of the three declared values
      3. no match-fact key anywhere in the node
    """
    node = (rec.get("system") or {}).get("match_analytics")
    if node is None:
        return
    if not isinstance(node, dict):
        bad("system.match_analytics must be a mapping")
        return
    for k in ("schema_version", "policy_version", "status", "validation_status",
              "domain_status", "reason_codes"):
        if k not in node:
            bad(f"match_analytics missing {k!r}")
    if node.get("status") not in MA_FRAME_STATUSES:
        bad(f"match_analytics.status {node.get('status')!r} not in {MA_FRAME_STATUSES}")
    if node.get("validation_status") != "NOT_VALIDATED":
        bad(f"match_analytics.validation_status must be NOT_VALIDATED while no annotated "
            f"match-level ground truth exists, got {node.get('validation_status')!r}")
    if node.get("domain_status") not in MA_DOMAIN_STATUSES:
        bad(f"match_analytics.domain_status {node.get('domain_status')!r} not in "
            f"{MA_DOMAIN_STATUSES}")
    hits = _ma_forbidden_hits(node)
    if hits:
        bad(f"match_analytics carries the forbidden key(s) {hits} - this layer aggregates "
            f"observations and never emits a score, a winner, a point, a player contact "
            f"count or a tactical pattern")


def _ma_forbidden_hits(node) -> list:
    """
    Forbidden keys actually present as CLAIMS.

    A cell that exists solely to say "this is UNAVAILABLE and here is why" is not a claim.
    Without that carve-out the layer could not state, in the record itself, that it does not
    produce a score - it would have to stay silent, and silence is what a consumer misreads.
    """
    hits = []

    def walk(obj, key=None):
        if isinstance(obj, dict):
            if key in MA_FORBIDDEN_KEYS:
                declared_absent = (
                    obj.get("value") is None
                    and obj.get("measurement_status") in MA_MEASUREMENT_STATUSES
                    and obj.get("measurement_status") not in MA_VALUE_BEARING_STATUSES)
                if not declared_absent:
                    hits.append(key)
                return
            for k, v in obj.items():
                walk(v, k)
        elif isinstance(obj, list):
            for v in obj:
                walk(v, key)
        else:
            if key in MA_FORBIDDEN_KEYS and obj is not None:
                hits.append(key)

    walk(node)
    return sorted(set(hits))


def validate_match_analytics_record(rec: dict) -> dict:
    """
    PUBLIC. Validate the aggregate MATCH_ANALYTICS record. Returns the record.

    THE INVARIANTS THAT CARRY THE CONTRACT
      1. a numeric value may coexist ONLY with MEASURED - never with MISSING, UNAVAILABLE,
         AMBIGUOUS, NOT_VALIDATED or NOT_COMPARABLE
      2. every metric carries value, unit, measurement_status AND provenance
      3. MATCH_ANALYTICS_ACCURACY is NOT_MEASURED and validation_status is NOT_VALIDATED
      4. score, winner and tactical statuses carry no value, ever
      5. court-space metrics carry a value only when badminton semantics are permitted
      6. no match-fact key anywhere in the tree
      7. `generated_at` is null - a wall clock would make two identical runs differ
    """
    def bad(msg):
        raise SchemaError(f"match_analytics_record {rec.get('analysis_id')!r}: {msg}")

    if not isinstance(rec, dict):
        raise SchemaError("match_analytics_record must be a mapping")
    for k in ("schema_version", "policy_version", "video_id", "analysis_id",
              "domain_status", "domain", "MATCH_ANALYTICS_ACCURACY", "provenance",
              "reason_codes", "validation_status", "generated_at",
              "measurement_status_summary", "upstream_status_propagation", *MA_SECTIONS):
        if k not in rec:
            bad(f"missing key {k!r}")

    # ---- 6, checked EARLY and on its own terms. A forbidden claim must be refused for
    # being a forbidden claim, not incidentally by a downstream count disagreeing.
    hits = _ma_forbidden_hits(rec)
    if hits:
        bad(f"record carries the forbidden key(s) {hits} - this layer never emits a score, "
            f"a winner, a point, a player contact count, a shot distribution, a tactical "
            f"pattern, a fatigue index or a quality score")

    # ---- 3
    if rec.get("MATCH_ANALYTICS_ACCURACY") != "NOT_MEASURED":
        bad("MATCH_ANALYTICS_ACCURACY must be NOT_MEASURED - no independently annotated "
            "match-level ground truth exists in this repository")
    if rec.get("validation_status") != "NOT_VALIDATED":
        bad("validation_status must be NOT_VALIDATED")
    # ---- 7
    if rec.get("generated_at") is not None:
        bad("generated_at must be null - a wall-clock stamp makes two identical runs "
            "produce different bytes")

    if rec.get("domain_status") not in MA_DOMAIN_STATUSES:
        bad(f"domain_status {rec.get('domain_status')!r} not in {MA_DOMAIN_STATUSES}")
    domain = rec.get("domain") or {}
    if domain.get("declared") not in (True, False):
        bad("domain.declared must be an explicit boolean")
    badminton = domain.get("badminton_semantics_permitted")
    if badminton not in (True, False):
        bad("domain.badminton_semantics_permitted must be an explicit boolean")
    if badminton and rec.get("domain_status") != "BADMINTON":
        bad("badminton semantics are permitted but domain_status is not BADMINTON")

    # ---- 1 and 2
    counts = {s: 0 for s in MA_MEASUREMENT_STATUSES}
    for name in MA_SECTIONS:
        sec = rec.get(name)
        if not isinstance(sec, dict):
            bad(f"{name} must be a mapping of metric name -> cell")
            continue
        for key, cell in sec.items():
            if not isinstance(cell, dict) or "measurement_status" not in cell \
                    or "value" not in cell or "unit" not in cell:
                bad(f"{name}.{key} is not a metric cell (needs value, unit, "
                    f"measurement_status, provenance)")
                continue
            st = cell["measurement_status"]
            if st not in MA_MEASUREMENT_STATUSES:
                bad(f"{name}.{key} measurement_status {st!r} not in "
                    f"{MA_MEASUREMENT_STATUSES}")
                continue
            counts[st] += 1
            if "provenance" not in cell or not cell["provenance"]:
                bad(f"{name}.{key} carries no provenance - a metric whose origin cannot be "
                    f"traced cannot be audited, and that applies to an absent metric too")
            if st not in MA_VALUE_BEARING_STATUSES:
                if cell["value"] is not None:
                    bad(f"{name}.{key} is {st} but carries the value {cell['value']!r} - "
                        f"a numeric value must never coexist with MISSING, UNAVAILABLE, "
                        f"AMBIGUOUS, NOT_VALIDATED or NOT_COMPARABLE")
                if not cell.get("reason"):
                    bad(f"{name}.{key} is {st} without a reason - a metric that is absent "
                        f"with no stated cause cannot be audited")
            else:
                if cell["value"] is None:
                    bad(f"{name}.{key} claims {st} but carries no value")
                _ma_assert_finite(cell["value"], f"{name}.{key}", bad)

    # ---- 4
    interp = rec.get("match_interpretation") or {}
    for key in ("score_status", "winner_status", "tactical_status"):
        cell = interp.get(key) or {}
        if cell.get("value") is not None:
            bad(f"match_interpretation.{key} carries a value. A score, a winner and a "
                f"tactic are precisely what this layer exists not to manufacture.")
    pcs = interp.get("performance_comparison_status") or {}
    if pcs.get("measurement_status") != "NOT_COMPARABLE":
        bad("match_interpretation.performance_comparison_status must be NOT_COMPARABLE "
            "while no validated cross-video identity layer exists")

    # ---- 5
    if not badminton:
        for section, key in MA_COURT_METRICS:
            cell = (rec.get(section) or {}).get(key) or {}
            if cell.get("value") is not None:
                bad(f"{section}.{key} carries a value while badminton semantics are not "
                    f"permitted - court-space metrics require BOTH a validated court and a "
                    f"declared badminton domain")

    summary = rec.get("measurement_status_summary") or {}
    for s in MA_MEASUREMENT_STATUSES:
        k = f"{s.lower()}_count"
        if k not in summary:
            bad(f"measurement_status_summary missing {k!r}")
        elif summary[k] != counts[s]:
            bad(f"measurement_status_summary.{k} disagrees with the record it summarises "
                f"({summary[k]} vs {counts[s]})")

    prop = rec.get("upstream_status_propagation")
    if not isinstance(prop, dict) or not prop:
        bad("upstream_status_propagation must be a non-empty mapping - a match record that "
            "does not say what state its inputs were in cannot be interpreted")

    provenance = rec.get("provenance") or {}
    for k in ("upstream_components", "upstream_statuses", "configuration_digest",
              "model_digests", "source_frame_range", "video_digest"):
        if k not in provenance:
            bad(f"provenance missing {k!r}")
    return rec


def _ma_assert_finite(value, path, bad) -> None:
    if isinstance(value, bool) or isinstance(value, str):
        return
    if isinstance(value, (int, float)):
        if not _finite(value):
            bad(f"{path} value is not finite: {value!r}")
        return
    if isinstance(value, dict):
        for k, v in value.items():
            _ma_assert_finite(v, f"{path}.{k}", bad)
        return
    if isinstance(value, (list, tuple)):
        for i, v in enumerate(value):
            _ma_assert_finite(v, f"{path}[{i}]", bad)
        return
    bad(f"{path} value of type {type(value).__name__} is not serialisable as a metric")
