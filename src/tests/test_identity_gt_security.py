"""
Identity ground truth - security (brief section 26). The goal is SERVER-SIDE blindness: every
attack here goes around the UI, straight at the service, the JSON API, the cache or the database.

    IDOR, reviewer impersonation, assignment / session substitution, cache poisoning, export
    leakage, stale-session leakage, concurrent reviewers, API parameter tampering, debug routes,
    response cache headers, database triggers, hash-chain tamper detection, forged principals,
    progress leakage, audit of denials.
(Browser-reload leakage is in test_identity_gt_ui.py, where a real Streamlit session reloads.)

Fixtures only: temporary store, fake TEST principals, scripted answers - never a human label.
"""
from __future__ import annotations

import datetime
import json
import os
import shutil
import sqlite3
import sys
import threading

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import identity_gt_fixtures as F                                         # noqa: E402
from _runner import main                                                 # noqa: E402
from src.identity_gt import auth as AU                                   # noqa: E402
from src.identity_gt import schema as S                                  # noqa: E402
from src.identity_gt import store as ST                                  # noqa: E402
from src.identity_gt.api import API                                      # noqa: E402
from src.identity_gt.service import IdentityGTService, ScopedCache       # noqa: E402


def raises(exc, fn, *a, **k):
    try:
        fn(*a, **k)
    except exc as e:
        return e
    raise AssertionError(f"{getattr(fn, '__name__', fn)} did not raise {exc.__name__}")


def _b_answered(w, s):
    it = s["items"][0]
    seg = F.whole(it, "PLAYER_4")
    seg[0]["note"] = "B-ONLY"
    w.svc.submit(s["b"], it["item_id"], seg)
    return it


def test_s01_isolation_idor_by_path():
    w = F.World()
    try:
        s, s2 = w.session(), w.session("vid_singles")
        _b_answered(w, s)
        api = API(w.svc)
        targets = [f"/api/v1/assignments/{s['b_asg']}/submissions",
                   f"/api/v1/assignments/{s2['a_asg']}/submissions",
                   f"/api/v1/assignments/{s['c_asg']}/submissions",
                   f"/api/v1/reviewers/{F.B_ID}/submissions",
                   f"/api/v1/sessions/{s2['sid']}/items",
                   f"/api/v1/items/{s2['items'][0]['item_id']}"]
        for path in targets:
            st, _, body = F.api_call(api, "GET", path, s["a"])
            assert st in (403, 404), (path, st)
            assert "B-ONLY" not in json.dumps(body)
        # existing and non-existing ids get the same answer: no existence oracle
        st1 = F.api_call(api, "GET", f"/api/v1/assignments/{s['b_asg']}/submissions", s["a"])
        st2 = F.api_call(api, "GET", "/api/v1/assignments/iga_000000000000/submissions",
                         s["a"])
        assert (st1[0], st1[2]["error"]) == (st2[0], st2[2]["error"])
    finally:
        w.close()


def test_s02_isolation_reviewer_impersonation():
    w = F.World()
    try:
        s = w.session()
        it = _b_answered(w, s)
        api = API(w.svc)
        for where in ("query", "body"):
            if where == "query":
                st, _, body = F.api_call(api, "GET", "/api/v1/submissions", s["a"],
                                         query=f"reviewer_id={F.B_ID}")
            else:
                st, _, body = F.api_call(api, "POST", "/api/v1/submissions", s["a"], body={
                    "item_id": it["item_id"], "identity_segments": F.whole(it, "PLAYER_1"),
                    "reviewer_id": F.B_ID})
            assert st == 403 and "FORGED_IDENTITY" in body["message"], (where, body)
        # no token, a made-up token, B's display name: nothing makes A into B
        assert F.api_call(api, "GET", "/api/v1/submissions")[0] == 401
        assert F.api_call(api, "GET", "/api/v1/submissions", "igt_" + "a" * 16 + "." +
                          "b" * 43)[0] == 401
        assert w.svc.whoami(s["a"])["reviewer_id"] == F.A_ID
        assert [r["note"] for r in w.svc.my_submissions(s["b"])] == ["B-ONLY"]
    finally:
        w.close()


def test_s03_isolation_assignment_substitution():
    w = F.World()
    try:
        s = w.session()
        it = _b_answered(w, s)
        before = w.svc.my_submissions(s["b"])
        raises(S.Forbidden, w.svc.submit, s["a"], it["item_id"], F.whole(it, "PLAYER_1"),
               {"assignment_id": s["b_asg"]})
        raises(S.Forbidden, w.svc.lock, s["a"], True, {"assignment_id": s["b_asg"]})
        raises(S.Forbidden, w.svc.export_mine, s["a"], {"assignment_id": s["b_asg"]})
        assert w.svc.my_submissions(s["b"]) == before
        # conflicting claims in one request are a forgery in themselves
        api = API(w.svc)
        st, _, body = F.api_call(api, "GET", f"/api/v1/assignments/{s['a_asg']}/submissions",
                                 s["a"], query=f"assignment_id={s['b_asg']}")
        assert st == 403
    finally:
        w.close()


def test_s04_isolation_session_substitution():
    w = F.World()
    try:
        s, s2 = w.session(), w.session("vid_singles")
        for fn, args in ((w.svc.work_items, ()), (w.svc.my_submissions, ()),
                         (w.svc.start, ()), (w.svc.whoami, ())):
            raises(S.Forbidden, fn, s["a"], *args, {"session_id": s2["sid"]})
        raises(S.Forbidden, w.svc.disagreements, s["c"], {"session_id": s2["sid"]})
        raises(S.NotFound, w.svc.work_item, s["a"], s2["items"][0]["item_id"])
    finally:
        w.close()


def test_s05_cache_poisoning():
    w = F.World()
    try:
        s = w.session()
        _b_answered(w, s)
        a_view = w.svc.work_items(s["a"])
        # a principal cannot be fabricated to read or plant an entry
        raises(S.Forbidden, AU.Principal, "x", F.B_ID, S.PRIMARY_B, s["sid"], s["b_asg"], "B")
        raises(S.Forbidden, w.svc.cache.get_or_compute, ("token", F.B_ID), "work_items", None,
               lambda: {"poison": True})
        # every key is scoped by the authenticated principal
        assert all(isinstance(k[0], tuple) and len(k[0]) == 5 for k in w.svc.cache.keys())
        b_view = w.svc.work_items(s["b"])
        assert a_view["answered"] == 0 and b_view["answered"] == 1
        assert not any("poison" in json.dumps(v) for v in (a_view, b_view))
        # frame cache too: entries for A and B never share a key
        it = s["items"][0]
        w.svc.frame_image(s["a"], it["item_id"], it["frame_start"])
        w.svc.frame_image(s["b"], it["item_id"], it["frame_start"])
        owners = {k[0][4] for k in w.svc.frame_cache.keys()}
        assert owners == {s["a_asg"], s["b_asg"]}
    finally:
        w.close()


def test_s06_export_leakage():
    w = F.World()
    try:
        s = w.session()
        _b_answered(w, s)
        api = API(w.svc)
        st, _, body = F.api_call(api, "GET", "/api/v1/export", s["a"])
        assert st == 200 and body["data"]["rows"] == []
        assert "B-ONLY" not in json.dumps(body)
        for tok in (s["a"], s["b"], s["c"]):
            st, _, _ = F.api_call(api, "GET", f"/api/v1/admin/sessions/{s['sid']}/export", tok)
            assert st == 403
        st, _, _ = F.api_call(api, "GET", f"/api/v1/admin/sessions/{s['sid']}/export",
                              w.admin)
        assert st == 409                                           # not frozen: no export
        raises(S.Forbidden, w.svc.export_mine, s["c"])            # adjudicator: no export
        # files on disk: no reviewer file exists before both locks
        assert not os.path.exists(os.path.join(w.root, "sessions", s["sid"], "reviewer_B"))
    finally:
        w.close()


def test_s07_isolation_stale_session():
    w = F.World()
    try:
        s = w.session()
        assert w.svc.whoami(s["a"])
        w.svc.revoke_token(w.admin, s["a_token_id"], "lost laptop")
        raises(S.AuthError, w.svc.work_items, s["a"])
        new = w.svc.reissue_token(w.admin, s["a_asg"])
        assert w.svc.whoami(new["token"])["reviewer_id"] == F.A_ID
        w.svc.revoke_assignment(w.admin, s["b_asg"], "replaced")
        raises(S.AuthError, w.svc.work_items, s["b"])
        # expiry
        later = IdentityGTService(root=w.root, registry_path=w.registry,
                                  clock=lambda: datetime.datetime.now(datetime.timezone.utc)
                                  + datetime.timedelta(days=AU.DEFAULT_TTL_DAYS + 1))
        raises(S.AuthError, later.work_items, new["token"])
        # the registry is re-read on every call: deactivation takes effect at once
        reg = json.load(open(w.registry, encoding="utf-8"))
        for r in reg["reviewers"]:
            if r["reviewer_id"] == F.A_ID:
                r["status"] = "INACTIVE"
        json.dump(reg, open(w.registry, "w", encoding="utf-8"))
        raises(S.Forbidden, w.svc.work_items, new["token"])
        # an invalidated session closes every reviewer token
        w.svc.invalidate(w.admin, s["sid"], "test")
        raises(S.Forbidden, w.svc.whoami, s["c"])
    finally:
        w.close()


def test_s08_isolation_concurrent_reviewers():
    w = F.World()
    try:
        s = w.session()
        errors = []

        def work(tok, label):
            try:
                for _ in range(3):
                    for it in s["items"]:
                        w.svc.submit(tok, it["item_id"], F.whole(it, label))
            except Exception as exc:                                  # noqa: BLE001
                errors.append(exc)

        ts = [threading.Thread(target=work, args=(s["a"], "PLAYER_1")),
              threading.Thread(target=work, args=(s["b"], "PLAYER_2"))]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        assert not errors, errors
        a, b = w.svc.my_submissions(s["a"]), w.svc.my_submissions(s["b"])
        assert {r["semantic_identity"] for r in a} == {"PLAYER_1"}
        assert {r["semantic_identity"] for r in b} == {"PLAYER_2"}
        assert len(a) == len(b) == 3 * len(s["items"])
        with w.svc.store.read() as c:
            for asg in (s["a_asg"], s["b_asg"]):
                assert not ST.verify_chain(ST.own_submissions(c, asg), asg)
    finally:
        w.close()


def test_s09_isolation_api_parameter_tampering():
    w = F.World()
    try:
        s = w.session()
        api = API(w.svc)
        for q in ("debug=1", "include=reviewer_b", "scope=all", "as=admin", "verbose=true"):
            st, _, body = F.api_call(api, "GET", "/api/v1/items", s["a"], query=q)
            assert st == 400 and "unknown query parameter" in body["message"], q
        st, _, body = F.api_call(api, "GET", "/api/v1/items", query=f"token={s['a']}")
        assert st == 400 and "TOKEN_IN_URL" in body["message"]
        st, _, body = F.api_call(api, "POST", "/api/v1/lock", s["a"],
                                 body={"confirm": True, "force": True})
        assert st == 400
        st, _, body = F.api_call(api, "POST", "/api/v1/submissions", s["a"],
                                 raw_body=b"{not json")
        assert st == 400
        st, _, body = F.api_call(api, "POST", "/api/v1/submissions", s["a"], body={
            "item_id": s["items"][0]["item_id"], "token": s["b"],
            "identity_segments": F.whole(s["items"][0], "PLAYER_1")})
        assert st == 400                                            # a body token is refused
        assert w.svc.my_submissions(s["b"]) == []
    finally:
        w.close()


def test_s10_isolation_no_debug_or_admin_routes_for_reviewers():
    w = F.World()
    try:
        s = w.session()
        api = API(w.svc)
        for path in ("/debug", "/api/v1/debug", "/api/v1/all", "/api/v1/submissions/all",
                     "/api/v1/adjudication/../submissions", "/api/v1/audit"):
            assert F.api_call(api, "GET", path, s["a"])[0] == 404, path
        for method, path in (("GET", "/api/v1/admin/sessions"),
                             ("GET", f"/api/v1/admin/sessions/{s['sid']}"),
                             ("POST", f"/api/v1/admin/sessions/{s['sid']}/freeze"),
                             ("POST", f"/api/v1/admin/sessions/{s['sid']}/start-adjudication"),
                             ("GET", "/api/v1/adjudication/disagreements")):
            assert F.api_call(api, method, path, s["a"], body={})[0] == 403, path
        assert F.api_call(api, "GET", "/api/v1/items", s["c"])[0] == 403   # adjudicator
    finally:
        w.close()


def test_s11_cache_headers_no_store_on_every_response():
    w = F.World()
    try:
        s = w.session()
        api = API(w.svc)
        for method, path, tok in (("GET", "/api/v1/items", s["a"]),
                                  ("GET", "/api/v1/items", None),
                                  ("GET", "/api/v1/nowhere", s["a"]),
                                  ("GET", f"/api/v1/items/{s['items'][0]['item_id']}/frames/"
                                          f"{s['items'][0]['frame_start']}", s["a"]),
                                  ("POST", "/api/v1/lock", s["a"])):
            st, h, _ = F.api_call(api, method, path, tok, body={})
            assert "no-store" in h["Cache-Control"] and "private" in h["Cache-Control"]
            assert h["Vary"] == "Authorization" and h["Pragma"] == "no-cache", (path, st)
    finally:
        w.close()


def test_s12_immutable_database_triggers():
    w = F.World()
    try:
        s = w.session()
        F.locked(w, s, {}, {})
        conn = w.svc.store._raw()
        try:
            counts = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                      for t in ST.TABLES}
            for t in ST.TABLES:
                if counts[t]:                     # row triggers fire for every row present
                    raises(sqlite3.DatabaseError, conn.execute, f"DELETE FROM {t}")
                else:
                    conn.execute(f"DELETE FROM {t}")                  # nothing to delete
            assert counts == {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                              for t in ST.TABLES}
            assert counts["submissions"] and counts["session_events"]
            for sql in ("UPDATE submissions SET semantic_identity='OFF_COURT'",
                        "UPDATE session_events SET to_status='REVIEWING'",
                        "UPDATE assignment_events SET event='STARTED'",
                        "UPDATE tokens SET role='ADMIN'",
                        "INSERT OR REPLACE INTO sessions SELECT * FROM sessions"):
                raises(sqlite3.DatabaseError, conn.execute, sql)
            names = {r["name"] for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='trigger'")}
        finally:
            conn.close()
        assert {f"ro_{t}_u" for t in ST.TABLES} <= names
        assert {"g_submission_open", "g_submission_reviewing", "g_adjudication_open",
                "g_session_transition", "g_assignment_final"} <= names
    finally:
        w.close()


def test_s13_tamper_detected_by_hash_chain():
    w = F.World()
    try:
        s = w.session()
        F.locked(w, s, {}, {})
        # an attacker with the database file: drop the triggers, rewrite B's answer
        conn = w.svc.store._raw()
        try:
            conn.execute("DROP TRIGGER ro_submissions_u")
            conn.execute("UPDATE submissions SET semantic_identity='PLAYER_1' WHERE "
                         "assignment_id=? AND segment_index=0", (s["b_asg"],))
        finally:
            conn.close()
        e = raises(S.IntegrityError, w.svc.start_adjudication, w.admin, s["sid"])
        assert "PRIMARY_B" in str(e)
    finally:
        w.close()


def test_s14_isolation_progress_not_leaked():
    w = F.World()
    try:
        s = w.session()
        w.svc.start(s["a"])
        a0 = (w.svc.whoami(s["a"]), w.svc.work_items(s["a"]))
        F.answer_all(w.svc, s["b"], s["items"], {})
        w.svc.lock(s["b"], confirm=True)                          # B finished and locked
        a1 = (w.svc.whoami(s["a"]), w.svc.work_items(s["a"]))
        assert json.dumps(a0, sort_keys=True) == json.dumps(a1, sort_keys=True)
        blob = json.dumps(a1)
        for word in (S.REVIEWING, S.REVIEW_LOCKED, "session_status", s["b_asg"]):
            assert word not in blob, word
        out = w.svc.lock  # B's lock response says nothing about A
        assert "other" not in json.dumps(w.svc.whoami(s["b"]))
    finally:
        w.close()


def test_s15_isolation_roles_cannot_cross():
    w = F.World()
    try:
        s = w.session()
        raises(S.Forbidden, w.svc.work_items, s["c"])               # adjudicator, primary view
        raises(S.Forbidden, w.svc.submit, s["c"], s["items"][0]["item_id"],
               F.whole(s["items"][0], "PLAYER_1"))
        raises(S.Forbidden, w.svc.disagreements, s["a"])            # primary, adjudication
        raises(S.Forbidden, w.svc.adjudicate, s["a"], "d_x", "UNKNOWN", S.UNSURE, "x")
        raises(S.Forbidden, w.svc.assign, s["a"], s["sid"], F.D_ID, S.PRIMARY_B)
        raises(S.Forbidden, w.svc.sessions, s["b"])
        raises(S.Forbidden, w.svc.agreement, s["c"], s["sid"])
    finally:
        w.close()


def test_s16_isolation_token_storage_and_audit():
    w = F.World()
    try:
        s = w.session()
        api = API(w.svc)
        F.api_call(api, "GET", "/api/v1/submissions", s["a"], query=f"reviewer_id={F.B_ID}")
        conn = w.svc.store._raw()
        try:
            toks = ST.rows(conn.execute("SELECT * FROM tokens"))
            audit = ST.rows(conn.execute("SELECT * FROM audit_log"))
            dump = json.dumps(toks + audit)
        finally:
            conn.close()
        for raw in (s["a"], s["b"], s["c"], w.admin):
            assert raw not in dump                                  # only sha256 is stored
            assert raw.split(".", 1)[1] not in dump
        denied = [a for a in audit if a["outcome"] == "DENIED" and a["reviewer_id"] == F.A_ID]
        assert denied and "FORGED_IDENTITY" in denied[-1]["detail"]
    finally:
        w.close()


def test_s17_isolation_real_store_untouched_by_tests():
    """Tests run against temporary roots only; the real store and registry are never used."""
    from src.identity_gt.service import DEFAULT_REGISTRY, DEFAULT_ROOT
    w = F.World()
    try:
        assert os.path.normcase(w.svc.root) != os.path.normcase(DEFAULT_ROOT)
        assert os.path.normcase(w.svc.registry_path) != os.path.normcase(DEFAULT_REGISTRY)
        assert not w.svc.is_real_store
    finally:
        w.close()
    with open(DEFAULT_REGISTRY, encoding="utf-8") as fh:
        assert "@example.invalid" not in fh.read()


if __name__ == "__main__":
    main(globals(), "identity_gt_security")
