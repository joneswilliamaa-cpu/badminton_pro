"""
Source video acquisition and annotation/video alignment: the seven gates, with evidence.

THE OUTCOME
    102 annotated matches. **43 video references resolve as public** — measured through
    YouTube's oEmbed API, not assumed — and **0 are present locally**. No video was
    downloaded, so no annotation can reach the project's feature pipeline, and the first
    failing gate is VIDEO_AVAILABLE.

    A reference that RESOLVES is not a video that is AVAILABLE. The previous phase
    reported these as effectively unobtainable; they are public, and the blocker is that
    acquiring third-party match footage is the owner's decision, not an automated step.

THE FINDING THIS MODULE PINS
    **Eight matches appear in BOTH ShuttleSet and ShuttleSet22 with identical per-stroke
    content** — 6,901 strokes, same rally, ball_round, frame_num and type, differing only
    in numeric formatting. A split keyed on `dataset:match` treats them as sixteen
    matches, so one copy could land in TRAIN and the other in TEST. The dataset prefix
    created the leakage it was meant to prevent.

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

from streamlit_app.services import domain_review_service as DRV               # noqa: E402
from streamlit_app.services import shuttleset_service as SSET                 # noqa: E402
from streamlit_app.services import source_video_service as SV                 # noqa: E402
from streamlit_app.services import stroke_dataset_service as DS               # noqa: E402
from streamlit_app.services import stroke_service as STK                      # noqa: E402

APP_DIR = os.path.join(ROOT, "streamlit_app")
SERVICES = os.path.join(APP_DIR, "services")
SERVICE = os.path.join(SERVICES, "source_video_service.py")
VIEW = os.path.join(APP_DIR, "dashboard", "views", "shots.py")
MANIFEST = os.path.join(ROOT, "SOURCE_VIDEO_MANIFEST.json")
ALIGNMENT = os.path.join(ROOT, "ANNOTATION_VIDEO_ALIGNMENT.json")
MATRIX = os.path.join(ROOT, "STROKE_TRAINING_MATRIX_MANIFEST.json")
TAXONOMY = os.path.join(ROOT, "SHOT_LABEL_TAXONOMY.json")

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


def _json(path):
    with io.open(path, encoding="utf-8") as handle:
        return json.load(handle)


# ============================================================ 1. REFERENCES
def test_01_a_url_is_not_a_video():
    """§22.1. The distinction the whole phase turns on."""
    figures = SV.counts()
    assert figures["video_references_present"] == 43
    assert figures["videos_accessible"] == 43
    assert figures["local_videos_matched"] == 0
    assert SV.gate_chain()["gates"]["VIDEO_AVAILABLE"] is False


def test_02_missing_is_distinguishable_from_inaccessible():
    """§22.2, §20."""
    figures = SV.counts()
    assert figures["video_references_missing"] == 59
    assert figures["videos_inaccessible"] == 0
    assert figures["videos_not_checked"] == 0
    # A missing reference is NOT_APPLICABLE for access, never INACCESSIBLE: there was
    # nothing to check, which is a different statement from checking and failing.
    by_access = figures["by_access_status"]
    assert by_access.get(SV.NOT_APPLICABLE) == 59
    assert set(SV.ACCESS_STATES) >= {"ACCESSIBLE", "INACCESSIBLE", "PRIVATE", "REMOVED",
                                     "UNKNOWN", "NOT_APPLICABLE", "NOT_CHECKED"}


def test_03_every_reference_was_actually_checked():
    """
    §20. `VIDEOS_ACCESSIBLE = 0` would be valid only if every source were checked. 43
    were, and each carries the HTTP status that decided it.
    """
    probe = _json(MANIFEST)["reference_probe"]
    assert len(probe) == 44
    checked = [row for row in probe if row["access_status"] == SV.ACCESSIBLE]
    assert len(checked) == 43
    for row in checked:
        assert row["http"] == 200, row["match_id"]
    assert "oEmbed" in _json(MANIFEST)["reference_check_method"]


def test_04_shuttleset22_references_are_missing_not_guessed():
    """§4. No URL was constructed from a match name."""
    manifest = _json(MANIFEST)
    second = [m for m in manifest["matches"] if m["dataset"] == "ShuttleSet22"]
    assert len(second) == 58
    for row in second:
        assert row["reference_status"] == SV.REFERENCE_MISSING, row["match_id"]
        assert row["source_video_reference"] is None, row["match_id"]
        assert row["access_status"] == SV.NOT_APPLICABLE


def test_05_no_url_is_constructed_in_code():
    code = _code_only(SERVICE)
    for forbidden in ("youtube.com/watch", "youtu.be", "?v=", "f\"https://"):
        assert forbidden not in code, forbidden


def test_06_nothing_is_downloaded_and_no_access_control_is_touched():
    """§23."""
    code = _code_only(SERVICE)
    for forbidden in ("urlopen", "urlretrieve", "requests.", "yt_dlp", "youtube_dl",
                      "cookies", "Authorization", "api_key"):
        assert forbidden not in code, forbidden
    assert "ACQUISITION_NOT_ATTEMPTED" in code


def test_07_acquisition_is_recorded_as_not_attempted_not_unavailable():
    """
    The two would send a reader to different work: one says the footage cannot be had,
    the other says nobody has tried and it is the owner's call.
    """
    for row in _json(MANIFEST)["matches"]:
        assert row["acquisition_status"] == SV.ACQUISITION_NOT_ATTEMPTED
    note = _json(MANIFEST)["acquisition_policy"]
    assert "licensing decision" in note
    assert "user-provided local copy is supported" in note


# ============================================================ 2. IDENTITY
def test_08_the_four_identity_states_are_declared():
    assert set(SV.IDENTITY_STATES) == {"EXACT", "POSSIBLE", "REJECTED", "UNKNOWN"}


def test_09_a_filename_can_never_produce_exact_identity():
    """§6, §22.4."""
    code = _code_only(SERVICE)
    block = code.split("def identify(")[1].split("\ndef ")[0]
    for forbidden in ("basename", "title", "startswith", "lower()", "in name"):
        assert forbidden not in block, forbidden
    assert "content_digest_match" in block


def test_10_content_identity_produces_exact_when_the_digest_matches():
    """§22.5. The positive path — the gate must be reachable, not a wall."""
    candidates = [{"local_video_path": "outputs/uploads/abc.mp4",
                   "video_digest": "abc123", "duration_seconds": 3600.0}]
    out = SV.identify({"video_digest": "abc123", "duration_minutes": 50}, candidates)
    assert out["status"] == SV.IDENTITY_EXACT
    assert out["evidence"] == ["content_digest_match"]
    assert out["local_video_path"] == "outputs/uploads/abc.mp4"


def test_11_a_shorter_local_video_is_rejected_on_evidence():
    """A 26-second clip cannot be a 44-minute match. REJECTED, with the numbers."""
    candidates = [{"local_video_path": "outputs/uploads/x.mp4",
                   "video_digest": "x", "duration_seconds": 25.7}]
    out = SV.identify({"video_digest": None, "duration_minutes": 44}, candidates)
    assert out["status"] == SV.IDENTITY_REJECTED
    assert out["rejected_candidates"][0]["reason"] == "duration_too_short"
    assert out["rejected_candidates"][0]["local_duration_seconds"] == 25.7


def test_12_no_annotated_match_has_an_exact_identity():
    figures = SV.counts()
    assert figures["exact_video_identities"] == 0
    assert figures["possible_video_identities"] == 0
    assert figures["rejected_video_identities"] == 102


def test_13_the_existing_digest_implementation_is_reused():
    """§6, §22.22, §22.23."""
    code = _code_only(SERVICE)
    assert "pipeline_service" in code
    assert "validate_video" in code
    # THE MODULE CITES THE REUSED IMPLEMENTATION BY NAME — `digest_source` records that
    # store_upload names uploads by sha256(bytes)[:32], which is the provenance this test
    # is checking for. The ban is on COMPUTING one here, so it is checked on the AST.
    tree = ast.parse(_src(SERVICE))
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = [a.name for a in node.names] + [getattr(node, "module", "") or ""]
            for name in names:
                assert "hashlib" not in name, ast.unparse(node)
        if isinstance(node, ast.Call):
            called = ast.unparse(node.func)
            for forbidden in ("sha256", "md5", "hexdigest"):
                assert forbidden not in called, called


# ============================================================ 3. METADATA
def test_14_local_metadata_is_measured_not_assumed():
    """§8."""
    rows = SV.local_videos()
    assert rows
    for row in rows:
        assert row["metadata_status"] in (SV.METADATA_MEASURED, SV.METADATA_UNRESOLVED)
        if row["metadata_status"] == SV.METADATA_MEASURED:
            assert row["fps"] and row["frame_count"] and row["resolution"]
            assert "DECLARED_BY_CONTAINER" in row["frame_count_provenance"]


def test_15_no_fps_is_assumed_in_this_module():
    tree = ast.parse(_src(SERVICE))
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, float):
            assert node.value in (0.0, 1.0, 60.0), f"a hardcoded number: {node.value}"


def test_16_annotated_matches_have_unresolved_metadata():
    """No video, so nothing was measured — and nothing was guessed either."""
    for row in _json(MANIFEST)["matches"]:
        assert row["video_metadata_status"] == SV.METADATA_UNRESOLVED
        assert row["fps"] is None and row["frame_count"] is None


# ============================================================ 4. FRAME CONVENTION
def test_17_the_frame_base_is_unknown_for_both_datasets():
    """§9, §22.6."""
    for name in ("ShuttleSet", "ShuttleSet22"):
        convention = SV.frame_convention(name)
        assert convention["frame_index_base"] == SV.FRAME_BASE_UNKNOWN, name
        assert convention["blocks_exact_alignment"] is True, name
        assert convention["known_offset"] is None
        assert convention["offset_status"] == "NOT_ESTABLISHED"


def test_18_no_offset_is_invented():
    """§22.7, §12."""
    tree = ast.parse(_src(SERVICE))
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "frame_convention":
            for inner in ast.walk(node):
                if isinstance(inner, ast.Constant) and isinstance(inner.value, int) \
                        and not isinstance(inner.value, bool):
                    raise AssertionError(f"a frame constant: {inner.value}")
    assert "No frame offset was chosen" in _json(ALIGNMENT)["no_offset_invented"]


def test_19_an_unknown_frame_base_blocks_exact_alignment():
    chain = SV.gate_chain()
    assert chain["gates"]["FRAME_ALIGNMENT_EXACT"] is False
    assert "UNKNOWN" in chain["reasons"]["FRAME_ALIGNMENT_EXACT"]


# ============================================================ 5. ALIGNMENT STATES
def test_20_the_five_alignment_states_are_preserved():
    """§11. Reused from shuttleset_service; no second policy was written."""
    assert set(SSET.ALIGNMENT_STATES) == {"EXACT", "NEARBY", "AMBIGUOUS", "NOT_FOUND",
                                          "NO_SOURCE_VIDEO"}
    code = _code_only(SERVICE)
    assert "SSET.ALIGN_" in code
    for forbidden in ("def align(", "ALIGN_EXACT =", "ALIGNMENT_STATES ="):
        assert forbidden not in code, forbidden


def test_21_nearby_never_becomes_exact():
    """§22.8."""
    events = [{"event_id": "ce_a", "peak_frame": 103}]
    out = SSET.align({"frame_num": "101"}, events=events, tolerance=5)
    assert out["status"] == SSET.ALIGN_NEARBY
    assert out["status"] != SSET.ALIGN_EXACT


def test_22_ambiguous_never_becomes_exact():
    """§22.9."""
    events = [{"event_id": "ce_a", "peak_frame": 100},
              {"event_id": "ce_b", "peak_frame": 103}]
    out = SSET.align({"frame_num": "101"}, events=events, tolerance=5)
    assert out["status"] == SSET.ALIGN_AMBIGUOUS
    assert out["event_id"] is None


def test_23_unresolved_never_becomes_exact():
    """§22.10. With no tolerance nothing resolves, whatever the frames say."""
    events = [{"event_id": "ce_a", "peak_frame": 101}]
    out = SSET.align({"frame_num": "101"}, events=events, tolerance=None)
    assert out["status"] != SSET.ALIGN_EXACT
    assert out["reason"] == SSET.ALIGNMENT_TOLERANCE_NOT_CONFIGURED


def test_24_every_annotation_is_video_unavailable():
    """§22.11."""
    alignment = _json(ALIGNMENT)
    assert alignment["alignment_counts"]["video_unavailable"] == 88840
    assert alignment["alignment_counts"]["exact"] == 0
    assert alignment["event_match_counts"]["exact"] == 0
    assert alignment["event_match_counts"]["unresolved"] == 88840


def test_25_the_tolerance_is_still_not_configured():
    """§12."""
    assert SSET.alignment_tolerance()["state"] == \
        SSET.ALIGNMENT_TOLERANCE_NOT_CONFIGURED


# ============================================================ 6. EVENTS AND FEATURES
def test_26_the_five_event_match_states_are_declared():
    """§13."""
    assert set(SV.EVENT_STATES) == {"EXACT", "NEARBY", "AMBIGUOUS", "UNRESOLVED",
                                    "NOT_FOUND"}


def test_27_no_contact_event_is_fabricated():
    """§13. 'Do not create a fake contact event solely to satisfy the dataset.'"""
    # The CONTACT_EVENT_MATCHED gate reason names a canonical contact event in order to
    # say none exists for any annotated match. The ban is on BUILDING one: no event dict
    # is constructed and no event module is imported.
    code = _code_only(SERVICE)
    for forbidden in ("make_event", "synthetic", "peak_frame ="):
        assert forbidden not in code, forbidden
    tree = ast.parse(_src(SERVICE))
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = [a.name for a in node.names] + [getattr(node, "module", "") or ""]
            for name in names:
                for forbidden in ("contact_detection", "contact_event_segmentation",
                                  "shot_event_service"):
                    assert forbidden not in name, ast.unparse(node)
        if isinstance(node, ast.Dict):
            for key in node.keys:
                if isinstance(key, ast.Constant):
                    assert key.value != "event_id", ast.unparse(node)


def test_28_no_feature_vector_is_manufactured():
    """§22.12."""
    code = _code_only(SERVICE)
    for forbidden in ("feature_vector", "FEATURE_SCHEMA", "np.zeros", "fillna"):
        assert forbidden not in code, forbidden
    for row in _json(MANIFEST)["matches"]:
        assert row["feature_status"] == SV.FEATURE_NOT_RUN
        assert row["feature_extraction_possible"] is False


def test_29_public_coordinates_are_never_substituted():
    """§14, §22.13."""
    code = _code_only(SERVICE)
    for forbidden in ("hit_x", "hit_y", "landing_x", "landing_y",
                      "player_location_x", "opponent_location_x"):
        assert forbidden not in code, forbidden


# ============================================================ 7. THE SEVEN GATES
def test_30_the_seven_gates_are_separate():
    """§16. 'Do not collapse these into one readiness flag.'"""
    assert len(SV.GATES) == 7
    chain = SV.gate_chain()
    assert set(chain["gates"]) == set(SV.GATES)
    assert set(chain["reasons"]) == set(SV.GATES)
    reasons = list(chain["reasons"].values())
    assert len(set(reasons)) == len(reasons)


def test_31_every_gate_is_false_and_the_first_is_named():
    chain = SV.gate_chain()
    for gate, held in chain["gates"].items():
        assert held is False, gate
    assert chain["first_failing_gate"] == "VIDEO_AVAILABLE"
    assert len(chain["failing_gates"]) == 7


def test_32_video_alignment_cannot_approve_a_mapping():
    """§17, §22.16. The gate that stays separate however the others move."""
    chain = SV.gate_chain()
    assert chain["gates"]["DOMAIN_MAPPING_APPROVED"] is False
    assert "only authority" in chain["domain_approval_is_separate"]
    # The gate is NAMED DOMAIN_MAPPING_APPROVED and its reason quotes the approval
    # blockers, so a substring scan flags the gate that reports the refusal. The ban is
    # on this module CALLING an approval or writing a mapping decision.
    code = _code_only(SERVICE)
    for forbidden in ("mapping_status =", "target_label =", "approved = True"):
        assert forbidden not in code, forbidden
    tree = ast.parse(_src(SERVICE))
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            called = ast.unparse(node.func)
            for forbidden in ("approve_definition", "record_decision",
                              "register_reviewer", "approve("):
                assert forbidden not in called, called


def test_33_a_dataset_label_cannot_become_ground_truth():
    """§22.14, §22.15."""
    code = _code_only(SERVICE)
    for forbidden in ("ground_truth", "classification_label", "predicted"):
        assert forbidden not in code, forbidden
    assert SSET.mapping_approval()["approved"] is False


# ============================================================ 8. CROSS-DATASET LEAKAGE
def test_34_eight_matches_appear_in_both_datasets():
    """
    §22.21. The finding: the same match, the same strokes, in two datasets. A split
    keyed on dataset:match treats them as sixteen and can straddle a partition.
    """
    duplicates = _json(MANIFEST)["cross_dataset_duplicates"]
    assert duplicates["matches"] == 8
    assert duplicates["strokes"] == 6901
    for entry in duplicates["detail"]:
        assert entry["strokes_shuttleset"] == entry["strokes_shuttleset22"]
        assert entry["identical_content_keys"] is True
        assert entry["in_datasets"] == ["ShuttleSet", "ShuttleSet22"]


def test_35_duplicated_matches_share_a_partition_key():
    manifest = _json(MANIFEST)
    duplicate_ids = {d["match_id"] for d in
                     manifest["cross_dataset_duplicates"]["detail"]}
    keys = {}
    for row in manifest["matches"]:
        if row["match_id"] in duplicate_ids:
            assert row["duplicate_of_other_dataset"] is True, row["match_id"]
            keys.setdefault(row["match_id"], set()).add(row["partition_key"])
    assert keys
    for match_id, found in keys.items():
        assert len(found) == 1, (match_id, found)
        assert found.pop().startswith("DUPLICATE:")


def test_36_no_match_name_straddles_a_partition():
    """The check the dataset-prefixed plan would have failed."""
    matrix = _json(MATRIX)
    names = {role: {m.split(":", 1)[1] for m in ids}
             for role, ids in matrix["split_plan"].items()}
    assert not (names["TRAIN"] & names["VALIDATION"])
    assert not (names["TRAIN"] & names["TEST"])
    assert not (names["VALIDATION"] & names["TEST"])
    for key, shared in matrix["match_name_overlaps"].items():
        assert shared == [], key


def test_37_the_split_still_has_no_dataset_level_overlap():
    matrix = _json(MATRIX)
    for key, shared in matrix["overlaps"].items():
        assert shared == [], key
    counts = matrix["split_counts"]
    assert counts["train_matches"] + counts["validation_matches"] + \
        counts["test_matches"] == 102


# ============================================================ 9. BADMINTONDB
def test_38_badmintondb_remains_not_integrated():
    """§5, §22.17."""
    entry = SSET.dataset("BadmintonDB")
    assert entry["integration_status"] == "NOT_INTEGRATED"
    manifest = _json(MANIFEST)
    assert not [m for m in manifest["matches"] if m["dataset"] == "BadmintonDB"]


# ============================================================ 10. PROVENANCE
def test_39_provenance_survives_serialisation():
    """§22.18."""
    manifest = _json(MANIFEST)
    assert json.loads(json.dumps(manifest, ensure_ascii=False)) == manifest
    for row in manifest["matches"]:
        for field in ("dataset", "match_id", "reference_status", "access_status",
                      "video_identity_status", "alignment_status",
                      "event_match_status", "feature_status", "discovered_at",
                      "last_checked_at"):
            assert field in row, field


def test_40_blocked_rows_are_retained():
    """§18, §22.19."""
    manifest = _json(MANIFEST)
    assert len(manifest["matches"]) == 102
    blocked = [m for m in manifest["matches"] if not m["training_eligible"]]
    assert len(blocked) == 102
    for row in blocked:
        assert row["video_identity_evidence"], row["match_id"]


def test_41_counts_are_reproducible():
    """§22.20."""
    first = SV.counts()
    second = SV.counts()
    assert first == second
    assert first["source_annotations"] == 88840
    assert first["matches"] == 102


def test_42_zero_is_distinguished_from_unknown_and_not_checked():
    """§20."""
    figures = SV.counts()
    assert figures["videos_not_checked"] == 0
    assert figures["videos_access_unknown"] == 0
    # Zero accessible would be a measurement only if every source was checked. 43 were,
    # and 43 are accessible — so the zero that matters here is local availability.
    assert figures["videos_accessible"] == 43
    assert figures["local_videos_matched"] == 0


# ============================================================ 11. NOTHING MOVED
def test_43_no_model_is_trained_in_this_phase():
    """§22.29."""
    code = _code_only(SERVICE)
    for forbidden in ("sklearn", "xgboost", "fit(", "torch", "LogisticRegression"):
        assert forbidden not in code, forbidden
    assert _json(MATRIX)["model_artifacts"] == []
    assert _json(MATRIX)["training_permitted"] is False


def test_44_no_model_artifact_is_activated():
    """§22.30."""
    assert DS.activation_report()["activated"] == []
    from src.components import shot_classification as SC
    assert SC.ACTIVE_LABELS == ("SHOT_CANDIDATE",)


def test_45_active_labels_is_unchanged():
    """§22.25."""
    assert tuple(_json(TAXONOMY)["active_label_set"]["labels"]) == ("SHOT_CANDIDATE",)


def test_46_serve_remains_inactive_and_subtypes_undeclared():
    """§22.26, §22.27."""
    declared = STK.declared_labels()
    assert declared.get("SERVE") == "INACTIVE"
    for label in SERVE_SUBTYPES:
        assert label not in declared, label


def test_47_validation_status_is_unchanged():
    """§22.28."""
    assert _json(os.path.join(ROOT, "SHOT_EVALUATION.json"))["status"] == "NOT_MEASURED"
    assert DRV.pipeline_states()["validation_status"] == "NOT_VALIDATED"


def test_48_the_taxonomy_approval_gate_is_untouched():
    gate = DRV.get_definition_approval_status()
    assert gate["definition_approved"] is False
    assert len(gate["blockers"]) == 21


# ============================================================ 12. THE VIEW
def test_49_the_view_shows_the_gates_without_arithmetic():
    """§21."""
    code = _code_only(VIEW)
    block = code.split("def _source_video(ctx)")[1].split("\ndef ")[0]
    assert "SV.gate_chain()" in block
    for forbidden in ("sum(", "len([", "+= 1", "/ "):
        assert forbidden not in block, forbidden


def test_50_the_view_shows_no_blocked_row_as_ready():
    code = _code_only(VIEW)
    block = code.split("def _source_video(ctx)")[1].split("\ndef ")[0]
    assert "training_eligible" in block
    for forbidden in ("classifier", "predict", "SHOT_CANDIDATE"):
        assert forbidden not in block, forbidden


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from _runner import main
    main(dict(globals()), "source_video_alignment")
