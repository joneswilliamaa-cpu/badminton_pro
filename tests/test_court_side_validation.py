"""
Frozen validation protocol for court-side hitter attribution -
src/stroke_doubles/court_side_validation.py and scripts/court_side_validation.py.

    python tests/test_court_side_validation.py      (or pytest)

Synthetic only: invented four-player rallies and invented ground-truth documents, built in
memory and in temporary folders. No dataset, label file or video is read, no model is loaded,
and no evaluation of real footage happens. These tests prove the protocol is enforced and the
evaluator computes what it declares - never that either rule is accurate.
"""
from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import os
import re
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, "tests")):
    if p not in sys.path:
        sys.path.insert(0, p)

import test_court_side_attribution as TC                                   # noqa: E402
import test_four_player_stroke_research as F                               # noqa: E402
from src.contact_events import doubles_attribution as DA                   # noqa: E402
from src.stroke_doubles import court_side_validation as V                  # noqa: E402
from src.stroke_doubles import research_court_side_attribution as CS       # noqa: E402

_PASSED, _FAILED = [], []
C = F.C
FRONT = F.FRONT                          # the near hitter (track 3) box in the fixture
DA_FILE = os.path.join(ROOT, "src", "contact_events", "doubles_attribution.py")


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, rel))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


CLI = _load("court_side_validation_cli", "scripts/court_side_validation.py")


def _h(s):
    return hashlib.sha256(s.encode()).hexdigest()


def contact(frame=C, box=FRONT, slot="P3", kind="PERSON_BOX", adjudication="CONFIRMED_AGREEMENT",
            conditions=(), **kw):
    h = {"kind": kind}
    if kind == "PERSON_BOX":
        h.update(box=list(box), player_slot=slot)
    return {"frame": frame, "origin": "MANUAL", "ai_suggestions_shown": False,
            "reference_suggestions_shown": False, "adjudication": adjudication, "hitter": h,
            "conditions": list(conditions), **kw}


def session(sid, match, contacts, **kw):
    return {"session_id": sid, "video_sha256": _h(sid), "match_group": match,
            "partition": "HELDOUT", "player_slots": ["P1", "P2", "P3", "P4"],
            "permissions": {"rights_decision_ref": "ab12cd34", "declaration_sha256": "c" * 64,
                            "consent_ref": "consent-record-1"},
            "annotators": {"pass_1": "ann_a", "pass_2": "ann_b", "adjudicator": "adj_c"},
            "label_files": {"pass_1_sha256": "d" * 64, "pass_2_sha256": "e" * 64,
                            "adjudicated_sha256": "f" * 64},
            "records": {"path": sid + ".jsonl", "sha256": "1" * 64},
            "video_context": {"fps": 30.0, "width": 1280, "height": 720},
            "contacts": contacts, **kw}


def gt_doc(protocol_sha, sessions):
    return {"schema": V.GT_SCHEMA, "template": False, "protocol_sha256": protocol_sha,
            "sessions": sessions}


def temp_freeze(d):
    """A freeze of the REAL rule files, with the protocol and criteria in a temp folder."""
    paths = {k: os.path.join(d, n) for k, n in (("protocol", "protocol.json"),
                                                 ("criteria", "criteria.json"),
                                                 ("freeze", "freeze.json"),
                                                 ("log", "access.jsonl"))}
    man = V.freeze(paths["protocol"], paths["criteria"], paths["freeze"], paths["log"])
    return paths, man


# The synthetic world: 3 matches, 4 sessions, one contact each.
#   m1/s1  far-side overlap, truth = the near hitter (track 3): candidate gains, RIGHT
#   m2/s2  far-side overlap, truth = the FAR player (track 1): candidate gains, WRONG
#   m3/s3  clean contact, truth = track 3: both rules assign, both right
#   m3/s4  the annotators could not tell (UNSURE): forced assignments counted apart
#   m3/s5  the passes disagreed and adjudication left it unresolved: excluded, counted
#   m1/s6  the drawn box matches no track: excluded, counted
def world():
    far = F.scene(others={**F.OTHERS, 1: TC.FAR_OVERLAP})
    clean = F.scene()
    sessions = [session("s1", "m1", [contact(conditions=["PLAYERS_OVERLAP"])]),
                session("s2", "m2", [contact(box=TC.FAR_OVERLAP, slot="P1",
                                             conditions=["PLAYERS_OVERLAP"])]),
                session("s3", "m3", [contact()]),
                session("s4", "m3", [contact(kind="UNSURE")]),
                session("s5", "m3", [contact(adjudication="UNRESOLVED_DISAGREEMENT")]),
                session("s6", "m1", [contact(box=[1100, 100, 1150, 200], slot="P2")])]
    return sessions, {"s1": far, "s2": copy.deepcopy(far), "s3": clean, "s4": F.scene(),
                      "s5": F.scene(), "s6": F.scene()}


# ==================================================================== 1. freeze
def test_01_freeze_hashes_both_rules_and_refuses_any_change():
    with tempfile.TemporaryDirectory() as d:
        p, man = temp_freeze(d)
        assert V.verify_freeze(p["freeze"]) == []
        for group, files in V.FROZEN_FILES.items():
            for f in files:
                assert man["files"][group][f] == V.sha_file(os.path.join(ROOT, f)), f
        assert man["rules"]["original"]["config_fingerprint"] == \
            DA.config_fingerprint(DA.DEFAULT_CONFIG)
        assert man["rules"]["candidate"]["version"] == CS.VERSION
        assert man["status"] == "FROZEN_BEFORE_ANY_ELIGIBLE_EVALUATION"
        assert json.load(open(p["protocol"], encoding="utf-8")) == json.loads(
            json.dumps(V.PROTOCOL, sort_keys=True))
        # a changed protocol, criteria, sidecar or recorded file hash breaks the freeze
        crit = json.load(open(p["criteria"], encoding="utf-8"))
        crit["criteria"][0]["value"] = 0.05
        V.write_json(p["criteria"], crit)
        assert "ACCEPTANCE_CRITERIA_CHANGED" in V.verify_freeze(p["freeze"])
        V.write_json(p["criteria"], V.DEFAULT_CRITERIA)
        V.write_json(p["protocol"], {**V.PROTOCOL, "unit": "anything"})
        assert "PROTOCOL_CHANGED" in V.verify_freeze(p["freeze"])
        V.write_json(p["protocol"], V.PROTOCOL)
        doc = json.load(open(p["freeze"], encoding="utf-8"))
        doc["files"]["original_rule"]["src/contact_events/doubles_attribution.py"] = "0" * 64
        V.write_json(p["freeze"], doc)
        probs = V.verify_freeze(p["freeze"])
        assert "FREEZE_MANIFEST_SHA256_MISMATCH" in probs
        assert "FROZEN_FILE_CHANGED:src/contact_events/doubles_attribution.py" in probs
        # a rule configuration changed after the freeze
        os.makedirs(os.path.join(d, "b"))
        p2, _ = temp_freeze(os.path.join(d, "b"))
        saved = dict(CS.DEFAULT_CONFIG)
        CS.DEFAULT_CONFIG["side_margin"] = 0.01
        try:
            assert "RULE_CONFIG_CHANGED:candidate" in V.verify_freeze(p2["freeze"])
        finally:
            CS.DEFAULT_CONFIG.clear()
            CS.DEFAULT_CONFIG.update(saved)
        assert V.verify_freeze(p2["freeze"]) == []
        # once a final read is logged, re-freezing is refused
        open(p2["log"], "w", encoding="utf-8").write('{"at": "x"}\n')
        try:
            V.freeze(p2["protocol"], p2["criteria"], p2["freeze"], p2["log"])
            raise AssertionError("re-freeze after a final read was allowed")
        except PermissionError as exc:
            assert "REFREEZE_REFUSED_AFTER_A_FINAL_READ" in str(exc)
        assert V.verify_freeze(os.path.join(d, "absent.json")) == ["NO_FREEZE_MANIFEST"]


# ==================================================================== 2. shipped freeze
def test_02_the_shipped_freeze_verifies_and_the_criteria_are_unapproved():
    assert V.verify_freeze() == [], V.verify_freeze()
    man = json.load(open(V.FREEZE_PATH, encoding="utf-8"))
    assert open(V.FREEZE_PATH + ".sha256", encoding="utf-8").read().strip() == \
        V.sha_file(V.FREEZE_PATH)
    assert man["protocol"]["path"] == "outputs/court_side_attribution/validation/protocol.json"
    assert json.load(open(V.PROTOCOL_PATH, encoding="utf-8"))["status"] == \
        "FROZEN_PROTOCOL_NOT_RUN"
    crit = json.load(open(V.CRITERIA_PATH, encoding="utf-8"))
    assert crit["status"] == "PROPOSED_NOT_APPROVED" and crit["owner_approval_reference"] is None
    owner = [c for c in crit["criteria"] + crit["dataset_minimums"] if c["owner_sets"]]
    assert owner and all(c["value"] is None for c in owner)
    assert man["development_evidence"]["experiment"]["path"] == \
        "outputs/court_side_attribution/experiment.json"
    assert V.final_reads() == []                           # no final read has ever happened
    assert not os.path.exists(os.path.join(V.VALIDATION_DIR, "final_report.json"))


# ==================================================================== 3. ground truth
def test_03_ground_truth_validation_refuses_every_ineligible_item():
    sha = "a" * 64
    good = gt_doc(sha, [session("s1", "m1", [contact()])])
    assert V.gt_problems(good, sha) == []

    def bad(mut, code):
        g = copy.deepcopy(good)
        mut(g)
        probs = V.gt_problems(g, sha)
        assert any(code in x for x in probs), (code, probs)
    s = lambda g: g["sessions"][0]                                       # noqa: E731
    c = lambda g: g["sessions"][0]["contacts"][0]                        # noqa: E731
    bad(lambda g: g.update(template=True), "TEMPLATE_IS_NOT_A_DATASET")
    bad(lambda g: g.update(protocol_sha256="b" * 64), "NOT_LABELLED_UNDER_THE_FROZEN_PROTOCOL")
    bad(lambda g: s(g).update(partition="DEV"), "NOT_HELDOUT")
    bad(lambda g: s(g).update(player_slots=["P1", "P2", "P3"]), "FOUR_PLAYER_SLOTS")
    bad(lambda g: s(g)["permissions"].pop("consent_ref"), "PERMISSION_REFERENCE_MISSING")
    bad(lambda g: s(g)["annotators"].update(pass_2="ann_a"), "THREE_DISTINCT_PEOPLE")
    bad(lambda g: s(g)["label_files"].update(pass_1_sha256="x"), "LABEL_FILE_HASH_INVALID")
    bad(lambda g: s(g)["records"].pop("sha256"), "PERCEPTION_RECORDS_NOT_FROZEN")
    bad(lambda g: s(g).update(contacts=[]), "NO_CONTACTS")
    bad(lambda g: c(g).update(origin="TURN_ANCHOR"), "ANCHORS_ARE_NOT_CONTACTS")
    bad(lambda g: c(g).update(source="shuttle_path_anchor"), "ANCHORS_ARE_NOT_CONTACTS")
    bad(lambda g: c(g).update(origin="AI_PROPOSED"), "ORIGIN_NOT_MANUAL")
    bad(lambda g: c(g).update(ai_suggestions_shown=True), "SUGGESTIONS_VISIBLE")
    bad(lambda g: c(g).pop("reference_suggestions_shown"), "SUGGESTIONS_VISIBLE")
    bad(lambda g: c(g).update(adjudication="AGREED_BY_AI"), "ADJUDICATION_INVALID")
    bad(lambda g: c(g)["hitter"].update(player_slot="P9"), "HITTER_SLOT_NOT_DECLARED")
    bad(lambda g: c(g)["hitter"].update(box=[5, 5, 1, 1]), "HITTER_BOX_INVALID")
    bad(lambda g: c(g)["hitter"].update(kind="TRACK_ID"), "HITTER_KIND_INVALID")
    bad(lambda g: c(g).update(conditions=["MOON_PHASE"]), "CONDITION_UNKNOWN")
    bad(lambda g: s(g).update(player_name="x"), "NAME_FIELD_FORBIDDEN")
    bad(lambda g: g["sessions"].append(copy.deepcopy(s(g))), "SESSION_ID_MISSING_OR_DUPLICATE")
    assert V.gt_problems([], sha) == ["NOT_AN_OBJECT"]


# ==================================================================== 4. gates
def test_04_every_gate_refuses_the_evaluation():
    with tempfile.TemporaryDirectory() as d:
        p, man = temp_freeze(d)
        sha = man["protocol"]["sha256"]
        sessions, _ = world()
        gt = gt_doc(sha, sessions)
        ok = dict(freeze_path=p["freeze"], rights_check=lambda s: True, usage_table={},
                  access_log=p["log"])
        assert V.eligibility(gt, **ok) == []
        assert "NO_ELIGIBLE_GROUND_TRUTH" in V.eligibility(None, **ok)
        assert "RIGHTS_NOT_VERIFIED:NO_RIGHTS_CHECK_SUPPLIED" in V.eligibility(
            gt, **{**ok, "rights_check": None})
        assert "s1:RIGHTS_NOT_CLEARED_FOR_EVALUATION" in V.eligibility(
            gt, **{**ok, "rights_check": lambda s: s["session_id"] != "s1"})
        assert "s1:RIGHTS_CHECK_FAILED:ZeroDivisionError" in V.eligibility(
            gt, **{**ok, "rights_check": lambda s: 1 / 0})
        assert "DATA_USAGE_NOT_CHECKED" in V.eligibility(gt, **{**ok, "usage_table": None})
        prior = {"VIDEO_SHA256|%s|" % sessions[0]["video_sha256"]: {"DEVELOPMENT"}}
        assert "s1:PRIOR_USE:DEVELOPMENT" in V.eligibility(gt, **{**ok, "usage_table": prior})
        other_key = {"BFMD_DOUBLES|%s|1-2" % sessions[1]["video_sha256"]: {"DETECTOR_TRAINING"}}
        assert "s2:PRIOR_USE:DETECTOR_TRAINING" in V.eligibility(
            gt, **{**ok, "usage_table": other_key})
        assert "CONFIG_OVERRIDE_NOT_ALLOWED" in V.eligibility(
            gt, **{**ok, "config_overrides": {"side_margin": 0.0}})
        open(p["log"], "w", encoding="utf-8").write('{"at": "earlier"}\n')
        assert "FINAL_SET_ALREADY_READ" in V.eligibility(gt, **ok)
        os.remove(p["log"])
        # a broken freeze refuses everything, and evaluate() reads no records
        V.write_json(p["protocol"], {**V.PROTOCOL, "status": "edited"})
        res = V.evaluate(gt, None, freeze_path=p["freeze"], rights_check=lambda s: True,
                         usage_table={}, access_log=p["log"])
        assert res["status"] == V.NOT_EVALUATED and "PROTOCOL_CHANGED" in res["reasons"]
        assert res["report"] is None and not os.path.exists(p["log"])


# ==================================================================== 5. both rules
def test_05_both_frozen_rules_on_the_same_ground_truth_contacts():
    with tempfile.TemporaryDirectory() as d:
        p, man = temp_freeze(d)
        sessions, records = world()
        gt = gt_doc(man["protocol"]["sha256"], sessions)
        kw = dict(freeze_path=p["freeze"], rights_check=lambda s: True, usage_table={},
                  access_log=p["log"], b=300)
        res = V.evaluate(gt, records, **kw)
        assert res["status"] == V.EVALUATED, res["reasons"]
        r = res["report"]
        assert r["contacts"] == 6 and r["matches"] == 3 and r["known_hitter_contacts"] == 3
        assert r["truth"] == {"KNOWN": 3, "HUMAN_UNSURE": 1, "ADJUDICATION_UNRESOLVED": 1,
                              "BOX_NO_TRACK_MATCHES_THE_HITTER_BOX": 1}
        o, c = r["rules"]["original"], r["rules"]["candidate"]
        assert (o["assigned"], o["correct"], o["wrong"]) == (1, 1, 0)
        assert (c["assigned"], c["correct"], c["wrong"]) == (3, 2, 1)
        assert o["coverage"] == round(1 / 3, 4) and c["coverage"] == 1.0
        assert o["abstention_rate"] == round(2 / 3, 4) and c["abstention_rate"] == 0.0
        assert o["accuracy_among_assigned"] == 1.0 and c["accuracy_among_assigned"] == \
            round(2 / 3, 4)
        assert o["wrong_player_rate"] == 0.0 and c["wrong_player_rate"] == round(1 / 3, 4)
        assert c["wrong_among_assigned"] == round(1 / 3, 4)
        assert o["human_unknown"] == 1 and o["forced"] == c["forced"] == 1
        assert r["gained"]["n"] == 2 and r["gained"]["correct"] == 1
        assert r["gained"]["accuracy"]["value"] == 0.5 and r["lost"] == 0
        assert r["paired"]["coverage_difference"]["value"] == round(2 / 3, 4)
        assert r["paired"]["wrong_player_rate_difference"]["value"] == round(1 / 3, 4)
        assert r["paired"]["wrong_player_rate_difference"]["flag"] == "FEW_MATCHES"
        far = r["subgroups"][CS.CAT_FAR]
        assert far["candidate"]["assigned"] == 2 and far["original"]["assigned"] == 0
        assert far["candidate"]["accuracy_among_assigned_ci"]["value"] == 0.5
        assert r["far_side_subgroup_contacts"] == 2
        assert set(r["per_match"]) == {"m1", "m2", "m3"}
        assert r["per_match"]["m2"]["candidate"]["wrong"] == 1
        assert set(r["per_player"]) == {"m1/P3", "m2/P1", "m3/P3"}
        assert r["per_player"]["m2/P1"]["candidate"]["correct"] == 0
        assert r["by_condition"]["PLAYERS_OVERLAP"]["candidate"]["assigned"] == 2
        assert r["max_match_share_of_known_contacts"] == round(1 / 3, 4)
        # the decision cannot be made: the criteria are not approved
        assert res["decision"]["verdict"] == V.INCOMPLETE
        assert "CRITERIA_NOT_APPROVED_BY_THE_OWNER" in res["decision"]["missing"]
        # every row records both rules on the same frame, and the truth
        for row in res["rows"]:
            assert set(row["original"]) >= {"assigned", "track"}
            assert set(row["candidate"]) >= {"assigned", "track", "category", "outcome"}
        # the single read: logged once, and a second read is refused
        assert len(V.final_reads(p["log"])) == 1
        again = V.evaluate(gt, records, **kw)
        assert again["status"] == V.NOT_EVALUATED and "FINAL_SET_ALREADY_READ" in \
            again["reasons"]
        # a session's records missing: refused, not guessed
        os.remove(p["log"])
        miss = V.evaluate(gt, {"s1": records["s1"]}, **kw)
        assert miss["status"] == V.NOT_EVALUATED and miss["reasons"][0].endswith(
            "RECORDS_NOT_SUPPLIED")


# ==================================================================== 6. metrics, intervals
def _row(match, truth, o, c, truth_track=3, cat=CS.CAT_FAR, player="P3", conditions=()):
    return {"session": match, "match": match, "frame": 1, "truth": truth,
            "truth_track": truth_track, "player": "%s/%s" % (match, player)
            if truth == "KNOWN" else None, "conditions": list(conditions),
            "original": {"assigned": o is not None, "track": o, "reasons": []},
            "candidate": {"assigned": c is not None, "track": c, "category": cat,
                          "outcome": "x"}}


def test_06_metrics_and_match_cluster_intervals():
    rows = [_row("a", "KNOWN", None, 3), _row("a", "KNOWN", 3, 3, cat=CS.CAT_ATTRIBUTED),
            _row("b", "KNOWN", None, 4), _row("b", "KNOWN", None, None, cat=CS.CAT_SAME),
            _row("b", "HUMAN_NOT_VISIBLE", None, 3), _row("c", "BOX_AMBIGUOUS", 3, 3),
            _row("c", "ADJUDICATION_UNRESOLVED", 3, 3)]
    r = V.metrics(rows, b=500)
    assert r["known_hitter_contacts"] == 4 and r["matches"] == 3
    c = r["rules"]["candidate"]
    assert (c["assigned"], c["correct"], c["wrong"]) == (3, 2, 1)
    assert c["forced"] == 1 and c["human_unknown"] == 1
    assert c["coverage"] == 0.75 and c["wrong_player_rate"] == 0.25
    assert c["wrong_among_assigned"] == round(1 / 3, 4)
    assert r["truth"]["BOX_AMBIGUOUS"] == 1 and r["truth"]["ADJUDICATION_UNRESOLVED"] == 1
    ci = c["accuracy_among_assigned_ci"]
    assert ci["value"] == round(2 / 3, 4) and ci["ci95"][0] <= ci["value"] <= ci["ci95"][1]
    assert ci["flag"] == "FEW_MATCHES" and ci["matches"] == 3
    assert r["gained"]["n"] == 2 and r["gained"]["correct"] == 1
    assert r["paired"]["coverage_difference"]["value"] == 0.5
    assert r["paired"]["wrong_player_rate_difference"]["value"] == 0.25
    lo, hi = r["paired"]["wrong_player_rate_difference"]["ci95"]
    assert lo <= 0.25 <= hi
    # identical matches where BOTH rules make a wrong assignment: the paired interval collapses
    # to the point value (a sign error in the paired resampling cannot hide here)
    same = [r_ for m in "xyz" for r_ in (_row(m, "KNOWN", 5, 5), _row(m, "KNOWN", None, 3))]
    sm = V.metrics(same, b=200)
    assert sm["paired"]["wrong_player_rate_difference"]["value"] == 0.0
    assert sm["paired"]["wrong_player_rate_difference"]["ci95"] == [0.0, 0.0]
    assert sm["paired"]["coverage_difference"]["ci95"] == [0.5, 0.5]
    assert sm["rules"]["original"]["wrong"] == 3 and sm["rules"]["candidate"]["wrong"] == 3
    # one match: no interval is estimable, and it says so
    one = V.metrics([x for x in rows if x["match"] == "a"], b=200)
    assert one["rules"]["candidate"]["coverage_ci"]["interval"] == "NOT_ESTIMABLE"
    assert one["paired"]["coverage_difference"]["ci95"] is None
    # deterministic
    assert V.metrics(rows, b=500) == r


# ==================================================================== 7. the decision
def test_07_the_decision_is_incomplete_until_the_owner_approves():
    rows = [_row(m, "KNOWN", None, 3) for m in "abcdefghij"] + \
        [_row(m, "KNOWN", 3, 3, cat=CS.CAT_ATTRIBUTED) for m in "abcdefghij"] + \
        [_row(m, "HUMAN_UNSURE", None, None, cat=CS.CAT_OTHER) for m in "abcdefghij"]
    r = V.metrics(rows, b=300)
    assert r["independent_matches"] == 10
    # with no contact that people could not name, C5 is not estimable: it FAILS, never passes
    # vacuously (checked below with `bare`)
    bare = V.metrics([x for x in rows if x["truth"] == "KNOWN"], b=300)
    d = V.decide(r, V.DEFAULT_CRITERIA, 3)
    assert d["verdict"] == V.INCOMPLETE and "VALUE_NOT_SET:C1" in d["missing"]
    approved = copy.deepcopy(V.DEFAULT_CRITERIA)
    approved["status"] = "APPROVED"                  # a TEST FIXTURE, not an approval record
    approved["owner_approval_reference"] = "synthetic-test-fixture"
    vals = {"C1": 0.05, "C2": 0.9, "C3": 0.9, "C4": 0.9, "C5": 0.5, "D1": 10, "D2": 20,
            "D3": 10, "D4": 0.2}
    for row in approved["criteria"] + approved["dataset_minimums"]:
        if row["id"] in vals:
            row["value"] = vals[row["id"]]
    ok = V.decide(r, approved, 3)
    assert ok["verdict"] == V.PASS, ok
    assert V.decide(bare, approved, 3)["failed"] == ["C5"]
    # the same results against a stricter minimum fail on the right check only
    strict = copy.deepcopy(approved)
    [x for x in strict["dataset_minimums"] if x["id"] == "D1"][0]["value"] = 11
    assert V.decide(r, strict, 3)["failed"] == ["D1"]
    # a wrong assignment pushes the wrong-player difference's UPPER bound over C1
    worse = rows + [_row("k", "KNOWN", None, 4), _row("k", "KNOWN", None, 4)]
    fail = V.decide(V.metrics(worse, b=300), approved, 3)
    assert fail["verdict"] == V.FAIL and "C1" in fail["failed"]
    # two people per session fail the structural minimum
    assert "D5" in V.decide(r, approved, 2)["failed"]
    # a metric that cannot be estimated fails rather than passing silently
    assert V.decide({}, approved, 3)["verdict"] == V.FAIL


# ==================================================================== 8. status today
def test_08_today_the_evaluation_is_not_evaluated_and_says_why():
    st = V.status()
    assert st["status"] == V.NOT_EVALUATED and st["label"] == "NO VALIDATION HAS OCCURRED"
    names = [b["blocker"] for b in st["blockers"]]
    for need in ("NO_ELIGIBLE_GROUND_TRUTH", "NO_RIGHTS_CLEARED_FOOTAGE_FOR_EVALUATION",
                 "NOT_ENOUGH_REGISTERED_PEOPLE", "ACCEPTANCE_CRITERIA_NOT_APPROVED",
                 "NO_TOOL_RECORDS_A_BLIND_HITTER_BOX_FOR_DOUBLES"):
        assert need in names, (need, names)
    assert "FREEZE_NOT_VERIFIED" not in names
    assert st["final_reads"] == 0
    assert set(st["metrics"].values()) == {V.NOT_EVALUATED}
    # the command line refuses without ground truth, and writes nothing
    before = set(os.listdir(V.VALIDATION_DIR))
    res = CLI.cmd_evaluate(None)
    assert res["status"] == V.NOT_EVALUATED and "NO_ELIGIBLE_GROUND_TRUTH" in res["reasons"]
    assert set(os.listdir(V.VALIDATION_DIR)) == before


# ==================================================================== 9. nothing else read
def test_09_no_video_label_anchor_or_model_is_read_and_production_is_untouched():
    da_before = V.sha_file(DA_FILE)
    root = os.path.normcase(os.path.abspath(ROOT))
    seen, armed = [], [True]

    def hook(event, args):
        if not armed[0]:
            return
        if event == "open" and args and isinstance(args[0], (str, bytes, os.PathLike)):
            path = os.fsdecode(args[0]) if isinstance(args[0], bytes) else os.fspath(args[0])
            full = os.path.normcase(os.path.abspath(path))
            mode, flags = (args[1] if len(args) > 1 else None), (args[2] if len(args) > 2
                                                                  else 0)
            if full.endswith((".mp4", ".mov", ".avi", ".mkv", ".pt", ".pth", ".ckpt",
                              ".onnx")) or "annotations" in full or "dataset" in full or \
                    full.endswith(os.path.normcase("experiment.json")):
                seen.append(("read", full))
            writing = (isinstance(mode, str) and any(c in mode for c in "wax+")) or \
                bool(isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR |
                                                         os.O_APPEND | os.O_CREAT))
            if writing and full.startswith(root):
                seen.append(("write", full))
    before = set(sys.modules)
    with tempfile.TemporaryDirectory() as d:
        p, man = temp_freeze(d)
        sessions, records = world()
        gt = gt_doc(man["protocol"]["sha256"], sessions)
        sys.addaudithook(hook)
        try:
            res = V.evaluate(gt, records, freeze_path=p["freeze"],
                             rights_check=lambda s: True, usage_table={},
                             access_log=p["log"], b=100)
            V.status()
        finally:
            armed[0] = False                 # an audit hook cannot be removed; it is disarmed
    assert res["status"] == V.EVALUATED and res["anchors_used"] is False
    assert seen == [], seen[:5]
    for m in ("src.contact_events.gt_adapters", "torch", "cv2", "av"):
        assert m not in set(sys.modules) - before, m
    assert V.sha_file(DA_FILE) == da_before
    from src.contact_events import release_gates as RG
    from src.contact_events import rollout as RO
    assert RO.state()["state"] == "LEGACY_ALL_OFF"
    assert RG.evaluate()["release_state"] == "INTEGRATED_DISABLED"
    for name in ("four_player_stroke_research.json", "doubles_stroke_classification.json",
                 "stroke_classification.json"):
        assert json.load(open(os.path.join(ROOT, "config", name), encoding="utf-8"))[
            "enabled"] is False, name


# ==================================================================== 10. isolation
def test_10_isolated_and_read_only():
    uses = re.compile(r"\bcourt_side_validation\b")
    own = {os.path.normpath(x) for x in ("src/stroke_doubles/court_side_validation.py",
                                         "scripts/court_side_validation.py",
                                         "tests/test_court_side_validation.py")}
    # the blind hitter ground-truth tests check their labels with gt_problems (a test reading
    # the evaluator, not a use of it); matched by its tail so this file names no other tool
    checks_labels = os.path.normpath("tests/test_hitter_ground_truth.py")
    hits = []
    # the folders are DISCOVERED (tests/repo_layout.py): every top-level code folder, named by
    # none, so a folder added later is scanned too
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import repo_layout as RL
    tops = RL.code_tops()
    RL.check_coverage(tops)
    for top in tops:
        for dp, dn, fn in os.walk(os.path.join(ROOT, top)):
            dn[:] = [x for x in dn if x != "__pycache__"]
            for f in fn:
                rel = os.path.normpath(os.path.relpath(os.path.join(dp, f), ROOT))
                if f.endswith((".py", ".yaml", ".yml")) and rel not in own and \
                        not rel.endswith(os.sep + checks_labels) and \
                        uses.search(open(os.path.join(dp, f), encoding="utf-8",
                                         errors="ignore").read()):
                    hits.append(rel)
    assert hits == [], hits
    banned = re.compile(r"\b(tensorflow|keras|torch|requests|urllib|http\.client|socket|gdown|"
                        r"download|subprocess|cv2|import av|gt_adapters|\.backward\(|optim\.|"
                        r"\.fit\(|\.train\(\)|state_dict)")
    for rel in ("src/stroke_doubles/court_side_validation.py",
                "scripts/court_side_validation.py"):
        m = banned.search(open(os.path.join(ROOT, rel), encoding="utf-8").read())
        assert m is None, (rel, m.group(0))
    runner = open(os.path.join(ROOT, "scripts", "contact_stroke_tests.py"),
                  encoding="utf-8").read()
    assert '"tests/test_court_side_validation.py"' in runner
    # the protocol never lets a caller change either rule
    import inspect
    sig = inspect.signature(V.outcome_rows)
    assert list(sig.parameters) == ["session", "records"]


# ==================================================================== runner
def _all():
    return sorted((k, v) for k, v in globals().items()
                  if k.startswith("test_") and callable(v))


if __name__ == "__main__":
    for name, fn in _all():
        try:
            fn()
            _PASSED.append(name)
            print(f"  PASS {name}")
        except Exception as exc:                                          # noqa: BLE001
            _FAILED.append(name)
            print(f"  FAIL {name}: {type(exc).__name__}: {exc}")
    print(f"\n{len(_PASSED)} passed, {len(_FAILED)} failed")
    raise SystemExit(1 if _FAILED else 0)
