"""
The real-footage evaluation path for the doubles stroke classifiers
(src/doubles_stroke/footage_evaluation.py, scripts/doubles_footage_evaluation.py) and the fixes to
scripts/doubles_evaluation.py.

Every row here is built in memory or in a temporary folder. The labels, results and approval
records are TEST FIXTURES, never written to the project's config, and no figure here is an
accuracy: the tests show the gates stop before anything is read, the denominators are the
defined ones, and a stroke read from the wrong player is never credited.
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import re
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.contact_events import hitter_attribution as HA                    # noqa: E402
from src.contact_events import production_layers as PL                     # noqa: E402
from src.contact_events import synthetic_rally as SR                       # noqa: E402
from src.doubles_stroke import dataset as DS                               # noqa: E402
from src.doubles_stroke import footage_evaluation as FE                    # noqa: E402
from src.doubles_stroke import rules as RS                                 # noqa: E402

SHA, SHA2 = "a" * 64, "b" * 64
REC_SHA, ADJ_SHA = "c" * 64, "d" * 64
LABELS = list(RS.RULES)
SESSION = {"session_id": "s1", "video_sha256": SHA, "group": "m1", "partition": "HELDOUT",
           "camera": "side", "exclusions": []}
SLOT = {1: "A", 2: "B", 3: "C", 4: "D"}
GEOM = {"width": 1280, "height": 720, "status": "VALID", "source": "SYNTHETIC_DECLARED"}
PEOPLE = {"STROKE_ANNOTATE_PASS_1": ["p1"], "STROKE_ANNOTATE_PASS_2": ["p2"],
          "STROKE_ADJUDICATE": ["adj"], "DATASET_RIGHTS_REVIEW": ["rr"]}


def _rec(eid, frame, track=1, label="smash", **over):
    """An adjudicated export record (four_player_stroke_annotation/2 fields the evaluation reads)."""
    r = {"event_id": eid, "video_sha256": SHA, "match_id": "m1", "contact_frame": frame,
         "hitter": SLOT.get(track, "A"), "hitter_track_id_at_contact": track,
         "hitter_uncertainty": None, "stroke_status": "LABELLED", "stroke_label": label,
         "stroke_uncertainty": None, "status": "VERIFIED", "review_status": "APPROVED",
         "annotator_id": "ann1", "reviewer_id": "rev1", "ai_suggestions_shown": False,
         "origin": "MANUAL", "source_refs": [], "near_duplicate_of": None, "synthetic": False,
         "taxonomy_id": "tax", "taxonomy_version": "1", "contact_visibility": "CLEAR",
         "contact_quality": "GOOD"}
    r.update(over)
    return r


def _outside(eid, frame, track, reason="NOT_A_CANDIDATE_LABEL"):
    return _rec(eid, frame, track, label=None, stroke_status="UNKNOWN",
                stroke_uncertainty={"reason": reason, "candidates": [], "note": "a block"})


def _pred(frame, track, stroke=None, rule=None, reason=None, reasons=None, evidence=None):
    """A classifier record shaped like rules.classify_one's."""
    named = stroke is not None
    return {"event_id": "ce_%d" % frame, "frame": frame, "hitter_track_id": track,
            "status": "CLASSIFIED" if named else "ABSTAINED",
            "stroke": stroke if named else "UNKNOWN", "rule_id": rule if named else None,
            "confidence": 0.7 if named else None, "confidence_meaning": RS.CONFIDENCE_MEANING,
            "abstention_reason": None if named else reason,
            "reasons": reasons if reasons is not None else ([] if named else [reason]),
            "evidence_summary": "height OVERHEAD, flight FAST" if named else
            "no evaluable evidence", "evidence": evidence, "classifier_mode": RS.MODE,
            "classifier_version": "v1",
            "hitter_attribution_status": "TRACK" if isinstance(track, int) else "UNKNOWN"}


def _set():
    """Twelve eligible events with known outcomes, one excluded event and one extra detection."""
    recs = [_rec("e1", 20, 1, "smash"), _rec("e2", 40, 2, "clear"), _rec("e3", 60, 3, "drop"),
            _rec("e4", 80, 4, "lift"), _rec("e5", 100, 1, "drive"), _rec("e6", 120, 2, "smash"),
            _rec("e7", 140, 3, "net_shot"), _rec("e8", 160, 4, "clear"),
            _rec("e9", 180, 1, "smash"), _rec("e10", 200, 2, "lift"),
            _outside("e11", 220, 3), _outside("e12", 240, 4, "POSSIBLE_PUSH_RUSH"),
            _rec("e13", 260, 1, "smash", hitter="UNKNOWN", hitter_track_id_at_contact=None,
                 hitter_uncertainty={"reason": "PLAYERS_OVERLAP", "candidates": [], "note": ""})]
    evidence = {"signals": {"contact.height_bh": {"state": "MISSING",
                                                  "reason": "NO_OBSERVED_SHUTTLE_AT_CONTACT"},
                            "hitter.depth_m": {"state": "MEASURED", "value": 3.0}}}
    preds = [_pred(20, 1, "smash", "RB-SMASH-1"), _pred(40, 2, "clear", "RB-CLEAR-1"),
             _pred(61, 3, "drop", "RB-DROP-1"), _pred(80, 4, "lift", "RB-LIFT-1"),
             _pred(100, 1, "smash", "RB-SMASH-1"), _pred(120, 4, "smash", "RB-SMASH-1"),
             _pred(140, 3, reason="RULE_CONFLICT", reasons=["RULE_CONFLICT", "NOT_RULED_OUT:drop"]),
             _pred(160, 4, reason="INSUFFICIENT_EVIDENCE",
                   reasons=["INSUFFICIENT_EVIDENCE", "MISSING:contact.height_bh"],
                   evidence=evidence),
             _pred(180, None, reason="HITTER_UNKNOWN", reasons=["HITTER_UNKNOWN", "SIDE_UNRESOLVED"]),
             _pred(220, 3, reason="NO_RULE_MATCHED",
                   reasons=["NO_RULE_MATCHED", "POSSIBLY_A_STROKE_OUTSIDE_THE_TAXONOMY"]),
             _pred(240, 4, "drive", "RB-DRIVE-1"), _pred(260, 1, "smash", "RB-SMASH-1"),
             _pred(300, 2, "smash", "RB-SMASH-1")]
    return recs, preds


def _rows(recs=None, preds=None, session=SESSION, tol=2):
    if recs is None:
        recs, preds = _set()
    events = FE.truth_events(recs, session, LABELS, "tax", "1")
    return FE.pair(events, preds, tol)


def _by(rows, eid):
    return next(r for r in rows if r["event_id"] == eid)


def _write(path, doc):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        if isinstance(doc, str):
            fh.write(doc)
        else:
            json.dump(doc, fh)


PRACTICE = "SYNTHETIC_DEMO_PRACTICE_ONLY_NOT_ANNOTATION_OR_TRAINING_DATA"


def _export_manifest(adjudicated=12, **over):
    """An annotation export's manifest, with only the fields the readiness check reads."""
    return {"schema": FE.EXPORT_SCHEMA, "synthetic": False, "purpose": FE.EXPORT_PURPOSE,
            "counts": {"by_partition": {FE.ADJUDICATED_PARTITION: adjudicated}}, **over}


def _env(d, calls=None, dev=False):
    """Every record a READY evaluation needs, in a temporary folder (fixtures, not approvals).
    The injected loaders note each call in `calls`. `dev` adds a development-partition session,
    which a first evaluation must never read. The export folder is `d/exports/export_x`, named by
    the freeze record (absolute, so it resolves outside the repository)."""
    calls = {} if calls is None else calls
    paths = {k: os.path.join(d, k + (".jsonl" if k in ("contract_approvals", "rights_ledger",
                                                       "permissions") else ".json"))
             for k in FE.PATHS}
    paths["status_root"] = os.path.join(d, "status")
    export_dir = os.path.join(d, "exports", "export_x")
    _write(paths["contract"], {"status": "APPROVED"})
    _write(paths["contract_approvals"], '{"fixture": true}\n')
    _write(paths["taxonomy"], {"status": "APPROVED", "owner_approval_reference": "TEST-FIXTURE",
                               "labels": LABELS, "id": "tax", "version": "1"})
    _write(os.path.join(export_dir, FE.EXPORT_MANIFEST), _export_manifest())
    # rows that are not JSON: readiness must never read them
    _write(os.path.join(export_dir, "records.jsonl"), "not json {")
    held = {"session_id": "s1", "video_sha256": SHA, "partition": "HELDOUT", "group": "m1",
            "camera": "side", "label_files": {"adjudicated_sha256": ADJ_SHA},
            "annotators": {"pass_1": "p1", "pass_2": "p2", "adjudicator": "adj"},
            "exclusions": []}
    sessions = [held] + ([{**held, "session_id": "s9", "video_sha256": "e" * 64,
                           "partition": "DEV", "group": "m9"}] if dev else [])
    _write(paths["manifest"], {"schema": FE.MANIFEST_SCHEMA, "sessions": sessions})
    cur = FE.freeze_values(paths)
    recs, preds = _set()
    result = {"trajectory_layers": {"rights": {"state": "CLEARED", "use": "evaluation",
                                               "sha256_prefix": SHA[:12]}},
              "hitter_stroke_rules": {"available": True, "state": "OK",
                                      "classifier_version": cur["classifier"]["classifier_version"],
                                      "taxonomy": {"status": "APPROVED", "labels": LABELS},
                                      "records": preds}}
    raw = json.dumps(result).encode("utf-8")
    _write(paths["freeze"], {
        "schema": FE.FREEZE_SCHEMA, "owner_approval_reference": "TEST-FIXTURE",
        "frozen_at": "2026-11-02T00:00:00+00:00",
        "protocol": {"pairing_tolerance_frames": 2, "first_evaluation": True},
        "classifier": cur["classifier"], "taxonomy": cur["taxonomy"],
        "evaluation_code": cur["evaluation_code"],
        "dataset": {"manifest_sha256": cur["manifest_sha256"], "export_dir": export_dir,
                    "export_records_sha256": REC_SHA,
                    "results": {"s1": {"path": "r.json",
                                       "sha256": hashlib.sha256(raw).hexdigest()}}}})
    export = {"manifest": {"synthetic": False, "files": {"records.jsonl": {"sha256": REC_SHA},
                                                         "adjudicated.jsonl": {"sha256": ADJ_SHA}}},
              "records": recs, "problems": []}
    inject = {"video_status": lambda: {"state": "OPEN", "cleared": 1, "reasons": []},
              "holders": lambda: PEOPLE, "model_status": lambda: {"status": "NOT_TRAINED"},
              "records_clear": lambda sha: calls.setdefault("clear", []).append(sha) or True,
              "load_export": lambda: calls.setdefault("export", []).append(1) or export,
              "load_result": lambda s, f: calls.setdefault("result", []).append(s["session_id"])
              or raw}
    return paths, inject, {"export": export, "raw": raw, "result": result, "current": cur}


@contextlib.contextmanager
def _tmp():
    d = tempfile.mkdtemp(prefix="fe_test_")
    try:
        yield d
    finally:
        shutil.rmtree(d, ignore_errors=True)


def _quiet(fn, *a, **k):
    with contextlib.redirect_stdout(io.StringIO()) as out:
        code = fn(*a, **k)
    return code, out.getvalue()


# ==================================================================== 1. readiness
def test_01_with_no_records_every_gate_is_missing_and_nothing_is_read():
    with _tmp() as d:
        paths = {k: os.path.join(d, "absent_" + k) for k in FE.PATHS}
        doc = FE.readiness(paths, video_status=lambda: {"state": "BLOCKED", "cleared": 0,
                                                        "reasons": ["NO_VIDEO_IS_CLEARED_FOR_THIS_USE"]},
                           holders=lambda: {}, model_status=lambda: {"status": "NOT_TRAINED"})
    assert doc["verdict"] == FE.BLOCKED and doc["footage_accessed"] is False
    assert doc["metrics"] is None
    assert doc["blockers"] == ["FOOTAGE_RIGHTS_AND_CONSENT_FOR_EVALUATION",
                               "ANNOTATORS_AND_ADJUDICATOR_REGISTERED",
                               "ANNOTATION_CONTRACT_AND_LABELLING_POLICY_APPROVED",
                               "STROKE_TAXONOMY_APPROVED", "INDEPENDENT_HITTER_AND_STROKE_LABELS",
                               "EVALUATION_MANIFEST_AND_SPLIT", "PROTOCOL_FROZEN_AND_APPROVED"]
    acc = next(g for g in doc["gates"] if g["gate"] == "ACCEPTANCE_CRITERIA_APPROVED")
    assert acc["state"] == FE.MISSING and acc["blocks_measurement"] is False
    for g in doc["gates"]:
        assert g["needed"] and g["who"] and g["record"] and g["evidence"], g["gate"]
    tcn = doc["candidates"]["TCN"]
    assert tcn["state"] == "NOT_EVALUABLE" and "MODEL_NOT_TRAINED" in tcn["reasons"]
    assert doc["candidates"]["RULE_BASED"]["is_trained_model"] is False
    assert doc["candidates"]["RULE_BASED"]["state"] == "AVAILABLE_NOT_VALIDATED"


def test_02_each_gate_opens_only_on_its_own_record():
    with _tmp() as d:
        paths, inject, _ = _env(d)
        ready = FE.readiness(paths, video_status=inject["video_status"], holders=inject["holders"],
                             model_status=inject["model_status"])
        assert ready["verdict"] == FE.READY and ready["blockers"] == [], ready["blockers"]

        def blockers(**over):
            kw = {"video_status": inject["video_status"], "holders": inject["holders"],
                  "model_status": inject["model_status"], **over}
            return FE.readiness(paths, **kw)["blockers"]
        assert blockers(video_status=lambda: {"state": "BLOCKED", "cleared": 0}) == [
            "FOOTAGE_RIGHTS_AND_CONSENT_FOR_EVALUATION"]
        same_person = {**PEOPLE, "STROKE_ADJUDICATE": ["p1"]}
        twice = {**PEOPLE, "STROKE_ANNOTATE_PASS_2": ["p1"]}
        for h in (same_person, twice, {}):
            assert blockers(holders=lambda h=h: h) == ["ANNOTATORS_AND_ADJUDICATOR_REGISTERED"]
        assert blockers(holders=lambda: {**PEOPLE, "STROKE_ANNOTATE_PASS_2": ["p1", "p2"]}) == []

        def broken():
            raise RuntimeError("ledger")
        assert blockers(holders=broken) == ["ANNOTATORS_AND_ADJUDICATOR_REGISTERED"]
        # each record, one at a time
        for key, bad, gate in (
                ("contract", {"status": "PROPOSED_NOT_APPROVED"},
                 "ANNOTATION_CONTRACT_AND_LABELLING_POLICY_APPROVED"),
                ("taxonomy", {"status": "APPROVED", "labels": LABELS},
                 "STROKE_TAXONOMY_APPROVED"),
                ("manifest", {"schema": FE.MANIFEST_SCHEMA, "template": True, "sessions": []},
                 "EVALUATION_MANIFEST_AND_SPLIT")):
            keep = open(paths[key], encoding="utf-8").read()
            _write(paths[key], bad)
            got = blockers()
            _write(paths[key], keep)
            assert gate in got, (key, got)
        os.remove(paths["contract_approvals"])
        assert blockers() == ["ANNOTATION_CONTRACT_AND_LABELLING_POLICY_APPROVED"]
        _write(paths["contract_approvals"], '{"fixture": true}\n')
        # a practice or synthetic export, another schema, or nothing adjudicated: no labels
        man = os.path.join(d, "exports", "export_x", FE.EXPORT_MANIFEST)
        for over in ({"synthetic": True, "purpose": PRACTICE}, {"synthetic": True},
                     {"purpose": PRACTICE}, {"schema": "other/1"},
                     {"counts": {"by_partition": {FE.ADJUDICATED_PARTITION: 0}}},
                     {"counts": {"by_partition": {FE.ADJUDICATED_PARTITION: "12"}}}):
            _write(man, _export_manifest(**over))
            assert blockers() == ["INDEPENDENT_HITTER_AND_STROKE_LABELS"], over
        _write(man, _export_manifest())
        # the freeze record: approval and tolerance are the owner's, never defaulted
        freeze = json.load(open(paths["freeze"], encoding="utf-8"))
        for change, problem in (({"owner_approval_reference": " "},
                                 "NO_OWNER_APPROVAL_OF_THE_PROTOCOL"),
                                ({"protocol": {}}, "PAIRING_TOLERANCE_NOT_DECLARED"),
                                ({"protocol": {"pairing_tolerance_frames": 31}},
                                 "PAIRING_TOLERANCE_NOT_DECLARED"),
                                ({"protocol": {"pairing_tolerance_frames": True}},
                                 "PAIRING_TOLERANCE_NOT_DECLARED"),
                                ({"schema": "x"}, "FREEZE_SCHEMA"),
                                ({"dataset": {**freeze["dataset"], "results": {}}},
                                 "FREEZE_MISSING:dataset.results"),
                                ({"dataset": {**freeze["dataset"], "export_records_sha256": "z"}},
                                 "FREEZE_MISSING:dataset.export")):
            assert problem in FE.freeze_record_problems({**freeze, **change}), change
        assert FE.freeze_record_problems(None) == ["NO_FREEZE_RECORD"]
    # the manifest: three different people, a held-out session, the label file's hash
    good = {"schema": FE.MANIFEST_SCHEMA, "sessions": [dict(
        session_id="s1", video_sha256=SHA, partition="HELDOUT", group="m1",
        label_files={"adjudicated_sha256": ADJ_SHA},
        annotators={"pass_1": "p1", "pass_2": "p2", "adjudicator": "adj"})]}
    assert FE.manifest_problems(good) == []
    assert FE.manifest_problems({**good, "template": True}) == ["TEMPLATE_IS_NOT_A_DATASET"]
    s = good["sessions"][0]
    for change, problem in (({"annotators": {"pass_1": "p1", "pass_2": "p1", "adjudicator": "a"}},
                             "SESSION_NEEDS_THREE_DIFFERENT_PEOPLE:s1"),
                            ({"partition": "DEV"}, "NO_HELDOUT_SESSION"),
                            ({"partition": "TEST"}, "SESSION_PARTITION:s1"),
                            ({"video_sha256": "a" * 12}, "SESSION_VIDEO_SHA256:s1"),
                            ({"label_files": {}}, "SESSION_ADJUDICATED_SHA256:s1"),
                            ({"group": ""}, "SESSION_GROUP:s1")):
        assert problem in FE.manifest_problems({**good, "sessions": [{**s, **change}]}), change
    assert "SESSION_ID_REPEATED" in FE.manifest_problems({**good, "sessions": [s, s]})
    assert FE.manifest_problems(None) == ["NO_EVALUATION_MANIFEST"]


def test_03_a_failed_gate_reads_no_labels_no_result_and_no_video():
    from scripts import doubles_footage_evaluation as CLI
    with _tmp() as d:
        calls = {}
        paths, inject, _ = _env(d, calls)
        # readiness blocked: nothing past it is even asked
        doc = FE.run(paths, **{**inject, "video_status": lambda: {"state": "BLOCKED",
                                                                    "cleared": 0}})
        assert doc["status"] == FE.BLOCKED and calls == {}
        assert doc["labels_read"] is False and doc["results_read"] == 0 and doc["metrics"] is None
        # ready, but the records refuse this video: no export, no result
        doc = FE.run(paths, **{**inject, "records_clear": lambda sha: calls.setdefault(
            "clear", []).append(sha) or False})
        assert doc["status"] == FE.BLOCKED
        assert doc["blockers"] == ["VIDEO_NOT_CLEARED_FOR_EVALUATION:%s" % SHA[:12]]
        assert calls == {"clear": [SHA]}, calls
        # the command line: exit 3, a status record in a NEW folder, no metrics
        code, out = _quiet(CLI.main, [], paths,
                           video_status=lambda: {"state": "BLOCKED", "cleared": 0},
                           holders=lambda: {}, model_status=lambda: {"status": "NOT_TRAINED"})
        assert code == 3 and json.loads(out)["status"] == FE.BLOCKED
        code, out = _quiet(CLI.main, ["--run", "--label", "first"], paths,
                           **{**inject, "video_status": lambda: {"state": "BLOCKED"}})
        assert code == 3
        saved = json.load(open(os.path.join(paths["status_root"], "first",
                                            "evaluation_status.json"), encoding="utf-8"))
        assert saved["status"] == FE.BLOCKED and saved["metrics"] is None
        assert saved["footage_accessed"] is False and saved["blockers"]
        calls.clear()
        code, out = _quiet(CLI.main, ["--run", "--label", "first"], paths, **inject)
        assert code == 2 and "STATUS_FOLDER_EXISTS" in out, "an earlier run is never overwritten"
        assert calls == {}, "the folder is refused before anything is read"
        code, out = _quiet(CLI.main, ["--run"], paths, **inject)
        assert code == 2 and "RUN_NEEDS_A_LABEL" in out
        before = sorted(os.listdir(d))
        code, out = _quiet(CLI.main, ["--freeze-preview"], paths)
        assert code == 0 and sorted(os.listdir(d)) == before, "the preview writes nothing"
        assert json.loads(out)["freeze_values_now"]["evaluation_code"]
        for bad in ("../x", "", "a/b"):
            try:
                FE.write_status({"status": FE.BLOCKED}, bad, paths)
                raise AssertionError(bad)
            except FE.Refused:
                pass


# ==================================================================== 2. the freeze
def test_04_a_changed_classifier_code_or_dataset_invalidates_before_labels_are_read():
    with _tmp() as d:
        paths, inject, fx = _env(d)
        cur = fx["current"]
        assert FE.freeze_problems(json.load(open(paths["freeze"], encoding="utf-8")), cur) == []
        frozen = json.load(open(paths["freeze"], encoding="utf-8"))
        for path, value, problem in (
                (("classifier", "classifier_version"), "x", "CHANGED_SINCE_FREEZE:classifier."
                 "classifier_version"),
                (("classifier", "settings_fingerprint"), "x",
                 "CHANGED_SINCE_FREEZE:classifier.settings_fingerprint"),
                (("taxonomy", "sha256"), "x", "CHANGED_SINCE_FREEZE:taxonomy.sha256"),
                (("taxonomy", "labels"), LABELS[:-1], "CHANGED_SINCE_FREEZE:taxonomy.labels"),
                (("evaluation_code", "src/doubles_stroke/rules.py"), "x",
                 "CHANGED_SINCE_FREEZE:src/doubles_stroke/rules.py"),
                (("evaluation_code", "scripts/doubles_evaluation.py"), "x",
                 "CHANGED_SINCE_FREEZE:scripts/doubles_evaluation.py"),
                (("dataset", "manifest_sha256"), "x", "CHANGED_SINCE_FREEZE:manifest")):
            changed = json.loads(json.dumps(frozen))
            changed[path[0]][path[1]] = value
            assert problem in FE.freeze_problems(changed, cur), problem
        tuned = {**cur, "classifier": {**cur["classifier"], "settings_status": "LOADED"}}
        assert "THRESHOLDS_ARE_NOT_THE_DECLARED_DEFAULTS" in FE.freeze_problems(frozen, tuned)
        later = {**frozen, "protocol": {**frozen["protocol"], "first_evaluation": False}}
        assert "THRESHOLDS_ARE_NOT_THE_DECLARED_DEFAULTS" not in FE.freeze_problems(later, tuned)
        unapproved = {**cur, "taxonomy": {**cur["taxonomy"], "labels": None}}
        assert "TAXONOMY_NOT_APPROVED" in FE.freeze_problems(frozen, unapproved)
        broken = {**cur, "classifier": {**cur["classifier"], "settings_problems": ["X"]}}
        assert "RULE_SETTINGS_INVALID" in FE.freeze_problems(frozen, broken)
        # in the run: INVALID, and neither the labels nor a result is read
        calls = {}
        moved = {**cur, "classifier": {**cur["classifier"], "classifier_version": "other"}}
        doc = FE.run(paths, **{**inject, "current": moved,
                               "load_export": lambda: calls.setdefault("export", 1),
                               "load_result": lambda s, f: calls.setdefault("result", 1)})
        assert doc["status"] == FE.INVALID and not calls and doc["labels_read"] is False
        # a match group in two partitions is a leak
        man = json.load(open(paths["manifest"], encoding="utf-8"))
        man["sessions"].append({**man["sessions"][0], "session_id": "s2", "video_sha256": SHA2,
                                "partition": "DEV"})
        assert FE.split_problems(man) == ["GROUP_IN_TWO_PARTITIONS"]
        man["sessions"][1].update(group="m2", video_sha256=SHA)
        assert FE.split_problems(man) == ["VIDEO_IN_TWO_PARTITIONS"]
        man["sessions"][1].update(video_sha256=SHA2, player_ids=["x"])
        man["sessions"][0]["player_ids"] = ["x"]
        assert FE.split_problems(man) == ["PLAYER_IN_TWO_PARTITIONS"]
    for f in FE.CODE_FILES:
        assert os.path.isfile(os.path.join(ROOT, f)), "the freeze pins a file that exists: " + f


# ==================================================================== 3. eligible events
def test_05_only_adjudicated_independent_complete_labels_are_eligible():
    def why(**over):
        reasons, _ = FE.screen_record(_rec("e", 50, **over), LABELS, "tax", "1", [[10, 30]])
        return reasons
    assert why() == []
    cases = [({"status": "DRAFT"}, "NOT_ADJUDICATED:DRAFT"),
             ({"review_status": "RETURNED"}, "NOT_REVIEW_APPROVED:RETURNED"),
             ({"reviewer_id": "ann1"}, "NOT_INDEPENDENTLY_REVIEWED"),
             ({"reviewer_id": None}, "NOT_INDEPENDENTLY_REVIEWED"),
             ({"ai_suggestions_shown": True}, "LABELLED_WITH_AI_SUGGESTIONS_VISIBLE"),
             ({"ai_suggestions_shown": None}, "LABELLED_WITH_AI_SUGGESTIONS_VISIBLE"),
             ({"origin": "REFERENCE_SUGGESTED"}, "REFERENCE_DATASET_LABEL_IS_NOT_GROUND_TRUTH"),
             ({"source_refs": [{"source": "BFMD:x"}]},
              "REFERENCE_DATASET_LABEL_IS_NOT_GROUND_TRUTH"),
             ({"near_duplicate_of": "e0"}, "NEAR_DUPLICATE_EVENT"),
             ({"contact_frame": None}, "NO_CONTACT_FRAME"),
             ({"contact_frame": 20}, "MANIFEST_EXCLUSION"),
             ({"hitter": "UNRESOLVED"}, "TRUTH_HITTER_UNRESOLVED"),
             ({"hitter": "UNKNOWN", "hitter_uncertainty": {"reason": "OUT_OF_FRAME"}},
              "TRUTH_HITTER_UNKNOWN:OUT_OF_FRAME"),
             ({"hitter": "E"}, "TRUTH_HITTER_MALFORMED"),
             ({"hitter_track_id_at_contact": None}, "NO_HITTER_TRACK_AT_CONTACT"),
             ({"hitter_track_id_at_contact": True}, "NO_HITTER_TRACK_AT_CONTACT"),
             ({"stroke_status": "UNKNOWN", "stroke_uncertainty": {"reason": "CONTACT_NOT_VISIBLE"}},
              "TRUTH_STROKE_UNKNOWN:CONTACT_NOT_VISIBLE"),
             ({"stroke_status": "UNKNOWN"}, "TRUTH_STROKE_UNKNOWN"),
             ({"stroke_status": "UNRESOLVED"}, "TRUTH_STROKE_UNRESOLVED"),
             ({"stroke_uncertainty": {"reason": "DEFINITION_UNCLEAR"}},
              "TRUTH_STROKE_UNDER_TAXONOMY_REVIEW:DEFINITION_UNCLEAR"),
             ({"stroke_label": "block"}, "TRUTH_LABEL_NOT_IN_THE_TAXONOMY"),
             ({"taxonomy_version": "0"}, "LABELLED_UNDER_A_DIFFERENT_TAXONOMY_VERSION")]
    for over, reason in cases:
        assert reason in why(**over), (over, why(**over))
    # a person's judgement that the stroke is outside the taxonomy makes it eligible, apart
    for reason in FE.OUT_OF_TAXONOMY_REASONS:
        rec = _outside("o", 50, 2, reason)
        reasons, inside = FE.screen_record(rec, LABELS, "tax", "1")
        assert reasons == [] and inside is False
    rows = FE.truth_events([_outside("o", 50, 2), _rec("x", 60, video_sha256=SHA2)], SESSION,
                           LABELS, "tax", "1")
    assert [(r["event_id"], r["eligible"], r["in_taxonomy"], r["stroke"]) for r in rows] == [
        ("o", True, False, FE.OUTSIDE)], "another video's record is not this session's"
    assert rows[0]["player_key"] == "m1:B" and rows[0]["camera_view"] == "side"
    for bad in ({"synthetic": True}, {"synthetic": None}):
        try:
            FE.truth_events([_rec("e", 50, **bad)], SESSION, LABELS, "tax", "1")
            raise AssertionError(bad)
        except FE.Refused as exc:
            assert "SYNTHETIC_RECORD_IN_THE_LABELS" in str(exc)
    try:
        FE.truth_events([_rec("e", 50), _rec("e", 90)], SESSION, LABELS, "tax", "1")
        raise AssertionError("repeated id")
    except FE.Refused as exc:
        assert "EVENT_ID_REPEATED" in str(exc)
    excl = FE.truth_events([_rec("e", 20)], {**SESSION, "exclusions": [
        {"frames": [10, 30], "reason": "camera bumped"}]}, LABELS, "tax", "1")
    assert excl[0]["exclusion_reasons"] == ["MANIFEST_EXCLUSION"]


def test_06_pairing_is_one_to_one_nearest_first_and_misses_are_counted():
    rows, extra = _rows([_rec("p", 50, 1), _rec("q", 54, 2)],
                        [_pred(52, 1, "smash", "RB-SMASH-1"), _pred(53, 2, "smash", "RB-SMASH-1")])
    assert (_by(rows, "q")["pred_frame"], _by(rows, "p")["pred_frame"]) == (53, 52)
    assert _by(rows, "p")["frame_error"] == 2 and extra == []
    rows, extra = _rows([_rec("p", 50, 1)], [_pred(52, 1, "smash", "RB-SMASH-1")], tol=1)
    r = rows[0]
    assert (r["detected"], r["hitter_outcome"], r["stroke_outcome"], r["abstention_reason"]) == (
        False, FE.NOT_DETECTED, "ABSTAINED", FE.NOT_DETECTED)
    assert extra == [{"frame": 52, "named": True, "abstention_reason": None}]
    # an adjudicated contact excluded for its label still takes its own detection...
    hid = _rec("h", 70, 1, hitter="UNKNOWN", hitter_track_id_at_contact=None,
               hitter_uncertainty={"reason": "PLAYERS_OVERLAP"})
    rows, extra = _rows([hid, _rec("e", 72, 2)], [_pred(70, 1, "smash", "RB-SMASH-1")])
    assert _by(rows, "h")["detected"] and not _by(rows, "e")["detected"] and extra == []
    # ...but an unreviewed draft is not a contact and takes none
    draft = _rec("h", 70, 1, status="DRAFT", review_status="NOT_REVIEWED")
    rows, _ = _rows([draft, _rec("e", 72, 2)], [_pred(70, 2, "smash", "RB-SMASH-1")])
    assert _by(rows, "e")["detected"] and not _by(rows, "h")["detected"]
    for tol in (-1, "2", None, True):
        try:
            FE.pair([], [], tol)
            raise AssertionError(tol)
        except FE.Refused:
            pass


# ==================================================================== 4. outcomes and figures
def test_07_every_denominator_is_the_defined_one():
    rows, extra = _rows()
    h = FE.headline(rows)
    assert (h["N_eligible_in_taxonomy"], h["eligible_events"], h["eligible_outside_taxonomy"]) == (
        10, 12, 2)
    assert (h["right"], h["wrong_on_right_hitter"], h["named_on_wrong_hitter"], h["named"],
            h["abstained"]) == (4, 1, 1, 6, 4)
    assert (h["accuracy"], h["coverage"], h["coverage_adjusted_accuracy"],
            h["stroke_accuracy_given_right_hitter"], h["abstention_rate"]) == (
        0.4, 0.6, 0.6667, 0.8, 0.4)
    assert abs(h["coverage"] * h["coverage_adjusted_accuracy"] - h["accuracy"]) < 1e-3
    assert h["hitter"] == {"events": 12, "right": 9, "wrong": 1, "not_attributed": 1,
                           "contact_not_detected": 1, "attributed": 10,
                           "attribution_rate": 0.8333, "wrong_hitter_rate": 0.1}
    assert h["outside_taxonomy"] == {"events": 2, "named_a_class": 1}
    assert (_by(rows, "e11")["stroke_outcome"], _by(rows, "e12")["stroke_outcome"]) == (
        "ABSTAINED", "NAMED_OUTSIDE_TAXONOMY")
    assert extra == [{"frame": 300, "named": True, "abstention_reason": None}]
    doc = FE.score(rows, LABELS)
    assert doc["excluded"]["events"] == 1
    assert doc["excluded"]["by_first_reason"] == {"TRUTH_HITTER_UNKNOWN": 1}
    assert doc["excluded"]["classifier_named_a_class_on"] == 1
    assert doc["headline"] == h and doc["definitions"] == FE.DEFINITIONS
    assert doc["confidence_meaning"] == "RULE_EVIDENCE_STRENGTH_NOT_A_PROBABILITY"
    # an abstention is never dropped: removing every abstention changes N
    named_only = [r for r in rows if r["named"] or not r["eligible"]]
    assert FE.headline(named_only)["N_eligible_in_taxonomy"] == 6
    try:
        FE.score(rows + rows[:1], LABELS)
        raise AssertionError("a repeated row")
    except FE.Refused:
        pass


def test_08_a_stroke_on_the_wrong_hitter_is_never_credited():
    rows, _ = _rows()
    r = _by(rows, "e6")
    assert r["pred_stroke"] == r["stroke"] == "smash", "the label even matches"
    assert (r["hitter_outcome"], r["stroke_outcome"], r["cause"]) == (
        "WRONG", "ON_WRONG_HITTER", "HITTER_ATTRIBUTION_WRONG")
    cls = FE.per_class(rows, LABELS)
    assert cls["per_class"]["smash"]["tp"] == 1 and cls["per_class"]["smash"]["fp"] == 2
    assert cls["confusion"]["smash"]["NOT_ON_THE_RIGHT_HITTER"] == 1
    # a class named with no hitter is not credited either
    lone = FE.outcome({**_by(rows, "e1"), "pred_hitter": None})
    assert lone["stroke_outcome"] == "NAMED_WITHOUT_A_HITTER" and lone["cause"] == \
        "HITTER_NOT_ATTRIBUTED"
    assert FE.headline([lone])["accuracy"] == 0.0


def test_09_an_unknown_hitter_abstains_and_an_unknown_truth_is_excluded_not_wrong():
    rows, _ = _rows()
    r = _by(rows, "e9")
    assert (r["hitter_outcome"], r["stroke_outcome"], r["cause"], r["failure_kind"]) == (
        "NOT_ATTRIBUTED", "ABSTAINED", "HITTER_NOT_ATTRIBUTED", "MISSING_UPSTREAM_EVIDENCE")
    ex = _by(rows, "e13")
    assert not ex["eligible"] and ex["exclusion_reasons"] == ["TRUTH_HITTER_UNKNOWN:PLAYERS_OVERLAP"]
    assert FE.headline([ex])["hitter"]["wrong"] == 0 and FE.headline([ex])["eligible_events"] == 0


def test_10_missing_labels_are_excluded_with_their_reason_never_guessed():
    recs = [_rec("u", 20, stroke_status="UNKNOWN",
                 stroke_uncertainty={"reason": "TRAJECTORY_UNCLEAR"}),
            _rec("r", 40, stroke_status="UNRESOLVED"), _rec("t", 60, hitter_track_id_at_contact=None),
            _rec("ok", 80)]
    rows, _ = _rows(recs, [_pred(20, 1, "smash", "RB-SMASH-1"), _pred(80, 1, "smash", "RB-SMASH-1")])
    doc = FE.score(rows, LABELS)
    assert doc["excluded"]["by_first_reason"] == {"NO_HITTER_TRACK_AT_CONTACT": 1,
                                                  "TRUTH_STROKE_UNKNOWN": 1,
                                                  "TRUTH_STROKE_UNRESOLVED": 1}
    assert doc["headline"]["N_eligible_in_taxonomy"] == 1 and doc["headline"]["accuracy"] == 1.0
    assert doc["excluded"]["classifier_named_a_class_on"] == 1


def test_11_per_class_figures_confusion_and_rule_coverage_are_strict():
    rows, _ = _rows()
    cls = FE.per_class(rows, LABELS)
    pc = cls["per_class"]
    assert pc["smash"] == {"support": 3, "tp": 1, "fp": 2, "fn": 2, "precision": 0.3333,
                           "recall": 0.3333, "f1": 0.3333}
    assert (pc["clear"]["precision"], pc["clear"]["recall"], pc["clear"]["f1"]) == (1.0, 0.5, 0.6667)
    assert (pc["drive"]["precision"], pc["drive"]["recall"], pc["drive"]["fp"]) == (0.0, 0.0, 1), \
        "a class named on a stroke outside the taxonomy is a false positive"
    assert (pc["net_shot"]["precision"], pc["net_shot"]["recall"]) == (None, 0.0)
    assert pc["serve"] == {"support": 0, "tp": 0, "fp": 0, "fn": 0, "precision": None,
                           "recall": None, "f1": None}
    conf = cls["confusion"]
    assert conf["smash"] == {**{c: 0 for c in cls["confusion_columns"]}, "smash": 1,
                             "NOT_ON_THE_RIGHT_HITTER": 1, "ABSTAINED": 1}
    assert conf["drive"]["smash"] == 1 and conf[FE.OUTSIDE]["drive"] == 1
    assert conf[FE.OUTSIDE]["ABSTAINED"] == 1
    assert sum(sum(r.values()) for r in conf.values()) == 12
    g = cls["given_right_hitter"]
    assert (g["contacts"], g["named"], g["accuracy_when_named"]) == (7, 5, 0.8)
    cov = FE.rule_coverage(rows, LABELS)
    assert cov["by_class"]["smash"] == {"events": 3, "named": 2, "credited": 1,
                                        "rules_fired": {"RB-SMASH-1": 2},
                                        "abstention_reasons": {"HITTER_UNKNOWN": 1}}
    assert cov["by_class"]["lift"]["abstention_reasons"] == {FE.NOT_DETECTED: 1}
    assert cov["by_class"][FE.OUTSIDE] == {"events": 2, "named": 1, "credited": 0,
                                           "rules_fired": {"RB-DRIVE-1": 1},
                                           "abstention_reasons": {"NO_RULE_MATCHED": 1}}
    assert cov["by_rule"]["RB-SMASH-1"] == {"fired": 3, "credited": 1, "on_wrong_hitter": 1,
                                            "true_labels": {"smash": 2, "drive": 1},
                                            "precision": 0.3333}


def test_12_players_are_counted_per_match_and_matches_apart():
    s2 = {**SESSION, "session_id": "s2", "video_sha256": SHA2, "group": "m2", "camera": "end"}
    r1, _ = _rows([_rec("a1", 20, 1, "smash")], [_pred(20, 1, "smash", "RB-SMASH-1")])
    r2, _ = _rows([_rec("a2", 20, 1, "clear", video_sha256=SHA2)],
                  [_pred(20, 1, "smash", "RB-SMASH-1")], session=s2)
    doc = FE.score(r1 + r2, LABELS)
    assert sorted(doc["by_player"]) == ["m1:A", "m2:A"], "slot A in two matches is two players"
    assert doc["by_player"]["m1:A"]["accuracy"] == 1.0 and doc["by_player"]["m2:A"]["accuracy"] == 0.0
    assert sorted(doc["by_match"]) == ["m1", "m2"] and sorted(doc["by_camera_view"]) == ["end", "side"]
    assert list(doc["by_condition"]) == ["visibility:CLEAR|quality:GOOD"]
    assert doc["by_match"]["m2"]["wrong_hitter_rate"] == 0.0
    assert list(doc["by_label_origin"]) == ["MANUAL"]
    # intervals resample whole matches: one match right, one wrong -> the whole range
    iv = doc["intervals"]
    assert (iv["state"], iv["resampling_unit"], iv["matches"]) == ("ESTIMATED", "MATCH", 2)
    assert iv["intervals"]["accuracy"] == [0.0, 1.0]
    assert iv["intervals"]["coverage"] == [1.0, 1.0]
    assert FE.match_intervals(r1 + r2) == iv, "deterministic"
    # abstentions stay in the interval's denominator, as in the point figure
    half, _ = _rows([_rec("h1", 20, 1, "smash"), _rec("h2", 40, 1, "smash")],
                    [_pred(20, 1, "smash", "RB-SMASH-1"), _pred(40, 1, reason="RULE_CONFLICT")])
    full, _ = _rows([_rec("f1", 20, 1, "smash", video_sha256=SHA2),
                     _rec("f2", 40, 1, "smash", video_sha256=SHA2)],
                    [_pred(20, 1, "smash", "RB-SMASH-1"), _pred(40, 1, "smash", "RB-SMASH-1")],
                    session={**SESSION, "session_id": "s2", "video_sha256": SHA2, "group": "m2"})
    mixed = FE.match_intervals(half + full)["intervals"]
    assert (mixed["accuracy"], mixed["coverage"], mixed["coverage_adjusted_accuracy"]) == (
        [0.5, 1.0], [0.5, 1.0], [1.0, 1.0])
    one = FE.score(r1, LABELS)["intervals"]
    assert one["state"] == "NOT_ENOUGH_MATCHES" and one["intervals"] is None
    # three matches of 10 events: the interval is never wider than the matches allow
    rows3 = []
    for m, acc in (("m1", 1.0), ("m2", 0.5), ("m3", 0.0)):
        s = {**SESSION, "session_id": m, "group": m, "video_sha256": m[-1] * 64}
        recs = [_rec("%s_%d" % (m, i), 20 * (i + 1), 1, "smash", video_sha256=m[-1] * 64)
                for i in range(10)]
        preds = [_pred(20 * (i + 1), 1, "smash" if i < 10 * acc else "clear", "RB-X")
                 for i in range(10)]
        rows3 += _rows(recs, preds, session=s)[0]
    lo, hi = FE.match_intervals(rows3)["intervals"]["accuracy"]
    assert 0.0 <= lo < 0.5 < hi <= 1.0, (lo, hi)
    assert FE.headline(rows3)["accuracy"] == 0.5


def test_13_every_miss_has_a_cause_a_kind_and_its_factors():
    rows, _ = _rows()
    ea = FE.error_analysis(rows)
    assert ea["causes"] == {"CLASS_NAMED_FOR_A_STROKE_OUTSIDE_THE_TAXONOMY": 1,
                            "CONTACT_DETECTION": 1, "HITTER_ATTRIBUTION_WRONG": 1,
                            "HITTER_NOT_ATTRIBUTED": 1, "MISSING_EVIDENCE": 1,
                            "RULE_CONFLICT": 1, "WRONG_STROKE_ON_THE_RIGHT_HITTER": 1}
    assert ea["failure_kinds"] == {"MISSING_UPSTREAM_EVIDENCE": 3, "NEEDS_EVENT_REVIEW": 1,
                                   "RULE_LIMITATION_OR_TAXONOMY_AMBIGUITY": 1,
                                   "TAXONOMY_SCOPE": 1, "UPSTREAM_ERROR": 1}
    assert ea["abstention_reasons"] == {FE.NOT_DETECTED: 1, "HITTER_UNKNOWN": 1,
                                        "INSUFFICIENT_EVIDENCE": 1, "NO_RULE_MATCHED": 1,
                                        "RULE_CONFLICT": 1}
    assert ea["missing_signals"] == {"contact.height_bh": {"NO_OBSERVED_SHUTTLE_AT_CONTACT": 1}}
    assert _by(rows, "e8")["factors"] == ["SHUTTLE_OR_POSE_AT_CONTACT"]
    assert _by(rows, "e11")["cause"] is None, "abstaining on a stroke outside the taxonomy is right"
    assert _by(rows, "e1")["cause"] is None and _by(rows, "e1")["factors"] == []
    # every reason the rule layer can give maps to a stage, and every stage to a kind
    for reason, stage in FE.REASON_CAUSE.items():
        r = FE.outcome({**_by(rows, "e7"), "abstention_reason": reason, "reasons": [reason]})
        assert r["cause"] == stage and r["failure_kind"] == FE.FAILURE_KIND[stage], reason
    for name in ("A_COURT", "A_PLACEMENT", "A_ORIENTATION", "A_IDENTITY", "A_CONFLICT",
                 "A_INSUFFICIENT", "A_NO_RULE", "A_LOW", "A_TAXONOMY", "A_FAILED", "A_HITTER"):
        assert getattr(RS, name) in FE.REASON_CAUSE, name
    from src.doubles_stroke import rule_features as RF
    for name in ("R_NO_ROW", "R_FEW_POSE", "R_FEW_SHUTTLE", "R_JUMP", "R_OTHER_HALF",
                 "R_OFF_COURT"):
        assert getattr(RF, name) in FE.REASON_CAUSE, name
    odd = FE.outcome({**_by(rows, "e7"), "abstention_reason": "NEW_REASON", "reasons": []})
    assert odd["cause"] == "OTHER:NEW_REASON" and odd["failure_kind"] is None


def test_14_examples_carry_the_rule_and_evidence_and_no_person():
    rows, _ = _rows()
    doc = FE.score(rows, LABELS)
    ex = doc["examples"]
    assert [e["event_id"] for e in ex["CORRECT"]] == ["e1", "e2", "e3"]
    first = ex["CORRECT"][0]["prediction"]
    assert first["rule_id"] == "RB-SMASH-1" and first["evidence_summary"]
    assert first["confidence_meaning"] == RS.CONFIDENCE_MEANING
    assert [e["event_id"] for e in ex["NAMED_ON_THE_WRONG_HITTER"]] == ["e6"]
    assert [e["event_id"] for e in ex["WRONG_STROKE_ON_THE_RIGHT_HITTER"]] == ["e5"]
    assert [e["event_id"] for e in ex["ABSTAINED"]] == ["e7", "e8", "e9"]
    assert ex["ABSTAINED"][0]["prediction"]["abstention_reason"] == "RULE_CONFLICT"
    assert [e["event_id"] for e in ex["OUTSIDE_TAXONOMY"]] == ["e11", "e12"]
    text = json.dumps(doc)
    assert "ann1" not in text and "rev1" not in text, "no annotator or reviewer id leaves"


def test_15_a_result_must_be_the_gated_routes_for_this_video_and_classifier():
    with _tmp() as d:
        _, _, fx = _env(d)
    frozen = {"classifier": fx["current"]["classifier"], "taxonomy": {"labels": LABELS}}
    good = fx["result"]
    assert FE.result_problems(good, SHA, frozen) == []

    def with_(path, value):
        r = json.loads(json.dumps(good))
        node = r
        for k in path[:-1]:
            node = node[k]
        node[path[-1]] = value
        return FE.result_problems(r, SHA, frozen)
    rights = ("trajectory_layers", "rights")
    assert "RESULT_NOT_FROM_A_CLEARED_VIDEO" in with_(rights + ("state",), "REFUSED")
    assert "RESULT_NOT_CLEARED_FOR_EVALUATION_USE" in with_(rights + ("use",), "product")
    assert "RESULT_IS_FOR_ANOTHER_VIDEO" in with_(rights + ("sha256_prefix",), SHA2[:12])
    assert "CANDIDATE_LAYER_DID_NOT_RUN:RULE_BASED" in with_(("hitter_stroke_rules",), None)
    assert "CANDIDATE_LAYER_DID_NOT_RUN:RULE_BASED" in with_(("hitter_stroke_rules", "available"),
                                                             False)
    assert "CLASSIFIER_VERSION_DIFFERS_FROM_FREEZE:RULE_BASED" in with_(
        ("hitter_stroke_rules", "classifier_version"), "doubles_stroke_rules/1+x")
    assert "RESULT_NOT_ON_THE_APPROVED_TAXONOMY" in with_(
        ("hitter_stroke_rules", "taxonomy", "status"), "PROPOSED_NOT_APPROVED")
    assert "RESULT_NOT_ON_THE_APPROVED_TAXONOMY" in with_(
        ("hitter_stroke_rules", "taxonomy", "labels"), LABELS[:-1])
    assert FE.result_problems("x", SHA, frozen) == ["RESULT_UNREADABLE"]
    tcn = {**good, "hitter_stroke": {"available": True, "records": [], "model_version": "m1"}}
    assert FE.result_problems(tcn, SHA, frozen, "TCN") == [
        "CLASSIFIER_VERSION_DIFFERS_FROM_FREEZE:TCN"], "a candidate the freeze does not name"
    assert FE.result_problems(tcn, SHA, {**frozen, "candidates": {"TCN": "m1"}}, "TCN") == []


def test_16_candidates_are_compared_only_on_the_same_events_and_truth():
    rows, _ = _rows()
    recs, preds = _set()
    other = [{**p, "status": "ABSTAINED", "stroke": "UNKNOWN", "rule_id": None,
              "abstention_reason": "MODEL_UNAVAILABLE", "reasons": ["MODEL_UNAVAILABLE"]}
             for p in preds]
    rows_b, _ = _rows(recs, other)
    cmp = FE.compare({"RULE_BASED": rows, "TCN": rows_b}, LABELS)
    assert cmp["same_events"] and cmp["named_by_all"] == 0
    assert cmp["headline"]["TCN"]["coverage"] == 0.0 and cmp["headline"]["RULE_BASED"]["coverage"] == 0.6
    fewer, _ = _rows(recs[1:], preds)
    for b in (fewer, [{**r, "stroke": "clear"} if r["event_id"] == "e1" else r for r in rows_b]):
        try:
            FE.compare({"RULE_BASED": rows, "TCN": b}, LABELS)
            raise AssertionError("compared on different events or truth")
        except FE.Refused:
            pass
    ready = FE.readiness({k: "/nonexistent/" + k for k in FE.PATHS},
                         video_status=lambda: {"state": "BLOCKED"}, holders=lambda: {},
                         model_status=lambda: {"status": "READY"})
    assert ready["candidates"]["TCN"]["state"] == "AVAILABLE_NOT_VALIDATED"


# ==================================================================== doubles_evaluation.py
def test_17_the_generic_scorer_refuses_rows_it_would_score_wrongly():
    from scripts import doubles_evaluation as EV
    from src.doubles_stroke import training as TR
    t = [{"event_id": "e1", "hitter": 1, "stroke": "smash", "match_id": "m1"}]
    p = [{"event_id": "e1", "hitter": 1, "stroke": "smash"}]
    assert EV.score(t, p, LABELS)["stroke"]["accuracy_overall"] == 1.0
    for truth, pred, msg in (
            (t + t, p, "TRUTH_EVENT_ID_REPEATED"), (t, p + p, "PREDICTION_EVENT_ID_REPEATED"),
            ([{"event_id": "e1", "hitter": 1}], p, "TRUTH_ROW_MISSING_A_FIELD"),
            ([{**t[0], "hitter": "A"}], p, "HITTER_IDS_IN_DIFFERENT_SPACES"),
            (t, [{**p[0], "event_id": "ce_7"}], "NO_PREDICTION_SHARES_AN_EVENT_ID")):
        try:
            EV.score(truth, pred, LABELS)
            raise AssertionError(msg)
        except ValueError as exc:
            assert msg in str(exc), (msg, exc)
    for unknown in (None, "UNKNOWN", "UNRESOLVED"):
        doc = EV.score([{**t[0], "hitter": unknown}], [{**p[0], "hitter": 2}], LABELS)
        assert doc["hitter"]["wrong"] == 0 and doc["stroke_on_wrong_hitter"]["named"] == 0
        assert doc["truth_hitter_not_annotated"] == 1
    two = [{**t[0], "player_key": "m1:A"}, {"event_id": "e2", "hitter": 1, "stroke": "clear",
                                             "match_id": "m2", "player_key": "m2:A"}]
    doc = EV.score(two, p + [{"event_id": "e2", "hitter": 1, "stroke": "clear"}], LABELS)
    assert sorted(doc["by_group"]["stroke"]["player"]) == ["m1:A", "m2:A"]
    # the command line scores only the approved taxonomy's classes, in order
    keep = TR.approved_taxonomy
    with _tmp() as d:
        tp, pp, out = (os.path.join(d, n) for n in ("t.jsonl", "p.jsonl", "o.json"))
        open(tp, "w").write(json.dumps({**t[0], "video_sha256": ""}) + "\n")
        open(pp, "w").write(json.dumps(p[0]) + "\n")
        argv = ["--truth", tp, "--pred", pp, "--classes", ",".join(LABELS), "--out", out]
        try:
            for answer, classes, reason in (
                    ({"status": TR.BLOCKED}, LABELS, "TAXONOMY_NOT_APPROVED"),
                    ({"status": TR.PASS, "labels": LABELS}, list(reversed(LABELS)),
                     "CLASSES_ARE_NOT_THE_APPROVED_TAXONOMY_IN_ORDER"),
                    ({"status": TR.PASS, "labels": LABELS}, LABELS,
                     "VIDEO_NOT_CLEARED_FOR_EVALUATION")):
                TR.approved_taxonomy = lambda path=None, a=answer: a
                code, text = _quiet(EV.main, argv[:5] + [",".join(classes)] + argv[6:])
                assert code == 3 and reason in text and not os.path.exists(out), (reason, text)
        finally:
            TR.approved_taxonomy = keep


# ==================================================================== the whole run
def test_18_a_ready_run_scores_and_every_later_check_can_still_refuse():
    with _tmp() as d:
        calls = {}
        paths, inject, fx = _env(d, calls, dev=True)
        doc = FE.run(paths, **inject)
        assert doc["status"] == FE.EVALUATED, doc.get("reasons") or doc.get("blockers")
        assert calls == {"clear": [SHA], "export": [1], "result": ["s1"]}, \
            "only the held-out video is asked about and read: %s" % calls
        assert doc["labels_read"] and doc["results_read"] == 1 and doc["footage_accessed"] is False
        assert doc["metrics"]["headline"]["accuracy"] == 0.4
        assert doc["extra_detections"] == {"s1": {"extra_detections": 1, "named": 1}}
        assert doc["export_records_for_other_videos"] == 0
        assert doc["protocol"]["thresholds"] == "FROZEN"
        folder = FE.write_status(doc, "run1", paths)
        status = json.load(open(os.path.join(folder, "evaluation_status.json"), encoding="utf-8"))
        assert "rows" not in status and status["status"] == FE.EVALUATED
        lines = open(os.path.join(folder, "events.jsonl"), encoding="utf-8").read().splitlines()
        assert len(lines) == len(doc["rows"]) == 13

        def run_with(**over):
            return FE.run(paths, **{**inject, **over})
        exp = fx["export"]
        for over, reason in (
                ({"load_export": lambda: {**exp, "problems": ["HASH_MISMATCH:records.jsonl"]}},
                 "HASH_MISMATCH:records.jsonl"),
                ({"load_export": lambda: {**exp, "manifest": {**exp["manifest"],
                                                              "synthetic": True}}},
                 "EXPORT_IS_NOT_HUMAN_ANNOTATION"),
                ({"load_export": lambda: {**exp, "manifest": {**exp["manifest"], "files": {
                    **exp["manifest"]["files"], "records.jsonl": {"sha256": "x"}}}}},
                 "EXPORT_IS_NOT_THE_FROZEN_ONE"),
                ({"load_export": lambda: {**exp, "manifest": {**exp["manifest"], "files": {
                    **exp["manifest"]["files"], "adjudicated.jsonl": {"sha256": "x"}}}}},
                 "ADJUDICATED_LABELS_DIFFER_FROM_MANIFEST:s1"),
                ({"load_result": lambda s, f: fx["raw"] + b" "}, "RESULT_IS_NOT_THE_FROZEN_ONE:s1"),
                ({"load_export": lambda: {**exp, "records": exp["records"] + [
                    _rec("z", 999, synthetic=True)]}}, "SYNTHETIC_RECORD_IN_THE_LABELS:z")):
            got = run_with(**over)
            assert got["status"] == FE.INVALID and any(reason in x for x in got["reasons"]), (
                reason, got.get("reasons"))
            assert got["metrics"] is None
        # a result for another video, re-pinned so only the provenance check can catch it
        other = json.loads(fx["raw"])
        other["trajectory_layers"]["rights"]["sha256_prefix"] = SHA2[:12]
        raw = json.dumps(other).encode("utf-8")
        freeze = json.load(open(paths["freeze"], encoding="utf-8"))
        freeze["dataset"]["results"]["s1"]["sha256"] = hashlib.sha256(raw).hexdigest()
        _write(paths["freeze"], freeze)
        got = run_with(load_result=lambda s, f: raw)
        assert got["status"] == FE.INVALID and got["reasons"] == ["RESULT_IS_FOR_ANOTHER_VIDEO:s1"]


def test_19_the_rule_layers_own_records_pass_through_with_their_evidence():
    """Plumbing on a generated rally: the real layer's record fields reach the evaluation. Not
    an accuracy: the 'truth' is built from the attribution itself."""
    w = SR.rally(contacts=((12, 2), (36, 1), (60, 4), (84, 3), (108, 2), (132, 1)), doubles=True,
                 feet_m=dict(SR.DOUBLES_FEET_M))
    result = {"contact": {"events": [{"frame": c["frame"], "side": c["side"]}
                                     for c in w["contacts"]]},
              "rally": {"rallies": []}, "discipline": {"state": "DOUBLES"}}
    ctx = PL.Context(w["records"], SR.analysis(w), result, None, GEOM)
    att = HA.layer(ctx)
    block = RS.layer(ctx, att, result)
    assert block["state"] == "OK" and block["records"]
    recs = [_rec("g%d" % r["frame"], r["frame"] + 1, r["track_id"] if isinstance(r["track_id"], int)
                 else 1, "smash") for r in att["records"]]
    rows, extra = _rows(recs, block["records"])
    assert extra == [] and all(r["detected"] for r in rows)
    for r, rec in zip(sorted(rows, key=lambda x: x["frame"]), block["records"]):
        assert r["classifier_mode"] == RS.MODE and r["confidence_meaning"] == RS.CONFIDENCE_MEANING
        assert r["pred_hitter"] == rec["hitter_track_id"] and r["frame_error"] == -1
        assert r["named"] == (rec["status"] == RS.CLASSIFIED)
        if not r["named"]:
            assert r["abstention_reason"] == rec["abstention_reason"]
        assert r["cause"] is None or not r["cause"].startswith("OTHER"), r["abstention_reason"]
        assert r["evidence_summary"] == rec.get("evidence_summary")
    assert any(r["missing_signals"] or r["named"] for r in rows)


def test_20_no_video_is_read_and_no_label_reaches_the_classifier():
    decode = re.compile(r"cv2\.VideoCapture\(|\bav\.open\(|st\.video\(|imageio\.[a-z_]*read|"
                        r"\bimport cv2\b|decord|check_path\(|\.require\(|_bytes_sha|"
                        r"register_synthetic|digest_of\(")
    for f in ("src/doubles_stroke/footage_evaluation.py", "scripts/doubles_footage_evaluation.py"):
        text = open(os.path.join(ROOT, f), encoding="utf-8").read()
        assert not decode.search(text), (f, decode.search(text).group(0))
    for f in ("src/doubles_stroke/rules.py", "src/doubles_stroke/rule_features.py",
              "src/doubles_stroke/inference.py", "src/doubles_stroke/features.py",
              "src/contact_events/trajectory_layers.py", "src/contact_events/hitter_attribution.py"):
        text = open(os.path.join(ROOT, f), encoding="utf-8").read()
        # (naming the annotation app anywhere outside it is already refused repository-wide by
        # that app's own isolation test, so the export's files are what is looked for here)
        for name in ("footage_evaluation", "doubles_evaluation", "export_manifest",
                     "records.jsonl", FE.ADJUDICATED_FILE, FE.EXPORT_SCHEMA.split("/")[0]):
            assert name not in text, "%s must never read labels: names %s" % (f, name)


def test_21_the_regression_runner_lists_this_module():
    runner = open(os.path.join(ROOT, "scripts", "contact_stroke_tests.py"), encoding="utf-8").read()
    assert '"tests/test_doubles_footage_evaluation.py"' in runner


def _export_on_disk(folder, recs, adjudicated=None, **over):
    """An annotation export as files, with the hashes its manifest lists (a fixture, not labels).
    `adjudicated` replaces the adjudicated partition's rows (its listed hash still matches)."""
    def jl(rows):
        return "".join(json.dumps(r, sort_keys=True) + "\n" for r in rows).encode("utf-8")
    verified = [r for r in recs if r["status"] == "VERIFIED"]
    data = {"records.jsonl": jl(recs), "records.csv": b"event_id\n",
            FE.ADJUDICATED_FILE: jl(verified if adjudicated is None else adjudicated)}
    os.makedirs(folder, exist_ok=True)
    for name, b in data.items():
        with open(os.path.join(folder, name), "wb") as fh:
            fh.write(b)
    shas = {n: hashlib.sha256(b).hexdigest() for n, b in data.items()}
    _write(os.path.join(folder, FE.EXPORT_MANIFEST), _export_manifest(
        len(verified), files={n: {"sha256": s} for n, s in shas.items()}, **over))
    return shas


def test_22_the_export_is_read_as_files_and_each_check_can_refuse():
    """The annotation export is read as files (nothing imports the annotation app); each check
    refuses on its own, a real run reads the pinned export, and an operator-named export is for
    the readiness check only."""
    from scripts import doubles_footage_evaluation as CLI
    assert FE.EXPORT_SCHEMA == DS.EXPORT_SCHEMA, "the export schema both readers expect"
    recs = _set()[0] + [_rec("p1", 900, status="PENDING", review_status=None)]
    with _tmp() as d:
        folder = os.path.join(d, "export_y")

        def problems(change=None, **kw):
            shutil.rmtree(folder, ignore_errors=True)
            _export_on_disk(folder, recs, **kw)
            if change:
                change()
            return FE.load_export_files(folder)["problems"]

        assert problems() == []
        got = FE.load_export_files(folder)
        assert got["records"] == recs and got["manifest"]["schema"] == FE.EXPORT_SCHEMA

        def append(name, text):
            with open(os.path.join(folder, name), "ab") as fh:
                fh.write(text)
        assert problems(lambda: append("records.jsonl", b"{}\n")) == ["HASH_MISMATCH:records.jsonl"]
        assert problems(lambda: append("records.csv", b"x\n")) == ["HASH_MISMATCH:records.csv"]
        assert problems(adjudicated=recs) == ["PARTITION_CONTENT_WRONG:adjudicated.jsonl"], \
            "a pending record listed as adjudicated"
        assert problems(adjudicated=recs[:1]) == ["PARTITION_CONTENT_WRONG:adjudicated.jsonl"]
        assert problems(schema="other/1") == ["EXPORT_SCHEMA"]
        assert problems(lambda: os.remove(os.path.join(folder, "records.csv"))) == [
            "EXPORT_FILE_MISSING:records.csv"]
        assert problems(lambda: os.remove(os.path.join(folder, FE.EXPORT_MANIFEST))) == [
            "EXPORT_MANIFEST_UNREADABLE"]
        assert "EXPORT_FILE_UNREADABLE:records.jsonl" in problems(
            lambda: append("records.jsonl", b"not json {\n"))
        assert "EXPORT_RECORD_NOT_AN_OBJECT" in problems(lambda: append("records.jsonl", b"[1]\n"))

    # a run with no injected export loader reads the export the freeze record pins
    with _tmp() as d:
        calls = {}
        paths, inject, _ = _env(d, calls)
        export_dir = os.path.join(d, "exports", "export_x")
        shas = _export_on_disk(export_dir, recs)
        manifest = json.load(open(paths["manifest"], encoding="utf-8"))
        manifest["sessions"][0]["label_files"]["adjudicated_sha256"] = shas[FE.ADJUDICATED_FILE]
        _write(paths["manifest"], manifest)
        freeze = json.load(open(paths["freeze"], encoding="utf-8"))
        freeze["dataset"].update(manifest_sha256=FE.freeze_values(paths)["manifest_sha256"],
                                 export_records_sha256=shas["records.jsonl"])
        _write(paths["freeze"], freeze)
        real = {k: v for k, v in inject.items() if k != "load_export"}
        doc = FE.run(paths, **real)
        assert doc["status"] == FE.EVALUATED, doc.get("reasons") or doc.get("blockers")
        assert doc["metrics"]["headline"]["accuracy"] == 0.4 and "export" not in calls
        append_to = os.path.join(export_dir, "records.jsonl")
        with open(append_to, "ab") as fh:
            fh.write(b"{}\n")
        doc = FE.run(paths, **real)
        assert doc["status"] == FE.INVALID and "HASH_MISMATCH:records.jsonl" in doc["reasons"]
        # an operator-named export: the readiness check only, never the run
        other = os.path.join(d, "other_export")
        _export_on_disk(other, recs)
        os.remove(os.path.join(export_dir, FE.EXPORT_MANIFEST))
        ready = {k: inject[k] for k in ("video_status", "holders", "model_status")}
        assert FE.readiness(paths, **ready)["blockers"] == ["INDEPENDENT_HITTER_AND_STROKE_LABELS"]
        assert FE.readiness({**paths, "export": other}, **ready)["blockers"] == []
        try:
            FE.run({**paths, "export": other}, **inject)
            raise AssertionError("a run read an export the freeze record does not name")
        except FE.Refused as exc:
            assert str(exc) == "THE_RUN_READS_ONLY_THE_EXPORT_THE_FREEZE_RECORD_NAMES"
        code, out = _quiet(CLI.main, ["--export", other], paths, **ready)
        assert code == 0 and json.loads(out)["blockers"] == []
        calls.clear()
        code, out = _quiet(CLI.main, ["--run", "--label", "named", "--export", other], paths,
                           **inject)
        assert code == 2 and "THE_RUN_READS_ONLY_THE_EXPORT" in out and calls == {}
        assert not os.path.exists(os.path.join(paths["status_root"], "named"))


TESTS = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]


def main() -> int:
    failed = 0
    for t in TESTS:
        try:
            t()
            print("  PASS", t.__name__)
        except Exception as exc:                                          # noqa: BLE001
            failed += 1
            print("  FAIL %s: %s: %s" % (t.__name__, type(exc).__name__, str(exc)[:400]))
    print("\n%d passed, %d failed" % (len(TESTS) - failed, failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
