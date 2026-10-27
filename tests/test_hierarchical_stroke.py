"""
The hierarchical stroke architecture: schema, adapters, mapping governance, gates.

THE FAILURE THIS SUITE EXISTS TO CATCH
    A dataset vocabulary reaching the dashboard. The flat 12-class checkpoint already did
    this once - `Block` on screen as though it were a production class. The hierarchy makes
    it easier to happen, not harder, because there are now several corpora feeding one
    taxonomy. So the canonical layer refuses, and these tests drive the refusal.

WHY SO MANY TESTS ASSERT A REFUSAL
    Every one has a matching test that asserts the ACCEPTANCE path still works. A gate
    that refuses everything is indistinguishable from a broken gate until the day
    something legitimate arrives, and by then the suite has been green for months.
"""
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from src.stroke import canonical_event as CE
from src.stroke import dataset_adapters as DA

_PASSED = []
_FAILED = []


def check(name):
    def wrap(fn):
        try:
            fn()
            _PASSED.append(name)
        except AssertionError as exc:
            _FAILED.append(f"  FAIL  {name}: {exc}")
        except Exception as exc:                                  # noqa: BLE001
            _FAILED.append(f"  FAIL  {name}: {type(exc).__name__}: {exc}")
        return fn
    return wrap


def _raises(fn, fragment=""):
    try:
        fn()
    except CE.CanonicalEventError as error:
        assert fragment.lower() in str(error).lower(), (fragment, str(error))
        return
    raise AssertionError("expected CanonicalEventError, none raised")


def _event(**over):
    base = dict(event_id="e1", match_id="m1", video_id="v1", frame_start=85,
                contact_frame=100, frame_end=115, timestamp=3.33, player_id="PLAYER_01",
                player_role="server", court_position=None, stroke_family=CE.NON_SERVE,
                stroke_class="Smash", confidence=0.9, model_version="test/1",
                source_dataset="BFMD", provenance_status="PREDICTED")
    base.update(over)
    return base


# ------------------------------------------------------------ 1-4 canonical schema
@check("test_01_a_canonical_event_carries_every_required_field")
def _t01():
    event = CE.canonical_event(**_event())
    for field in CE.REQUIRED_FIELDS:
        assert field in event, field
    assert event["schema_version"] == CE.SCHEMA_VERSION
    assert CE.is_production_safe(event)


@check("test_02_legacy_labels_are_refused_by_the_canonical_layer")
def _t02():
    for legacy in ("block", "Block", "press", "Push", "net_kill", "serve",
                   "Serve (undifferentiated)", "legacy_serve", "smash_v2"):
        _raises(lambda l=legacy: CE.canonical_event(**_event(stroke_class=l)),
                "may not reach the canonical event layer")


@check("test_03_the_hierarchy_may_not_contradict_itself")
def _t03():
    _raises(lambda: CE.canonical_event(**_event(stroke_class="High Serve",
                                                stroke_family=CE.NON_SERVE)),
            "is a serve class but stroke_family")
    _raises(lambda: CE.canonical_event(**_event(stroke_class="Smash",
                                                stroke_family=CE.SERVE)),
            "is a non-serve class but stroke_family")
    # and the correct pairings are accepted
    CE.canonical_event(**_event(stroke_class="High Serve", stroke_family=CE.SERVE))
    CE.canonical_event(**_event(stroke_class="Smash", stroke_family=CE.NON_SERVE))


@check("test_04_an_uncertain_event_must_name_the_stage_that_declined")
def _t04():
    _raises(lambda: CE.canonical_event(**_event(stroke_class=None)),
            "must name the stage that declined")
    for state in CE.UNCERTAIN_STATES:
        event = CE.canonical_event(**_event(stroke_class=None, stroke_family=None,
                                            uncertain_state=state))
        assert event["stroke_class"] is None
        assert "Unknown" in CE.display_class(event) or "uncertain" in \
            CE.display_class(event).lower()
    # a produced class with an uncertainty flag is a contradiction
    _raises(lambda: CE.canonical_event(**_event(uncertain_state=CE.UNCERTAIN_FAMILY)),
            "was produced but uncertain_state")


@check("test_05_the_frame_window_must_be_ordered")
def _t05():
    _raises(lambda: CE.canonical_event(**_event(frame_start=120)), "not ordered")
    _raises(lambda: CE.canonical_event(**_event(frame_end=50)), "not ordered")


# ------------------------------------------------------------ 6-9 mapping governance
@check("test_06_only_direct_and_approved_mappings_may_train")
def _t06():
    assert DA.TRAINABLE_MAPPING_STATES == ("DIRECT", "APPROVED"), \
        DA.TRAINABLE_MAPPING_STATES
    for banned in ("CANDIDATE", "AMBIGUOUS", "REJECTED", "UNMAPPED"):
        assert banned not in DA.TRAINABLE_MAPPING_STATES, banned


@check("test_07_the_serve_conversions_are_never_automatic")
def _t07():
    mappings = DA.load_mappings()
    bfmd_serve = mappings["BFMD"]["serve"]
    assert bfmd_serve["mapping_status"] == "AMBIGUOUS", bfmd_serve
    assert bfmd_serve["mapping_status"] not in DA.TRAINABLE_MAPPING_STATES

    for label in ("發長球", "發短球"):
        row = mappings["ShuttleSet22"][label]
        assert row["mapping_status"] == "CANDIDATE", row
        assert row["approved_by"] is None, row
        assert row["mapping_status"] not in DA.TRAINABLE_MAPPING_STATES


@check("test_08_off_taxonomy_labels_are_rejected_not_remapped")
def _t08():
    mappings = DA.load_mappings()["BFMD"]
    for label in ("block", "net_kill", "press", "push"):
        row = mappings[label]
        assert row["mapping_status"] == "REJECTED", row
        assert row["target_label"] is None, (
            "%s was given a canonical target; off-taxonomy labels must map to nothing"
            % label)


@check("test_09_the_six_non_serve_classes_map_directly")
def _t09():
    """The acceptance path: without this the suite only proves refusals."""
    mappings = DA.load_mappings()["BFMD"]
    expected = {"smash": "Smash", "drop": "Drop", "clear": "Clear", "drive": "Drive",
                "lift": "Lift", "net_shot": "Net Shot"}
    for source, target in expected.items():
        row = mappings[source]
        assert row["mapping_status"] == "DIRECT", row
        assert row["target_label"] == target, row


# ------------------------------------------------------------ 10-13 adapters
@check("test_10_an_adapter_never_invents_a_mapping")
def _t10():
    adapter = DA.BFMDAdapter()
    seen = {}
    for example in adapter.examples():
        seen.setdefault(example["source_label"], example["mapping_status"])
    assert seen.get("serve") == "AMBIGUOUS", seen
    assert seen.get("block") == "REJECTED", seen
    assert seen.get("smash") == "DIRECT", seen


@check("test_11_the_license_gate_refuses_independently_of_the_mapping")
def _t11():
    """
    BFMD has 8,791 DIRECT examples with media and windows - and all are refused, on
    licence alone. That combination is the point: the eligibility filter is a conjunction
    of independent gates, not one gate wearing four names.
    """
    adapter = DA.BFMDAdapter()
    direct_with_media = [e for e in adapter.examples()
                         if e["mapping_status"] == "DIRECT"
                         and e["media_available"]
                         and e["temporal_window_constructible"]]
    assert direct_with_media, "expected DIRECT BFMD examples with media"
    for example in direct_with_media[:50]:
        assert example.training_eligible is False
        assert "license=RESTRICTED" in example.refusal_reasons(), \
            example.refusal_reasons()


@check("test_12_an_approved_license_does_not_rescue_missing_media")
def _t12():
    """ShuttleSet22 is MIT-APPROVED and still refused, because it has no video."""
    adapter = DA.ShuttleSet22Adapter()
    assert adapter.license_status == DA.LICENSE_APPROVED
    checked = 0
    for example in adapter.examples():
        assert example.training_eligible is False
        assert "no media" in example.refusal_reasons()
        checked += 1
        if checked >= 50:
            break
    assert checked, "adapter produced no examples"


@check("test_13_adapters_do_not_merge_corpora")
def _t13():
    source = io.open(os.path.join(HERE, "src", "stroke", "dataset_adapters.py"),
                     encoding="utf-8").read()
    assert "def eligible_examples" in source
    # each adapter reports its own dataset name on every example
    for name, cls in DA.ADAPTERS.items():
        adapter = cls()
        for index, example in enumerate(adapter.examples()):
            assert example["dataset_name"] == name, example
            if index > 20:
                break


# ------------------------------------------------------------ 14-16 provenance/splits
@check("test_14_every_example_retains_its_provenance")
def _t14():
    for cls in DA.ADAPTERS.values():
        adapter = cls()
        for index, example in enumerate(adapter.examples()):
            for field in ("dataset_name", "dataset_version", "source_id", "match_id",
                          "event_id", "source_label", "mapping_status",
                          "license_status", "provenance_status"):
                assert field in example, (cls.__name__, field)
            if index > 20:
                break


@check("test_15_match_level_split_integrity_is_still_asserted")
def _t15():
    path = os.path.join(HERE, "reports", "stroke_split_integrity.json")
    if not os.path.exists(path):
        return
    split = json.load(io.open(path, encoding="utf-8"))
    assert split["split_unit"] == "MATCH"
    assert split["SPLIT_INTEGRITY"] == "ESTABLISHED"
    for pair, shared in split["overlaps"].items():
        assert not shared, (pair, shared)


@check("test_16_player_overlap_is_reported_not_assumed_away")
def _t16():
    """
    Match-level splitting does NOT give player independence here, and the architecture
    must say so rather than let a reader infer it. 9 players across 12 matches, one of
    them in 7 of them.
    """
    path = os.path.join(HERE, "reports", "hierarchical_data_mapping.json")
    if not os.path.exists(path):
        return
    doc = json.load(io.open(path, encoding="utf-8"))
    overlap = doc.get("player_overlap") or {}
    assert overlap.get("players_in_multiple_matches", 0) > 0
    assert overlap.get("player_independent_split_supported") is False, overlap
    assert overlap.get("claim_rule"), "the report must state what may not be claimed"


# ------------------------------------------------------------ 17-20 hierarchy + manifest
@check("test_17_the_family_question_needs_no_serve_subtype_evidence")
def _t17():
    doc = json.load(io.open(os.path.join(HERE, "config",
                                         "stroke_taxonomy_mapping.json"),
                            encoding="utf-8"))
    family = doc["family_mapping"]
    assert set(family["SERVE"]["BFMD"]) == {"serve", "flick_serve"}, family
    assert family["SERVE"]["count"] == 918
    assert family["NON_SERVE"]["count"] == 10383
    assert "off_taxonomy_note" in family["NON_SERVE"]


@check("test_18_uncertainty_is_representable_at_every_stage")
def _t18():
    assert set(CE.UNCERTAIN_STATES) == {
        CE.UNCERTAIN_FAMILY, CE.UNCERTAIN_SERVE_SUBTYPE, CE.UNCERTAIN_NON_SERVE}
    for state in CE.UNCERTAIN_STATES:
        event = CE.canonical_event(**_event(stroke_class=None, stroke_family=None,
                                            uncertain_state=state))
        assert CE.is_production_safe(event)


@check("test_19_the_hierarchical_manifest_claims_no_untrained_model")
def _t19():
    path = os.path.join(HERE, "production_hierarchical_model_manifest.json")
    if not os.path.exists(path):
        return
    manifest = json.load(io.open(path, encoding="utf-8"))
    for key in ("family_model", "serve_model", "nonserve_model"):
        model = manifest[key]
        assert model["checkpoint"] is None, (key, model)
        assert model["sha256"] is None, key
        assert model["metrics"] in (None, {}, "NOT_ESTABLISHED"), key
    assert manifest["status"] != "READY_FOR_TRAINING" or \
        manifest.get("evidence_complete") is True


@check("test_20_the_canonical_taxonomy_is_unchanged_by_this_redesign")
def _t20():
    production = json.load(io.open(os.path.join(HERE, "config",
                                                "stroke_taxonomy.production.json"),
                                   encoding="utf-8"))
    names = [c["display"] for c in production["classes"]]
    assert names == list(CE.CANONICAL_CLASSES), (names, CE.CANONICAL_CLASSES)
    mapping = json.load(io.open(os.path.join(HERE, "config",
                                             "stroke_taxonomy_mapping.json"),
                                encoding="utf-8"))
    assert mapping["canonical_taxonomy"] == list(CE.CANONICAL_CLASSES)


if __name__ == "__main__":
    for line in _FAILED:
        print(line)
    print(f"\n{len(_PASSED)} passed, {len(_FAILED)} failed")
    print("NOTE: this runner has no skip state; a skipped count cannot be measured.")
