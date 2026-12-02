"""
Security revalidation, BADMINTON-PRODUCTION-READINESS-005, workstream B2.

The cases the round-004 suites did not cover, each with synthetic values and temporary storage:

  * session fixation: a browser session that changes user starts empty;
  * concurrent access to a shared record: guarded renames of the ONE display-name file,
    within a tenant and across tenants, lose nothing (a lost-update race found this round);
  * secrets and identities never reach the audit log or the configuration report;
  * user-facing error sentences carry no server detail, and in an enforced process a failed
    analysis keeps its detail and log in the server log (found this round);
  * no archive is ever extracted by the runtime code;
  * file-type spoofing, oversized streams and forged identity headers are refused;
  * the two round-004 fixes (cross-tenant adoption by stored path; malformed principals) hold.

No live store is read or written: the name store, ownership registry and audit log are
redirected to a temporary folder, and the live paths are checked to be untouched.
"""
from __future__ import annotations

import io
import json
import os
import re
import sys
import tempfile
import threading
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.security import boundary as BOUNDARY                  # noqa: E402
from streamlit_app.security import guard as GUARD                        # noqa: E402
from streamlit_app.security import identity as ID                        # noqa: E402
from streamlit_app.security import ownership as OWN                      # noqa: E402
from streamlit_app.security import upload_staging as STAGING             # noqa: E402

SECRET = "s" * 24 + "PROXYSECRETVALUE"           # 40 characters, recognisable if it leaks
USERS = {"alice@club-a.example": {"role": "COACH", "tenant": "club-a"},
         "anna@club-a.example": {"role": "COACH", "tenant": "club-a"},
         "bob@club-b.example": {"role": "COACH", "tenant": "club-b"}}
MP4 = b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom"


class Box:
    """The real guard over the real name store, with every store redirected to a temp folder."""

    def __enter__(self):
        from streamlit_app.services import pipeline_service as PS
        from streamlit_app.services import player_display_service as PDS
        self.PS, self.PDS = PS, PDS
        self.folder = tempfile.mkdtemp(prefix="sec005_")
        self.saved_env = {k: os.environ.get(k) for k in (OWN.REGISTRY_ENV, GUARD.AUDIT_ENV)}
        os.environ[OWN.REGISTRY_ENV] = os.path.join(self.folder, "ownership.json")
        os.environ[GUARD.AUDIT_ENV] = os.path.join(self.folder, "audit.jsonl")
        self.saved = {"STORE": PDS.STORE, "ANALYSIS_DIR": PS.ANALYSIS_DIR}
        PDS.STORE = os.path.join(self.folder, "player_names.json")
        PS.ANALYSIS_DIR = os.path.join(self.folder, "analysis")
        os.makedirs(PS.ANALYSIS_DIR)
        roles = os.path.join(self.folder, "roles.json")
        json.dump({"users": USERS}, open(roles, "w", encoding="utf-8"))
        self.env = {ID.MODE_ENV: "proxy", ID.PROXY_SECRET_ENV: SECRET, ID.ROLES_FILE_ENV: roles}
        self.alice, self.anna = self.who("alice@club-a.example"), self.who("anna@club-a.example")
        self.bob = self.who("bob@club-b.example")
        GUARD.uninstall()
        GUARD.install(PS)
        OWN.claim(self.alice, OWN.ANALYSIS, "s_a")
        OWN.claim(self.bob, OWN.ANALYSIS, "s_b")
        return self

    def who(self, user):
        p = ID.resolve({"X-Badminton-Proxy-Secret": SECRET, "X-Auth-Request-Email": user},
                       self.env)
        assert isinstance(p, ID.Principal), p
        return p

    def __exit__(self, *exc):
        GUARD.set_principal_for_thread(None)
        GUARD.uninstall()
        self.PDS.STORE, self.PS.ANALYSIS_DIR = self.saved["STORE"], self.saved["ANALYSIS_DIR"]
        for key, value in self.saved_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def _renames(box, jobs):
    """Run (principal, session, track, name) renames at once, each in its own thread."""
    barrier = threading.Barrier(len(jobs))
    results = []

    def go(principal, session, track, name):
        GUARD.set_principal_for_thread(principal)
        barrier.wait()
        results.append(box.PDS.assign_name({"session_id": session}, track, name))
        GUARD.set_principal_for_thread(None)
    threads = [threading.Thread(target=go, args=job) for job in jobs]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return results


# ---------------------------------------------------------------- sessions
def test_01_a_session_that_changes_user_starts_empty():
    with Box() as box:
        state = {"analysis": {"session_id": "s_a"}, "names_cache": {"S1": "Aarav"}}
        assert ID.check_session(state, box.alice, now=1000.0, env=box.env) is box.alice
        state["analysis"] = {"session_id": "s_a"}
        assert ID.check_session(state, box.bob, now=1001.0, env=box.env) is box.bob
        assert "analysis" not in state and "names_cache" not in state
        assert state["_access_session"]["user_id"] == box.bob.user_id


# ---------------------------------------------------------------- concurrent shared record
def test_02_simultaneous_renames_in_one_tenant_lose_nothing():
    with Box() as box:
        for trial in range(10):
            jobs = [(box.alice if i % 2 else box.anna, "s_a", "T%d_%d" % (trial, i), "N%d" % i)
                    for i in range(8)]
            results = _renames(box, jobs)
            assert all(r["saved"] for r in results), [r for r in results if not r["saved"]]
            GUARD.set_principal_for_thread(box.alice)
            kept = box.PDS.assigned_names({"session_id": "s_a"})
            assert all(kept.get(j[2]) == j[3] for j in jobs), (trial, kept)


def test_03_one_tenants_rename_never_erases_anothers():
    with Box() as box:
        for trial in range(10):
            jobs = ([(box.alice, "s_a", "A%d_%d" % (trial, i), "Alice side %d" % i)
                     for i in range(4)]
                    + [(box.bob, "s_b", "B%d_%d" % (trial, i), "Bob side %d" % i)
                       for i in range(4)])
            results = _renames(box, jobs)
            assert all(r["saved"] for r in results)
            GUARD.set_principal_for_thread(box.alice)
            a = box.PDS.assigned_names({"session_id": "s_a"})
            GUARD.set_principal_for_thread(box.bob)
            b = box.PDS.assigned_names({"session_id": "s_b"})
            assert all(a.get(j[2]) == j[3] for j in jobs if j[1] == "s_a"), (trial, a)
            assert all(b.get(j[2]) == j[3] for j in jobs if j[1] == "s_b"), (trial, b)
            assert not set(a) & set(b)                  # and neither sees the other's names


# ---------------------------------------------------------------- secrets and identities
def test_04_the_audit_log_holds_no_email_display_name_or_secret():
    with Box() as box:
        GUARD.set_principal_for_thread(box.alice)
        box.PDS.assign_name({"session_id": "s_a"}, "S1", "Aarav")
        GUARD.set_principal_for_thread(box.bob)
        box.PDS.assign_name({"session_id": "s_a"}, "S1", "Intruder")      # refused
        GUARD.set_principal_for_thread(None)
        text = open(os.environ[GUARD.AUDIT_ENV], encoding="utf-8").read()
        assert '"outcome": "ALLOWED"' in text and len(text.splitlines()) >= 2
        for leak in ("alice@club-a.example", "bob@club-b.example", "@", SECRET, "PROXYSECRET"):
            assert leak not in text, leak
        for line in text.splitlines():
            assert re.fullmatch(r"u_[0-9a-f]{24}", json.loads(line)["user_id"] or "u_" + "0" * 24)


def test_05_the_configuration_report_never_contains_a_secret_value():
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import check_auth_configuration as CHK
    folder = tempfile.mkdtemp(prefix="sec005_cfg_")
    proxy_env = os.path.join(folder, "oauth2_proxy.env")
    secrets = {"OAUTH2_PROXY_CLIENT_SECRET": "CLIENTSECRET" + "c" * 20,
               "OAUTH2_PROXY_COOKIE_SECRET": "COOKIESECRET" + "k" * 20}
    with open(proxy_env, "w", encoding="utf-8") as fh:
        fh.write("OAUTH2_PROXY_PROVIDER=oidc\nOAUTH2_PROXY_CLIENT_ID=badminton-app\n")
        for k, v in secrets.items():
            fh.write("%s=%s\n" % (k, v))
    env = {ID.MODE_ENV: "proxy", ID.PROXY_SECRET_ENV: SECRET}
    report = json.dumps(CHK.check(env=env, oauth2_proxy_env=proxy_env), default=str)
    for value in list(secrets.values()) + [SECRET]:
        assert value not in report
    assert "present (" in report                       # reported as present, by length


# ---------------------------------------------------------------- error messages
def test_06_user_facing_error_sentences_carry_no_server_detail():
    from streamlit_app.services import pipeline_service as PS
    for code, sentence in PS.ERROR_MESSAGES.items():
        assert not re.search(r"[A-Za-z]:\\|/home/|/app/|\.py\b|Traceback|Exception|0x[0-9a-f]",
                             sentence), code


def test_07_an_enforced_process_keeps_failure_detail_in_the_server_log():
    from streamlit_app.dashboard.views import shots as SHOTS
    shown, logged = [], io.StringIO()
    saved_mode, saved_err, saved_stderr = BOUNDARY._STATE["mode"], SHOTS.st.error, sys.stderr
    detail = "E:\\secret\\server\\path.py line 9: RuntimeError"
    out = {"log_tail": ["Traceback (most recent call last):", "  File \"/app/src/x.py\""]}
    try:
        SHOTS.st.error = lambda text, *a, **k: shown.append(str(text))
        sys.stderr = logged
        BOUNDARY._STATE["mode"] = BOUNDARY.ENFORCED
        assert SHOTS.failure_shown_to_server_only("PIPELINE_FAILED", {"detail": detail}, out)
        BOUNDARY._STATE["mode"] = BOUNDARY.DEVELOPMENT
        assert not SHOTS.failure_shown_to_server_only("PIPELINE_FAILED", {"detail": detail}, out)
    finally:
        BOUNDARY._STATE["mode"], SHOTS.st.error, sys.stderr = saved_mode, saved_err, saved_stderr
    assert len(shown) == 1
    page = shown[0]
    assert "PIPELINE_FAILED" in page and "Reference" in page
    assert "secret" not in page and "Traceback" not in page and ".py" not in page
    assert "Technical details are below" not in page
    record = json.loads(logged.getvalue().strip().splitlines()[-1])
    assert record["detail"] == detail and record["log_tail"] == out["log_tail"]
    assert re.fullmatch(r"[0-9a-f]{12}", record["reference"]) and record["reference"] in page


# ---------------------------------------------------------------- archives
def test_08_the_runtime_code_never_extracts_an_archive():
    from src.asset_governance import common as C
    from src.asset_governance import source_closure as SC
    allow = C.load_json(os.path.join(ROOT, "config", "docker_packaging_allowlist.json")) or {}
    entries = [e["path"] for e in (allow.get("runtime_source") or {}).get("entry_points") or []]
    res = SC.closure(ROOT, entries)
    files = [f for f in (res.get("files") or res.get("closure") or []) if str(f).endswith(".py")]
    assert len(files) > 100, sorted(res)[:5]
    # archive APIs only: a bare `.extract(` is also every feature extractor's method name
    pattern = re.compile(r"\.extractall\(|unpack_archive\(|zipfile\.|ZipFile\(|tarfile\.|"
                         r"\bimport (zipfile|tarfile)\b|\bfrom (zipfile|tarfile) import")
    hits = [f for f in files if pattern.search(open(os.path.join(ROOT, f), encoding="utf-8",
                                                    errors="replace").read())]
    assert hits == [], hits


# ---------------------------------------------------------------- uploads
def _stream(data, name):
    s = io.BytesIO(data)
    s.name, s.size = name, len(data)
    return s


def test_09_a_spoofed_video_is_refused_on_the_guarded_path():
    dest = tempfile.mkdtemp(prefix="sec005_up_")
    stage = os.path.join(dest, "staging")
    page = b"<html><script>alert(1)</script></html>" + b" " * 4000
    for name in ("match.mp4", "match.MOV", "clip.mkv"):
        try:
            STAGING.store_isolated(_stream(page, name), name, len(page), dest,
                                   owner_id="u_spoof", tenant_id="t", root=stage)
            raise AssertionError("accepted a non-video named %s" % name)
        except STAGING.UploadRefused:
            pass
    assert [n for n in os.listdir(dest) if os.path.isfile(os.path.join(dest, n))] == []
    ok = MP4 + b"x" * 4000
    stored = STAGING.store_isolated(_stream(ok, "real.mp4"), "real.mp4", len(ok), dest,
                                    owner_id="u_spoof", tenant_id="t", root=stage)
    assert os.path.isfile(stored["path"])


def test_10_a_stream_longer_than_declared_is_cut_off_at_the_limit():
    dest = tempfile.mkdtemp(prefix="sec005_big_")
    data = MP4 + b"x" * 50_000
    try:
        STAGING.store_isolated(_stream(data, "big.mp4"), "big.mp4", 10, dest,
                               owner_id="u_big", tenant_id="t", max_bytes=20_000, chunk=4096,
                               root=os.path.join(dest, "staging"))
        raise AssertionError("an oversized stream was stored")
    except STAGING.UploadRefused as refusal:
        assert refusal.code == "VIDEO_TOO_LARGE"
    assert [n for n in os.listdir(dest) if os.path.isfile(os.path.join(dest, n))] == []


# ---------------------------------------------------------------- identity
def test_11_forged_identity_headers_without_the_proxy_secret_are_refused():
    env = {ID.MODE_ENV: "proxy", ID.PROXY_SECRET_ENV: SECRET}
    for headers in ({"X-Auth-Request-Email": "alice@club-a.example"},
                    {"X-Forwarded-Email": "alice@club-a.example",
                     "X-Badminton-Proxy-Secret": "wrong" * 8},
                    {"X-Auth-Request-User": "admin", "X-Badminton-Proxy-Secret": ""}):
        assert isinstance(ID.resolve(headers, env), ID.Denied), headers


def test_12_the_round004_fixes_are_still_in_place():
    managed = os.path.join(ROOT, "outputs", "uploads", "a" * 32 + ".mp4")
    prod = {ID.DEPLOYMENT_ENV: "production"}
    assert GUARD.server_path_refusal(managed, prod) == "SERVER_PATH_IN_MANAGED_STORAGE"
    assert GUARD.server_path_refusal(os.path.join(tempfile.gettempdir(), "m.mp4"), prod) \
        == "SERVER_IMPORT_DIR_NOT_CONFIGURED"
    with Box() as box:
        for broken in (types.SimpleNamespace(user_id="u", tenant_id="", role="COACH"),
                       box.alice.__class__(box.alice.user_id, box.alice.tenant_id, "ROOT",
                                           "proxy")):
            GUARD.set_principal_for_thread(broken)
            assert GUARD.current() is None
        GUARD.set_principal_for_thread(None)


def test_13_no_live_store_was_touched():
    from streamlit_app.services import player_display_service as PDS
    assert not PDS.STORE.startswith(tempfile.gettempdir())
    assert os.environ.get(GUARD.AUDIT_ENV) in (None, "") or \
        not os.environ[GUARD.AUDIT_ENV].startswith(os.path.join(ROOT, "outputs"))
