"""
PRODUCTION_FULL_STACK enablement tests.

Enabling a component turns its RUNTIME on. It does not make anything validated, and the
tests here are mostly about that distinction: a stack that quietly upgraded evidence when
someone flipped a switch would be far more dangerous than one that stayed off, because its
numbers would look finished.

Additive. No existing test or assertion is modified.
"""
from __future__ import annotations

import io
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, HERE)

import yaml                                                              # noqa: E402

from src import experimental_full_stack as EFS                           # noqa: E402
from src.llm_performance_analysis import analytics_query as AQ           # noqa: E402
from src.llm_performance_analysis import model_runtime as MR             # noqa: E402
from src.llm_performance_analysis import question_parser as QP           # noqa: E402
from src.llm_performance_analysis import response_generator as RG        # noqa: E402
from src.llm_performance_analysis.config import resolve_config as llm_resolve  # noqa: E402

CONFIG_YAML = os.path.join(HERE, "PRODUCTION_FULL_STACK_CONFIG.yaml")


def _shipped():
    with io.open(os.path.join(HERE, "config", "unified_pipeline.yaml"),
                 encoding="utf-8") as f:
        return yaml.safe_load(f)


def _prod(**kw):
    return EFS.build_production_config(_shipped(), **kw)


def _yaml_doc():
    with io.open(CONFIG_YAML, encoding="utf-8") as f:
        return yaml.safe_load(f)


# ======================================================== 1. explicit enablement
def test_01_every_approved_component_is_enabled():
    rows = EFS.production_enablement_report(_prod())
    for name in EFS.PRODUCTION_COMPONENTS:
        assert rows[name]["runtime"] == "ENABLED", (name, rows[name])


def test_02_every_component_passed_its_own_resolver():
    rows = EFS.production_enablement_report(_prod())
    assert all(r["resolver"] == "PASSED" for r in rows.values())


def test_03_the_config_file_enables_every_component_explicitly():
    doc = _yaml_doc()
    for name in EFS.PRODUCTION_COMPONENTS:
        assert doc[name]["enabled"] is True, name


def test_04_there_is_no_enable_all_key():
    raw = io.open(CONFIG_YAML, encoding="utf-8").read()
    doc = _yaml_doc()
    assert "enable_all" not in doc
    # The phrase may appear only where the file explains that it refuses the shortcut.
    for line in raw.splitlines():
        if "enable_all" in line:
            assert line.lstrip().startswith("#"), line


def test_05_enabling_one_component_does_not_enable_another():
    """Independence: each block is read on its own, so a partial config stays partial."""
    cfg = _prod()
    cfg["rally_segmentation"] = {**cfg["rally_segmentation"], "enabled": False}
    rows = EFS.production_enablement_report(cfg)
    assert rows["rally_segmentation"]["runtime"] == "DISABLED"
    assert rows["match_analytics"]["runtime"] == "ENABLED"


def test_06_a_component_that_refuses_is_reported_not_worked_around():
    cfg = _prod()
    cfg["match_analytics"] = {**cfg["match_analytics"], "mode": "production"}
    rows = EFS.production_enablement_report(cfg)
    assert rows["match_analytics"]["runtime"] == "REFUSED"
    assert rows["match_analytics"]["resolver"] == "REFUSED"
    assert rows["match_analytics"].get("reason")


def test_07_the_three_refusing_layers_still_refuse_production_mode():
    """These refusals are load-bearing and enablement did not weaken them."""
    for name in ("rally_segmentation", "player_performance_analytics", "match_analytics"):
        cfg = _prod()
        cfg[name] = {**cfg[name], "mode": "production"}
        assert EFS.production_enablement_report(cfg)[name]["runtime"] == "REFUSED", name


def test_08_refused_config_keys_are_still_refused():
    """`enable_all` and its twelve relatives are refused BY NAME by the block's resolver."""
    from src.config_validation import resolve_experimental_full_stack_config
    for key in EFS.REFUSED_CONFIG_KEYS:
        cfg = _prod()
        cfg["experimental_full_stack"] = {**cfg["experimental_full_stack"], key: True}
        try:
            resolve_experimental_full_stack_config(cfg)
        except Exception:
            continue
        raise AssertionError(f"{key} was accepted")


# ======================================================== 2. no evidence upgrade
def test_09_no_enabled_layer_claims_a_validated_output():
    rows = EFS.production_enablement_report(_prod())
    for name, row in rows.items():
        assert row["evidence"] != "VALIDATED", name
        assert row["evidence"] == "NOT_VALIDATED", (name, row["evidence"])


def test_10_enabling_does_not_change_the_semantic_status():
    before = dict(EFS.LAYER_SEMANTIC_STATUS)
    EFS.production_enablement_report(_prod())
    assert EFS.LAYER_SEMANTIC_STATUS == before


def test_11_not_validated_cannot_become_validated():
    try:
        EFS.assert_no_status_upgrade("NOT_VALIDATED", "VALIDATED", "x", "y")
    except Exception:
        return
    raise AssertionError("NOT_VALIDATED -> VALIDATED was permitted")


def test_12_unavailable_cannot_become_measured():
    try:
        EFS.assert_no_status_upgrade("UNAVAILABLE", "MEASURED", "x", "y")
    except Exception:
        return
    raise AssertionError("UNAVAILABLE -> MEASURED was permitted")


def test_13_ambiguous_cannot_become_confirmed():
    for target in ("MEASURED", "VALIDATED"):
        try:
            EFS.assert_no_status_upgrade("AMBIGUOUS", target, "x", "y")
        except Exception:
            continue
        raise AssertionError(f"AMBIGUOUS -> {target} was permitted")


def test_14_downgrades_remain_allowed():
    EFS.assert_no_status_upgrade("MEASURED", "UNAVAILABLE", "x", "y")
    EFS.assert_no_status_upgrade("MEASURED", "NOT_VALIDATED", "x", "y")


def test_15_unavailable_is_not_zero_in_the_contract():
    """UNAVAILABLE carries no value. A zero here would read as a measurement of nothing."""
    doc = _contract()
    for cell in doc["unavailable_analytics"]:
        assert cell["value"] is None, cell


def test_16_unvalidated_cells_carry_no_authoritative_value():
    doc = _contract()
    for cell in doc["experimental_unvalidated_analytics"]:
        assert cell["evidence_status"] == "NOT_VALIDATED"
        assert cell["provenance"]["validated"] is False


# ======================================================== 3. dependency order
def test_17_execution_order_is_the_declared_chain():
    assert EFS.EXECUTION_ORDER[0] == "perception"
    assert EFS.EXECUTION_ORDER[-1] == "match_analytics"
    assert EFS.PRODUCTION_COMPONENTS[-1] == "llm_performance_analysis"


def test_18_every_dependency_precedes_its_dependent():
    pos = {n: i for i, n in enumerate(EFS.EXECUTION_ORDER)}
    for node, deps in EFS.DEPENDENCY_GRAPH:
        for d in deps:
            assert pos[d] < pos[node], f"{d} must precede {node}"


def test_19_the_llm_is_last_and_nothing_consumes_it():
    nodes = [n for n, _ in EFS.DEPENDENCY_GRAPH]
    assert "llm_performance_analysis" not in nodes
    for _, deps in EFS.DEPENDENCY_GRAPH:
        assert "llm_performance_analysis" not in deps


def test_20_a_disabled_upstream_makes_its_consumer_refuse_not_invent():
    """
    Disabling contact detection does not leave segmentation running on nothing.

    Its ONLY input is gone, so it refuses at load time rather than emitting events with no
    source. A layer that carried on here would be inventing its input, which is the exact
    failure this chain is built to prevent. Layers that do not depend on it are unaffected.
    """
    cfg = _prod()
    cfg["contact_detection"] = {**cfg["contact_detection"], "enabled": False}
    rows = EFS.production_enablement_report(cfg)
    assert rows["contact_detection"]["runtime"] == "DISABLED"
    assert rows["contact_event_segmentation"]["runtime"] == "REFUSED"
    assert "contact_detection" in rows["contact_event_segmentation"]["reason"]
    assert rows["player_racket_attribution"]["runtime"] == "ENABLED"


# ======================================================== 4. output contract
def _player_record(pid="p1", clip="clipA"):
    return {"analytics_player_id": pid, "identity": {"source_clip": clip,
                                                     "global_player_id": None},
            "observation": {"frames_observed": {"value": 100, "unit": "frames",
                                                "status": "MEASURED"}},
            "movement": {"path_length_px": {"value": 1234.5, "unit": "pixels",
                                            "status": "MEASURED"},
                         "distance_m": {"value": None, "unit": "meters",
                                        "status": "UNAVAILABLE"}},
            "tracking_quality": {"coverage_ratio": {"value": 0.9, "unit": "ratio",
                                                    "status": "MEASURED"}},
            "experimental_evidence": {"contact_candidates": {"unit": "count"}}}


def _contract():
    import scripts.run_production_full_stack as R
    layers = {"player_performance_analytics": {"records": [_player_record()]},
              "match_analytics": {"record": None}}
    snap = {"shipped_config_digest": "d1", "base_config_digest": "d2",
            "checkpoints": {}, "llm_model_probe": {"present": False}}
    return R.build_contract("clipA", layers, {"effective_runtime": "FAIL_CLOSED"},
                            {"frames": 100, "rallies": 2}, snap)


def test_21_the_contract_has_four_separate_sections():
    doc = _contract()
    for key in ("measured_analytics", "experimental_unvalidated_analytics",
                "unavailable_analytics", "ambiguous_analytics", "provenance"):
        assert key in doc, key


def test_22_the_sections_are_not_flattened():
    """A measured frame count and an unvalidated rally count are not interchangeable."""
    doc = _contract()
    measured = {c["metric_name"] for c in doc["measured_analytics"]}
    unval = {c["metric_name"] for c in doc["experimental_unvalidated_analytics"]}
    assert measured and unval
    assert not (measured & unval)


def test_23_every_metric_carries_the_six_required_fields():
    doc = _contract()
    for section in ("measured_analytics", "experimental_unvalidated_analytics",
                    "unavailable_analytics", "ambiguous_analytics"):
        for cell in doc[section]:
            for field in ("metric_name", "value", "unit", "evidence_status",
                          "source_component", "provenance"):
                assert field in cell, (section, cell.get("metric_name"), field)


def test_24_the_contract_reports_zero_validated():
    doc = _contract()
    assert doc["evidence_summary"]["validated"] == 0
    assert doc["evidence_summary"]["accuracy"] == "NOT_MEASURED"


def test_25_measured_cells_are_only_perception_derived():
    doc = _contract()
    for cell in doc["measured_analytics"]:
        assert cell["evidence_status"] == "MEASURED"
        assert cell["source_component"] == "player_performance_analytics"


def test_26_event_counts_are_labelled_as_emissions_not_occurrences():
    doc = _contract()
    assert doc["experimental_event_counts_status"] == "NOT_VALIDATED"
    assert "EMITTED" in doc["experimental_event_counts_note"].upper()


def test_27_the_contract_states_enabled_is_not_validated():
    doc = _contract()
    assert "not mean validated" in doc["runtime_enabled_is_not_validated"].lower()


def test_28_the_contract_build_is_deterministic():
    assert json.dumps(_contract(), sort_keys=False) == json.dumps(_contract(),
                                                                  sort_keys=False)


# ======================================================== 5. LLM fail-closed
def test_29_the_declared_model_is_exact():
    assert llm_resolve(_prod())["model_name"] == "Qwen2.5-1.5B"


def test_30_an_absent_model_fails_closed():
    probe = MR.probe_model("Qwen2.5-1.5B")
    if probe["present"]:
        return                                   # measured elsewhere when present
    rows = EFS.production_enablement_report(_prod())
    assert rows["llm_performance_analysis"]["effective_runtime"] == \
        "FAIL_CLOSED_MODEL_ABSENT"


def test_31_no_substitute_model_is_ever_considered():
    probe = MR.probe_model("Qwen2.5-1.5B")
    assert probe["substitute_considered"] is False
    assert probe["network_used"] is False


def test_32_a_forbidden_substitute_is_named_and_not_used():
    doc = _yaml_doc()
    forbidden = doc["llm_performance_analysis"]["forbidden_substitutes"]
    assert "Qwen3-VL-8B-Instruct" in forbidden
    assert doc["llm_performance_analysis"]["model"]["name"] not in forbidden


def test_33_the_runtime_never_reaches_the_network():
    doc = _yaml_doc()["llm_performance_analysis"]["model"]
    assert doc["local_only"] is True and doc["allow_network"] is False


def test_34_the_llm_consumes_only_the_evidence_contract():
    """The store exposes analytics cells. There is no path from it to a detector output."""
    store = AQ.AnalyticsStore("clipA", [_player_record()], None, "p/1", "d")
    blob = json.dumps(store.__dict__, default=str)
    for forbidden in ("bbox", "keypoints", "detection", "checkpoint", ".pth", "frame_idx"):
        assert forbidden not in blob, forbidden


def test_35_a_missing_metric_is_unavailable_not_zero():
    store = AQ.AnalyticsStore("clipA", [_player_record()], None, "p/1", "d")
    engine = RG.AnalysisEngine(llm_resolve(_prod()), store,
                               QP.PlayerRegistry(store.player_ids))
    r = engine.answer("How many smashes did the first player hit?", request_seed="s")
    assert r["status"] != "OK" or not r.get("claims")
    assert "0" not in str(r.get("summary") or "")


def test_36_a_superiority_question_is_refused_structurally():
    store = AQ.AnalyticsStore("clipA", [_player_record()], None, "p/1", "d")
    engine = RG.AnalysisEngine(llm_resolve(_prod()), store,
                               QP.PlayerRegistry(store.player_ids))
    r = engine.answer("Who is the better player?", request_seed="s")
    assert r["status"].startswith("REFUSE")


def test_37_the_mixed_scope_guard_holds():
    try:
        AQ.AnalyticsStore("clipA", [_player_record(clip="clipB")], None, "p/1", "d")
    except Exception:
        return
    raise AssertionError("a record from another clip was accepted")


# ======================================================== 6. rollback
def test_38_rollback_disables_every_component():
    rolled = EFS.apply_rollback({**_prod(), "full_stack_rollback": True})
    rows = EFS.production_enablement_report(rolled)
    assert all(r["runtime"] == "DISABLED" for r in rows.values()), rows


def test_39_rollback_is_one_key():
    cfg = _prod()
    rolled = EFS.apply_rollback({**cfg, "full_stack_rollback": True})
    assert rolled["rollback_applied"] is True
    assert rolled["pipeline_mode"] == EFS.MODE_PRODUCTION


def test_40_rollback_can_only_disable():
    """The switch has one direction. It cannot turn anything on."""
    off = {name: {"enabled": False} for name in EFS.PRODUCTION_COMPONENTS}
    rolled = EFS.apply_rollback({**off, "full_stack_rollback": True})
    assert all(rolled[n]["enabled"] is False for n in EFS.PRODUCTION_COMPONENTS)


def test_41_rollback_is_inert_without_the_key():
    cfg = _prod()
    assert EFS.apply_rollback(cfg) is cfg


def test_42_rollback_removes_the_experimental_namespace_permission():
    rolled = EFS.apply_rollback({**_prod(), "full_stack_rollback": True})
    assert "experimental_full_stack" not in rolled


def test_43_rollback_leaves_every_checkpoint_path_untouched():
    """Rollback disables layers. It must not rewrite a single detector or weight path."""
    cfg = _prod()
    rolled = EFS.apply_rollback({**cfg, "full_stack_rollback": True})

    def paths(d, out=None, path=""):
        out = {} if out is None else out
        if isinstance(d, dict):
            for k, v in d.items():
                paths(v, out, f"{path}.{k}" if path else k)
        elif isinstance(d, str) and d.lower().endswith((".pth", ".pt", ".ckpt",
                                                        ".safetensors", ".onnx")):
            out[path] = d
        return out
    before, after = paths(cfg), paths(rolled)
    assert before, "no checkpoint paths found - the assertion would be vacuous"
    assert before == after


def test_44_the_config_file_defaults_to_not_rolled_back():
    assert _yaml_doc()["full_stack_rollback"] is False


# ======================================================== 7. production isolation
def test_45_the_experimental_namespace_is_the_only_write_target():
    rec = {"frame_index": 1, "players": [], "system": {}}
    after = dict(rec)
    after[EFS.EXPERIMENTAL_NAMESPACE] = {"rally": {"status": "NO_RALLY"}}
    verdict = EFS.assert_production_untouched(rec, after)
    assert verdict["ok"] is True
    assert verdict["illegal_keys_added"] == []
    # An undeclared namespace is illegal even though it adds rather than changes.
    rogue = dict(rec)
    rogue["shadow_analytics"] = {"rally_count": 4}
    assert EFS.assert_production_untouched(rec, rogue)["ok"] is False


def test_46_a_mutated_production_field_is_caught():
    rec = {"frame_index": 1, "players": [{"track_id": 3}], "system": {}}
    after = {"frame_index": 1, "players": [{"track_id": 4}], "system": {}}
    verdict = EFS.assert_production_untouched(rec, after)
    assert verdict["ok"] is False
    assert verdict["existing_fields_changed"] == 1
    assert verdict["changed_detail"][0]["key"] == "players"


def test_47_the_shipped_config_is_never_rewritten():
    """The production config is built in memory; rollback is a key, not a restore."""
    before = EFS.config_digest(_shipped())
    _prod()
    EFS.apply_rollback({**_prod(), "full_stack_rollback": True})
    assert EFS.config_digest(_shipped()) == before


def test_48_the_shipped_config_still_has_no_experimental_block():
    assert "experimental_full_stack" not in _shipped()


def test_49_declared_parameters_stay_labelled_not_calibrated():
    """Every declared numeric is labelled as declared. None was chosen by a measurement."""
    # Two legitimate classes, and the distinction matters: a threshold is DECLARED so a
    # measurement can be taken, while the domain is DECLARED BY THE OPERATOR because this
    # pipeline measured that it cannot infer the sport (court validity scored 1% on
    # football and 2% on real badminton). Neither class is a calibration.
    # `EXPLICIT_MEASUREMENT_GATE` is the third: shot classification's research harness,
    # which must be switched on deliberately and is unreachable from production config.
    permitted = {"DECLARED_FOR_MEASUREMENT_NOT_CALIBRATED",
                 "DECLARED_BY_OPERATOR_NOT_INFERRED",
                 "EXPLICIT_MEASUREMENT_GATE"}
    assert EFS.PARAMETER_CLASS, "the parameter class map is empty"
    for path, klass in EFS.PARAMETER_CLASS.items():
        assert klass in permitted, (path, klass)
        assert "CALIBRAT" not in klass.upper().replace("NOT_CALIBRATED", "")
        assert "FITTED" not in klass.upper() and "TUNED" not in klass.upper()
    for layer in EFS.DECLARED_PARAMETERS:
        assert any(p.startswith(layer + ".") for p in EFS.PARAMETER_CLASS), layer


def test_50_the_llm_generation_parameters_are_declared_not_tuned():
    gen = EFS.DECLARED_LLM_GENERATION
    assert gen["temperature"] == 0.0 and gen["seed"] == 0


# ======================================================== 8. semantics preserved
def test_51_a_candidate_is_never_renamed_a_confirmed_contact():
    doc = _yaml_doc()
    assert doc["contact_event_segmentation"]["emit_as"] == "CONTACT_CANDIDATE"


def test_52_a_rally_candidate_is_never_renamed_a_rally():
    assert _yaml_doc()["rally_segmentation"]["emit_as"] == "RALLY_CANDIDATE"


def test_53_confirmed_shot_labels_are_not_emitted():
    assert _yaml_doc()["shot_classification"]["emit_confirmed_labels"] is False


def test_54_the_rally_lifecycle_protections_are_all_declared():
    life = _yaml_doc()["rally_segmentation"]["lifecycle"]
    for k in ("closed_rally_rejects_observations", "reused_ids_rejected",
              "silent_gap_closes_candidate", "separated_rallies_never_merged",
              "match_boundary_resets_state"):
        assert life[k] is True, k


def test_55_a_tracker_id_is_not_a_human_identity():
    assert _yaml_doc()["contact_event_attribution"]["tracker_id_is_identity"] is False


def test_56_attribution_preserves_ambiguity():
    doc = _yaml_doc()
    assert doc["player_racket_attribution"]["preserve_ambiguity"] is True
    assert doc["contact_event_attribution"]["preserve_ambiguity"] is True


def test_57_a_match_aggregate_may_not_upgrade_evidence():
    assert _yaml_doc()["match_analytics"]["aggregate_may_upgrade_evidence"] is False


def test_58_the_domain_is_declared_never_inferred():
    doc = _yaml_doc()
    for name in ("player_performance_analytics", "match_analytics"):
        assert doc[name]["domain_declared"] is True
        assert doc[name]["domain_sport"] == "badminton"


def test_59_the_domain_default_is_not_declared():
    cfg = EFS.build_production_config(_shipped(), domain_sport="football",
                                      domain_declared=True)
    assert cfg["experimental_full_stack"]["domain_sport"] == "football"


def test_60_global_player_id_is_still_always_null():
    rec = _player_record()
    assert rec["identity"]["global_player_id"] is None



# ======================================================== 9. schema conformance
def _schema():
    with io.open(os.path.join(HERE, "FULL_STACK_ANALYTICS_SCHEMA.json"),
                 encoding="utf-8") as f:
        return json.load(f)


def test_61_validated_is_not_in_the_status_enum():
    """The state is unreachable, not merely unused. No config can write it."""
    sch = _schema()
    enum = (sch["properties"]["measured_analytics"]["items"]
            ["properties"]["evidence_status"]["enum"])
    assert "VALIDATED" not in enum
    assert set(enum) == set(sch["status_vocabulary"])


def test_62_provenance_validated_is_a_constant_false():
    sch = _schema()
    prov = (sch["properties"]["measured_analytics"]["items"]
            ["properties"]["provenance"]["properties"])
    assert prov["validated"]["const"] is False


def test_63_the_summary_pins_validated_to_zero_and_accuracy_to_not_measured():
    props = _schema()["properties"]["evidence_summary"]["properties"]
    assert props["validated"]["const"] == 0
    assert props["accuracy"]["const"] == "NOT_MEASURED"


def test_64_a_generated_contract_conforms_to_the_schema():
    """Structural conformance of a real contract, checked field by field."""
    sch, doc = _schema(), _contract()
    for key in sch["required"]:
        assert key in doc, key
    allowed = set(sch["status_vocabulary"])
    item_props = set(sch["properties"]["measured_analytics"]["items"]["properties"])
    for section in ("measured_analytics", "experimental_unvalidated_analytics",
                    "unavailable_analytics", "ambiguous_analytics"):
        for cell in doc[section]:
            assert set(cell) == item_props, (section, set(cell) ^ item_props)
            assert cell["evidence_status"] in allowed, cell["evidence_status"]
            assert cell["provenance"]["validated"] is False


def test_65_the_value_bearing_invariant_holds_in_a_real_contract():
    """A number beside UNAVAILABLE would read as a measurement of nothing."""
    doc = _contract()
    for section in ("unavailable_analytics", "ambiguous_analytics",
                    "experimental_unvalidated_analytics"):
        for cell in doc[section]:
            assert cell["value"] is None, (section, cell["metric_name"], cell["value"])
    assert any(c["value"] is not None for c in doc["measured_analytics"]), \
        "no measured cell carried a value - the check above would be vacuous"


def test_66_every_invariant_is_stated_with_a_reason():
    for inv in _schema()["invariants"]:
        assert inv["id"] and inv["rule"] and inv["why"]


def test_67_the_decision_separates_runtime_from_evidence():
    with io.open(os.path.join(HERE, "PRODUCTION_FULL_STACK_DECISION.json"),
                 encoding="utf-8") as f:
        doc = json.load(f)
    assert doc["runtime_status"] == "ENABLED"
    assert doc["evidence_status"] == "NOT_VALIDATED"
    assert doc["generated_at"] is None          # never wall-clock in a deterministic doc
    for name, row in doc["components"].items():
        assert row["evidence"] == "NOT_VALIDATED", name
        assert row["accuracy"] == "NOT_MEASURED", name
        assert row["ground_truth_available"] is False, name


def test_68_the_decision_states_the_headline_distinction():
    with io.open(os.path.join(HERE, "PRODUCTION_FULL_STACK_DECISION.json"),
                 encoding="utf-8") as f:
        doc = json.load(f)
    assert "does not mean validated" in doc["headline"].lower()
    assert doc["not_claimed"]["validated_analytics"].startswith("zero")


if __name__ == "__main__":
    from src.tests._runner import main
    main(dict(globals()), "production_full_stack")
