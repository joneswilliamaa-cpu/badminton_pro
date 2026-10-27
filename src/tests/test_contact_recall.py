"""
Phase 28 - contact recall (ENG-002), matching-window strategies (ENG-003), and the
training-candidate set that came out of them.

WHAT THIS PHASE FOUND
    The recall gap is two different things wearing one name. 3,614 annotations have NO
    project event within +-15 frames - that is ENG-002. A further 3,310 DO have an event
    which was produced and then graded AMBIGUOUS or not-a-candidate; that is not a recall
    failure at all, and "fixing" it would mean overruling the grading layer.

THE TWO THINGS THESE TESTS EXIST TO PREVENT
    1. The 759-row candidate set becoming a training set. It has complete vectors, clean
       provenance and every invariant holding - it looks exactly like a training export
       and is not one. Every row must carry approved_training_label = null.
    2. A headline number improving by an unapproved route. Two were available and both
       were refused: the +-9 window (787 rows, but an unapproved production matching
       change) and retaining ungraded events (+3,310, but promoting refused evidence).
       test_12 and test_13 assert both refusals held.

READ-ONLY. Nothing re-matches, re-runs a detector, trains, or writes.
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

RECALL = os.path.join(HERE, "CONTACT_RECALL_HYPOTHESIS_RESULTS.json")
DIAG = os.path.join(HERE, "CONTACT_RECALL_DIAGNOSTIC_SET.json")
WIN = os.path.join(HERE, "MATCHING_WINDOW_OFFLINE_COMPARISON.json")
EXPS = os.path.join(HERE, "CONTACT_RECALL_EXPERIMENTAL_RESULTS.json")
CANDS = os.path.join(HERE, "TRAINING_CANDIDATES.jsonl")
EXCL = os.path.join(HERE, "TRAINING_EXCLUSIONS.jsonl")
GATES = os.path.join(HERE, "TRAINING_READINESS_GATES.json")

EXPECTED_CANDIDATES = 759
EXPECTED_EXCLUSIONS = 6709
CORRESPONDENCES = 7468
NO_EVENT = 3614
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


def _json(p):
    with io.open(p, encoding="utf-8") as fh:
        return json.load(fh)


def _lines(p):
    head, rows = None, []
    with io.open(p, encoding="utf-8") as fh:
        for line in fh:
            r = json.loads(line)
            if r.get("_header"):
                head = r
            else:
                rows.append(r)
    return head, rows


# ==================================================================== 1. recall
@check("test_01_the_recall_population_is_separated_from_the_graded_population")
def _t01():
    pop = _json(RECALL)["population"]
    assert pop["NO_EVENT"] == NO_EVENT, pop["NO_EVENT"]
    graded = pop["AMBIGUOUS"] + pop["NOT_CANDIDATE"]
    assert graded == 3310, graded
    total = (pop["NO_EVENT"] + pop["AMBIGUOUS"] + pop["NOT_CANDIDATE"]
             + pop["MATCHED"] + pop["NO_COVERAGE"])
    assert total == 11301, total


@check("test_02_every_hypothesis_states_a_prediction_and_its_limits")
def _t02():
    hyp = _json(RECALL)["hypotheses"]
    assert len(hyp) == 12, len(hyp)
    allowed = {"SUPPORTED", "REJECTED", "UNRESOLVED", "UNAVAILABLE"}
    for h in hyp:
        assert h["verdict"] in allowed, (h["hypothesis"], h["verdict"])
        assert h["exact_prediction"], h["hypothesis"]
        assert h["evidence"], h["hypothesis"]
        assert h["sample_size_and_limitations"], h["hypothesis"]


@check("test_03_eng_002_is_not_claimed_resolved")
def _t03():
    doc = _json(RECALL)
    assert doc["eng_002_status"] == "UNRESOLVED", doc["eng_002_status"]
    assert doc["eng_002_reason"], "no reason recorded"
    supported = [h for h in doc["hypotheses"] if h["verdict"] == "SUPPORTED"]
    # the only SUPPORTED hypothesis must not be a recall CAUSE
    for h in supported:
        assert "discard" in h["title"].lower() or "downstream" in h["title"].lower(), (
            f"{h['hypothesis']} is SUPPORTED and would be a recall cause; ENG-002 cannot "
            f"then be UNRESOLVED")


@check("test_04_the_diagnostic_set_uses_source_rally_key_not_rally_id")
def _t04():
    doc = _json(DIAG)
    for d in doc["diagnostics"]:
        assert "source_rally_key" in d, d["diagnostic_id"]
        assert "rally_id" not in d, d["diagnostic_id"]
        assert d["labels_are_source_annotations_not_project_taxonomy"] is True
    assert doc["identifier_note"]


@check("test_05_the_diagnostic_set_covers_the_required_categories")
def _t05():
    cov = _json(DIAG)["coverage"]
    need = ["NO_PROJECT_EVENT_WITHIN_WINDOW", "EXACT_MATCH", "AMBIGUOUS_event",
            "smash_block_contradictory_collision", "same_label_duplicate",
            "triple_collision_group"]
    for k in need:
        assert any(k in c for c in cov), f"missing category {k}"


# ==================================================================== 2. windows
@check("test_06_the_window_comparison_covers_the_required_strategies")
def _t06():
    names = {s["strategy"] for s in _json(WIN)["strategies"]}
    for frag in ("WINDOW_15", "WINDOW_9", "WINDOW_7", "STRICT_NEAREST",
                 "QUALITY_GATED", "REJECT_IF_MULTIPLE"):
        assert any(frag in n for n in names), f"missing strategy {frag}"


@check("test_07_no_strategy_applies_a_tie_break")
def _t07():
    doc = _json(WIN)
    assert doc["TIE_BREAKS_APPLIED"] == 0
    for s in doc["strategies"]:
        assert s["tie_breaks_applied"] == 0, s["strategy"]
    strict = next(s for s in doc["strategies"] if "STRICT_NEAREST" in s["strategy"])
    assert strict["annotations_rejected_by_policy"] > 0, (
        "the strict-nearest policy rejected no annotation, so it is breaking ties "
        "rather than refusing them")


@check("test_08_the_offline_reproduction_discrepancy_is_reported_not_hidden")
def _t08():
    r = _json(WIN)["reconciliation"]
    assert r["offline_S1_collisions"] != r["production_collisions"], (
        "a discrepancy was recorded as absent; if it is genuinely absent this test "
        "should be updated deliberately")
    assert r["explanation"], "the discrepancy has no explanation"
    assert r["annotations_with_an_exact_distance_tie"] > 0


@check("test_09_a_surviving_overlap_remains_an_overlap")
def _t09():
    for s in _json(WIN)["strategies"]:
        left = s["remaining_collisions"]
        parts = s["contradictory_collisions"] + s["same_label_duplicates"]
        assert parts == left, (s["strategy"], parts, left)


@check("test_10_experimental_output_is_deterministic")
def _t10():
    assert _json(WIN)["deterministic"] is True
    assert _json(EXPS)["repeatability"]


# ==================================================================== 3. refusals
@check("test_11_no_experimental_strategy_creates_events_or_leaks_labels")
def _t11():
    doc = _json(EXPS)
    assert doc["production_output_untouched"] is True
    assert doc["no_strategy_was_implemented_against_production"] is True
    # assert the substance, not a word the sentence happens to contain
    assert doc["creates_artificial_events"] is False
    assert doc["reads_source_labels"] is False
    assert doc["artificial_event_check"], "no artificial-event check recorded"
    assert doc["label_leakage_check"], "no label-leakage check recorded"
    for s in doc["strategies_evaluated_offline"]:
        assert s["status"] != "IMPLEMENTED", s["id"]


@check("test_12_the_candidate_set_used_the_production_window_not_the_experimental_one")
def _t12():
    """
    The +-9 window yields more rows. Banking it would be an unapproved production
    matching change made to increase yield.
    """
    head, rows = _lines(CANDS)
    assert "15" in head["matching_policy"], head["matching_policy"]
    assert head["why_not_the_experimental_window"]
    assert len(rows) == EXPECTED_CANDIDATES, len(rows)
    best = max(s["eligible_rows"] for s in _json(WIN)["strategies"])
    assert best > len(rows), (
        "the experimental window no longer yields more rows; this test guards a refusal "
        "that must be re-examined if that changes")


@check("test_13_ungraded_events_were_not_promoted_to_raise_recall")
def _t13():
    e5 = next(s for s in _json(EXPS)["strategies_evaluated_offline"]
              if s["id"].startswith("E5"))
    assert e5["verdict"] == "REJECTED", e5["verdict"]
    assert e5["why_rejected"]
    head, rows = _lines(CANDS)
    for r in rows:
        assert r["event_status"] == "CONTACT_EVENT_CANDIDATE", r["candidate_id"]


# ==================================================================== 4. the dataset
@check("test_14_one_event_one_annotation_one_label_one_vector")
def _t14():
    _, rows = _lines(CANDS)
    ev = collections.Counter(r["production_event_id"] for r in rows)
    assert not [e for e, n in ev.items() if n > 1], "an event carries two annotations"
    fp = collections.Counter(r["feature_record_id"] for r in rows)
    assert not [f for f, n in fp.items() if n > 1], "a feature vector appears twice"
    width = TS.feature_schema()["feature_count"]
    assert width == 19, width
    for r in rows:
        assert r["feature_completeness"] == "COMPLETE_19", r["candidate_id"]


@check("test_15_no_candidate_carries_an_approved_label_and_defence_is_absent")
def _t15():
    head, rows = _lines(CANDS)
    assert head["rows_with_an_approved_training_label"] == 0
    for r in rows:
        assert r["approved_training_label"] is None, r["candidate_id"]
        assert r["training_eligible"] is False, r["candidate_id"]
    g = _json(GATES)["integrity_of_the_candidate_set"]
    assert g["rows_mapped_to_DEFENCE"] == 0
    assert g["rows_carrying_a_defence_candidate_source_label"] == 0


@check("test_16_provenance_and_isolation_hold_and_use_source_rally_key")
def _t16():
    _, rows = _lines(CANDS)
    for r in rows:
        assert r["source_rally_key"], r["candidate_id"]
        assert "source_rally_id" not in r, r["candidate_id"]
        assert r["video_provenance"] == r["source_match_id"], r["candidate_id"]
        assert r["production_event_frame"] is not None
    g = _json(GATES)["integrity_of_the_candidate_set"]
    assert g["cross_split_duplicate_vectors"] == 0
    assert g["cross_video_joins"] == 0


@check("test_17_every_exclusion_carries_a_reason_and_the_counts_reconcile")
def _t17():
    head, rows = _lines(EXCL)
    assert len(rows) == EXPECTED_EXCLUSIONS, len(rows)
    _, cand = _lines(CANDS)
    assert len(rows) + len(cand) == CORRESPONDENCES, len(rows) + len(cand)
    for r in rows:
        assert r["exclusion_reason"], r["candidate_id"]
        assert r["exclusion_reason"] != "unclassified", r["candidate_id"]
    assert head["note"], "no note about annotations that have no correspondence"


# ==================================================================== 5. preserved
@check("test_18_training_is_blocked_and_nothing_was_fitted")
def _t18():
    assert MT.fit_calls() == 0, MT.fit_calls()
    assert MT.test_read_count() == 0, MT.test_read_count()
    assert MT.training_gate().get("training_permitted") is False
    assert DS.candidates()["training_eligible"] == 0
    g = _json(GATES)
    assert g["TRAINING_ELIGIBLE"] == 0
    assert g["FIT_CALLS"] == 0
    assert g["STROKE_CLASSIFIER_TRAINING_APPROVED"] is False
    assert g["LEAKAGE_CHECKS_PASSED"] is False
    assert g["all_gates_satisfied"] is False
    assert g["blocked"] >= 1


@check("test_19_no_reviewer_approval_threshold_or_label_was_invented")
def _t19():
    g = _json(GATES)
    blob = json.dumps(g).lower()
    for word in ("claude", "chatgpt", "qwen", "assistant", "copilot", "anthropic",
                 "openai"):
        assert word not in blob, f"{word!r} appears in the readiness gates"
    domain = [x for x in g["gates"] if "domain reviewer" in str(x["owner"]).lower()]
    assert domain, "no gate names the domain reviewer role"
    for x in domain:
        assert "none registered" in str(x["owner"]).lower(), x["gate_id"]


@check("test_20_production_matching_was_not_changed")
def _t20():
    assert DS.CONTACT_WINDOW_FRAMES == PRODUCTION_WINDOW, DS.CONTACT_WINDOW_FRAMES
    assert _json(WIN)["PRODUCTION_MATCHING_CHANGED"] is False


if __name__ == "__main__":
    for line in _FAILED:
        print(line)
    print(f"\n{len(_PASSED)} passed, {len(_FAILED)} failed")
    print("NOTE: this runner has no skip state; a skipped count cannot be measured.")
