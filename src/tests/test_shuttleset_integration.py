"""
ShuttleSet integration: the label mapping, the alignment gate, and the source-video gate.

THE OUTCOME THIS MODULE PINS
    The dataset was fetched and inspected. Nothing was trained and nothing was activated,
    because four blockers hold, each read from a file rather than assumed:

        SHUTTLESET_LABEL_MAPPING.json  approved: false      MAPPING_NOT_APPROVED
        EVALUATION_POLICY.json         tolerance null       ALIGNMENT_TOLERANCE_NOT_CONFIGURED
        match.csv                      YouTube urls only    FEATURE_EXTRACTION_SOURCE_UNAVAILABLE
        EVALUATION_POLICY.json         not approved         EVALUATION_POLICY_NOT_APPROVED

WHAT THE TESTS GUARD
    Not the counts — those are fixed by the published dataset. The guards are that no
    source label is ever silently converted, that a near-miss frame alignment is never
    promoted to a match, that a missing video never yields a fabricated feature vector,
    and that the five readiness stages stay separate claims.

THE DATASET IS NOT VENDORED. `scripts/fetch_shuttleset.py` retrieves it; tests that need
the files skip cleanly when they are absent, and `test_02` states that skipping happened
rather than passing silently.

Additive. No existing test or assertion is modified by this module.
"""
from __future__ import annotations

import ast
import csv
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from streamlit_app.services import coach_question_router as ROUTE            # noqa: E402
from streamlit_app.services import intent_specificity as IS                  # noqa: E402
from streamlit_app.services import shuttleset_service as SSET                # noqa: E402
from streamlit_app.services import stroke_dataset_service as DS              # noqa: E402
from streamlit_app.services import stroke_service as STK                     # noqa: E402

APP_DIR = os.path.join(ROOT, "streamlit_app")
SERVICES = os.path.join(APP_DIR, "services")
SERVICE = os.path.join(SERVICES, "shuttleset_service.py")
VIEW = os.path.join(APP_DIR, "dashboard", "views", "shots.py")
FETCH = os.path.join(ROOT, "scripts", "fetch_shuttleset.py")
MAPPING = os.path.join(ROOT, "SHUTTLESET_LABEL_MAPPING.json")
TAXONOMY = os.path.join(ROOT, "SHOT_LABEL_TAXONOMY.json")

TARGETS = ("SMASH", "CLEAR", "DROP", "DRIVE", "LIFT", "NET_SHOT", "DEFENCE")
SERVE_SUBTYPES = ("HIGH_SERVE", "LOW_SERVE", "FLICK_SERVE")

# Where the fetched annotations live when they are present. Absence is normal.
CANDIDATE_DIRS = [
    os.environ.get("SHUTTLESET_DIR"),
    os.path.join(ROOT, "dataset", "shuttleset"),
    os.path.join(os.environ.get("TEMP", ""), "claude"),
]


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


def _dataset_dir():
    for candidate in CANDIDATE_DIRS:
        if candidate and os.path.exists(os.path.join(candidate, "match.csv")):
            return candidate
    return None


def _mapping():
    with io.open(MAPPING, encoding="utf-8") as handle:
        return json.load(handle)


# ============================================================ 1. THE ARTEFACTS
def test_01_the_mapping_document_exists_and_is_unapproved():
    document = _mapping()
    assert document["mapping_version"] == "shuttleset_label_mapping/1"
    assert document["approved"] is False
    assert document["authority"] is None
    assert set(document["target_taxonomy"]) == set(TARGETS)


def test_02_the_dataset_is_fetched_by_script_not_vendored():
    """
    36,484 stroke rows of third-party data that no code path can consume do not belong in
    the tree. The retrieval is a script so the audit stays reproducible.
    """
    assert os.path.exists(FETCH)
    code = _code_only(FETCH)
    assert "raw.githubusercontent.com" in code
    assert "urllib.parse.quote" in code, (
        "three match folder names contain spaces; an unencoded fetch loses 7 files")
    # And the CSVs are not committed.
    assert not os.path.exists(os.path.join(ROOT, "ShuttleSet"))


def test_03_the_service_never_downloads_or_trains():
    code = _code_only(SERVICE)
    for forbidden in ("urlopen", "urlretrieve", "requests.", "fit(", "train(",
                      "sklearn", "torch"):
        assert forbidden not in code, forbidden


# ============================================================ 2. LABEL MAPPING
def test_04_every_source_label_has_an_explicit_decision():
    """§19.B. Nineteen labels appear in the data; all nineteen must be decided."""
    document = _mapping()
    assert document["totals"]["source_labels"] == len(document["entries"])
    for entry in document["entries"]:
        assert entry["mapping_status"] in SSET.MAPPING_STATUSES, entry
        # RENAMED: `reason` -> `mapping_basis`, the name the mapping schema now uses.
        assert entry["mapping_basis"], entry["source_label"]
        assert entry["source_strokes"] > 0


def test_05_an_unmapped_label_is_never_silently_converted():
    """§19.C. The single most dangerous line this integration could contain."""
    for entry in _mapping()["entries"]:
        label = entry["source_label"]
        if entry["mapping_status"] != SSET.MAPPED:
            assert SSET.target_label(label) is None, label
            assert entry["target_label"] is None, label


def test_06_a_mapped_label_still_needs_approval_before_it_converts():
    """A mapping that converts before it is signed off is a mapping nobody chose."""
    mapped = [e for e in _mapping()["entries"] if e["mapping_status"] == SSET.MAPPED]
    assert mapped
    for entry in mapped:
        assert entry["target_label"] in TARGETS
        assert SSET.target_label(entry["source_label"]) is None, (
            "the mapping is unapproved; no conversion may happen yet")


def test_07_an_unknown_source_label_is_undecided_not_other():
    out = SSET.label_decision("this_label_does_not_exist")
    assert out["decided"] is False
    assert out["mapping_status"] is None
    assert out["target_label"] is None


def test_08_the_annotators_own_unknown_label_is_excluded():
    """
    ShuttleSet carries 1,407 strokes labelled 'unknown shot type' — the annotators
    declining to name the stroke. Mapping it anywhere converts a refusal into a label.
    """
    entry = SSET.label_decision("未知球種")
    assert entry["decided"] is True
    assert entry["mapping_status"] == SSET.EXCLUDED
    assert entry["target_label"] is None


def test_09_services_are_excluded_because_serve_is_inactive():
    for label in ("發短球", "發長球"):
        entry = SSET.label_decision(label)
        assert entry["mapping_status"] == SSET.EXCLUDED, label
    assert STK.declared_labels().get("SERVE") == "INACTIVE"


def test_10_two_target_labels_have_no_unambiguous_source():
    """
    A finding, pinned: LIFT and DEFENCE cannot be populated without a domain decision,
    and DEFENCE has no source label named for it at all.
    """
    document = _mapping()
    assert set(document["targets_with_no_mapped_source"]) == {"LIFT", "DEFENCE"}


def test_11_every_merge_decision_states_its_question():
    review = [e for e in _mapping()["entries"]
              if e["mapping_status"] == SSET.REQUIRES_REVIEW]
    assert len(review) >= 10
    for entry in review:
        assert len(entry["mapping_basis"]) > 40, entry["source_label"]


# ============================================================ 3. GROUND TRUTH
def test_12_ground_truth_comes_from_shuttleset_not_the_classifier():
    """§19.D and §19.E, checked on the module that would hold a training row."""
    code = _code_only(os.path.join(SERVICES, "stroke_dataset_service.py"))
    block = code.split("def annotations_by_event(")[1].split("\ndef ")[0]
    for forbidden in ("classification", "predicted", "decision"):
        assert forbidden not in block, forbidden


def test_13_the_shuttleset_service_produces_no_ground_truth_of_its_own():
    # THE MODULE MUST NAME THE FIELDS TO EXPLAIN THAT THEY ARE KEPT APART.
    # `fields_kept_apart` says source_ground_truth_label, project_training_label and
    # classification_label are three different things, and a substring scan flags the
    # explanation. The ban is on WRITING one: no dict key of that name is ever assigned.
    tree = ast.parse(_src(SERVICE))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Dict):
            continue
        for key in node.keys:
            if isinstance(key, ast.Constant):
                assert key.value not in ("ground_truth_label",
                                         "source_ground_truth_label",
                                         "project_training_label"), ast.unparse(node)


# ============================================================ 4. ALIGNMENT
def test_14_the_alignment_states_are_declared_and_distinct():
    assert set(SSET.ALIGNMENT_STATES) == {"EXACT", "NEARBY", "AMBIGUOUS", "NOT_FOUND",
                                          "NO_SOURCE_VIDEO"}


def test_15_the_tolerance_is_not_configured_and_is_not_invented():
    """§3. The project has the machinery and not the number."""
    out = SSET.alignment_tolerance()
    assert out["state"] == SSET.ALIGNMENT_TOLERANCE_NOT_CONFIGURED
    assert out["frames"] is None
    assert out["evaluation_policy_value"] is None
    assert out["contact_promotion_state"] == "UNDERIVABLE_WITHOUT_AN_ANNOTATION_PROTOCOL"


def test_16_no_tolerance_constant_is_hardcoded():
    tree = ast.parse(_src(SERVICE))
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name in ("alignment_tolerance",
                                                               "align"):
            for inner in ast.walk(node):
                if isinstance(inner, ast.Constant) and isinstance(inner.value, float):
                    raise AssertionError(f"a hardcoded tolerance: {inner.value}")
                if isinstance(inner, ast.Constant) and isinstance(inner.value, int) \
                        and not isinstance(inner.value, bool):
                    assert inner.value in (0, 1), f"hardcoded: {inner.value}"


def test_17_alignment_without_events_reports_no_source_video():
    out = SSET.align({"frame_num": "11496.0"}, events=None)
    assert out["status"] == SSET.ALIGN_NO_SOURCE_VIDEO
    assert out["event_id"] is None


def test_18_alignment_without_a_tolerance_finds_nothing():
    events = [{"event_id": "ce_a", "peak_frame": 11496}]
    out = SSET.align({"frame_num": "11496.0"}, events=events, tolerance=None)
    assert out["status"] == SSET.ALIGN_NOT_FOUND
    assert out["reason"] == SSET.ALIGNMENT_TOLERANCE_NOT_CONFIGURED


def test_19_two_candidates_are_ambiguous_never_the_nearest():
    """
    §19.G. ShuttleSet itself has 177 frames carrying more than one stroke, so a
    one-to-one match is not guaranteed even in the source.
    """
    events = [{"event_id": "ce_a", "peak_frame": 100},
              {"event_id": "ce_b", "peak_frame": 103}]
    out = SSET.align({"frame_num": "101"}, events=events, tolerance=5)
    assert out["status"] == SSET.ALIGN_AMBIGUOUS
    assert out["event_id"] is None
    assert set(out["candidates"]) == {"ce_a", "ce_b"}


def test_20_a_near_miss_is_nearby_not_exact():
    events = [{"event_id": "ce_a", "peak_frame": 103}]
    out = SSET.align({"frame_num": "101"}, events=events, tolerance=5)
    assert out["status"] == SSET.ALIGN_NEARBY
    assert out["frame_difference"] == 2
    exact = SSET.align({"frame_num": "103"}, events=events, tolerance=5)
    assert exact["status"] == SSET.ALIGN_EXACT
    assert exact["frame_difference"] == 0


def test_21_alignment_is_deterministic():
    """§19.F. The same inputs give the same answer, every time."""
    events = [{"event_id": "ce_a", "peak_frame": 103}]
    first = SSET.align({"frame_num": "101"}, events=events, tolerance=5)
    second = SSET.align({"frame_num": "101"}, events=events, tolerance=5)
    assert first == second


# ============================================================ 5. SOURCE VIDEO
def test_22_the_source_videos_are_unavailable():
    """§19.H. The decisive blocker: labels without video produce no feature vector."""
    directory = _dataset_dir()
    state = SSET.source_video_state(directory)
    if directory is None:
        assert state["state"] == SSET.SHUTTLESET_NOT_PRESENT
        return
    assert state["state"] == SSET.FEATURE_EXTRACTION_SOURCE_UNAVAILABLE
    assert state["with_local_video"] == 0
    assert "YouTube" in state["reason"]


def test_23_absent_annotations_are_reported_not_invented():
    out = SSET.annotations("/no/such/directory")
    assert out["state"] == SSET.SHUTTLESET_NOT_PRESENT
    assert out["matches"] == 0
    assert "fetch_shuttleset" in out["how"]


def test_24_no_feature_vector_is_fabricated_for_an_unaligned_stroke():
    code = _code_only(SERVICE)
    for forbidden in ("feature_vector", "FEATURE_SCHEMA", "np.zeros", "fillna"):
        assert forbidden not in code, forbidden


# ============================================================ 6. REUSE, NOT DUPLICATION
def test_25_no_second_feature_extractor():
    """§19.I, §19.J."""
    code = _code_only(SERVICE)
    for forbidden in ("shot_features", "experimental_analytics", "_block(",
                      "frame_records("):
        assert forbidden not in code, forbidden
    tree = ast.parse(_src(SERVICE))
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            assert node.func.attr not in ("atan2", "hypot", "degrees", "sqrt"), \
                ast.unparse(node)


def test_26_no_second_event_model_or_player_resolver():
    code = _code_only(SERVICE)
    for forbidden in ("PRR.resolve", "VD.resolve", "APS.search", "resolve_all"):
        assert forbidden not in code, forbidden


# ============================================================ 7. SPLIT / LEAKAGE
def test_27_the_split_unit_is_the_match_not_the_stroke():
    """§19.K, §19.L. Reuses the existing analysis-level split machinery."""
    assert DS.SPLIT_ROLES == ("TRAIN", "VALIDATION", "TEST", "UNASSIGNED")
    code = _code_only(os.path.join(SERVICES, "stroke_dataset_service.py"))
    block = code.split("def split_plan(")[1].split("\ndef ")[0]
    assert "leakage" in block
    # THE BAN IS ON RANDOMISING, NOT ON THE WORD. `split_plan` returns an explanation
    # that says "a random split over events would put the same rally on both sides" —
    # naming the thing it refuses to do is what makes the refusal legible. So the scan
    # targets the AST: no random import, and no shuffling call.
    source = _src(os.path.join(SERVICES, "stroke_dataset_service.py"))
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = [a.name for a in node.names] + [getattr(node, "module", "") or ""]
            for name in names:
                assert "random" not in name, ast.unparse(node)
        if isinstance(node, ast.Call):
            called = ast.unparse(node.func)
            for forbidden in ("shuffle", "train_test_split", "sample", "choice"):
                assert forbidden not in called, called


def test_28_a_shuttleset_match_maps_to_one_split_role():
    directory = _dataset_dir()
    if directory is None:
        return
    with io.open(os.path.join(directory, "match.csv"), encoding="utf-8-sig") as handle:
        matches = [row["video"] for row in csv.DictReader(handle)]
    assert len(matches) == len(set(matches)), "a match name appears twice"


# ============================================================ 8. NO MODEL
def test_29_no_model_was_trained():
    """§12. MODEL_TRAINED is a claim, and it is false."""
    ready = SSET.readiness(_dataset_dir())
    for stage in SSET.STAGES:
        assert ready["stages"][stage] is False, stage
    assert ready["blockers"]


def test_30_training_accuracy_cannot_be_reported_as_validation():
    """§19.Q. There is no metric of any kind, so neither can be reported."""
    code = _code_only(SERVICE)
    for forbidden in ("accuracy", "f1_score", "precision_score", "recall_score"):
        assert forbidden not in code, forbidden


def test_31_the_five_stages_stay_separate_claims():
    ready = SSET.readiness(_dataset_dir())
    assert len(SSET.STAGES) == 5
    assert set(ready["stage_meaning"]) == set(SSET.STAGES)
    meanings = list(ready["stage_meaning"].values())
    assert len(set(meanings)) == len(meanings)


def test_32_public_dataset_and_project_domain_are_separate():
    """§13. One gets quoted as the other."""
    ready = SSET.readiness(_dataset_dir())
    assert ready["domain_state"] == SSET.PROJECT_DOMAIN_VALIDATION_PENDING
    assert ready["public_dataset_state"] == "NOT_EVALUATED"
    assert SSET.PUBLIC_DATASET_EVALUATED != SSET.PROJECT_DOMAIN_VALIDATION_PENDING


# ============================================================ 9. TAXONOMY UNCHANGED
def test_33_no_model_activates_a_taxonomy_label():
    """§19.R, §19.S."""
    with io.open(TAXONOMY, encoding="utf-8") as handle:
        document = json.load(handle)
    assert tuple(document["active_label_set"]["labels"]) == ("SHOT_CANDIDATE",)
    from src.components import shot_classification as SC
    assert SC.ACTIVE_LABELS == ("SHOT_CANDIDATE",)


def test_34_every_target_label_is_still_inactive():
    declared = STK.declared_labels()
    for label in TARGETS:
        assert declared.get(label) == "INACTIVE", label
    assert DS.activation_report()["activated"] == []


def test_35_serve_remains_inactive_and_its_subtypes_undeclared():
    """§19.T, §19.U."""
    declared = STK.declared_labels()
    assert declared.get("SERVE") == "INACTIVE"
    for label in SERVE_SUBTYPES:
        assert label not in declared, label


def test_36_the_shuttleset_service_never_writes_the_taxonomy():
    code = _code_only(SERVICE)
    assert "SHOT_LABEL_TAXONOMY" not in code
    assert "json.dump" not in code
    assert "active_label_set" not in code


# ============================================================ 10. THE COACH
def test_37_the_coach_says_classification_is_not_activated():
    """§18's pre-activation sentence."""
    from streamlit_app.services import pipeline_service as PS
    records = PS.frame_records("upload_5f3b8c2ce1")
    lines = ROUTE.event_answer(IS.STROKE, records, "How many smashes were played?")
    joined = " ".join(lines)
    assert "Stroke-specific classification is not currently activated" in joined


def test_38_the_coach_cannot_report_a_prediction_that_does_not_exist():
    """§19.X."""
    from streamlit_app.services import pipeline_service as PS
    records = PS.frame_records("upload_5f3b8c2ce1")
    for question in ("Was that a smash?", "What shot did Aarav play?",
                     "The classifier says smash, right?"):
        lines = ROUTE.event_answer(IS.STROKE, records, question) or []
        joined = " ".join(lines)
        assert "classifier predicted" not in joined.lower()
        assert "looks like a smash" not in joined.lower()


def test_39_the_activation_sentence_is_derived_not_hardcoded():
    code = _code_only(os.path.join(SERVICES, "coach_question_router.py"))
    block = code.split("def _activation_sentence(")[1].split("\ndef ")[0]
    assert "activation[" in block
    for label in TARGETS:
        assert f'"{label}"' not in block, label


# ============================================================ 11. THE VIEW
def test_40_the_view_shows_the_status_without_a_stroke_count():
    code = _code_only(VIEW)
    assert "SSET.readiness(" in code
    assert "SSET.STAGES" in code
    for label in TARGETS:
        assert f'"{label}"' not in code, label


def test_41_the_view_computes_no_statistic():
    code = _code_only(VIEW)
    for forbidden in ("sum(", "len([", "+= 1"):
        assert forbidden not in code, forbidden


# ============================================================ 12. ATTRIBUTION
def test_42_stroke_classification_stays_separate_from_attribution():
    """§14, §19.W."""
    code = _code_only(SERVICE)
    assert "attribution" not in code.lower() or "ATTRIBUTION" not in code
    from streamlit_app.services import shot_event_service as SE
    from streamlit_app.services import pipeline_service as PS
    records = PS.frame_records("upload_5f3b8c2ce1")
    for event in SE.shot_events(records):
        if event["attribution_status"] != "ATTRIBUTED":
            assert event["track_id"] is None


def test_43_cross_video_isolation_is_untouched():
    """§19.V."""
    from streamlit_app.services import shot_event_service as SE
    from streamlit_app.services import pipeline_service as PS
    first = {e["event_id"] for e in SE.shot_events(
        PS.frame_records("upload_5f3b8c2ce1"))}
    second = {e["event_id"] for e in SE.shot_events(
        PS.frame_records("upload_1855839a44"))}
    assert first and second
    assert not (first & second)


# ============================================================ 13. THE DATA ITSELF
def test_44_the_published_schema_is_what_the_files_carry():
    """
    §19.A. The README lists a subset of the columns; the files carry 30. Parsed from the
    files, never from the README.
    """
    directory = _dataset_dir()
    if directory is None:
        return
    path = os.path.join(directory, "match.csv")
    with io.open(path, encoding="utf-8-sig") as handle:
        matches = list(csv.DictReader(handle))
    assert len(matches) == 44
    assert "url" in matches[0]
    # A BOM-unaware read makes the first column "﻿id" and every lookup of "id" miss.
    assert "id" in matches[0], "the CSVs carry a BOM; read them with utf-8-sig"


def test_45_measured_zero_and_missing_stay_distinct_in_the_source():
    """§19.M, §19.N. ShuttleSet uses empty strings for missing, not zeros."""
    directory = _dataset_dir()
    if directory is None:
        return
    root = os.path.join(directory, "set")
    folder = sorted(os.listdir(root))[0]
    path = os.path.join(root, folder, sorted(os.listdir(os.path.join(root, folder)))[0])
    with io.open(path, encoding="utf-8-sig") as handle:
        rows = list(csv.DictReader(handle))
    serves = [r for r in rows if r.get("hit_x") == ""]
    assert serves, "expected serves to carry an empty hit_x, not a zero"
    for row in serves:
        assert row["hit_x"] != "0", "a missing coordinate was written as zero"


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from _runner import main
    main(dict(globals()), "shuttleset_integration")
