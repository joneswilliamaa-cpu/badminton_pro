"""
The serve-data limitation, and what it forbids.

THE CLAIM UNDER TEST
    ShuttleSet22 publishes no contact coordinate for any serve. That is a property of the
    dataset, not of this project's code, and the distinction matters: if it were an
    adapter defect the fix would be a code change, and if it were recoverable the fix
    would be a conversion. It is neither, so the only honest response is to stop.

WHAT WOULD GO WRONG WITHOUT THESE TESTS
    The tempting repairs all look reasonable in isolation - use the server's court
    position, use the serve's landing point, impute the service-court centre. Each
    fabricates a measurement the annotators did not make, and each would produce a serve
    class that scores and means nothing. test_06 and test_07 pin the two that are most
    plausible.
"""
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from src.features import shuttleset22_adapter as adapter
from src.governance import model_release_status as release

_PASSED = []
_FAILED = []

SHORT = "發短球"
LONG = "發長球"
AUDIT_JSON = os.path.join(HERE, "reports", "serve_data_audit.json")
AUDIT_MD = os.path.join(HERE, "reports", "serve_data_audit.md")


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


_AUDIT = json.load(io.open(AUDIT_JSON, encoding="utf-8"))
IDENTITY = [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]


@check("test_01_the_diagnosis_is_a_dataset_limitation_not_a_defect")
def _t01():
    assert _AUDIT["case"] == "C", _AUDIT["case"]
    assert _AUDIT["verdict"] == "DATASET_LIMITATION"
    diagnosis = _AUDIT["adapter_diagnosis"]
    assert diagnosis["adapter_discards_serves_for_being_serves"] is False
    assert diagnosis["synthetic_rally_opening_stroke_with_a_coordinate_builds"] is True
    assert diagnosis["real_serve_rejection_reasons"] == ["MISSING_HIT_COORDINATE"]


@check("test_02_every_contact_field_is_absent_for_every_serve")
def _t02():
    """Not just hit_x. If a coarse grid existed, Case B would apply instead."""
    absent = _AUDIT["contact_point_fields_absent_for_every_serve"]
    assert sorted(absent) == ["hit_area", "hit_x", "hit_y"], absent
    columns = _AUDIT["column_presence"]
    for field in ("hit_x", "hit_y", "hit_area"):
        assert columns[field]["serves_filled"] == 0, field
        assert columns[field]["others_filled"] > 0, field
    assert _AUDIT["counts"]["valid_serve_rows_with_a_contact_point"] == 0
    assert _AUDIT["counts"]["total_serve_rows"] == 4083
    assert _AUDIT["counts"]["unrecoverable_rows"] == 4083
    assert _AUDIT["counts"]["recoverable_rows"] == 0


@check("test_03_the_serve_labels_are_consistently_encoded_and_unmerged")
def _t03():
    labels = _AUDIT["serve_labels"]
    assert labels["short"]["label"] == SHORT
    assert labels["long"]["label"] == LONG
    assert labels["short"]["codepoints"] == ["0x767c", "0x77ed", "0x7403"]
    assert labels["long"]["codepoints"] == ["0x767c", "0x9577", "0x7403"]
    assert labels["short"]["raw_rows"] == 3054
    assert labels["long"]["raw_rows"] == 1029
    assert sorted(labels["labels_containing_the_serve_character"]) == sorted(
        [SHORT, LONG]), "an unexpected serve-like label appeared"


@check("test_04_serves_do_carry_context_fields_so_the_gap_is_specific")
def _t04():
    """
    If serves were simply unannotated the whole row would be empty. They are not: the
    gap is precisely the contact point, which is what makes the diagnosis specific
    rather than a general data-quality complaint.
    """
    present = _AUDIT["context_fields_present_for_serves"]
    for field in ("landing_x", "landing_y", "player_location_x",
                  "player_location_y", "frame_num", "server"):
        assert present.get(field, 0) > 0, field
    assert present["player_location_x"] >= 4080

    # hit_height is a CONTACT field, and it is present for every serve. So the corpus
    # records how high the serve was struck while recording nothing about where - the
    # gap is the coordinate specifically, not contact information in general.
    columns = _AUDIT["column_presence"]
    assert columns["hit_height"]["serves_filled"] == 4083
    assert columns["hit_height"]["absent_for_every_serve"] is False
    for coordinate in ("hit_x", "hit_y", "hit_area"):
        assert columns[coordinate]["serves_filled"] == 0, coordinate


@check("test_05_the_adapter_rejects_a_serve_only_for_the_missing_coordinate")
def _t05():
    names = adapter.feature_names_for("OPTION_B_5_FEATURE")
    with_coordinate = adapter.build_vector(
        {"_raw": {"hit_x": "400", "hit_y": "300",
                  "player_location_x": "420", "player_location_y": "320"}},
        None, IDENTITY, names)
    assert with_coordinate["features"] is not None, \
        with_coordinate["rejection_reasons"]
    without = adapter.build_vector(
        {"_raw": {"hit_x": "", "hit_y": "",
                  "player_location_x": "420", "player_location_y": "320"}},
        None, IDENTITY, names)
    assert without["features"] is None
    assert without["rejection_reasons"] == ["MISSING_HIT_COORDINATE"]
    # And the rally-opening position itself is not a reason under B-5.
    assert "FIRST_STROKE_OF_RALLY_NO_PREDECESSOR" not in without["rejection_reasons"]


@check("test_06_the_landing_coordinate_is_not_the_servers_contact_point")
def _t06():
    """
    The most plausible wrong repair. A serve's landing is where the RECEIVER strikes it,
    which this corpus makes exact: landing(N) == hit(N+1) in every checked pair.
    """
    landing = _AUDIT["landing_is_not_the_servers_contact_point"]
    assert landing["pairs_checked"] > 4000, landing["pairs_checked"]
    assert landing["serve_landing_equals_next_strokes_hit"] == \
        landing["pairs_checked"], "the identity no longer holds; re-audit"
    assert landing["share"] == 1.0
    assert "receiver" in landing["meaning"].lower()


@check("test_07_no_serve_coordinate_was_fabricated_anywhere")
def _t07():
    fabrication = _AUDIT["fabrication"]
    assert fabrication["coordinates_invented"] == 0
    assert fabrication["labels_invented"] == 0
    assert fabrication["rows_estimated"] == 0
    forbidden = _AUDIT["what_would_be_needed"]["not_acceptable"]
    joined = " ".join(forbidden).lower()
    for approach in ("court position", "landing coordinate", "imputing"):
        assert approach in joined, approach
    # No built vector anywhere may carry a serve label.
    from src.data import shuttleset22_loader as loader
    corpus = loader.load_strokes()
    policy = loader.load_label_policy()
    applied = loader.apply_label_policy(corpus["strokes"], policy)
    for strategy in ("OPTION_B_5_FEATURE", "OPTION_B_10_FEATURE"):
        built = adapter.adapt(applied["kept"], loader.DATA_DIR, strategy)
        serve_vectors = [v for v in built["vectors"]
                         if v["training_label"] in (SHORT, LONG)]
        assert not serve_vectors, (strategy, len(serve_vectors))


@check("test_08_no_corrected_run_was_produced")
def _t08():
    """
    Case C forbids retraining on estimated data. A corrected report existing would mean
    one happened, so its absence is the evidence that it did not.
    """
    for name in ("step9_corrected_b5_vs_b10_comparison.json",
                 "step9_corrected_b5_vs_b10_comparison.md"):
        assert not os.path.exists(os.path.join(HERE, "reports", name)), name
    corrected = os.path.join(HERE, "artifacts", "shuttleset22", "comparison",
                             "corrected_step9")
    assert not os.path.exists(corrected), corrected


@check("test_09_the_release_status_is_do_not_ship_and_says_why")
def _t09():
    state = release.evaluate()
    assert state["research_status"] == release.RESEARCH_ONLY
    assert state["shippability"] == release.DO_NOT_SHIP
    assert state["production_ready"] is False
    assert state["serve_representable"] is False
    ids = {b["id"] for b in state["blockers"]}
    assert "SERVE_NOT_REPRESENTABLE" in ids, ids
    assert "COMPARISON_NOT_VALID" in ids, ids


@check("test_10_the_dashboard_may_not_claim_readiness_or_predict_serves")
def _t10():
    state = release.evaluate()
    for element in ("production_ready_badge", "full_rally_classification_claim",
                    "serve_predictions", "promoted_strategy_without_approval",
                    "fabricated_serve_coordinates"):
        assert release.may_display(element, state) is False, element
        try:
            release.assert_displayable(element, state)
        except release.ReleaseClaimError:
            continue
        raise AssertionError("assert_displayable permitted %r" % element)


@check("test_11_the_dashboard_may_show_the_limitations_and_the_metrics")
def _t11():
    """The refusal must not be total. Hiding the evidence is its own failure."""
    state = release.evaluate()
    for element in ("audit_status", "provisional_research_results",
                    "missing_data_warnings", "model_validation_status",
                    "per_class_metrics", "confusion_matrices",
                    "dataset_limitations"):
        assert release.may_display(element, state) is True, element
        release.assert_displayable(element, state)


@check("test_12_an_unlisted_display_element_is_refused_not_allowed")
def _t12():
    state = release.evaluate()
    for element in ("shiny_badge", "", "SERVE_PREDICTIONS", "anything_else"):
        try:
            release.may_display(element, state)
        except release.ReleaseClaimError:
            continue
        raise AssertionError("an unlisted element defaulted to permitted: %r" % element)


@check("test_13_the_status_function_cannot_return_production_ready")
def _t13():
    import ast
    source = io.open(os.path.join(HERE, "src", "governance",
                                  "model_release_status.py"), encoding="utf-8").read()
    tree = ast.parse(source)
    evaluate = next(n for n in ast.walk(tree)
                    if isinstance(n, ast.FunctionDef) and n.name == "evaluate")
    returned = set()
    for node in ast.walk(evaluate):
        if isinstance(node, ast.Name):
            returned.add(node.id)
    assert "PRODUCTION_READY" not in returned, \
        "evaluate() can name PRODUCTION_READY; promotion must be a human decision"
    assert release.evaluate()["production_ready"] is False


@check("test_14_the_official_strategy_is_unchanged_and_nothing_was_promoted")
def _t14():
    from src.governance import phase1_gate as gate
    assert gate.evaluate()["selected_strategy"] == "OPTION_B_10_FEATURE"
    record = json.load(io.open(gate.STRATEGY_PATH, encoding="utf-8"))
    assert record["selected_option"] == "OPTION_B_10_FEATURE"
    assert release.evaluate()["official_strategy"] == "OPTION_B_10_FEATURE"


@check("test_15_the_audit_reports_exist_and_state_the_requirement")
def _t15():
    assert os.path.exists(AUDIT_JSON)
    assert os.path.exists(AUDIT_MD)
    body = io.open(AUDIT_MD, encoding="utf-8").read()
    assert "DATASET_LIMITATION" in body
    assert "INSUFFICIENT_EVIDENCE" in body
    assert "4083" in body or "4,083" in body
    assert "No model was retrained" in body
    needed = _AUDIT["what_would_be_needed"]
    assert needed["field"]
    assert len(needed["acceptable_sources"]) >= 2
    assert len(needed["not_acceptable"]) >= 3


if __name__ == "__main__":
    for line in _FAILED:
        print(line)
    print(f"\n{len(_PASSED)} passed, {len(_FAILED)} failed")
    print("NOTE: this runner has no skip state; a skipped count cannot be measured.")
