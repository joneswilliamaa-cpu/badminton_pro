"""
The footage rights gate, driven BOTH ways.

WHY THIS FILE EXISTS
    A rights determination attaches to BYTES. On 2026-09-26 a file was handed over for use
    under the neutral name "video - Trim.mp4" after the name that carried its broadcast
    attribution had been removed; its bytes were identical to an already-LICENSE_BLOCKED BWF
    recording. The determination held because it was keyed on sha256, not on the filename.
    These tests keep that true, and keep the gate shut in the direction that matters.

WHAT IS DELIBERATELY NOT TESTED HERE
    Whether any particular video SHOULD be cleared. That is a human judgement recorded in
    config/footage_rights_declaration.json, and no test may substitute for it.
"""
from __future__ import annotations

import importlib.util
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

_spec = importlib.util.spec_from_file_location(
    "resolve_stroke_video_rights",
    os.path.join(ROOT, "scripts", "resolve_stroke_video_rights.py"))
RS = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(RS)

YONEX_DIGEST = "ca977719a32e772c614db60437a626deb902a1b9a5cda198572b5a1f01128675"
RENAMED_PATH = r"C:\Users\Welcome\Downloads\video - Trim.mp4"

PASSED, FAILED, SKIPPED = [], [], []


def check(name, cond):
    (PASSED if cond else FAILED).append(name)
    print(("  ok    " if cond else "  FAIL  ") + name)


def skip(name, why):
    SKIPPED.append(name)
    print("  skip  %s (%s)" % (name, why))


def declaration():
    with io.open(os.path.join(ROOT, "config", "footage_rights_declaration.json"),
                 encoding="utf-8") as fh:
        return json.load(fh)


def test_no_video_is_cleared():
    """The gate's resting state. If this ever fails, a clearance appeared from somewhere."""
    doc = RS.build()
    check("registry grants 0 RIGHTS_CLEARED", doc["summary"]["rights_cleared"] == 0)
    check("registry admits 0 to annotation",
          doc["summary"]["may_enter_annotation_pipeline"] == [])
    for v in doc["videos"]:
        check("%s may_enter_annotation_pipeline is False" % v["video_id"],
              v["may_enter_annotation_pipeline"] is False)


def test_declaration_grants_nothing_and_no_agent_wrote_one():
    d = declaration()
    check("declarations is empty", d["declarations"] == [])
    check("declaration_count is 0", d["declaration_count"] == 0)
    check("declaration_state is EMPTY", d["declaration_state"] == "EMPTY")
    hr = d.get("human_responses")
    check("human responses are recorded separately from declarations", hr is not None)
    check("recording answers added 0 declarations",
          hr["declarations_added_from_these_responses"] == 0)
    check("net effect is NO_VIDEO_CLEARED", hr["net_effect"] == "NO_VIDEO_CLEARED")
    answers = hr["responses"][0]["answers"]
    check("participant consent is recorded false",
          answers["player_consent_obtained_in_writing"]["recorded_as"] is False)
    check("commercial permission is recorded UNKNOWN, not true",
          answers["commercial_ml_training_and_deployment_permitted"]["recorded_as"] == "UNKNOWN")
    check("third-party upload is recorded UNKNOWN, not true",
          answers["third_party_upload_to_roboflow_permitted"]["recorded_as"] == "UNKNOWN")


def test_a_rename_is_the_same_video():
    """The converse of 'a re-encode is a different video'."""
    doc = RS.build()
    v2 = [v for v in doc["videos"] if v["video_id"] == "video_2_yonex_us_open"][0]
    check("v2 digest is the YONEX digest", v2["file"]["sha256"] == YONEX_DIGEST)
    names = v2["file"]["observed_filenames"]
    check("v2 records more than one observed filename", len(names) >= 2)
    check("v2 records the neutral rename", "video - Trim.mp4" in names)
    check("v2 carries an explanation of the alias", bool(v2["file"]["filename_alias_note"]))
    check("v2 remains LICENSE_BLOCKED", v2["rights_status"] == "LICENSE_BLOCKED")

    if not os.path.exists(RENAMED_PATH):
        skip("renamed file on disk resolves to v2", "file not present on this machine")
        return
    r = RS.resolve_path(RENAMED_PATH)
    check("renamed path matches v2 by bytes",
          r["matched_video_id"] == "video_2_yonex_us_open"
          and r["matched_by"] == "SHA256_OF_BYTES")
    check("renamed path is flagged as renamed", r["renamed_since_determination"] is True)
    check("renamed path is still LICENSE_BLOCKED", r["rights_status"] == "LICENSE_BLOCKED")
    check("renamed path may not annotate", r["may_enter_annotation_pipeline"] is False)


def test_an_unrecognised_file_is_unknown_not_cleared():
    """Absence of a record is not a clearance - the vacuous-gate trap, in rights form."""
    probe = os.path.join(os.environ.get("TEMP", ROOT), "_rights_gate_probe.bin")
    io.open(probe, "wb").write(b"these bytes are in no findings record")
    try:
        r = RS.resolve_path(probe)
        check("unrecognised digest is RIGHTS_UNKNOWN", r["rights_status"] == "RIGHTS_UNKNOWN")
        check("unrecognised digest may not annotate",
              r["may_enter_annotation_pipeline"] is False)
        check("unrecognised digest matches no record", r["matched_video_id"] is None)
    finally:
        os.remove(probe)

    missing = os.path.join(os.environ.get("TEMP", ROOT), "_definitely_absent_video.mp4")
    r = RS.resolve_path(missing)
    check("a missing file is not cleared", r["rights_status"] != RS.RIGHTS_CLEARED)


def test_blocked_sources_are_refused_by_name():
    """The two BWF broadcasts must stay blocked, and say why."""
    doc = RS.build()
    for key in ("video_1_kff_singapore", "video_2_yonex_us_open"):
        v = [x for x in doc["videos"] if x["video_id"] == key][0]
        check("%s is LICENSE_BLOCKED" % key, v["rights_status"] == "LICENSE_BLOCKED")
        check("%s redistribution is PROHIBITED" % key,
              v["redistribution_status"] == "PROHIBITED")
        check("%s cites its evidence" % key, len(v["evidence_reference"]) >= 1)


def test_operator_authorization_is_recorded_but_grants_nothing():
    """
    On 2026-09-26 the operator authorized use of three files, one of them an already-blocked
    BWF broadcast, while stating that the instruction was not evidence of owning the rights.
    Both halves have to survive: the authorization is recorded, and it moves nothing.
    """
    doc = RS.build()
    auth = doc["operator_use_authorization"]
    check("3 videos carry a use-authorization", auth["count"] == 3)
    check("the authorization changed no rights status",
          auth["changed_any_rights_status"] is False)
    check("the authorization cleared no video", auth["cleared_any_video"] == 0)
    check("the separation is stated in the registry",
          "recorded separately from documentary evidence" in auth["separation_statement"])

    authorized = [v for v in doc["videos"] if v["operator_use_authorized"]]
    check("authorized videos are findable by field", len(authorized) == 3)
    for v in authorized:
        check("%s final == documentary" % v["video_id"],
              v["final_rights_status"] == v["documentary_rights_status"])
        check("%s records the operator's words" % v["video_id"],
              bool(v["operator_statement"]))
        check("%s still may not annotate" % v["video_id"],
              v["may_enter_annotation_pipeline"] is False)
        check("%s has no rights-holder authorization on file" % v["video_id"],
              v["evidence"]["documentary_authorization_from_rights_holder"] is None)

    kff = [v for v in doc["videos"] if v["video_id"] == "video_1_kff_singapore"][0]
    check("the authorized BWF broadcast is still LICENSE_BLOCKED",
          kff["final_rights_status"] == "LICENSE_BLOCKED")
    check("the authorized BWF broadcast still prohibits redistribution",
          kff["redistribution_status"] == "PROHIBITED")

    d = declaration()
    block = d.get("operator_use_authorizations") or {}
    check("the declaration holds the authorizations", len(block.get("authorizations") or []) == 3)
    check("the declaration says the gate is unmoved",
          block.get("net_effect_on_the_gate", "").startswith("NONE"))
    check("authorizing use added no declaration entry", d["declarations"] == [])
    for a in block["authorizations"]:
        check("%s authorization establishes only use" % a["matched_video_id"],
              a["establishes"] == ["operator_use_authorized"])
        check("%s consent is not invented" % a["matched_video_id"],
              a["does_not_establish"]["player_consent_obtained"] is not True)
        check("%s commercial training is not invented" % a["matched_video_id"],
              a["does_not_establish"]["commercial_training_permitted"] != True)  # noqa: E712


def test_the_invariant_is_enforced_not_merely_documented():
    """build() must REFUSE to write a registry where an authorization upgraded a status."""
    original = RS.FINDINGS["video_1_kff_singapore"]["resolution"]
    try:
        RS.FINDINGS["video_1_kff_singapore"]["resolution"] = RS.RIGHTS_CLEARED
        raised = False
        try:
            RS.build()
        except AssertionError:
            raised = True
        check("clearing an authorized video makes build() raise", raised)
    finally:
        RS.FINDINGS["video_1_kff_singapore"]["resolution"] = original
    check("the finding was restored",
          RS.FINDINGS["video_1_kff_singapore"]["resolution"] == original)
    check("the registry rebuilds cleanly afterwards", RS.build()["summary"]["rights_cleared"] == 0)


def test_roboflow_eligibility_refuses_and_can_also_accept():
    """
    0 eligible means nothing unless the checker CAN return eligible. So the refusing path and
    the accepting path are both exercised, the second on a hypothetical declaration held in
    memory - config/footage_rights_declaration.json is never written by this test.
    """
    spec = importlib.util.spec_from_file_location(
        "check_roboflow_eligibility",
        os.path.join(ROOT, "scripts", "check_roboflow_eligibility.py"))
    CRE = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(CRE)

    rows = CRE.evaluate()
    check("no video is Roboflow eligible", not any(r["roboflow_eligible"] for r in rows))
    check("no video satisfies a single criterion",
          max(r["criteria_satisfied"] for r in rows) == 0)
    authorized = [r for r in rows if r["operator_use_authorized"]]
    check("3 videos are use-authorized", len(authorized) == 3)
    for r in authorized:
        check("%s is use-authorized yet 0/5" % r["video_id"], r["criteria_satisfied"] == 0)
        check("%s lists all five as blocking" % r["video_id"], len(r["blocking_criteria"]) == 5)

    # the accepting path, on a hypothetical declaration for V3
    v3 = "ace52375cd244908bf58dbaf0d7ab82a3b2b361c9afc6e03588f8234107472ef"
    hypothetical = declaration()
    hypothetical["declarations"] = [{
        "video_sha256": v3,
        "rights_basis": "SELF_RECORDED_VENUE_PERMISSION",
        "commercial_training_permitted": True,
        "deployment_permitted": True,
        "derived_clip_redistribution_permitted": True,
        "third_party_upload_permitted": True,
        "player_consent_obtained": True,
    }]
    accepted = CRE.evaluate(declaration=hypothetical)
    hit = [r for r in accepted if r["sha256"] == v3][0]
    check("a complete declaration makes V3 eligible", hit["roboflow_eligible"] is True)
    check("a complete declaration satisfies all five", hit["criteria_satisfied"] == 5)
    check("the other videos stay ineligible",
          sum(1 for r in accepted if r["roboflow_eligible"]) == 1)

    # and one missing field must be enough to refuse
    for label, field in CRE.CRITERIA:
        partial = declaration()
        entry = dict(hypothetical["declarations"][0])
        entry[field] = False if field != "rights_basis" else "DOWNLOADED_FROM_YOUTUBE"
        partial["declarations"] = [entry]
        one = [r for r in CRE.evaluate(declaration=partial) if r["sha256"] == v3][0]
        check("withholding %s alone refuses V3" % label, one["roboflow_eligible"] is False)

    # the real file is untouched by any of the above
    check("the declaration on disk is still empty", declaration()["declarations"] == [])


def test_no_reviewer_holds_rights_authority():
    doc = RS.build()
    check("0 rights reviewers available", doc["rights_reviewers_available"] == 0)
    for v in doc["videos"]:
        check("%s carries no reviewer signature" % v["video_id"], v["reviewer"] is None)


def main():
    print("=" * 78)
    print("FOOTAGE RIGHTS GATE")
    print("=" * 78)
    for fn in (test_no_video_is_cleared,
               test_declaration_grants_nothing_and_no_agent_wrote_one,
               test_a_rename_is_the_same_video,
               test_an_unrecognised_file_is_unknown_not_cleared,
               test_blocked_sources_are_refused_by_name,
               test_operator_authorization_is_recorded_but_grants_nothing,
               test_the_invariant_is_enforced_not_merely_documented,
               test_roboflow_eligibility_refuses_and_can_also_accept,
               test_no_reviewer_holds_rights_authority):
        print("\n" + fn.__name__)
        fn()
    print()
    print("passed %d, failed %d, skipped %d" % (len(PASSED), len(FAILED), len(SKIPPED)))
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
