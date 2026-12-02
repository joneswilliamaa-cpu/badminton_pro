"""
Least-privilege authorization, BADMINTON-PRODUCTION-READINESS-006, workstream C4.

Every role against every permission, through the real policy and the real backend:

  * the approved role matrix is pinned: ADMIN has every permission except manage_users
    (owner decision 20, patch P11); OWNER alone manages users;
  * owner-only operations (assigning an owner to an unowned record) refuse ADMIN;
  * no role of one tenant reads, renames, edits a scoreboard of, or exports another tenant's
    analysis, through direct service calls (no UI involved);
  * roles cannot be raised by headers or claims; unknown, malformed, missing and revoked
    identities and expired sessions get nothing;
  * denied administrative actions are recorded in the audit log.

All storage is temporary; the live stores are never touched.
"""
from __future__ import annotations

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

SECRET = "r" * 40
ROLES = ("OWNER", "ADMIN", "COACH", "ANALYST", "VIEWER")
USERS = {"%s@club-a.example" % r.lower(): {"role": r, "tenant": "club-a"} for r in ROLES}
USERS.update({"%s@club-b.example" % r.lower(): {"role": r, "tenant": "club-b"} for r in ROLES})

# THE APPROVED MATRIX (owner decision 20, round 006). A change here is a policy change.
MATRIX = {
    "upload_video":                {"OWNER", "ADMIN", "COACH", "ANALYST"},
    "run_analysis":                {"OWNER", "ADMIN", "COACH", "ANALYST"},
    "view_own_analyses":           {"OWNER", "ADMIN", "COACH", "ANALYST", "VIEWER"},
    "view_tenant_analyses":        {"OWNER", "ADMIN", "COACH", "ANALYST", "VIEWER"},
    "delete_own_upload":           {"OWNER", "ADMIN", "COACH", "ANALYST"},
    "export_report":               {"OWNER", "ADMIN", "COACH", "ANALYST"},
    "use_ai_coach":                {"OWNER", "ADMIN", "COACH", "ANALYST", "VIEWER"},
    "edit_match_metadata":         {"OWNER", "ADMIN", "COACH"},
    "manage_users":                {"OWNER"},
    "view_administrative_records": {"OWNER", "ADMIN"},
    "view_unassigned_records":     {"OWNER", "ADMIN"},
    "analyse_server_side_path":    {"OWNER", "ADMIN"},
}


class Box:
    def __enter__(self):
        from streamlit_app.services import pipeline_service as PS
        from streamlit_app.services import player_display_service as PDS
        self.PS, self.PDS = PS, PDS
        self.folder = tempfile.mkdtemp(prefix="authz006_")
        from streamlit_app.security import upload_staging as STAGING
        self.saved_env = {k: os.environ.get(k) for k in (OWN.REGISTRY_ENV, GUARD.AUDIT_ENV,
                                                         STAGING.STAGING_ENV)}
        os.environ[OWN.REGISTRY_ENV] = os.path.join(self.folder, "ownership.json")
        os.environ[GUARD.AUDIT_ENV] = os.path.join(self.folder, "audit.jsonl")
        # uploads are staged in the temporary folder too (same drive as the store), never in
        # the live outputs/uploads/staging
        os.environ[STAGING.STAGING_ENV] = os.path.join(self.folder, "staging")
        self.saved = {"STORE": PDS.STORE, "ANALYSIS_DIR": PS.ANALYSIS_DIR, "UPLOAD_DIR": PS.UPLOAD_DIR}
        PDS.STORE = os.path.join(self.folder, "player_names.json")
        PS.ANALYSIS_DIR = os.path.join(self.folder, "analysis")
        os.makedirs(PS.ANALYSIS_DIR)
        for sid in ("s_a", "s_b", "s_legacy"):
            json.dump({"session_id": sid, "video": "v", "frames": 1},
                      open(os.path.join(PS.ANALYSIS_DIR, sid + ".json"), "w", encoding="utf-8"))
            open(os.path.join(PS.ANALYSIS_DIR, sid + ".jsonl"), "w").write('{"frame": 1}\n')
        self.roles = os.path.join(self.folder, "roles.json")
        json.dump({"users": USERS}, open(self.roles, "w", encoding="utf-8"))
        self.env = {ID.MODE_ENV: "proxy", ID.PROXY_SECRET_ENV: SECRET, ID.ROLES_FILE_ENV: self.roles}
        self.p = {(r, t): self.who("%s@club-%s.example" % (r.lower(), t)) for r in ROLES for t in "ab"}
        GUARD.uninstall()
        GUARD.install(PS)
        OWN.claim(self.p[("COACH", "a")], OWN.ANALYSIS, "s_a")
        OWN.claim(self.p[("COACH", "b")], OWN.ANALYSIS, "s_b")
        return self

    def who(self, user, extra=None, env=None):
        h = {"X-Badminton-Proxy-Secret": SECRET, "X-Auth-Request-Email": user}
        h.update(extra or {})
        return ID.resolve(h, env or self.env)

    def as_(self, principal):
        GUARD.set_principal_for_thread(principal)
        return self.PS

    def __exit__(self, *exc):
        GUARD.set_principal_for_thread(None)
        GUARD.uninstall()
        self.PDS.STORE, self.PS.ANALYSIS_DIR = self.saved["STORE"], self.saved["ANALYSIS_DIR"]
        self.PS.UPLOAD_DIR = self.saved["UPLOAD_DIR"]          # test 07 redirects it
        for k, v in self.saved_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def test_01_the_policy_is_exactly_the_approved_matrix():
    assert set(POLICY.PERMISSIONS) == set(MATRIX)
    assert POLICY.ROLES == ROLES
    for perm, allowed in MATRIX.items():
        for role in ROLES:
            assert POLICY.can(role, perm) is (role in allowed), (role, perm)


def test_02_admin_lacks_only_user_management():
    assert POLICY.permissions("OWNER") - POLICY.permissions("ADMIN") == {POLICY.MANAGE_USERS}
    assert POLICY.permissions("ADMIN") < POLICY.permissions("OWNER")


def test_03_only_owner_may_assign_an_unowned_record():
    with Box() as box:
        for role in ("ADMIN", "COACH", "ANALYST", "VIEWER"):
            p = box.p[(role, "a")]
            try:
                OWN.assign(p, OWN.ANALYSIS, "s_legacy", p.tenant_id, p.user_id)
                raise AssertionError("%s assigned an owner" % role)
            except PermissionError:
                pass
        owner = box.p[("OWNER", "a")]
        OWN.assign(owner, OWN.ANALYSIS, "s_legacy", owner.tenant_id, box.p[("COACH", "a")].user_id)
        assert box.as_(box.p[("COACH", "a")]).load_analysis("s_legacy") is not None
        assert box.as_(box.p[("COACH", "b")]).load_analysis("s_legacy") is None


def test_04_no_role_of_one_tenant_reaches_another_tenants_analysis():
    with Box() as box:
        for role in ROLES:
            ps = box.as_(box.p[(role, "b")])
            assert ps.load_analysis("s_a") is None, role
            assert ps.frame_records("s_a") == [], role
            assert "s_a" not in [r.get("session_id") for r in ps.list_analyses()], role
            assert box.PDS.assign_name({"session_id": "s_a"}, "S1", "X")["saved"] is False, role
        GUARD.set_principal_for_thread(box.p[("COACH", "a")])
        assert box.PDS.assigned_names({"session_id": "s_a"}) == {}


def test_05_within_a_tenant_reading_follows_the_matrix():
    with Box() as box:
        for role in ROLES:
            doc = box.as_(box.p[(role, "a")]).load_analysis("s_a")
            assert (doc is not None) is ("view_tenant_analyses" in {
                k for k, v in MATRIX.items() if role in v}), role


def test_06_renaming_needs_edit_match_metadata():
    with Box() as box:
        for role in ROLES:
            GUARD.set_principal_for_thread(box.p[(role, "a")])
            saved = box.PDS.assign_name({"session_id": "s_a"}, "S1", "Name by " + role)["saved"]
            assert saved is (role in MATRIX["edit_match_metadata"]), role


def test_07_uploading_and_running_follow_the_matrix():
    mp4 = b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom" + b"x" * 2000
    with Box() as box:
        box.PS.UPLOAD_DIR = os.path.join(box.folder, "uploads")
        for role in ROLES:
            ps = box.as_(box.p[(role, "a")])
            try:
                ps.store_upload(mp4, "m.mp4")
                allowed = True
            except GUARD.AccessDenied:
                allowed = False
            assert allowed is (role in MATRIX["upload_video"]), role


def test_08_exports_follow_the_matrix():
    with Box() as box:
        from streamlit.delta_generator import DeltaGenerator
        if not getattr(DeltaGenerator.download_button, "_access_gate", False):
            GUARD._install_download_gate()
        for role in ROLES:
            GUARD.set_principal_for_thread(box.p[(role, "a")])
            shown = []
            fake = types.SimpleNamespace(caption=lambda text: shown.append(text))
            try:
                result = DeltaGenerator.download_button(fake, "report-%s.pdf" % role, b"x")
            except Exception:                             # noqa: BLE001  the gate let it through
                result = None                             # to Streamlit, which needs a real page
            if role in MATRIX["export_report"]:
                assert result is not False and not shown, role
            else:
                assert result is False and shown == [GUARD.DOWNLOAD_REFUSED], role
        GUARD.set_principal_for_thread(None)
        rows = [json.loads(l) for l in open(os.environ[GUARD.AUDIT_ENV], encoding="utf-8")]
        outcome = {r["resource"]: r["outcome"] for r in rows if r["action"] == "download"}
        for role in ROLES:
            assert outcome["report-%s.pdf" % role] == (
                "ALLOWED" if role in MATRIX["export_report"] else "DENIED"), role


def test_09_roles_cannot_be_raised_by_headers_or_unknown_identities():
    with Box() as box:
        forged = box.who("viewer@club-a.example", {"X-Auth-Request-Groups": "OWNER",
                                                   "X-Badminton-Role": "OWNER",
                                                   "X-Badminton-Tenant": "club-b"})
        # tenant ids are opaque; the forged one must equal the role file's club-a tenant
        assert forged.role == "VIEWER" and forged.tenant_id == box.p[("COACH", "a")].tenant_id
        assert forged.tenant_id != box.p[("COACH", "b")].tenant_id
        assert isinstance(box.who("stranger@club-a.example"), ID.Denied)      # not in the file
        assert isinstance(ID.resolve({"X-Auth-Request-Email": "owner@club-a.example"}, box.env),
                          ID.Denied)                                           # no proxy secret
        tenant_a = box.p[("COACH", "a")].tenant_id
        for broken in (types.SimpleNamespace(user_id="u", tenant_id=tenant_a, role="OWNER"),
                       ID.Principal("u_x", tenant_a, "SUPERUSER", "proxy"),
                       ID.Principal("u_x", "", "OWNER", "proxy"),
                       ID.Principal("", tenant_a, "OWNER", "proxy")):
            ps = box.as_(broken)
            assert ps.load_analysis("s_a") is None
            try:
                ps.store_upload(b"x" * 100, "m.mp4")
                raise AssertionError("an invalid principal uploaded")
            except GUARD.AccessDenied:
                pass


def test_10_a_revoked_user_and_an_expired_session_get_nothing():
    with Box() as box:
        coach = box.p[("COACH", "a")]
        users = dict(USERS)
        del users["coach@club-a.example"]
        revoked = os.path.join(box.folder, "roles_revoked.json")
        json.dump({"users": users}, open(revoked, "w", encoding="utf-8"))
        env = dict(box.env, **{ID.ROLES_FILE_ENV: revoked})
        assert isinstance(box.who("coach@club-a.example", env=env), ID.Denied)
        state = {}
        env2 = dict(box.env, **{ID.MAX_SESSION_ENV: "60"})
        assert ID.check_session(state, coach, now=100.0, env=env2) is coach
        assert isinstance(ID.check_session(state, coach, now=200.0, env=env2), ID.Denied)


def test_11_denied_administrative_actions_are_audited():
    with Box() as box:
        GUARD.set_principal_for_thread(box.p[("VIEWER", "a")])
        box.PDS.assign_name({"session_id": "s_a"}, "S1", "nope")
        GUARD.set_principal_for_thread(None)
        rows = [json.loads(l) for l in open(os.environ[GUARD.AUDIT_ENV], encoding="utf-8")]
        denied = [r for r in rows if r["outcome"] == "DENIED"]
        assert denied and denied[-1]["role"] == "VIEWER"
        assert all("@" not in json.dumps(r) for r in rows)


def test_12_unassigned_records_are_visible_to_owner_and_admin_of_any_tenant_finding_r24():
    """Pins TODAY's behaviour (finding R24, an owner decision): a record with no owner is
    visible to OWNER and ADMIN of every tenant; no other role sees it."""
    with Box() as box:
        for role in ROLES:
            for t in "ab":
                seen = box.as_(box.p[(role, t)]).load_analysis("s_legacy") is not None
                assert seen is (role in MATRIX["view_unassigned_records"]), (role, t)
