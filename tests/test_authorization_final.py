"""
Authorization in front of the remaining stores and of every download
(BADMINTON-PRODUCTION-READINESS-003, phase A4).

The round before left three paths covered only indirectly: the display-name store, the
scoreboard store and report downloads. These tests call the REAL services
(`player_display_service`, `src.scoreboard.store`, Streamlit's `download_button`) with the guard
installed on the real `pipeline_service`. Principals are test fixtures resolved from a role file
in a temporary folder; nothing is written to the live name store, registry or audit log.

There is no HTTP API and no per-analysis URL in this application, so "direct access" means
calling the service function with another tenant's id, which is what these tests do.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.security import guard as GUARD                        # noqa: E402
from streamlit_app.security import identity as ID                        # noqa: E402
from streamlit_app.security import ownership as OWN                      # noqa: E402
from streamlit_app.security import policy as POLICY                      # noqa: E402

_TMP = tempfile.mkdtemp(prefix="authz_module_")
os.environ.setdefault(GUARD.AUDIT_ENV, os.path.join(_TMP, "audit.jsonl"))
os.environ.setdefault(OWN.REGISTRY_ENV, os.path.join(_TMP, "ownership.json"))

SECRET = "s" * 40
A = {"session_id": "s_alice", "video": "/x/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa.mp4"}
B = {"session_id": "s_bob", "video": "/x/bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb.mp4"}


class Box:
    def __enter__(self):
        from streamlit_app.services import pipeline_service as PS
        from streamlit_app.services import player_display_service as PDS
        self.folder = tempfile.mkdtemp(prefix="authz_")
        self.saved = {k: os.environ.get(k) for k in (OWN.REGISTRY_ENV, GUARD.AUDIT_ENV)}
        os.environ[OWN.REGISTRY_ENV] = os.path.join(self.folder, "ownership.json")
        os.environ[GUARD.AUDIT_ENV] = os.path.join(self.folder, "audit.jsonl")
        roles = os.path.join(self.folder, "roles.json")
        json.dump({"users": {
            "alice@club-a.example": {"role": "COACH", "tenant": "club-a"},
            "amy@club-a.example": {"role": "VIEWER", "tenant": "club-a"},
            "adam@club-a.example": {"role": "ANALYST", "tenant": "club-a"},
            "bob@club-b.example": {"role": "COACH", "tenant": "club-b"},
            "root@club-a.example": {"role": "OWNER", "tenant": "club-a"}}},
            open(roles, "w", encoding="utf-8"))
        env = {ID.MODE_ENV: "proxy", ID.PROXY_SECRET_ENV: SECRET, ID.ROLES_FILE_ENV: roles}

        def who(user):
            p = ID.resolve({"X-Badminton-Proxy-Secret": SECRET, "X-Auth-Request-Email": user}, env)
            assert isinstance(p, ID.Principal), p
            return p
        self.alice, self.amy, self.adam = who("alice@club-a.example"), \
            who("amy@club-a.example"), who("adam@club-a.example")
        self.bob, self.root = who("bob@club-b.example"), who("root@club-a.example")
        self.PDS, self.real_store = PDS, PDS.STORE
        PDS.STORE = os.path.join(self.folder, "player_names.json")
        self.scores = os.path.join(self.folder, "scoreboard")
        GUARD.uninstall()
        GUARD.install(PS)
        OWN.claim(self.alice, OWN.ANALYSIS, A["session_id"])
        OWN.claim(self.bob, OWN.ANALYSIS, B["session_id"])
        return self

    def __exit__(self, *exc):
        GUARD.set_principal_for_thread(None)
        GUARD.uninstall()
        self.PDS.STORE = self.real_store
        for key, value in self.saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def as_(self, principal):
        GUARD.set_principal_for_thread(principal)

    def audit(self):
        path = os.environ[GUARD.AUDIT_ENV]
        if not os.path.isfile(path):
            return []
        return [json.loads(line) for line in open(path, encoding="utf-8") if line.strip()]

    def stored_names(self):
        if not os.path.isfile(self.PDS.STORE):
            return {}
        return json.load(open(self.PDS.STORE, encoding="utf-8"))


# ------------------------------------------------------------------ player names
def test_01_the_owner_of_an_analysis_can_name_its_players():
    with Box() as box:
        box.as_(box.alice)
        saved = box.PDS.assign_name(A, "S1", "Aarav")
        assert saved["saved"] and saved["name"] == "Aarav"
        assert box.PDS.assigned_names(A) == {"S1": "Aarav"}


def test_02_another_tenant_cannot_rename_or_read_the_names_of_an_analysis():
    with Box() as box:
        box.as_(box.alice)
        box.PDS.assign_name(A, "S1", "Aarav")
        before = box.stored_names()
        box.as_(box.bob)
        refused = box.PDS.assign_name(A, "S1", "Changed by Bob")
        assert refused["saved"] is False and refused["refused"] == "ACCESS_DENIED"
        assert box.PDS.clear_name(A, "S1")["saved"] is False
        assert box.stored_names() == before, "another tenant changed the stored name"
        assert box.PDS.assigned_names(A) == {}, "another tenant read the stored names"
        box.as_(box.alice)
        assert box.PDS.assigned_names(A) == {"S1": "Aarav"}


def test_03_a_viewer_and_an_analyst_of_the_same_tenant_cannot_rename():
    with Box() as box:
        box.as_(box.alice)
        box.PDS.assign_name(A, "S1", "Aarav")
        for principal in (box.amy, box.adam):
            box.as_(principal)
            assert box.PDS.assign_name(A, "S1", "x")["saved"] is False, principal.role
            assert box.PDS.assigned_names(A) == {"S1": "Aarav"}, "same-tenant read is allowed"
        assert box.stored_names() == {box.PDS.scope_key(box.PDS.video_id(A), "s_alice", "S1"):
                                      "Aarav"}


def test_04_nobody_signed_in_can_neither_read_nor_write_names():
    with Box() as box:
        box.as_(box.alice)
        box.PDS.assign_name(A, "S1", "Aarav")
        box.as_(None)
        assert box.PDS.assign_name(A, "S1", "x")["saved"] is False
        assert box.PDS.assigned_names(A) == {}


# ------------------------------------------------------------------ scoreboard records
def _calibration():
    from src.scoreboard import synthetic as SYN
    for name in ("calibration", "default_calibration", "CALIBRATION"):
        value = getattr(SYN, name, None)
        if callable(value):
            return value()
        if isinstance(value, dict):
            return value
    return None


def test_05_another_tenant_cannot_read_scoreboard_records():
    from src.scoreboard import store as SB
    with Box() as box:
        folder = os.path.join(box.scores, "s_alice")
        os.makedirs(folder)
        json.dump({"schema": SB.SCHEMA, "points": [1, 2, 3]},
                  open(os.path.join(folder, "scoreboard.json"), "w", encoding="utf-8"))
        json.dump({"frames": [{"timestamp": 1.0, "rows": {"a": [1]}}]},
                  open(os.path.join(folder, "labelled_frames.json"), "w", encoding="utf-8"))
        box.as_(box.alice)
        assert SB.load("s_alice", box.scores)["points"] == [1, 2, 3]
        assert len(SB.labelled_frames("s_alice", box.scores)) == 1
        for principal in (box.bob, None):
            box.as_(principal)
            assert SB.load("s_alice", box.scores) is None
            assert SB.load_calibration("s_alice", box.scores) is None
            assert SB.labelled_frames("s_alice", box.scores) == []
        box.as_(box.amy)
        assert SB.load("s_alice", box.scores)["points"] == [1, 2, 3], "same-tenant viewer reads"


def test_06_scoreboard_writes_need_the_edit_permission_on_a_visible_analysis():
    from src.scoreboard import store as SB
    with Box() as box:
        for principal, label in ((box.bob, "other tenant"), (box.amy, "viewer"),
                                 (box.adam, "analyst"), (None, "nobody")):
            box.as_(principal)
            for call in (lambda: SB.save_calibration("s_alice", {}, box.scores),
                         lambda: SB.add_labelled_frame("s_alice", 1.0, {"a": [1]},
                                                       cache_dir=box.scores),
                         lambda: SB.run(A, {}, {}, cache_dir=box.scores),
                         lambda: SB.build_templates(A, {}, cache_dir=box.scores)):
                try:
                    call()
                    raise AssertionError("%s wrote a scoreboard record" % label)
                except GUARD.AccessDenied as denied:
                    assert denied.permission == POLICY.EDIT_METADATA
        assert not os.path.exists(os.path.join(box.scores, "s_alice"))
        # the owner passes the gate and reaches the store's own validation
        box.as_(box.alice)
        try:
            SB.save_calibration("s_alice", {}, box.scores)
            raise AssertionError("an empty calibration was accepted")
        except ValueError:
            pass


# ------------------------------------------------------------------ downloads
def _download_app():
    import os
    import sys
    sys.path.insert(0, os.environ["AUTHZ_ROOT"])
    import streamlit as st
    st.download_button("Report JSON", b"REPORT-BYTES-OF-THE-ANALYSIS", "report.json")
    columns = st.columns(2)
    columns[0].download_button("Report CSV", "a,b\n1,2", "report.csv")
    with st.sidebar:
        st.download_button("Side", b"x", "side.bin")
    st.write("page rendered")


def _run_download_app(principal):
    from streamlit.testing.v1 import AppTest
    os.environ["AUTHZ_ROOT"] = ROOT
    at = AppTest.from_function(_download_app, default_timeout=120)
    if principal is not None:
        at.session_state[GUARD.STATE_KEY] = principal
    at.run()
    assert not at.exception, [str(e.value) for e in at.exception]
    buttons = len(at.get("download_button"))
    refused = [c.value for c in at.caption if c.value == GUARD.DOWNLOAD_REFUSED]
    return buttons, len(refused)


def test_07_a_role_without_the_export_permission_gets_no_download_at_all():
    with Box() as box:
        assert not box.amy.can(POLICY.EXPORT_REPORT) and box.alice.can(POLICY.EXPORT_REPORT)
        assert _run_download_app(box.amy) == (0, 3), "a viewer was handed download data"
        assert _run_download_app(None) == (0, 3), "an unauthenticated session got a download"
        assert _run_download_app(box.alice) == (3, 0)
        assert _run_download_app(box.adam) == (3, 0)
        denied = [r for r in box.audit() if r["action"] == "download" and r["outcome"] == "DENIED"]
        assert len(denied) == 6 and all("@" not in json.dumps(r) for r in denied)


def test_08_the_download_gate_is_removed_with_the_guard():
    from streamlit.delta_generator import DeltaGenerator
    with Box():
        assert getattr(DeltaGenerator.download_button, "_access_gate", False)
    assert not getattr(DeltaGenerator.download_button, "_access_gate", False)
    assert _run_download_app(None) == (3, 0), "outside the gated entry the app is unchanged"


def test_09_the_real_reports_page_gives_a_viewer_no_download():
    """The real dashboard, the real Reports page, on the synthetic analysis."""
    from evaluation.benchmarks import ai_coach as ACB
    from evaluation.benchmarks import dashboard_views as DV
    from streamlit.testing.v1 import AppTest
    from streamlit_app.dashboard.components import navigation as NAV
    with Box() as box:
        analysis, _truth, _ctx = ACB._setup(tempfile.mkdtemp(prefix="authz_page_"))
        OWN.claim(box.alice, OWN.ANALYSIS, analysis["session_id"])
        counts = {}
        for label, principal in (("viewer", box.amy), ("coach", box.alice)):
            total = 0
            for key in ("reports", "events", "shots"):
                at = AppTest.from_file(DV.APP, default_timeout=600)
                at.session_state[NAV.STATE_KEY] = key
                at.session_state["analysis"] = analysis
                at.session_state[GUARD.STATE_KEY] = principal
                at.run()
                assert not at.exception, [str(e.value)[:200] for e in at.exception]
                total += len(at.get("download_button"))
            counts[label] = total
        assert counts["viewer"] == 0, "a viewer was offered %d downloads" % counts["viewer"]
        assert counts["coach"] >= 3, "the coach lost the downloads: %s" % counts


# ------------------------------------------------------------------ analyses, videos, sessions
def test_10_the_real_service_refuses_another_tenants_analysis_video_and_run():
    from streamlit_app.services import pipeline_service as PS
    with Box() as box:
        for principal in (box.bob, None):
            box.as_(principal)
            assert PS.load_analysis("s_alice") is None
            assert PS.frame_records("s_alice") == []
            assert all(a.get("session_id") != "s_alice" for a in PS.list_analyses())
            assert PS.running_for("video_of_alice") is None
            assert PS.stop_analysis("video_of_alice") in (False, None)
        box.as_(box.amy)
        for call in (lambda: PS.store_upload(b"\x00\x00\x00\x18ftypmp42" + b"0" * 64, "a.mp4"),
                     lambda: PS.adopt_local_path("C:/somewhere/else.mp4"),
                     lambda: PS.cleanup_uploads()):
            try:
                call()
                raise AssertionError("a viewer performed an upload or administrative operation")
            except GUARD.AccessDenied:
                pass


def test_11_an_expired_session_reaches_nothing():
    class Page:
        session_state = {}
    with Box() as box:
        page = Page()
        page.session_state = {GUARD.STATE_KEY: box.alice, "bd_coach_history": [{"q": "private"}],
                              "_access_session": {"user_id": box.alice.user_id, "started": 0.0,
                                                  "last_seen": 0.0}}
        out = ID.check_session(page.session_state, box.alice, now=10 ** 9)
        assert isinstance(out, ID.Denied) and out.reason == ID.SESSION_EXPIRED
        assert page.session_state == {}, "state, including coach history, survived expiry"
        box.as_(None)
        assert box.PDS.assigned_names(A) == {}


def test_12_coach_conversation_lives_only_in_the_browser_session_and_dies_with_the_user():
    """The coach's history is never written to disk and never crosses to another user."""
    from streamlit_app.services import coach_conversation_service as CCS
    source = open(CCS.__file__, encoding="utf-8").read()
    for writer in ("open(", "json.dump(", "os.makedirs(", ".write("):
        assert writer not in source, "the conversation service writes to disk: %s" % writer
    with Box() as box:
        state = {"coach_history": CCS.new_history()}
        assert ID.check_session(state, box.alice, now=100.0) is box.alice
        state["coach_history"] = [{"question": "how far did S1 run", "answer": "private"}]
        assert ID.check_session(state, box.bob, now=101.0) is box.bob
        assert "coach_history" not in state, "another user inherited the coach conversation"


def test_13_every_denial_is_logged_without_a_name_address_or_secret():
    with Box() as box:
        box.as_(box.bob)
        box.PDS.assign_name(A, "S1", "x")
        from src.scoreboard import store as SB
        try:
            SB.save_calibration("s_alice", {}, box.scores)
        except GUARD.AccessDenied:
            pass
        records = box.audit()
        actions = {r["action"] for r in records if r["outcome"] == "DENIED"}
        assert {"rename_player", "scoreboard_save_calibration"} <= actions, actions
        text = json.dumps(records)
        assert "@" not in text and SECRET not in text and "club-b" not in text


def test_14_user_administration_has_no_in_app_function_to_attack():
    """Accounts and roles live in a file the deployment mounts read-only; the app never writes it."""
    for name in ("identity.py", "guard.py", "ownership.py", "policy.py"):
        source = open(os.path.join(ROOT, "streamlit_app", "security", name), encoding="utf-8").read()
        assert "ROLES_FILE_ENV" not in source or "\"w\"" not in source.split("ROLES_FILE_ENV")[-1][:400]
    identity = open(os.path.join(ROOT, "streamlit_app", "security", "identity.py"),
                    encoding="utf-8").read()
    assert "def _roles" in identity and identity.count("json.dump") == 0
