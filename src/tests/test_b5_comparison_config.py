"""
The B-5 comparison configuration: loads, matches the official protocol, changes nothing.

WHAT THIS GUARDS
    A controlled comparison is only controlled if every field except the one under test
    is identical. These tests diff the comparison config against the official one field
    by field and require the difference set to be exactly the feature-set fields. A drift
    in the seed or the grouping would otherwise be reported as a feature-strategy effect.

AND WHAT IT MUST NOT DO
    Loading or validating this config must leave the official strategy record untouched.
    test_07 hashes it either side to prove that, rather than trusting that nothing wrote
    to it.
"""
import hashlib
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from src.features import shuttleset22_adapter as adapter
from src.governance import comparison_scope as scope
from src.governance import phase1_gate as gate

_PASSED = []
_FAILED = []

OFFICIAL_CONFIG = os.path.join(HERE, "configs", "shuttleset22_baseline.yaml")
B5_CONFIG = os.path.join(HERE, "configs", "shuttleset22_b5_comparison.yaml")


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


def _load(path):
    import yaml
    with io.open(path, encoding="utf-8") as handle:
        return yaml.safe_load(handle)


@check("test_01_the_comparison_config_loads")
def _t01():
    config = _load(B5_CONFIG)
    assert config["experiment"]["feature_set"] == "OPTION_B_5_FEATURE"
    assert config["experiment"]["seed"] == 20260916
    for section in ("experiment", "comparison", "data", "split", "labels", "model",
                    "audits", "output"):
        assert section in config, section


@check("test_02_only_the_feature_set_differs_from_the_official_config")
def _t02():
    """
    The field-by-field diff. Anything beyond the feature-set fields and the identifying
    name would make the two runs incomparable.
    """
    official, b5 = _load(OFFICIAL_CONFIG), _load(B5_CONFIG)

    def flatten(node, prefix=""):
        out = {}
        for key, value in node.items():
            path = f"{prefix}.{key}" if prefix else key
            if isinstance(value, dict):
                out.update(flatten(value, path))
            else:
                out[path] = value
        return out

    a, b = flatten(official), flatten(b5)
    allowed = {"experiment.name", "experiment.feature_set",
               "experiment.feature_schema_version"}
    differing = {k for k in a if k in b and a[k] != b[k]}
    assert differing <= allowed, sorted(differing - allowed)
    # And the shared fields really are shared - no field silently dropped.
    missing = {k for k in a if k not in b}
    assert not missing, sorted(missing)


@check("test_03_the_seed_and_partition_policy_are_unchanged")
def _t03():
    official, b5 = _load(OFFICIAL_CONFIG), _load(B5_CONFIG)
    assert b5["experiment"]["seed"] == 20260916
    assert b5["experiment"]["seed"] == official["experiment"]["seed"]
    assert b5["split"] == official["split"], b5["split"]
    assert b5["split"]["unit"] == "match"
    assert b5["split"]["grouping"] == "connected_components_over_shared_players"
    assert b5["split"]["train_test_player_disjoint"] is True
    assert b5["split"]["train_validation_player_disjoint"] is False


@check("test_04_the_model_candidates_and_selection_rule_are_unchanged")
def _t04():
    official, b5 = _load(OFFICIAL_CONFIG), _load(B5_CONFIG)
    assert b5["model"] == official["model"]
    assert b5["model"]["selection_metric"] == "macro_f1"
    assert b5["model"]["selection_partition"] == "VALIDATION"
    assert b5["audits"] == official["audits"]
    assert b5["labels"] == official["labels"]
    assert b5["data"]["label_policy"] == official["data"]["label_policy"]


@check("test_05_the_declared_schema_version_matches_the_registered_strategy")
def _t05():
    b5 = _load(B5_CONFIG)
    declared = b5["experiment"]["feature_schema_version"]
    assert declared == adapter.schema_version_for("OPTION_B_5_FEATURE"), declared
    assert declared != adapter.schema_version_for("OPTION_B_10_FEATURE"), \
        "the comparison would stamp its artifacts with the baseline's schema version"
    schema = adapter.feature_schema([], "OPTION_B_5_FEATURE")
    assert schema["feature_count"] == 5
    assert schema["feature_set"] == "OPTION_B_5_FEATURE"
    assert [f["feature_name"] for f in schema["features"]] == \
        list(adapter.feature_names_for("OPTION_B_5_FEATURE"))


@check("test_06_the_comparison_gate_accepts_this_configuration")
def _t06():
    b5 = _load(B5_CONFIG)
    state = scope.evaluate("OPTION_B_5_FEATURE")
    assert state["comparison_may_run"] is True, state["blocked"]
    assert state["conditions"]["comparison_protocol_compatible"] is True
    assert not state["protocol_mismatches"], state["protocol_mismatches"]
    approval = state["approval"]
    assert b5["comparison"]["comparison_target"] == approval["comparison_target"]
    assert b5["comparison"]["scope"] == approval["scope"] == "comparison"
    assert b5["experiment"]["seed"] == approval["protocol"]["seed"]
    assert b5["model"]["candidates"] == approval["protocol"]["model_candidates"]
    assert b5["comparison"]["supersedes_official"] is False
    assert b5["comparison"]["may_become_official_without_new_approval"] is False


@check("test_07_reading_the_comparison_config_cannot_touch_the_official_record")
def _t07():
    def digest(path):
        h = hashlib.sha256()
        with open(path, "rb") as handle:
            for chunk in iter(lambda: handle.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()

    before = digest(gate.STRATEGY_PATH)
    _load(B5_CONFIG)
    scope.evaluate("OPTION_B_5_FEATURE")
    adapter.feature_schema([], "OPTION_B_5_FEATURE")
    after = digest(gate.STRATEGY_PATH)
    assert before == after, "the official strategy record was modified"
    record = json.load(io.open(gate.STRATEGY_PATH, encoding="utf-8"))
    assert record["selected_option"] == "OPTION_B_10_FEATURE"
    assert gate.evaluate()["selected_strategy"] == "OPTION_B_10_FEATURE"


@check("test_08_the_config_does_not_claim_b5_recovers_serves")
def _t08():
    """The corrected finding must survive into the experiment's own configuration."""
    b5 = _load(B5_CONFIG)
    assert b5["comparison"]["recovers_serve_classes"] is False
    assert b5["comparison"]["represented_classes"] == 16
    body = io.open(B5_CONFIG, encoding="utf-8").read()
    assert "does NOT" in body or "does not" in body
    assert "16 of 18" in body


if __name__ == "__main__":
    for line in _FAILED:
        print(line)
    print(f"\n{len(_PASSED)} passed, {len(_FAILED)} failed")
    print("NOTE: this runner has no skip state; a skipped count cannot be measured.")
