"""
Authentication boundary, authorisation and tenant isolation
(BADMINTON-PRODUCTION-HARDENING-002, phases A4-A6).

Everything here runs against temporary folders. No production user, role file or ownership
record is created: the role mappings below are test fixtures written to a temp directory.

What a pass means: the identity resolver fails closed, the storage wrappers enforce
ownership server-side, and one tenant cannot read another's analysis through the functions
the pages call. It does not test a real identity provider or a real proxy.
"""
from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.security import guard as GUARD                        # noqa: E402
from streamlit_app.security import identity as ID                        # noqa: E402
from streamlit_app.security import ownership as OWN                      # noqa: E402
from streamlit_app.security import policy as POLICY                      # noqa: E402

# No test in this module may write to the live audit log or ownership registry: both default
# to a temporary folder for the whole module, and individual tests redirect them again.
_MODULE_TMP = tempfile.mkdtemp(prefix="access_module_")
os.environ.setdefault(GUARD.AUDIT_ENV, os.path.join(_MODULE_TMP, "audit.jsonl"))
os.environ.setdefault(OWN.REGISTRY_ENV, os.path.join(_MODULE_TMP, "ownership.json"))

SECRET = "s" * 40
MP4 = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 64


def _roles(folder):
    path = os.path.join(folder, "roles.json")
    with open(path, "w", encoding="utf-8") as handle:
        json.dump({"users": {
            "alice@club-a.example": {"role": "COACH", "tenant": "club-a"},
            "amy@club-a.example": {"role": "VIEWER", "tenant": "club-a"},
            "adam@club-a.example": {"role": "ANALYST", "tenant": "club-a"},
            "bob@club-b.example": {"role": "COACH", "tenant": "club-b"},
            "root@club-a.example": {"role": "OWNER", "tenant": "club-a"},
            "broken@club-a.example": {"role": "SUPERUSER", "tenant": "club-a"},
            "nowhere@club-a.example": {"role": "COACH", "tenant": ""}}}, handle)
    return path


def _env(folder, **extra):
    env = {ID.MODE_ENV: "proxy", ID.PROXY_SECRET_ENV: SECRET,
           ID.ROLES_FILE_ENV: _roles(folder)}
    env.update(extra)
    return env


def _proxy(user, secret=SECRET):
    return {"X-Badminton-Proxy-Secret": secret, "X-Auth-Request-Email": user}


def _who(folder, user):
    principal = ID.resolve(_proxy(user), _env(folder))
    assert isinstance(principal, ID.Principal), principal
    return principal


class _Sandbox:
    """A fake pipeline_service over temp folders, with the guard installed on it."""

    def __init__(self):
        self.folder = tempfile.mkdtemp(prefix="access_")
        self.old = {k: os.environ.get(k) for k in (OWN.REGISTRY_ENV, GUARD.AUDIT_ENV,
                                                   "BADMINTON_UPLOAD_STAGING_DIR")}
        os.environ[OWN.REGISTRY_ENV] = os.path.join(self.folder, "ownership.json")
        os.environ[GUARD.AUDIT_ENV] = os.path.join(self.folder, "audit.jsonl")
        os.environ["BADMINTON_UPLOAD_STAGING_DIR"] = os.path.join(self.folder, "staging")
        analyses = {"s_alice": {"session_id": "s_alice", "video": "a.mp4"},
                    "s_bob": {"session_id": "s_bob", "video": "b.mp4"},
                    "s_legacy": {"session_id": "s_legacy", "video": "old.mp4"}}
        service = types.SimpleNamespace()
        service.UPLOAD_DIR = os.path.join(self.folder, "uploads")
        service.MAX_UPLOAD_BYTES = 1 << 20
        service.ERROR_MESSAGES = {"VIDEO_INVALID": "", "VIDEO_TOO_LARGE": "",
                                  "VIDEO_TYPE_REFUSED": ""}

        class PipelineError(RuntimeError):
            def __init__(self, code, detail=""):
                super().__init__(code)
                self.code, self.detail = code, detail

        class AnalysisRun:
            def __init__(self, video_id):
                self.video_id, self.result = video_id, None

            def _finish(self):
                return {"ok": True, "result": self.result}

        runs = {}
        service.PipelineError, service.AnalysisRun = PipelineError, AnalysisRun
        service.stored_analyses = lambda: list(analyses.values())
        service.list_analyses = lambda: [{"session_id": k} for k in analyses]
        service.load_analysis = lambda sid: analyses.get(sid)
        service.frame_records = lambda sid, limit=10: [{"frame": 1}] if sid in analyses else []
        service.store_upload_stream = lambda uploaded, chunk=0: {"unsafe": True}
        service.store_upload = lambda data, filename: {"unsafe": True}
        service.adopt_local_path = lambda path: {"video_id": "v_local", "path": path}

        def start_analysis(video_id, *a, **k):
            runs[video_id] = AnalysisRun(video_id)
            return runs[video_id]
        service.start_analysis = start_analysis
        service.running_for = lambda video_id: runs.get(video_id)
        service.stop_analysis = lambda video_id: runs.pop(video_id, None) is not None
        service.cleanup_uploads = lambda *a, **k: {"removed": ["x"], "kept": []}
        self.service, self.analyses, self.runs = service, analyses, runs
        GUARD.uninstall()
        GUARD.install(service)
        self.alice, self.bob = _who(self.folder, "alice@club-a.example"), \
            _who(self.folder, "bob@club-b.example")
        self.amy, self.adam = _who(self.folder, "amy@club-a.example"), \
            _who(self.folder, "adam@club-a.example")
        self.root = _who(self.folder, "root@club-a.example")
        OWN.claim(self.alice, OWN.ANALYSIS, "s_alice")
        OWN.claim(self.bob, OWN.ANALYSIS, "s_bob")

    def as_(self, principal):
        GUARD.set_principal_for_thread(principal)
        return self.service

    def close(self):
        GUARD.set_principal_for_thread(None)
        GUARD.uninstall()
        for key, value in self.old.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def audit(self):
        path = os.environ[GUARD.AUDIT_ENV]
        if not os.path.isfile(path):
            return []
        with open(path, encoding="utf-8") as handle:
            return [json.loads(line) for line in handle if line.strip()]


def _with_sandbox(test):
    def run():
        box = _Sandbox()
        try:
            test(box)
        finally:
            box.close()
    run.__name__ = test.__name__
    run.__doc__ = test.__doc__
    return run


# ------------------------------------------------------------------ authentication
def test_01_an_unset_or_unknown_auth_mode_is_denied():
    for env in ({}, {ID.MODE_ENV: ""}, {ID.MODE_ENV: "none"}, {ID.MODE_ENV: "disabled"}):
        outcome = ID.resolve({"X-Auth-Request-Email": "alice@club-a.example"}, env)
        assert isinstance(outcome, ID.Denied)
        assert outcome.reason == ID.AUTH_PROVIDER_CONFIGURATION_REQUIRED


def test_02_proxy_mode_needs_a_configured_secret_of_real_length():
    folder = tempfile.mkdtemp()
    for secret in ("", "short"):
        env = _env(folder, **{ID.PROXY_SECRET_ENV: secret})
        outcome = ID.resolve(_proxy("alice@club-a.example", secret), env)
        assert isinstance(outcome, ID.Denied) and outcome.reason == ID.PROXY_SECRET_MISSING


def test_03_identity_headers_without_the_proxy_secret_are_refused():
    """A request that reaches the app directly cannot claim to be someone."""
    folder = tempfile.mkdtemp()
    for headers in ({"X-Auth-Request-Email": "alice@club-a.example"},
                    _proxy("alice@club-a.example", "w" * 40),
                    _proxy("alice@club-a.example", SECRET[:-1]),
                    {"X-Forwarded-User": "root@club-a.example",
                     "X-Badminton-Proxy-Secret": ""}):
        outcome = ID.resolve(headers, _env(folder))
        assert isinstance(outcome, ID.Denied) and outcome.reason == ID.PROXY_SECRET_MISMATCH


def test_04_a_valid_proxy_request_resolves_to_an_opaque_principal():
    folder = tempfile.mkdtemp()
    alice = _who(folder, "Alice@Club-A.example")
    assert alice.role == "COACH" and alice.user_id.startswith("u_")
    assert "alice" not in alice.user_id and "club" not in alice.tenant_id
    assert alice.user_id == _who(folder, "alice@club-a.example").user_id


def test_05_no_role_mapping_or_an_unlisted_or_malformed_user_is_denied():
    folder = tempfile.mkdtemp()
    env = _env(folder)
    env.pop(ID.ROLES_FILE_ENV)
    assert ID.resolve(_proxy("alice@club-a.example"), env).reason == ID.ROLE_MAPPING_MISSING
    for user in ("mallory@elsewhere.example", "broken@club-a.example",
                 "nowhere@club-a.example"):
        outcome = ID.resolve(_proxy(user), _env(folder))
        assert isinstance(outcome, ID.Denied) and outcome.reason == ID.USER_NOT_AUTHORISED
    assert ID.resolve({"X-Badminton-Proxy-Secret": SECRET}, _env(folder)).reason \
        == ID.NO_IDENTITY_HEADER


def test_06_local_mode_is_refused_in_production_and_off_loopback():
    assert isinstance(ID.resolve({}, {ID.MODE_ENV: "local"}, server_address="127.0.0.1"),
                      ID.Principal)
    for env, address in (({ID.MODE_ENV: "local"}, "0.0.0.0"),
                         ({ID.MODE_ENV: "local"}, None),
                         ({ID.MODE_ENV: "local", ID.DEPLOYMENT_ENV: "commercial_production"},
                          "127.0.0.1")):
        outcome = ID.resolve({}, env, server_address=address)
        assert isinstance(outcome, ID.Denied) and outcome.reason == ID.LOCAL_MODE_REFUSED


def test_07_oidc_mode_fails_closed_without_a_signed_in_verified_user():
    folder = tempfile.mkdtemp()
    env = _env(folder, **{ID.MODE_ENV: "oidc"})
    assert ID.resolve({}, env, oidc_user=None).reason == ID.OIDC_NOT_AVAILABLE
    assert ID.resolve({}, env, oidc_user={"is_logged_in": False}).reason == ID.NOT_SIGNED_IN
    unverified = {"is_logged_in": True, "email": "alice@club-a.example",
                  "email_verified": False}
    assert ID.resolve({}, env, oidc_user=unverified).reason == ID.USER_NOT_AUTHORISED
    good = {"is_logged_in": True, "email": "alice@club-a.example", "email_verified": True}
    assert isinstance(ID.resolve({}, env, oidc_user=good), ID.Principal)
    # proxy headers are ignored in oidc mode
    assert ID.resolve(_proxy("root@club-a.example"), env, oidc_user=None).reason \
        == ID.OIDC_NOT_AVAILABLE


def test_08_sessions_expire_on_idle_and_absolute_limits_and_state_is_cleared():
    folder = tempfile.mkdtemp()
    alice = _who(folder, "alice@club-a.example")
    env = {ID.MAX_SESSION_ENV: "100", ID.IDLE_SESSION_ENV: "10"}
    state = {"loaded_analysis": "s_alice"}
    assert ID.check_session(state, alice, now=1000.0, env=env) is alice
    assert ID.check_session(state, alice, now=1005.0, env=env) is alice
    expired = ID.check_session(state, alice, now=1016.0, env=env)
    assert isinstance(expired, ID.Denied) and expired.reason == ID.SESSION_EXPIRED
    assert state == {}, "an expired session keeps nothing it had loaded"
    state = {}
    ID.check_session(state, alice, now=0.0, env=env)
    for tick in range(1, 12):
        outcome = ID.check_session(state, alice, now=tick * 9.0, env=env)
    assert isinstance(ID.check_session(state, alice, now=101.0, env=env), ID.Denied)
    assert isinstance(outcome, ID.Principal)


def test_09_a_session_that_changes_user_starts_empty():
    folder = tempfile.mkdtemp()
    alice, bob = _who(folder, "alice@club-a.example"), _who(folder, "bob@club-b.example")
    state = {}
    ID.check_session(state, alice, now=0.0)
    state["analysis"] = {"session_id": "s_alice"}
    assert ID.check_session(state, bob, now=1.0) is bob
    assert "analysis" not in state


# ------------------------------------------------------------------ authorisation
def test_10_an_unknown_role_has_no_permissions():
    for role in ("", None, "SUPERUSER", "owner", "Coach"):
        assert not POLICY.permissions(role)
    assert POLICY.can("VIEWER", POLICY.VIEW_OWN)
    assert not POLICY.can("VIEWER", POLICY.UPLOAD_VIDEO)
    assert not POLICY.can("COACH", POLICY.MANAGE_USERS)
    assert not POLICY.can("ANALYST", POLICY.EDIT_METADATA)
    assert not POLICY.can("COACH", POLICY.USE_SERVER_PATH)


@_with_sandbox
def test_11_one_tenant_cannot_list_load_or_read_frames_of_another(box):
    as_bob = box.as_(box.bob)
    assert [d["session_id"] for d in as_bob.stored_analyses()] == ["s_bob"]
    assert [r["session_id"] for r in as_bob.list_analyses()] == ["s_bob"]
    assert as_bob.load_analysis("s_alice") is None
    assert as_bob.frame_records("s_alice") == []
    assert as_bob.load_analysis("s_bob")["session_id"] == "s_bob"
    denied = [r for r in box.audit() if r["outcome"] == "DENIED"]
    assert {r["action"] for r in denied} >= {"load_analysis", "frame_records"}


@_with_sandbox
def test_12_a_foreign_record_is_indistinguishable_from_a_missing_one(box):
    as_bob = box.as_(box.bob)
    assert as_bob.load_analysis("s_alice") == as_bob.load_analysis("does_not_exist")
    assert as_bob.frame_records("s_alice") == as_bob.frame_records("does_not_exist")


@_with_sandbox
def test_13_same_tenant_sees_by_role_and_unassigned_records_need_the_permission(box):
    assert box.as_(box.amy).load_analysis("s_alice") is not None      # VIEWER, same tenant
    assert box.as_(box.amy).load_analysis("s_legacy") is None         # unassigned
    assert box.as_(box.alice).load_analysis("s_legacy") is None       # COACH cannot either
    assert box.as_(box.root).load_analysis("s_legacy") is not None    # OWNER can
    assert box.as_(box.root).load_analysis("s_bob") is None, "OWNER of A is not OWNER of B"


@_with_sandbox
def test_14_with_no_principal_everything_is_denied(box):
    service = box.as_(None)
    assert service.stored_analyses() == [] and service.list_analyses() == []
    assert service.load_analysis("s_alice") is None
    for call in (lambda: service.store_upload(MP4, "a.mp4"),
                 lambda: service.start_analysis("v"),
                 lambda: service.adopt_local_path("C:/x.mp4"),
                 lambda: service.cleanup_uploads()):
        try:
            call()
        except GUARD.AccessDenied:
            continue
        raise AssertionError("an anonymous call was allowed")


@_with_sandbox
def test_15_vertical_escalation_is_refused(box):
    """A viewer cannot upload or run; a coach cannot read server paths or clean up."""
    for principal, call in (
            (box.amy, lambda s: s.store_upload(MP4, "a.mp4")),
            (box.amy, lambda s: s.start_analysis("v")),
            (box.alice, lambda s: s.adopt_local_path("C:/Windows/win.ini")),
            (box.alice, lambda s: s.cleanup_uploads()),
            (box.adam, lambda s: s.adopt_local_path("/etc/passwd"))):
        try:
            call(box.as_(principal))
        except GUARD.AccessDenied:
            continue
        raise AssertionError("%s was allowed an action above its role" % principal.role)
    assert box.as_(box.root).cleanup_uploads()["removed"] == ["x"]


@_with_sandbox
def test_16_an_upload_is_owned_and_only_its_owner_can_analyse_it(box):
    stored = box.as_(box.alice).store_upload(MP4, "match.mp4")
    assert "unsafe" not in stored, "the shared-file implementation must not be reached"
    assert os.path.isfile(stored["path"])
    try:
        box.as_(box.bob).start_analysis(stored["video_id"])
    except GUARD.AccessDenied:
        pass
    else:
        raise AssertionError("another tenant started an analysis of this upload")
    run = box.as_(box.alice).start_analysis(stored["video_id"])
    assert box.as_(box.bob).running_for(stored["video_id"]) is None
    assert box.as_(box.bob).stop_analysis(stored["video_id"]) is False
    assert box.as_(box.alice).running_for(stored["video_id"]) is run


@_with_sandbox
def test_17_a_finished_analysis_belongs_to_whoever_started_it(box):
    stored = box.as_(box.alice).store_upload(MP4, "match.mp4")
    run = box.as_(box.alice).start_analysis(stored["video_id"])
    box.analyses["s_new"] = {"session_id": "s_new"}
    run.result = box.analyses["s_new"]
    box.as_(box.bob)                       # someone else happens to be the active thread
    run._finish()
    assert box.as_(box.alice).load_analysis("s_new") is not None
    assert box.as_(box.bob).load_analysis("s_new") is None


@_with_sandbox
def test_18_identical_bytes_from_two_tenants_share_no_analysis(box):
    first = box.as_(box.alice).store_upload(MP4, "a.mp4")
    second = box.as_(box.bob).store_upload(MP4, "b.mp4")
    assert first["video_id"] == second["video_id"] and first["upload_id"] != second["upload_id"]
    assert OWN.is_owner(box.alice, OWN.VIDEO, first["video_id"])
    assert OWN.is_owner(box.bob, OWN.VIDEO, first["video_id"])
    assert not OWN.is_owner(box.bob, OWN.UPLOAD, first["upload_id"])
    assert box.as_(box.bob).load_analysis("s_alice") is None


@_with_sandbox
def test_19_refused_uploads_map_to_known_error_codes_and_leave_nothing_behind(box):
    service = box.as_(box.alice)
    for data, name, code in ((b"MZ" + b"\x00" * 64, "evil.mp4", "VIDEO_INVALID"),
                             (MP4, "evil.exe", "VIDEO_TYPE_REFUSED"),
                             (MP4, "../../evil.php", "VIDEO_TYPE_REFUSED"),
                             (MP4 + b"\x00" * (1 << 20), "big.mp4", "VIDEO_TOO_LARGE"),
                             (b"", "empty.mp4", "VIDEO_INVALID")):
        try:
            service.store_upload(data, name)
        except service.PipelineError as error:
            assert error.code == code, (name, error.code)
        else:
            raise AssertionError("%s was accepted" % name)
    staging = os.environ["BADMINTON_UPLOAD_STAGING_DIR"]
    left = [f for _r, _d, files in os.walk(staging) for f in files] \
        if os.path.isdir(staging) else []
    assert left == [], left
    assert not os.path.isdir(box.service.UPLOAD_DIR) or os.listdir(box.service.UPLOAD_DIR) == []


@_with_sandbox
def test_20_only_manage_users_may_assign_an_unowned_record(box):
    for principal in (box.alice, box.amy, box.adam):
        try:
            OWN.assign(principal, OWN.ANALYSIS, "s_legacy", principal.tenant_id,
                       principal.user_id)
        except PermissionError:
            continue
        raise AssertionError("%s assigned ownership" % principal.role)
    assert OWN.unassigned(OWN.ANALYSIS, ["s_alice", "s_legacy"]) == ["s_legacy"]
    OWN.assign(box.root, OWN.ANALYSIS, "s_legacy", box.alice.tenant_id, box.alice.user_id)
    assert box.as_(box.alice).load_analysis("s_legacy") is not None
    assert box.as_(box.bob).load_analysis("s_legacy") is None


@_with_sandbox
def test_21_the_audit_log_carries_no_address_secret_or_file_name(box):
    box.as_(box.bob).load_analysis("s_alice")
    box.as_(box.alice).store_upload(MP4, "secret-match-name.mp4")
    try:
        box.as_(box.amy).store_upload(MP4, "a.mp4")
    except GUARD.AccessDenied:
        pass
    text = open(os.environ[GUARD.AUDIT_ENV], encoding="utf-8").read()
    assert text.strip()
    for needle in ("@", "club-a", "club-b", SECRET, "secret-match-name", ".example"):
        assert needle not in text, needle


def test_22_the_registry_survives_concurrent_claims_without_losing_any():
    import threading
    box = _Sandbox()
    try:
        errors = []

        def worker(index):
            try:
                who = box.alice if index % 2 else box.bob
                for item in range(10):
                    OWN.claim(who, OWN.UPLOAD, "u_%d_%d" % (index, item))
            except Exception as exc:                                      # noqa: BLE001
                errors.append(exc)
        threads = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        assert not errors, errors
        with open(os.environ[OWN.REGISTRY_ENV], encoding="utf-8") as handle:
            resources = json.load(handle)["resources"]
        assert sum(1 for key in resources if key.startswith("upload:u_")) == 80
    finally:
        box.close()


def test_23_the_secure_entry_renders_nothing_of_the_dashboard_when_denied():
    """Rendered through Streamlit: an unconfigured deployment shows the closed page only."""
    from streamlit.testing.v1 import AppTest
    saved = {k: os.environ.pop(k, None) for k in (ID.MODE_ENV, ID.PROXY_SECRET_ENV,
                                                  ID.ROLES_FILE_ENV)}
    try:
        for mode in (None, "proxy", "oidc", "nonsense"):
            if mode is None:
                os.environ.pop(ID.MODE_ENV, None)
            else:
                os.environ[ID.MODE_ENV] = mode
            at = AppTest.from_file(os.path.join(ROOT, "streamlit_app", "dashboard",
                                                "secure_app.py"), default_timeout=180)
            at.run()
            assert not at.exception, at.exception
            assert len(at.error) == 1 and at.error[0].icon == "🔒", mode
            assert len(at.sidebar) == 0 and not at.button and not at.markdown, mode
            assert not at.session_state.filtered_state.get(GUARD.STATE_KEY)
    finally:
        os.environ.pop(ID.MODE_ENV, None)
        for key, value in saved.items():
            if value is not None:
                os.environ[key] = value
        GUARD.uninstall()


def test_24_the_real_pipeline_service_exposes_every_function_the_guard_wraps():
    """If the service renames one of these, the guard must fail loudly, not skip it."""
    from streamlit_app.services import pipeline_service as PS
    try:
        originals = GUARD.install(PS)
        assert GUARD.installed() and len(originals) == 11
        GUARD.set_principal_for_thread(None)
        assert PS.list_analyses() == [] and PS.stored_analyses() == []
        assert PS.load_analysis("anything") is None
    finally:
        GUARD.uninstall()
    assert not GUARD.installed()
    assert PS.load_analysis is originals["load_analysis"]


def test_25_a_local_operator_on_loopback_reaches_the_unchanged_dashboard():
    """The allowed path: the gate passes, the guard is installed, and app.py renders."""
    from streamlit import config
    from streamlit.testing.v1 import AppTest
    folder = tempfile.mkdtemp(prefix="access_ok_")
    saved = {k: os.environ.get(k) for k in (ID.MODE_ENV, ID.DEPLOYMENT_ENV, OWN.REGISTRY_ENV,
                                            GUARD.AUDIT_ENV)}
    previous = config.get_option("server.address")
    try:
        os.environ[ID.MODE_ENV] = "local"
        os.environ.pop(ID.DEPLOYMENT_ENV, None)
        os.environ[OWN.REGISTRY_ENV] = os.path.join(folder, "ownership.json")
        os.environ[GUARD.AUDIT_ENV] = os.path.join(folder, "audit.jsonl")
        config.set_option("server.address", "127.0.0.1")
        at = AppTest.from_file(os.path.join(ROOT, "streamlit_app", "dashboard",
                                            "secure_app.py"), default_timeout=300)
        at.run()
        assert not at.exception, at.exception
        assert not [e for e in at.error if e.icon == "🔒"]
        assert len(at.markdown) > 3, "the dashboard itself rendered"
        principal = at.session_state.filtered_state.get(GUARD.STATE_KEY)
        assert principal is not None and principal.role == "OWNER"
        assert GUARD.installed()
    finally:
        config.set_option("server.address", previous)
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        GUARD.uninstall()
