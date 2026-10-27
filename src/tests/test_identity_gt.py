"""
Identity ground truth - the brief's 30 mandatory tests (section 25), numbered as the brief
numbers them, plus 10 more (and test 43, added 2026-10-09).

Fixtures only (identity_gt_fixtures): a temporary store, a temporary registry of fake TEST
principals, synthetic tracker records that carry model identity fields on purpose, tiny generated
videos. Every "answer" is scripted test input, never a human label, and nothing is written to the
real store or the real registry.
"""
from __future__ import annotations

import copy
import json
import os
import random
import sqlite3
import sys
import threading

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import identity_gt_fixtures as F                                         # noqa: E402
from _runner import main                                                 # noqa: E402
from src.identity_gt import agreement as AG                              # noqa: E402
from src.identity_gt import auth as AU                                   # noqa: E402
from src.identity_gt import freeze as FZ                                 # noqa: E402
from src.identity_gt import manifest as MF                               # noqa: E402
from src.identity_gt import schema as S                                  # noqa: E402
from src.identity_gt import store as ST                                  # noqa: E402
from src.identity_gt.api import API                                      # noqa: E402

FORBIDDEN_KEY_PARTS = ("confidence", "player_id", "global_player", "stable_player", "reid",
                       "jersey", "ocr", "purity", "gallery", "prediction", "identity_state",
                       "v5", "v6", "score", "court_half", "is_player", "adjudicat")


def raises(exc, fn, *a, **k):
    try:
        fn(*a, **k)
    except exc as e:
        return e
    raise AssertionError(f"{fn.__name__} did not raise {exc.__name__}")


def _labels(s, a=("PLAYER_1", "PLAYER_2", "PLAYER_3", "PLAYER_4", "UNKNOWN")):
    return {it["item_id"]: F.whole(it, a[i % len(a)]) for i, it in enumerate(s["items"])}


def _freeze(w, s, version="test-gt-1"):
    w.svc.start_adjudication(w.admin, s["sid"])
    F.decide_all(w, s)
    return w.svc.freeze(w.admin, s["sid"], version)


# ===================================================================== 1-6 isolation
def test_01_isolation_a_cannot_read_b_labels():
    w = F.World()
    try:
        s = w.session()
        it = s["items"][0]
        seg = F.whole(it, "PLAYER_4")
        seg[0]["note"] = "B-SECRET-NOTE"
        w.svc.submit(s["b"], it["item_id"], seg)
        blob = F.primary_blob(w, s, s["a"])
        for secret in ("B-SECRET-NOTE", s["b_asg"], F.B_ID, s["b_token_id"]):
            assert secret not in blob, secret
        assert w.svc.work_items(s["a"])["answered"] == 0
        assert w.svc.my_submissions(s["a"]) == []
    finally:
        w.close()


def test_02_isolation_b_cannot_read_a_labels():
    w = F.World()
    try:
        s = w.session()
        it = s["items"][1]
        seg = F.whole(it, "OFF_COURT")
        seg[0]["note"] = "A-SECRET-NOTE"
        w.svc.submit(s["a"], it["item_id"], seg)
        blob = F.primary_blob(w, s, s["b"])
        for secret in ("A-SECRET-NOTE", s["a_asg"], F.A_ID, s["a_token_id"]):
            assert secret not in blob, secret
        assert w.svc.work_items(s["b"])["answered"] == 0
    finally:
        w.close()


def test_03_isolation_url_manipulation():
    w = F.World()
    try:
        s, s2 = w.session(), w.session("vid_singles")
        w.svc.submit(s["b"], s["items"][0]["item_id"], F.whole(s["items"][0], "PLAYER_2"))
        api = API(w.svc)
        for path in (f"/api/v1/assignments/{s['b_asg']}/submissions",
                     f"/api/v1/reviewers/{F.B_ID}/submissions",
                     f"/api/v1/sessions/{s2['sid']}/items",
                     "/api/v1/assignments/iga_doesnotexist/submissions"):
            st, _, body = F.api_call(api, "GET", path, s["a"])
            assert st == 403, (path, st, body)
            assert "PLAYER_2" not in json.dumps(body)
        st, _, body = F.api_call(api, "GET", f"/api/v1/assignments/{s['a_asg']}/submissions",
                                 s["a"])
        assert st == 200 and body["data"] == []
    finally:
        w.close()


def test_04_isolation_api_parameter_manipulation():
    w = F.World()
    try:
        s = w.session()
        it = s["items"][0]
        w.svc.submit(s["b"], it["item_id"], F.whole(it, "PLAYER_3"))
        before = w.svc.my_submissions(s["b"])
        api = API(w.svc)
        for q in (f"assignment_id={s['b_asg']}", f"reviewer_id={F.B_ID}", "role=PRIMARY_B",
                  f"session_id=igs_other"):
            st, _, body = F.api_call(api, "GET", "/api/v1/submissions", s["a"], query=q)
            assert st == 403 and body["error"] == "FORBIDDEN", (q, st, body)
        st, _, body = F.api_call(api, "POST", "/api/v1/submissions", s["a"], body={
            "item_id": it["item_id"], "identity_segments": F.whole(it, "PLAYER_1"),
            "reviewer_id": F.B_ID, "assignment_id": s["b_asg"]})
        assert st == 403, body
        assert w.svc.my_submissions(s["b"]) == before
        assert w.svc.my_submissions(s["a"]) == []
    finally:
        w.close()


def test_05_isolation_export_scoped_to_caller():
    w = F.World()
    try:
        s = w.session()
        a_it, b_it = s["items"][0], s["items"][1]
        w.svc.submit(s["a"], a_it["item_id"], F.whole(a_it, "PLAYER_1"))
        w.svc.submit(s["b"], b_it["item_id"], F.whole(b_it, "PLAYER_2"))
        ex = w.svc.export_mine(s["a"])
        assert ex["scope"] == "OWN_SUBMISSIONS_ONLY"
        assert {r["item_id"] for r in ex["rows"]} == {a_it["item_id"]}
        api = API(w.svc)
        for q in (f"reviewer_id={F.B_ID}", f"assignment_id={s['b_asg']}", "scope=all",
                  "include=reviewer_b"):
            st, _, _ = F.api_call(api, "GET", "/api/v1/export", s["a"], query=q)
            assert st in (400, 403), q
        st, _, _ = F.api_call(api, "GET", f"/api/v1/admin/sessions/{s['sid']}/export", s["a"])
        assert st == 403
        raises(S.Forbidden, w.svc.export_final, s["a"], s["sid"])
    finally:
        w.close()


def test_06_isolation_cache_never_crosses_reviewers():
    w = F.World()
    try:
        s = w.session()
        it = s["items"][0]
        w.svc.submit(s["a"], it["item_id"], F.whole(it, "PLAYER_1"))
        a_view = w.svc.work_items(s["a"])                        # cached for A
        b_view = w.svc.work_items(s["b"])                        # must not be A's entry
        assert a_view["answered"] == 1 and b_view["answered"] == 0
        scopes = {k[0] for k in w.svc.cache.keys()}
        assert len({sc[4] for sc in scopes}) == 2               # one scope per assignment
        # B naming A's assignment is refused, never served from A's cache entry
        raises(S.Forbidden, w.svc.work_items, s["b"], {"assignment_id": s["a_asg"]})
        # A's own entry is refreshed after A writes (version is part of the key)
        w.svc.submit(s["a"], s["items"][1]["item_id"], F.whole(s["items"][1], "PLAYER_2"))
        assert w.svc.work_items(s["a"])["answered"] == 2
        assert w.svc.work_items(s["b"])["answered"] == 0
    finally:
        w.close()


# ================================================================ 7-11 nothing from models
def _payload(w, s):
    with open(os.path.join(w.tmp, "vid_doubles_PRODBENCH_P3_resolution.json"), "w") as fh:
        json.dump({"track_map": [{"track_id": 1, "player_id": "V6P_PLAYER_9",
                                  "purity": {"purity_state": "PURITY_SUSPECT"}}]}, fh)
    for it in s["items"]:
        w.svc.submit(s["a"], it["item_id"], F.whole(it, "PLAYER_1"))
    blob = F.primary_blob(w, s, s["a"])
    keys = F.all_keys(json.loads(blob))
    return blob, keys


def _no_key(keys, *parts):
    bad = [k for k in keys if any(p in k.lower() for p in parts)]
    assert not bad, bad


def test_07_model_predictions_absent():
    w = F.World()
    try:
        s = w.session()
        blob, keys = _payload(w, s)
        assert "P_MODEL_7" not in blob
        _no_key(keys, "player_id", "global_player", "stable_player", "prediction", "is_player",
                "court_half", "identity_state")
    finally:
        w.close()


def test_08_model_confidence_absent():
    w = F.World()
    try:
        s = w.session()
        blob, keys = _payload(w, s)
        assert "0.9137" not in blob
        _no_key(keys, "confidence", "score")
    finally:
        w.close()


def test_09_reid_score_absent():
    w = F.World()
    try:
        s = w.session()
        blob, keys = _payload(w, s)
        assert "REID_SIM" not in blob
        _no_key(keys, "reid", "similarity", "embedding")
    finally:
        w.close()


def test_10_jersey_ocr_absent():
    w = F.World()
    try:
        s = w.session()
        blob, keys = _payload(w, s)
        assert "JERSEY_42" not in blob
        _no_key(keys, "jersey", "ocr")
    finally:
        w.close()


def test_11_v6_identity_absent():
    w = F.World()
    try:
        s = w.session()
        blob, keys = _payload(w, s)
        assert "V6P_PLAYER_9" not in blob and "PURITY_SUSPECT" not in blob
        _no_key(keys, "purity", "v5", "v6", "gallery", "track_map")
        from src.identity_gt import readiness as RD
        assert RD.audit_check()["checks"][-1]["passed"], "an identity module is imported"
    finally:
        w.close()


# =========================================================== 12-17 immutability, locks
def test_12_no_last_write_wins():
    w = F.World()
    try:
        s = w.session()
        it = s["items"][0]
        w.svc.submit(s["a"], it["item_id"], F.whole(it, "PLAYER_1"))
        w.svc.submit(s["b"], it["item_id"], F.whole(it, "PLAYER_2"))        # B saves after A
        assert w.svc.work_item(s["a"], it["item_id"])["my_answer"][0][
            "semantic_identity"] == "PLAYER_1"
        assert w.svc.work_item(s["b"], it["item_id"])["my_answer"][0][
            "semantic_identity"] == "PLAYER_2"
        F.locked(w, s, {it["item_id"]: F.whole(it, "PLAYER_1")},
                 {it["item_id"]: F.whole(it, "PLAYER_3")})
        w.svc.start_adjudication(w.admin, s["sid"])
        d = [x for x in w.svc.disagreements(s["c"])["disagreements"]
             if x["item_id"] == it["item_id"]][0]
        assert d["reviewer_a"]["label"] == "PLAYER_1" and d["reviewer_b"]["label"] == "PLAYER_3"
        with w.svc.store.read() as c:
            labels = {(r["assignment_id"], r["revision"], r["semantic_identity"])
                      for r in ST.rows(c.execute("SELECT * FROM submissions WHERE item_id=?",
                                                 (it["item_id"],)))}
        assert (s["a_asg"], 1, "PLAYER_1") in labels and (s["b_asg"], 1, "PLAYER_2") in labels
        assert (s["b_asg"], 2, "PLAYER_3") in labels                 # B's correction appended
    finally:
        w.close()


def test_13_submissions_immutable():
    w = F.World()
    try:
        s = w.session()
        it = s["items"][0]
        w.svc.submit(s["a"], it["item_id"], F.whole(it, "PLAYER_1"))
        w.svc.submit(s["a"], it["item_id"], F.whole(it, "PLAYER_2"))        # a correction
        hist = w.svc.work_item(s["a"], it["item_id"])["my_history"]
        assert [(h["revision"], h["semantic_identity"]) for h in hist] == [
            (1, "PLAYER_1"), (2, "PLAYER_2")]
        conn = w.svc.store._raw()
        try:
            for sql in ("UPDATE submissions SET semantic_identity='PLAYER_4'",
                        "DELETE FROM submissions",
                        "INSERT OR REPLACE INTO submissions SELECT * FROM submissions LIMIT 1"):
                raises(sqlite3.DatabaseError, conn.execute, sql)
            rows = ST.rows(conn.execute("SELECT * FROM submissions ORDER BY seq"))
        finally:
            conn.close()
        assert [r["semantic_identity"] for r in rows] == ["PLAYER_1", "PLAYER_2"]
        assert not ST.verify_chain(rows, s["a_asg"])
    finally:
        w.close()


def test_14_locked_review_immutable():
    w = F.World()
    try:
        s = w.session()
        F.answer_all(w.svc, s["a"], s["items"], {})
        w.svc.lock(s["a"], confirm=True)
        it = s["items"][0]
        raises(S.Conflict, w.svc.submit, s["a"], it["item_id"], F.whole(it, "PLAYER_1"))
        # and at the database level, behind the service's back
        conn = w.svc.store._raw()
        try:
            rec = dict(ST.rows(conn.execute("SELECT * FROM submissions WHERE assignment_id=? "
                                            "ORDER BY seq DESC LIMIT 1", (s["a_asg"],)))[0])
            rec.pop("seq")
            rec["submission_id"] = "igsub_forced"
            rec["submission_sha256"] = "f" * 64
            cols = ",".join(rec)
            raises(sqlite3.DatabaseError, conn.execute,
                   f"INSERT INTO submissions({cols}) VALUES ({','.join('?' * len(rec))})",
                   tuple(rec.values()))
        finally:
            conn.close()
    finally:
        w.close()


def test_15_reviewer_cannot_unlock():
    w = F.World()
    try:
        s = w.session()
        F.answer_all(w.svc, s["a"], s["items"], {})
        w.svc.lock(s["a"], confirm=True)
        raises(S.Conflict, w.svc.lock, s["a"], True)
        raises(S.Forbidden, w.svc.revoke_assignment, s["a"], s["a_asg"], "let me edit")
        raises(S.Forbidden, w.svc.invalidate, s["a"], s["sid"], "let me edit")
        conn = w.svc.store._raw()
        try:
            raises(sqlite3.DatabaseError, conn.execute,
                   "INSERT INTO assignment_events(assignment_id, event, at, by_reviewer) "
                   "VALUES (?, 'STARTED', 'x', 'x')", (s["a_asg"],))
        finally:
            conn.close()
        assert not any(n for n in dir(w.svc) if "unlock" in n.lower())
        assert w.svc.whoami(s["a"])["assignment"]["status"] == S.A_LOCKED
    finally:
        w.close()


def test_16_adjudicator_waits_for_both_locks():
    w = F.World()
    try:
        s = w.session()
        raises(S.Forbidden, w.svc.disagreements, s["c"])
        F.answer_all(w.svc, s["a"], s["items"], {})
        w.svc.lock(s["a"], confirm=True)
        raises(S.Forbidden, w.svc.disagreements, s["c"])
        raises(S.Conflict, w.svc.start_adjudication, w.admin, s["sid"])
        F.answer_all(w.svc, s["b"], s["items"], _labels(s))
        w.svc.lock(s["b"], confirm=True)
        raises(S.Forbidden, w.svc.disagreements, s["c"])          # locked, not yet opened
        assert w.svc.whoami(s["c"])["adjudication_available"] is False
        w.svc.start_adjudication(w.admin, s["sid"])
        assert w.svc.disagreements(s["c"])["total"] > 0
    finally:
        w.close()


def test_17_adjudication_leaves_originals_immutable():
    w = F.World()
    try:
        s = w.session()
        F.locked(w, s, _labels(s), _labels(s, ("PLAYER_2", "PLAYER_1", "OFF_COURT")))
        with w.svc.store.read() as c:
            before = ST.rows(c.execute("SELECT * FROM submissions ORDER BY seq"))
        w.svc.start_adjudication(w.admin, s["sid"])
        F.decide_all(w, s)
        F.decide_all(w, s, pick=lambda d: "UNKNOWN")          # nothing new: all decided
        d0 = w.svc.disagreements(s["c"])["disagreements"][0]
        w.svc.adjudicate(s["c"], d0["disagreement_id"], "TRANSITION", S.UNSURE, "revised")
        with w.svc.store.read() as c:
            after = ST.rows(c.execute("SELECT * FROM submissions ORDER BY seq"))
            adj = ST.rows(c.execute("SELECT * FROM adjudications WHERE disagreement_id=? "
                                    "ORDER BY seq", (d0["disagreement_id"],)))
        assert before == after
        assert [a["adjudication_version"] for a in adj] == [1, 2]
        fz = w.svc.freeze(w.admin, s["sid"], "gt-17")
        doc = w.svc.export_final(w.admin, s["sid"])["document"]
        ref = [r for r in doc["records"] if r["adjudication_reference"] == adj[-1][
            "adjudication_id"]]
        assert ref and ref[0]["semantic_identity"] == "TRANSITION"
        assert ref[0]["provenance"]["reviewer_a"]["submission_ids"]
        assert ref[0]["provenance"]["reviewer_b"]["submission_ids"]
        assert fz["status"] == S.FROZEN
    finally:
        w.close()


# =========================================================== 18-22 identity semantics
def test_18_transition_boundaries():
    w = F.World()
    try:
        s = w.session()
        it = s["items"][2]                                    # T0004.S000, frames 0-99
        a = F.split_at(it, 50, "PLAYER_3", "PLAYER_4", mid="TRANSITION", mid_len=5)
        b = F.split_at(it, 52, "PLAYER_3", "PLAYER_4")
        w.svc.submit(s["a"], it["item_id"], a)
        mine = w.svc.work_item(s["a"], it["item_id"])["my_answer"]
        assert [m["transition_boundary"] for m in mine] == [True, True, True]
        assert [m["semantic_identity"] for m in mine] == ["PLAYER_3", "TRANSITION", "PLAYER_4"]
        F.locked(w, s, {it["item_id"]: a}, {it["item_id"]: b})
        rep = w.svc.start_adjudication(w.admin, s["sid"])["report"]
        tb = rep["metrics"]["transition_boundary_agreement"]
        assert tb["agreement_count"] == tb["sample_count"]      # 52 is within 0.5 s of 50-54
        ds = [d for d in w.svc.disagreements(s["c"])["disagreements"]
              if d["item_id"] == it["item_id"]]
        assert ds and all(d["type"] == S.TEMPORAL_BOUNDARY_DISAGREEMENT for d in ds)
        F.decide_all(w, s)
        w.svc.freeze(w.admin, s["sid"], "gt-18")
        doc = w.svc.export_final(w.admin, s["sid"])["document"]
        recs = [r for r in doc["records"] if r["track_segment_id"] == it["track_segment_id"]]
        assert len({r["semantic_identity"] for r in recs}) == 2 and len(recs) >= 2
        assert recs[0]["frame_start"] == it["frame_start"] and \
            recs[-1]["frame_end"] == it["frame_end"]
        # the tracker segment itself is untouched: still one manifest item
        assert sum(1 for x in s["items"] if x["track_segment_id"] ==
                   it["track_segment_id"]) == 1
    finally:
        w.close()


def test_19_singles():
    w = F.World()
    try:
        s = w.session("vid_singles")
        it = s["items"][0]
        assert w.svc.work_items(s["a"])["vocabulary"] == ["PLAYER_1", "PLAYER_2", "UNKNOWN",
                                                          "OFF_COURT", "TRANSITION"]
        raises(S.ValidationError, w.svc.submit, s["a"], it["item_id"],
               F.whole(it, "PLAYER_3"))
        labels = {s["items"][0]["item_id"]: F.whole(s["items"][0], "PLAYER_1"),
                  s["items"][1]["item_id"]: F.whole(s["items"][1], "PLAYER_2")}
        F.locked(w, s, labels, labels)
        fz = _freeze(w, s, "gt-19")
        doc = w.svc.export_final(w.admin, s["sid"])["document"]
        assert {r["semantic_identity"] for r in doc["records"]} == {"PLAYER_1", "PLAYER_2"}
        assert all(r["provenance"]["basis"] == S.AGREED for r in doc["records"])
        assert fz["records"] == 2
    finally:
        w.close()


def test_20_doubles():
    w = F.World()
    try:
        s = w.session()
        items = s["items"]
        a = {items[0]["item_id"]: F.whole(items[0], "PLAYER_3"),
             items[1]["item_id"]: F.whole(items[1], "PLAYER_1"),
             items[2]["item_id"]: F.whole(items[2], "PLAYER_4"),
             items[3]["item_id"]: F.whole(items[3], "PLAYER_2"),
             items[4]["item_id"]: F.whole(items[4], "PLAYER_4")}
        F.locked(w, s, a, a)
        _freeze(w, s, "gt-20")
        doc = w.svc.export_final(w.admin, s["sid"])["document"]
        assert {r["semantic_identity"] for r in doc["records"]} == {
            "PLAYER_1", "PLAYER_2", "PLAYER_3", "PLAYER_4"}
        # renumbered by first appearance: the earliest segment's person is PLAYER_1
        first = sorted(doc["records"], key=lambda r: (r["frame_start"], r["track_segment_id"]))
        assert first[0]["semantic_identity"] == "PLAYER_1"
        assert first[0]["provenance"]["label_before_renumbering"] == "PLAYER_3"
    finally:
        w.close()


def test_21_unknown():
    w = F.World()
    try:
        s = w.session()
        lab = {it["item_id"]: F.whole(it, "UNKNOWN", S.UNSURE) for it in s["items"]}
        F.locked(w, s, lab, {it["item_id"]: F.whole(it, "UNKNOWN") for it in s["items"]})
        _freeze(w, s, "gt-21")
        doc = w.svc.export_final(w.admin, s["sid"])["document"]
        assert {r["semantic_identity"] for r in doc["records"]} == {"UNKNOWN"}
        assert {r["uncertainty"] for r in doc["records"]} == {S.UNSURE}   # either unsure
    finally:
        w.close()


def test_22_off_court():
    w = F.World()
    try:
        s = w.session()
        it = s["items"][0]
        w.svc.submit(s["a"], it["item_id"], F.whole(it, "OFF_COURT"))
        assert w.svc.work_item(s["a"], it["item_id"])["my_answer"][0]["off_court"] is True
        F.locked(w, s, {it["item_id"]: F.whole(it, "OFF_COURT")},
                 {it["item_id"]: F.whole(it, "PLAYER_1")})
        w.svc.start_adjudication(w.admin, s["sid"])
        d = [x for x in w.svc.disagreements(s["c"])["disagreements"]
             if x["item_id"] == it["item_id"]][0]
        assert d["type"] == S.OFF_COURT_VS_PLAYER
        w.svc.adjudicate(s["c"], d["disagreement_id"], "OFF_COURT", S.CONFIDENT, "umpire")
        F.decide_all(w, s)
        w.svc.freeze(w.admin, s["sid"], "gt-22")
        doc = w.svc.export_final(w.admin, s["sid"])["document"]
        r = [x for x in doc["records"] if x["track_segment_id"] == it["track_segment_id"]][0]
        assert r["semantic_identity"] == "OFF_COURT" and r["off_court"] is True
    finally:
        w.close()


# ================================================================== 23-27 determinism
def test_23_representative_frames_deterministic():
    w = F.World()
    try:
        again = MF.build_manifest(
            "test-bench-1", "test-data-1",
            [{"video_id": v["video_id"],
              "perception_jsonl": os.path.join(w.tmp, v["video_id"].split("_")[1] + ".jsonl"),
              "video_path": v["video_path"], "player_label_count": v["player_label_count"],
              "player_label_basis": v["player_label_basis"]} for v in w.manifest["videos"]],
            decode=True, created_at="2026-01-01T00:00:00+00:00", purpose="TEST")
        assert MF.manifest_sha256(again) == MF.manifest_sha256(w.manifest)
        for v in w.manifest["videos"]:
            for it in v["items"]:
                for r in it["representative_frames"]:
                    assert set(r) >= {"frame", "timestamp_s", "image_sha256", "reasons"}
                    assert r["image_sha256"] and r["reasons"]
        p = dict(MF.BUILD_DEFAULTS)
        obs = [{"frame": f, "bbox": [10, 10, 10 + f % 7, 40], "back": f == 33}
               for f in range(20, 80)]
        one = MF.representative_frames(obs, 30.0, (160, 120), 18, p)
        two = MF.representative_frames(list(obs), 30.0, (160, 120), 18, p)
        assert one == two
        reasons = {x for r in one for x in r["reasons"]}
        assert {"BEGINNING", "MIDDLE", "END", "HIGH_QUALITY", "JERSEY_VISIBLE",
                "POST_CUT"} <= reasons
        assert [r["frame"] for r in one if "JERSEY_VISIBLE" in r["reasons"]] == [33]
        post = [r for r in w.manifest["videos"][0]["items"] if r["starts_after_cut"]]
        assert post and all(any("POST_CUT" in x["reasons"] for x in r["representative_frames"])
                            for r in post)
    finally:
        w.close()


def _gt_inputs(w, s):
    with w.svc.store.read() as c:
        session = w.svc._session_row(c, s["sid"])
        subs = ST.locked_session_submissions(c, s["sid"])
        ds = [json.loads(r["record_json"]) for r in ST.rows(c.execute(
            "SELECT * FROM disagreements WHERE session_id=? ORDER BY ordinal", (s["sid"],)))]
        adj = ST.latest_adjudications(ST.rows(c.execute("SELECT * FROM adjudications")))
    a = ST.latest_revisions([r for r in subs if r["assignment_id"] == s["a_asg"]])
    b = ST.latest_revisions([r for r in subs if r["assignment_id"] == s["b_asg"]])
    video = MF.video_entry(w.manifest, session["video_id"])
    return session, video, a, b, ds, adj


def test_24_final_ordering_deterministic():
    w = F.World()
    try:
        s = w.session()
        F.locked(w, s, _labels(s), _labels(s, ("PLAYER_2", "PLAYER_1", "UNKNOWN")))
        _freeze(w, s, "gt-24")
        session, video, a, b, ds, adj = _gt_inputs(w, s)
        base, _ = FZ.build_ground_truth(session, video, a, b, ds, adj, "gt-24",
                                        s["a_asg"], s["b_asg"])
        rng = random.Random(7)
        for _ in range(5):
            ds2 = copy.deepcopy(ds)
            rng.shuffle(ds2)
            v2 = copy.deepcopy(video)
            a2 = dict(rng.sample(list(a.items()), len(a)))
            doc, _ = FZ.build_ground_truth(session, v2, a2, b, ds2, adj, "gt-24",
                                           s["a_asg"], s["b_asg"])
            assert S.canonical_json(doc) == S.canonical_json(base)
        keys = [tuple(r[k] for k in S.GT_ORDERING) for r in base["records"]]
        assert keys == sorted(keys) and FZ.is_ordered(base["records"])
    finally:
        w.close()


def test_25_sha256_deterministic():
    w = F.World()
    try:
        s = w.session()
        F.locked(w, s, _labels(s), _labels(s))
        fz = _freeze(w, s, "gt-25")
        gt = os.path.join(fz["directory"], FZ.GT_JSON)
        assert S.sha256_file(gt) == fz["ground_truth_hash"]
        doc = json.load(open(gt, encoding="utf-8"))
        shuffled = json.loads(json.dumps(doc, sort_keys=False))
        shuffled = dict(reversed(list(shuffled.items())))
        assert FZ.ground_truth_hash(shuffled) == fz["ground_truth_hash"]
        sums = open(os.path.join(fz["directory"], FZ.SUMS), encoding="utf-8").read()
        assert fz["ground_truth_hash"] in sums
    finally:
        w.close()


def test_26_repeated_freeze_same_hash():
    w = F.World()
    try:
        s = w.session()
        F.locked(w, s, _labels(s), _labels(s, ("PLAYER_1", "UNKNOWN")))
        fz = _freeze(w, s, "gt-26")
        mtimes = {n: os.stat(os.path.join(fz["directory"], n)).st_mtime_ns
                  for n in os.listdir(fz["directory"])}
        again = w.svc.freeze(w.admin, s["sid"], "gt-26")
        assert again["status"] == "ALREADY_FROZEN" and again["reproduced"]
        assert again["recomputed_hash"] == fz["ground_truth_hash"]
        assert mtimes == {n: os.stat(os.path.join(fz["directory"], n)).st_mtime_ns
                          for n in os.listdir(fz["directory"])}
        v = w.svc.verify(w.admin, s["sid"])
        assert v["reproduced"] and v["ordered"] and not v["file_problems"]
        raises(S.Conflict, w.svc.freeze, w.admin, s["sid"], "gt-26-other")
    finally:
        w.close()


def test_27_changed_annotation_changes_hash():
    w = F.World()
    try:
        s = w.session()
        F.locked(w, s, _labels(s), _labels(s))
        fz = _freeze(w, s, "gt-27")
        session, video, a, b, ds, adj = _gt_inputs(w, s)
        same, _ = FZ.build_ground_truth(session, video, a, b, ds, adj, "gt-27",
                                        s["a_asg"], s["b_asg"])
        assert FZ.ground_truth_hash(same) == fz["ground_truth_hash"]
        a2, b2 = copy.deepcopy(a), copy.deepcopy(b)
        k = sorted(a2)[0]
        for r in a2[k] + b2[k]:
            r["semantic_identity"] = "OFF_COURT"
        changed, _ = FZ.build_ground_truth(session, video, a2, b2, ds, adj, "gt-27",
                                           s["a_asg"], s["b_asg"])
        assert FZ.ground_truth_hash(changed) != fz["ground_truth_hash"]
        c2 = copy.deepcopy(b)
        c2[k][0]["uncertainty"] = S.UNSURE
        unc, _ = FZ.build_ground_truth(session, video, a, c2, ds, adj, "gt-27",
                                       s["a_asg"], s["b_asg"])
        assert FZ.ground_truth_hash(unc) != fz["ground_truth_hash"]
    finally:
        w.close()


# ======================================================== 28-30 exports, sessions, states
def test_28_unauthorized_export_blocked():
    w = F.World()
    try:
        s = w.session()
        F.locked(w, s, _labels(s), _labels(s))
        w.svc.start_adjudication(w.admin, s["sid"])
        raises(S.Conflict, w.svc.export_final, w.admin, s["sid"])        # not frozen yet
        F.decide_all(w, s)
        w.svc.freeze(w.admin, s["sid"], "gt-28")
        for tok, exc in ((s["a"], S.Forbidden), (s["b"], S.Forbidden), (s["c"], S.Forbidden),
                         (None, S.AuthError), ("igt_" + "0" * 16 + "." + "x" * 43, S.AuthError)):
            raises(exc, w.svc.export_final, tok, s["sid"])
        w.svc.revoke_token(w.admin, s["a_token_id"], "test")
        raises(S.AuthError, w.svc.export_mine, s["a"])
        assert w.svc.export_final(w.admin, s["sid"])["document"]["record_count"] > 0
        api = API(w.svc)
        st, _, _ = F.api_call(api, "GET", f"/api/v1/admin/sessions/{s['sid']}/export", s["b"])
        assert st == 403
    finally:
        w.close()


def test_29_cross_session_isolation():
    w = F.World()
    try:
        s1, s2 = w.session(), w.session("vid_singles")
        other = s2["items"][0]
        raises(S.NotFound, w.svc.work_item, s1["a"], other["item_id"])
        raises(S.NotFound, w.svc.submit, s1["a"], other["item_id"], F.whole(other, "PLAYER_1"))
        raises(S.NotFound, w.svc.frame_image, s1["a"], other["item_id"], other["frame_start"])
        raises(S.Forbidden, w.svc.work_items, s1["a"], {"session_id": s2["sid"]})
        w.svc.submit(s2["a"], other["item_id"], F.whole(other, "PLAYER_2"))
        assert w.svc.my_submissions(s1["a"]) == []                 # same person, other session
        assert {r["item_id"] for r in w.svc.my_submissions(s2["a"])} == {other["item_id"]}
    finally:
        w.close()


def test_30_session_transitions_validated():
    for cur, target in ((S.CREATED, S.REVIEWING), (S.ASSIGNED, S.ADJUDICATION),
                        (S.REVIEWING, S.FROZEN), (S.FROZEN, S.ADJUDICATION),
                        (S.INVALIDATED, S.CREATED), (None, S.REVIEWING)):
        raises(S.InvalidTransition, S.check_session_transition, cur, target)
    raises(S.InvalidTransition, S.check_assignment_transition, S.A_LOCKED, S.A_STARTED)
    w = F.World()
    try:
        s = w.session()
        raises(S.Conflict, w.svc.freeze, w.admin, s["sid"], "gt-30")
        raises(S.Conflict, w.svc.start_adjudication, w.admin, s["sid"])
        conn = w.svc.store._raw()
        try:
            raises(sqlite3.DatabaseError, conn.execute,
                   "INSERT INTO session_events(session_id, from_status, to_status, at, "
                   "by_reviewer) VALUES (?, 'ADJUDICATION', 'FROZEN', 'x', 'x')", (s["sid"],))
        finally:
            conn.close()
        w.svc.invalidate(w.admin, s["sid"], "test")
        raises(S.Forbidden, w.svc.work_items, s["a"])
        raises(S.InvalidTransition, w.svc.invalidate, w.admin, s["sid"], "again")
        st = w.svc.session(w.admin, s["sid"])
        assert st["status"] == S.INVALIDATED and st["invalidation_reason"] == "test"
        assert [e["to_status"] for e in st["events"]] == [S.CREATED, S.ASSIGNED,
                                                          S.INVALIDATED]
    finally:
        w.close()


# ======================================================================== extras
def test_31_manifest_blind_and_predicted_boxes_dropped():
    w = F.World()
    try:
        text = json.dumps(w.manifest)
        for s in F.MODEL_STRINGS:
            assert s not in text, s
        keys = F.all_keys(w.manifest)
        assert not keys & MF.FORBIDDEN_KEYS, keys & MF.FORBIDDEN_KEYS
        # (JERSEY_VISIBLE is a frame-selection ROLE name, brief section 7 - not an OCR value)
        _no_key(keys, "global_player", "stable_player", "is_player", "court_half",
                "identity_state", "reid", "ocr")
        v = MF.video_entry(w.manifest, "vid_doubles")
        assert v["excluded_short_segments"]["segments"] == 1          # track 5: 11 boxes
        for it in v["items"]:                                         # predicted boxes dropped
            assert it["observation_count"] == 100
        bad = copy.deepcopy(w.manifest)
        bad["videos"][0]["items"][0]["player_id"] = "P1"
        raises(S.IntegrityError, MF.assert_blind, bad)
    finally:
        w.close()


def test_32_agreement_kappa_validity():
    k = AG.cohen_kappa([("A", "A")] * 5)
    assert k["status"] == "NOT_COMPUTED" and "minimum" in k["reason"]
    k = AG.cohen_kappa([("A", "A")] * 25)
    assert k["status"] == "NOT_COMPUTED" and "one category" in k["reason"]
    pairs = [("A", "A")] * 15 + [("B", "B")] * 10 + [("A", "B")] * 5
    k = AG.cohen_kappa(pairs)
    po, pe = 25 / 30, (20 / 30) * (15 / 30) + (10 / 30) * (15 / 30)
    assert k["status"] == "COMPUTED" and abs(k["kappa"] - (po - pe) / (1 - pe)) < 1e-6
    assert AG.label_mapping({("PLAYER_1", "PLAYER_2"): 9, ("PLAYER_2", "PLAYER_1"): 8,
                             ("PLAYER_1", "PLAYER_1"): 1}) == {"PLAYER_2": "PLAYER_1",
                                                               "PLAYER_1": "PLAYER_2"}


def test_33_disagreement_taxonomy():
    c = AG.classify
    assert c("PLAYER_1", "PLAYER_2", "PLAYER_1", False, False) == S.SAME_PERSON_DIFFERENT_LABEL
    assert c("PLAYER_1", "PLAYER_2", "PLAYER_3", False, False) == S.DIFFERENT_PERSON
    assert c("UNKNOWN", "PLAYER_2", "PLAYER_2", False, False) == S.UNKNOWN_VS_PLAYER
    assert c("PLAYER_1", "OFF_COURT", "OFF_COURT", False, False) == S.OFF_COURT_VS_PLAYER
    assert c("TRANSITION", "PLAYER_2", "PLAYER_2", True, False) == \
        S.TRANSITION_BOUNDARY_DISAGREEMENT
    assert c("TRANSITION", "PLAYER_2", "PLAYER_2", True, True) == \
        S.TEMPORAL_BOUNDARY_DISAGREEMENT
    assert c("UNKNOWN", "OFF_COURT", "OFF_COURT", False, False) == S.INSUFFICIENT_EVIDENCE
    assert c("OFF_COURT", "TRANSITION", "TRANSITION", False, False) == S.OTHER
    assert len(S.DISAGREEMENT_TYPES) == 8


def test_34_more_than_four_players():
    assert len(S.player_labels(8)) == 8 and S.player_labels(32)[-1] == "PLAYER_32"
    raises(S.ValidationError, S.player_labels, 33)
    segs = S.validate_identity_segments(
        [{"frame_start": 0, "frame_end": 9, "semantic_identity": "PLAYER_7",
          "uncertainty": S.CONFIDENT}], 0, 9, 8)
    assert segs[0]["semantic_identity"] == "PLAYER_7"
    raises(S.ValidationError, S.validate_identity_segments,
           [{"frame_start": 0, "frame_end": 9, "semantic_identity": "PLAYER_9",
             "uncertainty": S.CONFIDENT}], 0, 9, 8)


def test_35_lock_requires_every_item_answered():
    w = F.World()
    try:
        s = w.session()
        raises(S.Conflict, w.svc.lock, s["a"], True)                     # nothing answered
        w.svc.submit(s["a"], s["items"][0]["item_id"], F.whole(s["items"][0], "PLAYER_1"))
        raises(S.Conflict, w.svc.lock, s["a"], True)
        raises(S.ValidationError, w.svc.lock, s["a"], False)             # must confirm
        F.answer_all(w.svc, s["a"], s["items"][1:], {})
        assert w.svc.lock(s["a"], confirm=True)["status"] == S.A_LOCKED
    finally:
        w.close()


def test_36_adjudicator_must_be_third_person():
    w = F.World()
    try:
        # E holds BOTH scopes, so only the three-people rule can refuse them
        sid = w.svc.create_session(w.admin, w.manifest_id, "vid_doubles")["session_id"]
        w.svc.assign(w.admin, sid, F.E_ID, S.PRIMARY_A)
        w.svc.assign(w.admin, sid, F.B_ID, S.PRIMARY_B)
        raises(S.Conflict, w.svc.assign, w.admin, sid, F.E_ID, S.ADJUDICATOR)
        raises(S.Conflict, w.svc.assign, w.admin, sid, F.B_ID, S.PRIMARY_A)
        raises(S.Conflict, w.svc.assign, w.admin, sid, F.D_ID, S.PRIMARY_A)     # taken
        s = w.session(adjudicator=False)
        F.locked(w, s, _labels(s), _labels(s))
        raises(S.Conflict, w.svc.start_adjudication, w.admin, s["sid"])   # no adjudicator
    finally:
        w.close()


def test_37_registry_scope_required():
    w = F.World()
    try:
        s = w.session(adjudicator=False)
        for rid in (F.OUTSIDER_ID, F.INACTIVE_ID, "nobody@example.invalid"):
            raises(S.Forbidden, w.svc.assign, w.admin, s["sid"], rid, S.ADJUDICATOR)
        raises(S.Forbidden, w.svc.assign, w.admin, s["sid"], F.C_ID, S.PRIMARY_A)  # wrong scope
        raises(S.Forbidden, w.svc.issue_admin_token, F.A_ID, "test")
        assert "player_identity_gt_admin" == S.ROLE_SCOPE[S.ADMIN]
    finally:
        w.close()


def test_38_frame_hash_verified_and_range_enforced():
    w = F.World()
    try:
        s = w.session()
        it = s["items"][3]
        for r in it["representative_frames"]:
            f = w.svc.frame_image(s["a"], it["item_id"], r["frame"], "crop")
            assert f["matches_manifest"] is True and f["png"][:4] == b"\x89PNG"
        raises(S.ValidationError, w.svc.frame_image, s["a"], it["item_id"], 10)  # out of range
        raises(S.Forbidden, w.svc.frame_image, s["c"], it["item_id"], it["frame_start"])
    finally:
        w.close()


def test_39_segments_must_partition():
    v = S.validate_identity_segments
    ok = [{"frame_start": 0, "frame_end": 4, "semantic_identity": "PLAYER_1",
           "uncertainty": S.CONFIDENT},
          {"frame_start": 5, "frame_end": 9, "semantic_identity": "PLAYER_2",
           "uncertainty": S.UNSURE}]
    assert [s["transition_boundary"] for s in v(ok, 0, 9, 4)] == [True, True]
    for bad in ([dict(ok[0]), dict(ok[1], frame_start=6)],                    # gap
                [dict(ok[0]), dict(ok[1], frame_start=4)],                    # overlap
                [dict(ok[0], frame_start=1), ok[1]],                          # late start
                [ok[0], dict(ok[1], frame_end=8)],                            # early end
                [dict(ok[0], off_court=True), ok[1]],                         # client flag
                [dict(ok[0], semantic_identity="Player 1"), ok[1]],
                [dict(ok[0], uncertainty="MAYBE"), ok[1]], []):
        raises(S.ValidationError, v, bad, 0, 9, 4)


def test_40_freeze_requires_every_disagreement_decided():
    w = F.World()
    try:
        s = w.session()
        F.locked(w, s, _labels(s), _labels(s, ("PLAYER_2", "UNKNOWN")))
        w.svc.start_adjudication(w.admin, s["sid"])
        raises(S.Conflict, w.svc.freeze, w.admin, s["sid"], "gt-40")
        ds = w.svc.disagreements(s["c"])["disagreements"]
        w.svc.adjudicate(s["c"], ds[0]["disagreement_id"], "UNKNOWN", S.UNSURE, "one only")
        if len(ds) > 1:
            raises(S.Conflict, w.svc.freeze, w.admin, s["sid"], "gt-40")
        F.decide_all(w, s)
        assert w.svc.freeze(w.admin, s["sid"], "gt-40")["status"] == S.FROZEN
        raises(S.Conflict, w.svc.adjudicate, s["c"], ds[0]["disagreement_id"], "UNKNOWN",
               S.UNSURE, "after freeze")
    finally:
        w.close()


def test_41_pixel_cuts_split_segments_when_perception_has_none():
    """The stored shot ids can be constant over a whole compilation; the manifest must still
    split a tracker id that survives a camera cut."""
    w = F.World()
    try:
        vid = F.write_video(os.path.join(w.tmp, "cut_only_in_pixels.avi"), 160, cut=80)
        per = F.perception(os.path.join(w.tmp, "nocut.jsonl"), "vid_nocut", 160,
                           {7: (0, 159, 40)}, cut=None)
        spec = {"video_id": "vid_nocut", "perception_jsonl": per, "video_path": vid,
                "player_label_count": 4}
        m = MF.build_manifest("t41", "t41", [spec], created_at="2026-01-01T00:00:00+00:00")
        v = m["videos"][0]
        assert v["camera_cuts_from"]["perception_shot_ids"] == []
        assert v["camera_cuts_from"]["pixel_thumbnail_spikes"] == [80]
        assert [(i["frame_start"], i["frame_end"]) for i in v["items"]] == [(0, 79), (80, 159)]
        post = v["items"][1]
        assert post["starts_after_cut"] and post["cut_frame"] == 80
        assert any("POST_CUT" in r["reasons"] for r in post["representative_frames"])
        off = MF.build_manifest("t41b", "t41", [spec], params={"pixel_cuts": False},
                                created_at="2026-01-01T00:00:00+00:00")
        assert len(off["videos"][0]["items"]) == 1                # what v1 manifests did
    finally:
        w.close()


def test_42_split_leakage_rules():
    from src.identity_gt import split as SP
    w = F.World()
    try:
        v1 = F.write_video(os.path.join(w.tmp, "src1.avi"), 20)
        v2 = F.write_video(os.path.join(w.tmp, "src2.avi"), 21)
        exposure = {"dev_a": {"role": "DEVELOPMENT", "exposure": SP.TUNED_ON},
                    "fin_a": {"role": "FINAL_TEST", "exposure": SP.UNTOUCHED},
                    "fin_b": {"role": "FINAL_TEST", "exposure": SP.UNTOUCHED},
                    "seen": {"role": "VALIDATION", "exposure": SP.SELECTED_ON}}
        clips = [{"clip": "dev_a", "split": SP.DEVELOPMENT, "source_video": v1},
                 {"clip": "fin_a", "split": SP.FINAL_EVALUATION, "source_video": v1}]
        doc = SP.build_split("s1", "b", clips, exposure, registry_path=w.registry)
        assert doc["status"] == SP.LEAKAGE_RISK and doc["findings"][0]["rule"] == "L1"
        raises(S.Conflict, SP.freeze_split, doc, w.root)
        # a declaration by someone not in the registry counts for nothing
        bad = {c: {"match_group": c, "player_group": [c], "declared_by": "x@nowhere"}
               for c in ("dev_a", "fin_a")}
        assert SP.build_split("s1", "b", clips, exposure, bad,
                              registry_path=w.registry)["status"] == SP.LEAKAGE_RISK
        # declared by a registered reviewer: disjoint clears it, shared players is LEAKAGE
        ok = {"dev_a": {"match_group": "m1", "player_group": ["p1", "p2"],
                        "declared_by": F.D_ID},
              "fin_a": {"match_group": "m2", "player_group": ["p3", "p4"],
                        "declared_by": F.D_ID}}
        clean = SP.build_split("s1", "b", clips, exposure, ok, registry_path=w.registry)
        assert clean["status"] == SP.CLEAN, clean["findings"]
        assert SP.freeze_split(clean, w.root)["status"] == "FROZEN"
        assert SP.freeze_split(clean, w.root)["status"] == "ALREADY_FROZEN_IDENTICAL"
        assert SP.frozen_splits(w.root)[0]["intact"]
        shared = copy.deepcopy(ok)
        shared["fin_a"]["player_group"] = ["p2", "p9"]
        assert SP.build_split("s2", "b", clips, exposure, shared,
                              registry_path=w.registry)["status"] == SP.LEAKAGE
        # an exposed final clip is LEAKAGE whatever is declared
        seen = [{"clip": "dev_a", "split": SP.DEVELOPMENT, "source_video": v1},
                {"clip": "seen", "split": SP.FINAL_EVALUATION, "source_video": v2}]
        d = SP.build_split("s3", "b", seen, exposure, registry_path=w.registry)
        assert d["status"] == SP.LEAKAGE and d["findings"][0]["rule"] == "L2"
        # different source videos, untouched final: clean without any declaration
        sep = [{"clip": "dev_a", "split": SP.DEVELOPMENT, "source_video": v1},
               {"clip": "fin_b", "split": SP.FINAL_EVALUATION, "source_video": v2}]
        assert SP.build_split("s4", "b", sep, exposure,
                              registry_path=w.registry)["status"] == SP.CLEAN
    finally:
        w.close()


def test_43_admin_and_reviewers_are_four_different_people():
    """Added 2026-10-09 (hybrid identity GT team workflow): nobody holding the admin scope
    may annotate or adjudicate, and nobody reviewing an unfinished session may receive an
    admin token. Test principals only."""
    w = F.World()
    try:
        doc = json.load(open(w.registry, encoding="utf-8"))
        both = "test.admin.annotator@example.invalid"
        later = "test.reviewer.then.admin@example.invalid"
        doc["reviewers"] += [
            {"reviewer_id": both, "display_name": "TEST FIXTURE ADMIN+ANNOTATOR",
             "status": "ACTIVE", "role": "BADMINTON_DOMAIN_REVIEWER",
             "scope": ["player_identity_gt_admin", "player_identity_annotation",
                       "player_identity_adjudication"],
             "_fixture": "TEST PRINCIPAL - not a person"},
            {"reviewer_id": later, "display_name": "TEST FIXTURE REVIEWER THEN ADMIN",
             "status": "ACTIVE", "role": "BADMINTON_DOMAIN_REVIEWER",
             "scope": ["player_identity_annotation", "player_identity_gt_admin"],
             "_fixture": "TEST PRINCIPAL - not a person"}]
        with open(w.registry, "w", encoding="utf-8") as fh:
            json.dump(doc, fh)
        sid = w.svc.create_session(w.admin, w.manifest_id, "vid_doubles")["session_id"]
        for role in (S.PRIMARY_A, S.PRIMARY_B, S.ADJUDICATOR):
            e = raises(S.Conflict, w.svc.assign, w.admin, sid, both, role)
            assert "four different people" in str(e)
        # an admin token for someone already reviewing an unfinished session is refused...
        doc["reviewers"][-1]["scope"] = ["player_identity_annotation"]
        with open(w.registry, "w", encoding="utf-8") as fh:
            json.dump(doc, fh)
        a = w.svc.assign(w.admin, sid, later, S.PRIMARY_A)
        doc["reviewers"][-1]["scope"] = ["player_identity_annotation",
                                         "player_identity_gt_admin"]
        with open(w.registry, "w", encoding="utf-8") as fh:
            json.dump(doc, fh)
        e = raises(S.Conflict, w.svc.issue_admin_token, later, "test")
        assert "four different people" in str(e)
        # ...and allowed once that assignment is revoked (the role is no longer held)
        w.svc.revoke_assignment(w.admin, a["assignment_id"], "test: handing over")
        assert w.svc.issue_admin_token(later, "test")["token"]
        # the usual team is unaffected
        s = w.session()
        assert s["a"] and s["b"] and s["c"]
    finally:
        w.close()


if __name__ == "__main__":
    main(globals(), "identity_gt")
