"""
The human-ground-truth evaluation workflow (src/identity_gt/eval_dataset.py,
src/identity/hybrid/human_eval.py, scripts/hybrid_human_eval.py).

Everything here runs in SANDBOXES with TEST principals, synthetic videos and scripted test
labels (src/tests/identity_gt_fixtures.py): the datasets it builds are TEST_ONLY by
construction, and nothing is written to the real GT store, registry or outputs.
"""
from __future__ import annotations

import copy
import importlib.util
import json
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from _runner import main                                                 # noqa: E402
import identity_gt_fixtures as F                                         # noqa: E402
from src.identity.hybrid import human_eval as HE                         # noqa: E402
from src.identity_gt import eval_dataset as DS                           # noqa: E402
from src.identity_gt import freeze as FZ                                 # noqa: E402
from src.identity_gt import schema as S                                  # noqa: E402


def raises(exc, fn, *a, **k):
    try:
        fn(*a, **k)
    except exc as e:
        return e
    raise AssertionError(f"{getattr(fn, '__name__', fn)} did not raise {exc.__name__}")


def _hev():
    spec = importlib.util.spec_from_file_location(
        "hev", os.path.join(ROOT, "scripts", "hybrid_human_eval.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def frozen_world():
    """A sandbox with one FROZEN, adjudicated session (test labels; one disagreement)."""
    w = F.World()
    s = w.session()
    la = {it["item_id"]: F.whole(it, f"PLAYER_{1 + k % 2}") for k, it in enumerate(s["items"])}
    lb = dict(la)
    last = s["items"][-1]
    lb[last["item_id"]] = F.whole(last, "PLAYER_3")
    F.locked(w, s, la, lb)
    w.svc.start_adjudication(w.admin, s["sid"])
    F.decide_all(w, s)
    w.svc.freeze(w.admin, s["sid"], "test-gt-1")
    return w, s


# ================================================================ dataset
def test_01_a_dataset_is_built_only_from_frozen_adjudicated_human_sessions():
    w, s = frozen_world()
    out = tempfile.mkdtemp(prefix="ds_")
    try:
        sess = DS.frozen_sessions(w.root)
        assert len(sess) == 1 and sess[0]["adjudicators"], sess
        vsha = sess[0]["video_sha256"]
        man = DS.build(w.root, w.registry, {vsha: "CALIBRATION"}, out, rights={}, consent={})
        assert man["status"] == "TEST_ONLY"                       # test principals
        assert man["sessions"][0]["authorization"]["authorized"] is False
        again = DS.build(w.root, w.registry, {vsha: "CALIBRATION"}, out, rights={},
                         consent={})
        assert again["fingerprint"] == man["fingerprint"]          # reproducible
        d = os.path.join(out, man["fingerprint"][:16])
        assert DS.load(d)["fingerprint"] == man["fingerprint"]
        recs = DS.records_of(man, sess[0]["session_id"])
        assert recs and all(r["provenance"]["reviewer_a"]["assignment_id"] for r in recs)
        raises(DS.DatasetError, DS.build, w.root, w.registry, {}, out, rights={}, consent={})
        # tampering with the frozen files is detected
        g = sess[0]["directory"]
        p = os.path.join(g, FZ.GT_JSON)
        doc = json.load(open(p, encoding="utf-8"))
        doc["records"][0]["semantic_identity"] = "PLAYER_9"
        json.dump(doc, open(p, "w", encoding="utf-8"))
        raises(DS.DatasetError, DS.records_of, man, sess[0]["session_id"])
    finally:
        shutil.rmtree(out, ignore_errors=True)
        w.close()


def test_02_model_labels_and_malformed_records_are_refused():
    old = json.load(open(os.path.join(ROOT, "outputs", "player_identity_benchmark",
                                      "ground_truth", "upload_acde4ff912.json"),
                         encoding="utf-8"))
    raises(DS.DatasetError, DS.refuse_model_labels, old)          # model-made benchmark labels
    raises(DS.DatasetError, DS.refuse_model_labels,
           {"schema": S.SCHEMA_VERSION, "annotator": "claude-opus-5-5"})

    def rec(i, sid, a, b, lab="PLAYER_1", prov=True):
        return {"identity_segment_id": i, "track_segment_id": sid, "track_id": 1,
                "frame_start": a, "frame_end": b, "semantic_identity": lab,
                "uncertainty": S.CONFIDENT, "video_sha256": "v",
                "provenance": {"basis": "AGREED", "reviewer_a": {"assignment_id": "a"},
                               "reviewer_b": {"assignment_id": "b"}} if prov else {}}
    good = {"video_sha256": "v", "record_count": 2,
            "records": [rec("s#I00", "s", 0, 9), rec("s#I01", "s", 10, 19, "UNKNOWN")]}
    assert DS.validate_records(good) == []
    for recs, why in (([rec("x", "s", 0, 9), rec("x", "s", 10, 19)], "duplicate"),
                      ([rec("a", "s", 0, 9), rec("b", "s", 5, 19)], "overlap"),
                      ([rec("a", "s", 0, 9), rec("b", "s", 12, 19)], "gap"),
                      ([rec("a", "s", 9, 0)], "empty"),
                      ([rec("a", "s", 0, 9, "P_MODEL_7")], "vocabulary"),
                      ([rec("a", "s", 0, 9, prov=False)], "provenance")):
        p = DS.validate_records({"video_sha256": "v", "record_count": len(recs),
                                 "records": recs})
        assert any(why in x for x in p), (why, p)
    p = DS.validate_records(good, [{"item_id": "i9", "track_segment_id": "missing"}])
    assert any("incomplete" in x for x in p)
    sess = {"roles": {S.PRIMARY_A: ["x"], S.PRIMARY_B: ["x"]}, "adjudicators": []}
    assert any("three different people" in x for x in DS.check_roles(sess, []))


def test_03_text_truth_needs_two_independent_annotators_and_an_adjudicator():
    reg = json.load(open(F.registry(os.path.join(tempfile.mkdtemp(), "r.json"))))

    def ann(who, role, nums):
        return {"schema": DS.TEXT_SCHEMA, "clip_id": "c", "video_sha256": "v",
                "annotator": who, "role": role, "annotation_version": "1",
                "status": "LOCKED",
                "observations": [{"obs_id": f"o{i}", "frame": i * 10, "track_id": 1,
                                  "crop_sha256": f"s{i}",
                                  "jersey_number": {"state": "READABLE" if n else "UNREADABLE",
                                                    "text": n},
                                  "printed_name": {"state": "NOT_PRESENT", "text": None},
                                  "conditions": {"blur": "none"}}
                                 for i, n in enumerate(nums)]}
    a = ann(F.A_ID, S.PRIMARY_A, ["7", "9", None])
    b = ann(F.B_ID, S.PRIMARY_B, ["07", "8", None])
    assert DS.validate_text(a, reg) == [] and DS.validate_text(b, reg) == []
    bad = copy.deepcopy(a)
    bad["observations"][0]["jersey_number"] = {"state": "READABLE", "text": None}
    bad["observations"][1]["obs_id"] = "o0"
    p = DS.validate_text(bad, reg)
    assert any("exactly when READABLE" in x for x in p) and any("duplicate" in x for x in p)
    assert DS.validate_text(dict(a, annotator=F.OUTSIDER_ID), reg)
    e = raises(DS.DatasetError, DS.merge_text, a, b)
    assert "unresolved" in str(e)                                   # 9 vs 8 needs a person
    adj = ann(F.C_ID, S.ADJUDICATOR, ["7", "9", None])
    t = DS.merge_text(a, b, adj)
    bases = [o["jersey_number"]["basis"] for o in t["observations"]]
    assert bases == ["AGREED", "ADJUDICATED", "AGREED"], bases      # 7 ~ 07 is agreement
    raises(DS.DatasetError, DS.merge_text, a, dict(b, annotator=F.A_ID))
    raises(DS.DatasetError, DS.merge_text, a, b, dict(adj, annotator=F.B_ID))


def test_04_authorization_is_recorded_apart_from_correctness():
    rights = {"rights_basis_values": ["SELF_RECORDED_OWN_EQUIPMENT"],
              "declarations": [{"video_sha256": "v", "rights_basis":
                                "SELF_RECORDED_OWN_EQUIPMENT", "player_consent_obtained": True}]}
    consent = {"declarations": [{"session_id": "fp1", "declaration_status": "COMPLETE"}]}
    a = DS.authorization("v", rights, consent, ["v"], {"v": "fp1"})
    assert a == {"rights_declared": True, "consent_complete": True,
                 "footage_use_confirmed": True, "authorized": True}
    assert DS.authorization("v", rights, consent, [], {"v": "fp1"})["authorized"] is False
    assert DS.authorization("v", rights, consent, ["v"])["consent_complete"] is False
    assert DS.authorization("w", rights, consent, ["w"], {"w": "fp1"})["rights_declared"] is False


# ================================================================ metrics
def test_05_identity_metrics_count_merges_splits_coverage_and_precision():
    recs = [{"track_id": 1, "frame_start": 0, "frame_end": 99, "semantic_identity": "PLAYER_1"},
            {"track_id": 2, "frame_start": 0, "frame_end": 99, "semantic_identity": "PLAYER_2"},
            {"track_id": 3, "frame_start": 0, "frame_end": 99, "semantic_identity": "UNKNOWN"}]
    L = HE.Labels(recs)
    obs = [(t, f) for t in (1, 2, 3) for f in range(100)]
    # P1 covers track 1 and the first 20 frames of track 2 (a merge); track 2's rest is P2
    assign = {1: lambda f: "P1", 2: lambda f: "P1" if f < 20 else "P2", 3: lambda f: "P3"}
    m = HE.identity_metrics(L, obs, lambda t, f: assign[t](f))
    assert m["labelled_person_observations"] == 200
    assert m["coverage"]["value"] == 1.0 and m["identities_on_unknown_or_non_player"] == 100
    assert m["precision_majority"]["k"] == 180 and m["precision_majority"]["n"] == 200
    assert [x["player_id"] for x in m["false_merges"]] == ["P1"]
    assert [x["person"] for x in m["false_splits"]] == ["PLAYER_2"]
    assert m["precision_majority"]["ci95"][0] < 0.9 < m["precision_majority"]["ci95"][1]
    none = HE.identity_metrics(L, obs, lambda t, f: None)
    assert none["coverage"]["value"] == 0.0 and none["precision_majority"]["value"] is None
    assert HE.wilson(0, 0) is None and HE.wilson(5, 5)[1] == 1.0


def test_06_crossing_cut_and_text_metrics_score_against_human_truth():
    recs = [{"track_id": 1, "frame_start": 0, "frame_end": 99, "semantic_identity": "PLAYER_1"},
            {"track_id": 1, "frame_start": 100, "frame_end": 199,
             "semantic_identity": "PLAYER_2"},
            {"track_id": 2, "frame_start": 0, "frame_end": 99, "semantic_identity": "PLAYER_2"},
            {"track_id": 2, "frame_start": 100, "frame_end": 199,
             "semantic_identity": "PLAYER_1"}]
    L = HE.Labels(recs)
    ev = {"event_id": "X1-2@95-104", "tracks": [1, 2], "frames": [95, 104]}
    assert HE.crossing_truth(L, ev) == HE.SWAP
    m = HE.crossing_metrics(L, [ev], lambda e: HE.CONTINUE)
    assert m["accuracy_of_decided"]["value"] == 0.0 and m["wrong_examples"] == ["X1-2@95-104"]
    assert HE.crossing_metrics(L, [ev], lambda e: None)["decided"]["value"] == 0.0
    c = HE.cut_link_metrics(L, [{"before": (1, 0, 99), "after": (2, 100, 199)}],
                            [((1, 0, 99), (2, 100, 199)), ((2, 0, 99), (1, 100, 199))])
    assert c["precision"]["value"] == 1.0 and c["coverage"]["k"] == 1 and \
        c["coverage"]["n"] == 2
    truth = [{"frame": 10, "track_id": 1, "printed_name": {"state": "READABLE", "text": "SHETTY"},
              "jersey_number": {"state": "UNREADABLE", "text": None}, "conditions": {}},
             {"frame": 20, "track_id": 1, "printed_name": {"state": "UNREADABLE", "text": None},
              "jersey_number": {"state": "READABLE", "text": "7"}, "conditions": {}}]
    reads = [{"cue": "player_name", "frame": 10, "track_id": 1, "state": "MEASURED",
              "value": "SHETTY", "quality": {"h": 220}},
             {"cue": "player_name", "frame": 20, "track_id": 1, "state": "MEASURED",
              "value": "NAVEEN", "quality": {"h": 120}},
             {"cue": "jersey_number", "frame": 20, "track_id": 1, "state": "MEASURED",
              "value": "07", "quality": {"h": 120}}]
    t = HE.text_metrics(truth, reads, "player_name",
                        {"h": lambda r, o: HE.bin_of(r["quality"]["h"], [150, 200], "px")})
    assert t["outcomes"] == {"EXACT": 1, "FALSE_READ": 1}
    assert t["false_read_rate_on_unreadable"]["value"] == 1.0
    assert t["strata"]["h=>=200px"] == {"EXACT": 1}
    n = HE.text_metrics(truth, reads, "jersey_number")
    assert n["outcomes"] == {"NORMALIZED": 1}


# ================================================================ protocol + end to end
def test_07_the_final_test_is_protected_by_the_protocol():
    hev = _hev()
    tmp = tempfile.mkdtemp(prefix="hev_")
    try:
        cfg, runs = os.path.join(tmp, "eval_config.json"), os.path.join(tmp, "runs.jsonl")
        man = {"status": "TEST_ONLY", "fingerprint": "f" * 64}
        e = raises(SystemExit, hev.check_protocol, man, "FINAL_TEST", cfg, runs, True)
        assert "never a final test" in str(e)
        human = dict(man, status="HUMAN_GROUND_TRUTH")
        e = raises(SystemExit, hev.check_protocol, human, "FINAL_TEST", cfg, runs)
        assert "freeze the evaluation configuration" in str(e)
        assert hev.cmd_freeze(cfg) == 0 and hev.cmd_freeze(cfg) == 2     # frozen once
        sha = hev.check_protocol(human, "FINAL_TEST", cfg, runs)
        hev.log_run({"split": "FINAL_TEST", "dataset": human["fingerprint"],
                     "config_sha256": "0" * 64, "at": "t"}, runs)
        e = raises(SystemExit, hev.check_protocol, human, "FINAL_TEST", cfg, runs)
        assert "never tuned" in str(e)
        open(cfg, "a").write(" ")
        e = raises(SystemExit, hev.check_protocol, human, "CALIBRATION", cfg, runs)
        assert "modified" in str(e) and sha
        raises(SystemExit, hev.check_protocol, man, "CALIBRATION", cfg, runs)  # TEST_ONLY
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_08_end_to_end_on_a_sandbox_dataset_with_the_real_resolvers():
    hev = _hev()
    w, s = frozen_world()
    tmp = tempfile.mkdtemp(prefix="hev_e2e_")
    try:
        vsha = DS.frozen_sessions(w.root)[0]["video_sha256"]
        man = DS.build(w.root, w.registry, {vsha: "CALIBRATION"}, os.path.join(tmp, "ds"),
                       rights={}, consent={})
        d = os.path.join(tmp, "ds", man["fingerprint"][:16])
        src = {"vid_doubles": {"jsonl": os.path.join(w.tmp, "doubles.jsonl"),
                               "video": os.path.join(w.tmp, "doubles.avi")}}
        sp = os.path.join(tmp, "sources.json")
        json.dump(src, open(sp, "w"))
        hev.OUT_DIR, hev.RUNS = tmp, os.path.join(tmp, "runs.jsonl")
        hev.CONFIG = os.path.join(tmp, "eval_config.json")
        args = type("A", (), dict(dataset=d, split="CALIBRATION", sources=sp, statements=None,
                                  cue_index_dir=None, allow_test_dataset=True))()
        assert hev.cmd_evaluate(args) == 0
        res = json.load(open(os.path.join(tmp, f"CALIBRATION_{man['fingerprint'][:16]}.json")))
        clip = res["clips"]["vid_doubles"]
        assert res["dataset_status"] == "TEST_ONLY"
        assert set(clip) >= {"legacy", "shadow", "assisted", "automatic", "authorization"}
        for mode in ("legacy", "shadow"):
            assert clip[mode]["labelled_person_observations"] > 0, clip[mode]
            assert "ci95" in clip[mode]["coverage"]
        assert clip["assisted"]["status"] == "NOT_EVALUATED"           # no real answers
        assert clip["automatic"]["status"] == "NOT_EVALUATED"
        assert clip["shadow"]["cues"]["status"] == "NOT_EVALUATED"
        assert not os.path.exists(hev.RUNS)                           # not a final run
        # a tampered source is not evaluated
        bad = dict(src, vid_doubles=dict(src["vid_doubles"],
                                         jsonl=os.path.join(w.tmp, "singles.jsonl")))
        json.dump(bad, open(sp, "w"))
        hev.cmd_evaluate(args)
        res = json.load(open(os.path.join(tmp, f"CALIBRATION_{man['fingerprint'][:16]}.json")))
        assert res["clips"]["vid_doubles"] == {"status": "SOURCE_NOT_VERIFIED"}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        w.close()


def test_09_provider_validation_runs_only_when_approved_and_never_claims_error_free():
    spec = importlib.util.spec_from_file_location(
        "ocrv", os.path.join(ROOT, "scripts", "hybrid_ocr_provider_validation.py"))
    V = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(V)
    why = V.preconditions("qwen3_vl_8b_ollama", None)
    assert any("approval" in w for w in why) and any("dataset" in w for w in why), why
    import cv2
    import hashlib
    import numpy as np

    def crop(v):
        ok, b = cv2.imencode(".jpg", np.full((80, 40, 3), v, np.uint8))
        return b.tobytes()

    class Fake:
        name, status = "fake", "APPROVED"

        def read_jpeg(self, jpeg):
            v = int(cv2.imdecode(np.frombuffer(jpeg, np.uint8), 1).mean())
            if v > 200:
                raise TimeoutError("scripted")
            return {"state": "MEASURED" if v > 50 else "NOT_DETECTED",
                    "name": "SHETTY" if v > 100 else "NAVEN" if v > 50 else None,
                    "number": None}

    def truth(j, state="READABLE", text="SHETTY", sha=None):
        return {"crop_sha256": sha or hashlib.sha256(j).hexdigest(),
                "printed_name": {"state": state, "text": text if state == "READABLE" else None},
                "jersey_number": {"state": "NOT_PRESENT", "text": None},
                "conditions": {"angle": "back"}}
    items = []
    for v, kw in ((150, {}), (80, {"text": "NAVEEN"}), (30, {}), (80, {"state": "UNREADABLE"}),
                  (230, {}), (150, {"sha": "0" * 64})):
        j = crop(v)
        items.append({"crop_jpeg": j, "truth": truth(j, **kw),
                      "crop": {"frame": v, "track_id": 1, "h": 80, "box_h": 220,
                               "sharpness": 100.0}})
    r = V.score(Fake(), items, {"name": "fake"})
    o = r["results"]["player_name"]["outcomes"]
    assert o == {"EXACT": 1, "MISREAD": 1, "ABSTAINED": 1, "FALSE_READ": 1,
                 "PROVIDER_ERROR": 1, "CROP_CHANGED": 1}, o
    assert r["failure_modes"] == {"PROVIDER_ERROR": 1, "CROP_CHANGED": 1}
    assert r["results"]["player_name"]["accuracy_when_read"]["n"] == 2
    one = V.score(Fake(), items[:1], {"name": "fake"})["results"]["player_name"]
    assert one["misread_rate_when_read"]["value"] == 0.0
    assert one["misread_upper95_if_none_seen"] == 1.0          # 0 of 1 says nothing
    assert "angle=back" in r["results"]["player_name"]["by_condition"]


if __name__ == "__main__":
    main(globals(), "hybrid_ground_truth_workflow")
