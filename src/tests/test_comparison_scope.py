"""
The comparison scope: a second strategy runs without displacing the official one.

WHAT THESE TESTS GUARD
    That approving a comparison cannot retire the project's baseline, that a command
    meant as a comparison cannot become an official approval by omission, and that a
    comparison approval never promotes its strategy. The failure these prevent is
    quiet: B-10 keeps its artifacts and its numbers while losing the approval that made
    them official, and nobody notices until someone asks what the baseline is.

AND THE CORRECTED FINDING
    B-5 was expected to recover the serve classes. It does not - ShuttleSet22 records no
    hit coordinate for any serve - and test_10 keeps that correction pinned so the older,
    wrong claim cannot drift back into a report.
"""
import io
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from src.features import shuttleset22_adapter as adapter
from src.governance import comparison_scope as scope
from src.governance import phase1_gate as gate

_PASSED = []
_FAILED = []

OFFICIAL = "OPTION_B_10_FEATURE"
COMPARISON = "OPTION_B_5_FEATURE"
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


@check("test_01_b10_remains_the_official_strategy")
def _t01():
    state = gate.evaluate()
    assert state["selected_strategy"] == OFFICIAL, state["selected_strategy"]
    assert state["official_strategy"] == OFFICIAL
    assert state["conditions"]["official_strategy_approved"] is True
    assert state["conditions"]["official_strategy_computable"] is True
    assert state["execution_scope"] == "official"
    assert state["phase_1_may_begin"] is True


@check("test_02_b5_is_approved_in_comparison_scope")
def _t02():
    approvals = scope.approved_comparisons()
    assert COMPARISON in approvals, sorted(approvals)
    entry = approvals[COMPARISON]
    assert entry["scope"] == scope.COMPARISON
    assert entry["comparison_target"] == OFFICIAL
    assert entry["approver"] and entry["approved_at"]
    assert entry["feature_count"] == 5
    assert entry["computability"]["valid"] is True
    assert entry["source_decision_record"]
    assert entry["allowed_to_train"] is True
    state = scope.evaluate(COMPARISON)
    assert state["comparison_may_run"] is True, state["blocked"]


@check("test_03_a_comparison_approval_does_not_supersede_the_official_strategy")
def _t03():
    record = json.load(io.open(gate.STRATEGY_PATH, encoding="utf-8"))
    assert record["selected_option"] == OFFICIAL
    superseded = [h["selected_option"]
                  for h in record.get("superseded_selections") or []]
    assert OFFICIAL not in superseded, "B-10 was superseded"
    comparison = json.load(io.open(scope.COMPARISON_PATH, encoding="utf-8"))
    assert comparison["official_strategy"] == OFFICIAL
    assert comparison["official_strategy_untouched_by_this_record"] is True


@check("test_04_b5_cannot_become_official_without_a_separate_explicit_approval")
def _t04():
    entry = scope.approved_comparisons()[COMPARISON]
    assert entry["can_become_official_without_new_approval"] is False
    assert gate.evaluate()["selected_strategy"] == OFFICIAL
    # And the accidental path is refused: approving it officially while another
    # official strategy stands requires an explicit supersede.
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "strategy.json")
        io.open(path, "w", encoding="utf-8").write(json.dumps(
            {"status": gate.APPROVED, "selected_option": OFFICIAL,
             "decided_by": "A Human"}))
        try:
            gate.record_strategy(COMPARISON, "Another Human", path=path)
        except gate.ApprovalError as error:
            assert "supersede" in str(error).lower()
        else:
            raise AssertionError("B-5 became official without --supersede")
        # With the explicit flag it IS allowed - the guard is a speed bump, not a wall.
        out = gate.record_strategy(COMPARISON, "Another Human", path=path,
                                   supersede=True)
        assert out["selected_option"] == COMPARISON


@check("test_05_official_and_comparison_approvals_live_in_separate_records")
def _t05():
    assert os.path.abspath(gate.STRATEGY_PATH) != os.path.abspath(
        scope.COMPARISON_PATH)
    official = json.load(io.open(gate.STRATEGY_PATH, encoding="utf-8"))
    comparison = json.load(io.open(scope.COMPARISON_PATH, encoding="utf-8"))
    assert "approvals" in comparison and "approvals" not in official
    assert "selected_option" in official and "selected_option" not in comparison


@check("test_06_comparison_approval_history_is_append_only")
def _t06():
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "comparison.json")
        first = scope.approve(COMPARISON, "A Human", OFFICIAL, "first", path=path)
        second = scope.approve(COMPARISON, "B Human", OFFICIAL, "second", path=path)
        record = json.load(io.open(path, encoding="utf-8"))
        assert len(record["approvals"]) == 2, record["approvals"]
        assert record["approvals"][0]["reason"] == "first"
        assert record["approvals"][0]["approver"] == "A Human", "the first was rewritten"
        assert record["approvals"][1]["reason"] == "second"
        assert scope.approved_comparisons(path)[COMPARISON]["approver"] == "B Human"
        assert first["approved_at"] <= second["approved_at"]


@check("test_07_comparison_computability_is_checked_independently")
def _t07():
    report = adapter.validate_feature_set(COMPARISON)
    assert report["valid"] is True and report["feature_count"] == 5
    assert not report["forbidden_present"]
    # The uncomputable strategy is refused even in comparison scope.
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "c.json")
        try:
            scope.approve("OPTION_B_12_FEATURE", "A Human", OFFICIAL, path=path)
        except scope.ComparisonScopeError as error:
            assert "not computable" in str(error).lower()
            return
    raise AssertionError("an uncomputable strategy was approved for comparison")


@check("test_08_the_comparison_target_must_be_the_approved_official_strategy")
def _t08():
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "c.json")
        for target in ("OPTION_B_12_FEATURE", "OPTION_A_19_PLUS_MASK", COMPARISON):
            try:
                scope.approve(COMPARISON, "A Human", target, path=path)
            except scope.ComparisonScopeError:
                continue
            raise AssertionError(f"accepted target {target!r}")


@check("test_09_the_comparison_scope_cannot_alter_the_official_gate")
def _t09():
    """
    The strongest property here. Approving a comparison must leave the official gate
    byte-identical, or the scope has not separated anything.
    """
    before = json.load(io.open(gate.STRATEGY_PATH, encoding="utf-8"))
    before_state = gate.evaluate()
    with tempfile.TemporaryDirectory() as tmp:
        scope.approve(COMPARISON, "A Human", OFFICIAL,
                      path=os.path.join(tmp, "c.json"))
    after = json.load(io.open(gate.STRATEGY_PATH, encoding="utf-8"))
    assert before == after, "the official record changed"
    after_state = gate.evaluate()
    assert before_state["conditions"] == after_state["conditions"]
    assert before_state["selected_strategy"] == after_state["selected_strategy"]


@check("test_10_the_serve_coverage_correction_is_preserved")
def _t10():
    """
    B-5 recovers NO serves. The earlier claim that it retained all 18 classes was wrong
    and the correction must stay in the record, not just in a conversation.
    """
    entry = adapter.STRATEGIES[COMPARISON]
    text = entry["serve_coverage"]
    assert "ZERO" in text, text
    assert "16 classes" in text, text
    report = os.path.join(HERE, "artifacts", "shuttleset22",
                          "b5_comparison_20260916T052354Z", "comparison",
                          "serve_coverage_report.md")
    assert os.path.exists(report), report
    body = io.open(report, encoding="utf-8").read()
    assert "does not recover a single serve" in body
    assert "46,542" in body and "16" in body
    assert "was wrong" in body, "the correction was dropped"


@check("test_11_the_b10_baseline_checksums_are_unchanged")
def _t11():
    import hashlib
    frozen = json.load(io.open(FREEZE, encoding="utf-8"))
    changed = []
    for rel, record in frozen["files"].items():
        path = os.path.join(BASELINE_RUN, rel)
        assert os.path.exists(path), rel
        digest = hashlib.sha256()
        with open(path, "rb") as handle:
            for chunk in iter(lambda: handle.read(1 << 20), b""):
                digest.update(chunk)
        if digest.hexdigest() != record["sha256"]:
            changed.append(rel)
    assert not changed, changed
    assert len(frozen["files"]) == 23, len(frozen["files"])


@check("test_12_the_b10_results_are_unchanged")
def _t12():
    final = json.load(io.open(os.path.join(BASELINE_RUN, "baseline",
                                           "final_summary.json"), encoding="utf-8"))
    assert final["test"]["macro_f1"] == 0.4229, final["test"]["macro_f1"]
    assert final["validation"]["macro_f1"] == 0.4467
    assert final["approved_feature_strategy"] == OFFICIAL
    assert final["selected_model"] == "random_forest"
    assert final["dataset"]["vectors_built"] == 41762
    assert sorted(final["test"]["classes_with_zero_support"]) == sorted(
        ["發短球", "發長球"])


@check("test_13_an_invalid_or_missing_comparison_scope_is_rejected")
def _t13():
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "c.json")
        for approver in ("", None, "   ", "claude", "chatgpt", "G P T"):
            try:
                scope.approve(COMPARISON, approver, OFFICIAL, path=path)
            except scope.ComparisonScopeError:
                continue
            raise AssertionError(f"accepted approver {approver!r}")
        # A record whose scope is not `comparison` does not satisfy the gate.
        io.open(path, "w", encoding="utf-8").write(json.dumps({"approvals": [
            {"strategy": COMPARISON, "scope": "official",
             "comparison_target": OFFICIAL, "protocol": {}}]}))
        state = scope.evaluate(COMPARISON, path=path)
        assert state["conditions"]["comparison_scope_valid"] is False
        assert state["comparison_may_run"] is False


@check("test_14_b5_cannot_run_without_a_comparison_approval")
def _t14():
    with tempfile.TemporaryDirectory() as tmp:
        empty = os.path.join(tmp, "none.json")
        state = scope.evaluate(COMPARISON, path=empty)
        assert state["comparison_may_run"] is False
        assert state["conditions"]["comparison_strategy_approved"] is False
        assert state["first_blocking_condition"] is not None


@check("test_15_the_comparison_protocol_must_match_the_official_one")
def _t15():
    """
    Same seed, grouping, label policy, audit rules, candidates and selection rule. A
    difference in any of them makes the two runs incomparable, so the approval records
    the protocol and the gate checks it rather than trusting it.
    """
    state = scope.evaluate(COMPARISON)
    assert state["conditions"]["comparison_protocol_compatible"] is True
    assert not state["protocol_mismatches"], state["protocol_mismatches"]
    recorded = scope.approved_comparisons()[COMPARISON]["protocol"]
    for field in scope.PROTOCOL_FIELDS:
        assert field in recorded, field
    assert recorded["seed"] == 20260916
    assert recorded["selection_partition"] == "VALIDATION"

    # And a drifted protocol is caught.
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "c.json")
        entry = dict(scope.approved_comparisons()[COMPARISON])
        entry["protocol"] = dict(recorded, seed=1)
        io.open(path, "w", encoding="utf-8").write(
            json.dumps({"approvals": [entry]}, ensure_ascii=False))
        drifted = scope.evaluate(COMPARISON, path=path)
        assert drifted["conditions"]["comparison_protocol_compatible"] is False
        assert "seed" in drifted["protocol_mismatches"]


if __name__ == "__main__":
    for line in _FAILED:
        print(line)
    print(f"\n{len(_PASSED)} passed, {len(_FAILED)} failed")
    print("NOTE: this runner has no skip state; a skipped count cannot be measured.")
