"""
Executing a comparison: what the pipeline accepts, refuses, and where it writes.

THE FAILURE THESE PREVENT
    A comparison run that lands in the official baseline's directory, or that proceeds on
    an approval that has drifted from the protocol it claims to share. Either produces
    numbers that look like the baseline's and are not, and the second is invisible - the
    run completes, the metrics are real, and only the comparison is meaningless.

NOTHING HERE TRAINS. Every test exercises `resolve_execution_scope`, which decides
whether a run may proceed and where its output goes, and stops there.
"""
import copy
import hashlib
import io
import json
import os
import sys

import yaml

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from src.governance import comparison_scope as scope
from src.governance import phase1_gate as gate
from src.training import train_shuttleset22 as pipeline

_PASSED = []
_FAILED = []

OFFICIAL = "OPTION_B_10_FEATURE"
COMPARISON = "OPTION_B_5_FEATURE"
OFFICIAL_CONFIG = os.path.join(HERE, "configs", "shuttleset22_baseline.yaml")
B5_CONFIG = os.path.join(HERE, "configs", "shuttleset22_b5_comparison.yaml")
BASELINE_RUN = os.path.join(HERE, "artifacts", "shuttleset22", "20260916T045933Z")
FREEZE = os.path.join(HERE, "artifacts", "shuttleset22",
                      "b5_comparison_20260916T052354Z", "baseline_freeze",
                      "checksums.json")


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
    with io.open(path, encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def _digest(path):
    h = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _expect_blocked(config, fragment):
    try:
        pipeline.resolve_execution_scope(config, gate.evaluate())
    except pipeline.PhaseBlocked as error:
        assert fragment.lower() in str(error).lower(), (fragment, str(error))
        return str(error)
    raise AssertionError(f"accepted a config it should refuse ({fragment})")


@check("test_01_an_approved_b5_comparison_resolves_and_may_run")
def _t01():
    execution = pipeline.resolve_execution_scope(_load(B5_CONFIG), gate.evaluate())
    assert execution["scope"] == scope.COMPARISON
    assert execution["strategy"] == COMPARISON
    assert execution["comparison"]["target"] == OFFICIAL
    assert execution["comparison"]["approval"]["scope"] == scope.COMPARISON
    assert execution["comparison"]["gate"]["comparison_may_run"] is True
    assert scope.evaluate(COMPARISON)["comparison_may_run"] is True


@check("test_02_a_normal_official_run_is_unaffected")
def _t02():
    """The comparison machinery is additive. An official config must behave as before."""
    execution = pipeline.resolve_execution_scope(_load(OFFICIAL_CONFIG),
                                                 gate.evaluate())
    assert execution["scope"] == "official"
    assert execution["strategy"] == OFFICIAL
    assert execution["comparison"] is None
    assert execution["output_segments"] == ("shuttleset22",)
    # and an official config naming a strategy nobody approved is still refused
    drifted = copy.deepcopy(_load(OFFICIAL_CONFIG))
    drifted["experiment"]["feature_set"] = COMPARISON
    _expect_blocked(drifted, "approved record wins")


@check("test_03_refused_when_the_comparison_approval_is_missing")
def _t03():
    real = scope.evaluate
    try:
        scope.evaluate = lambda strategy=None, path=None: {
            "comparison_may_run": False,
            "blocked": ["comparison_strategy_approved"],
            "protocol_mismatches": [], "approval": None}
        _expect_blocked(_load(B5_CONFIG), "comparison_strategy_approved")
    finally:
        scope.evaluate = real


@check("test_04_refused_when_a_protocol_field_differs")
def _t04():
    """
    The silent failure. The run would complete and its numbers would be real; only the
    comparison would be meaningless, and nothing in the output would say so.
    """
    real = scope.evaluate
    try:
        scope.evaluate = lambda strategy=None, path=None: {
            "comparison_may_run": True, "blocked": [],
            "protocol_mismatches": ["seed", "grouping"],
            "approval": {"comparison_target": OFFICIAL, "scope": scope.COMPARISON}}
        error = _expect_blocked(_load(B5_CONFIG), "drifted")
        assert "seed" in error and "grouping" in error, error
    finally:
        scope.evaluate = real


@check("test_05_refused_when_the_comparison_target_is_not_the_official_strategy")
def _t05():
    config = copy.deepcopy(_load(B5_CONFIG))
    config["comparison"]["comparison_target"] = "OPTION_B_12_FEATURE"
    _expect_blocked(config, "official strategy is")

    # and when the config agrees but the recorded approval does not
    real = scope.evaluate
    try:
        scope.evaluate = lambda strategy=None, path=None: {
            "comparison_may_run": True, "blocked": [], "protocol_mismatches": [],
            "approval": {"comparison_target": "OPTION_B_12_FEATURE",
                         "scope": scope.COMPARISON}}
        _expect_blocked(_load(B5_CONFIG), "recorded approval compares against")
    finally:
        scope.evaluate = real


@check("test_06_refused_when_the_config_claims_promotion")
def _t06():
    for field in ("supersedes_official", "may_become_official_without_new_approval"):
        config = copy.deepcopy(_load(B5_CONFIG))
        config["comparison"][field] = True
        _expect_blocked(config, field)


@check("test_07_refused_when_the_declared_scope_is_not_comparison")
def _t07():
    config = copy.deepcopy(_load(B5_CONFIG))
    config["comparison"]["scope"] = "official"
    _expect_blocked(config, "only 'comparison' runs")
    config["comparison"]["scope"] = None
    _expect_blocked(config, "only 'comparison' runs")


@check("test_08_the_comparison_output_is_isolated_from_every_official_path")
def _t08():
    official = pipeline.resolve_execution_scope(_load(OFFICIAL_CONFIG),
                                                gate.evaluate())
    comparison = pipeline.resolve_execution_scope(_load(B5_CONFIG), gate.evaluate())
    assert comparison["output_segments"] != official["output_segments"]
    assert "comparison" in comparison["output_segments"]
    assert COMPARISON in comparison["output_segments"]

    root = _load(B5_CONFIG)["output"]["root"]
    comparison_root = os.path.abspath(
        os.path.join(HERE, root, *comparison["output_segments"]))
    official_root = os.path.abspath(
        os.path.join(HERE, root, *official["output_segments"]))
    assert not comparison_root.startswith(os.path.abspath(BASELINE_RUN)), \
        "the comparison would write inside the frozen baseline"
    assert not os.path.abspath(BASELINE_RUN).startswith(comparison_root)
    # An official run cannot produce a path under `comparison/`, so an artifact's
    # location alone identifies which experiment made it.
    assert comparison_root.startswith(official_root)
    assert os.path.basename(os.path.dirname(comparison_root)) == "comparison"


@check("test_09_the_official_strategy_record_is_untouched_by_resolution")
def _t09():
    before = _digest(gate.STRATEGY_PATH)
    pipeline.resolve_execution_scope(_load(B5_CONFIG), gate.evaluate())
    pipeline.resolve_execution_scope(_load(OFFICIAL_CONFIG), gate.evaluate())
    assert _digest(gate.STRATEGY_PATH) == before, "the official record changed"
    record = json.load(io.open(gate.STRATEGY_PATH, encoding="utf-8"))
    assert record["selected_option"] == OFFICIAL
    assert record["status"] == gate.APPROVED


@check("test_10_the_pipeline_never_writes_an_approval")
def _t10():
    """
    Structural, not behavioural: the training module must not be able to record a
    strategy at all. A guard that depends on the right branch not being taken is weaker
    than one where the call does not exist.
    """
    import ast
    source = io.open(os.path.join(HERE, "src", "training",
                                  "train_shuttleset22.py"), encoding="utf-8").read()
    tree = ast.parse(source)
    banned = {"record_strategy", "record_label_decision", "approve"}
    called, kwargs = set(), set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            name = (node.func.attr if isinstance(node.func, ast.Attribute)
                    else getattr(node.func, "id", None))
            if name in banned:
                called.add(name)
            for keyword in node.keywords:
                if keyword.arg == "supersede":
                    kwargs.add("supersede")
    assert not called, f"the pipeline calls {sorted(called)}"
    assert not kwargs, "the pipeline passes supersede="
    # A substring ban would fail here on the words this module uses to REFUSE
    # supersession - the prose that documents the guard is not the guard.
    assert "supersedes_official" in source, "the promotion guard disappeared"


@check("test_11_the_frozen_b10_artifacts_are_unchanged")
def _t11():
    frozen = json.load(io.open(FREEZE, encoding="utf-8"))
    changed = [rel for rel, record in frozen["files"].items()
               if _digest(os.path.join(BASELINE_RUN, rel)) != record["sha256"]]
    assert not changed, changed
    assert len(frozen["files"]) == 23


@check("test_12_the_frozen_b10_results_are_unchanged")
def _t12():
    final = json.load(io.open(os.path.join(BASELINE_RUN, "baseline",
                                           "final_summary.json"), encoding="utf-8"))
    assert final["test"]["macro_f1"] == 0.4229
    assert final["validation"]["macro_f1"] == 0.4467
    assert final["approved_feature_strategy"] == OFFICIAL
    assert final["dataset"]["vectors_built"] == 41762


@check("test_13_each_strategy_builds_its_own_feature_set_without_inheriting_the_other")
def _t13():
    """
    B-5 must NOT inherit B-10's predecessor requirement. If it did, every rally-opening
    stroke would be rejected and B-5 would silently lose the ~4,780 rows that are the
    whole reason to compare it - while still reporting a clean run.

    Court geometry is measured at the contact itself, so it needs no preceding stroke.
    Motion and shuttle-geometry features are reconstructed from one, and do.
    """
    from src.features import shuttleset22_adapter as adapter

    assert adapter.requires_predecessor(
        adapter.feature_names_for(OFFICIAL)) is True
    assert adapter.requires_predecessor(
        adapter.feature_names_for(COMPARISON)) is False

    matrix = [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]
    opener = {"_raw": {"hit_x": "400", "hit_y": "300",
                       "player_location_x": "420", "player_location_y": "320",
                       "landing_x": "500", "landing_y": "400", "frame_num": "100"}}

    # The rally-opening stroke: no predecessor.
    b10 = adapter.build_vector(opener, None, matrix,
                               adapter.feature_names_for(OFFICIAL))
    assert b10["features"] is None
    assert "FIRST_STROKE_OF_RALLY_NO_PREDECESSOR" in b10["rejection_reasons"]

    b5 = adapter.build_vector(opener, None, matrix,
                              adapter.feature_names_for(COMPARISON))
    assert b5["features"] is not None, b5["rejection_reasons"]
    assert sorted(b5["features"]) == sorted(adapter.feature_names_for(COMPARISON))
    assert len(b5["features"]) == 5

    # And a strategy never emits the other's columns.
    assert not set(b5["features"]) - set(adapter.feature_names_for(OFFICIAL))
    for banned in adapter.FORBIDDEN_FEATURES:
        assert banned not in b5["features"]


if __name__ == "__main__":
    for line in _FAILED:
        print(line)
    print(f"\n{len(_PASSED)} passed, {len(_FAILED)} failed")
    print("NOTE: this runner has no skip state; a skipped count cannot be measured.")
