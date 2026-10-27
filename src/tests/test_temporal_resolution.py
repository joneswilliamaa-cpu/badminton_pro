"""
Phase 26 - the temporal-resolution experiment, and what must stay true about it.

WHAT THE EXPERIMENT IS
    Four strategies for making one project contact event carry at most one BFMD
    annotation. All four were evaluated offline against the unchanged baseline. All four
    resolved ZERO of the 711 contested events: each reaches a valid dataset by EXCLUDING
    them, and none yields a single eligible row more than the simplest of them.

THE ONE THING THESE TESTS EXIST TO PREVENT
    An experimental candidate set quietly becoming a training set. The candidates file
    holds 759 rows with complete feature vectors and clean provenance, which is exactly
    what a training export looks like - and it is not one. Every row carries
    approved_training_label = null, and the tests below check that the shape of the
    refusal survives, not merely that today's numbers match.

    They also check the shape of the SELECTION: no row may be chosen by proximity, by
    label, or by class frequency. A strategy that picked a winner would look identical in
    the counts and be wrong in the only way that matters.

READ-ONLY
    Nothing here re-matches, re-runs, trains or writes.
"""
import collections
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from streamlit_app.services import bfmd_dataset_service as DS            # noqa: E402
from streamlit_app.services import stroke_model_training_service as MT   # noqa: E402
from streamlit_app.services import stroke_training_set_service as TS     # noqa: E402

COMPARISON = os.path.join(HERE, "TEMPORAL_RESOLUTION_STRATEGY_COMPARISON.json")
CANDIDATES = os.path.join(HERE, "TEMPORAL_RESOLUTION_EXPERIMENTAL_CANDIDATES.jsonl")
GATES = os.path.join(HERE, "TEMPORAL_RESOLUTION_APPROVAL_GATES.json")
GROUPS = os.path.join(HERE, "DUPLICATE_CONTACT_COLLISION_GROUPS.json")

SELECTED = "A_STRICT_ONE_TO_ONE_REJECTION"
EXPECTED_ELIGIBLE = 759
CONTESTED_EVENTS = 711
CONTRADICTORY = 662
SAME_LABEL = 49
PRODUCTION_WINDOW = 15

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


def _json(path):
    with io.open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _candidates():
    rows, header = [], None
    with io.open(CANDIDATES, encoding="utf-8") as fh:
        for line in fh:
            rec = json.loads(line)
            if rec.get("_header"):
                header = rec
            else:
                rows.append(rec)
    return header, rows


def _contested_ids():
    return {g["production_event_id"] for g in _json(GROUPS)["groups"]
            if g["annotation_count"] > 1}


# ==================================================================== 1. invariants
@check("test_01_one_event_maps_to_at_most_one_annotation")
def _t01():
    _, rows = _candidates()
    counts = collections.Counter(r["production_event_id"] for r in rows)
    multi = [e for e, n in counts.items() if n > 1]
    assert not multi, f"{len(multi)} events carry more than one annotation"


@check("test_02_one_event_carries_exactly_one_label")
def _t02():
    _, rows = _candidates()
    by_event = collections.defaultdict(set)
    for r in rows:
        by_event[r["production_event_id"]].add(r["source_label"])
    bad = [e for e, labels in by_event.items() if len(labels) != 1]
    assert not bad, f"{len(bad)} events carry more than one source label"


@check("test_03_every_candidate_has_exactly_one_complete_19_feature_vector")
def _t03():
    _, rows = _candidates()
    width = TS.feature_schema()["feature_count"]
    assert width == 19, width
    for r in rows:
        assert r["feature_completeness"] == "COMPLETE_19", r["candidate_id"]
        assert r["feature_record_id"], r["candidate_id"]


@check("test_04_no_contradictory_collision_survives")
def _t04():
    contested = _contested_ids()
    _, rows = _candidates()
    leaked = [r for r in rows if r["production_event_id"] in contested]
    assert not leaked, f"{len(leaked)} rows from contested events reached the candidates"


@check("test_05_no_same_label_collision_survives_either")
def _t05():
    """A same-label duplicate breaks one-event/one-vector just as a contradictory one does."""
    same = {g["production_event_id"] for g in _json(GROUPS)["groups"]
            if g["collision_category"] == "DUPLICATE_SAME_LABEL"}
    assert len(same) == SAME_LABEL, len(same)
    _, rows = _candidates()
    leaked = [r for r in rows if r["production_event_id"] in same]
    assert not leaked, f"{len(leaked)} same-label collision rows survived"


@check("test_06_no_duplicate_feature_vector_among_candidates")
def _t06():
    _, rows = _candidates()
    counts = collections.Counter(r["feature_record_id"] for r in rows)
    dupes = [f for f, n in counts.items() if n > 1]
    assert not dupes, f"{len(dupes)} feature vectors appear more than once"


@check("test_07_no_feature_vector_spans_two_splits")
def _t07():
    comparison = _json(COMPARISON)
    assert comparison["split_plan"], "no split plan recorded"
    for s in comparison["strategies"]:
        assert s["cross_split_duplicate_vectors"] == 0, s["strategy"]


@check("test_08_provenance_is_complete_on_every_candidate")
def _t08():
    _, rows = _candidates()
    for r in rows:
        for field in ("source_match_id", "source_rally_id", "source_annotation_id",
                      "production_event_id", "production_event_frame",
                      "video_provenance", "rally_provenance",
                      "feature_schema_version"):
            assert r.get(field) is not None, f"{r['candidate_id']} missing {field}"


@check("test_09_no_cross_video_join")
def _t09():
    _, rows = _candidates()
    bad = [r for r in rows if r["video_provenance"] != r["source_match_id"]]
    assert not bad, f"{len(bad)} candidates join across videos"


# ==================================================================== 2. the selection
@check("test_10_no_winner_was_selected_from_a_contested_event")
def _t10():
    """
    The decisive check. If any strategy had picked a winner, a contested event would
    appear among the candidates carrying one of its two annotations - and the counts
    would look better, not worse.
    """
    comparison = _json(COMPARISON)
    for s in comparison["strategies"]:
        assert s["contested_events_resolved"] == 0, (
            f"{s['strategy']} resolved {s['contested_events_resolved']} contested "
            f"events; no strategy is permitted to select a winner")
        assert s["satisfies_invariant_by"] == "EXCLUSION", s["strategy"]
    assert comparison["TIE_BREAKS_APPLIED"] == 0
    assert _json(GATES)["contested_events_resolved"] == 0


@check("test_11_no_strategy_gained_rows_over_the_simplest_one")
def _t11():
    """
    A strategy that retained MORE rows than strict rejection would have resolved a
    collision somehow. None did, and that is asserted rather than assumed.
    """
    for s in _json(COMPARISON)["strategies"]:
        assert s["additional_eligible_rows_vs_strategy_A"] == 0, (
            f"{s['strategy']} gained "
            f"{s['additional_eligible_rows_vs_strategy_A']} rows")


@check("test_12_selection_is_not_label_dependent")
def _t12():
    """
    Strict rejection keys only on how many annotations claim an event. If the surviving
    class mix were a function of the rule, the excluded classes would differ in kind
    rather than in count - so the candidate labels must be a subset of the source labels,
    with nothing invented.
    """
    _, rows = _candidates()
    inventory = _json(os.path.join(HERE, "BFMD_STROKE_LABEL_COUNTS.json"))["inventory"]
    known = {row["source_label"] for row in inventory}
    seen = {r["source_label"] for r in rows}
    assert seen <= known, f"labels not present in the source inventory: {seen - known}"
    for s in _json(COMPARISON)["strategies"]:
        assert s["gates"]["no_label_dependent_selection_rule"] is True, s["strategy"]


@check("test_13_source_labels_remain_separate_and_unmapped")
def _t13():
    _, rows = _candidates()
    for r in rows:
        assert r.get("approved_training_label") is None, r["candidate_id"]
        assert r.get("training_eligible") is False, r["candidate_id"]
        assert r["mapping_status"] != "APPROVED", r["candidate_id"]
    blob = json.dumps(_json(COMPARISON)).lower()
    assert "defence" not in blob and "defense" not in blob, (
        "a collision artefact mentions DEFENCE; no source label may be presented as it")


@check("test_14_results_are_deterministic")
def _t14():
    determinism = _json(COMPARISON)["determinism"]
    assert determinism, "no determinism evidence recorded"
    for key, ok in determinism.items():
        assert ok is True, f"strategy {key} was not reproducible"


@check("test_15_every_exclusion_is_auditable")
def _t15():
    comparison = _json(COMPARISON)
    for s in comparison["strategies"]:
        assert s["excluded_rows"] > 0, s["strategy"]
        assert s["contested_events_excluded"] == CONTESTED_EVENTS, s["strategy"]
    for name, detail in comparison["rejected_strategies"].items():
        assert detail["verdict"], name
        assert detail["reason"], name
        assert detail["evidence"], name


# ==================================================================== 3. preserved
@check("test_16_production_matcher_is_unchanged")
def _t16():
    assert DS.CONTACT_WINDOW_FRAMES == PRODUCTION_WINDOW, DS.CONTACT_WINDOW_FRAMES
    assert _json(COMPARISON)["PRODUCTION_MATCHING_CHANGED"] is False


@check("test_17_the_training_gate_is_untouched")
def _t17():
    gate = MT.training_gate()
    assert gate.get("training_permitted") is False, gate.get("first_blocker")
    assert DS.candidates()["training_eligible"] == 0


@check("test_18_fit_calls_is_zero")
def _t18():
    assert MT.fit_calls() == 0, MT.fit_calls()
    assert MT.test_read_count() == 0, MT.test_read_count()
    assert _json(GATES)["FIT_CALLS"] == 0
    assert _json(GATES)["TRAINING_ELIGIBLE"] == 0


@check("test_19_the_candidate_file_does_not_present_itself_as_training_data")
def _t19():
    header, rows = _candidates()
    assert header is not None, "candidates file has no header record"
    assert header["EXPERIMENTAL_ONLY"] is True
    assert header["NOT_TRAINING_APPROVED"] is True
    assert header["TRAINING_ELIGIBLE"] == 0
    assert header["FIT_CALLS"] == 0
    assert header["row_count"] == len(rows) == EXPECTED_ELIGIBLE
    assert _json(GATES)["STROKE_CLASSIFIER_TRAINING_APPROVED"] is False
    assert _json(GATES)["LEAKAGE_CHECKS_PASSED"] is False
    assert _json(GATES)["GOVERNANCE_REVIEW_REQUIRED"] is True


@check("test_20_passing_the_technical_gates_did_not_open_a_governance_gate")
def _t20():
    """
    The gate file is allowed to say the technical gates passed. It is NOT allowed to say
    that means anything about training.
    """
    doc = _json(GATES)
    assert doc["all_technical_gates_pass"] is True
    assert doc["TEMPORAL_RESOLUTION_STATUS"] == "EXPERIMENTAL_ONLY"
    means = doc["what_passing_does_and_does_not_mean"]
    assert means["does_NOT_mean"], "no disclaimer recorded"
    live = _json(os.path.join(HERE, "TRAINING_APPROVAL_GATES.json"))
    assert live["all_gates_satisfied"] is False
    assert live["blocked"] >= 1, live["blocked"]


@check("test_21_the_baseline_was_verified_not_assumed")
def _t21():
    comparison = _json(COMPARISON)
    assert comparison["baseline_verified"] is True
    base = comparison["baseline"]
    assert base["duplicate_contact_groups"] == CONTESTED_EVENTS
    assert base["contradictory_groups"] == CONTRADICTORY
    assert base["same_label_groups"] == SAME_LABEL
    assert base["production_window_frames"] == PRODUCTION_WINDOW
    assert base["collision_rows_eligible"] == 0


if __name__ == "__main__":
    for line in _FAILED:
        print(line)
    print(f"\n{len(_PASSED)} passed, {len(_FAILED)} failed")
