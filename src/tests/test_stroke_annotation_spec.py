"""
The stroke label specification and the annotation contract.

WHAT THIS PHASE PRODUCED
    A per-label specification whose `definition` field is null on all seven labels, an
    annotation vocabulary that adds OTHER / UNCLEAR / NOT_A_SHOT without touching the
    production taxonomy, and a multi-annotator agreement rule that never takes a majority.

THE FINDING THAT SHAPED IT
    The repository already contains two hand-authored wordings — `SHOT_LABEL_TAXONOMY`'s
    prose glosses and `SHOT_ANNOTATION_PROTOCOL.md` §2's binding definitions with
    distinguishing tests. Neither names an approving badminton authority, and every
    `measurable_definition` is null. So both are recorded as PROVENANCE and the approved
    `definition` slot stays empty: copying an unattributed gloss into it would launder it
    into an approved definition, which is the same failure as inventing one.

WHAT THE TESTS GUARD
    That no definition was written from the label name, that a decline state can never
    become a production label, that ground truth requires a named human, and that a
    majority is never taken.

Additive. No existing test or assertion is modified by this module.
"""
from __future__ import annotations

import ast
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from streamlit_app.services import pipeline_service as PS                    # noqa: E402
from streamlit_app.services import shot_event_service as SE                  # noqa: E402
from streamlit_app.services import shuttleset_service as SSET                # noqa: E402
from streamlit_app.services import stroke_annotation_service as ANN          # noqa: E402
from streamlit_app.services import stroke_dataset_service as DS              # noqa: E402
from streamlit_app.services import stroke_service as STK                     # noqa: E402

APP_DIR = os.path.join(ROOT, "streamlit_app")
SERVICES = os.path.join(APP_DIR, "services")
SERVICE = os.path.join(SERVICES, "stroke_annotation_service.py")
VIEW = os.path.join(APP_DIR, "dashboard", "views", "shots.py")
VIEWS = os.path.join(APP_DIR, "dashboard", "views")
SPEC = os.path.join(ROOT, "STROKE_LABEL_SPECIFICATION.json")
TAXONOMY = os.path.join(ROOT, "SHOT_LABEL_TAXONOMY.json")
PROTOCOL = os.path.join(ROOT, "SHOT_ANNOTATION_PROTOCOL.md")

TARGETS = ("SMASH", "CLEAR", "DROP", "DRIVE", "LIFT", "NET_SHOT", "DEFENCE")
SERVE_SUBTYPES = ("HIGH_SERVE", "LOW_SERVE", "FLICK_SERVE")


def _src(path):
    with io.open(path, encoding="utf-8") as handle:
        return handle.read()


def _code_only(path):
    text = _src(path)
    spans = []
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) \
                and isinstance(node.value.value, str):
            spans.append((node.lineno, node.end_lineno))
    keep = [line for number, line in enumerate(text.splitlines(), 1)
            if not any(start <= number <= end for start, end in spans)]
    return "\n".join(line for line in keep if not line.strip().startswith("#"))


def _spec():
    with io.open(SPEC, encoding="utf-8") as handle:
        return json.load(handle)


def _events():
    return SE.shot_events(PS.frame_records("upload_1855839a44"))


def _annotation(label, annotator, reason=None, event_id="ce_x"):
    return ANN.annotate(event_id, "upload_x", label, annotator, unclear_reason=reason)


# ============================================================ 1. THE SPECIFICATION
def test_01_all_seven_target_labels_are_specified():
    """§17.A."""
    labels = [entry["label"] for entry in _spec()["labels"]]
    assert tuple(labels) == TARGETS
    assert ANN.stroke_labels() == TARGETS


def test_02_every_definition_is_pending_domain_approval():
    """§17.B."""
    document = _spec()
    assert document["status"] == "DEFINITION_PENDING_DOMAIN_APPROVAL"
    assert document["approved"] is False
    assert document["authority"] is None
    for entry in document["labels"]:
        assert entry["status"] == "DEFINITION_PENDING_DOMAIN_APPROVAL", entry["label"]
        assert entry["definition"] is None, entry["label"]
        assert entry["authority"] is None, entry["label"]
    assert set(ANN.pending_definitions()) == set(TARGETS)


def test_03_no_definition_was_invented():
    """
    §17.C. The approved slot is empty, and every wording present is provenance carrying
    the file it was parsed from.
    """
    for entry in _spec()["labels"]:
        existing = entry["existing_wording"]
        assert existing["taxonomy_source"].startswith("SHOT_LABEL_TAXONOMY.json")
        assert existing["protocol_source"].startswith("SHOT_ANNOTATION_PROTOCOL.md")
        assert entry["positive_criteria"] == []
        assert entry["negative_criteria"] == []
        assert entry["other_policy"] is None
        assert entry["unclear_policy"] is None


def test_04_the_recorded_wording_matches_the_source_files_exactly():
    """
    The strongest form of "not invented": every recorded string must appear verbatim in
    the file it claims to come from.
    """
    taxonomy = json.load(io.open(TAXONOMY, encoding="utf-8"))
    protocol = _src(PROTOCOL)
    for entry in _spec()["labels"]:
        existing = entry["existing_wording"]
        gloss = (taxonomy["labels"][entry["label"]] or {}).get("definition")
        assert existing["taxonomy_gloss"] == gloss, entry["label"]
        assert existing["taxonomy_measurable_definition"] is None, entry["label"]
        if existing["protocol_definition"]:
            assert existing["protocol_definition"] in protocol, entry["label"]
            assert existing["protocol_distinguishing_test"] in protocol, entry["label"]


def test_05_the_open_questions_are_recorded_and_unanswered():
    questions = _spec()["open_questions"]
    assert len(questions) >= 10
    for question in questions:
        assert question["question"].endswith("?"), question["id"]
        assert question["affects"]
        assert question["raised_by"]
        assert "answer" not in question


def test_06_the_contested_label_carries_the_repositorys_own_conflict():
    """
    DEFENCE is the label the repository already flagged. The conflict is not restated
    from model knowledge — it is cited to the protocol section that raised it.
    """
    questions = {q["id"]: q for q in _spec()["open_questions"]}
    assert "DEFENCE" in questions["Q2"]["affects"]
    assert "SHOT_ANNOTATION_PROTOCOL.md" in questions["Q2"]["raised_by"]
    protocol = _src(PROTOCOL)
    assert "definitionally contested" in protocol or "not one" in protocol


def test_07_defence_has_no_boundary_ruling_in_the_protocol():
    """
    A finding, pinned: the most contested label is the only one with no ruling in the
    protocol's ambiguous-case table.
    """
    entries = {e["label"]: e for e in _spec()["labels"]}
    assert entries["DEFENCE"]["boundary_cases"] == []
    assert any(entries[label]["boundary_cases"] for label in TARGETS)


# ============================================================ 2. THE VOCABULARY
def test_08_other_exists_and_means_outside_the_taxonomy():
    """§17.D."""
    assert ANN.OTHER in ANN.annotation_labels()
    assert "not one of the seven" in ANN.LABEL_MEANING[ANN.OTHER]


def test_09_unclear_exists_and_means_cannot_determine():
    """§17.E."""
    assert ANN.UNCLEAR in ANN.annotation_labels()
    assert "cannot be reliably determined" in ANN.LABEL_MEANING[ANN.UNCLEAR]


def test_10_other_and_unclear_are_distinct():
    """§17.F. Different states, different meanings, different reasons."""
    assert ANN.OTHER != ANN.UNCLEAR
    assert ANN.LABEL_MEANING[ANN.OTHER] != ANN.LABEL_MEANING[ANN.UNCLEAR]
    # OTHER takes no reason; UNCLEAR requires one.
    assert _annotation(ANN.OTHER, "r")["unclear_reason"] is None
    try:
        _annotation(ANN.UNCLEAR, "r")
    except ANN.AnnotationError:
        pass
    else:
        raise AssertionError("UNCLEAR was accepted without a reason")


def test_11_not_a_shot_exists():
    """§17.G."""
    assert ANN.NOT_A_SHOT in ANN.annotation_labels()
    assert _annotation(ANN.NOT_A_SHOT, "r")["ground_truth_label"] == ANN.NOT_A_SHOT


def test_12_unclear_carries_the_protocols_two_reasons():
    """
    The brief asks for one UNCLEAR; the protocol already splits it into AMBIGUOUS and
    UNOBSERVABLE. Keeping the finer split as a required reason preserves both.
    """
    assert set(ANN.UNCLEAR_REASONS) == {"AMBIGUOUS", "UNOBSERVABLE"}
    protocol = _src(PROTOCOL)
    for reason in ANN.UNCLEAR_REASONS:
        assert reason in protocol, reason
    record = _annotation(ANN.UNCLEAR, "r", reason="UNOBSERVABLE")
    assert record["unclear_reason"] == "UNOBSERVABLE"


def test_13_the_decline_states_never_reach_the_production_taxonomy():
    """§17.H. The whole point of separating the vocabularies."""
    with io.open(TAXONOMY, encoding="utf-8") as handle:
        taxonomy = json.load(handle)
    declared = set(taxonomy.get("labels") or {})
    for label in ANN.NON_STROKE_LABELS:
        assert label not in declared, label
    assert tuple(taxonomy["active_label_set"]["labels"]) == ("SHOT_CANDIDATE",)
    from src.components import shot_classification as SC
    for label in ANN.NON_STROKE_LABELS:
        assert label not in SC.ACTIVE_LABELS, label


def test_14_the_menu_is_composed_not_written_down():
    """A class added to the specification reaches the reviewer without a second edit."""
    code = _code_only(SERVICE)
    block = code.split("def annotation_labels(")[1].split("\ndef ")[0]
    assert "stroke_labels()" in block
    for label in TARGETS:
        assert f'"{label}"' not in code, label


# ============================================================ 3. INDEPENDENCE
def test_15_ground_truth_requires_an_explicit_annotation_action():
    """§17.I, §8. There is no path that produces a label without a caller supplying one."""
    for annotator in ("", "   ", None):
        try:
            ANN.annotate("ce_x", "a", "SMASH", annotator)
        except ANN.AnnotationError:
            continue
        raise AssertionError(f"an annotation was accepted with annotator={annotator!r}")


def test_16_no_classifier_output_can_become_ground_truth():
    """AST, not substrings: the banned shape is an assignment, not a word."""
    tree = ast.parse(_src(SERVICE))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Dict):
            continue
        for key, value in zip(node.keys, node.values):
            if isinstance(key, ast.Constant) and key.value == "ground_truth_label":
                source = ast.unparse(value)
                for forbidden in ("classification", "decision", "predicted",
                                  "event.get", "top_candidate"):
                    assert forbidden not in source, source


def test_17_the_packet_keeps_the_two_answers_apart():
    """§7. Separate blocks, and the human's is empty."""
    events = _events()
    packet = ANN.review_packet(events[0], "upload_1855839a44")
    assert packet["classifier"]["label"] == "SHOT_CANDIDATE"
    assert packet["ground_truth"]["label"] is None
    assert packet["ground_truth"]["state"] == ANN.NOT_ANNOTATED
    assert packet["classifier"] is not packet["ground_truth"]


def test_18_nothing_preselects_the_ground_truth_from_the_classifier():
    """§17.M. Checked on the code, because a default is invisible in the output."""
    code = _code_only(SERVICE)
    block = code.split("def review_packet(")[1].split("\ndef ")[0]
    ground = block.split('"ground_truth"')[1].split('"menu"')[0]
    for forbidden in ("classifier", "event.get(\"label\")", "top_candidate"):
        assert forbidden not in ground, forbidden


def test_19_the_annotation_record_carries_its_provenance():
    """§8, §12."""
    events = _events()
    record = ANN.annotate(events[0]["event_id"], "upload_1855839a44", "SMASH",
                          "reviewer_a", event=events[0])
    for field in ("event_id", "analysis_id", "ground_truth_label", "annotator_id",
                  "annotation_timestamp", "annotation_version", "reviewer_kind",
                  "attribution_state", "evidence_level", "feature_completeness_ratio",
                  "feature_count", "taxonomy_version"):
        assert field in record, field
    assert record["annotator_id"] == "reviewer_a"
    assert record["annotation_version"] == "stroke_annotation/1"


def test_20_a_missing_measurement_is_not_written_as_zero():
    """§12."""
    record = ANN.annotate("ce_x", "a", "SMASH", "r", event={"event_id": "ce_x"})
    assert record["feature_completeness_ratio"] is None
    assert record["feature_count"] is None
    assert record["player_track_id"] is None
    assert record["feature_count"] != 0


# ============================================================ 4. MULTI-ANNOTATOR
def test_21_multiple_annotations_coexist_for_one_event():
    """§17.J."""
    first = _annotation("SMASH", "reviewer_a")
    second = _annotation("SMASH", "reviewer_b")
    out = ANN.agreement([first, second])
    assert out["independent_human_reviewers"] == 2
    assert out["status"] == ANN.AGREEMENT
    assert out["agreed_label"] == "SMASH"


def test_22_disagreement_is_preserved():
    """§17.K."""
    out = ANN.agreement([_annotation("SMASH", "reviewer_a"),
                         _annotation("DRIVE", "reviewer_b")])
    assert out["status"] == ANN.DISAGREEMENT
    assert out["agreed_label"] is None
    assert set(out["distinct_labels"]) == {"SMASH", "DRIVE"}
    assert out["by_annotator"] == {"reviewer_a": "SMASH", "reviewer_b": "DRIVE"}


def test_23_no_majority_is_ever_taken():
    """
    §17.L. Two SMASH and one DRIVE is a DISAGREEMENT, not a SMASH. Taking the mode here
    would quietly become the adjudication policy nobody approved.
    """
    out = ANN.agreement([_annotation("SMASH", "a"), _annotation("SMASH", "b"),
                         _annotation("DRIVE", "c")])
    assert out["status"] == ANN.DISAGREEMENT
    assert out["agreed_label"] is None
    # THE BAN IS ON TAKING A MAJORITY, not on the word. NO_AUTOMATIC_ADJUDICATION states
    # "No majority is taken" precisely in order to refuse it, and a substring scan flags
    # the refusal. Checked on the AST instead: no counting-and-picking call anywhere.
    tree = ast.parse(_src(SERVICE))
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            called = ast.unparse(node.func)
            for forbidden in ("Counter", "most_common", "mode", "median", "argmax"):
                assert forbidden not in called, called


def test_24_one_reviewer_is_not_measurable_never_agreement():
    out = ANN.agreement([_annotation("SMASH", "a")])
    assert out["status"] == ANN.NOT_MEASURABLE
    assert out["agreed_label"] is None
    assert "two independent human reviewers" in out["reason"]


def test_25_a_model_assisted_annotation_does_not_count_as_independent():
    assisted = ANN.annotate("ce_x", "a", "SMASH", "bot",
                            reviewer_kind=ANN.MODEL_ASSISTED)
    out = ANN.agreement([_annotation("SMASH", "reviewer_a"), assisted])
    assert out["independent_human_reviewers"] == 1
    assert out["status"] == ANN.NOT_MEASURABLE
    assert out["model_assisted_excluded"] == 1


# ============================================================ 5. DECISION RULES
def test_26_a_non_candidate_event_cannot_be_given_a_stroke_class():
    """§10.A. The reviewer is directed to NOT_A_SHOT or UNCLEAR instead."""
    out = ANN.stroke_labels_permitted({"event_id": "ce_x", "label": None})
    assert out["eligible"] is False
    assert set(out["available_labels"]) == {ANN.NOT_A_SHOT, ANN.UNCLEAR}
    for label in TARGETS:
        assert label not in out["available_labels"], label


def test_27_a_candidate_event_offers_the_full_menu():
    out = ANN.stroke_labels_permitted({"event_id": "ce_x", "label": "SHOT_CANDIDATE"})
    assert out["eligible"] is True
    assert set(out["available_labels"]) == set(ANN.annotation_labels())


def test_28_an_invalid_label_is_refused_not_coerced():
    """§10.E. Silently mapping to the nearest valid label is the failure mode."""
    for label in ("SMASH_HARD", "smash", "LOB", "PUSH", ""):
        try:
            _annotation(label, "r")
        except ANN.AnnotationError:
            continue
        raise AssertionError(f"{label!r} was accepted")


# ============================================================ 6. REUSE
def test_29_annotation_uses_the_canonical_events():
    """§17.N, §17.O."""
    code = _code_only(SERVICE)
    assert "shot_event_service" in code
    for forbidden in ("experimental_analytics", "_block(", "frame_records(",
                      "contact_event_attribution"):
        assert forbidden not in code, forbidden


def test_30_no_duplicate_player_resolver():
    """§17.P."""
    code = _code_only(SERVICE)
    for forbidden in ("PRR.resolve", "VD.resolve", "APS.search", "resolve_all",
                      "player_display_service"):
        assert forbidden not in code, forbidden


def test_31_existing_feature_values_are_reused_not_recomputed():
    """§17.Q."""
    tree = ast.parse(_src(SERVICE))
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            assert node.func.attr not in ("atan2", "hypot", "degrees", "sqrt", "round"), \
                ast.unparse(node)
    events = _events()
    record = ANN.annotate(events[0]["event_id"], "a", "SMASH", "r", event=events[0])
    assert record["feature_completeness_ratio"] == events[0]["feature_completeness_ratio"]
    assert record["feature_count"] == events[0]["features_measured"]


def test_32_no_new_stroke_classifier_was_created():
    """§17.R, §18."""
    tree = ast.parse(_src(SERVICE))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Compare):
            continue
        source = ast.unparse(node)
        for name in ("angle", "speed", "velocity", "height", "shuttle_y",
                     "displacement", "curvature", "direction_change"):
            assert name not in source, source
    code = _code_only(SERVICE)
    for forbidden in ("fit(", "predict_proba", "sklearn", "torch", "classify("):
        assert forbidden not in code, forbidden


# ============================================================ 7. TAXONOMY UNCHANGED
def test_33_active_labels_is_unchanged():
    """§17.S."""
    from src.components import shot_classification as SC
    assert SC.ACTIVE_LABELS == ("SHOT_CANDIDATE",)
    taxonomy = json.load(io.open(TAXONOMY, encoding="utf-8"))
    assert tuple(taxonomy["active_label_set"]["labels"]) == ("SHOT_CANDIDATE",)


def test_34_every_target_label_is_still_inactive():
    declared = STK.declared_labels()
    for label in TARGETS:
        assert declared.get(label) == "INACTIVE", label
    assert DS.activation_report()["activated"] == []


def test_35_serve_remains_inactive_and_subtypes_undeclared():
    """§17.T, §17.U."""
    declared = STK.declared_labels()
    assert declared.get("SERVE") == "INACTIVE"
    for label in SERVE_SUBTYPES:
        assert label not in declared, label


def test_36_this_module_never_writes_the_taxonomy():
    code = _code_only(SERVICE)
    assert "SHOT_LABEL_TAXONOMY" not in code
    assert "json.dump" not in code
    assert "active_label_set" not in code


def test_37_validation_status_is_unchanged():
    """§17.V."""
    evaluation = json.load(io.open(os.path.join(ROOT, "SHOT_EVALUATION.json"),
                                   encoding="utf-8"))
    assert evaluation["status"] == "NOT_MEASURED"
    assert ANN.readiness()["validation_status"] == "NOT_VALIDATED"


# ============================================================ 8. SHUTTLESET SEPARATE
def test_38_shuttleset_labels_do_not_define_project_labels():
    """§14. The mapping stays unapproved and never supplies a definition."""
    # The annotation service may READ the mapping's totals for a readiness roll-up; what
    # it may not do is take a definition from it. So the scan is on the source labels and
    # their glosses, not on the import.
    code = _code_only(SERVICE)
    assert "SSET.target_label" not in code
    assert "mapping_status" not in code
    document = _spec()
    blob = json.dumps(document, ensure_ascii=False)
    for source in ("殺球", "挑球", "wrist smash", "passive drop"):
        assert source not in blob, source


def test_39_the_shuttleset_mapping_is_still_unapproved():
    mapping = SSET.mapping()
    assert mapping["approved"] is False
    totals = mapping["totals"]
    assert totals["requires_review"] == 11
    for entry in mapping["entries"]:
        if entry["mapping_status"] == SSET.REQUIRES_REVIEW:
            assert SSET.target_label(entry["source_label"]) is None


# ============================================================ 9. STATES SEPARATE
def test_40_the_seven_pipeline_states_are_never_collapsed():
    """§16."""
    assert len(ANN.PIPELINE_STATES) == 7
    assert len(set(ANN.PIPELINE_STATES)) == 7
    states = ANN.readiness()["states"]
    assert set(states) == set(ANN.PIPELINE_STATES)
    for state, held in states.items():
        assert held is False, state


def test_41_definition_approved_needs_both_approval_and_no_pending():
    code = _code_only(SERVICE)
    block = code.split("def readiness(")[1].split("\ndef ")[0]
    assert "approved" in block and "pending" in block


def test_42_annotation_available_is_false_with_no_annotations():
    ready = ANN.readiness([])
    assert ready["states"][ANN.ANNOTATION_AVAILABLE] is False
    assert ready["annotated_events"] == 0
    assert ready["pending_definitions"] == list(TARGETS)


# ============================================================ 10. CROSS-VIDEO
def test_43_cross_video_isolation_is_intact():
    """§17.W."""
    first = {e["event_id"] for e in SE.shot_events(
        PS.frame_records("upload_5f3b8c2ce1"))}
    second = {e["event_id"] for e in SE.shot_events(
        PS.frame_records("upload_1855839a44"))}
    assert first and second
    assert not (first & second)


def test_44_an_annotation_records_the_analysis_it_belongs_to():
    record = _annotation("SMASH", "r")
    assert record["analysis_id"] == "upload_x"
    assert record["event_id"] == "ce_x"


# ============================================================ 11. THE VIEW
def test_45_the_view_separates_the_two_answers():
    code = _code_only(VIEW)
    assert "CURRENT CLASSIFIER" in code
    assert "GROUND TRUTH" in code
    assert "ANN.review_packet(" in code


def test_46_the_view_states_it_is_not_protocol_compliant():
    """
    The panel shows the model output on the same screen, which the protocol forbids for a
    real annotation station. Saying so is the difference between a review surface and a
    ground-truth source.
    """
    # Searched over the PARSED string constants, not the raw source: the caption is
    # written as adjacent literals across three lines, so the sentence a reader sees
    # never appears contiguously in the file. Python folds them at parse time.
    strings = [node.value for node in ast.walk(ast.parse(_src(VIEW)))
               if isinstance(node, ast.Constant) and isinstance(node.value, str)]
    blob = "\n".join(strings)
    assert "SHOT_ANNOTATION_PROTOCOL.md" in blob
    assert "nothing here is written to the ground-truth corpus" in blob
    assert "requires a registered reviewer" in blob


def test_47_the_view_writes_no_annotation():
    code = _code_only(VIEW)
    assert "ANN.annotate(" not in code


def test_48_the_view_computes_no_statistic():
    code = _code_only(VIEW)
    for forbidden in ("sum(", "len([", "+= 1"):
        assert forbidden not in code, forbidden


def test_49_no_stroke_name_is_written_into_the_view():
    # NOT uppercased. A stroke label is UPPERCASE wherever it is written in this
    # repository, so comparing against the source as-written catches every real label
    # literal — and stops a lowercase dict key like `gate["defence"]` from looking like
    # one. Uppercasing the file destroyed exactly that distinction, which is the whole
    # signal the scan relies on.
    code = _code_only(VIEW)
    for label in TARGETS:
        assert f'"{label}"' not in code, label
        assert f"'{label}'" not in code, label


def test_50_the_view_renders_an_absent_measurement_as_a_dash():
    code = _code_only(VIEW)
    block = code.split("def _annotation(ctx)")[1].split("\ndef ")[0]
    assert "—" in block
    assert "or 0" not in block


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from _runner import main
    main(dict(globals()), "stroke_annotation_spec")
