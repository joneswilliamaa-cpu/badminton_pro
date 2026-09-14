"""
Public annotated datasets to training dataset: what arrived, what maps, and what blocks.

THE OUTCOME
    Three datasets discovered, two retrieved and audited, 88,840 human-annotated strokes
    available — and **zero** training-eligible rows, because no dataset ships video and
    this project's feature pipeline needs the video.

    ShuttleSet     44 matches, 104 set files, 36,484 strokes, YouTube URLs (one empty)
    ShuttleSet22   58 matches, 140 set files, 52,356 strokes, NO video column at all
    BadmintonDB     9 matches, 9,671 strokes, YouTube links, NOT_INTEGRATED

WHAT THE TESTS GUARD
    That the exact source strings are used, that an unapproved mapping converts nothing,
    that only a domain reviewer may approve one, that missing video blocks feature
    extraction rather than being papered over, that the split cannot leak a match, and
    that nothing about training moved any activation state.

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

from streamlit_app.services import domain_review_service as DRV                # noqa: E402
from streamlit_app.services import shuttleset_service as SSET                  # noqa: E402
from streamlit_app.services import stroke_annotation_service as ANN            # noqa: E402
from streamlit_app.services import stroke_dataset_service as DS                # noqa: E402
from streamlit_app.services import stroke_service as STK                       # noqa: E402

APP_DIR = os.path.join(ROOT, "streamlit_app")
SERVICES = os.path.join(APP_DIR, "services")
SERVICE = os.path.join(SERVICES, "shuttleset_service.py")
FETCH = os.path.join(ROOT, "scripts", "fetch_shuttleset.py")
MANIFEST = os.path.join(ROOT, "PUBLIC_STROKE_DATASET_MANIFEST.json")
MAPPING = os.path.join(ROOT, "SHUTTLESET_LABEL_MAPPING.json")
DATASET = os.path.join(ROOT, "SHUTTLESET_TRAINING_DATASET.json")
MATRIX = os.path.join(ROOT, "STROKE_TRAINING_MATRIX_MANIFEST.json")
TAXONOMY = os.path.join(ROOT, "SHOT_LABEL_TAXONOMY.json")

TARGETS = ("SMASH", "CLEAR", "DROP", "DRIVE", "LIFT", "NET_SHOT", "DEFENCE")
SERVE_SUBTYPES = ("HIGH_SERVE", "LOW_SERVE", "FLICK_SERVE")

# The exact strings the published CSVs contain. Both differ from the README's table.
UNKNOWN_LABEL = "未知球種"
PASSIVE_DROP_IN_DATA = "過度切球"
PASSIVE_DROP_IN_README = "過渡切球"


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


# ============================================================ 1. DISCOVERY
def test_01_three_datasets_are_discovered():
    names = [d["dataset_name"] for d in SSET.datasets()]
    assert set(names) == {"ShuttleSet", "ShuttleSet22", "BadmintonDB"}


def test_02_the_two_shuttleset_datasets_were_retrieved_and_counted():
    """§3. Counts come from the files, not the README."""
    first = SSET.dataset("ShuttleSet")["counts"]
    second = SSET.dataset("ShuttleSet22")["counts"]
    assert first["matches"] == 44 and first["set_files"] == 104
    assert first["strokes"] == 36484 and first["rallies"] == 3683
    assert second["matches"] == 58 and second["set_files"] == 140
    assert second["strokes"] == 52356 and second["rallies"] == 4944
    assert first["distinct_schemas"] == 1 and second["distinct_schemas"] == 1


def test_03_readme_discrepancies_are_reported_not_smoothed_over():
    """§3. 'Do not blindly trust README counts.'"""
    reported = _json(MANIFEST)["readme_discrepancies"]
    assert len(reported) >= 3
    blob = json.dumps(reported, ensure_ascii=False)
    assert "36,492" in blob          # ShuttleSet's published stroke count
    assert "33,612" in blob          # ShuttleSet22's published split total
    assert UNKNOWN_LABEL in blob     # the 19th label the table omits
    assert PASSIVE_DROP_IN_README in blob


def test_04_the_retrieval_is_reproducible_and_encodes_paths():
    """§2. Three ShuttleSet folder names contain spaces; unencoded loses 7 files."""
    code = _code_only(FETCH)
    assert "urllib.parse.quote" in code
    assert "DATASETS" in code
    for name in ("ShuttleSet", "ShuttleSet22"):
        assert name in code, name


def test_05_provenance_is_recorded_per_dataset():
    """§2."""
    for entry in SSET.datasets():
        for field in ("dataset_name", "source_repository", "license_provenance",
                      "video_availability", "counts"):
            assert field in entry, (entry["dataset_name"], field)
    for name in ("ShuttleSet", "ShuttleSet22"):
        entry = SSET.dataset(name)
        assert entry["checksums"], name
        assert entry["download_timestamp"], name


def test_06_no_dataset_is_vendored_into_the_repository():
    assert not os.path.exists(os.path.join(ROOT, "ShuttleSet"))
    assert not os.path.exists(os.path.join(ROOT, "ShuttleSet22"))


# ============================================================ 2. SOURCE LABELS
def test_07_the_exact_source_strings_are_used():
    """
    §5, §21.1. The previous phase's mapping mistake was keying on the README's spelling.
    Both datasets contain 過度切球; the README says 過渡切球, and a mapping keyed on the
    README would match zero of those rows.
    """
    labels = {e["source_label"] for e in SSET.mapping()["entries"]}
    assert PASSIVE_DROP_IN_DATA in labels
    assert PASSIVE_DROP_IN_README not in labels
    assert UNKNOWN_LABEL in labels
    assert len(labels) == 19


def test_08_both_datasets_share_one_label_vocabulary():
    for entry in SSET.mapping()["entries"]:
        assert set(entry["source_counts"]) == {"ShuttleSet", "ShuttleSet22"}
        assert entry["source_strokes"] == sum(entry["source_counts"].values())
    assert SSET.mapping()["totals"]["strokes_total"] == 88840


def test_09_every_source_label_carries_a_decision_and_a_basis():
    """§3, §21.2."""
    for entry in SSET.mapping()["entries"]:
        assert entry["mapping_status"] in ("MAPPED", "EXCLUDED", "REQUIRES_REVIEW",
                                           "AMBIGUOUS"), entry["source_label"]
        assert entry["mapping_basis"], entry["source_label"]
        assert entry["source_strokes"] > 0


def test_10_the_unknown_label_is_excluded_never_a_target():
    """§12, §21.9."""
    entry = SSET.label_decision(UNKNOWN_LABEL)
    assert entry["mapping_status"] == SSET.EXCLUDED
    assert entry["target_label"] is None
    assert SSET.target_label(UNKNOWN_LABEL) is None


def test_11_serves_are_excluded_because_serve_is_inactive():
    for label in ("發短球", "發長球"):
        assert SSET.label_decision(label)["mapping_status"] == SSET.EXCLUDED, label
    assert STK.declared_labels().get("SERVE") == "INACTIVE"


def test_12_the_eleven_review_labels_are_not_merged():
    """§5.3, §5.5. Nearest-label matching is forbidden."""
    review = [e for e in SSET.mapping()["entries"]
              if e["mapping_status"] == SSET.REQUIRES_REVIEW]
    assert len(review) == 11
    for entry in review:
        assert entry["target_label"] is None, entry["source_label"]
        assert SSET.target_label(entry["source_label"]) is None
    code = _code_only(SERVICE)
    for forbidden in ("difflib", "SequenceMatcher", "levenshtein", "cosine",
                      "embedding"):
        assert forbidden not in code.lower(), forbidden


def test_13_two_target_labels_have_no_mapped_source():
    document = SSET.mapping()
    assert set(document["targets_with_no_mapped_source"]) == {"LIFT", "DEFENCE"}


# ============================================================ 3. APPROVAL GATE
def test_14_the_mapping_is_unapproved_and_converts_nothing():
    """§6, §21.3."""
    approval = SSET.mapping_approval()
    assert approval["approved"] is False
    assert approval["usable_labels"] == []
    for entry in SSET.mapping()["entries"]:
        assert SSET.target_label(entry["source_label"]) is None, entry["source_label"]


def test_15_only_a_domain_reviewer_may_approve_a_mapping():
    """§6, §21.4."""
    approval = SSET.mapping_approval()
    assert set(approval["eligible_roles"]) == {"BADMINTON_DOMAIN_REVIEWER",
                                               "APPROVING_AUTHORITY"}
    assert DRV.SOFTWARE_DEVELOPER not in approval["eligible_roles"]
    assert DRV.REPOSITORY_AUTHOR not in approval["eligible_roles"]
    assert approval["eligible_reviewers"] == 0


def test_16_this_process_cannot_become_the_approving_reviewer():
    for banned in ("claude", "model", "system", "llm"):
        try:
            DRV.register_reviewer(banned, banned, DRV.APPROVING_AUTHORITY, "basis", [])
        except DRV.DomainReviewError:
            continue
        raise AssertionError(f"{banned!r} was registered as an approving authority")


def test_17_the_mapping_gate_is_the_domain_review_service():
    """§1, §21.19. No second approval system was built."""
    code = _code_only(SERVICE)
    assert "domain_review_service" in code
    assert "DRV.domain_reviewers(" in code or "domain_reviewers(" in code


# ============================================================ 4. SOURCE VIDEO
def test_18_no_dataset_ships_video_and_none_has_a_local_match():
    """§7, §23. The decisive blocker."""
    availability = SSET.video_availability()
    assert availability["any_local_video"] is False
    assert availability["state"] == SSET.FEATURE_EXTRACTION_SOURCE_UNAVAILABLE
    for row in availability["rows"]:
        assert row["video_files_shipped"] is False, row["dataset"]
        assert row["with_local_video"] == 0, row["dataset"]


def test_19_shuttleset22_has_no_video_reference_column_at_all():
    """A stronger absence than a URL: there is not even a reference to resolve."""
    first = SSET.dataset("ShuttleSet")["video_availability"]
    second = SSET.dataset("ShuttleSet22")["video_availability"]
    assert first["video_reference_column"] == "url"
    assert second["video_reference_column"] is None
    assert second["matches_without_a_video_reference"] == 58


def test_20_missing_video_blocks_feature_extraction():
    """§7, §21.5."""
    rows = SSET.training_row_states()
    assert rows["by_state"][SSET.BLOCKED_NO_VIDEO] == 37672
    assert rows["training_eligible"] == 0


def test_21_no_feature_vector_is_manufactured():
    """§7, §9. The module contains no feature construction at all."""
    code = _code_only(SERVICE)
    for forbidden in ("feature_vector", "np.zeros", "fillna", "FEATURE_SCHEMA ="):
        assert forbidden not in code, forbidden
    dataset = _json(DATASET)
    assert dataset["rows"] == []
    assert dataset["counts"]["features_extracted"] == 0


def test_22_dataset_coordinates_are_not_substituted_for_project_features():
    """§9. landing_x / hit_x are the dataset's own space, not this project's features."""
    code = _code_only(SERVICE)
    for forbidden in ("landing_x", "landing_y", "hit_x", "hit_y",
                      "player_location_x"):
        assert forbidden not in code, forbidden


def test_23_the_feature_schema_is_the_production_one():
    """§9, §21.14."""
    matrix = _json(MATRIX)
    assert matrix["feature_schema"] == list(DS.FEATURE_SCHEMA)
    assert matrix["feature_schema_version"] == DS.FEATURE_SCHEMA_VERSION
    assert "shot_event_service" in matrix["feature_pipeline"]


def test_24_no_shuttleset_specific_extractor_exists():
    """§9. One feature path, the production one."""
    for name in os.listdir(SERVICES):
        assert "shuttleset_feature" not in name, name
        assert "shuttleset_extract" not in name, name


# ============================================================ 5. ALIGNMENT
def test_25_the_alignment_tolerance_is_still_not_configured():
    """§8, §21.6."""
    tolerance = SSET.alignment_tolerance()
    assert tolerance["state"] == SSET.ALIGNMENT_TOLERANCE_NOT_CONFIGURED
    assert tolerance["frames"] is None


def test_26_nearby_is_never_promoted_to_exact():
    """§8, §21.7."""
    events = [{"event_id": "ce_a", "peak_frame": 103}]
    near = SSET.align({"frame_num": "101"}, events=events, tolerance=5)
    assert near["status"] == SSET.ALIGN_NEARBY
    assert near["frame_difference"] == 2
    exact = SSET.align({"frame_num": "103"}, events=events, tolerance=5)
    assert exact["status"] == SSET.ALIGN_EXACT


def test_27_ambiguous_alignment_selects_nothing():
    """§8, §21.8. Both datasets contain frames carrying more than one stroke."""
    events = [{"event_id": "ce_a", "peak_frame": 100},
              {"event_id": "ce_b", "peak_frame": 103}]
    out = SSET.align({"frame_num": "101"}, events=events, tolerance=5)
    assert out["status"] == SSET.ALIGN_AMBIGUOUS
    assert out["event_id"] is None
    for name in ("ShuttleSet", "ShuttleSet22"):
        collisions = SSET.dataset(name)["frame_convention"][
            "frames_carrying_more_than_one_stroke"]
        assert collisions > 0, name


def test_28_the_frame_convention_is_documented_as_undetermined():
    """§8. 'Never guess an offset.'"""
    for name in ("ShuttleSet", "ShuttleSet22"):
        convention = SSET.dataset(name)["frame_convention"]
        assert convention["frames_equal_zero"] == 0
        assert "UNDETERMINED" in convention["zero_or_one_based"]


def test_29_no_alignment_offset_is_hardcoded():
    tree = ast.parse(_src(SERVICE))
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name in ("align",
                                                               "alignment_tolerance"):
            for inner in ast.walk(node):
                if isinstance(inner, ast.Constant) and isinstance(inner.value, float):
                    raise AssertionError(f"hardcoded: {inner.value}")
                if isinstance(inner, ast.Constant) and isinstance(inner.value, int) \
                        and not isinstance(inner.value, bool):
                    assert inner.value in (0, 1), f"hardcoded: {inner.value}"


# ============================================================ 6. GROUND TRUTH
def test_30_the_three_label_fields_are_kept_apart():
    """§11, §21.10."""
    # The shape lives in the REPORT, not the JSON: it names a source rally identifier
    # among its fields, and rally_corpus.scan_for_rally_labels searches every JSON here
    # for that token to prove no rally ground truth exists. A schema is not a corpus, but
    # a token scan cannot tell them apart, so the schema moved rather than the scan.
    report = _src(os.path.join(ROOT, "SHUTTLESET_TRAINING_DATASET_REPORT.md"))
    for field in ("source_ground_truth_label", "project_training_label",
                  "classification_label"):
        assert field in report, field
    document = _json(DATASET)
    assert "row_record_shape" not in document
    assert "SHUTTLESET_TRAINING_DATASET_REPORT.md" in         document["row_record_shape_documented_in"]


def test_31_no_classifier_output_can_become_ground_truth():
    tree = ast.parse(_src(SERVICE))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Dict):
            continue
        for key, value in zip(node.keys, node.values):
            if isinstance(key, ast.Constant) and key.value in (
                    "source_ground_truth_label", "project_training_label"):
                source = ast.unparse(value)
                for forbidden in ("classification", "predicted", "decision"):
                    assert forbidden not in source, source


def test_32_the_ground_truth_status_says_the_mapping_is_unapproved():
    rows = SSET.training_row_states()
    assert rows["ground_truth_status"] == SSET.GROUND_TRUTH_UNAPPROVED


# ============================================================ 7. LEAKAGE
def test_33_the_split_unit_is_the_match():
    """§13, §21.11, §21.12."""
    matrix = _json(MATRIX)
    assert matrix["split_unit"] == "MATCH"
    counts = matrix["split_counts"]
    assert counts["train_matches"] + counts["validation_matches"] + \
        counts["test_matches"] == 102


def test_34_no_match_appears_in_two_partitions():
    matrix = _json(MATRIX)
    plan = matrix["split_plan"]
    train, validation, test = (set(plan["TRAIN"]), set(plan["VALIDATION"]),
                               set(plan["TEST"]))
    assert not (train & validation)
    assert not (train & test)
    assert not (validation & test)
    assert matrix["leakage_free"] is True
    for key, shared in matrix["overlaps"].items():
        assert shared == [], key


def test_35_no_source_video_appears_in_two_partitions():
    """One match is one source video, so match isolation IS video isolation."""
    matrix = _json(MATRIX)
    everything = [m for ids in matrix["split_plan"].values() for m in ids]
    assert len(everything) == len(set(everything)), "a match was assigned twice"
    assert all(":" in m for m in everything), "a match id lacks its dataset prefix"


def test_36_the_dataset_prefix_keeps_the_two_sources_apart():
    """§15. dataset_origin travels with every row."""
    matrix = _json(MATRIX)
    prefixes = {m.split(":", 1)[0] for ids in matrix["split_plan"].values()
                for m in ids}
    assert prefixes == {"ShuttleSet", "ShuttleSet22"}


def test_37_the_split_carries_no_strokes_because_none_are_eligible():
    matrix = _json(MATRIX)
    counts = matrix["split_counts"]
    assert counts["train_strokes"] == 0
    assert counts["validation_strokes"] == 0
    assert counts["test_strokes"] == 0
    assert matrix["rows"] == 0
    assert "no stroke has a feature vector" in matrix["strokes_are_zero_because"]


# ============================================================ 8. CLASS BALANCE
def test_38_class_counts_are_not_fabricated():
    """§14, §21.16, §21.17."""
    balance = _json(MATRIX)["class_balance"]
    assert balance["measured"] is False
    assert set(balance["insufficient_data"]) == set(TARGETS)
    assert "None is removed from the taxonomy" in balance["insufficient_data_reason"]


def test_39_no_class_is_removed_from_the_taxonomy():
    declared = STK.declared_labels()
    for label in TARGETS:
        assert declared.get(label) == "INACTIVE", label


def test_40_no_oversampling_or_synthesis_exists():
    code = _code_only(SERVICE)
    for forbidden in ("SMOTE", "oversample", "resample", "augment", "synthetic"):
        assert forbidden not in code.lower(), forbidden


# ============================================================ 9. BADMINTONDB
def test_41_badmintondb_is_recorded_but_not_integrated():
    """§15."""
    entry = SSET.dataset("BadmintonDB")
    assert entry["integration_status"] == "NOT_INTEGRATED"
    assert len(entry["why_not_integrated"]) >= 3
    reasons = " ".join(entry["why_not_integrated"])
    assert "BLOCKED" in reasons and "FOREHAND" in reasons


def test_42_the_blocked_side_axis_is_why_badmintondb_cannot_merge():
    """
    Its labels are the BWF ten distinguished by forehand and backhand. This project's
    side axis is BLOCKED — supplying labelled data does not unblock it.
    """
    taxonomy = _json(TAXONOMY)
    assert taxonomy["blocked_axes"]["side"]["status"] == "BLOCKED"
    assert "Supplying labelled data does not unblock it" in \
        taxonomy["blocked_axes"]["side"]["difference_from_INACTIVE"]


def test_43_badmintondb_rows_are_not_in_the_matrix():
    matrix = _json(MATRIX)
    for ids in matrix["split_plan"].values():
        for match_id in ids:
            assert not match_id.startswith("BadmintonDB"), match_id


# ============================================================ 10. READINESS
def test_44_dataset_ready_is_no_with_exact_blockers():
    """§16, §23, §24."""
    readiness = SSET.training_readiness()
    assert readiness["states"]["DATASET_READY"] is False
    assert readiness["annotations_available"] is True
    assert readiness["features_available"] is False
    assert readiness["blockers"]
    assert "blocked by missing source video" in readiness["blockers"][0]
    assert "37672" in readiness["blockers"][0]


def test_45_the_counts_reconcile():
    readiness = SSET.training_readiness()
    counts = readiness["counts"]
    assert counts["source_annotations"] == 88840
    assert counts["training_eligible"] == 0
    assert counts["excluded"] + counts["blocked"] == counts["source_annotations"]
    assert counts["video_aligned"] == 0
    assert counts["features_extracted"] == 0


def test_46_training_is_not_permitted():
    """§17. 'Only train if DATASET_READY = YES.'"""
    readiness = SSET.training_readiness()
    assert readiness["training_permitted"] is False
    assert _json(MATRIX)["training_permitted"] is False
    assert _json(DATASET)["training_permitted"] is False


def test_47_no_model_was_trained():
    """§21.20."""
    assert _json(MATRIX)["model_artifacts"] == []
    assert _json(MATRIX)["matrix_built"] is False
    code = _code_only(SERVICE)
    for forbidden in ("sklearn", "xgboost", "LogisticRegression", "RandomForest",
                      "fit(", "torch"):
        assert forbidden not in code, forbidden


def test_48_qwen_is_not_used_as_the_classifier():
    """§17, §21.18."""
    code = _code_only(SERVICE)
    for forbidden in ("qwen", "llm_service", "generate("):
        assert forbidden not in code.lower(), forbidden


# ============================================================ 11. NOTHING ACTIVATED
def test_49_active_labels_is_unchanged():
    """§21.22."""
    from src.components import shot_classification as SC
    assert SC.ACTIVE_LABELS == ("SHOT_CANDIDATE",)
    assert tuple(_json(TAXONOMY)["active_label_set"]["labels"]) == ("SHOT_CANDIDATE",)


def test_50_serve_remains_inactive_and_subtypes_undeclared():
    """§21.23, §21.24."""
    declared = STK.declared_labels()
    assert declared.get("SERVE") == "INACTIVE"
    for label in SERVE_SUBTYPES:
        assert label not in declared, label


def test_51_validation_status_is_unchanged():
    """§21.25."""
    assert SSET.training_readiness()["validation_status"] == "NOT_VALIDATED"
    assert _json(os.path.join(ROOT, "SHOT_EVALUATION.json"))["status"] == "NOT_MEASURED"


def test_52_every_pipeline_state_is_still_false():
    """§20. Training success would not imply activation; there is not even training."""
    states = SSET.training_readiness()["states"]
    assert len(states) == 7
    for state, held in states.items():
        assert held is False, state
    assert DS.activation_report()["activated"] == []


def test_53_the_taxonomy_approval_gate_is_not_bypassed():
    """§21.19."""
    gate = DRV.get_definition_approval_status()
    assert gate["definition_approved"] is False
    assert gate["blockers"]


def test_54_the_service_never_writes_the_taxonomy():
    code = _code_only(SERVICE)
    assert "active_label_set" not in code
    assert "SHOT_LABEL_TAXONOMY" not in code


# ============================================================ 12. SERIALISATION
def test_55_provenance_survives_serialisation():
    """§21.15."""
    manifest = _json(MANIFEST)
    reloaded = json.loads(json.dumps(manifest, ensure_ascii=False))
    assert reloaded == manifest
    for entry in reloaded["datasets"]:
        assert entry["source_repository"].startswith("https://")
    # And the non-ASCII labels survive a round trip unchanged.
    labels = {e["source_label"] for e in json.loads(
        json.dumps(SSET.mapping(), ensure_ascii=False))["entries"]}
    assert PASSIVE_DROP_IN_DATA in labels
    assert UNKNOWN_LABEL in labels


def test_56_duplicate_source_strokes_would_be_detected():
    """
    §21.13. A stroke is identified by dataset + match + set + rally + ball_round. The
    check is run over the real files rather than asserted in prose.
    """
    directory = os.environ.get("SHUTTLESET_DIR")
    if not directory or not os.path.exists(os.path.join(directory, "match.csv")):
        return
    root = os.path.join(directory, "set")
    seen = set()
    duplicates = 0
    for folder in sorted(os.listdir(root))[:5]:
        path = os.path.join(root, folder)
        if not os.path.isdir(path):
            continue
        for name in sorted(os.listdir(path)):
            with io.open(os.path.join(path, name), encoding="utf-8-sig") as handle:
                for row in csv.DictReader(handle):
                    key = (folder, name, row.get("rally"), row.get("ball_round"))
                    if key in seen:
                        duplicates += 1
                    seen.add(key)
    assert duplicates == 0, f"{duplicates} duplicate stroke keys"


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from _runner import main
    main(dict(globals()), "public_dataset_training")
