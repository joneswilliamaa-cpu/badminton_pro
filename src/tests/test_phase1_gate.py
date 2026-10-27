"""
The Phase 1 approval gate: both directions, and the vacuous pass inside it.

WHAT THESE TESTS GUARD
    That the gate is shut today, that a named human CAN open it, that this process
    cannot, and that a label deferred to manual review is recorded without opening
    anything.

THE VACUOUS PASS
    `every_label_resolved` is TRUE on an empty decision set, because no decision is a
    deferral. That is safe only because `every_label_decided` blocks alongside it.
    test_08 pins the reasoning, so a later change that drops the decided-check cannot
    quietly make an undecided corpus trainable.
"""
import copy
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from src.governance import phase1_gate as gate

_PASSED = []
_FAILED = []

GUODU = "過度切球"
UNKNOWN = "未知球種"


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


def _strategy(**kw):
    base = {"status": gate.AWAITING, "selected_option": None}
    base.update(kw)
    return base


def _labels(guodu=None, unknown=None, approved=False):
    return {"policy_approved": approved, "labels": [
        {"exact_original_spelling": GUODU, "reviewer_decision": guodu},
        {"exact_original_spelling": UNKNOWN, "reviewer_decision": unknown}]}


@check("test_01_the_live_gate_reflects_the_recorded_decisions")
def _t01():
    """
    Whatever the gate says, it must say it for a reason that can be read off the
    records. Asserting only "open" or only "shut" would keep passing if the reason
    changed underneath.
    """
    state = gate.evaluate()
    assert state["selected_strategy"] in gate.VALID_STRATEGIES
    assert state["label_decisions"][UNKNOWN] == "EXCLUDE_FROM_TRAINING"
    assert state["label_decisions"][GUODU] == "KEEP_AS_ITS_OWN_CLASS"
    if state["phase_1_may_begin"]:
        assert state["selected_strategy"] == "OPTION_B_10_FEATURE"
        assert state["feature_set"]["feature_count"] == 10
        assert not state["blocked"], state["blocked"]
    else:
        assert state["blocked"], "shut with no blocking condition named"


@check("test_02_require_open_raises_on_a_shut_gate")
def _t02():
    shut = gate.evaluate(_strategy(), _labels())
    try:
        gate.require_open(shut)
    except gate.ApprovalError as error:
        assert "blocked" in str(error).lower()
        return
    raise AssertionError("require_open did not raise on a shut gate")


@check("test_03_a_named_human_can_open_it")
def _t03():
    """The OPEN direction. A gate nobody can open is as broken as one that opens itself."""
    state = gate.evaluate(
        _strategy(status=gate.APPROVED, selected_option="OPTION_B_10_FEATURE"),
        _labels(guodu="KEEP_AS_ITS_OWN_CLASS", unknown="EXCLUDE_FROM_TRAINING",
                approved=True))
    assert state["all_passed"] is True, state["blocked"]
    assert state["phase_1_may_begin"] is True
    assert state["selected_strategy"] == "OPTION_B_10_FEATURE"
    assert gate.require_open(state)["all_passed"] is True


@check("test_04_each_condition_closes_the_gate_alone")
def _t04():
    open_strategy = _strategy(status=gate.APPROVED,
                              selected_option="OPTION_B_10_FEATURE")
    open_labels = _labels(guodu="KEEP_AS_ITS_OWN_CLASS",
                          unknown="EXCLUDE_FROM_TRAINING", approved=True)
    closers = {
        "feature_strategy_selected": (_strategy(status=gate.APPROVED,
                                                selected_option=None), open_labels),
        "feature_strategy_approved": (_strategy(status=gate.AWAITING,
                                                selected_option="OPTION_B_10_FEATURE"),
                                      open_labels),
        "feature_strategy_computable": (
            _strategy(status=gate.APPROVED,
                      selected_option="OPTION_B_12_FEATURE"), open_labels),
        "label_policy_approved": (open_strategy,
                                  _labels(guodu="KEEP_AS_ITS_OWN_CLASS",
                                          unknown="EXCLUDE_FROM_TRAINING",
                                          approved=False)),
    }
    # Two known couplings, both asserted rather than excused:
    #   - with no strategy SELECTED there is nothing to check for computability;
    #   - each feature_strategy_* condition has an official_strategy_* alias carrying
    #     the same value, added when the comparison scope needed a distinct vocabulary.
    # If either coupling ever widened, this notices.
    expected_extra = {"feature_strategy_selected": {"feature_strategy_computable"}}
    alias = {"feature_strategy_selected": "official_strategy_selected",
             "feature_strategy_approved": "official_strategy_approved",
             "feature_strategy_computable": "official_strategy_computable"}
    for condition, (strategy, labels) in closers.items():
        state = gate.evaluate(strategy, labels)
        closed = {c for c, ok in state["conditions"].items() if not ok}
        allowed = {condition} | expected_extra.get(condition, set())
        allowed |= {alias[c] for c in allowed if c in alias}
        assert closed == allowed, (
            f"closing {condition} closed {sorted(closed)}; expected {sorted(allowed)}")


@check("test_05_an_unrecognised_strategy_is_refused")
def _t05():
    for option in ("OPTION_C", "b-12", "", None, "OPTION_B_12_FEATURES"):
        try:
            gate.record_strategy(option, "A Human", path=os.devnull)
        except gate.ApprovalError:
            continue
        raise AssertionError(f"accepted {option!r}")


@check("test_06_an_anonymous_or_self_named_approver_is_refused")
def _t06():
    """The registry exists to refuse this process. So does the approval record."""
    for approver in ("", None, "   ", "claude", "chatgpt", "cl aude", "G P T",
                     "the model", "system"):
        try:
            gate.record_strategy("OPTION_B_10_FEATURE", approver, path=os.devnull)
        except gate.ApprovalError:
            continue
        raise AssertionError(f"accepted approver {approver!r}")


@check("test_07_a_decision_about_an_unraised_label_is_refused")
def _t07():
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "labels.json")
        io.open(path, "w", encoding="utf-8").write(
            json.dumps(_labels(), ensure_ascii=False))
        try:
            gate.record_label_decision("殺球", "EXCLUDE_FROM_TRAINING",
                                       "A Human", path=path)
        except gate.ApprovalError as error:
            assert "not under review" in str(error)
        else:
            raise AssertionError("accepted a label nobody raised")
        # and the real one is accepted, so the path is not sealed
        record = gate.record_label_decision(GUODU, "KEEP_AS_ITS_OWN_CLASS",
                                            "A Human", path=path)
        assert record["labels"][0]["reviewer_decision"] == "KEEP_AS_ITS_OWN_CLASS"
        assert record["policy_approved"] is False, "one of two decided opened the policy"
        record = gate.record_label_decision(UNKNOWN, "EXCLUDE_FROM_TRAINING",
                                            "A Human", path=path)
        assert record["policy_approved"] is True


@check("test_08_every_label_resolved_passes_vacuously_and_is_never_load_bearing")
def _t08():
    """
    With nothing decided, `every_label_resolved` is TRUE: no decision is a deferral.
    That is a vacuous pass, and it is safe only because `every_label_decided` blocks
    beside it. If a later change drops the decided-check, an undecided corpus becomes
    trainable and this test is what notices.
    """
    state = gate.evaluate(_strategy(), _labels())
    assert state["conditions"]["every_label_resolved"] is True, "the premise changed"
    assert state["conditions"]["every_label_decided"] is False
    assert state["all_passed"] is False


@check("test_09_deferring_to_manual_review_records_without_opening_the_gate")
def _t09():
    """"Review it later" answers the question; it does not resolve it."""
    state = gate.evaluate(
        _strategy(status=gate.APPROVED, selected_option="OPTION_B_10_FEATURE"),
        _labels(guodu="PRESERVE_UNCHANGED_PENDING_MANUAL_REVIEW",
                unknown="EXCLUDE_FROM_TRAINING", approved=True))
    assert state["conditions"]["every_label_decided"] is True
    assert state["conditions"]["every_label_resolved"] is False
    assert state["all_passed"] is False, "a deferred label opened the gate"
    assert state["labels_deferred_to_manual_review"] == [GUODU], ascii(
        state["labels_deferred_to_manual_review"])


@check("test_10_the_reviewer_name_guard_is_imported_not_reimplemented")
def _t10():
    source = io.open(os.path.join(HERE, "src", "governance", "phase1_gate.py"),
                     encoding="utf-8").read()
    assert "domain_review_service" in source
    assert "_FORBIDDEN_SUBSTRINGS" not in source, "a second copy of the banned list"
    assert "FORBIDDEN_AUTHORITIES" not in source


@check("test_11_no_trained_artifact_exists_until_a_run_completes")
def _t11():
    """
    Model CODE existing is fine and expected - `src/models/baseline_classifier.py` is a
    factory, not a model. What must not exist without a completed run is a CHECKPOINT or
    a final summary, because those are what a reader would take as evidence a model was
    trained.
    """
    assert not os.path.exists(os.path.join(HERE, "artifacts", "stroke_classifier"))
    baseline = os.path.join(HERE, "artifacts", "baseline")
    summary = os.path.join(baseline, "final_summary.json")
    checkpoints = os.path.join(baseline, "checkpoints")
    saved = (sorted(os.listdir(checkpoints))
             if os.path.isdir(checkpoints) else [])
    if not os.path.exists(summary):
        assert not saved, f"checkpoints exist with no completed run: {saved}"
    from streamlit_app.services import stroke_model_training_service as MT
    assert MT.fit_calls() == 0, MT.fit_calls()


@check("test_12_the_recorded_decisions_name_who_made_them")
def _t12():
    """
    An approval with no approver is indistinguishable from one this process wrote for
    itself, so every recorded decision carries a name and a timestamp - and the name is
    put through the same guard that refuses this process as a reviewer.
    """
    strategy = json.load(io.open(gate.STRATEGY_PATH, encoding="utf-8"))
    labels = json.load(io.open(gate.LABEL_PATH, encoding="utf-8"))
    assert strategy["status"] == gate.APPROVED
    assert strategy["selected_option"] in gate.VALID_STRATEGIES
    assert strategy["decided_by"] and strategy["decided_at"]
    assert gate._names_this_process(strategy["decided_by"]) is None, \
        "the recorded approver names this process"
    assert labels["policy_approved"] is True
    for row in labels["labels"]:
        assert row["reviewer_decision"] in gate.VALID_LABEL_DECISIONS, ascii(row)
        assert row.get("decided_by") and row.get("decided_at"), ascii(row)
        assert gate._names_this_process(row["decided_by"]) is None


# ==================================== 13-22. the OPTION_B_10_FEATURE governance update
@check("test_13_the_ten_feature_strategy_is_a_valid_selection")
def _t13():
    from src.features import shuttleset22_adapter as A
    assert "OPTION_B_10_FEATURE" in gate.VALID_STRATEGIES
    report = A.validate_feature_set("OPTION_B_10_FEATURE")
    assert report["valid"] is True, report["problems"]
    assert report["feature_count"] == 10
    assert not report["forbidden_present"]


@check("test_14_the_twelve_feature_strategy_remains_historically_traceable")
def _t14():
    """
    It WAS approved. A register that drops a superseded option cannot explain why the
    current one exists, so it stays selectable, stays described, and carries the
    measured reason it stopped being buildable.
    """
    from src.features import shuttleset22_adapter as A
    assert "OPTION_B_12_FEATURE" in gate.VALID_STRATEGIES
    entry = A.STRATEGIES["OPTION_B_12_FEATURE"]
    assert len(entry["features"]) == 12
    assert entry["computable_on_shuttleset22"] is False
    assert entry["superseded_by"] == "OPTION_B_10_FEATURE"
    assert entry["approved_at_the_time"] is True
    for field in ("not_computable_reason", "migration_note", "historical_record"):
        assert entry.get(field), field
    assert len(A.TWELVE_FEATURE_NAMES) == 12


@check("test_15_the_undefined_approach_direction_cannot_re_enter")
def _t15():
    from src.features import shuttleset22_adapter as A
    name = "shuttle_geometry.approach_direction"
    assert name in A.FORBIDDEN_FEATURES
    assert A.FORBIDDEN_FEATURES[name]["reason"] == "NOT_COMPUTABLE"
    assert name not in A.TEN_FEATURE_NAMES
    report = A.validate_feature_set("OPTION_B_10_FEATURE",
                                    A.TEN_FEATURE_NAMES + (name,))
    assert report["valid"] is False
    assert name in report["forbidden_present"]


@check("test_16_the_duplicate_departure_direction_cannot_re_enter")
def _t16():
    from src.features import shuttleset22_adapter as A
    name = "shuttle_geometry.departure_direction"
    assert name in A.FORBIDDEN_FEATURES
    assert A.FORBIDDEN_FEATURES[name]["reason"] == "DUPLICATE"
    assert A.FORBIDDEN_FEATURES[name]["duplicate_of"] == \
        "motion.post_contact_direction"
    assert name not in A.TEN_FEATURE_NAMES
    report = A.validate_feature_set("OPTION_B_10_FEATURE",
                                    A.TEN_FEATURE_NAMES + (name,))
    assert report["valid"] is False
    assert name in report["forbidden_present"]


@check("test_17_exactly_ten_distinct_features_in_a_deterministic_order")
def _t17():
    """
    Count, uniqueness AND order. A checkpoint stores column positions, so a reordered
    schema silently rewires every saved model while every count still passes.
    """
    from src.features import shuttleset22_adapter as A
    names = A.require_valid("OPTION_B_10_FEATURE")
    assert len(names) == 10
    assert len(set(names)) == 10
    assert names == A.TEN_FEATURE_NAMES
    assert A.require_valid("OPTION_B_10_FEATURE") == names      # deterministic
    shuffled = tuple(reversed(names))
    assert A.validate_feature_set("OPTION_B_10_FEATURE", shuffled)["valid"] is False
    assert A.validate_feature_set("OPTION_B_10_FEATURE", names[:9])["valid"] is False
    assert A.validate_feature_set(
        "OPTION_B_10_FEATURE", names[:9] + (names[0],))["valid"] is False


@check("test_18_building_the_twelve_is_refused_outright")
def _t18():
    from src.features import shuttleset22_adapter as A
    try:
        A.require_valid("OPTION_B_12_FEATURE")
    except A.FeatureSetError as error:
        assert "not computable" in str(error).lower()
        return
    raise AssertionError("the unbuildable strategy was accepted")


@check("test_19_the_adapter_emits_exactly_the_ten_names")
def _t19():
    """
    The declaration and the output must agree. A schema listing ten while the builder
    writes twelve would pass every validation and still produce the wrong matrix.
    """
    from src.features import shuttleset22_adapter as A
    import inspect
    source = inspect.getsource(A.build_vector)
    for banned in A.FORBIDDEN_FEATURES:
        assert '"%s":' % banned not in source, banned
    for name in A.TEN_FEATURE_NAMES:
        assert '"%s":' % name in source, name


@check("test_20_guodu_remains_its_own_class_with_a_stable_index")
def _t20():
    from src.data import shuttleset22_loader as L
    policy = L.load_label_policy()
    assert policy[GUODU]["decision"] == "KEEP_AS_ITS_OWN_CLASS"
    rows = [{"sample_id": "a", "training_label": GUODU},
            {"sample_id": "b", "training_label": UNKNOWN},
            {"sample_id": "c", "training_label": "\u6bba\u7403"}]
    first = L.build_class_map(rows)
    assert GUODU in first["label_to_index"]
    # Index stability: adding samples of another class must not renumber this one.
    second = L.build_class_map(rows + [{"sample_id": "d", "training_label": "\u6bba\u7403"}])
    assert second["label_to_index"][GUODU] == first["label_to_index"][GUODU]


@check("test_21_the_unknown_label_policy_is_unchanged")
def _t21():
    from src.data import shuttleset22_loader as L
    policy = L.load_label_policy()
    assert policy[UNKNOWN]["decision"] == "EXCLUDE_FROM_TRAINING"
    strokes = [{"sample_id": "a", "original_label": UNKNOWN},
               {"sample_id": "b", "original_label": GUODU},
               {"sample_id": "c", "original_label": "\u6bba\u7403"}]
    applied = L.apply_label_policy(strokes, policy)
    assert applied["reconciles"]
    assert [r["sample_id"] for r in applied["excluded"]] == ["a"]
    assert applied["excluded"][0]["exclusion_reason"] == "EXCLUDE_FROM_TRAINING"
    assert applied["excluded"][0]["original_label"] == UNKNOWN, "original label lost"
    assert {r["training_label"] for r in applied["kept"]} == {GUODU, "\u6bba\u7403"}


@check("test_22_phase_1_is_blocked_until_the_ten_feature_strategy_is_approved")
def _t22():
    """Both directions on the new condition, with everything else held open."""
    labels = _labels(guodu="KEEP_AS_ITS_OWN_CLASS", unknown="EXCLUDE_FROM_TRAINING",
                     approved=True)
    blocked = gate.evaluate(
        _strategy(status=gate.APPROVED, selected_option="OPTION_B_12_FEATURE"), labels)
    assert blocked["phase_1_may_begin"] is False
    assert blocked["blocked"] == ["feature_strategy_computable"], blocked["blocked"]

    unapproved = gate.evaluate(
        _strategy(status=gate.AWAITING, selected_option="OPTION_B_10_FEATURE"), labels)
    assert unapproved["phase_1_may_begin"] is False

    opened = gate.evaluate(
        _strategy(status=gate.APPROVED, selected_option="OPTION_B_10_FEATURE"), labels)
    assert opened["phase_1_may_begin"] is True, opened["blocked"]
    assert opened["feature_set"]["feature_count"] == 10


@check("test_23_a_superseded_selection_is_preserved_not_overwritten")
def _t23():
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "strategy.json")
        io.open(path, "w", encoding="utf-8").write(json.dumps(
            {"status": gate.APPROVED, "selected_option": "OPTION_B_12_FEATURE",
             "decided_by": "A Human", "decided_at": "2026-09-16T00:00:00+00:00"}))
        # Replacing a different official strategy now requires an explicit
        # supersede; this test is about the HISTORY being kept, so it opts in.
        record = gate.record_strategy("OPTION_B_10_FEATURE", "Another Human",
                                      path=path, supersede=True)
        assert record["selected_option"] == "OPTION_B_10_FEATURE"
        history = record.get("superseded_selections") or []
        assert len(history) == 1, history
        assert history[0]["selected_option"] == "OPTION_B_12_FEATURE"
        assert history[0]["decided_by"] == "A Human"
        assert history[0]["superseded_by"] == "OPTION_B_10_FEATURE"
        assert history[0]["why"], "no reason recorded for the supersession"


if __name__ == "__main__":
    for line in _FAILED:
        print(line)
    print(f"\n{len(_PASSED)} passed, {len(_FAILED)} failed")
    print("NOTE: this runner has no skip state; a skipped count cannot be measured.")
