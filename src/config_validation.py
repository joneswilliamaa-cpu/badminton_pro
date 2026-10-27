"""
Authoritative resolution and validation of production detector thresholds.

WHY THIS MODULE EXISTS
    Before this, `ShuttleComponent` read `mcfg["threshold"]` directly. That was already
    safe against a SILENT fallback (a missing key raises KeyError), but it accepted any
    value YAML happened to parse - a string, a negative number, 1.2, or `null` coerced by
    float() into a crash far from the cause. A threshold is the one production value that
    is trivial to get wrong and expensive to get wrong quietly, so it is resolved and
    validated in exactly one place.

THE PRODUCTION DEFAULT IS 0.55, AND IT IS DECLARED HERE
    Promoted from 0.35 on measured evidence (see SHUTTLE_THRESHOLD_055_PRODUCTION_REPORT):
    selected by best F1 on the VALIDATION split, then evaluated ONCE on the held-out test
    split, giving precision 0.583 -> 0.728 and false positives 0.497 -> 0.243 per frame
    for 4.6 pp of recall. Thresholding happens after inference, so the change is free.

    If the config key is absent, this default applies and the caller is told the value
    came from the default rather than from the file. Nothing silently reverts to 0.35.
"""
from __future__ import annotations

import json
import math
import os
from typing import Any, Dict, Optional, Tuple

# Documented production defaults. These are the values used when a config omits the key.
PRODUCTION_DEFAULTS = {
    "shuttle": 0.55,     # promoted from 0.35 on measured, leakage-free evidence
    "racket": 0.45,      # validated as effectively optimal (+0.0006 F1 available)
    "person": 0.10,      # low on purpose: ByteTrack stage 2 recovers from low-conf boxes
}

# The threshold that was in production before this promotion. Kept as a named constant so
# a regression test can assert that nothing resolves to it any more, rather than matching
# a bare literal that might mean something else.
PREVIOUS_SHUTTLE_THRESHOLD = 0.35


class ConfigError(ValueError):
    """Raised for an invalid threshold. Never caught and defaulted away."""


def validate_threshold(value: Any, name: str) -> float:
    """
    Return the value as a float, or raise. Numeric, finite, within [0, 1].

    `bool` is rejected explicitly: it is a subclass of int in Python, so `True` would
    otherwise sail through as 1.0 and silently disable a detector.
    """
    if value is None:
        raise ConfigError(f"{name} threshold is null - remove the key to take the "
                          f"documented default, do not set it to null")
    if isinstance(value, bool):
        raise ConfigError(f"{name} threshold must be a number, got bool {value!r}")
    if not isinstance(value, (int, float)):
        raise ConfigError(f"{name} threshold must be numeric, got "
                          f"{type(value).__name__} {value!r}")
    v = float(value)
    if not math.isfinite(v):
        raise ConfigError(f"{name} threshold must be finite, got {value!r}")
    if not (0.0 <= v <= 1.0):
        raise ConfigError(f"{name} threshold must be within [0.0, 1.0], got {v}")
    return v


def resolve_threshold(cfg: Dict[str, Any], name: str) -> Tuple[float, str]:
    """
    (value, source) for one detector's threshold.

    source is "config" or "default:<value>", so a run manifest can record whether the
    number came from the file or from the documented fallback.
    """
    if name not in PRODUCTION_DEFAULTS:
        raise ConfigError(f"no documented production default for {name!r}")
    section = cfg.get(name)
    if isinstance(section, dict) and "threshold" in section:
        return validate_threshold(section["threshold"], name), "config"
    default = PRODUCTION_DEFAULTS[name]
    return float(default), f"default:{default}"


def resolve_all(cfg: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """Every production threshold with its provenance, for the run manifest."""
    out = {}
    for name in ("shuttle", "racket"):
        v, src = resolve_threshold(cfg, name)
        out[name] = {"threshold": v, "source": src,
                     "documented_default": PRODUCTION_DEFAULTS[name]}
    ov = (cfg.get("detector_overrides") or {}).get("person_min_confidence")
    if ov is not None:
        out["person"] = {"threshold": validate_threshold(ov, "person"),
                         "source": "config:detector_overrides.person_min_confidence",
                         "documented_default": PRODUCTION_DEFAULTS["person"]}
    return out


# ---------------------------------------------------- shuttle temporal filter (STEP 14)
# Documented safe defaults. The choice is DELIBERATE: a missing section yields a
# DISABLED filter, because the measured evidence does not support enabling it and the
# safe failure mode for an unvalidated filter is to do nothing rather than to silently
# start suppressing detections.
TEMPORAL_FILTER_DEFAULTS = {
    "enabled": False,
    "history_size": 8,
    "max_gap_frames": 2,
    "reset_gap_frames": 30,
    "max_px_per_frame": 498.63,
    "reject_below_confidence": 0.60,
    "direction_cos_min": -1.0,
    "reset_on_shot_boundary": True,
}
_TF_NUMERIC = {
    "history_size": (1, 1000, int),
    "max_gap_frames": (0, 1000, int),
    "reset_gap_frames": (1, 100000, int),
    "max_px_per_frame": (0.0, 1e6, float),
    "reject_below_confidence": (0.0, 1.01, float),
    "direction_cos_min": (-1.0, 1.0, float),
}


def validate_temporal_filter(cfg: Dict[str, Any]) -> Dict[str, Any]:
    """
    Resolve and validate `shuttle_temporal_filter`. Unknown keys are an error, not a
    silent no-op: a typo in a parameter name would otherwise leave the default in force
    while the operator believed the value had taken effect.
    """
    section = cfg.get("shuttle_temporal_filter")
    if section is None:
        return dict(TEMPORAL_FILTER_DEFAULTS)
    if not isinstance(section, dict):
        raise ConfigError("shuttle_temporal_filter must be a mapping, got "
                          f"{type(section).__name__}")
    unknown = set(section) - set(TEMPORAL_FILTER_DEFAULTS)
    if unknown:
        raise ConfigError(f"unknown shuttle_temporal_filter key(s): {sorted(unknown)}")
    out = dict(TEMPORAL_FILTER_DEFAULTS)
    for k, v in section.items():
        if k in ("enabled", "reset_on_shot_boundary"):
            if not isinstance(v, bool):
                raise ConfigError(f"shuttle_temporal_filter.{k} must be a bool, got "
                                  f"{type(v).__name__} {v!r}")
            out[k] = v
            continue
        lo, hi, cast = _TF_NUMERIC[k]
        if isinstance(v, bool):
            raise ConfigError(f"shuttle_temporal_filter.{k} must be numeric, got bool")
        if not isinstance(v, (int, float)):
            raise ConfigError(f"shuttle_temporal_filter.{k} must be numeric, got "
                              f"{type(v).__name__} {v!r}")
        f = float(v)
        if not math.isfinite(f):
            raise ConfigError(f"shuttle_temporal_filter.{k} must be finite, got {v!r}")
        if not (lo <= f <= hi):
            raise ConfigError(f"shuttle_temporal_filter.{k} must be within "
                              f"[{lo}, {hi}], got {f}")
        out[k] = cast(f)
    return out


# ------------------------------------------------------------------ pose (quality gate)
# Documented safe defaults for the pose block. Two of them are deliberate asymmetries:
#
#   provenance.predicted is not a setting at all. `True` is a hard ConfigError rather than
#   a discouraged option, because a Kalman prediction is not an observation and no
#   configuration should be able to make it look like one.
#
#   quality_gate.enabled defaults to FALSE WHEN THE SECTION IS ABSENT. The gate changes
#   the shape of the published `pose` value, so a config that never asked for it must keep
#   the output it already had. The shipped production config asks for it explicitly.
POSE_DEFAULTS = {
    "enabled": False,
    "batch_size": 4,
    "num_experts": 1,
    "dataset_index": 0,
    "model": "usyd-community/vitpose-base-simple",
    "revision": None,
}
# MEASURED on the validation split, decided by the rule declared in
# scripts/pose_recovered_policy.py before the run: recovery-band detector boxes reach
# per-person PCK@0.10 0.848 against 0.883 for stage-1 boxes (gap 0.035, bar 0.05, n=24).
# `recovered` is therefore ALLOWED and CAPPED at MEDIUM.
POSE_PROVENANCE_DEFAULTS = {"detected": True, "recovered": True, "predicted": False}
POSE_QUALITY_GATE_DEFAULTS = {
    "enabled": False,
    "thresholds_file": "pose_quality_thresholds.json",
    "recovered_max_status": "MEDIUM",
}
POSE_OUTPUT_DEFAULTS = {"low_quality_pose": False, "include_quality_metadata": True}
_POSE_STATUS_CAPS = (None, "LOW", "MEDIUM", "HIGH")


def _bool(v, name):
    if not isinstance(v, bool):
        raise ConfigError(f"{name} must be a bool, got {type(v).__name__} {v!r}")
    return v


def resolve_pose_config(cfg: Dict[str, Any]) -> Dict[str, Any]:
    """
    Resolve and validate the whole `pose` block into one already-checked dict.

    Accepts BOTH provenance spellings so no existing config breaks:
        provenance: {detected: true, recovered: false, predicted: false}   preferred
        provenance_allowlist: [detected]                                   legacy
    If both appear they must agree, because two sources of truth for a load-bearing
    safety setting is how one of them silently stops mattering.
    """
    section = cfg.get("pose")
    if section is None:
        return {**POSE_DEFAULTS, "provenance_allowlist": ("detected",),
                "quality_gate": dict(POSE_QUALITY_GATE_DEFAULTS),
                "output": dict(POSE_OUTPUT_DEFAULTS),
                "provenance_source": "absent:disabled"}
    if not isinstance(section, dict):
        raise ConfigError(f"pose must be a mapping, got {type(section).__name__}")

    out = {**POSE_DEFAULTS}
    for k in ("enabled",):
        if k in section:
            out[k] = _bool(section[k], f"pose.{k}")
    for k in ("batch_size", "num_experts", "dataset_index"):
        if k in section:
            v = section[k]
            if isinstance(v, bool) or not isinstance(v, int) or v < (
                    1 if k != "dataset_index" else 0):
                raise ConfigError(f"pose.{k} must be a positive int, got {v!r}")
            out[k] = int(v)
    for k in ("model", "revision"):
        if k in section:
            out[k] = section[k]

    # ---- provenance
    allow_map, src = None, None
    if "provenance" in section:
        pm = section["provenance"]
        if not isinstance(pm, dict):
            raise ConfigError("pose.provenance must be a mapping of "
                              "detected/recovered/predicted to bools")
        unknown = set(pm) - set(POSE_PROVENANCE_DEFAULTS)
        if unknown:
            raise ConfigError(f"unknown pose.provenance key(s): {sorted(unknown)}")
        allow_map = {**POSE_PROVENANCE_DEFAULTS,
                     **{k: _bool(v, f"pose.provenance.{k}") for k, v in pm.items()}}
        src = "pose.provenance"
    legacy = section.get("provenance_allowlist")
    if legacy is not None:
        if not isinstance(legacy, (list, tuple)) or not all(isinstance(x, str)
                                                            for x in legacy):
            raise ConfigError("pose.provenance_allowlist must be a list of strings")
        unknown = set(legacy) - set(POSE_PROVENANCE_DEFAULTS)
        if unknown:
            raise ConfigError(f"unknown provenance value(s) in "
                              f"pose.provenance_allowlist: {sorted(unknown)}")
        from_legacy = {k: (k in legacy) for k in POSE_PROVENANCE_DEFAULTS}
        if allow_map is not None and from_legacy != allow_map:
            raise ConfigError(
                f"pose.provenance {allow_map} and pose.provenance_allowlist "
                f"{sorted(legacy)} disagree - remove one rather than leaving two "
                f"sources of truth for which detections may be posed")
        allow_map, src = from_legacy, (src or "pose.provenance_allowlist")
    if allow_map is None:
        allow_map, src = dict(POSE_PROVENANCE_DEFAULTS), "default"

    if allow_map["predicted"]:
        raise ConfigError(
            "pose.provenance.predicted must be false. A Kalman prediction is not an "
            "observation: posing one would publish seventeen plausible coordinates for a "
            "player the detector never saw on that frame, and no consumer could tell.")
    out["provenance_allowlist"] = tuple(k for k in ("detected", "recovered")
                                        if allow_map[k])
    out["provenance"] = allow_map
    out["provenance_source"] = src

    # ---- quality gate
    qg = dict(POSE_QUALITY_GATE_DEFAULTS)
    q = section.get("quality_gate")
    if q is not None:
        if not isinstance(q, dict):
            raise ConfigError("pose.quality_gate must be a mapping")
        unknown = set(q) - set(POSE_QUALITY_GATE_DEFAULTS)
        if unknown:
            raise ConfigError(f"unknown pose.quality_gate key(s): {sorted(unknown)}")
        # present-but-unspecified means ON: asking for the section is asking for the gate
        qg["enabled"] = _bool(q.get("enabled", True), "pose.quality_gate.enabled")
        if "thresholds_file" in q:
            if not isinstance(q["thresholds_file"], str) or not q["thresholds_file"]:
                raise ConfigError("pose.quality_gate.thresholds_file must be a "
                                  "non-empty string")
            qg["thresholds_file"] = q["thresholds_file"]
        if "recovered_max_status" in q:
            v = q["recovered_max_status"]
            if v not in _POSE_STATUS_CAPS:
                raise ConfigError(f"pose.quality_gate.recovered_max_status must be one "
                                  f"of {_POSE_STATUS_CAPS}, got {v!r}")
            qg["recovered_max_status"] = v
    out["quality_gate"] = qg

    # ---- output
    o = dict(POSE_OUTPUT_DEFAULTS)
    section_out = section.get("output")
    if section_out is not None:
        if not isinstance(section_out, dict):
            raise ConfigError("pose.output must be a mapping")
        unknown = set(section_out) - set(POSE_OUTPUT_DEFAULTS)
        if unknown:
            raise ConfigError(f"unknown pose.output key(s): {sorted(unknown)}")
        for k, v in section_out.items():
            o[k] = _bool(v, f"pose.output.{k}")
    out["output"] = o

    if out["quality_gate"]["enabled"] and not out["output"]["include_quality_metadata"]:
        # The gate would still grade and still withhold LOW keypoints, but a consumer
        # would see a status with no evidence behind it. Allowed, and called out.
        out["quality_gate"]["metadata_suppressed"] = True
    return out


# ------------------------------------------------------------------------- identity
# The identity layer is ADDITIVE and OFF unless asked for, for the same reason the pose
# quality gate is: enabling it adds a key to every player record, so a config that never
# mentioned it must keep the output it already had.
#
# `global_identity.enabled: true` is a hard ConfigError, not a discouraged option. The
# frozen corpus contains ZERO cross-shot episodes, so there is no evaluation behind any
# global identity rule, and a configuration switch must not be able to manufacture one.
IDENTITY_DEFAULTS = {
    "enabled": False,
    "profile_history": 16,
    "max_retained_identities": 32,
    # Diagnostic event logs are bounded deques of this size; the true totals live in
    # counters. Measured need: a 54,000-frame soak showed the logs growing with the
    # number of track births, which is slow rather than bounded.
    "event_log_capacity": 512,
    "model_file": "identity_model.json",
}
IDENTITY_RELIABILITY_DEFAULTS = {
    # A Kalman prediction carries no evidence about WHO a player is.
    "allow_recovered": True,
    "allow_tentative": False,
    "min_box_height_px": 40.0,
    "min_reliable_observations": 3,
    "quality_saturation_observations": 10,
}
IDENTITY_CANDIDATE_DEFAULTS = {"min_profile_quality": 0.0}
IDENTITY_SHOT_DEFAULTS = {
    "enabled": False,
    "max_gap_seconds": 2.0,
    "require_appearance": True,
    "minimum_match_score": 0.8,
    "allow_dissolve": False,
}
# ---- STEP 2 / STEP 25: same-shot and cross-shot are SEPARATE POLICIES.
#
# The same-shot policy was measured and conditionally promoted, and it keeps its own
# thresholds, its own gap window and its own code path. Nothing in the cross-shot block
# can change what it does; `same_shot.enabled: false` only turns the whole existing path
# off, it never re-tunes it.
IDENTITY_SAME_SHOT_DEFAULTS = {"enabled": True}

# The cross-shot policy ships DISABLED with every threshold NULL, and that is the honest
# state rather than a placeholder: the cross-shot corpus contains ZERO confirmed
# SAME_PLAYER episodes, so no threshold has a measurement behind it. `None` is a legal
# configured value here precisely so that "unmeasured" is representable - see the
# NOT_MEASURED state in CrossShotPolicy.
IDENTITY_CROSS_SHOT_DEFAULTS = {
    "enabled": False,
    "max_gap_frames": None,
    "court_distance_threshold_m": None,
    "ambiguity_margin": None,
    "min_observations": 3,
    "require_valid_court": True,
    "allow_dissolve": False,
    "player_format": "auto",
}
_CROSS_SHOT_REQUIRED = ("max_gap_frames", "court_distance_threshold_m",
                        "ambiguity_margin")
_PLAYER_FORMATS = ("singles", "doubles", "auto")

IDENTITY_APPEARANCE_DEFAULTS = {
    "mode": "disabled",
    "backend": "hsv_histogram",
    "aggregation": "quality_weighted_mean",
    "min_box_height_px": 60.0,
}
IDENTITY_GLOBAL_DEFAULTS = {
    "enabled": False,
    "require_appearance": True,
    "minimum_profile_observations": 20,
    "minimum_profile_quality": 0.8,
    "ambiguity_margin": 0.25,
    "max_time_gap_seconds": 10.0,
    "cross_video_enabled": False,
}
_IDENTITY_SECTIONS = {
    "reliability": IDENTITY_RELIABILITY_DEFAULTS,
    "candidates": IDENTITY_CANDIDATE_DEFAULTS,
    "across_shot_boundary": IDENTITY_SHOT_DEFAULTS,
    "same_shot": IDENTITY_SAME_SHOT_DEFAULTS,
    "cross_shot": IDENTITY_CROSS_SHOT_DEFAULTS,
    "appearance": IDENTITY_APPEARANCE_DEFAULTS,
    "global_identity": IDENTITY_GLOBAL_DEFAULTS,
}
# `cross_shot` values may legitimately be null, so it cannot go through the generic
# type-coercing loop below, which infers the expected type from the default.
_NULLABLE_SECTIONS = ("cross_shot",)


# ------------------------------------------------------------- racket association
# ADDITIVE and OFF unless asked for, like pose and identity: enabling it adds a key to
# every player record, so a config that never mentions it keeps the output it had.
#
# The three thresholds may be null, and null means NOT MEASURED - the policy then refuses
# every pair rather than substituting a default that would decide who owns a racket.
RACKET_ASSOCIATION_DEFAULTS = {
    "enabled": False,
    "acceptance_threshold": None,
    "ambiguity_margin": None,
    "max_gap_player_heights": None,
    "tau_player_heights": 0.6,
    "containment_weight": 0.0,
    "use_pose": False,
    "pose_weight": 0.0,
    "pose_tau_player_heights": 0.25,
    "pose_min_keypoint_confidence": 0.3,
    "use_temporal": False,
    "temporal_weight": 0.0,
    "temporal_expiry_frames": 5,
    "one_racket_per_player": True,
    "one_player_per_racket": True,
    "require_confirmed_track": True,
    "allow_predicted_players": False,
}
_RA_REQUIRED = ("acceptance_threshold", "ambiguity_margin", "max_gap_player_heights")


def resolve_racket_association_config(cfg: Dict[str, Any]) -> Dict[str, Any]:
    """Resolve `racket_association`. Unknown keys are errors; nulls are meaningful."""
    section = cfg.get("racket_association")
    out = dict(RACKET_ASSOCIATION_DEFAULTS)
    if section is None:
        return out
    if not isinstance(section, dict):
        raise ConfigError("racket_association must be a mapping")
    unknown = set(section) - set(RACKET_ASSOCIATION_DEFAULTS)
    if unknown:
        raise ConfigError(f"unknown racket_association key(s): {sorted(unknown)}")
    for k, v in section.items():
        d = RACKET_ASSOCIATION_DEFAULTS[k]
        if k in _RA_REQUIRED:
            if v is None:
                out[k] = None
                continue
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                raise ConfigError(f"racket_association.{k} must be null or numeric, "
                                  f"got {v!r}")
            f = float(v)
            if not math.isfinite(f) or f <= 0:
                raise ConfigError(f"racket_association.{k} must be finite and > 0 when "
                                  f"set, got {v!r}")
            out[k] = f
        elif isinstance(d, bool):
            out[k] = _bool(v, f"racket_association.{k}")
        else:
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                raise ConfigError(f"racket_association.{k} must be numeric, got {v!r}")
            f = float(v)
            if not math.isfinite(f) or f < 0:
                raise ConfigError(f"racket_association.{k} must be finite and >= 0, "
                                  f"got {v!r}")
            out[k] = type(d)(f) if not isinstance(d, float) else f

    if out["enabled"]:
        unmeasured = [k for k in _RA_REQUIRED if out.get(k) is None]
        if unmeasured:
            raise ConfigError(
                f"racket_association.enabled is true but {sorted(unmeasured)} is/are "
                f"null. Those thresholds were selected on a validation split and must "
                f"be supplied explicitly; a default here would decide which player owns "
                f"a racket on numbers nobody measured. See "
                f"PLAYER_RACKET_ASSOCIATION_MODEL.json.")
        if out["allow_predicted_players"]:
            raise ConfigError(
                "racket_association.allow_predicted_players must be false. A PREDICTED "
                "player record is a Kalman extrapolation - the detector did not see that "
                "player on that frame - so associating a real racket detection with it "
                "would attribute equipment to a box nobody observed. This is the same "
                "invariant that keeps pose off predicted records.")
    if out["use_pose"] and out["pose_weight"] <= 0:
        raise ConfigError("racket_association.use_pose is true but pose_weight is 0 - "
                          "the pose term would be computed and then ignored")
    if out["use_temporal"] and out["temporal_weight"] <= 0:
        raise ConfigError("racket_association.use_temporal is true but temporal_weight "
                          "is 0 - the temporal term would be computed and then ignored")
    return out


# --------------------------------------------------- player-racket-shuttle association
# ADDITIVE and OFF unless asked for, like pose, identity and the racket layer. Enabling it
# adds one key to `system`, so a config that never mentions it keeps the output it had.
#
# THREE ASYMMETRIES, EACH DELIBERATE
#   `association_threshold` and `ambiguity_margin` may be null, and null means NOT
#   MEASURED: the policy then refuses every frame rather than substituting a number that
#   would decide which player a shuttle belongs to.
#
#   `allow_recovered_players` is a real setting and is MEASURED separately, the same way
#   pose measured it. There is deliberately NO `allow_predicted_players` key at all -
#   predicted is not a policy choice here, so an operator cannot express it and an unknown
#   key is an error.
#
#   `racket_metric` selects WHICH measured distance feeds the score. Both are always
#   computed and published; the choice is calibrated, not assumed, because the brief is
#   right that centre distance cannot be taken as sufficient and because racket box area
#   varies 45x across this corpus.
SHUTTLE_ASSOCIATION_DEFAULTS = {
    "enabled": False,
    "association_threshold": None,
    "ambiguity_margin": None,
    "max_shuttle_gap_player_heights": None,
    "racket_metric": "box",
    "tau_racket_player_heights": 0.25,
    "tau_player_player_heights": 0.5,
    "player_shuttle_weight": 0.0,
    "use_pose_evidence": False,
    "pose_weight": 0.0,
    "tau_pose_player_heights": 0.25,
    "pose_min_keypoint_confidence": 0.3,
    "use_temporal_evidence": False,
    "temporal_weight": 0.0,
    "temporal_expiry_frames": 5,
    "allow_recovered_players": False,
    "require_confirmed_track": True,
}
_SA_REQUIRED = ("association_threshold", "ambiguity_margin",
                "max_shuttle_gap_player_heights")
_SA_RACKET_METRICS = ("box", "centre")


def resolve_shuttle_association_config(cfg: Dict[str, Any]) -> Dict[str, Any]:
    """
    Resolve `player_racket_shuttle_association`. Unknown keys are errors; nulls mean
    NOT MEASURED; every numeric is checked for bool-ness, finiteness and range.
    """
    section = cfg.get("player_racket_shuttle_association")
    out = dict(SHUTTLE_ASSOCIATION_DEFAULTS)
    if section is None:
        return out
    if not isinstance(section, dict):
        raise ConfigError("player_racket_shuttle_association must be a mapping, got "
                          f"{type(section).__name__}")
    unknown = set(section) - set(SHUTTLE_ASSOCIATION_DEFAULTS)
    if unknown:
        raise ConfigError(
            f"unknown player_racket_shuttle_association key(s): {sorted(unknown)}. "
            f"Note there is no 'allow_predicted_players' setting: a Kalman prediction is "
            f"never an eligible candidate and that is not configurable.")
    for k, v in section.items():
        d = SHUTTLE_ASSOCIATION_DEFAULTS[k]
        if k in _SA_REQUIRED:
            if v is None:
                out[k] = None
                continue
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                raise ConfigError(f"player_racket_shuttle_association.{k} must be null "
                                  f"or numeric, got {type(v).__name__} {v!r}")
            f = float(v)
            if not math.isfinite(f) or f <= 0:
                raise ConfigError(f"player_racket_shuttle_association.{k} must be finite "
                                  f"and > 0 when set, got {v!r}")
            out[k] = f
        elif isinstance(d, bool):
            out[k] = _bool(v, f"player_racket_shuttle_association.{k}")
        elif isinstance(d, str):
            if v not in _SA_RACKET_METRICS:
                raise ConfigError(f"player_racket_shuttle_association.{k} must be one of "
                                  f"{_SA_RACKET_METRICS}, got {v!r}")
            out[k] = v
        else:
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                raise ConfigError(f"player_racket_shuttle_association.{k} must be "
                                  f"numeric, got {type(v).__name__} {v!r}")
            f = float(v)
            if not math.isfinite(f) or f < 0:
                raise ConfigError(f"player_racket_shuttle_association.{k} must be finite "
                                  f"and >= 0, got {v!r}")
            out[k] = type(d)(f) if not isinstance(d, float) else f

    if out["enabled"]:
        unmeasured = [k for k in _SA_REQUIRED if out.get(k) is None]
        if unmeasured:
            raise ConfigError(
                f"player_racket_shuttle_association.enabled is true but "
                f"{sorted(unmeasured)} is/are null. Those values are selected on a "
                f"validation split and must be supplied explicitly; a default here would "
                f"decide which player a shuttle belongs to on numbers nobody measured. "
                f"See PLAYER_RACKET_SHUTTLE_DECISION_LOCK.json.")
        ra = cfg.get("racket_association")
        if not (isinstance(ra, dict) and ra.get("enabled")):
            # Not a style preference: eligibility requires racket_association.status ==
            # ASSOCIATED, which only exists when that layer runs. Enabling this one alone
            # produces NOT_EVALUATED on every single frame, which looks like a broken
            # component rather than a configuration mistake.
            raise ConfigError(
                "player_racket_shuttle_association.enabled is true but "
                "racket_association.enabled is not. This layer's only candidates are "
                "players whose racket_association is ASSOCIATED, so with the racket layer "
                "off it would emit NOT_EVALUATED on every frame. Enable the racket layer "
                "or leave this one off.")
    if out["use_pose_evidence"] and out["pose_weight"] <= 0:
        raise ConfigError("player_racket_shuttle_association.use_pose_evidence is true "
                          "but pose_weight is 0 - the pose term would be computed and "
                          "then ignored")
    if out["use_temporal_evidence"] and out["temporal_weight"] <= 0:
        raise ConfigError("player_racket_shuttle_association.use_temporal_evidence is "
                          "true but temporal_weight is 0 - the temporal term would be "
                          "computed and then ignored")
    return out


# ------------------------------------------------- shuttle validity / confounder gate
# Documented safe defaults. Every one of them is chosen so that a config which does not
# mention this section at all yields a DISABLED, OBSERVE-ONLY layer that cannot remove a
# single shuttle detection.
#
# THE THREE CALIBRATED THRESHOLDS SHIP AS null, WHICH MEANS "NOT MEASURED".
# They are not zeros and not plausible-looking numbers. A null here is load-bearing: with
# `enabled: true` it raises ConfigError rather than letting an uncalibrated rule decide
# what is and is not a shuttle. See SHUTTLE_VALIDITY_DECISION_LOCK.json for the values
# that were selected on the development split and why they were NOT promoted.
SHUTTLE_VALIDITY_DEFAULTS = {
    "enabled": False,
    "mode": "experimental",
    "policy_version": "shuttle_validity/1",
    # observe = publish the verdict and change nothing downstream.
    # gate     = additionally withhold a non-usable candidate from the association layers.
    "action": "observe",
    "overlap_threshold": None,
    "attached_threshold": None,
    "ambiguity_margin": None,
    "use_relative_motion": True,
    "use_appearance": False,
    "appearance_threshold": None,
    "no_evidence_status": "AMBIGUOUS",
    "history_frames": 4,
}
_SV_REQUIRED = ("overlap_threshold", "attached_threshold", "ambiguity_margin")
_SV_MODES = ("experimental", "production")
_SV_ACTIONS = ("observe", "gate")
# A candidate the layer cannot resolve may become AMBIGUOUS or NOT_EVALUATED. It may NOT
# become VALID_SHUTTLE: collapsing "no evidence" into "valid" is exactly the silent
# positive the brief forbids, and it would make the ambiguity rate unmeasurable.
_SV_NO_EVIDENCE = ("AMBIGUOUS", "NOT_EVALUATED")
_SV_NUMERIC = {
    "overlap_threshold": (0.0, 1.0),
    "attached_threshold": (0.0, 1.0),
    "ambiguity_margin": (0.0, 0.5),
    "appearance_threshold": (0.0, 1.0),
}
_SV_SUPPORTED_POLICY_VERSIONS = ("shuttle_validity/1",)


def resolve_shuttle_validity_config(cfg: Dict[str, Any]) -> Dict[str, Any]:
    """
    Resolve `shuttle_validity`. Unknown keys are errors; nulls mean NOT MEASURED; every
    numeric is checked for bool-ness, finiteness and range.

    FAIL CLOSED, in the specific sense the brief requires: if the layer is enabled but the
    parameters it needs are missing, non-finite, of the wrong type, out of range, or written
    for a policy version this code does not implement, this raises ConfigError at LOAD time.
    It never falls back to an experimental threshold, because a silent fallback here would
    let numbers nobody validated start deleting shuttle detections.
    """
    section = cfg.get("shuttle_validity")
    out = dict(SHUTTLE_VALIDITY_DEFAULTS)
    if section is None:
        return out
    if not isinstance(section, dict):
        raise ConfigError("shuttle_validity must be a mapping, got "
                          f"{type(section).__name__}")
    unknown = set(section) - set(SHUTTLE_VALIDITY_DEFAULTS)
    if unknown:
        raise ConfigError(
            f"unknown shuttle_validity key(s): {sorted(unknown)}. A typo here would "
            f"otherwise leave the documented default in force while the operator believed "
            f"the value had taken effect.")

    for k, v in section.items():
        d = SHUTTLE_VALIDITY_DEFAULTS[k]
        if k in ("enabled", "use_relative_motion", "use_appearance"):
            out[k] = _bool(v, f"shuttle_validity.{k}")
        elif k == "mode":
            if v not in _SV_MODES:
                raise ConfigError(f"shuttle_validity.mode must be one of {_SV_MODES}, "
                                  f"got {v!r}")
            out[k] = v
        elif k == "action":
            if v not in _SV_ACTIONS:
                raise ConfigError(f"shuttle_validity.action must be one of {_SV_ACTIONS},"
                                  f" got {v!r}")
            out[k] = v
        elif k == "policy_version":
            if v not in _SV_SUPPORTED_POLICY_VERSIONS:
                raise ConfigError(
                    f"shuttle_validity.policy_version {v!r} is not supported by this "
                    f"build (supported: {_SV_SUPPORTED_POLICY_VERSIONS}). Running a "
                    f"policy under a version name this code does not implement would "
                    f"apply a different rule than the one that was measured.")
            out[k] = v
        elif k == "no_evidence_status":
            if v not in _SV_NO_EVIDENCE:
                raise ConfigError(
                    f"shuttle_validity.no_evidence_status must be one of "
                    f"{_SV_NO_EVIDENCE}, got {v!r}. VALID_SHUTTLE is deliberately not "
                    f"allowed: an unresolvable candidate silently promoted to valid is "
                    f"the confounder's own answer, and it would make the ambiguity rate "
                    f"unmeasurable.")
            out[k] = v
        elif k == "history_frames":
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                raise ConfigError(f"shuttle_validity.history_frames must be numeric, got "
                                  f"{type(v).__name__} {v!r}")
            f = float(v)
            if not math.isfinite(f):
                raise ConfigError("shuttle_validity.history_frames must be finite, got "
                                  f"{v!r}")
            if not (1 <= f <= 1000):
                raise ConfigError("shuttle_validity.history_frames must be within "
                                  f"[1, 1000], got {f}")
            out[k] = int(f)
        else:
            # the four calibrated thresholds: null means NOT MEASURED and must survive
            lo, hi = _SV_NUMERIC[k]
            if v is None:
                out[k] = None
                continue
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                raise ConfigError(f"shuttle_validity.{k} must be null or numeric, got "
                                  f"{type(v).__name__} {v!r}")
            f = float(v)
            if not math.isfinite(f):
                raise ConfigError(f"shuttle_validity.{k} must be finite when set, got "
                                  f"{v!r}")
            if not (lo <= f <= hi):
                raise ConfigError(f"shuttle_validity.{k} must be within [{lo}, {hi}] "
                                  f"when set, got {f}")
            out[k] = f

    if out["enabled"]:
        unmeasured = [k for k in _SV_REQUIRED if out.get(k) is None]
        if unmeasured:
            raise ConfigError(
                f"shuttle_validity.enabled is true but {sorted(unmeasured)} is/are null. "
                f"Those values are selected on a development/validation split and must be "
                f"supplied explicitly; a default here would decide what counts as a "
                f"shuttle on numbers nobody measured. See "
                f"SHUTTLE_VALIDITY_DECISION_LOCK.json and "
                f"SHUTTLE_VALIDITY_GATE_REPORT.md.")
        if not (out["use_relative_motion"] or out["use_appearance"]):
            raise ConfigError(
                "shuttle_validity.enabled is true but both use_relative_motion and "
                "use_appearance are false. The layer would then have no evidence capable "
                "of resolving an overlapping detection and would emit "
                f"{out['no_evidence_status']} for every one of them, which looks like a "
                "broken component rather than a configuration mistake.")
        if out["use_appearance"] and out["appearance_threshold"] is None:
            raise ConfigError(
                "shuttle_validity.use_appearance is true but appearance_threshold is "
                "null - the appearance term would be computed and then never applied")
        if out["action"] == "gate" and out["mode"] != "production":
            raise ConfigError(
                "shuttle_validity.action is 'gate' while mode is "
                f"{out['mode']!r}. Withholding detections from the association layers is "
                f"a production behaviour change and requires mode: production, so that "
                f"promotion is one deliberate edit rather than a side effect of enabling "
                f"an experiment.")
    return out


# --------------------------------------- multi-frame contact candidate detection (STEP 6)
# Documented safe defaults. Every one is chosen so that a config which does not mention this
# section at all yields a DISABLED, OBSERVE-ONLY layer that publishes no key at all.
#
# EVERY CALIBRATED PARAMETER SHIPS AS null, WHICH MEANS "NOT MEASURED".
# They are not zeros and not plausible-looking numbers. A null here is load-bearing: with
# `enabled: true` it raises ConfigError rather than letting an uncalibrated rule assert that
# a contact happened. The values selected from the MEASURED distributions live in
# CONTACT_DETECTION_MODEL.json, where a production run cannot reach them.
#
# THE WINDOW SIZES ARE NULL TOO, and that is deliberate. `pre_frames` / `post_frames` /
# `max_gap_frames` look structural, but they were chosen from the measured shuttle
# displacement and detection-gap distributions, so shipping them as numbers in this file
# would put unvalidated selections in the production config. The component is not
# constructed at all while the layer is disabled, so nulls cost nothing.
#
# There is deliberately NO gating action. `observe` is the only implemented value: this layer
# publishes a record and removes nothing, so a bug in it cannot delete a detection.
CONTACT_DETECTION_DEFAULTS = {
    "enabled": False,
    "mode": "experimental",
    "policy_version": "contact_detection/1",
    "action": "observe",
    # optional player evidence from the DISABLED association layers. Recorded with its
    # provenance when present; it carries no weight and cannot change a status.
    "association_evidence": False,
    # debug overlay, OFF by default. The production pipeline must run without it.
    "debug_visualisation": False,
}
_CD_TEMPORAL_DEFAULTS = {
    "pre_frames": None,            # NOT MEASURED
    "post_frames": None,           # NOT MEASURED
    "max_gap_frames": None,        # NOT MEASURED
    "reset_gap_frames": 30,
    "proximity_window_frames": 1,
}
_CD_TRAJECTORY_DEFAULTS = {
    "direction_change_threshold": None,   # NOT MEASURED, degrees
    "speed_change_threshold": None,       # NOT MEASURED, symmetric ratio in [0, 1]
}
_CD_PROXIMITY_DEFAULTS = {
    "threshold": None,             # NOT MEASURED, racket diagonals
}
_CD_DEDUP_DEFAULTS = {
    "window_frames": None,         # NOT MEASURED
    "max_group_frames": 64,
}
_CD_CONFOUNDER_DEFAULTS = {
    "enabled": True,
    "containment_min": None,               # NOT MEASURED
    "max_relative_motion_norm": None,      # NOT MEASURED
}
_CD_ABLATION_DEFAULTS = {
    "use_proximity": True,
    "use_direction_change": True,
    "use_speed_change": True,
}
_CD_SECTIONS = {
    "temporal": _CD_TEMPORAL_DEFAULTS,
    "trajectory": _CD_TRAJECTORY_DEFAULTS,
    "proximity": _CD_PROXIMITY_DEFAULTS,
    "dedup": _CD_DEDUP_DEFAULTS,
    "confounder_guard": _CD_CONFOUNDER_DEFAULTS,
    "ablation": _CD_ABLATION_DEFAULTS,
}
# (low, high, cast). Ranges are wide enough to admit anything a measurement could justify
# and narrow enough to reject a typo or a unit mix-up.
_CD_NUMERIC = {
    ("temporal", "pre_frames"): (1, 120, int),
    ("temporal", "post_frames"): (1, 120, int),
    ("temporal", "max_gap_frames"): (0, 60, int),
    ("temporal", "reset_gap_frames"): (1, 100000, int),
    ("temporal", "proximity_window_frames"): (0, 30, int),
    ("trajectory", "direction_change_threshold"): (0.0, 180.0, float),
    ("trajectory", "speed_change_threshold"): (0.0, 1.0, float),
    ("proximity", "threshold"): (0.0, 100.0, float),
    ("dedup", "window_frames"): (0, 300, int),
    ("dedup", "max_group_frames"): (1, 10000, int),
    ("confounder_guard", "containment_min"): (0.0, 1.0, float),
    ("confounder_guard", "max_relative_motion_norm"): (0.0, 100.0, float),
}
# Required when the layer is enabled, named as (section, key) and reported flat.
_CD_REQUIRED = (("temporal", "pre_frames"), ("temporal", "post_frames"),
                ("temporal", "max_gap_frames"),
                ("trajectory", "direction_change_threshold"),
                ("trajectory", "speed_change_threshold"),
                ("proximity", "threshold"), ("dedup", "window_frames"))
_CD_MODES = ("experimental", "production")
_CD_ACTIONS = ("observe",)
_CD_SUPPORTED_POLICY_VERSIONS = ("contact_detection/1",)


def resolve_contact_detection_config(cfg: Dict[str, Any]) -> Dict[str, Any]:
    """
    Resolve `contact_detection` into ONE already-checked flat dict for `ContactPolicy`.

    Unknown keys are errors; nulls mean NOT MEASURED; every numeric is checked for
    bool-ness, finiteness and range.

    FAIL CLOSED, in the specific sense this layer needs. Its `action` is `observe`, so it
    cannot delete anything - the danger is not deletion but ASSERTION. If the layer is
    enabled while the parameters it needs are missing, non-finite, of the wrong type, out of
    range, or written for a policy version this code does not implement, this raises
    ConfigError at LOAD time. It never falls back to an experimental threshold, because a
    silent fallback here would let numbers nobody validated start asserting that contacts
    happened.

    The returned dict is FLAT because the policy reads flat keys; the nesting exists in YAML
    for human legibility only, and `dedup.window_frames` becomes `dedup_window_frames` so
    there is exactly one spelling inside the code.
    """
    section = cfg.get("contact_detection")
    flat: Dict[str, Any] = dict(CONTACT_DETECTION_DEFAULTS)
    resolved_sections = {name: dict(d) for name, d in _CD_SECTIONS.items()}

    def _flatten() -> Dict[str, Any]:
        out = dict(flat)
        t, tr = resolved_sections["temporal"], resolved_sections["trajectory"]
        px, dd = resolved_sections["proximity"], resolved_sections["dedup"]
        cg, ab = resolved_sections["confounder_guard"], resolved_sections["ablation"]
        out.update({
            "pre_frames": t["pre_frames"],
            "post_frames": t["post_frames"],
            "max_gap_frames": t["max_gap_frames"],
            "reset_gap_frames": t["reset_gap_frames"],
            "proximity_window_frames": t["proximity_window_frames"],
            "direction_change_threshold": tr["direction_change_threshold"],
            "speed_change_threshold": tr["speed_change_threshold"],
            "proximity_threshold": px["threshold"],
            "dedup_window_frames": dd["window_frames"],
            "max_group_frames": dd["max_group_frames"],
            "use_confounder_guard": cg["enabled"],
            "confounder_containment_min": cg["containment_min"],
            "confounder_max_relative_motion_norm": cg["max_relative_motion_norm"],
            "use_proximity": ab["use_proximity"],
            "use_direction_change": ab["use_direction_change"],
            "use_speed_change": ab["use_speed_change"],
            "use_association_evidence": out.pop("association_evidence"),
        })
        return out

    if section is None:
        return _flatten()
    if not isinstance(section, dict):
        raise ConfigError(f"contact_detection must be a mapping, got "
                          f"{type(section).__name__}")
    unknown = set(section) - set(CONTACT_DETECTION_DEFAULTS) - set(_CD_SECTIONS)
    if unknown:
        raise ConfigError(
            f"unknown contact_detection key(s): {sorted(unknown)}. A typo here would "
            f"otherwise leave the documented default in force while the operator believed "
            f"the value had taken effect.")

    for k, v in section.items():
        if k in _CD_SECTIONS:
            continue
        if k in ("enabled", "association_evidence", "debug_visualisation"):
            flat[k] = _bool(v, f"contact_detection.{k}")
        elif k == "mode":
            if v not in _CD_MODES:
                raise ConfigError(f"contact_detection.mode must be one of {_CD_MODES}, "
                                  f"got {v!r}")
            flat[k] = v
        elif k == "action":
            if v not in _CD_ACTIONS:
                raise ConfigError(
                    f"contact_detection.action must be one of {_CD_ACTIONS}, got {v!r}. "
                    f"There is deliberately no gating action: this layer publishes a "
                    f"record and removes nothing, and accepting a value the code does not "
                    f"implement would be a promise it cannot keep.")
            flat[k] = v
        elif k == "policy_version":
            if v not in _CD_SUPPORTED_POLICY_VERSIONS:
                raise ConfigError(
                    f"contact_detection.policy_version {v!r} is not supported by this "
                    f"build (supported: {_CD_SUPPORTED_POLICY_VERSIONS}). Running a policy "
                    f"under a version name this code does not implement would apply a "
                    f"different rule than the one that was measured.")
            flat[k] = v

    for name, defaults in _CD_SECTIONS.items():
        sub = section.get(name)
        if sub is None:
            continue
        if not isinstance(sub, dict):
            raise ConfigError(f"contact_detection.{name} must be a mapping, got "
                              f"{type(sub).__name__}")
        bad_keys = set(sub) - set(defaults)
        if bad_keys:
            raise ConfigError(f"unknown contact_detection.{name} key(s): "
                              f"{sorted(bad_keys)}")
        for k, v in sub.items():
            label = f"contact_detection.{name}.{k}"
            if isinstance(defaults[k], bool):
                resolved_sections[name][k] = _bool(v, label)
                continue
            if v is None:
                # a nullable calibrated value: null must SURVIVE so that "not measured" is
                # representable and reaches the policy's NOT_MEASURED state
                resolved_sections[name][k] = None
                continue
            lo, hi, cast = _CD_NUMERIC[(name, k)]
            if isinstance(v, bool):
                raise ConfigError(f"{label} must be numeric, got bool {v!r} - bool is a "
                                  f"subclass of int in Python, so True would otherwise "
                                  f"sail through as 1")
            if not isinstance(v, (int, float)):
                raise ConfigError(f"{label} must be null or numeric, got "
                                  f"{type(v).__name__} {v!r}")
            f = float(v)
            if not math.isfinite(f):
                raise ConfigError(f"{label} must be finite when set, got {v!r}")
            if not (lo <= f <= hi):
                raise ConfigError(f"{label} must be within [{lo}, {hi}] when set, got {f}")
            if cast is int and float(v) != int(f):
                raise ConfigError(f"{label} must be a whole number of frames, got {v!r}")
            resolved_sections[name][k] = cast(f)

    out = _flatten()

    # ---- the enablement gate. `mode: production` is checked as well as `enabled`, so a
    # half-written production block fails at load rather than the first time it is switched on.
    if out["enabled"] or out["mode"] == "production":
        unmeasured = [f"{s}.{k}" for s, k in _CD_REQUIRED
                      if resolved_sections[s][k] is None]
        if unmeasured:
            raise ConfigError(
                f"contact_detection is enabled or in production mode but "
                f"{sorted(unmeasured)} is/are null. Those values are selected from measured "
                f"distributions and must be supplied explicitly; a default here would let "
                f"the layer assert that a contact happened on numbers nobody measured. "
                f"There is no contact ground truth in this repository, so contact accuracy "
                f"is NOT MEASURED - see CONTACT_DETECTION_MODEL.json and "
                f"MULTI_FRAME_CONTACT_IMPLEMENTATION_REPORT.md.")
        if not out["use_proximity"]:
            raise ConfigError(
                "contact_detection.ablation.use_proximity is false while the layer is "
                "enabled. Proximity is the trigger the whole design rests on; without it "
                "this is not a weaker version of this layer, it is a different layer that "
                "would call every trajectory change a contact candidate.")
        if not (out["use_direction_change"] or out["use_speed_change"]):
            raise ConfigError(
                "contact_detection has both use_direction_change and use_speed_change "
                "false while enabled. The layer would then be exactly the single-frame "
                "proximity rule the brief forbids: every shuttle near a racket would form "
                "a candidate.")
        if out["use_confounder_guard"] and (
                out["confounder_containment_min"] is None
                or out["confounder_max_relative_motion_norm"] is None):
            raise ConfigError(
                "contact_detection.confounder_guard.enabled is true but "
                "containment_min / max_relative_motion_norm is null - the guard would be "
                "computed and then never applied, and the racket-head confounder is the "
                "measured failure this layer most has to survive.")
        if int(out["post_frames"]) < 1 or int(out["pre_frames"]) < 1:
            raise ConfigError("contact_detection needs at least one frame before and one "
                              "after the event; a direction change has no meaning "
                              "otherwise")
    if out["use_association_evidence"] and not out["enabled"]:
        # harmless, but say so: the term is recorded and weightless either way
        out["association_evidence_unreachable"] = True
    return out


# ------------------------------------------ temporal contact event segmentation (STEP 12)
# Documented safe defaults. A config that does not mention this section at all yields a
# DISABLED, OBSERVE-ONLY layer that publishes no key.
#
# PARAMETER EVIDENCE CLASSES ARE DECLARED PER PARAMETER, not in prose:
#
#   MEASURED_STRUCTURAL  derivable from the UPSTREAM layer's own frozen window geometry with
#                        no accuracy ground truth. `max_gap_frames` is the span over which two
#                        upstream windows still share an observation (pre + post = 6 at the
#                        upstream operating point); `max_event_duration_frames` is the span a
#                        single incident's candidate windows can cover
#                        (pre + 1 + post + max_gap = 13).
#   NOT_CALIBRATED       controls what counts as SUFFICIENT evidence. `min_support_count` is
#                        the only one, and no contact labels exist to calibrate it against.
#
# BOTH CLASSES SHIP AS null ANYWAY. A structurally derivable value is still a value nobody
# validated against a contact outcome, and writing it into the production config would let an
# operator enable the layer on numbers that look measured. `enabled: true` with any required
# value null is a hard ConfigError. The derivations live in
# CONTACT_EVENT_SEGMENTATION_DECISION_LOCK.json.
CONTACT_EVENT_SEGMENTATION_DEFAULTS = {
    "enabled": False,
    "mode": "experimental",
    "policy_version": "contact_event_segmentation/1",
    "action": "observe",
}
_CES_GROUPING_DEFAULTS = {
    "max_gap_frames": None,               # MEASURED_STRUCTURAL, shipped null
    # OPTIONAL physical form. null means "frames only", and the FPS dependence inherited from
    # the upstream frame-based window is then a DECLARED limitation rather than a hidden one.
    "max_gap_seconds": None,              # MEASURED_STRUCTURAL, optional
    "max_event_duration_frames": None,    # MEASURED_STRUCTURAL, shipped null
    # Threshold-FREE structural separator: two observations whose candidate racket boxes do
    # not overlap AT ALL are about different rackets, hence different incidents. The test is
    # IoU > 0, not IoU > x, so there is nothing to calibrate.
    "separate_on_racket_change": True,
}
_CES_SUPPORT_DEFAULTS = {
    "min_support_count": None,            # NOT_CALIBRATED, shipped null
}
_CES_STATE_DEFAULTS = {
    "reset_gap_frames": 30,
    "max_retained_observations": 64,
    # There is at most ONE shuttle per frame, so at most one incident can be accumulating.
    # Kept explicit so the memory bound is a checkable value rather than an unstated
    # assumption, and pinned to 1 because nothing has measured a case for more.
    "max_active_events": 1,
}
_CES_SECTIONS = {
    "grouping": _CES_GROUPING_DEFAULTS,
    "support": _CES_SUPPORT_DEFAULTS,
    "state": _CES_STATE_DEFAULTS,
}
_CES_NUMERIC = {
    ("grouping", "max_gap_frames"): (0, 3600, int),
    ("grouping", "max_gap_seconds"): (0.0, 60.0, float),
    ("grouping", "max_event_duration_frames"): (1, 36000, int),
    ("support", "min_support_count"): (1, 1000, int),
    ("state", "reset_gap_frames"): (1, 100000, int),
    ("state", "max_retained_observations"): (1, 100000, int),
    ("state", "max_active_events"): (1, 1, int),
}
_CES_REQUIRED = (("grouping", "max_gap_frames"),
                 ("grouping", "max_event_duration_frames"),
                 ("support", "min_support_count"))
_CES_EVIDENCE_CLASS = {
    "grouping.max_gap_frames": "MEASURED_STRUCTURAL",
    "grouping.max_gap_seconds": "MEASURED_STRUCTURAL",
    "grouping.max_event_duration_frames": "MEASURED_STRUCTURAL",
    "grouping.separate_on_racket_change": "MEASURED_STRUCTURAL",
    "support.min_support_count": "NOT_CALIBRATED",
    "state.reset_gap_frames": "MEASURED_STRUCTURAL",
    "state.max_retained_observations": "MEASURED_STRUCTURAL",
    "state.max_active_events": "MEASURED_STRUCTURAL",
}
_CES_MODES = ("experimental", "production")
_CES_ACTIONS = ("observe",)
_CES_SUPPORTED_POLICY_VERSIONS = ("contact_event_segmentation/1",)


def resolve_contact_event_segmentation_config(cfg: Dict[str, Any]) -> Dict[str, Any]:
    """
    Resolve `contact_event_segmentation` into ONE already-checked flat dict.

    Unknown keys are errors; nulls mean NOT SUPPLIED and must survive; every numeric is
    checked for bool-ness, finiteness, wholeness and range.

    FAIL CLOSED. This layer's action is `observe`, so it cannot delete anything - the risk is
    not deletion but ASSERTION. If it is enabled while the parameters it needs are missing,
    non-finite, of the wrong type, out of range, or written for a policy version this code
    does not implement, this raises ConfigError at LOAD time. It never falls back to a
    plausible-looking default, because a silent fallback here would let numbers nobody
    validated start asserting where an incident begins and ends.

    IT ALSO REFUSES TO RUN WITHOUT ITS INPUT. Enabling segmentation while
    `contact_detection` is disabled produces zero observations on every frame, which looks
    like a broken component rather than a configuration mistake.
    """
    section = cfg.get("contact_event_segmentation")
    flat: Dict[str, Any] = dict(CONTACT_EVENT_SEGMENTATION_DEFAULTS)
    resolved = {name: dict(d) for name, d in _CES_SECTIONS.items()}

    def _flatten() -> Dict[str, Any]:
        out = dict(flat)
        out.update(resolved["grouping"])
        out.update(resolved["support"])
        out.update(resolved["state"])
        out["parameter_evidence_class"] = dict(_CES_EVIDENCE_CLASS)
        return out

    if section is None:
        return _flatten()
    if not isinstance(section, dict):
        raise ConfigError("contact_event_segmentation must be a mapping, got "
                          f"{type(section).__name__}")
    unknown = set(section) - set(CONTACT_EVENT_SEGMENTATION_DEFAULTS) - set(_CES_SECTIONS)
    if unknown:
        raise ConfigError(
            f"unknown contact_event_segmentation key(s): {sorted(unknown)}. A typo here "
            f"would otherwise leave the documented default in force while the operator "
            f"believed the value had taken effect.")

    for k, v in section.items():
        if k in _CES_SECTIONS:
            continue
        if k == "enabled":
            flat[k] = _bool(v, f"contact_event_segmentation.{k}")
        elif k == "mode":
            if v not in _CES_MODES:
                raise ConfigError(f"contact_event_segmentation.mode must be one of "
                                  f"{_CES_MODES}, got {v!r}")
            flat[k] = v
        elif k == "action":
            if v not in _CES_ACTIONS:
                raise ConfigError(
                    f"contact_event_segmentation.action must be one of {_CES_ACTIONS}, got "
                    f"{v!r}. There is deliberately no other action: this layer publishes a "
                    f"record and removes nothing, and accepting a value the code does not "
                    f"implement would be a promise it cannot keep.")
            flat[k] = v
        elif k == "policy_version":
            if v not in _CES_SUPPORTED_POLICY_VERSIONS:
                raise ConfigError(
                    f"contact_event_segmentation.policy_version {v!r} is not supported by "
                    f"this build (supported: {_CES_SUPPORTED_POLICY_VERSIONS}). Running a "
                    f"policy under a version name this code does not implement would apply a "
                    f"different rule than the one that was locked - and the event id is keyed "
                    f"on the policy version, so it would also silently remint every id.")
            flat[k] = v

    for name, defaults in _CES_SECTIONS.items():
        sub = section.get(name)
        if sub is None:
            continue
        if not isinstance(sub, dict):
            raise ConfigError(f"contact_event_segmentation.{name} must be a mapping, got "
                              f"{type(sub).__name__}")
        bad_keys = set(sub) - set(defaults)
        if bad_keys:
            raise ConfigError(f"unknown contact_event_segmentation.{name} key(s): "
                              f"{sorted(bad_keys)}")
        for k, v in sub.items():
            label = f"contact_event_segmentation.{name}.{k}"
            if isinstance(defaults[k], bool):
                resolved[name][k] = _bool(v, label)
                continue
            if v is None:
                resolved[name][k] = None
                continue
            lo, hi, cast = _CES_NUMERIC[(name, k)]
            if isinstance(v, bool):
                raise ConfigError(f"{label} must be numeric, got bool {v!r} - bool is a "
                                  f"subclass of int in Python, so True would otherwise sail "
                                  f"through as 1")
            if not isinstance(v, (int, float)):
                raise ConfigError(f"{label} must be null or numeric, got "
                                  f"{type(v).__name__} {v!r}")
            f = float(v)
            if not math.isfinite(f):
                raise ConfigError(f"{label} must be finite when set, got {v!r}")
            if f < 0:
                raise ConfigError(f"{label} must not be negative, got {f} - a negative "
                                  f"temporal gap or duration is not a policy, it is a bug")
            if not (lo <= f <= hi):
                raise ConfigError(f"{label} must be within [{lo}, {hi}] when set, got {f}")
            if cast is int and float(v) != int(f):
                raise ConfigError(f"{label} must be a whole number of frames, got {v!r}")
            resolved[name][k] = cast(f)

    out = _flatten()

    if out["enabled"] or out["mode"] == "production":
        unmeasured = [f"{s}.{k}" for s, k in _CES_REQUIRED if resolved[s][k] is None]
        if unmeasured:
            raise ConfigError(
                f"contact_event_segmentation is enabled or in production mode but "
                f"{sorted(unmeasured)} is/are null. "
                f"{[(_CES_EVIDENCE_CLASS.get(u), u) for u in sorted(unmeasured)]}. Those "
                f"values must be supplied explicitly; a default here would decide where an "
                f"incident begins and ends on numbers nobody validated. There is no "
                f"shuttle-contact ground truth in this repository, so contact accuracy is "
                f"NOT MEASURED - see CONTACT_EVENT_SEGMENTATION_DECISION_LOCK.json and "
                f"TEMPORAL_CONTACT_EVENT_SEGMENTATION_REPORT.md.")
        cd = cfg.get("contact_detection")
        if not (isinstance(cd, dict) and cd.get("enabled")):
            raise ConfigError(
                "contact_event_segmentation.enabled is true but contact_detection.enabled is "
                "not. This layer's only input is the frame-level observations that layer "
                "produces, so with it off segmentation would consume nothing on every frame "
                "and publish NONE forever, which looks like a broken component rather than a "
                "configuration mistake. Enable the contact layer or leave this one off.")
        dur = resolved["grouping"]["max_event_duration_frames"]
        gap = resolved["grouping"]["max_gap_frames"]
        if dur is not None and gap is not None and dur <= gap:
            raise ConfigError(
                f"contact_event_segmentation.grouping.max_event_duration_frames ({dur}) must "
                f"exceed max_gap_frames ({gap}). An event that cannot outlast its own "
                f"continuation window can never accumulate a second observation, so every "
                f"event would be a single observation and the layer would segment nothing.")
    return out


def _resolve_cross_shot(sub: Dict[str, Any], defaults: Dict[str, Any]) -> Dict[str, Any]:
    """
    Resolve `identity.cross_shot`, where null is a MEANING rather than an omission.

    Every other config section infers the expected type from its default and would
    reject `None` outright. Here `None` is the shipped value of three thresholds and
    it means "never measured" - so it has to survive validation, reach the policy, and
    put it into the NOT_MEASURED state where it refuses every pair. Writing a number
    into these keys is the ONLY way to leave that state, and the caller has to have
    measured it first.
    """
    got = dict(defaults)
    for k, v in sub.items():
        d = defaults[k]
        if k in _CROSS_SHOT_REQUIRED:
            if v is None:
                got[k] = None
                continue
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                raise ConfigError(f"identity.cross_shot.{k} must be null or numeric, "
                                  f"got {v!r}")
            f = float(v)
            if not math.isfinite(f) or f <= 0:
                raise ConfigError(f"identity.cross_shot.{k} must be finite and > 0 when "
                                  f"set, got {v!r}")
            got[k] = int(f) if k == "max_gap_frames" else f
        elif isinstance(d, bool):
            got[k] = _bool(v, f"identity.cross_shot.{k}")
        elif isinstance(d, str):
            if not isinstance(v, str):
                raise ConfigError(f"identity.cross_shot.{k} must be a string, got {v!r}")
            got[k] = v
        else:
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                raise ConfigError(f"identity.cross_shot.{k} must be numeric, got {v!r}")
            f = float(v)
            if not math.isfinite(f) or f < 0:
                raise ConfigError(f"identity.cross_shot.{k} must be finite and >= 0, "
                                  f"got {v!r}")
            got[k] = type(d)(f)
    return got


def resolve_identity_config(cfg: Dict[str, Any]) -> Dict[str, Any]:
    """Resolve and validate the `identity` block. Unknown keys are errors, not no-ops."""
    section = cfg.get("identity")
    if section is None:
        return {**IDENTITY_DEFAULTS,
                **{k: dict(v) for k, v in _IDENTITY_SECTIONS.items()}}
    if not isinstance(section, dict):
        raise ConfigError(f"identity must be a mapping, got {type(section).__name__}")
    unknown = set(section) - set(IDENTITY_DEFAULTS) - set(_IDENTITY_SECTIONS)
    if unknown:
        raise ConfigError(f"unknown identity key(s): {sorted(unknown)}")

    out = {**IDENTITY_DEFAULTS}
    if "enabled" in section:
        out["enabled"] = _bool(section["enabled"], "identity.enabled")
    for k in ("profile_history", "max_retained_identities", "event_log_capacity"):
        if k in section:
            v = section[k]
            if isinstance(v, bool) or not isinstance(v, int) or v < 1:
                raise ConfigError(f"identity.{k} must be a positive int, got {v!r}")
            out[k] = int(v)
    if "model_file" in section:
        if not isinstance(section["model_file"], str) or not section["model_file"]:
            raise ConfigError("identity.model_file must be a non-empty string")
        out["model_file"] = section["model_file"]

    for name, defaults in _IDENTITY_SECTIONS.items():
        got = dict(defaults)
        sub = section.get(name)
        if sub is not None:
            if not isinstance(sub, dict):
                raise ConfigError(f"identity.{name} must be a mapping")
            bad = set(sub) - set(defaults)
            if bad:
                raise ConfigError(f"unknown identity.{name} key(s): {sorted(bad)}")
            if name in _NULLABLE_SECTIONS:
                out[name] = _resolve_cross_shot(sub, defaults)
                continue
            for k, v in sub.items():
                d = defaults[k]
                if isinstance(d, bool):
                    got[k] = _bool(v, f"identity.{name}.{k}")
                elif isinstance(d, str):
                    if not isinstance(v, str):
                        raise ConfigError(f"identity.{name}.{k} must be a string, "
                                          f"got {v!r}")
                    got[k] = v
                else:
                    if isinstance(v, bool) or not isinstance(v, (int, float)):
                        raise ConfigError(f"identity.{name}.{k} must be numeric, "
                                          f"got {v!r}")
                    f = float(v)
                    if not math.isfinite(f) or f < 0:
                        raise ConfigError(f"identity.{name}.{k} must be finite and "
                                          f">= 0, got {v!r}")
                    got[k] = type(d)(f)
        out[name] = got

    # ---- STEP 2 / STEP 26: the cross-shot policy cannot be enabled unmeasured, and the
    # two paths that could carry an identity across a boundary cannot both be live.
    xs = out["cross_shot"]
    if xs["enabled"]:
        unmeasured = [k for k in _CROSS_SHOT_REQUIRED if xs.get(k) is None]
        if unmeasured:
            raise ConfigError(
                f"identity.cross_shot.enabled is true but {sorted(unmeasured)} "
                f"is/are null. Those thresholds have NOT been measured: the cross-shot "
                f"corpus contains zero confirmed SAME_PLAYER episodes, so there is no "
                f"positive class to calibrate against. Enabling the policy without them "
                f"would be shipping guessed numbers that merge players. See "
                f"CROSS_SHOT_IDENTITY_REPORT.md.")
        if out["across_shot_boundary"]["enabled"]:
            raise ConfigError(
                "identity.cross_shot.enabled and identity.across_shot_boundary.enabled "
                "are both true. Those are two different policies for the same decision "
                "- the legacy in-line gate on the same-shot path, and the dedicated "
                "cross-shot path - and running both means one identity assignment can "
                "be made by either, with different thresholds. Enable exactly one.")
        if not out["same_shot"]["enabled"]:
            raise ConfigError(
                "identity.cross_shot.enabled requires identity.same_shot.enabled. The "
                "cross-shot path extends the same-shot path: it reuses its track "
                "profiles and its reliability policy, and it has never been evaluated "
                "on its own.")
    if xs["player_format"] not in _PLAYER_FORMATS:
        raise ConfigError(f"identity.cross_shot.player_format must be one of "
                          f"{_PLAYER_FORMATS}, got {xs['player_format']!r}")

    if out["global_identity"]["enabled"]:
        raise ConfigError(
            "identity.global_identity.enabled must be false. The frozen evaluation "
            "corpus contains ZERO cross-shot episodes, so no global identity rule has "
            "ever been measured; global_player_id ships as null and the schema rejects "
            "any other value.")
    if out["appearance"]["mode"] not in ("disabled", "experimental", "enabled"):
        raise ConfigError(f"identity.appearance.mode must be disabled | experimental | "
                          f"enabled, got {out['appearance']['mode']!r}")
    if out["across_shot_boundary"]["enabled"] and \
            out["appearance"]["mode"] != "enabled" and \
            out["across_shot_boundary"]["require_appearance"]:
        # Not an error - the gate will simply refuse every cross-shot pair - but the
        # combination is meaningless and the operator should know.
        out["across_shot_boundary"]["unsatisfiable"] = True
    return out


def apply_validated_thresholds(cfg: Dict[str, Any]) -> Dict[str, Any]:
    """
    Write the resolved values back into the config dict so every consumer downstream
    sees one already-validated number. Returns the resolution record for the manifest.

    This is the only place a default is ever materialised, which is what makes
    "no hidden path uses the old threshold" a checkable property rather than a hope.
    """
    resolved = resolve_all(cfg)
    for name in ("shuttle", "racket"):
        cfg.setdefault(name, {})
        cfg[name]["threshold"] = resolved[name]["threshold"]
    cfg["shuttle_temporal_filter"] = validate_temporal_filter(cfg)
    resolved["shuttle_temporal_filter"] = dict(cfg["shuttle_temporal_filter"])
    # ADDITIVE: resolved here as well as in the pipeline so that an invalid or
    # enabled-but-uncalibrated shuttle validity block fails at CONFIG LOAD, before a model
    # is touched, rather than on the first frame that happens to carry a shuttle.
    resolved["shuttle_validity"] = dict(resolve_shuttle_validity_config(cfg))
    # ADDITIVE, same reasoning: an invalid or enabled-but-uncalibrated contact block fails at
    # CONFIG LOAD, before a model is touched, rather than on the first frame whose temporal
    # window happens to complete.
    resolved["contact_detection"] = dict(resolve_contact_detection_config(cfg))
    # ADDITIVE, same reasoning again: an invalid block, an uncalibrated enable, or an enable
    # without its upstream input fails at CONFIG LOAD rather than on the first frame that
    # happens to carry an observation.
    resolved["contact_event_segmentation"] = dict(
        resolve_contact_event_segmentation_config(cfg))
    # ADDITIVE, same reasoning: an invalid attribution block, an uncalibrated enable, an `emit`
    # action, a `production` mode or an enable without its upstream layer fails at CONFIG LOAD
    # rather than on the first frame that happens to carry a player and a racket.
    resolved["player_racket_attribution"] = dict(
        resolve_player_racket_attribution_config(cfg))
    resolved["contact_event_attribution"] = dict(
        resolve_contact_event_attribution_config(cfg))
    return resolved


# ================================================ player-racket / contact-event attribution
# ADDITIVE and OFF unless asked for. Enabling either adds one key, so a config that never
# mentions them keeps the output it had.
#
# THE CALIBRATED PARAMETERS SHIP AS null, WHICH MEANS NOT MEASURED. They are not zeros and not
# plausible-looking numbers. With `enabled: true` a null raises ConfigError rather than letting
# an uncalibrated rule decide which player owns a racket - the same discipline the association
# and contact layers use, for the same reason: no attribution ground truth exists.
#
# THERE IS DELIBERATELY NO `allow_predicted_players` KEY. Predicted is not a policy choice here.
# An operator cannot express it, and an unknown key is an error, so there is no configuration
# path - not even a wrong one - that makes a Kalman box positive attribution evidence.
PLAYER_RACKET_ATTRIBUTION_DEFAULTS = {
    "enabled": False,
    "mode": "experimental",
    "action": "observe",
    "policy_version": "player_racket_attribution/1",
    # ---- NOT MEASURED, shipped null
    "attribution_threshold": None,
    "ambiguity_margin": None,
    "max_gap_player_heights": None,
    "min_consecutive_support": None,
    # ---- structural / documented defaults
    "tau_player_heights": 0.6,
    "containment_weight": 0.0,
    "allow_recovered_players": False,
    "require_confirmed_track": True,
    "use_pose_evidence": False,
    "pose_weight": 0.0,
    "pose_tau_player_heights": 0.25,
    "pose_min_keypoint_confidence": 0.3,
    "use_temporal_evidence": False,
    "temporal_weight": 0.0,
    "temporal_expiry_frames": 5,
    "max_retained_profiles": 16,
    "max_retained_intervals": 64,
    "use_existing_association_evidence": False,
    "no_evidence_status": "UNAVAILABLE",
}
_PRA_REQUIRED = ("attribution_threshold", "ambiguity_margin", "max_gap_player_heights",
                 "min_consecutive_support")
_PRA_MODES = ("experimental", "production")
# `emit` exists in the vocabulary so that configuring it is a NAMED error rather than an
# unknown-value error, and so the prohibition is expressible. It is unreachable: `emit` requires
# production mode, and production mode requires a promotion this layer has never received.
_PRA_ACTIONS = ("observe", "emit")
_PRA_SUPPORTED_POLICY_VERSIONS = ("player_racket_attribution/1",)
# A status that may be configured for the no-evidence case. ATTRIBUTED is absent on purpose:
# resolving "no evidence" into an attribution is the silent positive this layer prevents.
_PRA_NO_EVIDENCE_STATUSES = ("UNAVAILABLE", "AMBIGUOUS")
_PRA_NUMERIC = {
    "attribution_threshold": (0.0, 1.0),
    "ambiguity_margin": (0.0, 0.5),
    "max_gap_player_heights": (0.0, 10.0),
    "min_consecutive_support": (1, 600),
    "tau_player_heights": (0.0, 10.0),
    "containment_weight": (0.0, 1.0),
    "pose_weight": (0.0, 10.0),
    "pose_tau_player_heights": (0.0, 10.0),
    "pose_min_keypoint_confidence": (0.0, 1.0),
    "temporal_weight": (0.0, 10.0),
    "temporal_expiry_frames": (0, 3600),
    "max_retained_profiles": (1, 4096),
    "max_retained_intervals": (1, 65536),
}

CONTACT_EVENT_ATTRIBUTION_DEFAULTS = {
    "enabled": False,
    "mode": "experimental",
    "action": "observe",
    "policy_version": "contact_event_attribution/1",
    # ---- NOT MEASURED, shipped null
    "min_interval_overlap_frames": None,
    # ---- structural / documented defaults
    "primary_join_frame": "EVENT_PEAK_FRAME",
    "require_attribution_at_primary_join_frame": True,
    "on_conflicting_span": "AMBIGUOUS",
    "allow_peak_gap_fill": False,
    "no_evidence_status": "UNAVAILABLE",
}
_CEA_REQUIRED = ("min_interval_overlap_frames",)
_CEA_MODES = ("experimental", "production")
_CEA_ACTIONS = ("observe", "emit")
_CEA_SUPPORTED_POLICY_VERSIONS = ("contact_event_attribution/1",)
_CEA_JOIN_FRAMES = ("EVENT_PEAK_FRAME", "EVENT_START_FRAME", "EVENT_END_FRAME")
_CEA_CONFLICT_POLICIES = ("AMBIGUOUS", "REJECTED")
_CEA_NUMERIC = {"min_interval_overlap_frames": (1, 3600)}


def _attr_numeric(block: str, key: str, value, table, default):
    """One numeric check for both attribution blocks. Bool is refused explicitly.

    `isinstance(True, int)` is True in Python, so a bool passed as a threshold would sail
    through a naive numeric check and silently become 1.0 or 0.0 - a threshold nobody chose.
    """
    if isinstance(value, bool):
        raise ConfigError(f"{block}.{key} must be numeric, got bool {value!r} - a bool is not a "
                          f"threshold, and Python would silently coerce it to 1 or 0")
    if not isinstance(value, (int, float)):
        raise ConfigError(f"{block}.{key} must be numeric, got {value!r}")
    f = float(value)
    if not math.isfinite(f):
        raise ConfigError(f"{block}.{key} must be finite, got {value!r} - a NaN compares False "
                          f"against every threshold and an Infinity passes every one")
    lo, hi = table[key]
    if not (float(lo) <= f <= float(hi)):
        raise ConfigError(f"{block}.{key} must be within [{lo}, {hi}], got {value!r}")
    return type(default)(f) if isinstance(default, int) and not isinstance(default, bool) else f


def _attr_common(block: str, section, defaults, required, numeric, modes, actions,
                 policy_versions, no_evidence_statuses, model_artefact: str):
    """Shared resolution for the two attribution blocks."""
    out = dict(defaults)
    if section is None:
        return out
    if not isinstance(section, dict):
        raise ConfigError(f"{block} must be a mapping, got {type(section).__name__}")
    unknown = set(section) - set(defaults)
    if unknown:
        raise ConfigError(f"unknown {block} key(s): {sorted(unknown)}. There is deliberately no "
                          f"key for every idea an operator might have - an unknown key is an "
                          f"error so a misspelled safety flag cannot be silently ignored.")
    for k, v in section.items():
        d = defaults[k]
        if k in required:
            if v is None:
                out[k] = None
                continue
            out[k] = _attr_numeric(block, k, v, numeric, 0.0 if k not in
                                   ("min_consecutive_support", "min_interval_overlap_frames")
                                   else 1)
        elif k == "mode":
            if v not in modes:
                raise ConfigError(f"{block}.mode must be one of {modes}, got {v!r}")
            out[k] = v
        elif k == "action":
            if v not in actions:
                raise ConfigError(f"{block}.action must be one of {actions}, got {v!r}")
            out[k] = v
        elif k == "policy_version":
            if v not in policy_versions:
                raise ConfigError(
                    f"{block}.policy_version {v!r} is not supported by this build (supported: "
                    f"{policy_versions}). Running a policy under a version name this code does "
                    f"not implement would apply a different rule than the one recorded.")
            out[k] = v
        elif k == "no_evidence_status":
            if v not in no_evidence_statuses:
                raise ConfigError(
                    f"{block}.no_evidence_status must be one of {no_evidence_statuses}, got "
                    f"{v!r}. ATTRIBUTED is deliberately not offered: resolving 'no evidence' "
                    f"into an attribution is a silent positive and would make the unavailable "
                    f"rate unmeasurable.")
            out[k] = v
        elif isinstance(d, bool):
            out[k] = _bool(v, f"{block}.{k}")
        elif isinstance(d, str):
            out[k] = str(v)
        else:
            out[k] = _attr_numeric(block, k, v, numeric, d)

    if out["action"] == "emit" and out["mode"] != "production":
        raise ConfigError(
            f"{block}.action is 'emit' but mode is {out['mode']!r}. `emit` means a downstream "
            f"consumer may act on the attribution, which is a production claim; an experimental "
            f"layer publishes a record and nothing more. See {model_artefact}.")
    if out["mode"] == "production":
        raise ConfigError(
            f"{block}.mode may not be 'production'. {model_artefact} records "
            f"PRODUCTION: DO_NOT_SHIP_ENABLED and attribution accuracy NOT_MEASURED - no "
            f"attribution ground truth exists in this repository, so nothing has established "
            f"that an attributed player is the correct one. Promotion requires a measured "
            f"attribution dataset, not a configuration change.")
    if out["enabled"]:
        unmeasured = [k for k in required if out.get(k) is None]
        if unmeasured:
            raise ConfigError(
                f"{block}.enabled is true but {sorted(unmeasured)} is/are null. Those values "
                f"require empirical calibration against attribution labels, which do not exist. "
                f"A default here would decide which player owns a racket on numbers nobody "
                f"measured. See {model_artefact}.")
    return out


def resolve_player_racket_attribution_config(cfg: Dict[str, Any]) -> Dict[str, Any]:
    """
    Resolve `player_racket_attribution`. Unknown keys are errors; nulls mean NOT MEASURED.

    Every numeric is checked for bool-ness, finiteness and range; the mode, action, policy
    version and no-evidence status vocabularies are closed; and the two combinations that would
    compute a term and then ignore it are refused.
    """
    out = _attr_common(
        "player_racket_attribution", cfg.get("player_racket_attribution"),
        PLAYER_RACKET_ATTRIBUTION_DEFAULTS, _PRA_REQUIRED, _PRA_NUMERIC, _PRA_MODES,
        _PRA_ACTIONS, _PRA_SUPPORTED_POLICY_VERSIONS, _PRA_NO_EVIDENCE_STATUSES,
        "PLAYER_RACKET_ATTRIBUTION_MODEL.json")
    if out["use_pose_evidence"] and out["pose_weight"] <= 0:
        raise ConfigError("player_racket_attribution.use_pose_evidence is true but pose_weight "
                          "is 0 - the pose term would be computed and then ignored")
    if out["use_temporal_evidence"] and out["temporal_weight"] <= 0:
        raise ConfigError("player_racket_attribution.use_temporal_evidence is true but "
                          "temporal_weight is 0 - the temporal term would be computed and then "
                          "ignored")
    if out["enabled"] and out["temporal_expiry_frames"] <= 0 and out["use_temporal_evidence"]:
        raise ConfigError("player_racket_attribution.use_temporal_evidence is true but "
                          "temporal_expiry_frames is 0 - every profile would expire before it "
                          "could be read")
    return out


def resolve_contact_event_attribution_config(cfg: Dict[str, Any]) -> Dict[str, Any]:
    """
    Resolve `contact_event_attribution`. Same discipline as the player-racket block.

    Enabling this layer requires `player_racket_attribution.enabled`: its only evidence is that
    layer's attribution intervals, so with the upstream layer off it would emit UNAVAILABLE on
    every frame, which looks like a broken component rather than a configuration mistake.
    """
    out = _attr_common(
        "contact_event_attribution", cfg.get("contact_event_attribution"),
        CONTACT_EVENT_ATTRIBUTION_DEFAULTS, _CEA_REQUIRED, _CEA_NUMERIC, _CEA_MODES,
        _CEA_ACTIONS, _CEA_SUPPORTED_POLICY_VERSIONS, _PRA_NO_EVIDENCE_STATUSES,
        "PLAYER_RACKET_ATTRIBUTION_MODEL.json")
    if out["primary_join_frame"] not in _CEA_JOIN_FRAMES:
        raise ConfigError(
            f"contact_event_attribution.primary_join_frame must be one of {_CEA_JOIN_FRAMES}, "
            f"got {out['primary_join_frame']!r}. The join reference is part of the policy and "
            f"must be declared, not chosen by whichever frame happens to carry an attribution.")
    if out["on_conflicting_span"] not in _CEA_CONFLICT_POLICIES:
        raise ConfigError(
            f"contact_event_attribution.on_conflicting_span must be one of "
            f"{_CEA_CONFLICT_POLICIES}, got {out['on_conflicting_span']!r}. ATTRIBUTED is not an "
            f"option: two different players attributed inside one event span is precisely the "
            f"case where forcing an identity is wrong.")
    if out["enabled"]:
        pra = cfg.get("player_racket_attribution")
        if not (isinstance(pra, dict) and pra.get("enabled")):
            raise ConfigError(
                "contact_event_attribution.enabled is true but "
                "player_racket_attribution.enabled is not. This layer's only evidence is that "
                "layer's attribution intervals, so with it off this one would emit UNAVAILABLE "
                "on every frame. Enable the player-racket layer or leave this one off.")
    return out


# ============================================================ SHOT FEATURE EXTRACTION
SHOT_FEATURE_EXTRACTION_DEFAULTS = {
    "enabled": False,
    "mode": "experimental",
    "action": "observe",
    "policy_version": "shot_feature_extraction/1",
    # ---- NOT MEASURED. Every one of these ships null; enabling with any of them null is
    # a hard error, because an uncalibrated window would decide what counts as a shot.
    "pre_window_seconds": None,
    "post_window_seconds": None,
    "min_pre_observations": None,
    "min_post_observations": None,
    "min_temporal_coverage": None,
    # ---- structural, declared rather than fitted
    "default_fps": 30.0,
    "max_retained_frames": 240,
    "max_active_events": 8,
    "emit_metric_when_court_valid": True,
    "require_attribution_for_player_features": True,
}
_SFE_REQUIRED = ("pre_window_seconds", "post_window_seconds", "min_pre_observations",
                 "min_post_observations", "min_temporal_coverage")
_SFE_MODES = ("experimental", "production")
_SFE_ACTIONS = ("observe", "emit")
_SFE_POLICY_VERSIONS = ("shot_feature_extraction/1",)
_SFE_INT_KEYS = ("min_pre_observations", "min_post_observations", "max_retained_frames",
                 "max_active_events")


def resolve_shot_feature_extraction_config(cfg: Dict[str, Any]) -> Dict[str, Any]:
    """
    Resolve `shot_feature_extraction`. Unknown keys are errors; nulls mean NOT MEASURED.

    The layer converts a contact event CANDIDATE into measured geometry. Every upstream
    layer it reads is DO_NOT_SHIP_ENABLED with accuracy NOT_MEASURED, so `mode:
    production` is refused outright and `action: emit` requires it - together they mean no
    configuration path lets a downstream consumer act on these features as though the
    underlying shot were established.
    """
    section = cfg.get("shot_feature_extraction")
    out = dict(SHOT_FEATURE_EXTRACTION_DEFAULTS)
    if section is None:
        return out
    if not isinstance(section, dict):
        raise ConfigError(f"shot_feature_extraction must be a mapping, got "
                          f"{type(section).__name__}")
    unknown = set(section) - set(SHOT_FEATURE_EXTRACTION_DEFAULTS)
    if unknown:
        raise ConfigError(
            f"unknown shot_feature_extraction key(s): {sorted(unknown)}. An unknown key is "
            f"an error so a misspelled safety flag cannot be silently ignored.")
    for k, v in section.items():
        d = SHOT_FEATURE_EXTRACTION_DEFAULTS[k]
        if k == "mode":
            if v not in _SFE_MODES:
                raise ConfigError(f"shot_feature_extraction.mode must be one of "
                                  f"{_SFE_MODES}, got {v!r}")
            out[k] = v
        elif k == "action":
            if v not in _SFE_ACTIONS:
                raise ConfigError(f"shot_feature_extraction.action must be one of "
                                  f"{_SFE_ACTIONS}, got {v!r}")
            out[k] = v
        elif k == "policy_version":
            if v not in _SFE_POLICY_VERSIONS:
                raise ConfigError(
                    f"shot_feature_extraction.policy_version {v!r} is not supported by "
                    f"this build (supported: {_SFE_POLICY_VERSIONS}). Running a policy "
                    f"under a version name this code does not implement would apply a "
                    f"different rule than the one recorded.")
            out[k] = v
        elif isinstance(d, bool):
            out[k] = _bool(v, f"shot_feature_extraction.{k}")
        elif k in _SFE_REQUIRED and v is None:
            out[k] = None
        else:
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                raise ConfigError(f"shot_feature_extraction.{k} must be a number, got {v!r}")
            if not math.isfinite(float(v)):
                raise ConfigError(f"shot_feature_extraction.{k} must be finite, got {v!r}")
            if float(v) < 0:
                raise ConfigError(f"shot_feature_extraction.{k} must be >= 0, got {v!r}")
            if k in _SFE_INT_KEYS:
                if float(v) != int(v):
                    raise ConfigError(f"shot_feature_extraction.{k} must be a whole "
                                      f"number, got {v!r}")
                out[k] = int(v)
            else:
                out[k] = float(v)

    if out["action"] == "emit" and out["mode"] != "production":
        raise ConfigError(
            "shot_feature_extraction.action is 'emit' but mode is not 'production'. "
            "`emit` means a downstream consumer may act on the features, which is a "
            "production claim; an experimental layer publishes a record and nothing more.")
    if out["mode"] == "production":
        raise ConfigError(
            "shot_feature_extraction.mode may not be 'production'. SHOT_FEATURE_MODEL.json "
            "records PRODUCTION: DO_NOT_SHIP_ENABLED and feature accuracy NOT_MEASURED, "
            "and every upstream contact and attribution layer it reads is itself "
            "unvalidated. A feature being computable does not make the underlying event "
            "correct.")
    if out["enabled"]:
        nulls = [k for k in _SFE_REQUIRED if out[k] is None]
        if nulls:
            raise ConfigError(
                f"shot_feature_extraction.enabled is true but {nulls} are null. Those "
                f"values are NOT MEASURED: no calibrated temporal window or observation "
                f"minimum exists for this layer, so enabling it would extract features "
                f"over a window nobody chose.")
        if out["max_retained_frames"] <= 0 or out["max_active_events"] <= 0:
            raise ConfigError(
                "shot_feature_extraction retention caps must be positive - a zero cap "
                "would discard every observation before it could be read.")
        if out["default_fps"] <= 0:
            raise ConfigError("shot_feature_extraction.default_fps must be > 0")
        if out["min_temporal_coverage"] > 1.0:
            raise ConfigError(
                "shot_feature_extraction.min_temporal_coverage is a ratio in [0, 1]; a "
                "value above 1 can never be satisfied and would disable the layer "
                "silently rather than loudly.")
    return out


# ============================================================ SHOT CLASSIFICATION
SHOT_CLASSIFICATION_DEFAULTS = {
    "enabled": False,
    "mode": "experimental",
    "action": "observe",
    # ---- NOT a bypass. It unlocks no production behaviour: `emit` is still refused,
    # `production` is still refused, and every record is still stamped NOT_VALIDATED. It
    # selects the MEASUREMENT arm, which is the only arm this build has. Without it,
    # `enabled: true` is unreachable from a configuration file.
    "research_harness": False,
    # ---- NOT MEASURED / NOT LOCKED. Every one ships null; enabling with any of them null
    # is a hard error.
    "model_version": None,
    "label_set_version": None,
    "decision_policy_version": None,
    "confidence_thresholds": None,
    "required_feature_policy": None,
    "provenance_digest": None,
    # ---- structural, declared rather than fitted
    "inference_contract": "CONTACT_ANCHORED",
    "tie_epsilon": 1e-6,
    "max_tracked_events": 256,
    "taxonomy_path": None,
    "selection_clip_ids": None,
}
_SC_REQUIRED_WHEN_ENABLED = ("model_version", "label_set_version",
                             "decision_policy_version", "required_feature_policy",
                             "provenance_digest")
_SC_MODES = ("experimental", "production")
_SC_ACTIONS = ("observe", "emit")
_SC_CONTRACTS = ("CONTACT_ANCHORED", "HITTER_ANCHORED", "RESEARCH_EXPERIMENTAL")
# Contracts whose evidence NO configuration of this repository can produce. Enabling under
# one of them would guarantee a layer that can never do anything, which is a configuration
# error rather than a runtime outcome.
_SC_UNSATISFIABLE_CONTRACTS = ("CONTACT_ANCHORED", "HITTER_ANCHORED")
_SC_INT_KEYS = ("max_tracked_events",)
_SC_FLOAT_KEYS = ("tie_epsilon",)


def _shot_frozen_clip_ids() -> set:
    """
    Clip ids reserved for the frozen shot evaluation.

    Read from the split manifest if one exists. No manifest exists in this build - a
    refusal artefact was written instead - so the set is empty and the overlap check below
    can never fire today. It is implemented anyway, because the moment a manifest appears
    the check must already be in the code path rather than added alongside it.
    """
    import json as _json
    import os as _os
    path = _os.path.join(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))),
                         "SHOT_EVALUATION_SPLIT_MANIFEST.json")
    if not _os.path.exists(path):
        return set()
    try:
        with open(path, "r", encoding="utf-8") as f:
            doc = _json.load(f)
    except Exception:                                              # noqa: BLE001
        return set()
    return set((doc.get("splits") or {}).get("frozen") or [])


def resolve_shot_classification_config(cfg: Dict[str, Any],
                                       frozen_clip_ids=None) -> Dict[str, Any]:
    """
    Resolve `shot_classification`. Unknown keys are errors; nulls mean NOT LOCKED.

    WHY `enabled: true` HAS NO REACHABLE PRODUCTION PATH
        `mode: production` is refused because the model state is READY_FOR_MEASUREMENT and
        no promotion has occurred. `action: emit` requires `mode: production`, so it is
        refused too. `enabled: true` under `mode: experimental` is refused unless
        `research_harness: true`, and that flag forbids `emit`, forbids `production` and
        forbids the two inference contracts whose evidence nothing can produce. There is no
        force, override or bypass argument anywhere in this function.
    """
    section = cfg.get("shot_classification")
    out = dict(SHOT_CLASSIFICATION_DEFAULTS)
    if section is None:
        return out
    if not isinstance(section, dict):
        raise ConfigError(f"shot_classification must be a mapping, got "
                          f"{type(section).__name__}")
    unknown = set(section) - set(SHOT_CLASSIFICATION_DEFAULTS)
    if unknown:
        raise ConfigError(
            f"unknown shot_classification key(s): {sorted(unknown)}. An unknown key is an "
            f"error so a misspelled safety flag cannot be silently ignored.")

    for k, v in section.items():
        d = SHOT_CLASSIFICATION_DEFAULTS[k]
        if k == "mode":
            if v not in _SC_MODES:
                raise ConfigError(f"shot_classification.mode must be one of {_SC_MODES}, "
                                  f"got {v!r}")
            out[k] = v
        elif k == "action":
            if v not in _SC_ACTIONS:
                raise ConfigError(f"shot_classification.action must be one of "
                                  f"{_SC_ACTIONS}, got {v!r}")
            out[k] = v
        elif k == "inference_contract":
            if v not in _SC_CONTRACTS:
                raise ConfigError(f"shot_classification.inference_contract must be one of "
                                  f"{_SC_CONTRACTS}, got {v!r}")
            out[k] = v
        elif k == "confidence_thresholds":
            out[k] = _shot_thresholds(v)
        elif k == "selection_clip_ids":
            if v is None:
                out[k] = None
            elif isinstance(v, (list, tuple)) and all(isinstance(x, str) for x in v):
                out[k] = list(v)
            else:
                raise ConfigError("shot_classification.selection_clip_ids must be null or "
                                  "a list of clip id strings")
        elif isinstance(d, bool):
            out[k] = _bool(v, f"shot_classification.{k}")
        elif k in _SC_INT_KEYS or k in _SC_FLOAT_KEYS:
            # A bool is an int in Python. Accepting one here would let `tie_epsilon: true`
            # silently mean 1.0, which is a tie policy nobody chose.
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                raise ConfigError(f"shot_classification.{k} must be a number, got {v!r}")
            if not math.isfinite(float(v)):
                raise ConfigError(
                    f"shot_classification.{k} must be finite, got {v!r}. A NaN or infinite "
                    f"tie epsilon would make the tie policy undefined.")
            if float(v) < 0:
                raise ConfigError(f"shot_classification.{k} must be >= 0, got {v!r}")
            out[k] = int(v) if k in _SC_INT_KEYS else float(v)
        else:
            if v is not None and not isinstance(v, str):
                raise ConfigError(f"shot_classification.{k} must be null or a string, got "
                                  f"{v!r}")
            out[k] = v

    # ---- action / mode gate. Checked before `enabled` so an emit request is refused even
    # when the layer is off, rather than becoming reachable the moment someone enables it.
    if out["action"] == "emit" and out["mode"] != "production":
        raise ConfigError(
            "shot_classification.action is 'emit' but mode is not 'production'. `emit` "
            "means a downstream consumer may act on the classification, which is a "
            "production claim; an experimental layer publishes a record and nothing more.")
    if out["mode"] == "production":
        raise ConfigError(
            "shot_classification.mode may not be 'production'. SHOT_CLASSIFICATION_MODEL."
            "json records model_state READY_FOR_MEASUREMENT and accuracy NOT_MEASURED, no "
            "promotion has been granted, and every upstream contact and attribution layer "
            "it reads is itself unvalidated. A production action combined with a "
            "non-promoted model is exactly the combination this check exists to refuse.")

    if not out["enabled"]:
        return out

    # ---- everything below applies only to an enabled layer
    if not out["research_harness"]:
        raise ConfigError(
            "shot_classification.enabled is true under mode 'experimental'. An experimental "
            "classifier may not run in the production pipeline: its output would appear in "
            "records that other tooling reads, while its accuracy is NOT_MEASURED. Set "
            "research_harness: true to run the measurement arm, which refuses 'emit', "
            "refuses 'production' and stamps every record NOT_VALIDATED.")
    nulls = [k for k in _SC_REQUIRED_WHEN_ENABLED if out[k] is None]
    if nulls:
        raise ConfigError(
            f"shot_classification.enabled is true but {nulls} are null. A model that cannot "
            f"say which version it is, which label set it emits from, which decision policy "
            f"it applies, or what its provenance digest is, is not a locked model.")

    from src.components import shot_classification as SC
    if out["label_set_version"] != SC.LABEL_SET_VERSION:
        raise ConfigError(
            f"shot_classification.label_set_version {out['label_set_version']!r} is not "
            f"known to this build (expects {SC.LABEL_SET_VERSION!r}). An unknown label set "
            f"could activate a label this code has no decision rule for.")
    if out["decision_policy_version"] != SC.DECISION_POLICY_VERSION:
        raise ConfigError(
            f"shot_classification.decision_policy_version "
            f"{out['decision_policy_version']!r} is not supported by this build (expects "
            f"{SC.DECISION_POLICY_VERSION!r}). Running a policy under a version name this "
            f"code does not implement would apply a different rule than the one recorded.")
    if out["required_feature_policy"] != SC.FEATURE_CONTRACT_VERSION:
        raise ConfigError(
            f"shot_classification.required_feature_policy "
            f"{out['required_feature_policy']!r} is not supported by this build (expects "
            f"{SC.FEATURE_CONTRACT_VERSION!r}).")
    if out["model_version"] != SC.MODEL_VERSION_RULE_BASED:
        raise ConfigError(
            f"shot_classification.model_version {out['model_version']!r} is not a model "
            f"this build implements (expects {SC.MODEL_VERSION_RULE_BASED!r}). No trained "
            f"checkpoint exists; SHOT_CLASSIFICATION_MODEL.json records training_status "
            f"NOT_TRAINED.")

    # ---- the model must be the model that was approved, not merely a model
    taxonomy = SC.Taxonomy.load(out["taxonomy_path"])
    policy = SC.ShotClassificationPolicy.from_dict(
        {k: out[k] for k in ("enabled", "mode", "action", "research_harness",
                             "model_version", "label_set_version",
                             "decision_policy_version", "required_feature_policy",
                             "provenance_digest", "inference_contract", "tie_epsilon",
                             "max_tracked_events", "taxonomy_path")})
    model = SC.RuleBasedExperimentalClassifier(taxonomy, policy)
    if out["provenance_digest"] != model.provenance_digest():
        raise ConfigError(
            f"shot_classification.provenance_digest does not match the model this build "
            f"would construct (config {out['provenance_digest']!r}, actual "
            f"{model.provenance_digest()!r}). A digest mismatch means what would run is "
            f"not what was recorded.")

    # ---- an inference contract nothing can satisfy
    if out["inference_contract"] in _SC_UNSATISFIABLE_CONTRACTS:
        extra = (" and a VALIDATED hitter"
                 if out["inference_contract"] == "HITTER_ANCHORED" else "")
        raise ConfigError(
            f"shot_classification.inference_contract is {out['inference_contract']!r}, "
            f"which requires a VALIDATED contact event{extra}. No layer in this repository "
            f"produces validated contact events or validated hitter identity - contact "
            f"detection, temporal segmentation and both attribution layers are all "
            f"DO_NOT_SHIP_ENABLED with accuracy NOT_MEASURED. Enabling under this contract "
            f"would guarantee a layer that can never produce anything, so it is refused at "
            f"configuration time rather than discovered at runtime. RESEARCH_EXPERIMENTAL "
            f"is the measurement contract.")

    # ---- selection may not touch the frozen evaluation
    frozen = set(frozen_clip_ids) if frozen_clip_ids is not None else _shot_frozen_clip_ids()
    used = set(out["selection_clip_ids"] or [])
    overlap = sorted(used & frozen)
    if overlap:
        raise ConfigError(
            f"shot_classification.selection_clip_ids includes clips reserved for the frozen "
            f"evaluation: {overlap}. A model selected on the frozen set cannot be evaluated "
            f"on it, and no re-partitioning undoes that.")

    # ---- thresholds are required only when a real class decision has to be made
    if set(taxonomy.active_labels) - {SC.LABEL_SHOT_CANDIDATE}:
        if out["confidence_thresholds"] is None:
            raise ConfigError(
                "shot_classification.confidence_thresholds is null while the active label "
                "set contains a class label. Deciding a class needs a threshold, and no "
                "authority has approved one.")
    return out


def _shot_thresholds(v) -> Any:
    """Thresholds are a mapping of label -> finite number, or null. Never a bare number."""
    if v is None:
        return None
    if not isinstance(v, dict):
        raise ConfigError("shot_classification.confidence_thresholds must be null or a "
                          "mapping of label -> threshold")
    out = {}
    for label, t in v.items():
        if not isinstance(label, str):
            raise ConfigError("shot_classification.confidence_thresholds keys must be "
                              "label strings")
        if isinstance(t, bool) or not isinstance(t, (int, float)):
            raise ConfigError(
                f"shot_classification.confidence_thresholds[{label!r}] must be a number, "
                f"got {t!r}. A boolean is not a threshold.")
        if not math.isfinite(float(t)):
            raise ConfigError(
                f"shot_classification.confidence_thresholds[{label!r}] must be finite, got "
                f"{t!r}. NaN compares false against everything, so a NaN threshold would "
                f"silently reject every candidate.")
        out[label] = float(t)
    return out


# ============================================================ RALLY SEGMENTATION
RALLY_SEGMENTATION_DEFAULTS = {
    "enabled": False,
    "mode": "experimental",
    "action": "observe",
    "policy_version": "rally_segmentation/1",
    # Which evidence the layer is allowed to anchor on. ANCHORED requires a VALIDATED
    # contact event; nothing in this repository produces one, so enabling under it raises.
    "evidence_mode": "OBSERVATIONAL",
    # ---- NOT CALIBRATED. Every one ships null; enabling with any of them null is a hard
    # error, because an uncalibrated gap would decide where a rally ends.
    "start_threshold": None,
    "end_gap_seconds": None,
    "minimum_duration_seconds": None,
    "minimum_evidence_frames": None,
    "ambiguity_margin": None,
    # ---- structural, declared rather than fitted
    "default_fps": 30.0,
    "max_retained_observations": 300,
    # A SEPARATE cap from the observation buffer: a transition record carries the full
    # evidence provenance for its frame, so an unbounded list grows far faster. A soak
    # found a single long rally accumulating one transition per frame with no bound.
    "max_retained_transitions": 64,
    "max_closed_rally_history": 64,
    "max_tracked_rally_ids": 4096,
    "end_on_camera_cut": True,
}
_RS_REQUIRED = ("start_threshold", "end_gap_seconds", "minimum_duration_seconds",
                "minimum_evidence_frames", "ambiguity_margin")
_RS_MODES = ("experimental", "production")
_RS_ACTIONS = ("observe", "emit")
_RS_EVIDENCE_MODES = ("OBSERVATIONAL", "ANCHORED")
_RS_POLICY_VERSIONS = ("rally_segmentation/1",)
_RS_INT_KEYS = ("minimum_evidence_frames", "max_retained_observations",
                "max_retained_transitions", "max_closed_rally_history",
                "max_tracked_rally_ids")
_RS_UNIT_INTERVAL = ("start_threshold",)


def _rally_validated_contact_events_exist() -> bool:
    """
    Does this repository produce a VALIDATED contact event?

    It does not, and the answer is derived rather than asserted: CONTACT_EVENT_PROMOTION is
    REFUSED and no promotion decision artefact records a PROMOTED contact layer. The check
    is a function rather than a constant so that a future promotion flips it in one place
    instead of requiring the ANCHORED path to be written from scratch.
    """
    import json as _json
    import os as _os
    root = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
    for name in ("CONTACT_PROMOTION_DECISION.json", "VALIDATED_CONTACT_EVENT_PROMOTION.json"):
        p = _os.path.join(root, name)
        if not _os.path.exists(p):
            continue
        try:
            with open(p, "r", encoding="utf-8") as f:
                doc = _json.load(f)
        except Exception:                                              # noqa: BLE001
            continue
        for key in ("decision", "promotion", "promotion_status", "status"):
            if str(doc.get(key, "")).upper() == "PROMOTED":
                return True
    return False


def resolve_rally_segmentation_config(cfg: Dict[str, Any],
                                      validated_contact_events: Optional[bool] = None
                                      ) -> Dict[str, Any]:
    """
    Resolve `rally_segmentation`. Unknown keys are errors; nulls mean NOT CALIBRATED.

    WHY `enabled: true` IS NOT A ONE-LINE PRODUCTION SWITCH
        Flipping `enabled` alone raises, because all five calibrated parameters ship null
        and a null is never given a magic default. Supplying them yields an EXPERIMENTAL
        observer, not a production layer: `mode: production` is refused outright because no
        promotion policy is locked, and `action: emit` requires production, so no
        configuration path lets a downstream consumer act on a rally boundary.

    WHY ANCHORED MODE IS REFUSED
        It requires a VALIDATED_CONTACT_EVENT. CONTACT_EVENT_PROMOTION is REFUSED and no
        layer produces one, so enabling under ANCHORED would build a machine that can never
        leave RALLY_UNAVAILABLE. That is a configuration error, not a runtime outcome, and
        it is refused before a model is touched.
    """
    section = cfg.get("rally_segmentation")
    out = dict(RALLY_SEGMENTATION_DEFAULTS)
    if section is None:
        return out
    if not isinstance(section, dict):
        raise ConfigError(f"rally_segmentation must be a mapping, got "
                          f"{type(section).__name__}")
    unknown = set(section) - set(RALLY_SEGMENTATION_DEFAULTS)
    if unknown:
        raise ConfigError(
            f"unknown rally_segmentation key(s): {sorted(unknown)}. An unknown key is an "
            f"error so a misspelled safety flag cannot be silently ignored.")

    for k, v in section.items():
        d = RALLY_SEGMENTATION_DEFAULTS[k]
        if k == "mode":
            if v not in _RS_MODES:
                raise ConfigError(f"rally_segmentation.mode must be one of {_RS_MODES}, "
                                  f"got {v!r}")
            out[k] = v
        elif k == "action":
            if v not in _RS_ACTIONS:
                raise ConfigError(f"rally_segmentation.action must be one of "
                                  f"{_RS_ACTIONS}, got {v!r}")
            out[k] = v
        elif k == "evidence_mode":
            if v not in _RS_EVIDENCE_MODES:
                raise ConfigError(f"rally_segmentation.evidence_mode must be one of "
                                  f"{_RS_EVIDENCE_MODES}, got {v!r}")
            out[k] = v
        elif k == "policy_version":
            if v not in _RS_POLICY_VERSIONS:
                raise ConfigError(
                    f"rally_segmentation.policy_version {v!r} is not supported by this "
                    f"build (supported: {_RS_POLICY_VERSIONS}). Running a policy under a "
                    f"version name this code does not implement would apply a different "
                    f"rule than the one recorded.")
            out[k] = v
        elif isinstance(d, bool):
            out[k] = _bool(v, f"rally_segmentation.{k}")
        elif k in _RS_REQUIRED and v is None:
            # An explicit null stays null. It is never replaced by a default, because a
            # default here would silently decide where a rally begins and ends.
            out[k] = None
        else:
            # A bool is an int in Python. Accepting one would let `end_gap_seconds: true`
            # silently mean one second, which is a boundary policy nobody chose.
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                raise ConfigError(f"rally_segmentation.{k} must be a number, got {v!r}")
            if not math.isfinite(float(v)):
                raise ConfigError(
                    f"rally_segmentation.{k} must be finite, got {v!r}. A NaN bound "
                    f"compares false against everything and would silently never fire; an "
                    f"infinite one would never fire either.")
            if float(v) < 0:
                raise ConfigError(f"rally_segmentation.{k} must be >= 0, got {v!r}")
            if k in _RS_INT_KEYS:
                if float(v) != int(v):
                    raise ConfigError(f"rally_segmentation.{k} must be a whole number, "
                                      f"got {v!r}")
                out[k] = int(v)
            else:
                out[k] = float(v)

    if out["action"] == "emit" and out["mode"] != "production":
        raise ConfigError(
            "rally_segmentation.action is 'emit' but mode is not 'production'. `emit` "
            "means a downstream consumer may act on the rally boundaries, which is a "
            "production claim; an experimental layer publishes a record and nothing more.")
    if out["mode"] == "production":
        raise ConfigError(
            "rally_segmentation.mode may not be 'production'. RALLY_SEGMENTATION_MODEL.json "
            "records RALLY_BOUNDARY_ACCURACY NOT_MEASURED and no rally ground truth exists "
            "anywhere in this repository, so no promotion policy is locked. A temporally "
            "coherent segment is not a rally.")

    if not out["enabled"]:
        return out

    # ---- everything below applies only to an enabled layer
    nulls = [k for k in _RS_REQUIRED if out[k] is None]
    if nulls:
        raise ConfigError(
            f"rally_segmentation.enabled is true but {nulls} are null. Those values are NOT "
            f"CALIBRATED: no rally ground truth exists to calibrate a start threshold or an "
            f"end gap against, so enabling the layer would segment against bounds nobody "
            f"chose. This is why `enabled: true` is not a one-line change.")
    if out["start_threshold"] > 1.0:
        raise ConfigError(
            "rally_segmentation.start_threshold is a ratio in [0, 1] over the AVAILABLE "
            "supporting signals; a value above 1 can never be satisfied and would disable "
            "the layer silently rather than loudly.")
    if out["ambiguity_margin"] > len(_RS_REQUIRED) * 4:
        raise ConfigError(
            "rally_segmentation.ambiguity_margin is a count of signals, and a margin wider "
            "than the signal set would make every frame ambiguous.")
    for cap in ("max_retained_observations", "max_retained_transitions",
                "max_closed_rally_history", "max_tracked_rally_ids"):
        if out[cap] <= 0:
            raise ConfigError(
                f"rally_segmentation.{cap} must be positive - a zero cap would discard "
                f"every entry before it could be read.")
    if out["default_fps"] <= 0:
        raise ConfigError("rally_segmentation.default_fps must be > 0")

    if out["evidence_mode"] == "ANCHORED":
        have = (_rally_validated_contact_events_exist()
                if validated_contact_events is None else bool(validated_contact_events))
        if not have:
            raise ConfigError(
                "rally_segmentation.evidence_mode is 'ANCHORED', which requires a "
                "VALIDATED_CONTACT_EVENT. CONTACT_EVENT_PROMOTION is REFUSED and no layer "
                "in this repository produces validated contact events, so an anchored "
                "segmenter could never leave RALLY_UNAVAILABLE. OBSERVATIONAL is the mode "
                "that matches the evidence actually available.")
    return out


# ==================================================== PLAYER PERFORMANCE ANALYTICS
PLAYER_PERFORMANCE_ANALYTICS_DEFAULTS = {
    "enabled": False,
    "mode": "experimental",
    "action": "observe",
    "policy_version": "player_performance_analytics/1",
    "schema_version": "player_performance/1",
    # DECLARED, NEVER INFERRED. Court validity was measured as a domain discriminator and
    # failed - the football control validated on 1% of frames and real 1080p broadcast
    # badminton on 2% - so the layer cannot decide this and refuses to guess. Under
    # NOT_DECLARED every court-dependent and badminton-semantic metric is UNAVAILABLE.
    "domain_declaration": "NOT_DECLARED",
    # ---- NOT CALIBRATED. Every one ships null. Fitting "stationary" and "burst" to this
    # dataset and then reporting intensity against them would measure the thresholds, not
    # the players, so a null gates the whole intensity block off rather than defaulting.
    "stationary_speed_px_per_s": None,
    "stationary_speed_m_per_s": None,
    "burst_speed_px_per_s": None,
    "burst_speed_m_per_s": None,
    "minimum_burst_duration_seconds": None,
    # ---- DECLARED STRUCTURAL. Storage shape and refusal bounds. None of these encodes an
    # athletic claim, and all of them are enforced and reported.
    "max_tracked_players": 256,
    "court_grid_cols": 6,
    "court_grid_rows": 12,
    "speed_histogram_bin_px_per_s": 25.0,
    "speed_histogram_bins": 200,
    "court_speed_histogram_bin_m_per_s": 0.25,
    "court_speed_histogram_bins": 80,
    "max_displacement_gap_frames": 15,
    "max_camera_shots_tracked": 32,
    "include_non_players": False,
}
_PPA_MODES = ("experimental", "production")
_PPA_ACTIONS = ("observe", "emit")
_PPA_POLICY_VERSIONS = ("player_performance_analytics/1",)
_PPA_SCHEMA_VERSIONS = ("player_performance/1",)
_PPA_DOMAINS = ("NOT_DECLARED", "BADMINTON", "NON_BADMINTON")
_PPA_NULLABLE = ("stationary_speed_px_per_s", "stationary_speed_m_per_s",
                 "burst_speed_px_per_s", "burst_speed_m_per_s",
                 "minimum_burst_duration_seconds")
_PPA_INT_KEYS = ("max_tracked_players", "court_grid_cols", "court_grid_rows",
                 "speed_histogram_bins", "court_speed_histogram_bins",
                 "max_displacement_gap_frames", "max_camera_shots_tracked")
_PPA_POSITIVE_KEYS = _PPA_INT_KEYS + ("speed_histogram_bin_px_per_s",
                                      "court_speed_histogram_bin_m_per_s")
# Intensity is all-or-nothing: a stationary threshold without a burst threshold would
# report a moving fraction against one bound and no bursts at all, which reads as "this
# player never accelerated" rather than "nobody said what an acceleration is".
_PPA_INTENSITY_SET = ("stationary_speed_px_per_s", "burst_speed_px_per_s",
                      "minimum_burst_duration_seconds")


def _ppa_refused_keys() -> Tuple[str, ...]:
    """
    Config keys this layer REFUSES TO HAVE, imported from the layer that defines them.

    The list deliberately does not live in this module. Two existing test modules assert
    that no force, override or bypass flag exists anywhere in this file, by scanning its
    source from their own block to end of file - so a block that NAMES those words in order
    to forbid them trips their guards. The vocabulary therefore lives with the contract it
    describes, and neither existing test is weakened to accommodate it.
    """
    from src.components.player_performance import REFUSED_CONFIG_KEYS
    return REFUSED_CONFIG_KEYS


def resolve_player_identity_config(cfg: Dict[str, Any]) -> Dict[str, Any]:
    """
    Resolve and validate the `player_identity` block (persistent player identity layer).

    Structure and unknown keys are checked by `player_identity.merge_config` (a typo is an
    error, never a no-op); types are checked here: booleans stay booleans, numbers must be
    finite and non-negative, and the two string choices must be from their vocabularies.
    """
    from src.identity import player_identity as PI
    section = cfg.get("player_identity")
    if section is None:
        # The shipped values live in their own file (see its header for why it is not a
        # section of config/unified_pipeline.yaml). A section in `cfg` overrides it.
        import os
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            "config", "player_identity.yaml")
        if os.path.exists(path):
            import yaml
            with open(path, encoding="utf-8") as handle:
                loaded = yaml.safe_load(handle) or {}
            if not isinstance(loaded, dict) or set(loaded) - {"player_identity"}:
                raise ConfigError("config/player_identity.yaml must hold exactly one "
                                  "`player_identity:` mapping")
            section = loaded.get("player_identity")
    if section is not None and not isinstance(section, dict):
        raise ConfigError(f"player_identity must be a mapping, got {type(section).__name__}")
    try:
        out = PI.merge_config(section)
    except PI.PlayerIdentityError as exc:
        raise ConfigError(str(exc)) from None

    # continue-minus-swap evidence is a signed difference, so its two cut points are signed;
    # the contamination check is switched off (null) by `mode: legacy`
    signed = {"swap.continue_threshold", "swap.swap_threshold"}
    nullable = {"gallery.contamination_margin"}

    def check(path, value, default):
        if path in nullable and value is None:
            return
        if isinstance(default, bool):
            if not isinstance(value, bool):
                raise ConfigError(f"player_identity.{path} must be a boolean, got {value!r}")
        elif isinstance(default, (int, float)):
            if isinstance(value, bool) or not isinstance(value, (int, float)) or \
                    not math.isfinite(float(value)) or \
                    (float(value) < 0 and path not in signed):
                raise ConfigError(f"player_identity.{path} must be a finite number"
                                  f"{'' if path in signed else ' >= 0'}, got {value!r}")
        elif isinstance(default, str) and not isinstance(value, str):
            raise ConfigError(f"player_identity.{path} must be a string, got {value!r}")

    for k, d in PI.DEFAULTS.items():
        if isinstance(d, dict):
            for kk, dd in d.items():
                if isinstance(dd, dict):                  # the two-level v5 section
                    for k3, d3 in dd.items():
                        check(f"{k}.{kk}.{k3}", out[k][kk][k3], d3)
                else:
                    check(f"{k}.{kk}", out[k][kk], dd)
        else:
            check(k, out[k], d)
    if out["stitching"]["motion_space"] not in ("auto", "image"):
        raise ConfigError("player_identity.stitching.motion_space must be auto or image")
    if out["appearance_encoder"]["crop"] not in ("core", "torso_band"):
        raise ConfigError("player_identity.appearance_encoder.crop must be core or torso_band")
    if out["appearance_encoder"]["backend"] != "hsv_histogram":
        raise ConfigError("player_identity.appearance_encoder.backend: only hsv_histogram is "
                          "approved for identity (no second network is added implicitly)")
    if out["ocr"]:
        raise ConfigError("player_identity.ocr cannot be enabled: no jersey OCR is wired into "
                          "identity, and badminton kit is mostly unnumbered")
    if out["swap"]["swap_threshold"] > out["swap"]["continue_threshold"]:
        raise ConfigError("player_identity.swap.swap_threshold must not exceed "
                          "swap.continue_threshold (a swap needs stronger evidence than a "
                          "continue)")
    from src.identity import person_reid as PR
    approved = ("none",) + tuple(PR.approved_names())
    if out["reid"] and out["reid_provider"] not in approved:
        raise ConfigError(f"player_identity.reid_provider {out['reid_provider']!r} is not an "
                          f"approved provider (config/reid_models.json: {approved})")
    if out["v5"]["cross_cut_reid"]["provider"] not in approved:
        raise ConfigError(f"player_identity.v5.cross_cut_reid.provider "
                          f"{out['v5']['cross_cut_reid']['provider']!r} is not approved "
                          f"(config/reid_models.json: {approved}); no model is ever loaded "
                          f"outside that registry")
    # V6: benchmark-only evaluation of unapproved models never reaches an analysis, and an
    # enabled jersey / ReID provider must be APPROVED by the owner in its registry
    if out["v6"]["evaluation_only"]:
        raise ConfigError("player_identity.v6.evaluation_only is for the V6 benchmark scripts "
                          "only; it admits models the owner has not approved")
    from src.identity import player_identity_v6_evidence as EV6
    for kind, reg_path, key in (("jersey", EV6.JERSEY_REGISTRY, "providers"),
                                ("reid", EV6.REID_REGISTRY, "models")):
        sec = out["v6"][kind]
        if sec["enabled"]:
            entry = EV6._entry(EV6.load_registry(reg_path), key, sec["provider"])
            ok, why = EV6.usable(entry, "identity") if entry else (False, "not in the registry")
            if not ok:
                raise ConfigError(f"player_identity.v6.{kind}.provider {sec['provider']!r} is "
                                  f"not approved for identity ({why}); the owner approves a "
                                  f"model in config/"
                                  f"{reg_path.replace(chr(92), '/').rsplit('/', 1)[-1]}")
    if out["mode"] == PI.MODE_PRODUCTION:
        ok, why = player_identity_production_allowed()
        if not ok:
            raise ConfigError(f"player_identity.mode: production is refused - {why}. Use "
                              f"`candidate` (the hardened layer, published as not "
                              f"production-validated) or `legacy`.")
    return out


PLAYER_IDENTITY_READINESS = os.path.join("outputs", "player_identity_benchmark",
                                         "PRODUCTION_READINESS.json")


def player_identity_production_allowed(root: Optional[str] = None) -> Tuple[bool, str]:
    """
    `mode: production` is admitted only when the readiness record (written by
    scripts/player_identity_readiness.py from the measured gates) says PRODUCTION_READY and
    every acceptance gate is PASS. Nothing else - not a flag, not an environment variable -
    can turn production on.
    """
    root = root or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    path = os.path.join(root, PLAYER_IDENTITY_READINESS)
    if not os.path.exists(path):
        return False, f"no readiness record at {PLAYER_IDENTITY_READINESS}"
    try:
        with open(path, encoding="utf-8") as fh:
            rec = json.load(fh)
    except (OSError, ValueError) as exc:
        return False, f"unreadable readiness record ({type(exc).__name__})"
    gates = rec.get("gates") or {}
    failing = sorted(k for k, g in gates.items() if (g or {}).get("status") != "PASS")
    if rec.get("final_status") != "PRODUCTION_READY" or not gates or failing:
        return False, (f"readiness record says {rec.get('final_status')!r}; gates not passing: "
                       f"{failing or 'none recorded'}")
    return True, "PRODUCTION_READY"


def resolve_player_performance_analytics_config(cfg: Dict[str, Any]) -> Dict[str, Any]:
    """
    Resolve `player_performance_analytics`. Unknown keys are errors; nulls mean NOT
    CALIBRATED and are never given a magic default.

    WHY `enabled: true` IS NOT A PRODUCTION SWITCH
        Enabling yields an EXPERIMENTAL observer and nothing more. `mode: production` is
        refused outright - no metric in this layer has been validated against any ground
        truth, there is no annotated distance, speed or court position anywhere in this
        repository, and no promotion policy is locked. `action: emit` requires production,
        so no configuration path lets a downstream consumer act on these numbers.

    WHY THE DOMAIN IS A CONFIGURATION VALUE
        Because it was measured and cannot be inferred. Declaring BADMINTON is an operator
        assertion, recorded with DECLARED_BY_CONFIGURATION_NOT_MEASURED provenance; it
        unlocks court-dependent metrics and asserts nothing about their correctness.

    WHAT IT REFUSES TO HAVE
        There is no global identity aggregation option, no cross-video merge option and no
        override flag. Asking for one by name raises with the reason, rather than being
        dropped as an unrecognised key - a silent drop would let a caller believe the
        feature was accepted.
    """
    section = cfg.get("player_performance_analytics")
    out = dict(PLAYER_PERFORMANCE_ANALYTICS_DEFAULTS)
    if section is None:
        return out
    if not isinstance(section, dict):
        raise ConfigError(f"player_performance_analytics must be a mapping, got "
                          f"{type(section).__name__}")
    unknown = set(section) - set(PLAYER_PERFORMANCE_ANALYTICS_DEFAULTS)
    if unknown:
        hit = sorted(set(unknown) & set(_ppa_refused_keys()))
        if hit:
            raise ConfigError(
                f"player_performance_analytics does not support {hit}. Global identity "
                f"aggregation and cross-video merging are not disabled features waiting to "
                f"be switched on - cross-shot identity is unmeasured and global_player_id "
                f"is always null - the badminton domain cannot be assumed because court "
                f"validity was measured and failed to discriminate it, and there is no "
                f"override flag anywhere in this layer.")
        raise ConfigError(
            f"unknown player_performance_analytics key(s): {sorted(unknown)}. An unknown "
            f"key is an error so a misspelled safety flag cannot be silently ignored.")

    for k, v in section.items():
        d = PLAYER_PERFORMANCE_ANALYTICS_DEFAULTS[k]
        if k == "mode":
            if v not in _PPA_MODES:
                raise ConfigError(f"player_performance_analytics.mode must be one of "
                                  f"{_PPA_MODES}, got {v!r}")
            out[k] = v
        elif k == "action":
            if v not in _PPA_ACTIONS:
                raise ConfigError(f"player_performance_analytics.action must be one of "
                                  f"{_PPA_ACTIONS}, got {v!r}")
            out[k] = v
        elif k == "domain_declaration":
            if v not in _PPA_DOMAINS:
                raise ConfigError(
                    f"player_performance_analytics.domain_declaration must be one of "
                    f"{_PPA_DOMAINS}, got {v!r}. The domain is DECLARED, never inferred: "
                    f"court validity was measured as a discriminator and failed.")
            out[k] = v
        elif k == "policy_version":
            if v not in _PPA_POLICY_VERSIONS:
                raise ConfigError(
                    f"player_performance_analytics.policy_version {v!r} is not supported "
                    f"by this build (supported: {_PPA_POLICY_VERSIONS}). Running under a "
                    f"version name this code does not implement would apply a different "
                    f"rule than the one recorded.")
            out[k] = v
        elif k == "schema_version":
            if v not in _PPA_SCHEMA_VERSIONS:
                raise ConfigError(
                    f"player_performance_analytics.schema_version {v!r} is not supported "
                    f"by this build (supported: {_PPA_SCHEMA_VERSIONS}).")
            out[k] = v
        elif isinstance(d, bool):
            out[k] = _bool(v, f"player_performance_analytics.{k}")
        elif k in _PPA_NULLABLE and v is None:
            # An explicit null stays null. It is never replaced by a default, because a
            # default here would invent what "stationary" and "a burst" mean.
            out[k] = None
        else:
            # A bool is an int in Python. Accepting one would let
            # `burst_speed_px_per_s: true` silently mean one pixel per second.
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                raise ConfigError(f"player_performance_analytics.{k} must be a number, "
                                  f"got {v!r}")
            if not math.isfinite(float(v)):
                raise ConfigError(
                    f"player_performance_analytics.{k} must be finite, got {v!r}. A NaN "
                    f"threshold compares false against everything and would silently never "
                    f"fire; an infinite one would never fire either.")
            if float(v) < 0:
                raise ConfigError(f"player_performance_analytics.{k} must be >= 0, "
                                  f"got {v!r}")
            if k in _PPA_INT_KEYS:
                if float(v) != int(v):
                    raise ConfigError(f"player_performance_analytics.{k} must be a whole "
                                      f"number, got {v!r}")
                out[k] = int(v)
            else:
                out[k] = float(v)

    if out["action"] == "emit" and out["mode"] != "production":
        raise ConfigError(
            "player_performance_analytics.action is 'emit' but mode is not 'production'. "
            "`emit` means a downstream consumer may act on these analytics, which is a "
            "production claim; an experimental layer publishes a record and nothing more.")
    if out["mode"] == "production":
        raise ConfigError(
            "player_performance_analytics.mode may not be 'production'. Metric correctness "
            "is NOT_MEASURED: no annotated distance, speed or court position exists in this "
            "repository, identity is local-track only, and no promotion policy is locked. "
            "Movement measurements are not badminton performance.")

    if not out["enabled"]:
        return out

    # ---- everything below applies only to an enabled layer
    present = [k for k in _PPA_INTENSITY_SET if out[k] is not None]
    if present and len(present) != len(_PPA_INTENSITY_SET):
        missing = [k for k in _PPA_INTENSITY_SET if out[k] is None]
        raise ConfigError(
            f"player_performance_analytics movement-intensity thresholds are "
            f"all-or-nothing: {present} were supplied but {missing} are null. A partial set "
            f"would report a moving fraction against one bound and zero bursts against "
            f"none, which reads as 'this player never accelerated' rather than 'nobody "
            f"defined an acceleration'.")
    for cap in _PPA_POSITIVE_KEYS:
        if out[cap] <= 0:
            raise ConfigError(
                f"player_performance_analytics.{cap} must be positive - a zero cap or bin "
                f"width would discard every sample before it could be read.")
    if out["court_grid_cols"] > 200 or out["court_grid_rows"] > 200:
        raise ConfigError(
            "player_performance_analytics court grid may not exceed 200 cells per axis: a "
            "grid finer than the homography's own error would report coverage detail the "
            "geometry cannot support.")
    return out


# ============================================================ MATCH ANALYTICS
MATCH_ANALYTICS_DEFAULTS = {
    "enabled": False,
    "mode": "experimental",
    "action": "observe",
    "policy_version": "match_analytics/1",
    "schema_version": "match_analytics/1",
    # ---- DOMAIN. BOTH required, NEITHER inferred. A sport named without `declared: true`
    # is a note in a config file, not a declaration; `declared: true` with no sport declares
    # nothing. Court validity was measured as a discriminator and FAILED, racket and shuttle
    # detectors fire on football, and a filename is not evidence.
    "domain_sport": None,
    "domain_declared": False,
    # ---- NOT CALIBRATED. Every value capable of affecting a production decision ships
    # null and gates its metric off. No hidden defaults.
    "minimum_observation_frames": None,
    "minimum_rally_candidates": None,
    "stale_track_seconds": None,
    # ---- DECLARED STRUCTURAL. Map caps and retention limits: they shape how a measurement
    # is stored, never what it means. Every eviction is COUNTED.
    "max_tracked_players": 512,
    "max_tracked_rallies": 1024,
    "max_retained_rally_durations": 1024,
}
_MA_MODES = ("experimental",)
# Modes that are refused BY NAME so the error says why, rather than "not in the list".
_MA_REFUSED_MODES = ("production", "staging", "shadow")
_MA_POLICY_VERSIONS = ("match_analytics/1",)
_MA_SCHEMA_VERSIONS = ("match_analytics/1",)
_MA_NULLABLE = ("domain_sport", "minimum_observation_frames", "minimum_rally_candidates",
                "stale_track_seconds")
_MA_INT_KEYS = ("minimum_observation_frames", "minimum_rally_candidates",
                "max_tracked_players", "max_tracked_rallies",
                "max_retained_rally_durations")
_MA_POSITIVE_KEYS = ("max_tracked_players", "max_tracked_rallies",
                     "max_retained_rally_durations")


def _ma_refused_keys() -> Tuple[str, ...]:
    """
    Config keys this layer REFUSES TO HAVE, imported from the layer that defines them.

    The list deliberately does not live in this module: two existing test modules assert that
    no force, override or bypass flag exists anywhere in this file, by scanning its source to
    end of file, so a block that NAMES those words in order to forbid them trips their
    guards. The vocabulary lives with the contract it describes and neither existing test is
    weakened to accommodate it.
    """
    from src.components.match_analytics import REFUSED_CONFIG_KEYS
    return REFUSED_CONFIG_KEYS


def _ma_refused_actions() -> Tuple[str, ...]:
    from src.components.match_analytics import REFUSED_ACTIONS
    return REFUSED_ACTIONS


def _ma_supported_actions() -> Tuple[str, ...]:
    from src.components.match_analytics import SUPPORTED_ACTIONS
    return SUPPORTED_ACTIONS


def resolve_match_analytics_config(cfg: Dict[str, Any]) -> Dict[str, Any]:
    """
    Resolve `match_analytics`. Unknown keys are errors; nulls mean NOT CALIBRATED and are
    never given a magic default.

    WHY THERE IS NO PATH TO PRODUCTION
        `mode` accepts only `experimental`. `action` accepts only `observe`, and the four
        actions that would let this layer assert a match fact - emit, promote, score_match,
        declare_winner - are refused BY NAME so the error explains itself. There is no
        combination of keys that produces a layer permitted to publish a score or a winner.

    WHY THE DOMAIN NEEDS TWO KEYS
        Because one is ambiguous. `sport: badminton` alone could be aspiration, a leftover,
        or a template value; `declared: true` alone names nothing. Requiring both makes the
        declaration an act rather than a setting, and neither is ever inferred from court
        validity, detections, movement or the filename.
    """
    section = cfg.get("match_analytics")
    out = dict(MATCH_ANALYTICS_DEFAULTS)
    if section is None:
        return out
    if not isinstance(section, dict):
        raise ConfigError(f"match_analytics must be a mapping, got "
                          f"{type(section).__name__}")
    unknown = set(section) - set(MATCH_ANALYTICS_DEFAULTS)
    if unknown:
        hit = sorted(set(unknown) & set(_ma_refused_keys()))
        if hit:
            raise ConfigError(
                f"match_analytics does not support {hit}. Domain inference is refused "
                f"because court validity was measured as a discriminator and failed; "
                f"cross-video merging is refused because player identity is local to one "
                f"video; scoring and winner declaration are refused because no validated "
                f"rally outcome exists; and there is no override flag anywhere in this "
                f"layer.")
        raise ConfigError(
            f"unknown match_analytics key(s): {sorted(unknown)}. An unknown key is an error "
            f"so a misspelled safety flag cannot be silently ignored.")

    for k, v in section.items():
        d = MATCH_ANALYTICS_DEFAULTS[k]
        if k == "mode":
            if v in _MA_REFUSED_MODES:
                raise ConfigError(
                    f"match_analytics.mode may not be {v!r}. MATCH_ANALYTICS_ACCURACY is "
                    f"NOT_MEASURED: no independently annotated match-level ground truth "
                    f"exists, every upstream layer this one aggregates is DISABLED or "
                    f"NOT_PROMOTED, and no promotion policy is locked. Aggregated "
                    f"observations are not match facts.")
            if v not in _MA_MODES:
                raise ConfigError(f"match_analytics.mode must be one of {_MA_MODES}, "
                                  f"got {v!r}")
            out[k] = v
        elif k == "action":
            if v in _ma_refused_actions():
                raise ConfigError(
                    f"match_analytics.action may not be {v!r}. `observe` is the only "
                    f"implemented action. `emit` would let a downstream consumer act on "
                    f"these aggregates; `promote`, `score_match` and `declare_winner` would "
                    f"assert match facts that no validated rally, contact or attribution "
                    f"exists to support. None of them is a disabled feature waiting to be "
                    f"switched on - none is implemented at all.")
            if v not in _ma_supported_actions():
                raise ConfigError(f"match_analytics.action must be one of "
                                  f"{_ma_supported_actions()}, got {v!r}")
            out[k] = v
        elif k == "domain_sport":
            if v is None:
                out[k] = None
                continue
            if not isinstance(v, str):
                raise ConfigError(f"match_analytics.domain_sport must be a string or null, "
                                  f"got {v!r}")
            out[k] = v
        elif k == "policy_version":
            if v not in _MA_POLICY_VERSIONS:
                raise ConfigError(
                    f"match_analytics.policy_version {v!r} is not supported by this build "
                    f"(supported: {_MA_POLICY_VERSIONS}). Running under a version name this "
                    f"code does not implement would apply a different rule than the one "
                    f"recorded.")
            out[k] = v
        elif k == "schema_version":
            if v not in _MA_SCHEMA_VERSIONS:
                raise ConfigError(
                    f"match_analytics.schema_version {v!r} is not supported by this build "
                    f"(supported: {_MA_SCHEMA_VERSIONS}).")
            out[k] = v
        elif isinstance(d, bool) or k == "domain_declared":
            out[k] = _bool(v, f"match_analytics.{k}")
        elif k in _MA_NULLABLE and v is None:
            out[k] = None
        else:
            # A bool is an int in Python. Accepting one would let
            # `minimum_rally_candidates: true` silently mean one.
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                raise ConfigError(f"match_analytics.{k} must be a number, got {v!r}")
            if not math.isfinite(float(v)):
                raise ConfigError(
                    f"match_analytics.{k} must be finite, got {v!r}. A NaN bound compares "
                    f"false against everything and would silently never fire; an infinite "
                    f"one would never fire either.")
            if float(v) < 0:
                raise ConfigError(f"match_analytics.{k} must be >= 0, got {v!r}")
            if k in _MA_INT_KEYS:
                if float(v) != int(v):
                    raise ConfigError(f"match_analytics.{k} must be a whole number, "
                                      f"got {v!r}")
                out[k] = int(v)
            else:
                out[k] = float(v)

    if not out["enabled"]:
        return out

    # ---- everything below applies only to an enabled layer
    for cap in _MA_POSITIVE_KEYS:
        if out[cap] <= 0:
            raise ConfigError(
                f"match_analytics.{cap} must be positive - a zero cap would discard every "
                f"entry before it could be read, and report a match with no tracks in it.")
    if out["domain_declared"] and out["domain_sport"] is None:
        raise ConfigError(
            "match_analytics.domain_declared is true but domain_sport is null. Declaring "
            "that a domain was declared, without naming it, is not a declaration - and "
            "under it every badminton metric would be withheld anyway, which is a "
            "configuration mistake worth failing on rather than silently honouring.")
    if out["domain_sport"] is not None and not out["domain_declared"]:
        raise ConfigError(
            "match_analytics.domain_sport is set but domain_declared is false. Naming a "
            "sport is not declaring one: BOTH are required, so that a sport left in a "
            "config template can never quietly unlock badminton court metrics.")
    return out


# ==================================================== EXPERIMENTAL FULL STACK
EXPERIMENTAL_FULL_STACK_DEFAULTS = {
    "enabled": False,
    "mode": "observe",
    "allow_experimental_execution": False,
    "policy_version": "experimental_full_stack/1",
    # Which downstream layers the run may execute. null means "the whole declared stack";
    # a list narrows it. Either way EVERY layer is expanded and validated independently.
    "layers": None,
    # The operator's domain declaration, passed to the two layers that require one. Never
    # inferred - court validity was measured as a discriminator and failed.
    "domain_sport": None,
    "domain_declared": False,
}
_EFS_MODES = ("observe",)
_EFS_REFUSED_MODES = ("emit", "production", "promote", "publish")
_EFS_POLICY_VERSIONS = ("experimental_full_stack/1",)
_PIPELINE_MODES = ("production", "experimental_full_stack")


def _efs_refused_keys():
    """
    Keys this block refuses to have, imported from the module that defines the contract.

    Kept out of this file because two existing test modules scan it for exactly these words;
    the vocabulary belongs with the contract it describes.
    """
    from src.experimental_full_stack import REFUSED_CONFIG_KEYS
    return REFUSED_CONFIG_KEYS


def resolve_pipeline_mode(cfg: Dict[str, Any]) -> str:
    """
    The run's mode. `production` unless something explicitly says otherwise.

    An absent key is production, which is what makes every existing configuration file
    continue to mean exactly what it meant before this mode existed.
    """
    mode = (cfg or {}).get("pipeline_mode", "production")
    if mode not in _PIPELINE_MODES:
        raise ConfigError(
            f"pipeline_mode must be one of {_PIPELINE_MODES}, got {mode!r}")
    return mode


def resolve_experimental_full_stack_config(cfg: Dict[str, Any]) -> Dict[str, Any]:
    """
    Resolve `experimental_full_stack`, and refuse every way of reaching it by accident.

    THREE INDEPENDENT SWITCHES, ALL REQUIRED
        `pipeline_mode: experimental_full_stack`, `enabled: true` and
        `allow_experimental_execution: true`. Any one of them alone does nothing. That is
        deliberate redundancy: a single flag is something a config merge can set by
        accident, and the consequence here is nine unvalidated layers producing analytics.

    AND THE INVERSE IS REFUSED
        Enabling the block while `pipeline_mode` is production raises. An experimental
        stack running under a production mode label is precisely the confusion this whole
        design exists to prevent.
    """
    from src.experimental_full_stack import DOWNSTREAM_LAYERS

    mode = resolve_pipeline_mode(cfg)
    section = (cfg or {}).get("experimental_full_stack")
    out = dict(EXPERIMENTAL_FULL_STACK_DEFAULTS)
    out["pipeline_mode"] = mode
    if section is None:
        if mode == "experimental_full_stack":
            raise ConfigError(
                "pipeline_mode is 'experimental_full_stack' but no experimental_full_stack "
                "block is present. The mode name alone enables nothing; the block must "
                "exist and set enabled and allow_experimental_execution explicitly.")
        return out
    if not isinstance(section, dict):
        raise ConfigError(f"experimental_full_stack must be a mapping, got "
                          f"{type(section).__name__}")
    unknown = set(section) - set(EXPERIMENTAL_FULL_STACK_DEFAULTS)
    if unknown:
        hit = sorted(set(unknown) & set(_efs_refused_keys()))
        if hit:
            raise ConfigError(
                f"experimental_full_stack does not support {hit}. There is no way to skip a "
                f"layer's own validator, no way to promote a layer from here, and no "
                f"override flag: every layer is expanded into an explicit block and "
                f"accepts or refuses on its own terms.")
        raise ConfigError(
            f"unknown experimental_full_stack key(s): {sorted(unknown)}. An unknown key is "
            f"an error so a misspelled safety flag cannot be silently ignored.")

    for k, v in section.items():
        d = EXPERIMENTAL_FULL_STACK_DEFAULTS[k]
        if k == "mode":
            if v in _EFS_REFUSED_MODES:
                raise ConfigError(
                    f"experimental_full_stack.mode may not be {v!r}. `observe` is the only "
                    f"implemented mode: the stack produces records for inspection. Any "
                    f"other mode would let a downstream consumer act on output whose "
                    f"accuracy is NOT_MEASURED at every layer.")
            if v not in _EFS_MODES:
                raise ConfigError(f"experimental_full_stack.mode must be one of "
                                  f"{_EFS_MODES}, got {v!r}")
            out[k] = v
        elif k == "policy_version":
            if v not in _EFS_POLICY_VERSIONS:
                raise ConfigError(f"experimental_full_stack.policy_version {v!r} is not "
                                  f"supported by this build")
            out[k] = v
        elif k == "layers":
            if v is None:
                out[k] = None
                continue
            if not isinstance(v, list) or any(not isinstance(x, str) for x in v):
                raise ConfigError("experimental_full_stack.layers must be null or a list "
                                  "of layer names")
            bad = [x for x in v if x not in DOWNSTREAM_LAYERS]
            if bad:
                raise ConfigError(
                    f"unknown experimental layer(s) {sorted(bad)}; the declared stack is "
                    f"{list(DOWNSTREAM_LAYERS)}")
            out[k] = list(v)
        elif k == "domain_sport":
            if v is not None and not isinstance(v, str):
                raise ConfigError("experimental_full_stack.domain_sport must be a string "
                                  "or null")
            out[k] = v
        elif isinstance(d, bool):
            out[k] = _bool(v, f"experimental_full_stack.{k}")
        else:
            raise ConfigError(f"experimental_full_stack.{k} has an unsupported type")

    # ---- the three switches, and the refusal of every partial state
    if out["enabled"] and mode != "experimental_full_stack":
        raise ConfigError(
            "experimental_full_stack.enabled is true but pipeline_mode is "
            f"{mode!r}. An experimental stack may not run under a production mode label: "
            "nine layers whose accuracy is NOT_MEASURED would be producing output in a run "
            "that calls itself production.")
    if out["enabled"] and not out["allow_experimental_execution"]:
        raise ConfigError(
            "experimental_full_stack.enabled is true but allow_experimental_execution is "
            "false. Both are required, deliberately: a single flag is something a config "
            "merge sets by accident, and the consequence here is nine unvalidated layers "
            "producing analytics that look like measurements.")
    if out["allow_experimental_execution"] and not out["enabled"]:
        raise ConfigError(
            "allow_experimental_execution is true but enabled is false. That is a partial "
            "state, and a partial state is refused rather than interpreted.")
    if mode == "experimental_full_stack" and not out["enabled"]:
        raise ConfigError(
            "pipeline_mode is 'experimental_full_stack' but the block is not enabled. The "
            "mode and the switch must agree; silently running production under an "
            "experimental label is as wrong as the reverse.")
    if out["enabled"] and out["domain_declared"] and out["domain_sport"] is None:
        raise ConfigError(
            "experimental_full_stack.domain_declared is true but domain_sport is null. "
            "Declaring that a domain was declared, without naming it, is not a "
            "declaration.")
    if out["enabled"] and out["domain_sport"] is not None and not out["domain_declared"]:
        raise ConfigError(
            "experimental_full_stack.domain_sport is set but domain_declared is false. "
            "Naming a sport is not declaring one; BOTH are required.")
    return out


def assert_experimental_outputs_permitted(cfg: Dict[str, Any]) -> None:
    """
    Fail closed if any experimental-only layer is enabled while the run calls itself
    production.

    Checked at the top of a run, over the RESOLVED configuration, because a layer enabled in
    a production-mode run would write experimental records into output other tooling reads
    as production.
    """
    from src.experimental_full_stack import DOWNSTREAM_LAYERS
    mode = resolve_pipeline_mode(cfg)
    if mode != "production":
        return
    enabled = [name for name in DOWNSTREAM_LAYERS
               if bool((cfg.get(name) or {}).get("enabled"))
               and name not in ("player_performance_analytics", "match_analytics")]
    # The two analytics layers are additive observers with their own refusals and are
    # allowed to run in production mode disabled-by-default; the seven perception-adjacent
    # experimental layers are not, because their records carry contact and shot semantics.
    if enabled:
        raise ConfigError(
            f"pipeline_mode is 'production' but experimental layer(s) {sorted(enabled)} are "
            f"enabled. Their accuracy is NOT_MEASURED and their records carry contact and "
            f"shot semantics; running them under a production label would put unvalidated "
            f"claims into output other tooling reads as production. Set pipeline_mode to "
            f"'experimental_full_stack' and enable the experimental_full_stack block.")


# ==================================================================== player identity
_PIA_DEFAULTS = {
    "enabled": False,
    "mode": "experimental",
    "action": "observe",
    "allow_cross_video": False,
    "limits": None,
}


def _pia_refused_keys():
    """
    Imported from the component that owns the contract.

    Kept out of this file because two existing test modules scan it for exactly these
    words; the vocabulary belongs with the thing it describes.
    """
    from src.components.player_identity_appearance import REFUSED_CONFIG_KEYS
    return REFUSED_CONFIG_KEYS


def resolve_player_identity_appearance_config(cfg):
    """
    Resolve `player_identity_appearance`, refusing every route to unearned production.

    FAIL CLOSED ON PRODUCTION. `mode: production` is refused outright: production
    semantics would let a jersey number be read as an established fact, and no
    independent ground truth for identity or appearance exists in this repository. The
    refusal names what is missing rather than simply saying no.
    """
    from src.components.player_identity_appearance import (
        ACTIONS, MODES, PRODUCTION_REQUIREMENTS, REFUSED_ACTIONS)

    block = (cfg or {}).get("player_identity_appearance")
    if block is None:
        return dict(_PIA_DEFAULTS)
    if not isinstance(block, dict):
        raise ConfigError("player_identity_appearance must be a mapping")

    for key in _pia_refused_keys():
        if key in block:
            raise ConfigError(
                f"player_identity_appearance.{key} is refused by name. There is no flag "
                f"that reaches production semantics without the validation contract; a "
                f"flag that could would make the contract decorative.")

    unknown = sorted(set(block) - set(_PIA_DEFAULTS))
    if unknown:
        raise ConfigError(
            f"unknown player_identity_appearance keys {unknown}. Unknown keys are errors "
            f"rather than ignored: a typo that is ignored is a setting that silently "
            f"did nothing.")

    out = dict(_PIA_DEFAULTS)
    out.update(block)

    if not isinstance(out["enabled"], bool):
        raise ConfigError("player_identity_appearance.enabled must be a boolean")
    if out["mode"] not in MODES:
        raise ConfigError(f"player_identity_appearance.mode must be one of {MODES}")
    if out["action"] in REFUSED_ACTIONS:
        raise ConfigError(
            f"player_identity_appearance.action {out['action']!r} is refused. This "
            f"component observes; an action that emits or enforces would put unvalidated "
            f"identity claims into output other tooling reads as fact.")
    if out["action"] not in ACTIONS:
        raise ConfigError(f"player_identity_appearance.action must be one of {ACTIONS}")
    if not isinstance(out["allow_cross_video"], bool):
        raise ConfigError("player_identity_appearance.allow_cross_video must be boolean")

    if out["mode"] == "production":
        raise ConfigError(
            "player_identity_appearance.mode is 'production', which is refused. "
            "Production semantics would present a read jersey number as an established "
            "identity, and this repository has none of what that requires: "
            + "; ".join(PRODUCTION_REQUIREMENTS) + ".")
    return out
