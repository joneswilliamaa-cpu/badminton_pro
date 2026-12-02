"""
First-party data readiness: consent gates, two-annotator agreement, split and leakage
(BADMINTON-PRODUCTION-HARDENING-002, workstream D).

Every record below is a TEST FIXTURE built in memory. None is written to a consent, rights,
reviewer or provenance register, and none describes real footage or a real person.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from evaluation.data_readiness import agreement as AG                     # noqa: E402
from evaluation.data_readiness import readiness_gates as RG               # noqa: E402

ALL_STATUSES = ["RECORDING_AUTHORIZED", "ANNOTATION_AUTHORIZED", "EVALUATION_AUTHORIZED",
                "TRAINING_AUTHORIZED", "COMMERCIAL_USE_AUTHORIZED"]


def _video(index, session=None, participants=("P-001", "P-002"), statuses=None, uses=None):
    return {"recording_id": "FIXTURE-REC-%02d" % index,
            "session_id": session or "FIXTURE-SES-%02d" % index, "match_id": "M01",
            "sha256": hashlib.sha256(b"fixture-%d" % index).hexdigest(),
            "recording_owner": "fixture owner", "provenance_record": "fixture-prov-%d" % index,
            "participants": [{"participant_id": p, "consent_document_reference": "doc-" + p}
                             for p in participants],
            "statuses": list(ALL_STATUSES if statuses is None else statuses),
            "allowed_uses": list(uses or ["annotation", "evaluation", "training",
                                          "commercial"]),
            "reviewer_decision": "fixture-decision-%d" % index}


def _dataset(count=6, **video_kw):
    videos = [_video(i, participants=("P-%03d" % (2 * i), "P-%03d" % (2 * i + 1)), **video_kw)
              for i in range(count)]
    return {"dataset_version": "fixture-v1", "videos": videos,
            "annotation": {"annotators": ["ann-a", "ann-b"], "independent": True,
                           "adjudicator": "adj-c", "open_disagreements": 0,
                           "ground_truth_version": "gt-fixture-1",
                           "agreement": {"label_agreement": 0.9, "event_timing": 0.9,
                                         "box_iou": 0.9, "identity_agreement": 0.95,
                                         "rally_boundary": 0.9}}}


def _gates(result):
    return {g["gate"] for g in result["failed_gates"]}


# ------------------------------------------------------------------ consent and rights
def test_01_a_complete_fixture_dataset_is_ready_for_evaluation():
    result = RG.evaluate(_dataset(), RG.USE_EVALUATION)
    assert result["state"] == RG.READY, result["failed_gates"]
    assert result["benchmark_scope"] == "ADEQUATE"


def test_02_annotations_alone_never_make_a_dataset_eligible():
    dataset = _dataset()
    for video in dataset["videos"]:
        video["statuses"], video["reviewer_decision"] = [], None
        video["participants"] = [{"participant_id": "P-x"}]
        video["provenance_record"] = None
    gates = _gates(RG.evaluate(dataset, RG.USE_EVALUATION))
    assert {"RECORDING_NOT_AUTHORIZED", "EVALUATION_NOT_AUTHORIZED", "NO_REVIEWER_DECISION",
            "CONSENT_REFERENCE_MISSING", "PROVENANCE_RECORD_MISSING"} <= gates


def test_03_missing_consent_for_one_participant_blocks_the_video():
    dataset = _dataset()
    dataset["videos"][2]["participants"][1].pop("consent_document_reference")
    result = RG.evaluate(dataset, RG.USE_EVALUATION)
    assert result["state"] == RG.NOT_READY
    assert {"gate": "CONSENT_REFERENCE_MISSING", "video": "FIXTURE-REC-02"} \
        in result["failed_gates"]


def test_04_withdrawn_restricted_and_pending_each_block_every_use():
    for status in ("WITHDRAWN", "RESTRICTED", "PENDING_REVIEW"):
        for use in (RG.USE_ANNOTATION, RG.USE_EVALUATION, RG.USE_TRAINING, RG.USE_COMMERCIAL):
            dataset = _dataset()
            dataset["videos"][0]["statuses"].append(status)
            result = RG.evaluate(dataset, use)
            assert result["state"] == RG.NOT_READY, (status, use)
            assert "STATUS_" + status in _gates(result)


def test_05_no_status_implies_another():
    """Training authorisation does not grant evaluation, and so on for every pair."""
    for use, needed in RG.STATUS_FOR_USE.items():
        others = [s for s in ALL_STATUSES if s not in (needed,)]
        result = RG.evaluate(_dataset(statuses=others), use)
        assert result["state"] == RG.NOT_READY, use
        assert needed.replace("_AUTHORIZED", "") + "_NOT_AUTHORIZED" in _gates(result)
    # recording authorisation alone grants nothing further
    only_recording = RG.evaluate(_dataset(statuses=["RECORDING_AUTHORIZED"]),
                                 RG.USE_ANNOTATION)
    assert "ANNOTATION_NOT_AUTHORIZED" in _gates(only_recording)
    # and an authorised use still needs the recording itself to be authorised
    no_recording = RG.evaluate(_dataset(statuses=["EVALUATION_AUTHORIZED"]), RG.USE_EVALUATION)
    assert "RECORDING_NOT_AUTHORIZED" in _gates(no_recording)


def test_06_allowed_uses_are_checked_as_well_as_statuses_and_unknown_uses_are_refused():
    result = RG.evaluate(_dataset(uses=["annotation"]), RG.USE_TRAINING)
    assert "USE_NOT_IN_ALLOWED_USES" in _gates(result)
    assert "UNKNOWN_USE" in _gates(RG.evaluate(_dataset(), "resale"))


def test_07_hash_owner_version_and_duplicates_are_gates():
    dataset = _dataset()
    dataset["videos"][0]["sha256"] = "abc"
    dataset["videos"][1]["recording_owner"] = ""
    dataset["videos"][3]["sha256"] = dataset["videos"][2]["sha256"]
    dataset["dataset_version"] = None
    gates = _gates(RG.evaluate(dataset, RG.USE_EVALUATION))
    assert {"HASH_MISSING", "RECORDING_OWNER_MISSING", "DUPLICATE_VIDEO_HASH",
            "DATASET_VERSION_MISSING"} <= gates
    assert "NO_VIDEOS" in _gates(RG.evaluate({"dataset_version": "v", "videos": []},
                                             RG.USE_EVALUATION))


# ------------------------------------------------------------------ two annotators
def test_08_one_annotator_or_a_shared_adjudicator_is_not_ground_truth():
    for change, gate in (
            ({"annotators": ["ann-a"]}, "FEWER_THAN_TWO_INDEPENDENT_ANNOTATORS"),
            ({"annotators": ["ann-a", "ann-a"]}, "FEWER_THAN_TWO_INDEPENDENT_ANNOTATORS"),
            ({"independent": False}, "ANNOTATORS_NOT_INDEPENDENT"),
            ({"adjudicator": None}, "NO_ADJUDICATOR"),
            ({"adjudicator": "ann-b"}, "ADJUDICATOR_IS_AN_ANNOTATOR"),
            ({"open_disagreements": 3}, "UNRESOLVED_DISAGREEMENTS"),
            ({"ground_truth_version": ""}, "GROUND_TRUTH_VERSION_MISSING")):
        dataset = _dataset()
        dataset["annotation"].update(change)
        assert gate in _gates(RG.evaluate(dataset, RG.USE_EVALUATION)), change
    unknown = _dataset()
    unknown["annotation"].pop("open_disagreements")
    assert "UNRESOLVED_DISAGREEMENTS" in _gates(RG.evaluate(unknown, RG.USE_EVALUATION)), \
        "an unstated disagreement count is not zero"


def test_09_agreement_must_be_measured_and_above_the_floor():
    low = _dataset()
    low["annotation"]["agreement"]["label_agreement"] = 0.5
    assert "AGREEMENT_BELOW_FLOOR" in _gates(RG.evaluate(low, RG.USE_EVALUATION))
    missing = _dataset()
    missing["annotation"]["agreement"].pop("identity_agreement")
    assert "AGREEMENT_NOT_MEASURED" in _gates(RG.evaluate(missing, RG.USE_EVALUATION))


def test_10_box_and_keypoint_agreement_known_answers():
    a = {(0, "p1"): [0, 0, 10, 10], (1, "p1"): [0, 0, 10, 10], (2, "p1"): [0, 0, 10, 10]}
    b = {(0, "p1"): [0, 0, 10, 10], (1, "p1"): [5, 0, 15, 10], (3, "p1"): [0, 0, 10, 10]}
    out = AG.box_agreement(a, b, min_iou=0.7)
    assert out["compared"] == 2 and out["items"] == 4
    assert abs(out["mean_iou"] - (1.0 + 1 / 3) / 2) < 1e-4
    reasons = sorted(d["reason"] for d in out["disagreements"])
    assert reasons == ["LOW_IOU", "ONLY_ONE_ANNOTATOR", "ONLY_ONE_ANNOTATOR"]
    ka = {(0, "p1", "wrist"): (100.0, 100.0), (0, "p1", "knee"): (100.0, 200.0)}
    kb = {(0, "p1", "wrist"): (103.0, 104.0), (0, "p1", "knee"): (100.0, 240.0)}
    scale = {key: 100.0 for key in ka}
    kp = AG.keypoint_agreement(ka, kb, scale, max_normalised=0.1)
    assert abs(kp["mean_normalised_distance"] - (0.05 + 0.40) / 2) < 1e-4
    assert [d["item"][2] for d in kp["disagreements"]] == ["knee"]


def test_11_identity_agreement_ignores_naming_and_counts_real_swaps():
    a = {(f, b): ("left" if b == 0 else "right") for f in range(10) for b in (0, 1)}
    renamed = {key: ("A" if value == "left" else "B") for key, value in a.items()}
    assert AG.identity_agreement(a, renamed)["agreement_rate"] == 1.0
    swapped = dict(renamed)
    for f in range(6, 10):                                   # the annotators disagree after f=6
        swapped[(f, 0)], swapped[(f, 1)] = "B", "A"
    out = AG.identity_agreement(a, swapped)
    assert out["agreement_rate"] == 0.6 and len(out["disagreements"]) == 8


def test_12_event_timing_label_and_rally_agreement_known_answers():
    timing = AG.event_timing_agreement([10, 50, 90, 130], [11, 49, 200], tolerance=3)
    assert timing["matched"] == 2 and timing["only_annotator_a"] == [90, 130]
    assert timing["only_annotator_b"] == [200] and timing["mean_absolute_difference"] == 1.0
    assert timing["agreement_rate"] == 0.4
    la = {1: "smash", 2: "clear", 3: "UNKNOWN", 4: "drop", 5: "UNKNOWN"}
    lb = {1: "smash", 2: "drop", 3: "UNKNOWN", 4: "drop", 5: "clear"}
    labels = AG.label_agreement(la, lb)
    assert labels["agreement_rate"] == 0.6 and labels["unknown_by_a"] == 2
    assert {d["item"] for d in labels["disagreements"]} == {2, 5}, \
        "UNKNOWN against a class is a disagreement; two UNKNOWNs agree"
    assert -1.0 <= labels["cohens_kappa"] <= 1.0
    same = AG.label_agreement({1: "x", 2: "x"}, {1: "x", 2: "x"})
    assert same["agreement_rate"] == 1.0 and same["cohens_kappa"] is None
    rallies = AG.rally_boundary_agreement([(0, 10), (20, 30), (40, 50)], [(1, 10), (20, 26)])
    assert rallies["matched"] == 2 and rallies["only_annotator_a"] == [(40, 50)]
    assert abs(rallies["mean_tiou"] - (0.9 + 0.6) / 2) < 1e-4


def test_13_agreement_functions_return_disagreements_and_never_a_merged_label():
    out = AG.label_agreement({1: "smash"}, {1: "clear"})
    assert out["disagreements"] == [{"item": 1, "a": "smash", "b": "clear"}]
    for function in (AG.box_agreement, AG.label_agreement, AG.identity_agreement):
        result = function({}, {})
        assert "merged" not in result and "consensus" not in result


# ------------------------------------------------------------------ split and leakage
def test_14_the_split_is_by_session_deterministic_and_clean():
    videos = _dataset(count=20)["videos"]
    first, again = RG.split(videos, "seed-1"), RG.split(list(reversed(videos)), "seed-1")
    assert first == again, "order of input must not change the split"
    assert RG.split(videos, "seed-2") != first
    assert set(first.values()) == set(RG.PARTITIONS)
    report = RG.leakage(videos, first)
    assert report["clean"], report["problems"]
    assert sum(report["sessions_per_partition"].values()) == 20


def test_15_two_videos_of_one_session_always_land_together():
    videos = [_video(i, session="FIXTURE-SES-%02d" % (i // 3),
                     participants=("P-%03d" % (i // 3),)) for i in range(18)]
    assignment = RG.split(videos)
    assert len(assignment) == 6
    assert RG.leakage(videos, assignment)["clean"]


def test_16_sessions_sharing_a_participant_are_kept_on_one_side():
    videos = _dataset(count=12)["videos"]
    videos[7]["participants"][0]["participant_id"] = videos[2]["participants"][0][
        "participant_id"]
    assignment = RG.split(videos)
    assert assignment[videos[7]["session_id"]] == assignment[videos[2]["session_id"]]
    assert RG.leakage(videos, assignment)["clean"]


def test_17_every_kind_of_leak_is_detected():
    videos = _dataset(count=10)["videos"]
    clean = RG.split(videos)
    train = next(v for v in videos if clean[v["session_id"]] == "train")
    test = next(v for v in videos if clean[v["session_id"]] == "test")

    def kinds(mutate):
        vs, assignment = copy.deepcopy(videos), dict(clean)
        mutate(vs, assignment)
        return {p["kind"] for p in RG.leakage(vs, assignment)["problems"]}

    def same_participant(vs, _a):
        next(v for v in vs if v["recording_id"] == test["recording_id"])["participants"][0][
            "participant_id"] = train["participants"][0]["participant_id"]

    def augmented_copy(vs, a):
        copy_ = _video(99, session="FIXTURE-SES-AUG", participants=("P-900",))
        copy_["derived_from"] = train["sha256"]
        vs.append(copy_)
        a["FIXTURE-SES-AUG"] = "test"

    def near_duplicate(vs, _a):
        for video in vs:
            if video["recording_id"] in (train["recording_id"], test["recording_id"]):
                video["near_duplicate_groups"] = ["dup-1"]

    def same_video(vs, a):
        twin = copy.deepcopy(train)
        twin["recording_id"], twin["session_id"] = "FIXTURE-TWIN", "FIXTURE-SES-TWIN"
        twin["participants"] = [{"participant_id": "P-901",
                                 "consent_document_reference": "d"}]
        vs.append(twin)
        a["FIXTURE-SES-TWIN"] = "test"

    def eval_used_for_training(vs, _a):
        next(v for v in vs if v["recording_id"] == test["recording_id"])["used_for"] = [
            "training"]

    def test_tuning(vs, _a):
        next(v for v in vs if v["recording_id"] == test["recording_id"])[
            "used_for_tuning"] = True

    def unassigned(vs, a):
        a.pop(train["session_id"])

    assert "SAME_PARTICIPANT_IN_TWO_PARTITIONS" in kinds(same_participant)
    assert "AUGMENTED_COPY_CROSSES_PARTITIONS" in kinds(augmented_copy)
    assert "NEAR_DUPLICATE_CROSSES_PARTITIONS" in kinds(near_duplicate)
    assert "SAME_VIDEO_IN_TWO_PARTITIONS" in kinds(same_video)
    assert "EVALUATION_VIDEO_USED_FOR_TRAINING" in kinds(eval_used_for_training)
    assert "TEST_SET_USED_FOR_TUNING" in kinds(test_tuning)
    assert "SESSION_UNASSIGNED" in kinds(unassigned)


def test_18_a_leaking_split_fails_readiness_and_too_few_sessions_is_limited():
    dataset = _dataset(count=10)
    assignment = RG.split(dataset["videos"])
    dataset["split"] = assignment
    assert RG.evaluate(dataset, RG.USE_TRAINING)["state"] == RG.READY
    test_video = next(v for v in dataset["videos"] if assignment[v["session_id"]] == "test")
    test_video["used_for"] = ["training"]
    result = RG.evaluate(dataset, RG.USE_TRAINING)
    assert "SPLIT_EVALUATION_VIDEO_USED_FOR_TRAINING" in _gates(result)
    no_split = _dataset(count=10)
    assert "NO_SPLIT_DEFINED" in _gates(RG.evaluate(no_split, RG.USE_TRAINING))
    small = RG.evaluate(_dataset(count=3), RG.USE_EVALUATION)
    assert small["benchmark_scope"] == "LIMITED" and small["independent_groups"] == 3


# ------------------------------------------------------------------ the registers
def test_19_this_round_created_no_consent_rights_or_reviewer_record():
    consent = json.load(open(os.path.join(ROOT, "config", "first_party_recording_consent.json"),
                             encoding="utf-8"))
    assert consent["declaration_status"] == "EMPTY" and consent["declaration_count"] == 0
    assert consent["declarations"] in (0, [], {})
    reviewers = json.load(open(os.path.join(ROOT, "config", "reviewer_registry.json"),
                               encoding="utf-8"))
    assert reviewers["reviewer_registry_state"] == "EMPTY"
    assert reviewers["no_reviewer_was_invented"] is True


def test_20_the_five_data_collection_documents_exist_and_carry_the_required_sections():
    folder = os.path.join(ROOT, "docs", "data_collection")
    needed = {
        "FIRST_PARTY_RECORDING_GUIDE.md": ("Camera placement", "Doubles", "SHA-256",
                                           "Consent record references"),
        "CONSENT_AND_RIGHTS_WORKFLOW.md": ("WITHDRAWN", "TRAINING_AUTHORIZED", "LEGAL REVIEW",
                                           "not legal advice", "Withdrawal"),
        "ANNOTATION_GUIDELINES.md": ("Shuttle", "Contact", "UNKNOWN", "Rally", "Pose"),
        "ANNOTATION_ADJUDICATION_WORKFLOW.md": ("independently", "Adjudication",
                                                "agreement", "version"),
        "DATASET_SPLIT_POLICY.md": ("session", "leakage", "participant", "LIMITED"),
    }
    for name, phrases in needed.items():
        text = open(os.path.join(folder, name), encoding="utf-8").read()
        for phrase in phrases:
            assert phrase in text, (name, phrase)
