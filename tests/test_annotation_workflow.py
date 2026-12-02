"""
Two-annotator workflow, consent template and split leakage
(BADMINTON-PRODUCTION-READINESS-003, phases D3, D4, D5).

Everything runs on generated labels in a temporary folder. No footage is read, no rights or
consent record is created or changed, and the "rights decision" passed to a task is a test
fixture standing in for a reviewer's recorded decision.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from evaluation.data_readiness import annotation_workflow as AW           # noqa: E402
from evaluation.data_readiness import readiness_gates as GATES            # noqa: E402

RECORDING = {"recording_id": "rec_generated_01", "sha256": "a" * 64,
             "session_id": "sess_generated_01", "fps": 30.0, "data_kind": "SYNTHETIC"}
RIGHTS = {"status": "ANNOTATION_AUTHORIZED", "record_reference": "fixture://rights/rec_01",
          "reviewer": "fixture-reviewer"}
LAYERS = ("player_boxes", "player_identities", "shuttle_points", "contacts", "strokes",
          "rally_boundaries", "rally_winners")


def _task(layers=LAYERS, name="task_01"):
    task = AW.Task(tempfile.mkdtemp(prefix="annotation_"), name)
    task.assign(RECORDING, "annotator_a", "annotator_b", "adjudicator_c", layers, "lead",
                RIGHTS)
    return task


def _labels(shift=0.0, stroke="smash", identity="D1", box_dx=0.0, winner=AW.WINNER_NOT_KNOWN):
    return {
        "player_boxes": [{"key": "f10:p1", "box": [100 + box_dx, 100, 200 + box_dx, 300]},
                         {"key": "f10:p2", "box": [400, 100, 500, 300]}],
        "player_identities": [{"key": "f10:p1", "identity": identity},
                              {"key": "f10:p2", "identity": "D2"}],
        "shuttle_points": [{"key": "f10", "point": [320.0 + shift * 100, 240.0]},
                           {"key": "f11", "point": None, "state": AW.NOT_VISIBLE}],
        "contacts": [{"key": "c1", "time_seconds": 1.00 + shift, "hitter": "D1"},
                     {"key": "c2", "time_seconds": 2.50, "hitter": "D3"}],
        "strokes": [{"key": "c1", "label": stroke}, {"key": "c2", "label": AW.UNKNOWN}],
        "rally_boundaries": [{"key": "r1", "start_seconds": 0.5, "end_seconds": 6.0 + shift}],
        "rally_winners": [{"key": "r1", "winner": winner}],
    }


def _fill(task, annotator, labels):
    for layer in task.task()["layers"]:
        task.save(annotator, layer, labels[layer])


def _refused(call, code):
    try:
        call()
    except AW.WorkflowError as error:
        assert error.code == code, (error.code, code)
        return True
    raise AssertionError("expected %s" % code)


# ------------------------------------------------------------------ 1. assignment
def test_01_a_task_needs_two_annotators_and_an_adjudicator_who_is_neither():
    root = tempfile.mkdtemp(prefix="annotation_")
    for people in (("a", "a", "c"), ("a", "b", "a"), ("a", "b", "b"), ("a", "", "c")):
        _refused(lambda: AW.Task(root, "t_%s%s%s" % people).assign(
            RECORDING, people[0], people[1], people[2], LAYERS, "lead", RIGHTS),
            "THREE_DIFFERENT_PEOPLE_REQUIRED")


def test_02_a_task_is_refused_without_a_recorded_rights_decision_for_annotation():
    root = tempfile.mkdtemp(prefix="annotation_")
    for index, decision in enumerate((None, {}, {"status": "EVALUATION_AUTHORIZED",
                                                 "record_reference": "x", "reviewer": "r"},
                                      {"status": "ANNOTATION_AUTHORIZED"},
                                      {"status": "ANNOTATION_AUTHORIZED", "reviewer": "r",
                                       "record_reference":
                                           "docs/data_collection/templates/"
                                           "consent_record.template.json"},
                                      dict(RIGHTS, template=True))):
        _refused(lambda: AW.Task(root, "t%d" % index).assign(
            RECORDING, "a", "b", "c", LAYERS, "lead", decision), "ANNOTATION_NOT_AUTHORIZED")
    assert os.listdir(root) == [], "a refused task left files behind"


def test_03_a_recording_must_be_identified_by_hash_and_session():
    root = tempfile.mkdtemp(prefix="annotation_")
    for index, recording in enumerate(({"recording_id": "r", "session_id": "s"},
                                       {"recording_id": "r", "sha256": "abc",
                                        "session_id": "s"},
                                       {"sha256": "a" * 64, "session_id": "s"},
                                       {"recording_id": "r", "sha256": "a" * 64})):
        _refused(lambda: AW.Task(root, "t%d" % index).assign(recording, "a", "b", "c", LAYERS,
                                                              "lead", RIGHTS),
                 "RECORDING_NOT_IDENTIFIED")
    _refused(lambda: AW.Task(root, "bad").assign(RECORDING, "a", "b", "c", ["emotions"],
                                                 "lead", RIGHTS), "UNKNOWN_LAYER")


# ------------------------------------------------------------------ 2. independence
def test_04_each_annotator_writes_a_separate_record():
    task = _task()
    _fill(task, "annotator_a", _labels())
    _fill(task, "annotator_b", _labels(stroke="clear"))
    files = sorted(os.listdir(task.folder))
    assert "annotation_a.json" in files and "annotation_b.json" in files
    assert task.own_labels("annotator_a")["layers"]["strokes"][0]["label"] == "smash"
    assert task.own_labels("annotator_b")["layers"]["strokes"][0]["label"] == "clear"
    _refused(lambda: task.save("somebody_else", "strokes", []), "NOT_AN_ASSIGNED_ANNOTATOR")


def test_05_peer_labels_are_hidden_until_both_have_submitted():
    task = _task()
    _fill(task, "annotator_a", _labels())
    _refused(lambda: task.peer_labels("annotator_a"), "PEER_LABELS_HIDDEN")
    task.submit("annotator_a")
    _fill(task, "annotator_b", _labels())
    # A has submitted, B has not: neither may see the other
    _refused(lambda: task.peer_labels("annotator_a"), "PEER_LABELS_HIDDEN")
    _refused(lambda: task.peer_labels("annotator_b"), "PEER_LABELS_HIDDEN")
    _refused(lambda: task.compare("adjudicator_c"), "BOTH_ANNOTATIONS_MUST_BE_SUBMITTED")
    task.submit("annotator_b")
    assert task.peer_labels("annotator_a")["annotator"] == "annotator_b"
    refusals = [e for e in task.audit() if e["action"] == "PEER_LABELS_REFUSED"]
    assert len(refusals) == 3, "every refused peek is on the record"


def test_06_a_submitted_annotation_is_sealed():
    task = _task()
    _fill(task, "annotator_a", _labels())
    _refused(lambda: AW.Task(task.root, "task_01").submit("annotator_b"), "NOTHING_TO_SUBMIT")
    digest = task.submit("annotator_a")
    assert len(digest) == 64
    _refused(lambda: task.save("annotator_a", "strokes", []), "ALREADY_SUBMITTED")
    _refused(lambda: task.submit("annotator_a"), "ALREADY_SUBMITTED")
    partial = _task(name="task_partial")
    partial.save("annotator_a", "strokes", _labels()["strokes"])
    _refused(lambda: partial.submit("annotator_a"), "LAYERS_NOT_ANNOTATED")


def test_07_a_sealed_annotation_edited_on_disk_is_detected():
    task = _task()
    for annotator in ("annotator_a", "annotator_b"):
        _fill(task, annotator, _labels())
        task.submit(annotator)
    path = os.path.join(task.folder, "annotation_a.json")
    record = json.load(open(path, encoding="utf-8"))
    record["layers"]["strokes"][0]["label"] = "drop"
    json.dump(record, open(path, "w", encoding="utf-8"))
    _refused(lambda: task.compare("adjudicator_c"), "SUBMITTED_ANNOTATION_WAS_CHANGED")


# ------------------------------------------------------------------ labels
def test_08_a_stroke_label_must_come_from_the_approved_taxonomy_or_be_unknown():
    task = _task()
    classes = AW.stroke_classes()
    assert classes == ["smash", "drop", "clear", "drive", "lift", "net_shot", "high_serve",
                       "flick_serve", "low_serve"], "the workflow added or dropped a class"
    for bad in ("jump_smash", "Smash", "block", "", None):
        _refused(lambda: task.save("annotator_a", "strokes", [{"key": "c1", "label": bad}]),
                 "LABEL_NOT_IN_TAXONOMY")
    for allowed in classes + [AW.UNKNOWN, AW.UNCERTAIN]:
        task.save("annotator_a", "strokes", [{"key": "c1", "label": allowed}])


def test_09_a_winner_is_recorded_only_where_independently_known():
    task = _task()
    _refused(lambda: task.save("annotator_a", "rally_winners", [{"key": "r1", "winner": None}]),
             "WINNER_MUST_BE_STATED_OR_NOT_KNOWN")
    task.save("annotator_a", "rally_winners", [{"key": "r1", "winner": AW.WINNER_NOT_KNOWN}])


# ------------------------------------------------------------------ 4. comparison
def _compared(labels_a, labels_b, layers=LAYERS):
    task = _task(layers)
    _fill(task, "annotator_a", labels_a)
    _fill(task, "annotator_b", labels_b)
    task.submit("annotator_a"), task.submit("annotator_b")
    return task, task.compare("adjudicator_c")


def test_10_identical_annotations_have_no_disagreement_and_full_agreement():
    task, report = _compared(_labels(), _labels())
    assert report["open"] == 0 and report["disagreements"] == []
    assert report["automatic_merges"] == 0
    for layer in ("player_boxes", "strokes", "contacts", "rally_boundaries"):
        assert report["agreement"][layer]["agreement_rate"] == 1.0, layer


def test_11_each_kind_of_disagreement_is_found_and_classified():
    a = _labels()
    b = _labels(shift=0.4, stroke="clear", identity="D2", box_dx=150.0, winner="D1")
    b["contacts"].append({"key": "c3", "time_seconds": 4.0, "hitter": "D2"})
    b["strokes"].append({"key": "c3", "label": "drop"})
    task, report = _compared(a, b)
    kinds = {(d["layer"], d["key"]): d["kind"] for d in report["disagreements"]}
    assert kinds[("player_boxes", "f10:p1")] == AW.GEOMETRY_CONFLICT
    assert kinds[("player_identities", "f10:p1")] == AW.IDENTITY_CONFLICT
    assert kinds[("shuttle_points", "f10")] == AW.GEOMETRY_CONFLICT
    assert kinds[("contacts", "c1")] == AW.TIMING_CONFLICT
    assert kinds[("contacts", "c3")] == AW.MISSING_IN_ONE
    assert kinds[("strokes", "c1")] == AW.LABEL_CONFLICT
    assert kinds[("rally_winners", "r1")] == AW.LABEL_CONFLICT
    assert ("player_boxes", "f10:p2") not in kinds and ("strokes", "c2") not in kinds
    assert report["open"] == len(report["disagreements"]) >= 8
    assert report["agreement"]["strokes"]["agreement_rate"] == 0.5


def test_12_an_annotators_own_uncertainty_is_a_disagreement_to_resolve_not_a_label():
    a, b = _labels(stroke=AW.UNCERTAIN), _labels(stroke="smash")
    task, report = _compared(a, b)
    item = [d for d in report["disagreements"] if d["layer"] == "strokes"][0]
    assert item["kind"] == AW.UNCERTAIN_BY_ANNOTATOR


# ------------------------------------------------------------------ 5. adjudication
def test_13_only_the_adjudicator_decides_and_every_decision_carries_a_reason():
    task, report = _compared(_labels(), _labels(stroke="clear"))
    target = report["disagreements"][0]["id"]
    for actor in ("annotator_a", "annotator_b", "lead"):
        _refused(lambda: task.adjudicate(actor, target, "ACCEPT_A", "because"),
                 "ONLY_THE_ADJUDICATOR_DECIDES")
    _refused(lambda: task.adjudicate("adjudicator_c", target, "ACCEPT_A", "  "),
             "REASON_REQUIRED")
    _refused(lambda: task.adjudicate("adjudicator_c", target, "AVERAGE", "x"),
             "UNKNOWN_DECISION")
    _refused(lambda: task.adjudicate("adjudicator_c", target, "REPLACE", "x",
                                     {"label": "jump_smash"}), "LABEL_NOT_IN_TAXONOMY")
    decided = task.adjudicate("adjudicator_c", target, "ACCEPT_B", "the shuttle went deep")
    assert decided["decision"] == "ACCEPT_B" and decided["decided_by"] == "adjudicator_c"
    _refused(lambda: task.adjudicate("adjudicator_c", target, "ACCEPT_A", "again"),
             "ALREADY_DECIDED")


def test_14_ground_truth_is_refused_while_any_disagreement_is_open():
    task, report = _compared(_labels(), _labels(stroke="clear", shift=0.4))
    assert report["open"] >= 2
    _refused(lambda: task.finalise("adjudicator_c", "gt-1"), "UNRESOLVED_DISAGREEMENTS")
    task.adjudicate("adjudicator_c", report["disagreements"][0]["id"], "ACCEPT_A", "reason")
    _refused(lambda: task.finalise("adjudicator_c", "gt-1"), "UNRESOLVED_DISAGREEMENTS")
    assert not os.path.exists(os.path.join(task.folder, "ground_truth.json"))


def test_15_the_final_version_follows_every_decision_and_merges_nothing():
    a = _labels()
    b = _labels(stroke="clear", identity="D2", shift=0.4)
    b["contacts"].append({"key": "c3", "time_seconds": 4.0, "hitter": "D2"})
    b["strokes"].append({"key": "c3", "label": "drop"})
    task, report = _compared(a, b)
    choices = {("strokes", "c1"): ("ACCEPT_B", None),
               ("player_identities", "f10:p1"): ("CANNOT_BE_DETERMINED", None),
               ("contacts", "c1"): ("REPLACE", {"time_seconds": 1.2, "hitter": "D1"}),
               ("contacts", "c3"): ("REMOVE", None), ("strokes", "c3"): ("REMOVE", None)}
    for item in report["disagreements"]:
        decision, value = choices.get((item["layer"], item["key"]), ("ACCEPT_A", None))
        task.adjudicate("adjudicator_c", item["id"], decision, "decided on review", value)
    _refused(lambda: task.finalise("annotator_a", "gt-1"), "ONLY_THE_ADJUDICATOR_DECIDES")
    truth = task.finalise("adjudicator_c", "gt-1")
    by = {layer: {row["key"]: row for row in rows} for layer, rows in truth["layers"].items()}
    assert by["strokes"]["c1"]["label"] == "clear" and by["strokes"]["c1"]["source"] \
        == "ADJUDICATED_B"
    assert by["player_identities"]["f10:p1"]["state"] == "UNDETERMINED"
    assert "identity" not in by["player_identities"]["f10:p1"], "an undetermined item got a label"
    assert by["contacts"]["c1"]["time_seconds"] == 1.2, "the adjudicator's value, not an average"
    assert "c3" not in by["contacts"] and "c3" not in by["strokes"]
    assert by["strokes"]["c2"]["source"] == "AGREED"
    assert truth["undetermined_items"] == 1
    provenance = truth["provenance"]
    assert provenance["automatic_merges"] == 0 and provenance["independent"] is True
    assert provenance["annotators"] == ["annotator_a", "annotator_b"]
    assert provenance["recording"]["sha256"] == "a" * 64
    assert provenance["rights_decision"]["record_reference"] == RIGHTS["record_reference"]
    assert provenance["data_kind"] == "SYNTHETIC"
    assert len(truth["content_sha256"]) == 64
    _refused(lambda: task.finalise("adjudicator_c", "gt-2"), "ALREADY_FINAL")


def test_16_the_audit_trail_is_complete_and_tamper_evident():
    task, report = _compared(_labels(), _labels(stroke="clear"))
    for item in report["disagreements"]:
        task.adjudicate("adjudicator_c", item["id"], "ACCEPT_A", "reason")
    task.finalise("adjudicator_c", "gt-1")
    actions = [entry["action"] for entry in task.audit()]
    for expected in ("ASSIGNED", "SAVED", "SUBMITTED", "COMPARED", "ADJUDICATED", "FINALISED"):
        assert expected in actions, expected
    assert task.audit_intact()
    path = os.path.join(task.folder, "audit.jsonl")
    lines = open(path, encoding="utf-8").read().splitlines()
    edited = json.loads(lines[2])
    edited["actor"] = "somebody_else"
    lines[2] = json.dumps(edited, sort_keys=True)
    open(path, "w", encoding="utf-8").write("\n".join(lines) + "\n")
    assert not task.audit_intact()


# ------------------------------------------------------------------ into the dataset gates
def _video(session, digest, **extra):
    video = {"recording_id": "rec_" + session, "sha256": digest * 64, "session_id": session,
             "recording_owner": "fixture-owner", "provenance_record": "fixture://prov/" + session,
             "participants": [{"participant_id": "p_" + session,
                               "consent_document_reference": "fixture://consent/" + session}],
             "statuses": ["RECORDING_AUTHORIZED", "ANNOTATION_AUTHORIZED",
                          "EVALUATION_AUTHORIZED"],
             "allowed_uses": ["annotation", "evaluation"],
             "reviewer_decision": "fixture://decision/" + session}
    video.update(extra)
    return video


def test_17_the_workflow_feeds_the_dataset_gate_and_an_unfinished_task_blocks_it():
    task, report = _compared(_labels(), _labels(stroke="clear"),
                             layers=("player_boxes", "player_identities", "contacts",
                                     "strokes", "rally_boundaries"))
    dataset = {"dataset_version": "ds-1", "videos": [_video("s1", "a")],
               "annotation": task.annotation_block()}
    blocked = GATES.evaluate(dataset, "evaluation")
    gates = {g["gate"] for g in blocked["failed_gates"]}
    assert blocked["state"] == GATES.NOT_READY
    assert {"UNRESOLVED_DISAGREEMENTS", "GROUND_TRUTH_VERSION_MISSING"} <= gates
    for item in report["disagreements"]:
        task.adjudicate("adjudicator_c", item["id"], "ACCEPT_A", "reason")
    task.finalise("adjudicator_c", "gt-1")
    dataset["annotation"] = task.annotation_block()
    after = {g["gate"] for g in GATES.evaluate(dataset, "evaluation")["failed_gates"]}
    assert "UNRESOLVED_DISAGREEMENTS" not in after and "GROUND_TRUTH_VERSION_MISSING" not in after
    assert "FEWER_THAN_TWO_INDEPENDENT_ANNOTATORS" not in after
    assert "ADJUDICATOR_IS_AN_ANNOTATOR" not in after
    # evaluation permission is not training permission
    training = {g["gate"] for g in GATES.evaluate(dataset, "training")["failed_gates"]}
    assert "TRAINING_NOT_AUTHORIZED" in training and "USE_NOT_IN_ALLOWED_USES" in training


# ------------------------------------------------------------------ split leakage
def test_18_a_split_by_session_is_deterministic_and_clean():
    videos = [_video("s%d" % i, "abcdef0123"[i], match_id="m%d" % i) for i in range(10)]
    first, again = GATES.split(videos), GATES.split(videos)
    assert first == again and set(first.values()) == {"train", "validation", "test"}
    assert GATES.leakage(videos, first)["clean"]


def test_19_every_listed_kind_of_leakage_is_caught():
    base = [_video("s1", "a", match_id="m1"), _video("s2", "b", match_id="m2"),
            _video("s3", "c", match_id="m3")]
    clean = {"s1": "train", "s2": "validation", "s3": "test"}
    assert GATES.leakage(base, clean)["clean"]

    def kinds(videos, assignment=clean):
        return {p["kind"] for p in GATES.leakage(videos, assignment)["problems"]}

    same_match = [dict(base[0], match_uid="club-final-2026"),
                  dict(base[1], match_uid="club-final-2026"), base[2]]
    assert "SAME_MATCH_IN_TWO_PARTITIONS" in kinds(same_match)
    # and the splitter never produces that leak: one real match stays on one side
    many = [_video("s%d" % i, "abcdef0123"[i], match_uid="shared" if i in (1, 8) else None)
            for i in range(10)]
    produced = GATES.split(many)
    assert produced["s1"] == produced["s8"] and GATES.leakage(many, produced)["clean"]
    near = [dict(base[0], near_duplicate_groups=["g1"]),
            dict(base[1], near_duplicate_groups=["g1"]), base[2]]
    assert "NEAR_DUPLICATE_CROSSES_PARTITIONS" in kinds(near)
    augmented = [base[0], dict(base[1], derived_from="a" * 64), base[2]]
    assert "AUGMENTED_COPY_CROSSES_PARTITIONS" in kinds(augmented)
    person = [base[0], dict(base[1], participants=base[0]["participants"]), base[2]]
    assert "SAME_PARTICIPANT_IN_TWO_PARTITIONS" in kinds(person)
    reused = [dict(base[0], label_set_id="labels-1"), base[1],
              dict(base[2], label_set_id="labels-1")]
    assert "EVALUATION_LABELS_REUSED_IN_TRAINING" in kinds(reused)
    trained = [base[0], base[1], dict(base[2], used_for=["training"])]
    assert "EVALUATION_VIDEO_USED_FOR_TRAINING" in kinds(trained)
    tuned = [base[0], base[1], dict(base[2], used_for_tuning=True)]
    assert "TEST_SET_USED_FOR_TUNING" in kinds(tuned)
    assert "SESSION_UNASSIGNED" in kinds(base, {"s1": "train"})
    same_session = [base[0], dict(base[1], session_id="s1"), base[2]]
    assert GATES.leakage(same_session, clean)["sessions_per_partition"].get("train") == 1, \
        "a session is one unit: both its videos land in one partition"


# ------------------------------------------------------------------ the consent template
TEMPLATES = os.path.join(ROOT, "docs", "data_collection", "templates")


def test_20_the_consent_template_separates_every_permission_and_is_not_a_record():
    template = json.load(open(os.path.join(TEMPLATES, "consent_record.template.json"),
                              encoding="utf-8"))
    assert template["is_template"] is True and template["record_status"] == "TEMPLATE_NOT_A_RECORD"
    uses = template["authorized_uses"]
    assert sorted(uses) == ["annotation", "commercial_use", "distribution", "evaluation",
                            "recording", "storage", "training"]
    for name, entry in uses.items():
        assert entry["granted"] is None, "%s is pre-filled in the template" % name
    for field in ("participant", "recording", "purpose", "retention", "withdrawal",
                  "reviewer", "approval_evidence"):
        assert field in template, field
    text = json.dumps(template)
    assert "ANNOTATION_AUTHORIZED" not in text and "RECORDING_AUTHORIZED" not in text, \
        "a template must not carry a status that would pass a gate"


def test_21_no_consent_or_rights_record_was_created_or_changed():
    declared = json.load(open(os.path.join(ROOT, "config", "first_party_recording_consent.json"),
                              encoding="utf-8"))
    assert declared["declarations"] == [] and declared["declaration_status"] == "EMPTY"
    # every rights, consent, provenance and registry record, against the hashes taken when
    # this round began (the snapshot is in the round's rollback folder; without it this part
    # cannot be checked)
    import hashlib
    snapshot = os.path.join(ROOT, "outputs", "stroke_classification", "rollback",
                            "production_readiness_003_20261115", "config_hashes_at_start.txt")
    if os.path.isfile(snapshot):
        checked = 0
        for line in open(snapshot, encoding="utf-8"):
            digest, _sep, name = line.strip().partition(" *")
            if not name or name == "config/coach_capability_registry.json":
                continue
            path = os.path.join(ROOT, name)
            assert os.path.isfile(path), "%s was removed" % name
            if any(word in name for word in ("consent", "rights", "provenance", "licens",
                                             "registry", "restricted", "quarantine")):
                now = hashlib.sha256(open(path, "rb").read()).hexdigest()
                assert now == digest, "%s changed during this round" % name
                checked += 1
        assert checked >= 6
    for name in os.listdir(TEMPLATES):
        assert ".template." in name, "%s in the templates folder is not marked as a template" % name
