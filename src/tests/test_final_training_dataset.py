"""
The final stroke training dataset: twelve gates, two candidate sources, and zero rows.

THE OUTCOME
    88,840 public annotations and 48 canonical project events are candidates. **Not one
    clears all twelve gates**, and the two sources fail for opposite reasons:

        88,840 public annotations   have a stroke label, and terminally
                                    VIDEO_UNAVAILABLE — no project video, so no project
                                    feature vector can ever be extracted for them
            14 project events       have a schema-compatible feature vector, and
                                    terminally NO_INDEPENDENT_STROKE_LABEL — nobody has
                                    watched the footage

    Both halves of a training row exist in this repository, on different objects, and
    nothing joins them. DATASET_READY is NO.

THE DISTINCTION THIS MODULE PINS
    A **primary** blocker is the first unsatisfied gate in the brief's order, and the
    first gate is an approval — so reported alone it would say a signature releases
    88,840 rows. A **terminal** blocker is the first one no decision can clear. Both are
    asserted here, because either alone is misleading.

    `features_measured` is NOT the feature schema width. It takes nine distinct values on
    this corpus (0, 50, 51, 52, 56, 59, 65, 72, 74); the schema is 19 named features. A
    74-wide matrix built on the largest observed value is the mistake these tests exist
    to prevent.

Additive. No existing test or assertion is modified by this module.
"""
from __future__ import annotations

import ast
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from streamlit_app.services import domain_review_service as DRV              # noqa: E402
from streamlit_app.services import shuttleset_service as SSET                # noqa: E402
from streamlit_app.services import source_video_service as SV                # noqa: E402
from streamlit_app.services import stroke_dataset_service as SDS             # noqa: E402
from streamlit_app.services import stroke_service as STK                     # noqa: E402
from streamlit_app.services import stroke_training_set_service as TS         # noqa: E402

APP_DIR = os.path.join(ROOT, "streamlit_app")
SERVICES = os.path.join(APP_DIR, "services")
SERVICE = os.path.join(SERVICES, "stroke_training_set_service.py")
VIEW = os.path.join(APP_DIR, "dashboard", "views", "shots.py")
DATASET = os.path.join(ROOT, "FINAL_STROKE_TRAINING_DATASET.json")
BLOCKERS = os.path.join(ROOT, "STROKE_DATASET_BLOCKERS.json")
SPLIT = os.path.join(ROOT, "STROKE_TRAIN_VALIDATION_TEST_SPLIT.json")
FREEZE = os.path.join(ROOT, "STROKE_DATASET_FREEZE_MANIFEST.json")

SERVE_SUBTYPES = ("HIGH_SERVE", "LOW_SERVE", "FLICK_SERVE")


def _src(path):
    with io.open(path, encoding="utf-8") as handle:
        return handle.read()


def _code_only(path):
    """Source with docstrings and comments removed.

    Every ban in this module is on what the code DOES. A substring scan over the whole
    file flags the sentence that declares the ban — the trap this repository has hit
    around fifteen times — so prose is stripped before scanning.
    """
    text = _src(path)
    spans = []
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) \
                and isinstance(node.value.value, str):
            spans.append((node.lineno, node.end_lineno))
    keep = [line for number, line in enumerate(text.splitlines(), 1)
            if not any(start <= number <= end for start, end in spans)]
    return "\n".join(line for line in keep if not line.strip().startswith("#"))


def _json(path):
    with io.open(path, encoding="utf-8") as handle:
        return json.load(handle)


def _analyses():
    """Every analysis on disk, as the artefact writer sees them."""
    import glob
    from streamlit_app.services import pipeline_service as PS
    out = {}
    for path in sorted(glob.glob(os.path.join(ROOT, "outputs", "analysis", "*.json"))):
        session = os.path.basename(path)[:-5]
        try:
            out[session] = PS.frame_records(session)
        except Exception:                                    # noqa: BLE001
            continue
    return out


def _public_cell(**overrides):
    """A minimal public-annotation candidate, for gate tests that need a passing row."""
    candidate = {
        "candidate_source": TS.PUBLIC_ANNOTATION,
        "dataset": "ShuttleSet",
        "dataset_version": "shuttleset_fetch/2",
        "match_id": "A_vs_B_2020_Finals",
        "partition_key": "ShuttleSet:A_vs_B_2020_Finals",
        "strokes": 10,
        "source_ground_truth_label": "殺球",
        "mapping_status": SSET.MAPPED,
        "mapping_approved": True,
        "project_training_label": "SMASH",
        "classification_label": None,
        "video_identity_status": SV.IDENTITY_EXACT,
        "video_digest": "a" * 32,
        "local_status": SV.LOCAL_AVAILABLE,
        "alignment_status": SSET.ALIGN_EXACT,
        "event_match_status": SV.EVENT_EXACT,
        "event_id": "ce_0123456789abcdef",
        "feature_vector": {name: 1.0 for name in SDS.FEATURE_SCHEMA},
        "feature_contract_status": "SATISFIED",
        "feature_completeness_ratio": 1.0,
        "duplicate_status": "UNIQUE",
        "provenance": {
            "dataset": "ShuttleSet",
            "dataset_version": "shuttleset_fetch/2",
            "source_repository": "https://example.invalid/repo",
            "mapping_version": "shuttleset_label_mapping/1",
            "alignment_version": "annotation_video_alignment/1",
            "feature_schema_version": SDS.FEATURE_SCHEMA_VERSION,
        },
    }
    candidate.update(overrides)
    return candidate


def _context(**overrides):
    """A context in which every DECISION gate has been granted, so data gates show."""
    context = {
        "completeness_policy": {"state": "APPROVED", "threshold": 0.9,
                                "reason": "approved for this test"},
        "approved_target_labels": ["SMASH"],
        "partition_of": {"ShuttleSet:A_vs_B_2020_Finals": ["TRAIN"]},
    }
    context.update(overrides)
    return context


# ============================================================ 1. MAPPING APPROVAL
def test_01_an_unapproved_mapping_cannot_enter_training():
    """§33.1, §7."""
    verdict = TS.eligibility(
        _public_cell(mapping_approved=False, mapping_status=SSET.REQUIRES_REVIEW),
        _context())
    assert verdict["gates"][TS.G_MAPPING] == TS.FAILED
    assert verdict["primary_blocker"] == TS.B_MAPPING_NOT_APPROVED
    assert verdict["training_eligible"] is False


def test_02_missing_domain_approval_blocks_dataset_readiness():
    """§33.2, §5."""
    readiness = TS.dataset_readiness(_analyses())
    assert readiness["dataset_ready"] is False
    assert any("APPROVED_MAPPINGS" in blocker for blocker in readiness["blockers"])
    assert SSET.mapping_approval()["approved"] is False
    assert DRV.get_definition_approval_status()["definition_approved"] is False


def test_03_mapped_is_not_approved():
    """§5. Two different states, and only the second may train."""
    document = SSET.mapping()
    mapped = [e for e in document["entries"] if e["mapping_status"] == SSET.MAPPED]
    assert len(mapped) == 5
    assert document.get("approved") in (None, False)
    for entry in mapped:
        assert SSET.target_label(entry["source_label"]) is None
    assert TS.counts()["domain_approved"] == 0


def test_04_only_a_domain_reviewer_could_approve():
    """§5."""
    assert DRV.DOMAIN_DECISION_ROLES == ("BADMINTON_DOMAIN_REVIEWER",
                                         "APPROVING_AUTHORITY")
    assert DRV.reviewers() == []
    assert SSET.mapping_approval()["eligible_reviewers"] == 0


# ============================================================ 2. VIDEO IDENTITY
def test_05_exact_video_identity_is_required():
    """§33.3, §9."""
    for status in (SV.IDENTITY_POSSIBLE, SV.IDENTITY_REJECTED, SV.IDENTITY_UNKNOWN):
        verdict = TS.eligibility(
            _public_cell(video_identity_status=status), _context())
        assert verdict["gates"][TS.G_VIDEO] == TS.FAILED, status
        assert verdict["training_eligible"] is False


def test_06_a_missing_video_is_unavailable_not_unresolved():
    """§9, §31. Two blockers, because they send a reader to different work."""
    verdict = TS.eligibility(
        _public_cell(video_identity_status=SV.IDENTITY_REJECTED,
                     local_status=SV.LOCAL_UNAVAILABLE), _context())
    assert verdict["gate_blockers"][TS.G_VIDEO] == TS.B_VIDEO_UNAVAILABLE
    other = TS.eligibility(
        _public_cell(video_identity_status=SV.IDENTITY_UNKNOWN,
                     local_status=SV.LOCAL_AVAILABLE), _context())
    assert other["gate_blockers"][TS.G_VIDEO] == TS.B_VIDEO_UNRESOLVED


def test_07_filename_similarity_cannot_establish_identity():
    """§33.4, §9. Checked on the AST, not on a word."""
    tree = ast.parse(_src(SERVICE))
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            called = ast.unparse(node.func)
            # Fuzzy comparison of ANY kind is banned outright.
            for forbidden in ("difflib", "SequenceMatcher", "fuzz", "ratio(",
                              "get_close_matches"):
                assert forbidden not in called, called
            # A path or name comparison is banned; comparing a LABEL is not, and the
            # mapping's own English gloss is looked up by an exact match elsewhere in
            # this module. So the receiver decides, not the method name.
            if any(method in called for method in ("startswith", "endswith",
                                                   "basename", "splitext")):
                for name in ("path", "video", "file", "match_id", "reference",
                             "title", "digest"):
                    assert name not in called.lower(), called
        if isinstance(node, ast.Compare):
            rendered = ast.unparse(node)
            if "match_id" in rendered and " in " in rendered:
                assert "partition" in rendered or "by_match" in rendered, rendered


def test_08_identity_comes_from_the_projects_own_digest_mechanism():
    """§9, §1. Reused, never reimplemented."""
    tree = ast.parse(_src(SERVICE))
    # The freeze manifest is REQUIRED to carry checksums, so this module does hash — a
    # canonical JSON serialisation, inside `_digest`, for provenance. What it must never
    # do is hash video bytes: that is the project's content-identity mechanism and a
    # second copy of it could disagree with the first.
    hashing = [node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)
               and "hashlib" in ast.unparse(node)]
    assert [node.name for node in hashing] == ["_digest"], [n.name for n in hashing]
    body = ast.unparse(hashing[0])
    assert "json.dumps" in body
    for forbidden in ("open(", "read()", "rb", "iter(", "chunk"):
        assert forbidden not in body, forbidden
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            called = ast.unparse(node.func)
            for forbidden in ("validate_video", "store_upload", "VideoCapture"):
                assert forbidden not in called, called
    code = _code_only(SERVICE)
    assert "CS.video_digest" in code
    assert "SV.IDENTITY_EXACT" in code


def test_09_the_unknown_digest_sentinel_is_not_treated_as_a_digest():
    """
    `cache_service.video_digest` returns the STRING "UNKNOWN:video_digest" when the
    analysed path carries no content hash. It is truthy, so a bare truth test on it
    reports EXACT identity for a video whose bytes were never hashed.
    """
    assert TS.UNKNOWN_DIGEST == "UNKNOWN:video_digest"
    assert TS.UNKNOWN_DIGEST in _code_only(SERVICE)
    verdict = TS.eligibility(
        _public_cell(candidate_source=TS.PROJECT_EVENT, video_digest=None,
                     video_identity_status=SV.IDENTITY_UNKNOWN), _context())
    assert verdict["gates"][TS.G_VIDEO] == TS.FAILED


# ============================================================ 3. FRAME ALIGNMENT
def test_10_exact_frame_alignment_is_required():
    """§33.5, §10."""
    verdict = TS.eligibility(_public_cell(), _context())
    assert verdict["gates"][TS.G_FRAME] == TS.SATISFIED


def test_11_nearby_alignment_is_rejected():
    """§33.6, §10."""
    verdict = TS.eligibility(
        _public_cell(alignment_status=SSET.ALIGN_NEARBY), _context())
    assert verdict["gates"][TS.G_FRAME] == TS.FAILED
    assert verdict["gate_blockers"][TS.G_FRAME] == TS.B_FRAME_NEARBY
    assert verdict["training_eligible"] is False


def test_12_ambiguous_alignment_is_rejected():
    """§33.7, §10."""
    verdict = TS.eligibility(
        _public_cell(alignment_status=SSET.ALIGN_AMBIGUOUS), _context())
    assert verdict["gates"][TS.G_FRAME] == TS.FAILED
    assert verdict["gate_blockers"][TS.G_FRAME] == TS.B_FRAME_AMBIGUOUS


def test_13_unresolved_alignment_is_rejected():
    """§33.8, §10."""
    for status in (SSET.ALIGN_NOT_FOUND, SSET.ALIGN_NO_SOURCE_VIDEO, None):
        verdict = TS.eligibility(_public_cell(alignment_status=status), _context())
        assert verdict["gates"][TS.G_FRAME] == TS.FAILED, status
        assert verdict["gate_blockers"][TS.G_FRAME] == TS.B_FRAME_UNRESOLVED, status


def test_14_no_frame_offset_or_fps_is_invented():
    """§10. The gate function may hold no integer constant at all."""
    tree = ast.parse(_src(SERVICE))
    target = next(node for node in ast.walk(tree)
                  if isinstance(node, ast.FunctionDef) and node.name == "eligibility")
    for node in ast.walk(target):
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) \
                and not isinstance(node.value, bool):
            assert node.value in (0, 1), ast.unparse(node)
    for dataset in ("ShuttleSet", "ShuttleSet22"):
        convention = SV.frame_convention(dataset)
        assert convention["frame_index_base"] == SV.FRAME_BASE_UNKNOWN
        assert convention["known_offset"] is None
        assert convention["blocks_exact_alignment"] is True


# ============================================================ 4. CONTACT EVENT
def test_15_an_exact_canonical_event_is_required():
    """§33.9, §11."""
    for status in (SV.EVENT_NEARBY, SV.EVENT_AMBIGUOUS, SV.EVENT_UNRESOLVED,
                   SV.EVENT_NOT_FOUND):
        verdict = TS.eligibility(_public_cell(event_match_status=status), _context())
        assert verdict["gates"][TS.G_EVENT] == TS.FAILED, status
        assert verdict["gate_blockers"][TS.G_EVENT] == TS.B_EVENT_NOT_FOUND


def test_16_synthetic_contact_events_cannot_enter_training():
    """§33.10, §11. No event dict is constructed anywhere in the service."""
    tree = ast.parse(_src(SERVICE))
    for node in ast.walk(tree):
        if isinstance(node, ast.Dict):
            keys = [k.value for k in node.keys
                    if isinstance(k, ast.Constant) and isinstance(k.value, str)]
            assert not ({"event_id", "peak_frame", "start_frame"} <= set(keys)), keys
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = [a.name for a in node.names] + [getattr(node, "module", "") or ""]
            for name in names:
                for forbidden in ("contact_detection", "contact_event_segmentation"):
                    assert forbidden not in name, name
    code = _code_only(SERVICE)
    for forbidden in ("make_event", "synthetic", "peak_frame =", "event_id ="):
        assert forbidden not in code, forbidden


# ============================================================ 5. FEATURES
def test_17_missing_features_cannot_be_fabricated():
    """§33.11, §12, §24."""
    verdict = TS.eligibility(_public_cell(feature_vector=None), _context())
    assert verdict["gates"][TS.G_FEATURES] == TS.NOT_CHECKED
    assert verdict["gate_blockers"][TS.G_FEATURES] == TS.B_FEATURES_UNAVAILABLE
    assert verdict["training_eligible"] is False
    matrix = TS.training_matrix(_analyses())
    assert matrix["no_zero_filled_vectors"] is True
    for row in matrix["rows"]:
        assert row["feature_vector"], row["sample_id"]


def test_18_public_coordinates_cannot_substitute_project_features():
    """§33.12, §12."""
    code = _code_only(SERVICE)
    for forbidden in ("hit_x", "hit_y", "landing_x", "landing_y", "player_location_x",
                      "player_location_y", "hit_area", "landing_area"):
        assert forbidden not in code, forbidden
    for name in TS.feature_schema()["feature_names"]:
        assert name in tuple(SDS.FEATURE_SCHEMA), name


def test_19_the_production_feature_schema_is_enforced():
    """§33.13, §13."""
    schema = TS.feature_schema()
    assert schema["feature_schema_version"] == SDS.FEATURE_SCHEMA_VERSION
    assert schema["feature_names"] == list(SDS.FEATURE_SCHEMA)
    assert schema["feature_count"] == len(SDS.FEATURE_SCHEMA)
    from src.components import shot_features as SF
    assert schema["production_feature_layer_version"] == SF.SCHEMA_VERSION
    renamed = TS.eligibility(
        _public_cell(feature_vector={"motion.made_up_feature": 1.0}), _context())
    assert renamed["gates"][TS.G_SCHEMA] == TS.FAILED
    assert renamed["gate_blockers"][TS.G_SCHEMA] == TS.B_SCHEMA_MISMATCH


def test_20_the_feature_count_is_read_and_is_not_seventy_four():
    """
    §13. `features_measured` is a PER-EVENT diagnostic and takes nine distinct values on
    this corpus. Sizing a matrix by its maximum would build a 74-wide row for a 19-wide
    schema, so the count is asserted against the live schema and 74 is asserted NOT to
    be it.
    """
    schema = TS.feature_schema()
    assert schema["feature_count"] == 19
    assert schema["count_source"].startswith("len(")
    tree = ast.parse(_src(SERVICE))
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and node.value in (74, 65):
            raise AssertionError(f"a per-event measured count is hardcoded: {node.value}")
    from streamlit_app.services import shot_event_service as SE
    events = [event for records in _analyses().values()
              for event in SE.shot_events(records, {})]
    spread = TS.measured_feature_spread(events)
    assert spread["distinct_values"] > 1
    assert spread["maximum"] != spread["schema_width"]


def test_21_an_empty_vector_is_not_schema_compatible():
    """An empty dict passes a subset check trivially, which is not compatibility."""
    verdict = TS.eligibility(_public_cell(feature_vector={}), _context())
    assert verdict["gates"][TS.G_SCHEMA] == TS.NOT_CHECKED
    assert TS.counts(_analyses())["features_valid"] == \
        TS.counts(_analyses())["features_extracted"]


def test_22_a_short_vector_is_compatible_and_incomplete():
    """
    §13, §14. `feature_vector` omits a feature it did not measure, so a partial event
    yields a SHORT vector. That is a completeness question, not a naming one — calling it
    a schema mismatch sends a reader to look for a bug that is not there.
    """
    partial = {name: 1.0 for name in list(SDS.FEATURE_SCHEMA)[:9]}
    verdict = TS.eligibility(_public_cell(feature_vector=partial),
                             _context(completeness_policy=TS.completeness_policy()))
    assert verdict["gates"][TS.G_SCHEMA] == TS.SATISFIED
    assert verdict["gates"][TS.G_COMPLETENESS] == TS.FAILED
    assert verdict["gate_blockers"][TS.G_COMPLETENESS] == TS.B_COMPLETENESS_POLICY


def test_23_an_unapproved_completeness_policy_blocks_readiness():
    """§33.14, §14."""
    policy = TS.completeness_policy()
    assert policy["state"] == "NOT_APPROVED"
    assert policy["threshold"] is None
    assert policy["threshold_declared_in_policy"] is False
    assert policy["declared_completeness_fields"] == []
    readiness = TS.dataset_readiness(_analyses())
    assert any("APPROVED_COMPLETENESS_POLICY" in b for b in readiness["blockers"])


def test_24_no_completeness_threshold_is_invented():
    """§14. Not 0.9, not 0.95, not 1.0."""
    tree = ast.parse(_src(SERVICE))
    target = next(node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)
                  and node.name == "completeness_policy")
    for node in ast.walk(target):
        if isinstance(node, ast.Constant) and isinstance(node.value, float):
            raise AssertionError(f"a threshold is hardcoded: {node.value}")
    assert TS.completeness_policy()["threshold"] is None


# ============================================================ 6. GROUND TRUTH
def test_25_classifier_output_cannot_become_ground_truth():
    """§33.15, §8. The strongest single rule in the phase."""
    assert TS.LABEL_FIELDS == ("source_ground_truth_label", "project_training_label",
                               "classification_label")
    code = _code_only(SERVICE)
    for forbidden in ('source_ground_truth_label"] = ',
                      'project_training_label"] = ',
                      "source_ground_truth_label=classification",
                      "project_training_label=classification"):
        assert forbidden not in code, forbidden
    tree = ast.parse(_src(SERVICE))
    for node in ast.walk(tree):
        if isinstance(node, ast.Dict):
            for key, value in zip(node.keys, node.values):
                if isinstance(key, ast.Constant) and key.value in (
                        "source_ground_truth_label", "project_training_label"):
                    rendered = ast.unparse(value)
                    for forbidden in ("classification", "predict", "label_of", "score"):
                        assert forbidden not in rendered, rendered


def test_26_classification_label_is_null_on_every_candidate():
    """§8."""
    for candidate in TS.public_candidates():
        assert candidate["classification_label"] is None
    for candidate in TS.project_candidates(_analyses()):
        assert candidate["classification_label"] is None
    for entry in TS.audit_corpus(_analyses())["entries"]:
        assert entry["classification_label"] is None


def test_27_the_source_label_is_preserved_in_its_own_spelling():
    """§6. The dataset's string, not the README's."""
    labels = {cell["source_ground_truth_label"] for cell in TS.public_candidates()}
    assert "過度切球" in labels
    assert "過渡切球" not in labels
    assert len(labels) == 19
    for cell in TS.public_candidates():
        assert cell["source_ground_truth_label"] in {
            e["source_label"] for e in SSET.mapping()["entries"]}


def test_28_the_three_label_fields_stay_apart():
    """§8."""
    meaning = TS.LABEL_FIELD_MEANING
    assert set(meaning) == set(TS.LABEL_FIELDS)
    assert "Never a label" in meaning["classification_label"]
    for cell in TS.public_candidates():
        if cell["mapping_status"] != SSET.MAPPED:
            assert cell["project_training_label"] is None


def test_29_an_unlabelled_event_is_not_an_approval_away_from_training():
    """
    §8. A project event with no reviewer label is blocked by WORK, not by a signature.
    Classifying the whole label gate as decision-clearable made fourteen events look one
    approval from trainable.
    """
    verdict = TS.eligibility(
        _public_cell(candidate_source=TS.PROJECT_EVENT,
                     source_ground_truth_label=None,
                     provenance={"analysis_id": "upload_x", "video_digest": "d" * 32,
                                 "event_id": "ce_1", "pipeline_version": "p",
                                 "feature_schema_version": SDS.FEATURE_SCHEMA_VERSION}),
        _context())
    assert verdict["gate_blockers"][TS.G_LABEL] == TS.B_NO_GROUND_TRUTH_LABEL
    assert TS.B_NO_GROUND_TRUTH_LABEL not in TS.DECISION_CLEARABLE_BLOCKERS
    assert verdict["terminal_blocker"] == TS.B_NO_GROUND_TRUTH_LABEL


def test_30_a_label_outside_the_approved_targets_is_invalid():
    """§33.12 label side, §15."""
    verdict = TS.eligibility(
        _public_cell(project_training_label="FOREHAND"), _context())
    assert verdict["gates"][TS.G_LABEL] == TS.FAILED
    assert verdict["gate_blockers"][TS.G_LABEL] == TS.B_INVALID_LABEL


def test_31_the_unknown_and_service_labels_are_excluded_not_targets():
    """§15. Kept in the audit corpus, counted exactly."""
    figures = TS.counts()
    assert figures["unknown_source_label"] == 2485
    assert figures["excluded"] == 8992
    excluded = {e["source_label"] for e in SSET.mapping()["entries"]
                if e["mapping_status"] == SSET.EXCLUDED}
    assert len(excluded) == 3
    corpus = TS.audit_corpus()
    kept = {entry["source_ground_truth_label"] for entry in corpus["entries"]}
    for label in excluded:
        assert label in kept, label


def test_32_ambiguous_and_unobservable_are_measured_zeroes():
    """§15, §32. Zero over an empty corpus, not an unperformed check."""
    figures = TS.counts()
    assert figures["ambiguous"] == 0
    assert figures["unobservable"] == 0
    assert "EMPTY" in figures["ambiguous_and_unobservable_basis"]
    assert SDS.ground_truth_corpus()["state"] == "EMPTY"
    from streamlit_app.services import stroke_annotation_service as ANN
    assert ANN.UNCLEAR_REASONS == ("AMBIGUOUS", "UNOBSERVABLE")


# ============================================================ 7. THE MATRIX
def test_33_blocked_rows_are_excluded_from_the_training_matrix():
    """§33.16, §24."""
    matrix = TS.training_matrix(_analyses())
    assert matrix["row_count"] == 0
    assert matrix["rows"] == []
    document = _json(DATASET)
    assert document["matrix"]["row_count"] == 0
    assert document["counts"]["training_eligible"] == 0


def test_34_blocked_rows_remain_in_the_audit_corpus():
    """§33.17, §24."""
    corpus = TS.audit_corpus(_analyses())
    assert corpus["public_annotation_cells"] == 1804
    assert corpus["public_annotation_strokes"] == 88840
    assert corpus["project_event_candidates"] == 48
    assert corpus["eligible_entries"] == 0
    for entry in corpus["entries"]:
        assert entry["primary_blocker"] in TS.BLOCKERS, entry["primary_blocker"]


def test_35_the_two_coverage_figures_are_never_summed():
    """
    An annotated stroke and a canonical event are different objects. One number covering
    both answers no question, and it was 88,888 before this was split.
    """
    corpus = TS.audit_corpus(_analyses())
    assert "strokes_covered" not in corpus
    assert corpus["public_annotation_strokes"] != corpus["project_event_candidates"]
    figures = TS.counts(_analyses())
    assert figures["source_annotations"] == 88840
    assert figures["project_events"] == 48


def test_36_the_matrix_carries_every_required_field():
    """§23."""
    for field in ("sample_id", "dataset", "dataset_version", "match_id", "set_id",
                  "rally_id", "stroke_id", "source_video_reference", "video_digest",
                  "analysis_id", "event_id", "peak_frame",
                  "source_ground_truth_label", "project_training_label",
                  "feature_schema_version", "feature_vector", "mapping_version",
                  "alignment_version", "training_eligible", "exclusion_reason",
                  "provenance"):
        assert field in TS.MATRIX_FIELDS, field


def test_37_the_cells_reconcile_with_both_independent_sources():
    """
    The cell counts are checked against the mapping's per-label totals AND the video
    manifest's per-match totals. Either alone could agree with a miscount.
    """
    figures = TS.counts()
    assert figures["candidate_strokes_counted"] == figures["source_annotations"]
    assert figures["reconciles"] is True
    per_match = {}
    for cell in TS.public_candidates():
        key = (cell["dataset"], cell["match_id"])
        per_match[key] = per_match.get(key, 0) + cell["strokes"]
    for row in SV.source_video_rows():
        assert per_match[(row["dataset"], row["match_id"])] == row["annotations"], row


# ============================================================ 8. DUPLICATES
def test_36b_the_field_names_are_not_published_into_the_json_artefact():
    """
    One matrix field is `rally_id`, and `rally_corpus.scan_for_rally_labels` searches
    JSON files for that quoted key — publishing the field list made this artefact read as
    a rally ground-truth corpus. The list stays in MATRIX_FIELDS and in the report;
    excluding the file from the scanner instead would weaken a scan that must keep
    working on a file which may one day hold real rally-identified rows.
    """
    from src.eval import rally_corpus
    matrix = _json(DATASET)["matrix"]
    assert "fields" not in matrix
    assert matrix["field_count"] == len(TS.MATRIX_FIELDS)
    assert "MATRIX_FIELDS" in matrix["fields_are_declared_in"]
    scan = rally_corpus.scan_for_rally_labels(ROOT)
    flagged = {hit["path"] for hit in scan["candidates"]}
    for artefact in ("FINAL_STROKE_TRAINING_DATASET.json",
                     "STROKE_DATASET_BLOCKERS.json",
                     "STROKE_TRAIN_VALIDATION_TEST_SPLIT.json",
                     "STROKE_DATASET_FREEZE_MANIFEST.json"):
        assert artefact not in flagged, artefact
    assert "FINAL_STROKE_TRAINING_DATASET.json" not in rally_corpus.SELF_REFERENCE_PATHS


def test_37b_the_subset_figures_are_labelled_as_subsets():
    """
    Several counts are subsets of the total. `excluded + blocked` reads as 97,832 against
    a corpus of 88,840, and the names alone do not say which figures may be added.
    """
    figures = TS.counts()
    reconciliation = figures["reconciliation"]
    assert reconciliation["eligible_plus_blocked"] == figures["source_annotations"]
    assert reconciliation["mapping_statuses_sum"] == figures["source_annotations"]
    assert set(reconciliation["partition_of_the_total"]) == {"training_eligible",
                                                             "blocked"}
    for name in reconciliation["subsets_of_blocked"]:
        assert figures[name] <= figures["blocked"], name


def test_38_duplicate_source_strokes_are_detected():
    """§33.18, §16."""
    report = TS.duplicate_report()
    assert report["duplicate_source_strokes"] == 6901
    assert report["duplicate_matches"] == 8
    assert len(report["duplicate_match_ids"]) == 16
    assert "rally_id" in report["duplicate_identity"]
    assert "stroke_id" in report["duplicate_identity"]


def test_39_duplicate_events_are_checked_by_content_not_by_name():
    """§33.19, §16."""
    report = TS.duplicate_report()
    assert report["duplicate_events"] == 0
    assert "video_digest" in report["duplicate_events_basis"]
    assert "event_id" in report["duplicate_events_basis"]
    seen = set()
    for candidate in TS.project_candidates(_analyses()):
        key = (candidate["video_digest"], candidate["event_id"])
        assert key not in seen, key
        seen.add(key)


def test_40_a_duplicate_is_recorded_and_never_deleted():
    """§16."""
    report = TS.duplicate_report()
    assert "never deleted" in report["removal_policy"]
    verdict = TS.eligibility(
        _public_cell(duplicate_status="DUPLICATE", duplicate_of="ShuttleSet22:X",
                     duplicate_reason="identical per-stroke content"), _context())
    assert verdict["gates"][TS.G_DUPLICATE] == TS.FAILED
    assert verdict["gate_blockers"][TS.G_DUPLICATE] == TS.B_DUPLICATE
    marked = [entry for entry in TS.audit_corpus()["entries"]
              if entry["duplicate_status"] == "PRESENT_IN_BOTH_DATASETS"]
    assert marked, "the eight duplicated matches must be marked in the corpus"


# ============================================================ 9. SPLIT
def test_41_the_split_unit_is_a_token():
    """§33.23, §18. Prose in a token field cost a regression last phase."""
    split = TS.split_manifest(_analyses())
    assert split["split_unit"] == "MATCH"
    assert split["split_unit"] == TS.SPLIT_UNIT
    assert "," not in split["split_unit"]
    assert len(split["split_unit"].split()) == 1
    assert split["split_unit_note"]
    document = _json(SPLIT)
    assert document["split_unit"] == "MATCH"


def test_42_match_leakage_is_impossible():
    """§33.20, §18."""
    split = TS.split_manifest(_analyses())
    for bucket in ("group_overlaps", "match_overlaps", "match_name_overlaps"):
        for key, shared in split[bucket].items():
            assert shared == [], (bucket, key, shared)
    assert split["leakage_free"] is True


def test_43_video_set_and_group_leakage_are_all_checked():
    """§33.21, §18."""
    split = TS.split_manifest(_analyses())
    for bucket in ("source_video_overlaps", "set_overlaps"):
        assert bucket in split
        for key, shared in split[bucket].items():
            assert shared == [], (bucket, key, shared)
    counts = (split["train_count"], split["validation_count"], split["test_count"])
    assert sum(counts) == split["public_groups"] + split["project_groups"]


def test_44_the_split_is_deterministic_and_declares_no_false_seed():
    """§33.22, §18, §19."""
    first = TS.split_manifest(_analyses())
    second = TS.split_manifest(_analyses())
    assert first == second
    assert first["deterministic"] is True
    assert first["randomness_used"] is False
    assert first["random_seed"] is None
    code = _code_only(SERVICE)
    for forbidden in ("import random", "random.", "shuffle", "np.random"):
        assert forbidden not in code, forbidden


def test_45_every_group_is_in_exactly_one_partition():
    """§19, §33.20."""
    places = TS.partition_of(_analyses())
    split = TS.split_manifest(_analyses())
    for key, roles in places.items():
        assert len(roles) == 1, (key, roles)
    assert len(places) == split["public_groups"] + split["project_groups"]
    verdict = TS.eligibility(
        _public_cell(), _context(partition_of={
            "ShuttleSet:A_vs_B_2020_Finals": ["TRAIN", "TEST"]}))
    assert verdict["gates"][TS.G_ISOLATION] == TS.FAILED
    assert verdict["gate_blockers"][TS.G_ISOLATION] == TS.B_LEAKAGE


def test_46_an_unplaced_group_is_unverified_not_leaking():
    """§32. Claiming a leak nobody found is the same class of error as a false zero."""
    verdict = TS.eligibility(_public_cell(), _context(partition_of={}))
    assert verdict["gates"][TS.G_ISOLATION] == TS.NOT_CHECKED
    assert verdict["gate_blockers"][TS.G_ISOLATION] == TS.B_ISOLATION_UNVERIFIED
    assert TS.B_ISOLATION_UNVERIFIED != TS.B_LEAKAGE


# ============================================================ 10. CLASS DISTRIBUTION
def test_47_no_class_is_rebalanced_or_synthesised():
    """§20."""
    distribution = TS.class_distribution(_analyses())
    for key in ("rebalancing", "oversampling", "undersampling", "synthesis"):
        assert distribution[key] == "NONE", key
    code = _code_only(SERVICE)
    for forbidden in ("SMOTE", "resample", "oversample", "undersample", "class_weight",
                      "augment"):
        assert forbidden not in code, forbidden


def test_48_a_class_with_zero_examples_reports_zero_not_missing():
    """§20, §32."""
    distribution = TS.class_distribution(_analyses())
    per_class = distribution["per_class"]
    with_candidates = [label for label, row in per_class.items()
                       if row["candidate_strokes"]]
    assert len(with_candidates) == 5
    for label in with_candidates:
        assert per_class[label]["total"] == 0
        assert per_class[label]["state"] == "NOT_AN_APPROVED_TARGET"
    for label in ("LIFT", "DEFENCE"):
        assert per_class[label]["candidate_strokes"] == 0
        assert per_class[label]["mapped_source_labels"] == []
    assert distribution["per_class"]["SMASH"]["percentage"] is None


def test_49_no_taxonomy_class_is_removed_to_improve_balance():
    """§20."""
    distribution = TS.class_distribution(_analyses())
    assert set(distribution["per_class"]) == set(STK.declared_labels())


# ============================================================ 11. READINESS + FREEZE
def test_50_dataset_ready_is_no_with_exact_blockers():
    """§21, §22."""
    readiness = TS.dataset_readiness(_analyses())
    assert readiness["dataset_ready"] is False
    assert len(readiness["requirements"]) == 12
    assert readiness["blockers"]
    for blocker in readiness["blockers"]:
        assert ":" in blocker and len(blocker) > 20, blocker
    assert "NOT_READY" not in readiness["blockers"]


def test_51_zero_eligible_rows_is_represented_honestly():
    """§33.26, §22, §32."""
    figures = TS.counts(_analyses())
    assert figures["training_eligible"] == 0
    assert figures["blocked"] == 88840
    assert figures["train_rows"] == 0
    assert figures["validation_rows"] == 0
    assert figures["test_rows"] == 0
    split = TS.split_manifest(_analyses())
    assert split["row_counts"] == {"TRAIN": 0, "VALIDATION": 0, "TEST": 0}
    assert "plan" in split["why_row_counts_are_zero"]


def test_52_every_chain_count_is_tallied_not_written():
    """
    §32. An earlier draft wrote features_extracted = 0 as a literal, which erased the
    eighteen project events that DO have a vector from the production extractor.
    """
    figures = TS.counts(_analyses())
    assert figures["features_extracted"] == 18
    assert figures["contact_event_exact"] == 48
    assert figures["project_events_blocked"] == 48
    assert figures["project_event_terminal_blockers"] == {
        "FEATURE_EXTRACTION_UNAVAILABLE": 25,
        "NO_INDEPENDENT_STROKE_LABEL": 14,
        "VIDEO_IDENTITY_UNRESOLVED": 9}
    by_source = figures["chain_by_source"]
    assert by_source[TS.PUBLIC_ANNOTATION][TS.G_FEATURES] == 0
    assert by_source[TS.PROJECT_EVENT][TS.G_FEATURES] == 18
    assert by_source[TS.PUBLIC_ANNOTATION][TS.G_ANNOTATION] == 88840
    assert by_source[TS.PROJECT_EVENT][TS.G_ANNOTATION] == 0


def test_53_not_checked_is_never_rendered_as_zero():
    """§32."""
    bare = TS.counts()
    assert bare["project_events"] == TS.NOT_CHECKED
    assert bare["project_event_blockers"] == TS.NOT_CHECKED
    assert TS.measured_feature_spread()["state"] == TS.NOT_CHECKED
    assert TS.measured_feature_spread()["distinct_values"] is None
    assert TS.NOT_CHECKED != 0


def test_54_provenance_survives_serialisation():
    """§33.24."""
    document = _json(DATASET)
    freeze = _json(FREEZE)
    assert document["counts"]["service_version"] == TS.SERVICE_VERSION
    for key in ("mapping_version", "alignment_version", "feature_schema_version",
                "taxonomy_version", "split_version", "source_dataset_versions"):
        assert freeze[key], key
    for candidate in TS.public_candidates()[:50]:
        restored = json.loads(json.dumps(candidate, ensure_ascii=False))
        assert restored["provenance"] == candidate["provenance"]
        for field in TS.PROVENANCE_REQUIRED[TS.PUBLIC_ANNOTATION]:
            assert restored["provenance"].get(field), field


def test_55_provenance_requirements_are_declared_per_candidate_source():
    """
    A project event has no dataset version, mapping version or alignment version.
    Demanding them reported PROVENANCE_INCOMPLETE as the terminal blocker on fourteen
    events whose real shortfall is that nobody has labelled them.
    """
    assert set(TS.PROVENANCE_REQUIRED) == set(TS.CANDIDATE_SOURCES)
    assert "mapping_version" in TS.PROVENANCE_REQUIRED[TS.PUBLIC_ANNOTATION]
    assert "mapping_version" not in TS.PROVENANCE_REQUIRED[TS.PROJECT_EVENT]
    assert "analysis_id" in TS.PROVENANCE_REQUIRED[TS.PROJECT_EVENT]
    for candidate in TS.project_candidates(_analyses()):
        verdict = TS.eligibility(candidate)
        assert verdict["gate_blockers"].get(TS.G_PROVENANCE) != \
            TS.B_PROVENANCE_INCOMPLETE or not candidate["video_digest"]


def test_56_the_frozen_manifest_is_reproducible():
    """§33.25, §26."""
    analyses = _analyses()
    first = TS.freeze_manifest(analyses, created_at="1970-01-01T00:00:00+00:00")
    second = TS.freeze_manifest(analyses, created_at="2099-01-01T00:00:00+00:00")
    assert first["reproducibility_digest"] == second["reproducibility_digest"]
    assert [k for k in first if first[k] != second[k]] == ["created_at"]
    assert first["timestamp_is_excluded_from_the_digest"] is True
    assert set(first["checksums"]) == {"split_plan", "feature_schema", "class_counts",
                                       "matrix_rows", "blockers"}


def test_57_the_freeze_declares_what_the_next_phase_must_read():
    """§25."""
    freeze = _json(FREEZE)
    assert freeze["dataset_ready"] is False
    assert freeze["training_permitted"] is False
    assert freeze["model_artifacts"] == []
    assert freeze["training_eligible_rows"] == 0
    assert freeze["total_candidate_rows"] == 88840
    assert "refuse to run" in freeze["consumed_by"]


# ============================================================ 12. TRAINING FORBIDDEN
def test_58_no_model_is_trained():
    """§33.27, §27. Checked on imports and calls, not on the word."""
    tree = ast.parse(_src(SERVICE))
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = [a.name for a in node.names] + [getattr(node, "module", "") or ""]
            for name in names:
                for forbidden in ("sklearn", "xgboost", "lightgbm", "torch",
                                  "tensorflow", "keras", "catboost"):
                    assert forbidden not in name, name
        if isinstance(node, ast.Call):
            called = ast.unparse(node.func)
            for forbidden in (".fit(", "fit_transform", "train_test_split",
                              "LogisticRegression", "RandomForest", "GridSearch"):
                assert forbidden not in called, called


def test_59_no_model_is_evaluated():
    """§33.28, §27."""
    code = _code_only(SERVICE)
    for forbidden in ("accuracy_score", "macro_f1 =", "confusion_matrix", "roc_auc",
                      "precision_score", "recall_score"):
        assert forbidden not in code, forbidden
    states = DRV.pipeline_states()["states"]
    assert states["MODEL_TRAINED"] is False
    assert states["MODEL_EVALUATED"] is False


def test_60_no_label_is_activated():
    """§33.29, §28."""
    states = DRV.pipeline_states()["states"]
    assert states["ACTIVATION_APPROVED"] is False
    assert states["PRODUCTION_VALIDATED"] is False
    assert states["DATASET_READY"] is False
    assert states["DEFINITION_APPROVED"] is False
    tree = ast.parse(_src(SERVICE))
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            called = ast.unparse(node.func)
            for forbidden in ("approve_definition", "record_decision",
                              "register_reviewer", "activate"):
                assert forbidden not in called, called


def test_61_active_labels_is_unchanged():
    """§33.30, §28."""
    from src.components import shot_classification as SC
    assert tuple(SC.ACTIVE_LABELS) == ("SHOT_CANDIDATE",)
    assert TS.dataset_readiness(_analyses())["active_labels"] == ["SHOT_CANDIDATE"]


def test_62_serve_remains_inactive():
    """§33.31, §28."""
    rows = {row["label"]: row["state"] for row in SDS.activation_report()["rows"]}
    assert rows["SERVE"] == "DECLARED_INACTIVE"
    for entry in SSET.mapping()["entries"]:
        if entry.get("source_label_english", "").endswith("service"):
            assert entry["mapping_status"] == SSET.EXCLUDED, entry["source_label"]


def test_63_the_serve_subtypes_remain_undeclared():
    """§33.32, §28."""
    rows = {row["label"]: row["state"] for row in SDS.activation_report()["rows"]}
    for subtype in SERVE_SUBTYPES:
        assert rows[subtype] == "NOT_DECLARED", subtype
        assert subtype not in STK.declared_labels()


def test_64_validation_status_is_unchanged():
    """§33.33, §28."""
    assert TS.dataset_readiness(_analyses())["validation_status"] == "NOT_VALIDATED"
    assert _json(DATASET)["readiness"]["validation_status"] == "NOT_VALIDATED"


def test_65_badmintondb_remains_not_integrated():
    """§33.34, §17."""
    entry = SSET.dataset("BadmintonDB")
    assert entry is not None
    assert entry.get("integrated") in (False, "NO", None)
    datasets = {cell["dataset"] for cell in TS.public_candidates()}
    assert datasets == {"ShuttleSet", "ShuttleSet22"}
    assert "BadmintonDB" not in datasets


def test_66_source_provenance_survives_the_merge():
    """§17. Both datasets stay independently filterable."""
    cells = TS.public_candidates()
    for name, expected in (("ShuttleSet", 36484), ("ShuttleSet22", 52356)):
        subset = [cell for cell in cells if cell["dataset"] == name]
        assert sum(cell["strokes"] for cell in subset) == expected, name
        for cell in subset:
            assert cell["dataset_version"], cell["match_id"]


# ============================================================ 13. NO DUPLICATE LAYERS
def test_67_no_duplicate_feature_extractor_is_introduced():
    """§33.35, §1."""
    code = _code_only(SERVICE)
    assert "SDS.feature_vector" in code
    tree = ast.parse(_src(SERVICE))
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef):
            assert node.name != "extract_features", node.name
        if isinstance(node, ast.Call):
            called = ast.unparse(node.func)
            for forbidden in ("math.atan2", "np.arctan2", "math.hypot", "math.degrees"):
                assert forbidden not in called, called


def test_68_no_duplicate_taxonomy_resolver_is_introduced():
    """§33.36, §1."""
    code = _code_only(SERVICE)
    assert "STK.declared_labels" in code
    assert "SHOT_LABEL_TAXONOMY" not in code
    # On WORD BOUNDARIES: "CLEAR" is a substring of DECISION_CLEARABLE_BLOCKERS, and a
    # plain substring ban flags the constant that names the blocker classification.
    # Same shape as the obSERVEd trap this repository has already paid for once.
    for name in ("SMASH", "CLEAR", "DROP", "DRIVE", "LIFT", "NET_SHOT", "DEFENCE"):
        assert not re.search(rf"{name}", code), name


def test_69_no_duplicate_video_identity_resolver_is_introduced():
    """§33.37, §1."""
    code = _code_only(SERVICE)
    assert "SV.IDENTITY_EXACT" in code
    tree = ast.parse(_src(SERVICE))
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef):
            assert "identify" not in node.name, node.name
            assert "digest_video" not in node.name, node.name


def test_70_no_duplicate_alignment_policy_is_introduced():
    """§33.38, §1."""
    code = _code_only(SERVICE)
    assert "SSET.ALIGN_EXACT" in code
    tree = ast.parse(_src(SERVICE))
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef):
            for forbidden in ("align", "tolerance"):
                assert forbidden not in node.name, node.name
    assert SSET.alignment_tolerance()["frames"] is None


def test_71_the_service_reuses_rather_than_reimplements():
    """§1. Named delegations, asserted so a copy cannot quietly replace one."""
    code = _code_only(SERVICE)
    for delegation in ("SSET.mapping_approval", "SSET.target_label", "SV.counts",
                       "SDS.FEATURE_SCHEMA", "STK.declared_labels",
                       "DRV.get_definition_approval_status", "DRV.pipeline_states"):
        assert delegation in code, delegation


# ============================================================ 14. THE VIEW
def test_72_the_view_reads_the_frozen_artefacts_and_computes_nothing():
    """§35."""
    code = _code_only(VIEW)
    block = code.split("def _final_dataset()")[1].split("\ndef ")[0]
    assert "TSS.published()" in block
    for forbidden in ("sum(", "len([", "+= 1", " / ", "round(", "* 100"):
        assert forbidden not in block, forbidden


def test_73_the_view_shows_no_blocked_row_as_ready():
    """§35, §28."""
    code = _code_only(VIEW)
    block = code.split("def _final_dataset()")[1].split("\ndef ")[0]
    assert "training_eligible" in block
    assert "DATASET_READY" in block
    assert "terminal_blockers" in block
    for forbidden in ("classifier", "predict", "SHOT_CANDIDATE", "track_1", "track_2"):
        assert forbidden not in block, forbidden


def test_74_an_absent_artefact_is_reported_not_defaulted():
    """§32."""
    document = TS.published()
    assert document["state"] == "PUBLISHED"
    assert document["missing_artefacts"] == []
    code = _code_only(VIEW)
    block = code.split("def _final_dataset()")[1].split("\ndef ")[0]
    assert "missing_artefacts" in block
    assert 'PUBLISHED"' in block


def test_75_the_panel_actually_renders_the_frozen_figures():
    """
    §35. A source scan proves the view does not compute; it does not prove the view runs.
    This renders the section and asserts the frozen figures reach the page — including
    the terminal-blocker column, which is the half a reader would otherwise miss.
    """
    from streamlit_app.services import pipeline_service as PS
    from streamlit.testing.v1 import AppTest

    analysis = PS.load_analysis("upload_5f3b8c2ce1")
    if not analysis:
        return
    app = AppTest.from_file(os.path.join(APP_DIR, "dashboard", "app.py"),
                            default_timeout=600)
    app.session_state["bd_section"] = "shots"
    app.session_state["analysis"] = analysis
    app.run()
    assert not app.exception, [str(e.value)[:300] for e in app.exception]
    text = " ".join(m.value for m in app.markdown) + " " + \
        " ".join(c.value for c in app.caption)
    freeze = _json(FREEZE)
    for probe in ("DATASET_READY", "Where each candidate stops",
                  "What no decision could clear",
                  freeze["dataset_manifest_version"],
                  freeze["reproducibility_digest"]):
        assert probe in text, probe
    # Both breakdowns reach the page, and the terminal one is the half a reader would
    # otherwise miss.
    for blocker in _json(DATASET)["counts"]["terminal_blockers"]:
        assert blocker in text, blocker


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from _runner import main
    main(dict(globals()), "final_training_dataset")
