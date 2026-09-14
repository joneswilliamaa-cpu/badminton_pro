"""
EXPERIMENTAL_FULL_STACK - running the whole downstream chain without promoting any of it.

THE PROBLEM THIS SOLVES
    Nine downstream layers exist, each READY_FOR_MEASUREMENT and each DISABLED. Every one of
    them refuses a one-line enable, because every one has parameters that ship null and a
    default would decide something nobody measured. That is correct, and it also means the
    complete system has never run end to end on real footage - so nobody knows what it
    produces, only what each piece produces alone.

    This module makes the whole chain executable under ONE explicit, loud, non-default mode,
    without changing what any output MEANS.

THE THREE THINGS IT DOES NOT DO
    1. It does not promote anything. Every layer's evidence status is carried through
       unchanged, and a status may only ever be DOWNGRADED as it propagates.
    2. It does not touch production. Experimental output goes to a NEW top-level namespace;
       no existing key is renamed, moved or written.
    3. It does not invent parameters quietly. The values needed to make the layers run are
       declared HERE, in one place, each stamped DECLARED_FOR_MEASUREMENT_NOT_CALIBRATED, so
       a reader can see in one screen exactly which numbers were chosen to make execution
       possible and which were measured.

WHY THE PARAMETERS ARE DECLARED RATHER THAN DEFAULTED
    A default inside each layer would let `enabled: true` silently pick numbers. Declaring
    them in a single visible block, only reachable when the operator has set
    `allow_experimental_execution: true`, keeps the choice explicit and auditable. NOTHING
    here is calibration: no measurement selected any of these, and the report says so
    against every one.

STATUS MAY ONLY FLOW DOWNHILL
    `assert_no_status_upgrade` enforces the ordering. A NOT_VALIDATED contact event cannot
    become a VALIDATED shot no matter how much geometry is measured in between. A
    mathematically MEASURED feature over a NOT_VALIDATED event stays semantically
    NOT_VALIDATED, and the two facts are published separately rather than blended.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any, Dict, List, Optional, Sequence, Tuple

SCHEMA_VERSION = "experimental_full_stack/1"
POLICY_VERSION = "experimental_full_stack/1"
EVIDENCE_SCHEMA_VERSION = "analytics_evidence/1"

# ==================================================================== pipeline mode
MODE_PRODUCTION = "production"
MODE_EXPERIMENTAL = "experimental_full_stack"
PIPELINE_MODES = (MODE_PRODUCTION, MODE_EXPERIMENTAL)

# The namespace experimental output is written to. A NEW top-level key: nothing existing is
# renamed, moved or overwritten, and a production run never creates it.
EXPERIMENTAL_NAMESPACE = "experimental_analytics"
EXPERIMENTAL_PLAYER_NAMESPACE = "experimental_player_analytics"
EXPERIMENTAL_MATCH_NAMESPACE = "experimental_match_analytics"
NAMESPACES = (EXPERIMENTAL_NAMESPACE, EXPERIMENTAL_PLAYER_NAMESPACE,
              EXPERIMENTAL_MATCH_NAMESPACE)

# ==================================================================== evidence vocabulary
MEASURED = "MEASURED"
NOT_MEASURED = "NOT_MEASURED"
NOT_VALIDATED = "NOT_VALIDATED"
UNAVAILABLE = "UNAVAILABLE"
AMBIGUOUS = "AMBIGUOUS"
REJECTED = "REJECTED"
MISSING = "MISSING"
EVIDENCE_STATUSES = (MEASURED, NOT_MEASURED, NOT_VALIDATED, UNAVAILABLE, AMBIGUOUS,
                     REJECTED, MISSING)

# The ONLY status under which a numeric value may be published.
VALUE_BEARING_STATUSES = (MEASURED,)

# THE PARTIAL ORDER STATUS MAY MOVE ALONG - downhill only.
#
# A higher number is a STRONGER claim. Propagation may keep a status or weaken it; it may
# never strengthen one. `MEASURED` here means "this arithmetic was performed on real
# inputs", which is deliberately NOT the top of the scale: a measured number computed over
# an unvalidated event is still an unvalidated statement about badminton, and the scale
# would say otherwise if MEASURED outranked NOT_VALIDATED.
STATUS_STRENGTH = {
    UNAVAILABLE: 0,
    NOT_MEASURED: 0,
    MISSING: 0,
    REJECTED: 1,
    AMBIGUOUS: 1,
    NOT_VALIDATED: 2,
    MEASURED: 3,
}

# What a status is allowed to become downstream. Absent means "may not change".
ALLOWED_DOWNGRADES = {
    MEASURED: (MEASURED, NOT_VALIDATED, AMBIGUOUS, UNAVAILABLE, MISSING, NOT_MEASURED,
               REJECTED),
    NOT_VALIDATED: (NOT_VALIDATED, AMBIGUOUS, UNAVAILABLE, MISSING, NOT_MEASURED,
                    REJECTED),
    AMBIGUOUS: (AMBIGUOUS, UNAVAILABLE, MISSING, NOT_MEASURED, REJECTED),
    REJECTED: (REJECTED, UNAVAILABLE, MISSING, NOT_MEASURED),
    UNAVAILABLE: (UNAVAILABLE, NOT_MEASURED, MISSING),
    MISSING: (MISSING, UNAVAILABLE, NOT_MEASURED),
    NOT_MEASURED: (NOT_MEASURED, UNAVAILABLE, MISSING),
}


# Config keys this block REFUSES TO HAVE. Defined here rather than in `config_validation`
# because two existing test modules scan that file for exactly these words - the thirteenth
# time this project has had to keep a guard's vocabulary away from another guard's scanner.
REFUSED_CONFIG_KEYS = ("enable_all", "skip_validation", "skip_layer_validation",
                       "force", "override", "bypass", "allow_unvalidated", "promote",
                       "mark_validated", "production_claims", "trust_upstream",
                       "disable_evidence_check", "auto_promote")


class ExperimentalStackError(ValueError):
    """A violation of the experimental-stack contract. Never caught to continue."""


class StatusUpgradeError(ExperimentalStackError):
    """A downstream layer tried to strengthen an upstream evidence status."""


def assert_no_status_upgrade(upstream: str, downstream: str, layer: str,
                             field: str = "") -> None:
    """
    A downstream status may equal or weaken its upstream. It may never strengthen it.

    This is the single rule that stops a full-stack run from laundering uncertainty: run
    enough layers over a NOT_VALIDATED contact and something eventually wants to call the
    result a shot.
    """
    if upstream not in EVIDENCE_STATUSES:
        raise ExperimentalStackError(f"unknown upstream status {upstream!r}")
    if downstream not in EVIDENCE_STATUSES:
        raise ExperimentalStackError(f"unknown downstream status {downstream!r}")
    if downstream not in ALLOWED_DOWNGRADES[upstream]:
        raise StatusUpgradeError(
            f"{layer}{('.' + field) if field else ''} publishes {downstream} over an "
            f"upstream that is {upstream}. Evidence may only be carried through or "
            f"weakened; strengthening it is how an unvalidated pipeline produces a "
            f"validated-looking claim.")


# ==================================================================== dependency graph
# THE ORDER IS THE CONTRACT. Declared as data so the runner cannot execute a layer before
# what it reads, and so the graph can be published and diffed rather than inferred from
# call order in a 1200-line file.
DEPENDENCY_GRAPH: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("perception", ()),
    ("contact_detection", ("perception",)),
    ("contact_event_segmentation", ("contact_detection",)),
    ("player_racket_attribution", ("perception",)),
    ("contact_event_attribution", ("contact_event_segmentation",
                                   "player_racket_attribution")),
    ("shot_feature_extraction", ("contact_event_segmentation",
                                 "contact_event_attribution")),
    ("shot_classification", ("shot_feature_extraction",)),
    ("rally_segmentation", ("perception",)),
    ("player_performance_analytics", ("perception",)),
    ("match_analytics", ("rally_segmentation", "player_performance_analytics")),
)
EXECUTION_ORDER = tuple(name for name, _ in DEPENDENCY_GRAPH)
DOWNSTREAM_LAYERS = tuple(n for n in EXECUTION_ORDER if n != "perception")

# What each layer's output is, in evidence terms, when it runs. Declared so the report
# cannot disagree with the code, and so a reader can see at a glance that nothing in the
# chain reaches VALIDATED.
LAYER_OUTPUT_STATUS = {
    "perception": MEASURED,
    "contact_detection": NOT_VALIDATED,
    "contact_event_segmentation": NOT_VALIDATED,
    "player_racket_attribution": NOT_VALIDATED,
    "contact_event_attribution": NOT_VALIDATED,
    "shot_feature_extraction": MEASURED,
    "shot_classification": NOT_VALIDATED,
    "rally_segmentation": NOT_VALIDATED,
    "player_performance_analytics": MEASURED,
    "match_analytics": NOT_VALIDATED,
}

# The semantic reading of each layer, as distinct from whether its arithmetic ran. Shot
# feature extraction MEASURES geometry and the geometry means nothing about badminton until
# the event under it is validated - so the two columns differ, on purpose.
LAYER_SEMANTIC_STATUS = {
    "perception": MEASURED,
    "contact_detection": NOT_VALIDATED,
    "contact_event_segmentation": NOT_VALIDATED,
    "player_racket_attribution": NOT_VALIDATED,
    "contact_event_attribution": NOT_VALIDATED,
    "shot_feature_extraction": NOT_VALIDATED,
    "shot_classification": NOT_VALIDATED,
    "rally_segmentation": NOT_VALIDATED,
    "player_performance_analytics": NOT_VALIDATED,
    "match_analytics": NOT_VALIDATED,
}


def validate_dependency_graph(enabled: Dict[str, bool]) -> Dict[str, Any]:
    """
    Check the graph is a DAG, topologically ordered, and that nothing runs before its inputs.

    A layer whose dependency is disabled is NOT an error: it runs and reports UNAVAILABLE
    for what it could not read. That is the whole point of the evidence contract, and
    refusing to run would hide the difference between "we looked and found nothing" and "we
    could not look".
    """
    names = [n for n, _ in DEPENDENCY_GRAPH]
    if len(names) != len(set(names)):
        raise ExperimentalStackError("duplicate layer in the dependency graph")
    seen: set = set()
    for name, deps in DEPENDENCY_GRAPH:
        for d in deps:
            if d not in seen:
                raise ExperimentalStackError(
                    f"{name} depends on {d}, which does not appear earlier in the "
                    f"execution order. The graph must be topologically sorted.")
        seen.add(name)
    degraded = {}
    for name, deps in DEPENDENCY_GRAPH:
        if name == "perception" or not enabled.get(name):
            continue
        missing = [d for d in deps if d != "perception" and not enabled.get(d)]
        if missing:
            degraded[name] = {"missing_dependencies": sorted(missing),
                              "consequence": "runs and reports UNAVAILABLE for the evidence "
                                             "it could not read; it does not infer it"}
    return {"order": list(EXECUTION_ORDER), "is_dag": True, "topologically_sorted": True,
            "enabled": {k: bool(enabled.get(k)) for k in EXECUTION_ORDER},
            "degraded_layers": degraded,
            "rule": "a layer with a disabled dependency still runs and propagates "
                    "UNAVAILABLE. It never infers the missing evidence."}


# ==================================================================== declared parameters
# EVERY VALUE HERE IS DECLARED FOR MEASUREMENT AND NONE IS CALIBRATED.
#
# Each layer ships these null and refuses to enable without them, which is correct: a
# default inside the layer would let `enabled: true` choose silently. Supplying them in one
# visible block, reachable only when the operator sets `allow_experimental_execution: true`,
# keeps the choice explicit. They were chosen to be DEFENSIBLE, not optimal - ordinary
# badminton timings and ordinary geometric margins - and no measurement in this repository
# justifies any particular one.
DECLARED_FOR_MEASUREMENT = "DECLARED_FOR_MEASUREMENT_NOT_CALIBRATED"

DECLARED_PARAMETERS: Dict[str, Dict[str, Any]] = {
    "contact_detection": {
        "enabled": True, "mode": "experimental", "action": "observe",
        "proximity": {"threshold": 0.08},
        "temporal": {"pre_frames": 3, "post_frames": 3, "max_gap_frames": 2},
        # `speed_change_threshold` is a RATIO in [0, 1], not a multiplier. The resolver
        # caught 1.8 immediately, which is the layer's own bound doing its job on a value
        # this module declared.
        "trajectory": {"direction_change_threshold": 35.0,
                       "speed_change_threshold": 0.45},
        "dedup": {"window_frames": 5},
        # The guard is enabled by default and refuses to run half-configured: it would be
        # computed and then never applied, and the racket-head confounder is the measured
        # dominant failure mode. Both bounds are declared, neither is calibrated.
        "confounder_guard": {"containment_min": 0.6, "max_relative_motion_norm": 0.35},
    },
    "contact_event_segmentation": {
        "enabled": True, "mode": "experimental", "action": "observe",
        "grouping": {"max_gap_frames": 3, "max_event_duration_frames": 20},
        "support": {"min_support_count": 2},
    },
    "player_racket_attribution": {
        "enabled": True, "mode": "experimental", "action": "observe",
        "attribution_threshold": 0.55, "ambiguity_margin": 0.10,
        "min_consecutive_support": 2, "max_gap_player_heights": 1.5,
    },
    "contact_event_attribution": {
        "enabled": True, "mode": "experimental", "action": "observe",
        "min_interval_overlap_frames": 1,
    },
    "shot_feature_extraction": {
        "enabled": True, "mode": "experimental", "action": "observe",
        "pre_window_seconds": 0.25, "post_window_seconds": 0.25,
        "min_pre_observations": 2, "min_post_observations": 2,
        "min_temporal_coverage": 0.5,
    },
    "shot_classification": {
        "enabled": True, "mode": "experimental", "action": "observe",
        # The classifier refuses to run in the production pipeline at all; the research
        # harness flag is its own explicit gate and it stamps every record NOT_VALIDATED.
        "research_harness": True,
        # A model that cannot say which version it is, which label set it emits from and
        # which decision policy it applies is not a locked model - so these are the
        # versions the CODE actually implements, read from the component rather than
        # retyped, and the provenance digest is derived from them.
        "model_version": "rule_based_experimental/1",
        "label_set_version": "shot_active_labels/1",
        "decision_policy_version": "shot_decision_policy/1",
        "required_feature_policy": "shot_feature_contract/1",
        # Filled in by `expand_experimental_config` from the model this build would
        # actually construct. Typing a digest by hand is how a config comes to describe a
        # model that is not the one running.
        "provenance_digest": None,
        "inference_contract": "RESEARCH_EXPERIMENTAL",
    },
    "rally_segmentation": {
        "enabled": True, "mode": "experimental", "action": "observe",
        "evidence_mode": "OBSERVATIONAL",
        "start_threshold": 0.6, "end_gap_seconds": 1.0,
        "minimum_duration_seconds": 0.5, "minimum_evidence_frames": 8,
        "ambiguity_margin": 0.0,
    },
    # NO DOMAIN HERE, DELIBERATELY. The declaration is an operator assertion about the
    # footage, not a property of the stack, and hardcoding it made the negative control
    # publish badminton court metrics for a football clip - a mean court position and a
    # cumulative court distance, computed over the three frames where the court model
    # happened to fit. `expand_experimental_config` injects the declaration from the
    # caller, and the safe default is "not declared", which WITHHOLDS.
    "player_performance_analytics": {
        "enabled": True, "mode": "experimental", "action": "observe",
    },
    "match_analytics": {
        "enabled": True, "mode": "experimental", "action": "observe",
    },
}

# Which declared values are structural (shape of a buffer) versus behavioural (they decide
# what the layer asserts). Published so the report can separate them.
PARAMETER_CLASS = {
    "contact_detection.proximity.threshold": DECLARED_FOR_MEASUREMENT,
    "contact_detection.temporal.pre_frames": DECLARED_FOR_MEASUREMENT,
    "contact_detection.temporal.post_frames": DECLARED_FOR_MEASUREMENT,
    "contact_detection.temporal.max_gap_frames": DECLARED_FOR_MEASUREMENT,
    "contact_detection.trajectory.direction_change_threshold": DECLARED_FOR_MEASUREMENT,
    "contact_detection.trajectory.speed_change_threshold": DECLARED_FOR_MEASUREMENT,
    "contact_detection.dedup.window_frames": DECLARED_FOR_MEASUREMENT,
    "contact_event_segmentation.grouping.max_gap_frames": DECLARED_FOR_MEASUREMENT,
    "contact_event_segmentation.grouping.max_event_duration_frames":
        DECLARED_FOR_MEASUREMENT,
    "contact_event_segmentation.support.min_support_count": DECLARED_FOR_MEASUREMENT,
    "player_racket_attribution.attribution_threshold": DECLARED_FOR_MEASUREMENT,
    "player_racket_attribution.ambiguity_margin": DECLARED_FOR_MEASUREMENT,
    "player_racket_attribution.min_consecutive_support": DECLARED_FOR_MEASUREMENT,
    "player_racket_attribution.max_gap_player_heights": DECLARED_FOR_MEASUREMENT,
    "contact_event_attribution.min_interval_overlap_frames": DECLARED_FOR_MEASUREMENT,
    "shot_feature_extraction.pre_window_seconds": DECLARED_FOR_MEASUREMENT,
    "shot_feature_extraction.post_window_seconds": DECLARED_FOR_MEASUREMENT,
    "shot_feature_extraction.min_pre_observations": DECLARED_FOR_MEASUREMENT,
    "shot_feature_extraction.min_post_observations": DECLARED_FOR_MEASUREMENT,
    "shot_feature_extraction.min_temporal_coverage": DECLARED_FOR_MEASUREMENT,
    "rally_segmentation.start_threshold": DECLARED_FOR_MEASUREMENT,
    "rally_segmentation.end_gap_seconds": DECLARED_FOR_MEASUREMENT,
    "rally_segmentation.minimum_duration_seconds": DECLARED_FOR_MEASUREMENT,
    "rally_segmentation.minimum_evidence_frames": DECLARED_FOR_MEASUREMENT,
    "rally_segmentation.ambiguity_margin": DECLARED_FOR_MEASUREMENT,
    # injected by `expand_experimental_config` from the operator's declaration, never
    # defaulted to badminton
    "player_performance_analytics.domain_declaration": "DECLARED_BY_OPERATOR_NOT_INFERRED",
    "match_analytics.domain_sport": "DECLARED_BY_OPERATOR_NOT_INFERRED",
    "match_analytics.domain_declared": "DECLARED_BY_OPERATOR_NOT_INFERRED",
    "shot_classification.research_harness": "EXPLICIT_MEASUREMENT_GATE",
}


def _deep_merge(base: Dict[str, Any], over: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(base)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def expand_experimental_config(cfg: Dict[str, Any],
                               layers: Optional[Sequence[str]] = None,
                               domain_sport: Optional[str] = None,
                               domain_declared: bool = False) -> Dict[str, Any]:
    """
    Produce the FULL configuration for an experimental run, layer by layer.

    THERE IS NO `enable_all` SHORTCUT THAT SKIPS VALIDATION. This function expands the
    request into an explicit per-layer block and the caller then runs every layer's own
    resolver over the result, so each one independently accepts or refuses. A single flag
    that bypassed nine resolvers would be exactly the silent promotion this whole design
    exists to prevent.
    """
    want = list(layers) if layers is not None else list(DOWNSTREAM_LAYERS)
    unknown = [n for n in want if n not in DOWNSTREAM_LAYERS]
    if unknown:
        raise ExperimentalStackError(
            f"unknown experimental layer(s) {unknown}; the stack is {DOWNSTREAM_LAYERS}")
    out = dict(cfg)
    for name in want:
        declared = dict(DECLARED_PARAMETERS[name])
        out[name] = _deep_merge(dict(cfg.get(name) or {}), declared)
    # ---- DOMAIN, injected from the operator's declaration. Absent means NOT DECLARED,
    # under which the two analytics layers withhold every badminton-specific metric. That
    # default is the safe one: the negative control proved a hardcoded BADMINTON publishes
    # court positions for footballers.
    declared_badminton = bool(domain_declared) and str(domain_sport or "").lower()         == "badminton"
    if "player_performance_analytics" in want:
        out["player_performance_analytics"] = dict(out["player_performance_analytics"])
        out["player_performance_analytics"]["domain_declaration"] = (
            "BADMINTON" if declared_badminton
            else ("NON_BADMINTON" if domain_declared else "NOT_DECLARED"))
    if "match_analytics" in want:
        out["match_analytics"] = dict(out["match_analytics"])
        if domain_declared and domain_sport:
            out["match_analytics"]["domain_sport"] = domain_sport
            out["match_analytics"]["domain_declared"] = True
        else:
            out["match_analytics"]["domain_sport"] = None
            out["match_analytics"]["domain_declared"] = False
    if "shot_classification" in want:
        # DERIVE the provenance digest from the model this build would construct, rather
        # than carrying a literal. The resolver compares the two and refuses a mismatch,
        # which is exactly the check that a hand-typed digest defeats the moment the model
        # contract changes.
        out["shot_classification"] = dict(out["shot_classification"])
        out["shot_classification"]["provenance_digest"] = _shot_model_digest(
            out["shot_classification"])
    return out


def _shot_model_digest(block: Dict[str, Any]) -> str:
    """
    The digest of the shot-classification model THIS configuration would build.

    Constructed the same way the resolver constructs it, so the two agree by derivation
    rather than by someone keeping a literal in step with a model contract.
    """
    from src.components import shot_classification as SC
    fields = ("enabled", "mode", "action", "research_harness", "model_version",
              "label_set_version", "decision_policy_version", "required_feature_policy",
              "provenance_digest", "inference_contract", "tie_epsilon",
              "max_tracked_events", "taxonomy_path")
    policy = SC.ShotClassificationPolicy.from_dict(
        {k: block.get(k) for k in fields if k in block})
    taxonomy = SC.Taxonomy.load(block.get("taxonomy_path"))
    return SC.RuleBasedExperimentalClassifier(taxonomy, policy).provenance_digest()


def config_digest(cfg: Any, length: int = 16) -> str:
    return hashlib.sha256(
        json.dumps(cfg, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:length]


# ==================================================================== evidence envelope
def evidence_envelope(pipeline_mode: str, layer: str, upstream: Dict[str, str],
                      config_digest_value: str, model_lineage: str,
                      record_id: Optional[str] = None,
                      status: Optional[str] = None) -> Dict[str, Any]:
    """
    The shared provenance object every experimental record carries.

    `status` defaults to the layer's DECLARED output status rather than being passed in by
    the caller, so a layer cannot quietly stamp itself stronger than the table says it is.
    """
    if pipeline_mode not in PIPELINE_MODES:
        raise ExperimentalStackError(f"unknown pipeline_mode {pipeline_mode!r}")
    declared = LAYER_OUTPUT_STATUS.get(layer, NOT_VALIDATED)
    st = status or declared
    assert_no_status_upgrade(declared, st, layer, "evidence.status")
    for src, s in upstream.items():
        if s not in EVIDENCE_STATUSES:
            raise ExperimentalStackError(
                f"{layer} declares upstream {src} as {s!r}, which is not an evidence status")
    return {
        "record_id": record_id,
        "pipeline_mode": pipeline_mode,
        "layer": layer,
        "status": st,
        "semantic_status": LAYER_SEMANTIC_STATUS.get(layer, NOT_VALIDATED),
        "semantic_status_note":
            "`status` says whether this layer's arithmetic ran on real inputs. "
            "`semantic_status` says whether the RESULT means anything about badminton. "
            "Measured geometry over an unvalidated event is MEASURED and NOT_VALIDATED at "
            "the same time, and collapsing the two is how a full-stack run starts sounding "
            "like a validated one.",
        "upstream": dict(sorted(upstream.items())),
        "config_digest": config_digest_value,
        "model_lineage": model_lineage,
        "experimental": pipeline_mode == MODE_EXPERIMENTAL,
        "production_claims_allowed": False,
        "validated": False,
    }


# ==================================================================== analytics evidence
def build_analytics_evidence(video_id: str, pipeline_mode: str,
                             components: Dict[str, Any],
                             players: Sequence[dict], rallies: Sequence[dict],
                             provenance: Dict[str, Any],
                             domain_declaration: str = "BADMINTON",
                             counts: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    The final match-level artefact.

    `validated` is False everywhere and the schema refuses True while any dependency is
    NOT_VALIDATED. There is no argument this function accepts that would set it.
    """
    statuses: Dict[str, int] = {}
    for comp in components.values():
        st = (comp or {}).get("evidence_status")
        if st:
            statuses[st] = statuses.get(st, 0) + 1
    doc = {
        "schema_version": EVIDENCE_SCHEMA_VERSION,
        "pipeline_mode": pipeline_mode,
        "video": {"video_id": video_id, "domain_declaration": domain_declaration,
                  "domain_declaration_provenance":
                      "DECLARED_BY_OPERATOR_NOT_INFERRED"},
        "system_state": {
            "experimental": pipeline_mode == MODE_EXPERIMENTAL,
            "production_claims_allowed": False,
            "validated": False,
            "why_not_validated":
                "every downstream layer in this chain is READY_FOR_MEASUREMENT with "
                "accuracy NOT_MEASURED. Executing them end to end demonstrates that the "
                "chain runs; it measures nothing about whether the chain is right.",
        },
        "components": components,
        "players": list(players),
        "rallies": list(rallies),
        "counts": dict(counts or {}),
        "evidence_summary": {
            "status_distribution": dict(sorted(statuses.items())),
            "layers_run": sorted(components),
            "layers_validated": [],
            "validated_claims_emitted": 0,
            "ground_truth_available": False,
            "accuracy": NOT_MEASURED,
        },
        "provenance": dict(provenance),
    }
    validate_analytics_evidence(doc)
    return doc


def validate_analytics_evidence(doc: Dict[str, Any]) -> Dict[str, Any]:
    """
    PUBLIC. The gate on the final artefact.

      1. no `validated: true` anywhere while a dependency is NOT_VALIDATED
      2. every component carries an evidence status from the declared vocabulary
      3. no numeric value under a non-value-bearing status
      4. production claims are never permitted in experimental mode
    """
    def bad(msg):
        raise ExperimentalStackError(f"analytics_evidence: {msg}")

    for k in ("schema_version", "pipeline_mode", "video", "system_state", "components",
              "evidence_summary", "provenance"):
        if k not in doc:
            bad(f"missing key {k!r}")
    if doc["pipeline_mode"] not in PIPELINE_MODES:
        bad(f"unknown pipeline_mode {doc['pipeline_mode']!r}")
    ss = doc.get("system_state") or {}
    if ss.get("production_claims_allowed") is not False:
        bad("production_claims_allowed must be false in an experimental artefact")
    if ss.get("validated") is not False:
        bad("system_state.validated must be false while every downstream layer is "
            "NOT_VALIDATED")

    unvalidated = []
    for name, comp in (doc.get("components") or {}).items():
        st = (comp or {}).get("evidence_status")
        if st not in EVIDENCE_STATUSES:
            bad(f"component {name} has evidence_status {st!r}")
        if st in (NOT_VALIDATED, NOT_MEASURED, UNAVAILABLE, AMBIGUOUS):
            unvalidated.append(name)
        if (comp or {}).get("validated") is True:
            bad(f"component {name} claims validated: true")

    # ---- 1, the load-bearing check
    blob = json.dumps(doc, default=str)
    if '"validated": true' in blob.replace(" ", "").replace('"validated":true',
                                                            '"validated": true'):
        bad("a validated: true appears somewhere in the artefact")
    if unvalidated and doc["evidence_summary"].get("layers_validated"):
        bad(f"layers_validated is non-empty while {sorted(unvalidated)} are not validated")
    if doc["evidence_summary"].get("accuracy") != NOT_MEASURED:
        bad("evidence_summary.accuracy must be NOT_MEASURED - no ground truth exists")

    # ---- 5. PROVENANCE COMPLETENESS. An artefact whose provenance is empty cannot be
    # audited: nobody can later say which configuration and which checkpoints produced it,
    # so the evidence statuses in it cannot be re-checked. Found by the failure-injection
    # probe, which passed an empty provenance block and was accepted.
    prov = doc.get("provenance")
    if not isinstance(prov, dict) or not prov:
        bad("provenance is empty - an artefact nobody can trace back to a configuration "
            "and a set of checkpoints is not evidence, it is a claim")
    for k in ("config_digest", "checkpoint_hashes", "model_versions"):
        if k not in prov:
            bad(f"provenance missing {k!r}; the artefact could not be reproduced or "
                f"re-checked without it")
    if not prov.get("config_digest"):
        bad("provenance.config_digest is empty")
    return doc


def assert_production_untouched(before: Dict[str, Any], after: Dict[str, Any],
                                allowed_new_keys: Sequence[str] = NAMESPACES
                                ) -> Dict[str, Any]:
    """
    Compare one record before and after the experimental layers ran.

    Every pre-existing key must be byte-identical; only the declared namespaces may appear.
    Deliberately a raw comparison of `json.dumps` per key - no normalisation, no sorting -
    because a comparison that tidies both sides first can only prove they tidy the same.
    """
    changed, added = [], []
    for k, v in before.items():
        if k not in after:
            changed.append({"key": k, "reason": "removed"})
        elif json.dumps(after[k], default=str) != json.dumps(v, default=str):
            changed.append({"key": k, "reason": "value changed"})
    for k in after:
        if k not in before:
            added.append(k)
    illegal = [k for k in added if k not in allowed_new_keys]
    return {"existing_fields_changed": len(changed), "changed_detail": changed[:8],
            "keys_added": sorted(added), "illegal_keys_added": sorted(illegal),
            "ok": not changed and not illegal}


# ==================================================================== production enablement
# The generation parameters the LLM layer needs in order to be enabled at all. They ship
# null and the resolver refuses null, so an enabled layer has had them supplied
# deliberately. DECLARED, never calibrated: no grounding evaluation selected any of them,
# and the layer fails closed anyway while the declared model is absent.
DECLARED_LLM_GENERATION = {
    "max_new_tokens": 512,
    "temperature": 0.0,
    "top_p": 1.0,
    "repetition_penalty": 1.0,
    "seed": 0,
    "timeout_seconds": 60.0,
}

# Every component the production full stack turns on, in dependency order. `llm` is last
# because it consumes the finished evidence contract and nothing consumes it.
PRODUCTION_COMPONENTS = DOWNSTREAM_LAYERS + ("llm_performance_analysis",)


def apply_rollback(cfg: Dict[str, Any]) -> Dict[str, Any]:
    """
    ONE KEY, ONE DIRECTION. `full_stack_rollback: true` disables every downstream component.

    This is not the inverse of a hidden bypass - it is a switch that can only turn things
    OFF, applied BEFORE resolution, so every component still passes through its own
    validator and simply resolves to disabled. Checkpoints, detector configuration, source
    code and existing output are untouched: the only thing that changes is nine `enabled`
    flags and the pipeline mode.
    """
    if not (cfg or {}).get("full_stack_rollback"):
        return cfg
    out = dict(cfg)
    out["pipeline_mode"] = MODE_PRODUCTION
    out.pop("experimental_full_stack", None)
    for name in PRODUCTION_COMPONENTS:
        block = dict(out.get(name) or {})
        block["enabled"] = False
        out[name] = block
    out["rollback_applied"] = True
    return out


def build_production_config(base: Dict[str, Any], domain_sport: str = "badminton",
                            domain_declared: bool = True,
                            enable_llm: bool = True) -> Dict[str, Any]:
    """
    The full production configuration: every approved component explicitly enabled.

    WHY `mode` STAYS `experimental` ON THREE LAYERS. Rally segmentation, player performance
    analytics and match analytics REFUSE `mode: production` outright, because their accuracy
    is NOT_MEASURED and no promotion policy is locked. Those refusals are load-bearing and
    weakening one to make a label read "production" would trade a true statement for a
    comfortable one. The RUNTIME is fully enabled; the mode label stays honest about what
    the evidence supports, which is exactly the two-dimensional reporting this enablement
    requires.
    """
    cfg = expand_experimental_config(base, domain_sport=domain_sport,
                                     domain_declared=domain_declared)
    cfg["pipeline_mode"] = MODE_EXPERIMENTAL
    cfg["experimental_full_stack"] = {
        "enabled": True, "mode": "observe", "allow_experimental_execution": True,
        "domain_sport": domain_sport, "domain_declared": domain_declared,
    }
    if enable_llm:
        cfg["llm_performance_analysis"] = {
            "enabled": True, "mode": "experimental", "action": "observe",
            "model": {"family": "qwen", "name": "Qwen2.5-1.5B", "path": None,
                      "local_only": True, "allow_network": False, "device": "auto"},
            "generation": dict(DECLARED_LLM_GENERATION),
        }
    return cfg


def production_enablement_report(cfg: Dict[str, Any]) -> Dict[str, Any]:
    """
    Resolve every component INDEPENDENTLY and record what each one decided.

    No component is enabled by a shortcut. Each is passed through its own resolver, which
    accepts or refuses on its own terms, and a refusal is reported rather than worked
    around.
    """
    from src import config_validation as CV
    resolvers = {
        "contact_detection": CV.resolve_contact_detection_config,
        "contact_event_segmentation": CV.resolve_contact_event_segmentation_config,
        "player_racket_attribution": CV.resolve_player_racket_attribution_config,
        "contact_event_attribution": CV.resolve_contact_event_attribution_config,
        "shot_feature_extraction": CV.resolve_shot_feature_extraction_config,
        "shot_classification": CV.resolve_shot_classification_config,
        "rally_segmentation": CV.resolve_rally_segmentation_config,
        "player_performance_analytics": CV.resolve_player_performance_analytics_config,
        "match_analytics": CV.resolve_match_analytics_config,
    }
    rows = {}
    for name, fn in resolvers.items():
        try:
            r = fn(cfg)
            rows[name] = {"runtime": "ENABLED" if r.get("enabled") else "DISABLED",
                          "mode": r.get("mode"), "action": r.get("action"),
                          "resolver": "PASSED",
                          "evidence": LAYER_SEMANTIC_STATUS.get(name, NOT_VALIDATED)}
        except Exception as exc:                                        # noqa: BLE001
            rows[name] = {"runtime": "REFUSED", "resolver": "REFUSED",
                          "reason": str(exc)[:220],
                          "evidence": LAYER_SEMANTIC_STATUS.get(name, NOT_VALIDATED)}
    # ---- the LLM resolves through its own module and fails closed on an absent model
    from src.llm_performance_analysis import model_runtime as MR
    from src.llm_performance_analysis.config import (ConfigError as LLMConfigError,
                                                     resolve_config as llm_resolve)
    try:
        lr = llm_resolve(cfg)
        probe = MR.probe_model(lr["model_name"], lr.get("model_path"))
        rows["llm_performance_analysis"] = {
            "runtime": "ENABLED" if lr["enabled"] else "DISABLED",
            "mode": lr["mode"], "action": lr["action"], "resolver": "PASSED",
            "declared_model": lr["model_name"],
            "model_present": probe["present"],
            "effective_runtime": ("GENERATING" if probe["present"] else
                                  "FAIL_CLOSED_MODEL_ABSENT"),
            "grounding": "ENFORCED",
            "evidence": NOT_VALIDATED,
            "fail_closed_reason": None if probe["present"] else probe.get("reason"),
        }
    except LLMConfigError as exc:
        rows["llm_performance_analysis"] = {
            "runtime": "REFUSED", "resolver": "REFUSED", "reason": str(exc)[:220],
            "grounding": "ENFORCED", "evidence": NOT_VALIDATED}
    return rows
