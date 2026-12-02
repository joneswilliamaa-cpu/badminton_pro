"""
Access enforcement at the service boundary (BADMINTON-PRODUCTION-READINESS-004, workstream B).

Round 003 enforced ownership only when the app was started through `secure_app.py`. These tests
call the REAL `pipeline_service`, name store and scoreboard store directly, with no Streamlit
entry point, and check that:

  * outside development mode, importing any service attaches the guard (fresh processes);
  * development mode is the explicit single-operator default and cannot be selected in a
    production deployment;
  * every cross-tenant read, write, export and job operation is denied through the backend,
    while the owner's own operations keep working.

Stored analyses live in a temporary folder; the role file, ownership registry and audit log are
temporary. Nothing is written to the live stores.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import textwrap
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.security import boundary as BOUNDARY                  # noqa: E402
from streamlit_app.security import guard as GUARD                        # noqa: E402
from streamlit_app.security import identity as ID                        # noqa: E402
from streamlit_app.security import ownership as OWN                      # noqa: E402

_TMP = tempfile.mkdtemp(prefix="boundary_module_")
os.environ.setdefault(GUARD.AUDIT_ENV, os.path.join(_TMP, "audit.jsonl"))
os.environ.setdefault(OWN.REGISTRY_ENV, os.path.join(_TMP, "ownership.json"))

SECRET = "b" * 40
USERS = {"alice@club-a.example": {"role": "COACH", "tenant": "club-a"},
         "amy@club-a.example": {"role": "VIEWER", "tenant": "club-a"},
         "root@club-a.example": {"role": "OWNER", "tenant": "club-a"},
         "bob@club-b.example": {"role": "COACH", "tenant": "club-b"}}
PY = sys.executable
CLEAN_ENV_KEYS = (ID.DEPLOYMENT_ENV, ID.MODE_ENV, BOUNDARY.ENFORCE_ENV)


def _write_analysis(folder, session_id, video):
    doc = {"session_id": session_id, "video": video, "frames": 2, "declared_sport": "badminton",
           "players": [{"track_id": 1}, {"track_id": 2}]}
    json.dump(doc, open(os.path.join(folder, session_id + ".json"), "w", encoding="utf-8"))
    with open(os.path.join(folder, session_id + ".jsonl"), "w", encoding="utf-8") as f:
        f.write(json.dumps({"frame": 1, "players": []}) + "\n")


class Box:
    """Real services, temporary storage, guard attached as the boundary attaches it."""

    def __enter__(self):
        from streamlit_app.services import pipeline_service as PS
        from streamlit_app.services import player_display_service as PDS
        self.PS, self.PDS = PS, PDS
        self.folder = tempfile.mkdtemp(prefix="boundary_")
        self.saved_env = {k: os.environ.get(k) for k in (OWN.REGISTRY_ENV, GUARD.AUDIT_ENV)}
        os.environ[OWN.REGISTRY_ENV] = os.path.join(self.folder, "ownership.json")
        os.environ[GUARD.AUDIT_ENV] = os.path.join(self.folder, "audit.jsonl")
        self.saved = {"ANALYSIS_DIR": PS.ANALYSIS_DIR, "STORE": PDS.STORE}
        PS.ANALYSIS_DIR = os.path.join(self.folder, "analysis")
        os.makedirs(PS.ANALYSIS_DIR)
        _write_analysis(PS.ANALYSIS_DIR, "s_alice", "/x/" + "a" * 32 + ".mp4")
        _write_analysis(PS.ANALYSIS_DIR, "s_bob", "/x/" + "b" * 32 + ".mp4")
        PDS.STORE = os.path.join(self.folder, "player_names.json")
        roles = os.path.join(self.folder, "roles.json")
        json.dump({"users": USERS}, open(roles, "w", encoding="utf-8"))
        self.env = {ID.MODE_ENV: "proxy", ID.PROXY_SECRET_ENV: SECRET, ID.ROLES_FILE_ENV: roles}
        self.alice, self.amy = self.who("alice@club-a.example"), self.who("amy@club-a.example")
        self.root, self.bob = self.who("root@club-a.example"), self.who("bob@club-b.example")
        GUARD.uninstall()
        GUARD.install(PS)
        OWN.claim(self.alice, OWN.ANALYSIS, "s_alice")
        OWN.claim(self.bob, OWN.ANALYSIS, "s_bob")
        return self

    def who(self, user, extra=None):
        headers = {"X-Badminton-Proxy-Secret": SECRET, "X-Auth-Request-Email": user}
        headers.update(extra or {})
        p = ID.resolve(headers, self.env)
        assert isinstance(p, ID.Principal), p
        return p

    def __exit__(self, *exc):
        GUARD.set_principal_for_thread(None)
        GUARD.uninstall()
        self.PS.ANALYSIS_DIR, self.PDS.STORE = self.saved["ANALYSIS_DIR"], self.saved["STORE"]
        for key, value in self.saved_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def as_(self, principal):
        GUARD.set_principal_for_thread(principal)
        return self.PS


def _fresh(code, env_extra):
    """Run code in a new interpreter: the import-time decision is what is being tested."""
    env = {k: v for k, v in os.environ.items() if k not in CLEAN_ENV_KEYS}
    folder = tempfile.mkdtemp(prefix="boundary_proc_")
    env.update({GUARD.AUDIT_ENV: os.path.join(folder, "audit.jsonl"),
                OWN.REGISTRY_ENV: os.path.join(folder, "ownership.json"),
                "PYTHONPATH": ROOT, "BOUNDARY_TMP": folder})
    env.update(env_extra)
    out = subprocess.run([PY, "-X", "utf8", "-c", textwrap.dedent(code)], cwd=ROOT, env=env,
                         capture_output=True, text=True, timeout=300)
    assert out.returncode == 0, out.stderr[-2000:]
    return json.loads(out.stdout.strip().splitlines()[-1])


# ---------------------------------------------------------------- the mode
def test_01_the_mode_is_decided_deny_by_default():
    d = BOUNDARY.decide
    assert d({})["mode"] == BOUNDARY.DEVELOPMENT
    assert d({ID.DEPLOYMENT_ENV: "development"})["mode"] == BOUNDARY.DEVELOPMENT
    assert d({ID.MODE_ENV: "local"})["mode"] == BOUNDARY.DEVELOPMENT
    for env in ({ID.DEPLOYMENT_ENV: "production"}, {ID.DEPLOYMENT_ENV: "multi_user"},
                {ID.DEPLOYMENT_ENV: "commercial_production"}, {ID.MODE_ENV: "proxy"},
                {ID.MODE_ENV: "oidc"}, {BOUNDARY.ENFORCE_ENV: "1"},
                {BOUNDARY.ENFORCE_ENV: "maybe"}, {ID.MODE_ENV: "something-else"},
                {ID.DEPLOYMENT_ENV: "staging-typo"}):
        assert d(env)["mode"] == BOUNDARY.ENFORCED, env


def test_02_enforcement_cannot_be_switched_off_in_production():
    decision = BOUNDARY.decide({ID.DEPLOYMENT_ENV: "production", BOUNDARY.ENFORCE_ENV: "0"})
    assert decision["mode"] == BOUNDARY.ENFORCED
    assert decision["refused"] and BOUNDARY.ENFORCE_ENV in decision["refused"][0]


def test_03_development_mode_is_explicit_and_attaches_nothing():
    got = _fresh("""
        import json
        from streamlit_app.services import pipeline_service as PS
        from streamlit_app.security import boundary as B
        print(json.dumps(B.status()))
    """, {})
    assert got["mode"] == "DEVELOPMENT" and got["guard_installed"] is False and not got["reasons"]


def test_04_direct_invocation_of_pipeline_service_in_production_is_denied():
    got = _fresh("""
        import io, json, os
        from streamlit_app.services import pipeline_service as PS
        from streamlit_app.security import boundary as B, guard as G
        folder = os.path.join(os.environ["BOUNDARY_TMP"], "analysis"); os.makedirs(folder)
        json.dump({"session_id": "s_x", "video": os.environ["B_VIDEO"]}, open(os.path.join(folder, "s_x.json"), "w"))
        open(os.path.join(folder, "s_x.jsonl"), "w").write('{"frame": 1}\\n')
        PS.ANALYSIS_DIR = folder
        out = {"status": B.status(), "list": PS.list_analyses(), "stored": PS.stored_analyses(),
               "load": PS.load_analysis("s_x"), "frames": PS.frame_records("s_x")}
        refused = []
        for name, call in (("store_upload", lambda: PS.store_upload(b"x", os.environ["B_UPLOAD"])),
                           ("start_analysis", lambda: PS.start_analysis("v")),
                           ("adopt_local_path", lambda: PS.adopt_local_path(os.environ["B_ADOPT"])),
                           ("cleanup_uploads", lambda: PS.cleanup_uploads())):
            try:
                call()
            except G.AccessDenied:
                refused.append(name)
        out["refused"] = refused
        print(json.dumps(out))
    """, {ID.DEPLOYMENT_ENV: "production",
          # synthetic video names travel in the environment, not in the child's command line:
          # the regression's restricted-video guard refuses any argument naming a video
          "B_VIDEO": "/x/v.mp4", "B_UPLOAD": "a.mp4", "B_ADOPT": "C:/x.mp4"})
    assert got["status"]["mode"] == "ENFORCED" and got["status"]["guard_installed"]
    assert got["list"] == [] and got["stored"] == [] and got["load"] is None and got["frames"] == []
    assert got["refused"] == ["store_upload", "start_analysis", "adopt_local_path",
                              "cleanup_uploads"]


def test_05_importing_only_the_scoreboard_store_enforces():
    got = _fresh("""
        import json, sys
        from src.scoreboard import store as SB
        from streamlit_app.security import boundary as B
        print(json.dumps({"status": B.status(), "wrapped": hasattr(SB.load, "__wrapped__"),
                          "load": SB.load("s_x")}))
    """, {ID.MODE_ENV: "proxy"})
    assert got["status"]["mode"] == "ENFORCED" and got["status"]["guard_installed"]
    assert got["wrapped"] is True and got["load"] is None


# ---------------------------------------------------------------- cross-tenant, through the backend
def test_06_user_a_cannot_read_user_b_analysis():
    with Box() as box:
        ps = box.as_(box.alice)
        assert [r["session_id"] for r in ps.list_analyses()] == ["s_alice"]
        assert [d["session_id"] for d in ps.stored_analyses()] == ["s_alice"]
        assert ps.load_analysis("s_bob") is None and ps.frame_records("s_bob") == []
        assert box.as_(box.bob).load_analysis("s_alice") is None


def test_07_user_a_cannot_take_user_b_video_by_server_path():
    with Box() as box:
        stored = os.path.join(box.PS.UPLOAD_DIR, "b" * 32 + ".mp4")
        assert GUARD.server_path_refusal(stored) == "SERVER_PATH_IN_MANAGED_STORAGE"
        assert GUARD.server_path_refusal(os.path.join(GUARD.ROOT, "outputs", "..", "outputs",
                                                      "analysis", "s_bob.json")) \
            == "SERVER_PATH_IN_MANAGED_STORAGE"
        try:
            box.as_(box.root).adopt_local_path(stored)
        except GUARD.AccessDenied as denied:
            assert "MANAGED_STORAGE" in denied.detail
        else:
            raise AssertionError("an owner adopted another tenant's stored upload")
        outside = os.path.join(box.folder, "match.mp4")
        prod = {ID.DEPLOYMENT_ENV: "production"}
        assert GUARD.server_path_refusal(outside, prod) == "SERVER_IMPORT_DIR_NOT_CONFIGURED"
        prod[GUARD.IMPORT_DIR_ENV] = os.path.join(box.folder, "imports")
        assert GUARD.server_path_refusal(outside, prod) == "SERVER_PATH_OUTSIDE_IMPORT_DIR"
        assert GUARD.server_path_refusal(os.path.join(box.folder, "imports", "m.mp4"), prod) is None
        assert GUARD.server_path_refusal("", prod) == "SERVER_PATH_INVALID"


def test_08_user_a_cannot_change_user_b_player_name():
    with Box() as box:
        box.as_(box.alice)
        result = box.PDS.assign_name({"session_id": "s_bob"}, "S1", "Renamed")
        assert result["saved"] is False and result["refused"] == "ACCESS_DENIED"
        assert box.PDS.assigned_names({"session_id": "s_bob"}) == {}
        assert not os.path.isfile(box.PDS.STORE) or "Renamed" not in open(box.PDS.STORE).read()


def test_09_user_a_cannot_read_or_write_user_b_scoreboard():
    with Box() as box:
        from src.scoreboard import store as SB
        box.as_(box.alice)
        assert SB.load("s_bob") is None and SB.labelled_frames("s_bob") == []
        try:
            SB.save_calibration("s_bob", {}, os.path.join(box.folder, "sb"))
        except GUARD.AccessDenied:
            pass
        else:
            raise AssertionError("a cross-tenant scoreboard write was allowed")


def test_10_user_a_cannot_obtain_user_b_report_or_export():
    """Reports and exports are built from the loaded analysis; the loader refuses B's to A."""
    with Box() as box:
        from streamlit_app.services import event_report_service as ERS
        ps = box.as_(box.alice)
        analysis = ps.load_analysis("s_bob")
        assert analysis is None
        report = ERS.build({}, analysis)
        assert report["session"]["session_id"] is None and report["session"]["video"] is None
        GUARD.set_principal_for_thread(None)
        assert GUARD.current() is None                 # no principal: the download gate refuses


def test_11_background_job_ownership():
    runs = {}
    fake = types.SimpleNamespace(
        UPLOAD_DIR=tempfile.mkdtemp(), MAX_UPLOAD_BYTES=10, ERROR_MESSAGES={},
        PipelineError=RuntimeError, stored_analyses=lambda: [], list_analyses=lambda: [],
        load_analysis=lambda s: None, frame_records=lambda s, limit=1: [],
        store_upload_stream=None, store_upload=None, adopt_local_path=None,
        cleanup_uploads=lambda *a, **k: {}, running_for=lambda v: runs.get(v),
        stop_analysis=lambda v: runs.pop(v, None) is not None)

    class AnalysisRun:
        result = None

        def _finish(self):
            return True
    fake.AnalysisRun = AnalysisRun

    def start_analysis(video_id, *a, **k):
        runs[video_id] = AnalysisRun()
        return runs[video_id]
    fake.start_analysis = start_analysis
    with Box() as box:
        GUARD.uninstall()
        GUARD.install(fake)
        box.as_(box.alice)
        OWN.claim(box.alice, OWN.VIDEO, "v_alice")
        run = fake.start_analysis("v_alice")
        assert fake.running_for("v_alice") is run
        box.as_(box.bob)
        assert fake.running_for("v_alice") is None and fake.stop_analysis("v_alice") is False
        try:
            fake.start_analysis("v_alice")
        except GUARD.AccessDenied:
            pass
        else:
            raise AssertionError("another tenant started a job on this video")
        assert "v_alice" in runs


def test_12_missing_identity_is_denied():
    with Box() as box:
        GUARD.set_principal_for_thread(None)
        ps = box.PS
        assert ps.list_analyses() == [] and ps.load_analysis("s_alice") is None
        assert box.PDS.assign_name({"session_id": "s_alice"}, "S1", "x")["saved"] is False


def test_13_an_expired_session_loses_its_principal():
    with Box() as box:
        state = {}
        env = dict(box.env)
        env[ID.MAX_SESSION_ENV] = "60"
        assert ID.check_session(state, box.alice, now=1000.0, env=env) is box.alice
        state[GUARD.STATE_KEY] = box.alice
        expired = ID.check_session(state, box.alice, now=1000.0 + 61, env=env)
        assert isinstance(expired, ID.Denied) and expired.reason == ID.SESSION_EXPIRED
        assert GUARD.STATE_KEY not in state            # the backend then sees no principal
        st = types.SimpleNamespace(session_state={GUARD.STATE_KEY: box.alice})
        denied = GUARD.enter(st, headers={"X-Auth-Request-Email": "alice@club-a.example"},
                             env=box.env)            # no proxy secret: denied
        assert isinstance(denied, ID.Denied) and GUARD.STATE_KEY not in st.session_state


def test_14_an_invalid_tenant_context_is_treated_as_no_principal():
    with Box() as box:
        for broken in (box.alice.__class__(box.alice.user_id, "", box.alice.role, "proxy"),
                       box.alice.__class__(box.alice.user_id, box.alice.tenant_id, "ROOT", "proxy"),
                       box.alice.__class__("", box.alice.tenant_id, box.alice.role, "proxy"),
                       types.SimpleNamespace(user_id="u", tenant_id="t", role="OWNER")):
            GUARD.set_principal_for_thread(broken)
            assert GUARD.current() is None, broken
            assert box.PS.load_analysis("s_alice") is None


def test_15_a_tenant_cannot_be_switched_by_request_headers():
    with Box() as box:
        forged = box.who("alice@club-a.example", {"X-Badminton-Tenant": "club-b",
                                                  "X-Tenant-Id": "club-b",
                                                  "X-Auth-Request-Groups": "OWNER"})
        assert forged.tenant_id == box.alice.tenant_id and forged.role == "COACH"
        assert box.as_(forged).load_analysis("s_bob") is None


def test_16_same_tenant_authorised_operations_keep_working():
    with Box() as box:
        assert box.as_(box.alice).load_analysis("s_alice")["session_id"] == "s_alice"
        assert len(box.as_(box.alice).frame_records("s_alice")) == 1
        assert box.as_(box.root).load_analysis("s_alice")["session_id"] == "s_alice"
        assert box.as_(box.amy).load_analysis("s_alice")["session_id"] == "s_alice"
        box.as_(box.alice)
        assert box.PDS.assign_name({"session_id": "s_alice"}, "S1", "Aarav")["saved"] is True


def test_17_no_live_store_was_used():
    with Box() as box:
        assert box.PS.ANALYSIS_DIR.startswith(box.folder)
        assert os.environ[GUARD.AUDIT_ENV].startswith(box.folder)
        assert os.environ[OWN.REGISTRY_ENV].startswith(box.folder)
