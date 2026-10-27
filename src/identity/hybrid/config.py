"""
Configuration and rollout of the hybrid identity layer (brief sections 1, 31, 39).

    enabled: false                 -> OFF, whatever `rollout` says (the one-line rollback)
    rollout: off | shadow | hybrid | production

`production` is refused unless the readiness record says READY_FOR_PRODUCTION; a refused
production rollout runs as shadow and says why. Unknown keys and invalid values are refused
at load: a typo must never silently fall back to a default.

INSTANCES (2026-10-09). `instance: production` is the shipped configuration
(config/hybrid_identity.yaml). `instance: trial` is a NON-PRODUCTION configuration
(config/hybrid_identity.trial.yaml), selected per process with the environment variable
HYBRID_IDENTITY_CONFIG, with its own store namespace (store_dir must contain "trial" and differ
from the production store). Asking people questions (`rollout: hybrid`) runs only on a trial
instance until readiness is READY_FOR_PRODUCTION; a production instance configured for hybrid
runs as shadow and says why.
"""
from __future__ import annotations

import copy
import hashlib
import io
import json
import os
from typing import Any, Dict, Optional, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))
CONFIG_PATH = os.path.join(ROOT, "config", "hybrid_identity.yaml")
READINESS_PATH = os.path.join(ROOT, "outputs", "hybrid_identity", "HYBRID_READINESS.json")
VERSION = "hybrid_identity/1"

OFF, SHADOW, HYBRID, PRODUCTION = "off", "shadow", "hybrid", "production"
ROLLOUTS = (OFF, SHADOW, HYBRID, PRODUCTION)
CATEGORIES = ("HIGH", "MEDIUM", "LOW")

PRODUCTION_STORE_DIR = "outputs/hybrid_identity"
INSTANCES = ("production", "trial")

DEFAULTS: Dict[str, Any] = {
    "instance": "production",
    "enabled": False,
    "mode": "hybrid_confirmation",
    "rollout": OFF,
    "base_identity_mode": "persistent",
    "policy": {"auto_min_category": "HIGH", "min_measured_evidence": 2,
               "split_identity_on_purity": True, "transition_half_window_frames": 6,
               "min_question_observations": 15,
               "suspect_override": {"enabled": True, "min_margin": 0.5,
                                    "min_measured_evidence": 5},
               "segment_boundaries": {"enabled": True, "unverified_crossings": True,
                                      "unverified_reasons": ["NO_MEASURABLE_EVIDENCE",
                                                             "CONTRADICTION_NOT_STRONG"],
                                      "same_half_only": True,
                                      "confirmed_rows_only": False,
                                      "kinematic_jump_carry": True,
                                      "jump_split_reasons": ["KINEMATIC_JUMP", "TELEPORT"]},
               # policy v4: decide crossings from calibrated two-sided evidence. Only a
               # calibrated, release-eligible, hash-pinned artifact may be named here
               # (scripts/hybrid_crossing_calibration.py); none exists yet
               "crossing_resolution": {"enabled": False, "model_file": None,
                                       "model_sha256": None, "channels": "production"}},
    "questions": {"max_per_video": 3, "group_max_segments": 5, "cut_priority_factor": 1.5,
                  "ask_when_no_player_is_automatic": True,
                  # v4: "is this the same player in all of these pictures?" and "did they swap
                  # here?" - about anyone, ranked by the identity they can restore
                  "verdict_questions": True, "min_verdict_value_observations": 30,
                  # v4: max_per_video is when the system stops OFFERING; a person who asks for
                  # more keeps getting the next most useful question
                  "continue_after_budget": True},
    "gallery": {"auto_entries": True, "auto_entry_min_seconds": 2.0,
                "auto_entry_min_measured_evidence": 2, "auto_entry_purity": "TRACK_PURE",
                "max_entries_per_profile": 64},
    "cross_video": {"min_independent_evidence": 2, "propose_min_similarity": 0.90,
                    "propose_min_margin": 0.05},
    "performance": {"long_video_seconds": 60, "long_video_max_fps_drop": 0.01,
                    "short_video_max_added_seconds": 10.0},
    "store_dir": PRODUCTION_STORE_DIR,
    # the real-user trial (src/identity/hybrid/trial.py); only on a trial instance
    "trial": {"enabled": False, "manifest": None, "consent_version": None,
              "consent_text": None, "footage_use_confirmed_by": None,
              "session_timeout_minutes": 60, "ask_confidence": True},
    # multi-cue evidence (src/identity/hybrid/cues, reports/HYBRID_IDENTITY_MULTI_CUE_DESIGN.md).
    # OFF. Each cue is switched separately; text needs an owner-APPROVED local provider
    # (config/player_identity_jersey.yaml) and fusion may change a crossing outcome only with a
    # pinned calibration record fitted on human-labelled data - neither exists
    "multi_cue": {
        "enabled": False,
        "roster_dir": "config/rosters",
        "text_provider": "none",
        "text_region": "box_upper",
        "keyframes": {"stride_frames": 10, "min_height_px": 150.0, "max_occlusion": 0.10,
                      "min_sharpness": 60.0, "jpeg_quality": 92},
        "jersey_number": {"enabled": False, "min_views": 2, "min_agreement": 0.66,
                          "view_gap_frames": 30, "valid_range": [0, 99],
                          "allow_unrostered": False},
        "player_name": {"enabled": False, "require_back": True, "min_views": 2,
                        "min_agreement": 0.66, "view_gap_frames": 30,
                        "cluster_similarity": 0.70},
        "shoes": {"enabled": False, "min_patch_px": 8, "min_sharpness": 20.0,
                  "max_overlap": 0.05, "floor_delta": 10.0, "min_shoe_fraction": 0.3,
                  "min_views": 3, "view_gap_frames": 30},
        "association": {"crossing_guard_frames": 15, "max_overlap": 0.10},
        "budget": {"max_reads_per_track_segment": 12, "max_seconds_per_video": 600.0,
                   "reads_per_crossing_side": 4, "crossing_window_frames": 150},
        "fusion": {"apply_to_crossings": False, "require_roster": True,
                   "shoe_contradiction_margin": 0.25, "shoe_teammates_indistinct": 0.85,
                   "cut_link_window_frames": 300, "calibration_file": None,
                   "calibration_sha256": None},
    },
}
MULTI_CUE_PURPOSES = ("identity", "benchmark")


class HybridConfigError(ValueError):
    pass


def _merge(base: Dict[str, Any], over: Dict[str, Any], path: str = "") -> Dict[str, Any]:
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        if k not in base:
            raise HybridConfigError(f"unknown key persistent_identity.{path}{k}")
        if isinstance(base[k], dict):
            if not isinstance(v, dict):
                raise HybridConfigError(f"persistent_identity.{path}{k} must be a mapping")
            out[k] = _merge(base[k], v, f"{path}{k}.")
        else:
            out[k] = v
    return out


def validate(cfg: Dict[str, Any]) -> Dict[str, Any]:
    if cfg["instance"] not in INSTANCES:
        raise HybridConfigError(f"instance must be one of {INSTANCES}")
    sd = str(cfg["store_dir"]).replace("\\", "/").rstrip("/")
    if cfg["instance"] == "trial":
        if sd == PRODUCTION_STORE_DIR or "trial" not in sd:
            raise HybridConfigError("a trial instance needs its own store_dir (containing "
                                    "'trial', never the production store)")
        if cfg["rollout"] == PRODUCTION:
            raise HybridConfigError("a trial instance can never roll out to production")
    elif cfg["trial"]["enabled"]:
        raise HybridConfigError("trial.enabled is allowed only on instance: trial")
    if not isinstance(cfg["enabled"], bool):
        raise HybridConfigError("enabled must be true or false")
    if cfg["mode"] != "hybrid_confirmation":
        raise HybridConfigError("mode must be hybrid_confirmation (the one implemented)")
    if isinstance(cfg["rollout"], bool):
        raise HybridConfigError("rollout is a boolean: YAML reads a bare off/on as false/true "
                                "- quote it (rollout: \"off\")")
    if cfg["rollout"] not in ROLLOUTS:
        raise HybridConfigError(f"rollout must be one of {ROLLOUTS}")
    if cfg["base_identity_mode"] != "persistent":
        raise HybridConfigError("base_identity_mode must be persistent")
    p = cfg["policy"]
    if p["auto_min_category"] not in CATEGORIES:
        raise HybridConfigError(f"policy.auto_min_category must be one of {CATEGORIES}")
    for k in ("min_measured_evidence", "transition_half_window_frames",
              "min_question_observations"):
        if not isinstance(p[k], int) or p[k] < 0:
            raise HybridConfigError(f"policy.{k} must be a non-negative integer")
    q = cfg["questions"]
    if not isinstance(q["max_per_video"], int) or q["max_per_video"] < 0:
        raise HybridConfigError("questions.max_per_video must be a non-negative integer")
    cr = p["crossing_resolution"]
    if cr["channels"] != "production":
        raise HybridConfigError("policy.crossing_resolution.channels must be production: the "
                                "benchmark-only channels need an owner-approved provider")
    if not isinstance(cr["enabled"], bool):
        raise HybridConfigError("policy.crossing_resolution.enabled must be true or false")
    if cr["enabled"]:
        _check_crossing_model(cr)
    cv = cfg["cross_video"]
    if not 0.0 < float(cv["propose_min_similarity"]) <= 1.0:
        raise HybridConfigError("cross_video.propose_min_similarity must be in (0, 1]")
    if int(cv["min_independent_evidence"]) < 2:
        raise HybridConfigError("cross_video.min_independent_evidence below 2 would let one "
                                "kind of evidence (for example the shirt colour) link videos")
    validate_multi_cue(cfg["multi_cue"], "identity")
    return cfg


def validate_multi_cue(mc: Dict[str, Any], purpose: str = "identity") -> Dict[str, Any]:
    """The multi-cue section. `purpose` "benchmark" (scripts only, never a configuration file)
    may apply uncalibrated proposals and drop the roster requirement, for measurement."""
    if purpose not in MULTI_CUE_PURPOSES:
        raise HybridConfigError(f"multi_cue purpose must be one of {MULTI_CUE_PURPOSES}")
    pre = "multi_cue."
    for k in ("enabled",):
        if not isinstance(mc[k], bool):
            raise HybridConfigError(f"{pre}{k} must be true or false")
    for c in ("jersey_number", "player_name", "shoes"):
        if not isinstance(mc[c]["enabled"], bool):
            raise HybridConfigError(f"{pre}{c}.enabled must be true or false")
        if not isinstance(mc[c]["min_views"], int) or mc[c]["min_views"] < 2:
            raise HybridConfigError(f"{pre}{c}.min_views must be an integer >= 2: one view "
                                    f"(however many adjacent frames) is never a consensus")
        if not isinstance(mc[c]["view_gap_frames"], int) or mc[c]["view_gap_frames"] < 1:
            raise HybridConfigError(f"{pre}{c}.view_gap_frames must be a positive integer")
    for c in ("jersey_number", "player_name"):
        if not 0.5 < float(mc[c]["min_agreement"]) <= 1.0:
            raise HybridConfigError(f"{pre}{c}.min_agreement must be in (0.5, 1]")
    lo, hi = mc["jersey_number"]["valid_range"]
    if not (isinstance(lo, int) and isinstance(hi, int) and 0 <= lo <= hi <= 999):
        raise HybridConfigError(f"{pre}jersey_number.valid_range must be [lo, hi] in 0..999")
    if not 0.0 < float(mc["player_name"]["cluster_similarity"]) <= 1.0:
        raise HybridConfigError(f"{pre}player_name.cluster_similarity must be in (0, 1]")
    if mc["text_region"] not in ("box_upper", "pose_torso"):
        raise HybridConfigError(f"{pre}text_region must be box_upper or pose_torso")
    if not isinstance(mc["text_provider"], str) or not mc["text_provider"]:
        raise HybridConfigError(f"{pre}text_provider must name a jersey provider or none")
    for k in ("max_overlap",):
        if not 0.0 <= float(mc["association"][k]) <= 1.0:
            raise HybridConfigError(f"{pre}association.{k} must be in [0, 1]")
    if int(mc["association"]["crossing_guard_frames"]) < 0:
        raise HybridConfigError(f"{pre}association.crossing_guard_frames must be >= 0")
    if int(mc["budget"]["max_reads_per_track_segment"]) < 0 or \
            int(mc["budget"]["reads_per_crossing_side"]) < 0 or \
            int(mc["budget"]["crossing_window_frames"]) < 0 or \
            float(mc["budget"]["max_seconds_per_video"]) <= 0:
        raise HybridConfigError(f"{pre}budget values must be positive")
    f = mc["fusion"]
    for k in ("apply_to_crossings", "require_roster"):
        if not isinstance(f[k], bool):
            raise HybridConfigError(f"{pre}fusion.{k} must be true or false")
    if purpose != "benchmark":
        if not f["require_roster"]:
            raise HybridConfigError(f"{pre}fusion.require_roster may be off only in a benchmark "
                                    f"run: text is identity evidence only when a verified "
                                    f"roster says whose it is")
        if f["apply_to_crossings"]:
            _check_fusion_calibration(f)
    return mc


def _check_fusion_calibration(f: Dict[str, Any]) -> Dict[str, Any]:
    """Cue proposals may change crossing outcomes only with a pinned calibration record that
    was fitted and validated on human-labelled data (none exists)."""
    path_ = f.get("calibration_file")
    if not path_ or not f.get("calibration_sha256"):
        raise HybridConfigError("multi_cue.fusion.apply_to_crossings needs calibration_file and "
                                "calibration_sha256 (a calibration on human-labelled data)")
    path = path_ if os.path.isabs(path_) else os.path.join(ROOT, path_)
    if not os.path.exists(path):
        raise HybridConfigError(f"fusion calibration {path_} does not exist")
    with open(path, "rb") as fh:
        raw = fh.read()
    if hashlib.sha256(raw).hexdigest() != f["calibration_sha256"]:
        raise HybridConfigError(f"fusion calibration {path_} does not match calibration_sha256")
    meta = json.loads(raw.decode("utf-8")).get("meta") or {}
    if meta.get("labels") != "HUMAN" or meta.get("release_eligible") is not True:
        raise HybridConfigError("fusion calibration is not release-eligible on human labels")
    return meta


def multi_cue_config(override: Optional[Dict[str, Any]] = None, purpose: str = "benchmark"
                     ) -> Dict[str, Any]:
    """A multi-cue section for a SCRIPT run (the defaults merged with `override`), validated
    for `purpose`. Configuration files go through load()."""
    mc = _merge(DEFAULTS["multi_cue"], override or {}, "multi_cue.")
    return validate_multi_cue(mc, purpose)


def _check_crossing_model(cr: Dict[str, Any]) -> Dict[str, Any]:
    """A crossing model may decide identities only when it is the calibrated artifact the
    configuration pins: the file exists, its sha256 matches, it was fitted with production
    channels, and its calibration passed the pre-registered held-out conditions."""
    f = cr.get("model_file")
    if not f or not cr.get("model_sha256"):
        raise HybridConfigError("policy.crossing_resolution.enabled needs model_file and "
                                "model_sha256")
    path = f if os.path.isabs(f) else os.path.join(ROOT, f)
    if not os.path.exists(path):
        raise HybridConfigError(f"crossing model {f} does not exist")
    with open(path, "rb") as fh:
        raw = fh.read()
    if hashlib.sha256(raw).hexdigest() != cr["model_sha256"]:
        raise HybridConfigError(f"crossing model {f} does not match model_sha256")
    d = json.loads(raw.decode("utf-8"))
    meta = d.get("meta") or {}
    if meta.get("benchmark_only"):
        raise HybridConfigError("crossing model is benchmark-only (not-approved channels)")
    if meta.get("release_eligible") is not True:
        raise HybridConfigError("crossing model did not pass the pre-registered held-out "
                                "conditions (meta.release_eligible is not true)")
    return d


def crossing_model(cfg: Dict[str, Any]):
    """(CrossingModel or None, status) for the resolver; never raises at resolve time."""
    cr = cfg["policy"]["crossing_resolution"]
    if not cr["enabled"]:
        return None, {"status": "DISABLED",
                      "why": "no calibrated, release-eligible crossing model "
                             "(outputs/hybrid_identity/resolution/crossing_calibration.json)"}
    try:
        d = _check_crossing_model(cr)
    except HybridConfigError as e:
        return None, {"status": "INVALID", "why": str(e)}
    from src.identity.hybrid import crossing_evidence as CE
    return CE.CrossingModel.from_dict(d), {"status": "CALIBRATED", "file": cr["model_file"],
                                           "sha256": cr["model_sha256"]}


def config_path(path: Optional[str] = None) -> str:
    """The file this process loads: an explicit path, else HYBRID_IDENTITY_CONFIG (a trial
    instance), else the shipped production configuration."""
    p = path or os.environ.get("HYBRID_IDENTITY_CONFIG") or CONFIG_PATH
    return p if os.path.isabs(p) else os.path.join(ROOT, p)


def load(path: Optional[str] = None, override: Optional[Dict[str, Any]] = None
         ) -> Dict[str, Any]:
    """The validated configuration. A missing file means the defaults (OFF)."""
    raw: Dict[str, Any] = {}
    p = config_path(path)
    if os.path.exists(p):
        import yaml
        with io.open(p, encoding="utf-8") as fh:
            raw = (yaml.safe_load(fh) or {}).get("persistent_identity") or {}
    cfg = _merge(DEFAULTS, raw)
    if override:
        cfg = _merge(cfg, override)
    return validate(cfg)


def digest(cfg: Dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(cfg, sort_keys=True, default=str).encode()).hexdigest()


def readiness_status(path: Optional[str] = None) -> Optional[str]:
    p = path or READINESS_PATH
    if not os.path.exists(p):
        return None
    try:
        with io.open(p, encoding="utf-8") as fh:
            return json.load(fh).get("status")
    except (OSError, ValueError):
        return None


def effective_rollout(cfg: Dict[str, Any], readiness_path: Optional[str] = None
                      ) -> Tuple[str, Optional[str]]:
    """(the rollout that actually runs, why it differs from the configured one or None)."""
    if not cfg["enabled"]:
        return OFF, None if cfg["rollout"] == OFF else "enabled is false"
    r = cfg["rollout"]
    if r == PRODUCTION:
        st = readiness_status(readiness_path)
        if st != "READY_FOR_PRODUCTION":
            return SHADOW, (f"production refused: readiness is {st or 'missing'}, not "
                            f"READY_FOR_PRODUCTION; running as shadow")
    if r == HYBRID and cfg.get("instance", "production") == "production":
        st = readiness_status(readiness_path)
        if st != "READY_FOR_PRODUCTION":
            return SHADOW, ("asking people runs only on a trial instance "
                            "(HYBRID_IDENTITY_CONFIG=config/hybrid_identity.trial.yaml) until "
                            f"readiness is READY_FOR_PRODUCTION (now {st or 'missing'}); "
                            "running as shadow")
    return r, None


def code_fingerprint() -> str:
    """sha256 over the hybrid package's own source files (brief section 31)."""
    here = os.path.dirname(os.path.abspath(__file__))
    h = hashlib.sha256()
    for name in sorted(os.listdir(here)):
        if name.endswith(".py"):
            with open(os.path.join(here, name), "rb") as fh:
                h.update(name.encode() + b"\0" + fh.read())
    return h.hexdigest()


def store_root(cfg: Dict[str, Any]) -> str:
    env = os.environ.get("HYBRID_IDENTITY_ROOT")
    if env:
        root = os.path.abspath(env)
    else:
        d = cfg["store_dir"]
        root = d if os.path.isabs(d) else os.path.join(ROOT, d)
    # the HYBRID_IDENTITY_ROOT override is not seen by validate(): a trial instance must never
    # be pointed at the production store through it either
    if cfg.get("instance") == "trial" and os.path.normcase(os.path.abspath(root)) ==             os.path.normcase(os.path.abspath(os.path.join(ROOT, PRODUCTION_STORE_DIR))):
        raise HybridConfigError("a trial instance must never use the production store")
    return root
