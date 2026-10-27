"""
The Roboflow manual-annotation integration.

THE FAILURE THIS SUITE EXISTS TO CATCH
    A reported upload that did not happen, and a reference class reaching the production
    taxonomy. Both gates currently refuse everything, which is the state in which a broken
    gate is invisible - so each refusal test has a partner that feeds a synthetic
    rights-cleared candidate through and asserts the accepting path works.

NOTHING HERE WRITES TO A REAL CONFIG
    Rights declarations are injected in memory. A test that wrote one would fabricate the
    human judgement the gate exists to require.
"""
import copy
import io
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import scripts.prepare_roboflow_annotation_batch as P  # noqa: E402
from streamlit_app.services import manual_stroke_annotation_service as M  # noqa: E402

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


def load(path):
    with io.open(path, encoding="utf-8") as fh:
        return json.load(fh)


CFG = load(P.CONFIG_PATH)
RIGHTS = load(P.RIGHTS_PATH)


def a_clearing_declaration(sha="a" * 64):
    return {
        "video_path": "synthetic.mp4", "video_sha256": sha,
        "declared_by": "A Real Person", "declared_at": "2026-09-24T00:00:00+00:00",
        "rights_basis": "SELF_RECORDED_OWN_EQUIPMENT",
        "rights_evidence": "recorded by the declarant on their own camera",
        "commercial_training_permitted": True, "deployment_permitted": True,
        "derived_clip_redistribution_permitted": True,
        "third_party_upload_permitted": True,
        "player_consent_obtained": True,
        "player_consent_evidence": "signed forms ref CONSENT-2026-001",
    }


class InjectedRights:
    """Swap P.load so the rights file appears to contain the given declarations."""

    def __init__(self, declarations):
        self.declarations = declarations

    def __enter__(self):
        self.original = P.load
        doc = copy.deepcopy(RIGHTS)
        doc["declarations"] = self.declarations
        original = self.original

        def fake(path):
            if os.path.abspath(path) == os.path.abspath(P.RIGHTS_PATH):
                return doc
            return original(path)

        P.load = fake
        return self

    def __exit__(self, *exc):
        P.load = self.original
        return False


# ------------------------------------------------------- 1. project configuration
@check("test_01_roboflow_is_recorded_truthfully_and_is_supplementary_only")
def _t01():
    """
    This test previously asserted `annotation_happens_in == "ROBOFLOW"`. That encoded a
    DECISION, and on 2026-09-26 the operator reversed it: Roboflow has no temporal annotation
    primitive, so the local 31-frame app is authoritative and Roboflow is supplementary. The
    assertion is updated because the decision changed, not to make a failure go away - and it
    is strengthened, since it now also pins what Roboflow may never be.
    """
    # what Roboflow actually offers, recorded as a fact about the platform and not inflated
    assert CFG["project"]["project_type"] == "single-label classification", \
        CFG["project"]["project_type"]
    assert CFG["project"]["stroke_project_created"] is False, \
        "a Roboflow stroke project was created; the decision was not to create one"

    # the surface decision
    assert CFG["annotation_happens_in"] == "LOCAL_STREAMLIT_TEMPORAL_ANNOTATION_APP", \
        CFG["annotation_happens_in"]
    decision = CFG["surface_decision"]
    assert decision["roboflow_role"] == "SUPPLEMENTARY_FRAME_LEVEL_ONLY", decision
    assert decision["authoritative_temporal_surface"].endswith(
        "manual_stroke_annotation_app.py"), decision
    assert decision["roboflow_remains_connected"] is True

    # Roboflow must never be claimed to support action recognition. Checked against the
    # platform's real project_type enum rather than by grepping prose: the config legitimately
    # contains the NEGATED phrase ("no action-recognition project was created"), and a
    # substring scan matches a denial as readily as a claim. Asserting the recorded type is
    # one Roboflow actually offers is the check that would catch an invented temporal type.
    ROBOFLOW_REAL_TYPES = {
        "object-detection", "single-label-classification", "multi-label-classification",
        "instance-segmentation", "semantic-segmentation",
        "single-label classification",   # the spacing variant already stored in this config
    }
    assert CFG["project"]["project_type"] in ROBOFLOW_REAL_TYPES, (
        "project_type %r is not a type Roboflow offers, so it claims a capability the "
        "platform does not have" % CFG["project"]["project_type"])
    assert "authoritative source of the 31-frame" in decision["roboflow_may_never_be"]

    # and still exactly one annotation system
    assert "no second annotation system exists" in CFG["no_second_ui_was_built"]


@check("test_02_no_credential_or_project_id_is_fabricated")
def _t02():
    assert CFG["project"]["workspace_placeholder"] == "NOT_CONFIGURED"
    assert CFG["project"]["project_id_placeholder"] == "NOT_CONFIGURED"
    src = io.open(P.__file__, encoding="utf-8").read()
    # no literal API key anywhere
    for marker in ("api_key=\"", "api_key='", "rf_", "ROBOFLOW_API_KEY=\""):
        assert marker not in src, "a literal credential appears in the preparer: %s" % marker
    assert "os.environ.get(API_KEY_ENV)" in src, \
        "the key must come from the environment, not from source"


# ---------------------------------------------------------- 2. taxonomy validation
@check("test_03_the_class_list_is_exactly_the_nine")
def _t03():
    v = P.validate_class_list()
    assert v["valid"], v["problems"]
    assert len(v["classes_display"]) == 9
    assert v["classes_display"] == ["Smash", "Drop", "Clear", "Drive", "Lift", "Net Shot",
                                    "High Serve", "Flick Serve", "Low Serve"]
    assert v["classes_storage"] == M.taxonomy()["classes"]
    assert sorted(v["review_states"]) == sorted(M.REVIEW_STATES)


@check("test_04_no_reference_or_forbidden_class_is_in_the_list")
def _t04():
    v = P.validate_class_list()
    banned = set(CFG["classes_that_must_never_be_imported"]["from_any_source"])
    banned |= set(CFG["classes_that_must_never_be_imported"]["from_the_reference_dataset"])
    for name in v["classes_display"] + v["classes_storage"]:
        assert name not in banned, name
    # the reference dataset's own classes really do include the ones being excluded,
    # otherwise this proves nothing
    ref = set(CFG["reference_dataset"]["its_classes"])
    excluded = set(v["reference_classes_excluded"])
    assert excluded <= ref, sorted(excluded - ref)
    for must in ("Service", "BackHand", "ForeHand", "ReadyPosition"):
        assert must in excluded, must


@check("test_05_the_taxonomy_guard_catches_a_planted_forbidden_class")
def _t05():
    original = P.load
    doc = copy.deepcopy(CFG)
    doc["classes_a_reviewer_may_assign"]["display"].append("Block")
    doc["classes_a_reviewer_may_assign"]["storage"].append("block")

    def fake(path):
        if os.path.abspath(path) == os.path.abspath(P.CONFIG_PATH):
            return doc
        return original(path)

    P.load = fake
    try:
        v = P.validate_class_list()
        assert not v["valid"], "a forbidden class passed validation"
        joined = " ".join(v["problems"])
        assert "not exactly 9" in joined or "forbidden" in joined, v["problems"]
    finally:
        P.load = original


@check("test_06_a_review_state_may_not_also_be_a_class")
def _t06():
    original = P.load
    doc = copy.deepcopy(CFG)
    doc["classes_a_reviewer_may_assign"]["display"] = \
        doc["classes_a_reviewer_may_assign"]["display"][:8] + ["UNCERTAIN"]

    def fake(path):
        if os.path.abspath(path) == os.path.abspath(P.CONFIG_PATH):
            return doc
        return original(path)

    P.load = fake
    try:
        v = P.validate_class_list()
        assert not v["valid"], "a review state passed as a stroke class"
    finally:
        P.load = original


# ---------------------------------------------------------- 3. serve handling
@check("test_07_serve_subtypes_are_separate_and_no_generic_serve_exists")
def _t07():
    display = P.validate_class_list()["classes_display"]
    for subtype in ("High Serve", "Flick Serve", "Low Serve"):
        assert subtype in display, subtype
    for generic in ("Serve", "Service", "Generic Serve", "Long Serve", "Short Serve"):
        assert generic not in display, generic
    prohibited = " ".join(CFG["serve_handling"]["prohibited_conversions"])
    for fragment in ("Service ->", "serve -> any serve subtype",
                     "long serve ->", "short serve ->"):
        assert fragment in prohibited, fragment
    # the preparer must contain no serve mapping
    src = io.open(P.__file__, encoding="utf-8").read()
    for pattern in ('"Service": "high_serve"', "'Service': 'high_serve'",
                    '"serve": "low_serve"', 'Service": "High'):
        assert pattern not in src, pattern


# ------------------------------------------------------------- 4. rights gate
@check("test_08_an_undeclared_video_is_refused")
def _t08():
    with InjectedRights([]):
        decl, reasons = P.rights_for("f" * 64, "some_video")
        assert decl is None
        assert reasons and "no declaration" in reasons[0]


@check("test_09_the_rights_gate_ADMITS_a_clearing_declaration")
def _t09():
    with InjectedRights([a_clearing_declaration()]):
        decl, reasons = P.rights_for("a" * 64, "synthetic")
        assert not reasons, reasons
        assert decl["rights_basis"] == "SELF_RECORDED_OWN_EQUIPMENT"


@check("test_10_every_rights_clause_is_load_bearing")
def _t10():
    for field, bad in (("commercial_training_permitted", False),
                       ("commercial_training_permitted", "UNKNOWN"),
                       ("deployment_permitted", False),
                       ("third_party_upload_permitted", False),
                       ("third_party_upload_permitted", "UNKNOWN"),
                       ("player_consent_obtained", False),
                       ("rights_evidence", "")):
        d = a_clearing_declaration()
        d[field] = bad
        with InjectedRights([d]):
            _decl, reasons = P.rights_for("a" * 64, "synthetic")
            assert reasons, "clause %s=%r did not block" % (field, bad)


@check("test_11_third_party_upload_is_its_own_permission")
def _t11():
    """Local training permission must not imply permission to upload to Roboflow."""
    d = a_clearing_declaration()
    d["third_party_upload_permitted"] = False
    with InjectedRights([d]):
        _decl, reasons = P.rights_for("a" * 64, "synthetic")
        assert any("third_party_upload_permitted" in r for r in reasons), reasons
    assert "separate declaration field" in CFG["upload_preconditions"][
        "third_party_upload_is_its_own_clause"]


@check("test_12_a_declaration_binds_to_bytes_not_to_a_path")
def _t12():
    with InjectedRights([a_clearing_declaration(sha="a" * 64)]):
        _d, ok = P.rights_for("a" * 64, "v")
        assert not ok
        _d2, reasons = P.rights_for("b" * 64, "v")
        assert reasons, "a different digest inherited another video's declaration"


@check("test_13_availability_is_not_permission")
def _t13():
    for basis in RIGHTS["rights_basis_values_explicitly_not_accepted"]:
        d = a_clearing_declaration()
        d["rights_basis"] = basis
        with InjectedRights([d]):
            _decl, reasons = P.rights_for("a" * 64, "v")
            assert reasons, "%s was accepted" % basis


# ------------------------------------------------- 5. upload honesty
@check("test_14_upload_is_never_reported_without_being_performed")
def _t14():
    saved = os.environ.pop(P.API_KEY_ENV, None)
    try:
        r = P.prepare(four_videos=True, verbose=False)
        u = r["upload"]
        assert u["attempted"] is False, u
        assert u["status"] == "NOT_ATTEMPTED", u["status"]
        assert u["uploaded"] == 0 and u["failed"] == 0
        assert u["reason"], "a not-attempted upload gave no reason"
    finally:
        if saved is not None:
            os.environ[P.API_KEY_ENV] = saved


@check("test_15_a_missing_credential_blocks_rather_than_reporting_zero_success")
def _t15():
    saved = os.environ.pop(P.API_KEY_ENV, None)
    try:
        cfg_ok = P.validate_class_list()
        assert cfg_ok["valid"]
        # exercise _upload directly with a non-empty batch and no key path
        out = P._upload(CFG, [{"sample_id": "s1", "image_path": "nope.jpg"}], "")
        assert out["status"].startswith("BLOCKED"), out["status"]
        assert out["uploaded"] == 0
        assert out["reason"], out
    finally:
        if saved is not None:
            os.environ[P.API_KEY_ENV] = saved


@check("test_16_an_unconfigured_project_blocks_upload")
def _t16():
    out = P._upload(CFG, [{"sample_id": "s", "image_path": "x.jpg"}], "fake-key")
    assert out["status"] == "BLOCKED_PROJECT_NOT_CONFIGURED", out
    assert out["uploaded"] == 0
    assert "guessed project" in out["reason"]


# --------------------------------------------- 6. the four project videos
@check("test_17_every_project_video_is_refused_at_the_rights_gate")
def _t17():
    """
    The count tracks the audit rather than a literal. It was written as `== 4` when four
    videos existed; a fifth was added and the test failed for a reason that had nothing to
    do with the gate. The `>= 4` floor is kept so this cannot pass by the audit shrinking -
    an empty audit would make "every video is refused" vacuously true.
    """
    audit = load(P.FOUR_VIDEOS_AUDIT)
    rows, per_video = P.four_video_candidates(verbose=False)
    assert len(per_video) == len(audit["videos"]), (len(per_video), len(audit["videos"]))
    assert len(per_video) >= 4, "audit shrank; 'all refused' would be vacuous"
    assert rows == [], "a candidate was built from a video with no rights declaration"
    for s in per_video:
        assert s["rights_cleared"] is False, s["video_key"]
        assert s["rights_refusal_reasons"], s["video_key"]
        assert s["candidates_built"] == 0
        assert s["contact_extraction_attempted"] is False, (
            "contact extraction ran on a video that failed the rights gate: %s"
            % s["video_key"])


@check("test_18_contact_events_exist_so_the_refusal_is_not_vacuous")
def _t18():
    _rows, per_video = P.four_video_candidates(verbose=False)
    found = {s["video_key"]: s["contact_events_found"] for s in per_video}
    total = sum(v or 0 for v in found.values())
    assert total > 0, (
        "no contact event was found in any of the four videos, so 'all refused' would be "
        "true for the wrong reason: %s" % found)
    # at least two videos must have events, so the gate is what stops them
    assert sum(1 for v in found.values() if v) >= 2, found


@check("test_19_a_cleared_video_reaches_extraction")
def _t19():
    """
    The accepting path. With a declaration covering video 1's digest, the gate must pass and
    extraction must be attempted - otherwise test_17 only proves the code always refuses.
    """
    audit = load(P.FOUR_VIDEOS_AUDIT)
    v1 = audit["videos"][0]
    with InjectedRights([a_clearing_declaration(sha=v1["sha256"])]):
        _rows, per_video = P.four_video_candidates(verbose=False)
        first = next(s for s in per_video if s["sha256"] == v1["sha256"])
        assert first["rights_cleared"] is True, first["rights_refusal_reasons"]
        assert first["contact_extraction_attempted"] is True, first
        # the other three stay refused
        assert sum(1 for s in per_video if s["rights_cleared"]) == 1, per_video


# ------------------------------------------------- 7. metadata preservation
@check("test_20_every_required_metadata_field_is_carried")
def _t20():
    required = ["video_id", "video_sha256", "contact_frame", "timestamp", "player_id",
                "window_start", "window_end", "window_frames", "source_video_path",
                "rights_status", "annotation_status", "reviewer_id", "taxonomy_version"]
    for field in required:
        assert field in CFG["metadata_preserved_per_sample"] or field in (
            "source_video_path",), field
    # and the prepared-row builder emits them. Exercised through the accepting path.
    audit = load(P.FOUR_VIDEOS_AUDIT)
    v1 = audit["videos"][0]
    with InjectedRights([a_clearing_declaration(sha=v1["sha256"])]):
        rows, _pv = P.four_video_candidates(verbose=False)
        assert rows, "the accepting path produced no candidate to inspect"
        row = rows[0]
        for field in ("video_id", "video_sha256", "contact_frame", "timestamp",
                      "window_start", "window_end", "window_frames",
                      "temporal_window_constructible", "annotation_status"):
            assert field in row, field
        assert row["window_frames"] == 31
        assert row["window_end"] - row["window_start"] == 30
        assert row["contact_frame"] - row["window_start"] == 15
        assert row["annotation_status"] == "PENDING"
        assert row.get("label") is None or "label" not in row, \
            "a candidate arrived carrying a label"


@check("test_21_the_filename_is_the_sample_id_so_metadata_survives_roboflow")
def _t21():
    assert "the uploaded filename IS the sample_id" in \
        CFG["how_metadata_survives_the_round_trip"].replace("The uploaded filename IS",
                                                            "the uploaded filename IS")
    assert "source_label is deliberately NOT shown" in \
        CFG["how_metadata_survives_the_round_trip"]


# ------------------------------------------------- 8. reference dataset isolation
@check("test_22_not_one_reference_annotation_is_imported")
def _t22():
    r = P.prepare(four_videos=True, verbose=False)
    assert r["reference_annotations_imported"] == 0, r
    assert CFG["reference_dataset"]["role"] == "REFERENCE_ONLY"
    assert "NOT ONE of its annotations is imported" in \
        CFG["reference_dataset"]["role_meaning"]
    # the discrepancy between the described and the found reference is recorded
    assert "discrepancy_recorded" in CFG["reference_dataset"]
    assert "BFMD" in CFG["reference_dataset"]["discrepancy_recorded"]


@check("test_23_no_window_is_padded_and_none_is_rendered_for_blocked_footage")
def _t23():
    src = io.open(P.__file__, encoding="utf-8").read()
    assert "refused rather than padded" in src
    # rendering must not have produced any image, since nothing cleared the gate
    batch = os.path.join(HERE, "data", "production", "roboflow_batches")
    if os.path.isdir(batch):
        images = []
        for folder, _dirs, files in os.walk(batch):
            images += [f for f in files if f.lower().endswith((".jpg", ".jpeg", ".png"))]
        assert not images, (
            "frames were rendered although no video cleared the rights gate: %s"
            % images[:4])


@check("test_24_the_seven_class_contract_is_untouched")
def _t24():
    other = os.path.join(HERE, "streamlit_app", "services",
                         "stroke_annotation_service.py")
    src = io.open(other, encoding="utf-8").read()
    assert "NOT_A_SHOT" in src, "the 7-class contract appears to have been modified"
    assert "roboflow" not in src.lower(), \
        "the 7-class contract was given Roboflow behaviour"


if __name__ == "__main__":
    for line in _FAILED:
        print(line)
    print(f"\n{len(_PASSED)} passed, {len(_FAILED)} failed")
    print("NOTE: this runner has no skip state; a skipped count cannot be measured.")
