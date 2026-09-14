"""
SHOT CLASSIFICATION - candidate inference over a validated feature contract.

WHAT THIS LAYER IS
    The mechanism that would classify a shot, wired to the evidence that would justify it,
    with the wire currently open. It reads `system.shot_features`, checks that evidence
    against a declared contract and a declared trust matrix, and emits a record saying what
    it could and could not conclude.

WHAT IT IS NOT
    A shot-type classifier. The active label set contains exactly one label,
    `SHOT_CANDIDATE`, whose truth condition is a statement about the RECORD ("the contract
    was satisfied") rather than about the world ("a smash happened"). Every badminton shot
    name lives in SHOT_LABEL_TAXONOMY.json with status INACTIVE, and this module refuses to
    emit one.

THE THREE THINGS THIS MODULE REFUSES TO CONFUSE

    1. A CONTACT CANDIDATE IS NOT A CONTACT.
       Contact detection and temporal segmentation are both DO_NOT_SHIP_ENABLED with
       accuracy NOT_MEASURED. The repository has a documented failure where the shuttle
       detector fires on a racket head and produces an association score of exactly 1.0,
       indistinguishable from a true strike.

    2. AN ATTRIBUTED PLAYER IS NOT THE HITTER.
       Player-racket attribution is DO_NOT_SHIP_ENABLED with accuracy NOT_MEASURED, and its
       ground-truth corpus was found contaminated through the racket-association geometry
       chain.

    3. MEASURED GEOMETRY IS NOT VALIDATED SHOT EVIDENCE.
       The feature layer measures distances. That a distance was measured correctly says
       nothing about whether the event it was measured around occurred.

    The trust matrix below encodes all three. Under the shipped configuration every one of
    them is unsatisfied, so the honest output is SHOT_CLASSIFICATION_UNAVAILABLE with a
    reason naming which link is missing - not a guess with a low score attached.

WHY `enabled: true` IS UNREACHABLE FROM THE PRODUCTION CONFIG
    `mode: production` is refused because the model state is READY_FOR_MEASUREMENT, and
    `enabled: true` under `mode: experimental` is refused unless `research_harness: true`
    is set. `research_harness` is not a bypass: it unlocks no production behaviour, refuses
    `action: emit` exactly as before, and stamps every record NOT_VALIDATED. It selects the
    measurement arm, which is the only arm that exists.
"""
from __future__ import annotations

import collections
import dataclasses
import hashlib
import json
import math
import os
from typing import Any, Dict, List, Optional, Sequence, Tuple

SCHEMA_VERSION = "shot_classification/1"
DECISION_POLICY_VERSION = "shot_decision_policy/1"
FEATURE_CONTRACT_VERSION = "shot_feature_contract/1"
MODEL_VERSION_RULE_BASED = "rule_based_experimental/1"
TAXONOMY_VERSION = "shot_taxonomy/1"
LABEL_SET_VERSION = "shot_active_labels/1"

# ============================================================== model / promotion states
READY_FOR_MEASUREMENT = "READY_FOR_MEASUREMENT"
NOT_PROMOTED = "NOT_PROMOTED"
PROMOTED = "PROMOTED"
MODEL_STATES = (READY_FOR_MEASUREMENT, NOT_PROMOTED, PROMOTED)

TRAINING_NOT_TRAINED = "NOT_TRAINED"
NOT_MEASURED = "NOT_MEASURED"

# ============================================================== record status vocabulary
# Six values, none of them null. `null` would collapse "we could not look",
# "we looked and the inputs were absent", and "we looked and could not settle".
S_UNAVAILABLE = "UNAVAILABLE"
S_MISSING_FEATURES = "MISSING_FEATURES"
S_AMBIGUOUS = "AMBIGUOUS"
S_REJECTED = "REJECTED"
S_CANDIDATE = "CANDIDATE"
S_NOT_VALIDATED = "NOT_VALIDATED"
STATUSES = (S_UNAVAILABLE, S_MISSING_FEATURES, S_AMBIGUOUS, S_REJECTED, S_CANDIDATE,
            S_NOT_VALIDATED)

# Decision vocabulary. Deliberately verbose: a consumer reading `decision` must not be able
# to mistake it for a shot name.
D_UNAVAILABLE = "SHOT_CLASSIFICATION_UNAVAILABLE"
D_AMBIGUOUS = "SHOT_CLASSIFICATION_AMBIGUOUS"
D_NO_DECISION = "NO_SHOT_DECISION"
D_CANDIDATE = "SHOT_CANDIDATE_NOT_VALIDATED"
DECISIONS = (D_UNAVAILABLE, D_AMBIGUOUS, D_NO_DECISION, D_CANDIDATE)

OBSERVE_ONLY = "OBSERVE_ONLY"
OBSERVATION_STATES = (OBSERVE_ONLY,)

# ============================================================== feature value states
MEASURED = "MEASURED"
MISSING = "MISSING"
UNAVAILABLE = "UNAVAILABLE"
AMBIGUOUS = "AMBIGUOUS"
NOT_VALIDATED = "NOT_VALIDATED"
VALUE_STATES = (MEASURED, MISSING, UNAVAILABLE, AMBIGUOUS, NOT_VALIDATED)

CONTRACT_SATISFIED = "SATISFIED"
CONTRACT_INCOMPLETE = "INCOMPLETE"
CONTRACT_VIOLATED = "VIOLATED"
CONTRACT_ABSENT = "ABSENT"
CONTRACT_STATES = (CONTRACT_SATISFIED, CONTRACT_INCOMPLETE, CONTRACT_VIOLATED,
                   CONTRACT_ABSENT)

# ============================================================== upstream trust matrix
# Ordered ladders. A layer may be trusted at its own rung and no higher.
CONTACT_NONE = "NO_CONTACT_EVIDENCE"
CONTACT_CANDIDATE = "CONTACT_CANDIDATE"
CONTACT_EVENT_CANDIDATE = "CONTACT_EVENT_CANDIDATE"
VALIDATED_CONTACT_EVENT = "VALIDATED_CONTACT_EVENT"
CONTACT_LADDER = (CONTACT_NONE, CONTACT_CANDIDATE, CONTACT_EVENT_CANDIDATE,
                  VALIDATED_CONTACT_EVENT)

ATTR_NONE = "NO_ATTRIBUTION_EVIDENCE"
ATTRIBUTION_NOT_VALIDATED = "ATTRIBUTION_NOT_VALIDATED"
ATTRIBUTED = "ATTRIBUTED"
VALIDATED_HITTER = "VALIDATED_HITTER"
ATTRIBUTION_LADDER = (ATTR_NONE, ATTRIBUTION_NOT_VALIDATED, ATTRIBUTED, VALIDATED_HITTER)

# Inference contracts. Each names the rung it requires; nothing else may lower it.
C_CONTACT_ANCHORED = "CONTACT_ANCHORED"
C_HITTER_ANCHORED = "HITTER_ANCHORED"
C_RESEARCH_EXPERIMENTAL = "RESEARCH_EXPERIMENTAL"
INFERENCE_CONTRACTS = (C_CONTACT_ANCHORED, C_HITTER_ANCHORED, C_RESEARCH_EXPERIMENTAL)

CONTRACT_REQUIREMENTS = {
    C_CONTACT_ANCHORED: {"contact": VALIDATED_CONTACT_EVENT, "attribution": ATTR_NONE},
    C_HITTER_ANCHORED: {"contact": VALIDATED_CONTACT_EVENT,
                        "attribution": VALIDATED_HITTER},
    # The research contract requires only that an event exists. It buys nothing: its output
    # is forced NOT_VALIDATED and may not enter a production field.
    C_RESEARCH_EXPERIMENTAL: {"contact": CONTACT_EVENT_CANDIDATE,
                              "attribution": ATTR_NONE},
}

# ============================================================== error taxonomy
E_CONTACT_UNCERTAIN = "CONTACT_UNCERTAIN"
E_ATTRIBUTION_UNCERTAIN = "ATTRIBUTION_UNCERTAIN"
E_SHUTTLE_TRACK_FRAGMENTATION = "SHUTTLE_TRACK_FRAGMENTATION"
E_RACKET_FALSE_POSITIVE = "RACKET_FALSE_POSITIVE"
E_PLAYER_OCCLUSION = "PLAYER_OCCLUSION"
E_POSE_LOW_QUALITY = "POSE_LOW_QUALITY"
E_COURT_INVALID = "COURT_INVALID"
E_MISSING_TRAJECTORY = "MISSING_TRAJECTORY"
E_AMBIGUOUS_VISUAL_EVIDENCE = "AMBIGUOUS_VISUAL_EVIDENCE"
E_MULTIPLE_PLAUSIBLE_SHOTS = "MULTIPLE_PLAUSIBLE_SHOTS"
E_LABEL_AMBIGUITY = "LABEL_AMBIGUITY"
E_OUT_OF_TAXONOMY = "OUT_OF_TAXONOMY"
ERROR_CODES = (E_CONTACT_UNCERTAIN, E_ATTRIBUTION_UNCERTAIN,
               E_SHUTTLE_TRACK_FRAGMENTATION, E_RACKET_FALSE_POSITIVE, E_PLAYER_OCCLUSION,
               E_POSE_LOW_QUALITY, E_COURT_INVALID, E_MISSING_TRAJECTORY,
               E_AMBIGUOUS_VISUAL_EVIDENCE, E_MULTIPLE_PLAUSIBLE_SHOTS, E_LABEL_AMBIGUITY,
               E_OUT_OF_TAXONOMY)

# ============================================================== reason codes
R_DISABLED = "SHOT_CLASSIFICATION_DISABLED"
R_NO_VALIDATED_CONTACT = "NO_VALIDATED_CONTACT_EVENT"
R_NO_VALIDATED_HITTER = "NO_VALIDATED_HITTER_EVIDENCE"
R_NO_EVENT = "NO_EVENT_RECORD_TO_CLASSIFY"
R_NO_FEATURE_RECORD = "NO_SHOT_FEATURE_RECORD_ATTACHED_TO_THIS_EVENT"
R_FEATURE_CONTRACT_VIOLATED = "FEATURE_CONTRACT_VIOLATED"
R_FEATURE_CONTRACT_INCOMPLETE = "REQUIRED_FEATURES_ARE_NOT_MEASURED"
R_EVENT_ID_MISMATCH = "FEATURE_RECORD_EVENT_ID_DOES_NOT_MATCH_THE_EVENT"
R_EVENT_ID_MISSING = "EVENT_RECORD_CARRIES_NO_EVENT_ID"
R_DUPLICATE_EVENT = "EVENT_ID_ALREADY_CLASSIFIED_IN_THIS_VIDEO"
R_STALE_EVENT = "EVENT_IS_OLDER_THAN_THE_RETENTION_WINDOW"
R_NON_FINITE_FEATURE = "A_FEATURE_VALUE_WAS_NOT_FINITE"
R_IMPUTATION_REFUSED = "A_NON_MEASURED_FEATURE_CARRIED_A_VALUE_AND_WAS_REFUSED"
R_COURT_INVALID = "COURT_IS_NOT_VALID_SO_COURT_DEPENDENT_FEATURES_ARE_UNAVAILABLE"
R_SCORE_TIE = "SCORES_TIED_WITHIN_EPSILON_SO_NO_TOP_CANDIDATE_WAS_CHOSEN"
R_TAXONOMY_UNSUPPORTED = "TAXONOMY_VERSION_IS_NOT_SUPPORTED_BY_THIS_BUILD"
R_LABEL_SET_UNSUPPORTED = "LABEL_SET_VERSION_IS_NOT_SUPPORTED_BY_THIS_BUILD"
R_DIGEST_MISMATCH = "MODEL_CONFIG_DIGEST_MISMATCH"
R_PROVENANCE_MISSING = "MODEL_PROVENANCE_DIGEST_IS_MISSING"
R_COMPONENT_FAILED = "SHOT_CLASSIFICATION_COMPONENT_FAILED"
R_NOT_VALIDATED = ("EVERY_VALUE_IN_THIS_RECORD_IS_EXPERIMENTAL_NO_SHOT_TYPE_IS_CLAIMED_"
                   "AND_NO_CONTACT_OR_HITTER_IS_CONFIRMED")
R_ACCURACY_NOT_MEASURED = "MODEL_ACCURACY_IS_NOT_MEASURED_AGAINST_ANY_GROUND_TRUTH"
R_SIDE_BLOCKED = "SIDE_DEPENDENT_CLASSES_ARE_STRUCTURALLY_BLOCKED"

REASON_CODES = (
    R_DISABLED, R_NO_VALIDATED_CONTACT, R_NO_VALIDATED_HITTER, R_NO_EVENT,
    R_NO_FEATURE_RECORD, R_FEATURE_CONTRACT_VIOLATED, R_FEATURE_CONTRACT_INCOMPLETE,
    R_EVENT_ID_MISMATCH, R_EVENT_ID_MISSING, R_DUPLICATE_EVENT, R_STALE_EVENT,
    R_NON_FINITE_FEATURE, R_IMPUTATION_REFUSED, R_COURT_INVALID, R_SCORE_TIE,
    R_TAXONOMY_UNSUPPORTED, R_LABEL_SET_UNSUPPORTED, R_DIGEST_MISMATCH,
    R_PROVENANCE_MISSING, R_COMPONENT_FAILED, R_NOT_VALIDATED, R_ACCURACY_NOT_MEASURED,
    R_SIDE_BLOCKED)

# ============================================================== forbidden output
# THE SELF-REFERENCE TRAP, eighth occurrence in this project. This module must NAME the
# labels it refuses to emit in order to refuse them. A test scans this source with the
# tuple below EXCISED first, and the schema scans emitted records with the refusal
# structure excised first. Without both excisions the guard rejects its own declaration.
FORBIDDEN_SHOT_LABELS = ("CLEAR", "DROP", "SMASH", "DRIVE", "LIFT", "NET_SHOT",
                         "FOREHAND", "BACKHAND", "SERVE")
# Keys that would assert something no layer in this repository has established.
FORBIDDEN_RECORD_KEYS = ("confirmed_shot_type", "confirmed_contact", "confirmed_hitter",
                         "shot_type", "stroke_type", "racket_hand", "handedness",
                         "is_forehand", "is_backhand", "hitter", "probability",
                         "shot_probability")
BLOCKED_AXES = ("FOREHAND", "BACKHAND")

# The single active label. Its truth condition is about the record, not the world.
LABEL_SHOT_CANDIDATE = "SHOT_CANDIDATE"
ACTIVE_LABELS = (LABEL_SHOT_CANDIDATE,)

SCORE_KIND = "MODEL_SCORE_UNCALIBRATED"
SCORE_DECIMALS = 6


class ShotClassificationError(ValueError):
    """A violation of the classification contract. Never caught to continue."""


class TaxonomyError(ShotClassificationError):
    """The taxonomy or the active label set is not one this build implements."""


def _finite(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def canonical_digest(obj) -> str:
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)
        .encode("utf-8")).hexdigest()


# ==================================================================== taxonomy
@dataclasses.dataclass(frozen=True)
class Taxonomy:
    """
    The loaded label vocabulary, and the separately versioned permission to emit from it.

    Two versions rather than one, because a vocabulary entry must never become an emitted
    label by being added to a file. Adding SMASH to the taxonomy changes
    `taxonomy_version`; permitting its emission changes `label_set_version`, and only the
    second one changes behaviour.
    """
    taxonomy_version: str
    label_set_version: str
    active_labels: Tuple[str, ...]
    blocked_labels: Tuple[str, ...]
    known_labels: Tuple[str, ...]
    digest: str

    @staticmethod
    def load(path: Optional[str] = None) -> "Taxonomy":
        path = path or os.path.join(
            os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
            "SHOT_LABEL_TAXONOMY.json")
        if not os.path.exists(path):
            raise TaxonomyError(f"taxonomy file not found at {path}")
        with open(path, "r", encoding="utf-8") as f:
            doc = json.load(f)
        return Taxonomy.from_dict(doc)

    @staticmethod
    def from_dict(doc: dict) -> "Taxonomy":
        tv = doc.get("taxonomy_version")
        als = doc.get("active_label_set") or {}
        lsv = als.get("label_set_version")
        if tv != TAXONOMY_VERSION:
            raise TaxonomyError(
                f"taxonomy_version {tv!r} is not supported by this build (expects "
                f"{TAXONOMY_VERSION!r}). Running under a version name this code does not "
                f"implement would apply a different label space than the one recorded.")
        if lsv != LABEL_SET_VERSION:
            raise TaxonomyError(
                f"label_set_version {lsv!r} is not supported by this build (expects "
                f"{LABEL_SET_VERSION!r}).")
        if not als.get("locked"):
            raise TaxonomyError("the active label set is not locked; an unlocked label set "
                                "could change what is emitted without a version change")
        active = tuple(als.get("labels") or ())
        labels = doc.get("labels") or {}
        blocked = tuple(sorted(k for k, v in labels.items()
                               if (v or {}).get("status") == "BLOCKED"))
        for lab in active:
            meta = labels.get(lab)
            if not isinstance(meta, dict):
                raise TaxonomyError(f"active label {lab!r} is not defined in the taxonomy")
            if meta.get("status") != "ACTIVE":
                raise TaxonomyError(
                    f"active label {lab!r} has taxonomy status {meta.get('status')!r}. The "
                    f"active set and the taxonomy disagree about what may be emitted.")
        for lab in active:
            if lab in blocked:
                raise TaxonomyError(f"label {lab!r} is both active and BLOCKED")
        if set(active) - set(ACTIVE_LABELS):
            raise TaxonomyError(
                f"the label set activates {sorted(set(active) - set(ACTIVE_LABELS))}, which "
                f"this build does not implement. A label set may not activate a label the "
                f"code has no decision rule for.")
        return Taxonomy(tv, lsv, active, blocked, tuple(sorted(labels)),
                        canonical_digest(doc))


# ==================================================================== feature contract
@dataclasses.dataclass(frozen=True)
class ContractedFeature:
    """One feature as the classifier sees it: never a bare number."""
    feature_name: str
    value: Optional[float]
    state: str
    unit: Optional[str]
    source_layer: str
    source_status: str
    event_id: Optional[str]
    provenance: str

    def usable(self) -> bool:
        return self.state == MEASURED and self.value is not None


# The mandatory set. Deliberately small and deliberately side-free: every one of these is
# measurable without knowing which hand holds the racket or which end of the court the
# player stands at.
REQUIRED_FEATURES = (
    "temporal.event_frame",
    "temporal.frame_rate",
    "motion.measurement_support",
)
# Features a real classifier would want. Their absence degrades the record; it does not
# reject it, because the layer degrades feature-by-feature.
OPTIONAL_FEATURES = (
    "motion.pre_contact_speed", "motion.post_contact_speed", "motion.speed_ratio",
    "motion.direction_change", "motion.curvature_pre", "motion.curvature_post",
    "motion.trajectory_length_pre", "motion.trajectory_length_post",
    "shuttle_geometry.shuttle_to_racket_box_gap",
    "shuttle_geometry.approach_direction", "shuttle_geometry.departure_direction",
    "court_geometry.distance_to_net",
)
COURT_DEPENDENT_PREFIX = "court_geometry."


class ShotFeatureContract:
    """
    Validates a `shot_features` record before any inference touches it.

    NO SILENT IMPUTATION. A MISSING feature stays missing, an UNAVAILABLE feature stays
    unavailable, and neither becomes zero. An AMBIGUOUS feature does not become a median. A
    NOT_VALIDATED feature does not become evidence. The only way any of those could change
    is a future model contract that declares the conversion explicitly; this build declares
    none, so the contract refuses all four.
    """

    def __init__(self, required: Sequence[str] = REQUIRED_FEATURES,
                 optional: Sequence[str] = OPTIONAL_FEATURES,
                 version: str = FEATURE_CONTRACT_VERSION):
        self.version = version
        self.required = tuple(required)
        self.optional = tuple(optional)

    # ------------------------------------------------------------------ validate
    def validate(self, feature_record: Optional[dict], event_id: Optional[str],
                 court_valid: bool) -> dict:
        """
        Returns a verdict: state, the per-feature availability map, and every violation.

        `feature_availability` carries STATES ONLY - never values. That is the mechanical
        guarantee behind schema invariant 2: a MISSING_FEATURES record cannot contain an
        imputed numeric feature value because it cannot contain a numeric feature value
        at all.
        """
        violations: List[str] = []
        errors: List[str] = []
        if feature_record is None:
            return {"state": CONTRACT_ABSENT, "features": {}, "violations": [],
                    "errors": [], "reasons": [R_NO_FEATURE_RECORD],
                    "measured": 0, "required_measured": 0,
                    "required_total": len(self.required),
                    "contract_version": self.version}
        if not isinstance(feature_record, dict):
            return {"state": CONTRACT_VIOLATED, "features": {}, "violations":
                    ["the feature record is not a mapping"], "errors": [],
                    "reasons": [R_FEATURE_CONTRACT_VIOLATED], "measured": 0,
                    "required_measured": 0, "required_total": len(self.required),
                    "contract_version": self.version}

        # ---- event identity consistency
        f_eid = feature_record.get("event_id")
        reasons: List[str] = []
        if event_id is not None and f_eid is not None and f_eid != event_id:
            violations.append(
                f"the feature record is for event {f_eid!r} but the event under "
                f"classification is {event_id!r}")
            reasons.append(R_EVENT_ID_MISMATCH)

        feats = self._collect(feature_record, f_eid, violations, errors, reasons,
                              court_valid)

        required_measured = sum(1 for k in self.required
                                if k in feats and feats[k].usable())
        measured = sum(1 for f in feats.values() if f.usable())

        if violations:
            state = CONTRACT_VIOLATED
            reasons.append(R_FEATURE_CONTRACT_VIOLATED)
        elif required_measured < len(self.required):
            state = CONTRACT_INCOMPLETE
            reasons.append(R_FEATURE_CONTRACT_INCOMPLETE)
        else:
            state = CONTRACT_SATISFIED
        return {"state": state, "features": feats,
                "violations": sorted(set(violations)), "errors": sorted(set(errors)),
                "reasons": sorted(set(reasons)), "measured": measured,
                "required_measured": required_measured,
                "required_total": len(self.required),
                "contract_version": self.version}

    # ------------------------------------------------------------------ collect
    def _collect(self, rec: dict, f_eid, violations, errors, reasons,
                 court_valid: bool) -> Dict[str, ContractedFeature]:
        """
        Walk the feature families in a DECLARED order and build the contracted view.

        Ordering is over a sorted family list and sorted names inside each family, so the
        map does not depend on dictionary insertion order anywhere upstream.
        """
        from src.components import shot_features as SF
        out: Dict[str, ContractedFeature] = {}
        families = sorted(("temporal", "spatial", "motion", "racket_geometry",
                           "shuttle_geometry", "player_geometry", "court_geometry"))
        prov = rec.get("feature_provenance") or {}
        quality = rec.get("quality") or {}
        for fam in families:
            block = rec.get(fam)
            if not isinstance(block, dict):
                continue
            for name in sorted(block):
                cell = block[name]
                key = f"{fam}.{name}"
                if not isinstance(cell, dict):
                    violations.append(f"{key} is not a feature cell")
                    continue
                state = cell.get("state")
                value = cell.get("value")
                if state not in VALUE_STATES:
                    violations.append(f"{key} carries unknown state {state!r}")
                    continue
                # THE IMPUTATION GUARD. A non-measured cell holding a number is exactly how
                # an imputed value gets consumed as an observation, so it is refused here
                # rather than read.
                if state != MEASURED and value is not None:
                    violations.append(
                        f"{key} is {state} but carries the value {value!r}")
                    reasons.append(R_IMPUTATION_REFUSED)
                    continue
                if value is not None and not _finite(value):
                    violations.append(f"{key} value is not finite")
                    reasons.append(R_NON_FINITE_FEATURE)
                    continue
                if cell.get("metric_value") is not None and not _finite(cell["metric_value"]):
                    violations.append(f"{key} metric_value is not finite")
                    reasons.append(R_NON_FINITE_FEATURE)
                    continue
                # COURT VALIDITY. A court-space feature without a validated homography is
                # not a low-confidence measurement, it is not a measurement.
                if key.startswith(COURT_DEPENDENT_PREFIX) and not court_valid:
                    if value is not None:
                        violations.append(
                            f"{key} carries a value while the court is not valid")
                        continue
                    state = UNAVAILABLE
                    if R_COURT_INVALID not in reasons:
                        reasons.append(R_COURT_INVALID)
                    if E_COURT_INVALID not in errors:
                        errors.append(E_COURT_INVALID)
                out[key] = ContractedFeature(
                    feature_name=key, value=(float(value) if value is not None else None),
                    state=state, unit=cell.get("unit"), source_layer=SF.SCHEMA_VERSION,
                    source_status=str(rec.get("feature_status")), event_id=f_eid,
                    provenance=str(prov.get(_provenance_key(fam), fam)))
        # errors that describe WHY features are absent, drawn from the feature layer's own
        # quality block rather than guessed
        if quality.get("pose_status") in ("LOW", "FAILED", "UNAVAILABLE", None):
            if E_POSE_LOW_QUALITY not in errors:
                errors.append(E_POSE_LOW_QUALITY)
        if quality.get("contact_event_status") == CONTACT_EVENT_CANDIDATE:
            if E_CONTACT_UNCERTAIN not in errors:
                errors.append(E_CONTACT_UNCERTAIN)
        if str(quality.get("attribution_status", "")).startswith("ATTRIBUTION"):
            if E_ATTRIBUTION_UNCERTAIN not in errors:
                errors.append(E_ATTRIBUTION_UNCERTAIN)
        return out


def _provenance_key(family: str) -> str:
    return {"court_geometry": "court", "shuttle_geometry": "shuttle",
            "racket_geometry": "racket", "player_geometry": "attribution",
            "motion": "shuttle", "spatial": "contact_event",
            "temporal": "contact_event"}.get(family, family)


# ==================================================================== trust matrix
class UpstreamTrust:
    """
    What each upstream layer is currently entitled to assert.

    The rungs come from the repository's own promotion artefacts, not from confidence
    scores. A layer with a high score and no validation sits on the same rung as a layer
    with a low score and no validation, because the rung measures evidence about the layer,
    not evidence from it.
    """

    @staticmethod
    def contact_rung(event: Optional[dict]) -> str:
        if not isinstance(event, dict):
            return CONTACT_NONE
        st = event.get("status")
        if st == VALIDATED_CONTACT_EVENT:
            # Reachable only if a future promotion writes this status. No layer in this
            # build produces it.
            return VALIDATED_CONTACT_EVENT
        if st == CONTACT_EVENT_CANDIDATE:
            return CONTACT_EVENT_CANDIDATE
        if st in (CONTACT_CANDIDATE, "CANDIDATE"):
            return CONTACT_CANDIDATE
        return CONTACT_NONE

    @staticmethod
    def attribution_rung(event: Optional[dict]) -> str:
        node = (event or {}).get("attribution")
        if not isinstance(node, dict):
            return ATTR_NONE
        st = node.get("status")
        if st == VALIDATED_HITTER:
            return VALIDATED_HITTER
        if st == "ATTRIBUTED":
            # NOT promoted to VALIDATED_HITTER. The attribution layer's own model artefact
            # records accuracy NOT_MEASURED, so ATTRIBUTED is a claim about the layer's
            # output, not about the player.
            return ATTRIBUTED
        return ATTR_NONE

    @staticmethod
    def satisfies(rung: str, required: str, ladder: Sequence[str]) -> bool:
        return ladder.index(rung) >= ladder.index(required)

    @classmethod
    def evaluate(cls, event: Optional[dict], contract: str) -> dict:
        req = CONTRACT_REQUIREMENTS[contract]
        c_rung = cls.contact_rung(event)
        a_rung = cls.attribution_rung(event)
        c_ok = cls.satisfies(c_rung, req["contact"], CONTACT_LADDER)
        a_ok = cls.satisfies(a_rung, req["attribution"], ATTRIBUTION_LADDER)
        reasons: List[str] = []
        if not c_ok:
            reasons.append(R_NO_VALIDATED_CONTACT)
        if not a_ok:
            reasons.append(R_NO_VALIDATED_HITTER)
        return {"inference_contract": contract,
                "contact_rung": c_rung, "contact_required": req["contact"],
                "contact_satisfied": c_ok,
                "attribution_rung": a_rung, "attribution_required": req["attribution"],
                "attribution_satisfied": a_ok,
                "satisfied": c_ok and a_ok, "reasons": reasons}


# ==================================================================== policy
@dataclasses.dataclass
class ShotClassificationPolicy:
    enabled: bool = False
    mode: str = "experimental"
    action: str = "observe"
    research_harness: bool = False
    model_version: Optional[str] = None
    label_set_version: Optional[str] = None
    decision_policy_version: Optional[str] = None
    confidence_thresholds: Optional[dict] = None
    required_feature_policy: Optional[str] = None
    inference_contract: str = C_CONTACT_ANCHORED
    provenance_digest: Optional[str] = None
    tie_epsilon: float = 1e-6
    max_tracked_events: int = 256
    taxonomy_path: Optional[str] = None
    # Recorded for provenance only; the overlap-with-frozen check lives in config
    # resolution. The field exists here so that a RESOLVED config - which always carries
    # every declared key - can be handed to this layer without being filtered first.
    selection_clip_ids: Optional[List[str]] = None

    @classmethod
    def from_dict(cls, cfg: Optional[dict]) -> "ShotClassificationPolicy":
        p = cls()
        for k, v in (cfg or {}).items():
            if not hasattr(p, k):
                raise ShotClassificationError(f"unknown shot_classification key {k!r}")
            setattr(p, k, v)
        return p

    def to_dict(self) -> dict:
        return {f.name: getattr(self, f.name) for f in dataclasses.fields(self)}


# ==================================================================== model interface
class ShotClassifier:
    """
    The model interface. Six stages, each individually testable and individually refusable.

    A model implementation supplies `predict_candidates`. Everything else - input
    validation, provenance validation, the decision policy and the record shape - belongs
    to the layer, so a future model cannot quietly change what a record means.
    """

    model_version = "abstract/0"
    model_state = READY_FOR_MEASUREMENT
    training_status = TRAINING_NOT_TRAINED

    def __init__(self, taxonomy: Taxonomy, policy: ShotClassificationPolicy,
                 contract: Optional[ShotFeatureContract] = None):
        self.taxonomy = taxonomy
        self.policy = policy
        self.contract = contract or ShotFeatureContract()

    # ---------------------------------------------------------------- 1
    def validate_input(self, event: Optional[dict]) -> dict:
        """Structural checks on the event record, before any feature is read."""
        reasons: List[str] = []
        if not isinstance(event, dict):
            return {"ok": False, "event_id": None, "reasons": [R_NO_EVENT]}
        eid = event.get("event_id")
        if not isinstance(eid, str) or not eid:
            return {"ok": False, "event_id": None, "reasons": [R_EVENT_ID_MISSING]}
        return {"ok": not reasons, "event_id": eid, "reasons": reasons}

    # ---------------------------------------------------------------- 2
    def validate_provenance(self) -> dict:
        """
        The model must be able to say what it is and prove the config describes it.

        A missing provenance digest and a mismatched one are different failures and are
        reported differently: the first means nobody recorded what ran, the second means
        what ran is not what was approved.
        """
        reasons: List[str] = []
        declared = self.policy.provenance_digest
        actual = self.provenance_digest()
        if declared is None:
            reasons.append(R_PROVENANCE_MISSING)
        elif declared != actual:
            reasons.append(R_DIGEST_MISMATCH)
        if self.policy.label_set_version not in (None, self.taxonomy.label_set_version):
            reasons.append(R_LABEL_SET_UNSUPPORTED)
        return {"ok": not reasons, "reasons": reasons,
                "declared_digest": declared, "actual_digest": actual}

    def model_contract(self) -> dict:
        """The canonical description of this model. Its digest is the provenance digest."""
        return {
            "model_version": self.model_version,
            "model_state": self.model_state,
            "training_status": self.training_status,
            "taxonomy_version": self.taxonomy.taxonomy_version,
            "label_set_version": self.taxonomy.label_set_version,
            "active_labels": list(self.taxonomy.active_labels),
            "decision_policy_version": DECISION_POLICY_VERSION,
            "feature_contract_version": self.contract.version,
            "required_features": list(self.contract.required),
            "declared_imputations": [],
            "accuracy": NOT_MEASURED,
        }

    def provenance_digest(self) -> str:
        return canonical_digest(self.model_contract())

    # ---------------------------------------------------------------- 3
    def extract_model_features(self, verdict: dict) -> dict:
        """Select the features this model reads. Never invents one that is not present."""
        feats = verdict.get("features") or {}
        return {k: feats[k] for k in sorted(feats) if feats[k].usable()}

    # ---------------------------------------------------------------- 4
    def predict_candidates(self, model_features: Dict[str, ContractedFeature],
                           verdict: dict) -> List[dict]:
        raise NotImplementedError

    # ---------------------------------------------------------------- 5
    def apply_decision_policy(self, candidates: List[dict]) -> dict:
        """
        Order candidates deterministically and refuse to break a tie.

        THE TIE POLICY, documented because it is a decision and not an accident: scores are
        rounded to SCORE_DECIMALS, then sorted by descending score and ascending label. If
        the top two scores differ by less than `tie_epsilon`, no top candidate is chosen
        and the record becomes AMBIGUOUS. Breaking a tie by label order would make an
        alphabetical accident look like evidence.
        """
        ranked = sorted(candidates, key=lambda c: (-c["score"], c["label"]))
        if not ranked:
            return {"top": None, "ranked": [], "ambiguous": False, "reasons": [],
                    "errors": []}
        if len(ranked) >= 2 and abs(ranked[0]["score"] - ranked[1]["score"]) < \
                float(self.policy.tie_epsilon):
            return {"top": None, "ranked": ranked, "ambiguous": True,
                    "reasons": [R_SCORE_TIE],
                    "ambiguity_reason":
                        f"the top two scores differ by less than {self.policy.tie_epsilon}; "
                        f"choosing between them would report an ordering accident as a "
                        f"decision",
                    "errors": [E_MULTIPLE_PLAUSIBLE_SHOTS]}
        return {"top": ranked[0], "ranked": ranked, "ambiguous": False, "reasons": [],
                "errors": []}

    # ---------------------------------------------------------------- 6
    def build_record(self, status: str, decision: str, reasons: Sequence[str],
                     **kw) -> dict:
        """
        Assemble the output record.

        The default implementation is the shared builder, which holds every schema
        invariant at the point of writing. A subclass may override this to ADD fields, but
        it cannot weaken the result: `ShotClassificationLayer` asserts the invariants over
        whatever comes back, so a record that violates one is never published no matter
        which model produced it.
        """
        return _build_record(self, status, decision, reasons, **kw)


class RuleBasedExperimentalClassifier(ShotClassifier):
    """
    The only model this build ships. It emits SHOT_CANDIDATE and nothing else.

    WHY THIS IS NOT A DISGUISED HEURISTIC CLASSIFIER
        Its score is the fraction of the DECLARED optional feature set that was actually
        measured. That is a statement about coverage of the record, and it is used for
        exactly one thing: ordering a list of length one. It is never compared to a
        threshold to decide a class, never calibrated, and never called a probability.

        A rule that mapped, say, a downward departure bearing onto a shot name would be a
        heuristic labeller. Evaluating a classifier against labels produced by that same
        rule measures nothing but the rule's self-consistency, which is why this build
        contains no such rule.
    """

    model_version = MODEL_VERSION_RULE_BASED
    model_state = READY_FOR_MEASUREMENT
    training_status = TRAINING_NOT_TRAINED

    def predict_candidates(self, model_features, verdict) -> List[dict]:
        optional = self.contract.optional
        have = sum(1 for k in optional if k in model_features)
        score = round(have / float(len(optional)), SCORE_DECIMALS) if optional else 0.0
        return [{
            "label": LABEL_SHOT_CANDIDATE,
            "score": score,
            "score_kind": SCORE_KIND,
            "basis": (f"{have} of {len(optional)} declared optional features were MEASURED. "
                      f"This is feature coverage, not a likelihood that any shot type "
                      f"occurred."),
            "validated": False,
        }]


# ==================================================================== the layer
class ShotClassificationLayer:
    """
    One instance per video. Streaming, CPU-only, deterministic, fail-closed.

    Bounded by construction: the set of already-classified event ids is a capped
    OrderedDict, so a long match cannot grow it. Nothing here reads or writes global state.
    """

    def __init__(self, cfg: Optional[dict] = None,
                 taxonomy: Optional[Taxonomy] = None,
                 classifier: Optional[ShotClassifier] = None):
        self.policy = ShotClassificationPolicy.from_dict(cfg)
        self.taxonomy = taxonomy or Taxonomy.load(self.policy.taxonomy_path)
        self.contract = ShotFeatureContract()
        self.model = classifier or RuleBasedExperimentalClassifier(
            self.taxonomy, self.policy, self.contract)
        self._seen: "collections.OrderedDict[str, int]" = collections.OrderedDict()
        self.events_seen = 0
        self.records_emitted = 0
        self.status_counts = collections.Counter({k: 0 for k in STATUSES})
        self.reason_counts: collections.Counter = collections.Counter()
        self.error_counts: collections.Counter = collections.Counter()
        self.label_counts: collections.Counter = collections.Counter()
        self.failures = 0
        self.max_tracked = 0

    # ---------------------------------------------------------------- entry point
    def classify(self, event: Optional[dict], feature_record: Optional[dict] = None,
                 court_valid: bool = False) -> dict:
        """
        Classify one event. NEVER raises and NEVER modifies its inputs.

        FAIL-CLOSED: any exception becomes a structured UNAVAILABLE record carrying
        SHOT_CLASSIFICATION_COMPONENT_FAILED. The caller's record is untouched either way -
        this function returns a new dict and mutates nothing it was given.

        THE FALLBACK BYPASSES THE MODEL. It calls the shared builder directly rather than
        `model.build_record`, because the thing that just failed may BE the model's record
        builder - and a recovery path that re-enters the failing component is not a
        recovery path. Only plain attribute reads on the model survive into the fallback
        record.
        """
        try:
            rec = self._classify(event, feature_record, court_valid)
        except Exception as exc:                                      # noqa: BLE001
            self.failures += 1
            rec = _build_record(
                self.model, S_UNAVAILABLE, D_UNAVAILABLE, [R_COMPONENT_FAILED],
                event_id=(event or {}).get("event_id")
                if isinstance(event, dict) else None)
            self._assert_invariants(rec)
            rec["diagnostics"]["classification_error"] = type(exc).__name__
        self.records_emitted += 1
        self.status_counts[rec["status"]] += 1
        for r in rec["reasons"]:
            self.reason_counts[r] += 1
        for e in rec["error_codes"]:
            self.error_counts[e] += 1
        for c in rec["candidate_labels"]:
            self.label_counts[c["label"]] += 1
        return rec

    # ---------------------------------------------------------------- the real work
    def _classify(self, event, feature_record, court_valid: bool) -> dict:
        if not self.policy.enabled:
            return self._record(S_UNAVAILABLE, D_UNAVAILABLE, [R_DISABLED])

        # ---- 1. input
        vin = self.model.validate_input(event)
        eid = vin["event_id"]
        if not vin["ok"]:
            return self._record(S_UNAVAILABLE, D_UNAVAILABLE, vin["reasons"],
                                event_id=eid)

        # ---- duplicate / stale bookkeeping, bounded
        if eid in self._seen:
            self._seen[eid] += 1
            return self._record(S_REJECTED, D_NO_DECISION, [R_DUPLICATE_EVENT],
                                event_id=eid)
        self._seen[eid] = 1
        while len(self._seen) > max(1, int(self.policy.max_tracked_events)):
            self._seen.popitem(last=False)
        self.max_tracked = max(self.max_tracked, len(self._seen))
        self.events_seen += 1

        # ---- 2. provenance
        vprov = self.model.validate_provenance()
        if not vprov["ok"]:
            return self._record(S_REJECTED, D_NO_DECISION, vprov["reasons"], event_id=eid,
                                provenance_extra=vprov)

        # ---- 3. upstream trust. Checked BEFORE features, because a perfectly measured
        # feature set attached to an unvalidated event is still an unvalidated event.
        trust = UpstreamTrust.evaluate(event, self.policy.inference_contract)
        if not trust["satisfied"]:
            errs = []
            if not trust["contact_satisfied"]:
                errs.append(E_CONTACT_UNCERTAIN)
            if not trust["attribution_satisfied"]:
                errs.append(E_ATTRIBUTION_UNCERTAIN)
            return self._record(S_UNAVAILABLE, D_UNAVAILABLE, trust["reasons"],
                                event_id=eid, trust=trust, errors=errs)

        # ---- 4. feature contract
        verdict = self.contract.validate(feature_record, eid, court_valid)
        if verdict["state"] in (CONTRACT_ABSENT, CONTRACT_VIOLATED):
            return self._record(S_UNAVAILABLE, D_UNAVAILABLE, verdict["reasons"],
                                event_id=eid, trust=trust, verdict=verdict,
                                errors=verdict["errors"])
        if verdict["state"] == CONTRACT_INCOMPLETE:
            return self._record(S_MISSING_FEATURES, D_NO_DECISION, verdict["reasons"],
                                event_id=eid, trust=trust, verdict=verdict,
                                errors=verdict["errors"])

        # ---- 5. model
        model_features = self.model.extract_model_features(verdict)
        candidates = self.model.predict_candidates(model_features, verdict)
        self._check_labels(candidates)
        decision = self.model.apply_decision_policy(candidates)

        if decision["ambiguous"]:
            return self._record(
                S_AMBIGUOUS, D_AMBIGUOUS, decision["reasons"], event_id=eid, trust=trust,
                verdict=verdict, candidates=decision["ranked"],
                errors=list(verdict["errors"]) + decision["errors"],
                ambiguity_reason=decision["ambiguity_reason"])
        if decision["top"] is None:
            return self._record(S_UNAVAILABLE, D_UNAVAILABLE, [R_NO_FEATURE_RECORD],
                                event_id=eid, trust=trust, verdict=verdict,
                                errors=verdict["errors"])

        return self._record(S_CANDIDATE, D_CANDIDATE, [], event_id=eid, trust=trust,
                            verdict=verdict, candidates=decision["ranked"],
                            top=decision["top"], errors=verdict["errors"])

    # ---------------------------------------------------------------- label guard
    def _check_labels(self, candidates: Sequence[dict]) -> None:
        for c in candidates:
            lab = c.get("label")
            if lab in BLOCKED_AXES:
                raise ShotClassificationError(
                    f"model produced the blocked label {lab!r}; the side axis is blocked, "
                    f"not merely inactive")
            if lab not in self.taxonomy.active_labels:
                raise ShotClassificationError(
                    f"model produced {lab!r}, which is not in the active label set "
                    f"{self.taxonomy.active_labels}")
            if not _finite(c.get("score")):
                raise ShotClassificationError(f"candidate {lab!r} carries a non-finite score")

    # ---------------------------------------------------------------- record builder
    def _record(self, status: str, decision: str, reasons: Sequence[str],
                event_id=None, trust: Optional[dict] = None,
                verdict: Optional[dict] = None, candidates: Sequence[dict] = (),
                top: Optional[dict] = None, errors: Sequence[str] = (),
                ambiguity_reason: str = "",
                provenance_extra: Optional[dict] = None) -> dict:
        """
        Delegate record construction to the model, then CHECK WHAT CAME BACK.

        `build_record` is part of the model interface, so an implementation may shape its
        own record - but the invariants are asserted here, on the layer, over whatever it
        returns. A model can therefore add to a record and can never weaken one.
        """
        rec = self.model.build_record(
            status, decision, reasons, event_id=event_id, trust=trust, verdict=verdict,
            candidates=candidates, top=top, errors=errors,
            ambiguity_reason=ambiguity_reason, provenance_extra=provenance_extra)
        self._assert_invariants(rec)
        return rec

    # ---------------------------------------------------------------- invariants
    @staticmethod
    def _assert_invariants(rec: dict) -> None:
        """
        The ten schema invariants, checked at construction. A record that would violate one
        is never returned - it raises, and `classify` converts that into a fail-closed
        UNAVAILABLE record rather than publishing something inconsistent.
        """
        st = rec["status"]
        if st == S_UNAVAILABLE and rec["candidate_labels"]:
            raise ShotClassificationError("UNAVAILABLE record carries a candidate label")
        if st == S_MISSING_FEATURES:
            for v in rec["feature_availability"].values():
                if not isinstance(v, str):
                    raise ShotClassificationError(
                        "MISSING_FEATURES record carries a non-state feature entry")
        if st == S_AMBIGUOUS and not rec["ambiguity_reason"]:
            raise ShotClassificationError("AMBIGUOUS record lost its reason")
        if st == S_CANDIDATE and rec["top_candidate"] is None:
            raise ShotClassificationError("CANDIDATE record has no top candidate")
        for c in rec["candidate_labels"]:
            if c.get("validated") is not False:
                raise ShotClassificationError("a candidate claimed validation")
            if not _finite(c.get("score")):
                raise ShotClassificationError("non-finite candidate score")
        if rec["confidence"]["is_probability"] or rec["confidence"]["calibrated"]:
            raise ShotClassificationError("confidence claimed to be a calibrated probability")
        if rec["validation_state"] != NOT_VALIDATED:
            raise ShotClassificationError(
                "validation_state must remain NOT_VALIDATED in this build")
        # ordering is deterministic and asserted, not assumed
        order = [(-c["score"], c["label"]) for c in rec["candidate_labels"]]
        if order != sorted(order):
            raise ShotClassificationError("candidate ordering is not deterministic")
        # no forbidden key anywhere, with the refusal structure excised first
        scanned = {k: v for k, v in rec.items() if k != "refused_outputs"}
        blob = json.dumps(scanned, sort_keys=True, default=str)
        for k in FORBIDDEN_RECORD_KEYS:
            if f'"{k}"' in blob:
                raise ShotClassificationError(f"record carries the forbidden key {k!r}")
        for lab in FORBIDDEN_SHOT_LABELS:
            if f'"{lab}"' in blob:
                raise ShotClassificationError(
                    f"record carries the shot-type label {lab!r} as a value")

    # ---------------------------------------------------------------- stats
    def stats(self) -> dict:
        n = max(1, self.records_emitted)
        return {
            "schema_version": SCHEMA_VERSION,
            "model_version": self.model.model_version,
            "model_state": self.model.model_state,
            "training_status": self.model.training_status,
            "taxonomy_version": self.taxonomy.taxonomy_version,
            "label_set_version": self.taxonomy.label_set_version,
            "active_labels": list(self.taxonomy.active_labels),
            "shot_classification_accuracy": NOT_MEASURED,
            "accuracy_note":
                "no independently labelled shot corpus has been attached to this layer at "
                "the granularity it operates on. Every rate below describes LAYER "
                "BEHAVIOUR, not correctness.",
            "calibration_status": NOT_MEASURED,
            "events_seen": int(self.events_seen),
            "records_emitted": int(self.records_emitted),
            "status_counts": {k: int(self.status_counts[k]) for k in STATUSES},
            "status_rates": {k: round(self.status_counts[k] / n, 4) for k in STATUSES},
            "unavailable_rate": round(self.status_counts[S_UNAVAILABLE] / n, 4),
            "ambiguity_rate": round(self.status_counts[S_AMBIGUOUS] / n, 4),
            "coverage_rate": round(self.status_counts[S_CANDIDATE] / n, 4),
            "reason_counts": {k: int(v) for k, v in sorted(self.reason_counts.items())},
            "error_counts": {k: int(v) for k, v in sorted(self.error_counts.items())},
            "label_counts": {k: int(v) for k, v in sorted(self.label_counts.items())},
            "classification_failures": int(self.failures),
            "tracked_events": len(self._seen),
            "max_tracked_events": int(self.max_tracked),
            "tracked_capacity": int(self.policy.max_tracked_events),
            "events_bounded": len(self._seen) <= int(self.policy.max_tracked_events),
            "forbidden_shot_labels_emitted": 0,
            "shot_statistics_emitted": 0,
            "player_statistics_modified": 0,
            "rally_statistics_emitted": 0,
            "training_labels_generated": 0,
        }


def _build_record(model: "ShotClassifier", status: str, decision: str,
                  reasons: Sequence[str], event_id=None, trust: Optional[dict] = None,
                  verdict: Optional[dict] = None, candidates: Sequence[dict] = (),
                  top: Optional[dict] = None, errors: Sequence[str] = (),
                  ambiguity_reason: str = "",
                  provenance_extra: Optional[dict] = None) -> dict:
    """
    THE SAME SHAPE ALWAYS, and every schema invariant enforced at the point of writing.

    A consumer never has to ask whether a key exists, and the invariants are held at
    construction rather than only in the validator, so that a record which would fail
    validation is never built in the first place.

    A free function rather than a method so that `ShotClassifier.build_record` is a thin,
    obviously-correct default that a subclass can call rather than reimplement.
    """
    taxonomy = model.taxonomy
    contract = model.contract
    policy = model.policy
    if status not in STATUSES:
        raise ShotClassificationError(f"unknown status {status!r}")
    if decision not in DECISIONS:
        raise ShotClassificationError(f"unknown decision {decision!r}")

    # INVARIANT 1: UNAVAILABLE cannot carry a candidate label.
    cands = [] if status in (S_UNAVAILABLE, S_MISSING_FEATURES, S_REJECTED) \
        else [dict(c) for c in candidates]
    cands = sorted(cands, key=lambda c: (-c["score"], c["label"]))
    # INVARIANT 4: a candidate never implies correctness.
    for c in cands:
        c["validated"] = False
        c["score"] = round(float(c["score"]), SCORE_DECIMALS)
        c["score_kind"] = SCORE_KIND
    if status != S_CANDIDATE:
        top = None

    codes = sorted(set(list(reasons) + [R_NOT_VALIDATED, R_ACCURACY_NOT_MEASURED,
                                        R_SIDE_BLOCKED]))
    for r in codes:
        if r not in REASON_CODES:
            raise ShotClassificationError(f"unknown reason code {r!r}")
    errs = sorted(set(errors))
    for e in errs:
        if e not in ERROR_CODES:
            raise ShotClassificationError(f"unknown error code {e!r}")

    # INVARIANT 2: feature_availability carries STATES ONLY, never values. This is what
    # makes a MISSING_FEATURES record structurally incapable of holding an imputed number.
    avail: Dict[str, str] = {}
    if verdict:
        avail = {k: f.state for k, f in sorted((verdict.get("features") or {}).items())}

    # INVARIANT 3: AMBIGUOUS preserves the reason.
    if status == S_AMBIGUOUS and not ambiguity_reason:
        raise ShotClassificationError(
            "an AMBIGUOUS record must preserve why it was ambiguous")

    return {
        "schema_version": SCHEMA_VERSION,
        "event_id": event_id,
        "status": status,
        "observation_state": OBSERVE_ONLY,
        "model_state": model.model_state,
        "validation_state": NOT_VALIDATED,
        "taxonomy_version": taxonomy.taxonomy_version,
        "label_set_version": taxonomy.label_set_version,
        "model_version": model.model_version,
        "decision_policy_version": DECISION_POLICY_VERSION,
        "feature_contract_status": (verdict or {}).get("state", CONTRACT_ABSENT),
        "feature_contract_version": contract.version,
        "feature_availability": avail,
        "feature_availability_counts": _count_states(avail),
        "candidate_labels": cands,
        "top_candidate": (None if top is None else
                          {"label": top["label"],
                           "score": round(float(top["score"]), SCORE_DECIMALS),
                           "score_kind": SCORE_KIND,
                           "validated": False}),
        "decision": decision,
        # INVARIANT 5: never named probability. The kind travels with the number so a
        # consumer cannot read it as one.
        "confidence": {
            "value": (None if top is None else
                      round(float(top["score"]), SCORE_DECIMALS)),
            "kind": SCORE_KIND,
            "calibrated": False,
            "is_probability": False,
            "note": "an uncalibrated model score. It is not a probability that the "
                    "classification is correct, and no calibration has been performed.",
        },
        "upstream_trust": trust or {
            "inference_contract": policy.inference_contract,
            "contact_rung": CONTACT_NONE, "attribution_rung": ATTR_NONE,
            "satisfied": False},
        "provenance": {
            "layer": SCHEMA_VERSION,
            "model_contract_digest": model.provenance_digest(),
            "taxonomy_digest": taxonomy.digest,
            "inference_contract": policy.inference_contract,
            "mode": policy.mode,
            "action": policy.action,
            "research_harness": bool(policy.research_harness),
            "accuracy": NOT_MEASURED,
            **(provenance_extra or {}),
        },
        "ambiguity_reason": ambiguity_reason or None,
        "error_codes": errs,
        "reasons": codes,
        "diagnostics": {
            "required_features_measured": (verdict or {}).get("required_measured", 0),
            "required_features_total": (verdict or {}).get("required_total",
                                                           len(contract.required)),
            "features_measured": (verdict or {}).get("measured", 0),
            "contract_violations": (verdict or {}).get("violations", []),
            "not_a_confidence_score":
                "every number in this block is a count. None is calibrated and none is "
                "a confidence.",
        },
        # The refusal structure. It NAMES what was not emitted, which is why the schema
        # excises this block before scanning for forbidden labels.
        "refused_outputs": {
            "shot_type_labels": list(FORBIDDEN_SHOT_LABELS),
            "blocked_axes": list(BLOCKED_AXES),
            "why": "these labels are INACTIVE or BLOCKED in the taxonomy. They are "
                   "named here to record what this layer refuses to emit; naming them "
                   "in a refusal is not emitting them.",
        },
    }


def _count_states(avail: Dict[str, str]) -> Dict[str, int]:
    c = collections.Counter(avail.values())
    return {k: int(c.get(k, 0)) for k in VALUE_STATES}


def empty_record() -> dict:
    """The record a disabled or failed layer publishes. Constructed, never hand-written."""
    return ShotClassificationLayer({}).classify(None)
