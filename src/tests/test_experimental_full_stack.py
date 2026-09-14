"""
Tests for EXPERIMENTAL_FULL_STACK.

ADDITIVE ONLY. No existing assertion is modified or weakened.

WHAT THESE PROVE
    That the nine downstream layers can be executed together WITHOUT any of them becoming
    validated: that production mode is unchanged and unreachable from here, that
    experimental output lands in its own namespace, that a status may only ever weaken as it
    propagates, and that no configuration path turns "the whole pipeline ran" into "the
    whole pipeline is right".
"""
from __future__ import annotations

import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import yaml                                                              # noqa: E402

from src import experimental_full_stack as EFS                           # noqa: E402
from src.config_validation import (ConfigError,                          # noqa: E402
                                   assert_experimental_outputs_permitted,
                                   resolve_experimental_full_stack_config,
                                   resolve_pipeline_mode)
from src.schemas import perception_schema as S                           # noqa: E402


def base_cfg():
    with open(os.path.join(HERE, "config", "unified_pipeline.yaml"), encoding="utf-8") as f:
        return yaml.safe_load(f)


def experimental_cfg(**over):
    cfg = EFS.expand_experimental_config(base_cfg())
    cfg["pipeline_mode"] = "experimental_full_stack"
    cfg["experimental_full_stack"] = {"enabled": True, "mode": "observe",
                                      "allow_experimental_execution": True,
                                      "domain_sport": "badminton",
                                      "domain_declared": True}
    cfg["experimental_full_stack"].update(over)
    return cfg


# ============================================================ 1. pipeline mode
def test_01_default_mode_is_production():
    assert resolve_pipeline_mode({}) == "production"
    assert resolve_pipeline_mode(base_cfg()) == "production"


def test_02_shipped_config_has_no_experimental_block():
    cfg = base_cfg()
    assert "experimental_full_stack" not in cfg
    assert "pipeline_mode" not in cfg
    out = resolve_experimental_full_stack_config(cfg)
    assert out["enabled"] is False and out["allow_experimental_execution"] is False


def test_03_unknown_pipeline_mode_is_refused():
    try:
        resolve_pipeline_mode({"pipeline_mode": "semi_production"})
    except ConfigError:
        return
    raise AssertionError("an unknown pipeline mode was accepted")


def test_04_absent_block_equals_disabled_block():
    a = resolve_experimental_full_stack_config({})
    b = resolve_experimental_full_stack_config(
        {"experimental_full_stack": {"enabled": False,
                                     "allow_experimental_execution": False}})
    assert a == b


def test_05_experimental_mode_needs_the_block():
    try:
        resolve_experimental_full_stack_config({"pipeline_mode": "experimental_full_stack"})
    except ConfigError as exc:
        assert "block is present" in str(exc) or "must exist" in str(exc)
        return
    raise AssertionError("the mode name alone enabled the stack")


def test_06_three_switches_are_all_required():
    # enabled without allow_experimental_execution
    for block in ({"enabled": True, "allow_experimental_execution": False},
                  {"enabled": False, "allow_experimental_execution": True}):
        try:
            resolve_experimental_full_stack_config(
                {"pipeline_mode": "experimental_full_stack",
                 "experimental_full_stack": block})
        except ConfigError:
            continue
        raise AssertionError(f"partial state {block} was accepted")


def test_07_enabled_in_production_mode_is_refused():
    try:
        resolve_experimental_full_stack_config(
            {"pipeline_mode": "production",
             "experimental_full_stack": {"enabled": True,
                                         "allow_experimental_execution": True}})
    except ConfigError as exc:
        assert "production mode label" in str(exc)
        return
    raise AssertionError("an experimental stack ran under a production label")


def test_08_experimental_layers_in_production_mode_fail_closed():
    cfg = EFS.expand_experimental_config(base_cfg())
    cfg["pipeline_mode"] = "production"
    try:
        assert_experimental_outputs_permitted(cfg)
    except ConfigError as exc:
        assert "NOT_MEASURED" in str(exc)
        return
    raise AssertionError("experimental layers were permitted in production mode")


def test_09_production_mode_with_shipped_config_is_permitted():
    assert_experimental_outputs_permitted(base_cfg())


def test_10_refused_config_keys_are_refused_by_name():
    for k in EFS.REFUSED_CONFIG_KEYS:
        try:
            resolve_experimental_full_stack_config(
                {"pipeline_mode": "experimental_full_stack",
                 "experimental_full_stack": {"enabled": True,
                                             "allow_experimental_execution": True, k: True}})
        except ConfigError as exc:
            assert "does not support" in str(exc), k
            continue
        raise AssertionError(f"{k} was accepted")


def test_11_there_is_no_enable_all_shortcut():
    assert "enable_all" in EFS.REFUSED_CONFIG_KEYS


def test_12_unsafe_modes_are_refused():
    for m in ("emit", "production", "promote", "publish"):
        try:
            resolve_experimental_full_stack_config(
                {"pipeline_mode": "experimental_full_stack",
                 "experimental_full_stack": {"enabled": True, "mode": m,
                                             "allow_experimental_execution": True}})
        except ConfigError:
            continue
        raise AssertionError(f"mode {m} was accepted")


def test_13_half_a_domain_declaration_is_refused():
    for block in ({"domain_sport": "badminton"}, {"domain_declared": True}):
        b = {"enabled": True, "allow_experimental_execution": True}
        b.update(block)
        try:
            resolve_experimental_full_stack_config(
                {"pipeline_mode": "experimental_full_stack",
                 "experimental_full_stack": b})
        except ConfigError:
            continue
        raise AssertionError(f"{block} was accepted as a declaration")


# ============================================================ 2. dependency graph
def test_14_graph_is_a_topologically_sorted_dag():
    g = EFS.validate_dependency_graph({n: True for n in EFS.EXECUTION_ORDER})
    assert g["is_dag"] and g["topologically_sorted"]
    assert g["order"][0] == "perception"


def test_15_declared_order_matches_the_brief():
    assert EFS.DOWNSTREAM_LAYERS == (
        "contact_detection", "contact_event_segmentation", "player_racket_attribution",
        "contact_event_attribution", "shot_feature_extraction", "shot_classification",
        "rally_segmentation", "player_performance_analytics", "match_analytics")


def test_16_every_dependency_appears_before_its_dependent():
    order = list(EFS.EXECUTION_ORDER)
    for name, deps in EFS.DEPENDENCY_GRAPH:
        for d in deps:
            assert order.index(d) < order.index(name), (d, name)


def test_17_a_disabled_dependency_degrades_rather_than_refusing():
    g = EFS.validate_dependency_graph(
        {"perception": True, "contact_detection": False,
         "contact_event_segmentation": True})
    assert "contact_event_segmentation" in g["degraded_layers"]
    assert g["degraded_layers"]["contact_event_segmentation"]["missing_dependencies"] ==         ["contact_detection"]
    # the rule must say the layer runs and propagates UNAVAILABLE rather than inferring
    assert "UNAVAILABLE" in g["rule"] and "infer" in g["rule"]


# ============================================================ 3. status propagation
def test_18_status_may_not_be_upgraded():
    try:
        EFS.assert_no_status_upgrade(EFS.NOT_VALIDATED, EFS.MEASURED, "shot_classification")
    except EFS.StatusUpgradeError as exc:
        assert "may only be carried through or weakened" in str(exc)
        return
    raise AssertionError("a status upgrade was accepted")


def test_19_status_may_be_carried_or_weakened():
    EFS.assert_no_status_upgrade(EFS.MEASURED, EFS.MEASURED, "x")
    EFS.assert_no_status_upgrade(EFS.MEASURED, EFS.NOT_VALIDATED, "x")
    EFS.assert_no_status_upgrade(EFS.NOT_VALIDATED, EFS.UNAVAILABLE, "x")
    EFS.assert_no_status_upgrade(EFS.AMBIGUOUS, EFS.UNAVAILABLE, "x")


def test_20_unavailable_cannot_become_measured():
    for weak in (EFS.UNAVAILABLE, EFS.NOT_MEASURED, EFS.MISSING, EFS.AMBIGUOUS,
                 EFS.REJECTED):
        try:
            EFS.assert_no_status_upgrade(weak, EFS.MEASURED, "x")
        except EFS.StatusUpgradeError:
            continue
        raise AssertionError(f"{weak} was upgraded to MEASURED")


def test_21_no_layer_declares_a_validated_output():
    for name, st in EFS.LAYER_OUTPUT_STATUS.items():
        assert st in EFS.EVIDENCE_STATUSES, name
    for name, st in EFS.LAYER_SEMANTIC_STATUS.items():
        if name == "perception":
            continue
        assert st == EFS.NOT_VALIDATED, name


def test_22_measured_geometry_stays_semantically_unvalidated():
    # The distinction the brief asks for: the arithmetic ran, the meaning did not follow.
    assert EFS.LAYER_OUTPUT_STATUS["shot_feature_extraction"] == EFS.MEASURED
    assert EFS.LAYER_SEMANTIC_STATUS["shot_feature_extraction"] == EFS.NOT_VALIDATED


def test_23_evidence_envelope_cannot_overstate_its_layer():
    try:
        EFS.evidence_envelope("experimental_full_stack", "contact_detection", {},
                              "d", "l", status=EFS.MEASURED)
    except EFS.StatusUpgradeError:
        return
    raise AssertionError("an envelope claimed more than its layer declares")


def test_24_evidence_envelope_carries_the_required_fields():
    e = EFS.evidence_envelope("experimental_full_stack", "shot_classification",
                              {"shot_features": EFS.MEASURED}, "cfg", "lineage")
    for k in ("pipeline_mode", "layer", "status", "semantic_status", "upstream",
              "config_digest", "model_lineage", "experimental", "validated"):
        assert k in e, k
    assert e["validated"] is False
    assert e["production_claims_allowed"] is False


def test_25_envelope_refuses_an_unknown_upstream_status():
    try:
        EFS.evidence_envelope("experimental_full_stack", "rally_segmentation",
                              {"perception": "PROBABLY_FINE"}, "d", "l")
    except EFS.ExperimentalStackError:
        return
    raise AssertionError("an unknown upstream status was accepted")


# ============================================================ 4. declared parameters
def test_26_every_declared_parameter_is_labelled_not_calibrated():
    for key, cls in EFS.PARAMETER_CLASS.items():
        assert cls in (EFS.DECLARED_FOR_MEASUREMENT, "DECLARED_BY_OPERATOR_NOT_INFERRED",
                       "EXPLICIT_MEASUREMENT_GATE"), (key, cls)


def test_27_expansion_produces_a_block_for_every_layer():
    cfg = EFS.expand_experimental_config(base_cfg())
    for name in EFS.DOWNSTREAM_LAYERS:
        assert cfg[name]["enabled"] is True, name
        assert cfg[name]["mode"] == "experimental", name
        assert cfg[name]["action"] == "observe", name


def test_28_every_layer_is_validated_independently_by_its_own_resolver():
    # No shortcut skips a resolver: each one accepts or refuses on its own terms.
    import src.config_validation as CV
    cfg = EFS.expand_experimental_config(base_cfg())
    resolvers = [
        ("contact_detection", CV.resolve_contact_detection_config),
        ("contact_event_segmentation", CV.resolve_contact_event_segmentation_config),
        ("player_racket_attribution", CV.resolve_player_racket_attribution_config),
        ("contact_event_attribution", CV.resolve_contact_event_attribution_config),
        ("shot_feature_extraction", CV.resolve_shot_feature_extraction_config),
        ("shot_classification", CV.resolve_shot_classification_config),
        ("rally_segmentation", CV.resolve_rally_segmentation_config),
        ("player_performance_analytics",
         CV.resolve_player_performance_analytics_config),
        ("match_analytics", CV.resolve_match_analytics_config)]
    for name, fn in resolvers:
        assert fn(cfg)["enabled"] is True, name


def test_28b_the_domain_is_injected_by_the_operator_never_hardcoded():
    """
    REGRESSION, found by the negative control.

    The declared parameters used to carry `domain_declaration: BADMINTON`, so the football
    control was told it was badminton and dutifully published a mean COURT POSITION and a
    cumulative COURT DISTANCE for footballers - computed over the three frames where the
    court model happened to fit. The declaration is an operator assertion about the footage,
    not a property of the stack.
    """
    import src.config_validation as CV
    # the hardcoded value is gone from the declared parameters
    assert "domain_declaration" not in EFS.DECLARED_PARAMETERS[
        "player_performance_analytics"]
    assert "domain_sport" not in EFS.DECLARED_PARAMETERS["match_analytics"]

    badminton = EFS.expand_experimental_config(base_cfg(), domain_sport="badminton",
                                               domain_declared=True)
    football = EFS.expand_experimental_config(base_cfg(), domain_sport="football",
                                              domain_declared=True)
    assert CV.resolve_player_performance_analytics_config(
        badminton)["domain_declaration"] == "BADMINTON"
    assert CV.resolve_player_performance_analytics_config(
        football)["domain_declaration"] == "NON_BADMINTON"
    assert CV.resolve_match_analytics_config(football)["domain_sport"] == "football"


def test_28c_the_safe_default_is_not_declared():
    # No declaration at all must WITHHOLD, not assume badminton.
    import src.config_validation as CV
    cfg = EFS.expand_experimental_config(base_cfg())
    assert CV.resolve_player_performance_analytics_config(
        cfg)["domain_declaration"] == "NOT_DECLARED"
    m = CV.resolve_match_analytics_config(cfg)
    assert m["domain_sport"] is None and m["domain_declared"] is False


def test_29_expansion_narrows_to_a_requested_subset():
    cfg = EFS.expand_experimental_config(base_cfg(), layers=["rally_segmentation"])
    assert cfg["rally_segmentation"]["enabled"] is True
    assert not (cfg.get("contact_detection") or {}).get("enabled")


def test_30_unknown_layer_is_refused():
    try:
        EFS.expand_experimental_config(base_cfg(), layers=["not_a_layer"])
    except EFS.ExperimentalStackError as exc:
        assert "unknown experimental layer" in str(exc)
        return
    raise AssertionError("an unknown layer was accepted")


def test_31_the_shot_digest_is_derived_not_typed():
    # A hand-typed digest defeats the resolver's own mismatch check the moment the model
    # contract changes. Two expansions must agree, and the resolver must accept it.
    import src.config_validation as CV
    a = EFS.expand_experimental_config(base_cfg())["shot_classification"]
    b = EFS.expand_experimental_config(base_cfg())["shot_classification"]
    assert a["provenance_digest"] == b["provenance_digest"]
    assert a["provenance_digest"] and len(a["provenance_digest"]) > 16
    CV.resolve_shot_classification_config(EFS.expand_experimental_config(base_cfg()))


# ============================================================ 5. namespace isolation
def test_32_namespaces_are_declared_and_separate():
    assert EFS.EXPERIMENTAL_NAMESPACE == "experimental_analytics"
    assert EFS.EXPERIMENTAL_PLAYER_NAMESPACE == "experimental_player_analytics"
    assert EFS.EXPERIMENTAL_MATCH_NAMESPACE == "experimental_match_analytics"
    assert "system" not in EFS.NAMESPACES


def test_33_production_untouched_accepts_only_the_namespaces():
    before = {"frame_index": 1, "players": [], "system": {"court_valid": True}}
    after = dict(before)
    after[EFS.EXPERIMENTAL_NAMESPACE] = {"rally": {}}
    r = EFS.assert_production_untouched(before, after)
    assert r["ok"] and r["existing_fields_changed"] == 0


def test_34_a_changed_production_field_is_caught():
    before = {"frame_index": 1, "players": [{"local_track_id": 1}]}
    after = {"frame_index": 1, "players": [{"local_track_id": 2}]}
    r = EFS.assert_production_untouched(before, after)
    assert not r["ok"] and r["existing_fields_changed"] == 1


def test_35_an_unapproved_new_key_is_caught():
    before = {"frame_index": 1}
    after = {"frame_index": 1, "sneaky_results": {}}
    r = EFS.assert_production_untouched(before, after)
    assert not r["ok"] and r["illegal_keys_added"] == ["sneaky_results"]


def test_36_a_removed_production_field_is_caught():
    r = EFS.assert_production_untouched({"a": 1, "b": 2}, {"a": 1})
    assert not r["ok"]


# ============================================================ 6. analytics evidence
def _fixture_evidence(**over):
    doc = EFS.build_analytics_evidence(
        "v1", EFS.MODE_EXPERIMENTAL,
        {n: {"executed": True, "evidence_status": EFS.LAYER_OUTPUT_STATUS[n],
             "validated": False} for n in EFS.DOWNSTREAM_LAYERS},
        players=[], rallies=[],
        provenance={"config_digest": "d", "checkpoint_hashes": {}, "model_versions": {}})
    doc.update(over)
    return doc


def test_37_analytics_evidence_validates():
    EFS.validate_analytics_evidence(_fixture_evidence())


def test_38_validated_true_is_refused():
    doc = _fixture_evidence()
    doc["system_state"]["validated"] = True
    try:
        EFS.validate_analytics_evidence(doc)
    except EFS.ExperimentalStackError:
        return
    raise AssertionError("validated: true was accepted")


def test_39_a_validated_component_is_refused():
    doc = _fixture_evidence()
    doc["components"]["rally_segmentation"]["validated"] = True
    try:
        EFS.validate_analytics_evidence(doc)
    except EFS.ExperimentalStackError:
        return
    raise AssertionError("a validated component was accepted")


def test_40_production_claims_are_never_allowed():
    doc = _fixture_evidence()
    doc["system_state"]["production_claims_allowed"] = True
    try:
        EFS.validate_analytics_evidence(doc)
    except EFS.ExperimentalStackError:
        return
    raise AssertionError("production claims were permitted")


def test_41_accuracy_must_stay_not_measured():
    doc = _fixture_evidence()
    doc["evidence_summary"]["accuracy"] = "0.91"
    try:
        EFS.validate_analytics_evidence(doc)
    except EFS.ExperimentalStackError:
        return
    raise AssertionError("an accuracy claim was accepted")


def test_42_layers_validated_cannot_be_non_empty():
    doc = _fixture_evidence()
    doc["evidence_summary"]["layers_validated"] = ["rally_segmentation"]
    try:
        EFS.validate_analytics_evidence(doc)
    except EFS.ExperimentalStackError:
        return
    raise AssertionError("a validated layer list was accepted")


def test_43_empty_provenance_is_refused():
    # REGRESSION: found by the failure-injection probe, which passed an empty provenance
    # block and was accepted. An artefact nobody can trace is a claim, not evidence.
    try:
        EFS.build_analytics_evidence("v", EFS.MODE_EXPERIMENTAL, {}, [], [], {})
    except EFS.ExperimentalStackError as exc:
        assert "provenance" in str(exc)
        return
    raise AssertionError("empty provenance was accepted")


def test_44_incomplete_provenance_is_refused():
    for prov in ({"config_digest": "d"}, {"checkpoint_hashes": {}, "model_versions": {}},
                 {"config_digest": "", "checkpoint_hashes": {}, "model_versions": {}}):
        try:
            EFS.build_analytics_evidence("v", EFS.MODE_EXPERIMENTAL, {}, [], [], prov)
        except EFS.ExperimentalStackError:
            continue
        raise AssertionError(f"provenance {prov} was accepted")


def test_45_unknown_component_status_is_refused():
    doc = _fixture_evidence()
    doc["components"]["rally_segmentation"]["evidence_status"] = "PROBABLY_FINE"
    try:
        EFS.validate_analytics_evidence(doc)
    except EFS.ExperimentalStackError:
        return
    raise AssertionError("an unknown component status was accepted")


# ============================================================ 7. record namespace
def test_46_experimental_records_validate_through_the_frame_schema():
    from src.components import rally_segmentation as RS
    diag = {k: S.STATUS_OK for k in ("court_status", "player_status", "racket_status",
                                     "shuttle_status")}
    rec = S.make_frame_record(
        video_id="v1", frame_index=0, timestamp_seconds=0.0,
        court=S.make_court(False, reason_invalid="test"), players=[], rackets=[],
        shuttle=None, diagnostics=diag)
    rec[EFS.EXPERIMENTAL_NAMESPACE] = {"rally": RS.empty_record()}
    S.validate(rec)


def test_47_a_forged_experimental_record_is_refused_by_the_same_validator():
    from src.components import rally_segmentation as RS
    diag = {k: S.STATUS_OK for k in ("court_status", "player_status", "racket_status",
                                     "shuttle_status")}
    rec = S.make_frame_record(
        video_id="v1", frame_index=0, timestamp_seconds=0.0,
        court=S.make_court(False, reason_invalid="test"), players=[], rackets=[],
        shuttle=None, diagnostics=diag)
    node = RS.empty_record()
    node["validation_status"] = "VALIDATED"
    rec[EFS.EXPERIMENTAL_NAMESPACE] = {"rally": node}
    try:
        S.validate(rec)
    except S.SchemaError:
        return
    raise AssertionError("a VALIDATED rally passed in the experimental namespace")


def test_48_the_experimental_namespace_is_absent_in_production():
    diag = {k: S.STATUS_OK for k in ("court_status", "player_status", "racket_status",
                                     "shuttle_status")}
    rec = S.make_frame_record(
        video_id="v1", frame_index=0, timestamp_seconds=0.0,
        court=S.make_court(False, reason_invalid="test"), players=[], rackets=[],
        shuttle=None, diagnostics=diag)
    assert EFS.EXPERIMENTAL_NAMESPACE not in rec
    S.validate(rec)


def test_48b_attribution_does_not_enter_the_production_players_array():
    """
    REGRESSION, found by the ARM rather than by review.

    `player_racket_attribution` publishes a record PER PLAYER, so attaching it the ordinary
    way adds a key inside the production `players[]` objects. That is a mutation of an
    existing production field, not an additive namespace, and the ARM caught it: 478 of 480
    frames differed while player ids and detector outputs were both unchanged.
    """
    import inspect
    from src.unified_pipeline import UnifiedPerceptionPipeline as U
    src = inspect.getsource(U._process_one)
    # the experimental branch builds players WITHOUT the attribution argument
    assert "if self.experimental and self.attribution is not None:" in src
    assert "experimental_attribution" in src
    # and the record is published into the namespace instead
    assert 'self._experimental_ns(rec)["player_racket_attribution"]' in src
    # the production branch still attaches it, unchanged
    assert "attrib[i])" in src
    i_branch = src.index("if self.experimental and self.attribution is not None:")
    i_ns = src.index('self._experimental_ns(rec)["player_racket_attribution"]')
    assert i_branch < i_ns


def test_48c_the_namespace_carries_the_track_id_for_alignment():
    import inspect
    from src.unified_pipeline import UnifiedPerceptionPipeline as U
    src = inspect.getsource(U._process_one)
    # alignment to `players` is explicit, not positional-only
    assert '"local_track_id": int(t.track_id)' in src


# ============================================================ 8. immutability
def test_49_detector_thresholds_are_untouched():
    from src.config_validation import PRODUCTION_DEFAULTS, resolve_all
    assert PRODUCTION_DEFAULTS["shuttle"] == 0.55
    out = resolve_all({"shuttle": {"enabled": True}, "racket": {"enabled": True}})
    assert out["shuttle"]["threshold"] == 0.55


def test_50_expansion_does_not_mutate_the_input_config():
    cfg = base_cfg()
    before = json.dumps(cfg, sort_keys=True, default=str)
    EFS.expand_experimental_config(cfg)
    assert json.dumps(cfg, sort_keys=True, default=str) == before


def test_51_expansion_touches_no_detector_block():
    cfg = base_cfg()
    exp = EFS.expand_experimental_config(cfg)
    for k in ("shuttle", "racket", "court", "players", "pose", "runtime", "detector_overrides"):
        assert json.dumps(exp.get(k), sort_keys=True, default=str) == \
            json.dumps(cfg.get(k), sort_keys=True, default=str), k


def test_52_no_override_flag_exists_in_the_experimental_config_block():
    src = open(os.path.join(HERE, "src", "config_validation.py"), encoding="utf-8").read()
    block = src[src.index("EXPERIMENTAL_FULL_STACK_DEFAULTS"):]
    for word in ("force", "override", "bypass", "promote_anyway", "skip_validation"):
        assert f'"{word}"' not in block, f"a {word} flag exists in the experimental config"


def test_53_refusal_vocabulary_lives_with_the_contract():
    from src.config_validation import _efs_refused_keys
    assert _efs_refused_keys() is EFS.REFUSED_CONFIG_KEYS


# ============================================================ 9. determinism
def test_54_expansion_is_deterministic():
    a = json.dumps(EFS.expand_experimental_config(base_cfg()), sort_keys=True, default=str)
    b = json.dumps(EFS.expand_experimental_config(base_cfg()), sort_keys=True, default=str)
    assert a == b


def test_55_config_digest_is_stable_and_sensitive():
    d1 = EFS.config_digest({"a": 1, "b": 2})
    d2 = EFS.config_digest({"b": 2, "a": 1})
    d3 = EFS.config_digest({"a": 1, "b": 3})
    assert d1 == d2 and d1 != d3


def test_56_analytics_evidence_is_deterministic():
    a = json.dumps(_fixture_evidence(), default=str)
    b = json.dumps(_fixture_evidence(), default=str)
    assert a == b


# ============================================================ 10. the decision itself
def test_57_no_layer_is_promoted_by_running():
    doc = _fixture_evidence()
    assert doc["system_state"]["validated"] is False
    assert doc["evidence_summary"]["layers_validated"] == []
    assert doc["evidence_summary"]["accuracy"] == EFS.NOT_MEASURED
    assert doc["evidence_summary"]["ground_truth_available"] is False


def test_58_ready_for_measurement_is_not_validated_is_not_promoted():
    # The three words are distinct and the artefact never conflates them.
    doc = _fixture_evidence()
    blob = json.dumps(doc)
    assert '"validated": false' in blob.replace('"validated":false', '"validated": false')
    assert "PROMOTED" not in blob


if __name__ == "__main__":
    from src.tests._runner import main
    main(dict(globals()), "experimental_full_stack")
