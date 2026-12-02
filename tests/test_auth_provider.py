"""
Identity-provider integration boundary (BADMINTON-PRODUCTION-READINESS-003, phase A3).

SUPPLEMENTARY TESTS ONLY. No identity provider is configured for this project, so nothing here
signs in for real: the provider's answer is a hand-built claim set or header set. A pass shows
the application refuses what it should refuse. It does not show that a real provider, proxy,
cookie or browser behaves correctly; that is PENDING_CONFIGURATION until the owner supplies
provider details. Role files below are fixtures in a temporary folder, not accounts.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.security import guard as GUARD                        # noqa: E402
from streamlit_app.security import identity as ID                        # noqa: E402
from streamlit_app.security import ownership as OWN                      # noqa: E402

_TMP = tempfile.mkdtemp(prefix="auth_provider_")
os.environ.setdefault(GUARD.AUDIT_ENV, os.path.join(_TMP, "audit.jsonl"))
os.environ.setdefault(OWN.REGISTRY_ENV, os.path.join(_TMP, "ownership.json"))

ISSUER = "https://idp.invalid/realms/club"
CLIENT = "badminton-dashboard"
SECRET = "p" * 40


def _roles():
    path = os.path.join(_TMP, "roles.json")
    with open(path, "w", encoding="utf-8") as handle:
        json.dump({"users": {"coach@club-a.example": {"role": "COACH", "tenant": "club-a"},
                             "view@club-a.example": {"role": "VIEWER", "tenant": "club-a"}}},
                  handle)
    return path


def _oidc_env(**extra):
    env = {ID.MODE_ENV: "oidc", ID.ROLES_FILE_ENV: _roles(), ID.OIDC_ISSUER_ENV: ISSUER,
           ID.OIDC_AUDIENCE_ENV: CLIENT}
    env.update(extra)
    return env


def _claims(**change):
    claims = {"is_logged_in": True, "email": "coach@club-a.example", "email_verified": True,
              "sub": "abc-123", "iss": ISSUER, "aud": CLIENT, "exp": time.time() + 600}
    claims.update(change)
    return claims


def _reason(outcome):
    assert isinstance(outcome, ID.Denied), outcome
    return outcome.reason


class _Page:
    def __init__(self):
        self.session_state = {}


# ------------------------------------------------------------------ 1-2 sign-in
def test_01_a_valid_sign_in_becomes_a_principal_with_the_mapped_role():
    who = ID.resolve({}, _oidc_env(), oidc_user=_claims())
    assert isinstance(who, ID.Principal) and who.role == "COACH" and who.mode == "oidc"
    assert "@" not in who.user_id and who.user_id != "coach@club-a.example"
    listed = ID.resolve({}, _oidc_env(), oidc_user=_claims(aud=["other-app", CLIENT]))
    assert isinstance(listed, ID.Principal), "an audience list containing this client is valid"


def test_02_an_invalid_sign_in_is_denied():
    env = _oidc_env()
    assert _reason(ID.resolve({}, env, oidc_user=None)) == ID.OIDC_NOT_AVAILABLE
    assert _reason(ID.resolve({}, env, oidc_user={"is_logged_in": False})) == ID.NOT_SIGNED_IN
    assert _reason(ID.resolve({}, env, oidc_user=_claims(email=None, sub=None))) \
        == ID.NO_IDENTITY_HEADER
    assert _reason(ID.resolve({}, env, oidc_user=_claims(email_verified=False))) \
        == ID.USER_NOT_AUTHORISED
    assert _reason(ID.resolve({}, env, oidc_user=_claims(email="stranger@elsewhere.example"))) \
        == ID.USER_NOT_AUTHORISED


# ------------------------------------------------------------------ 3 sign-out
def test_03_after_sign_out_the_session_holds_no_principal():
    page, env = _Page(), _oidc_env()
    assert isinstance(GUARD.enter(page, {}, _claims(), None, env), ID.Principal)
    assert page.session_state.get(GUARD.STATE_KEY) is not None
    page.session_state["analysis"] = {"session_id": "s1"}
    out = GUARD.enter(page, {}, {"is_logged_in": False}, None, env)
    assert _reason(out) == ID.NOT_SIGNED_IN
    assert GUARD.STATE_KEY not in page.session_state, "the principal survived sign-out"
    # the next person on the same browser session keeps nothing of the previous one
    other = GUARD.enter(page, {}, _claims(email="view@club-a.example"), None, env)
    assert isinstance(other, ID.Principal) and other.role == "VIEWER"
    assert "analysis" not in page.session_state


# ------------------------------------------------------------------ 4 expired session
def test_04_an_expired_session_is_denied_and_its_state_is_cleared():
    env = _oidc_env(**{ID.MAX_SESSION_ENV: "100", ID.IDLE_SESSION_ENV: "50"})
    who = ID.resolve({}, env, oidc_user=_claims())
    for later, label in ((60, "idle"), (101, "absolute")):
        state = {"loaded": "something"}
        assert ID.check_session(state, who, now=1000.0, env=env) is who
        if label == "absolute":
            for tick in (1040.0, 1080.0):
                assert ID.check_session(state, who, now=tick, env=env) is who
        out = ID.check_session(state, who, now=1000.0 + later, env=env)
        assert _reason(out) == ID.SESSION_EXPIRED, label
        assert state == {}, "state survived an expired session (%s)" % label


# ------------------------------------------------------------------ 5-7 the token
def test_05_an_invalid_token_is_denied():
    env = _oidc_env()
    assert _reason(ID.resolve({}, env, oidc_user=_claims(exp="soon"))) == ID.TOKEN_INVALID
    assert _reason(ID.resolve({}, env, oidc_user=_claims(exp=None))) == ID.TOKEN_INVALID
    assert _reason(ID.resolve({}, env, oidc_user=_claims(iss=None))) == ID.TOKEN_ISSUER_MISMATCH
    assert _reason(ID.resolve({}, env, oidc_user=_claims(aud=None))) == ID.TOKEN_AUDIENCE_MISMATCH


def test_06_a_token_from_the_wrong_issuer_is_denied():
    env = _oidc_env()
    for issuer in ("https://idp.invalid/realms/other", "https://evil.invalid/realms/club",
                   ISSUER + ".evil.invalid", "http://idp.invalid/realms/club", ""):
        assert _reason(ID.resolve({}, env, oidc_user=_claims(iss=issuer))) \
            == ID.TOKEN_ISSUER_MISMATCH, issuer
    assert isinstance(ID.resolve({}, env, oidc_user=_claims(iss=ISSUER + "/")), ID.Principal)


def test_07_a_token_for_the_wrong_audience_is_denied():
    env = _oidc_env()
    for audience in ("another-app", ["another-app", "third"], CLIENT + "x", [], ""):
        assert _reason(ID.resolve({}, env, oidc_user=_claims(aud=audience))) \
            == ID.TOKEN_AUDIENCE_MISMATCH, audience


# ------------------------------------------------------------------ 8 role claim
def test_08_a_missing_or_disagreeing_role_claim_is_denied():
    env = _oidc_env(**{ID.OIDC_ROLE_CLAIM_ENV: "roles"})
    assert _reason(ID.resolve({}, env, oidc_user=_claims())) == ID.ROLE_CLAIM_MISSING
    assert _reason(ID.resolve({}, env, oidc_user=_claims(roles=[]))) == ID.ROLE_CLAIM_MISSING
    # the provider cannot raise a role the mapping does not give, nor the reverse
    assert _reason(ID.resolve({}, env, oidc_user=_claims(roles=["OWNER"]))) \
        == ID.ROLE_CLAIM_MISMATCH
    assert _reason(ID.resolve({}, env, oidc_user=_claims(roles="ADMIN"))) == ID.ROLE_CLAIM_MISMATCH
    ok = ID.resolve({}, env, oidc_user=_claims(roles=["COACH", "staff"]))
    assert isinstance(ok, ID.Principal) and ok.role == "COACH"
    # an account missing from the mapping is refused whatever the claim says
    stranger = _claims(email="stranger@elsewhere.example", roles=["OWNER"])
    assert _reason(ID.resolve({}, env, oidc_user=stranger)) == ID.USER_NOT_AUTHORISED


# ------------------------------------------------------------------ 9 expired credentials
def test_09_expired_credentials_are_denied():
    env = _oidc_env()
    assert _reason(ID.resolve({}, env, oidc_user=_claims(exp=time.time() - 1))) == ID.TOKEN_EXPIRED
    assert _reason(ID.resolve({}, env, oidc_user=_claims(exp=0))) == ID.TOKEN_EXPIRED
    # proxy mode: a rotated (revoked) shared secret stops every request that carries the old one
    folder = tempfile.mkdtemp(prefix="auth_rotate_")
    secret_file = os.path.join(folder, "secret")
    open(secret_file, "w", encoding="utf-8").write(SECRET)
    env = {ID.MODE_ENV: "proxy", ID.PROXY_SECRET_ENV + "_FILE": secret_file,
           ID.ROLES_FILE_ENV: _roles()}
    headers = {"X-Badminton-Proxy-Secret": SECRET, "X-Auth-Request-Email": "coach@club-a.example"}
    assert isinstance(ID.resolve(headers, env), ID.Principal)
    open(secret_file, "w", encoding="utf-8").write("r" * 40)
    assert _reason(ID.resolve(headers, env)) == ID.PROXY_SECRET_MISMATCH


# ------------------------------------------------------------------ 10 request forgery
def test_10_cross_site_request_protection_is_configured_and_cannot_be_forged_around():
    docker = open(os.path.join(ROOT, "Dockerfile"), encoding="utf-8").read()
    assert '"--server.enableXsrfProtection", "true"' in docker
    compose = open(os.path.join(ROOT, "deploy", "secure", "docker-compose.yml"),
                   encoding="utf-8").read()
    assert 'OAUTH2_PROXY_COOKIE_SAMESITE: lax' in compose
    assert 'OAUTH2_PROXY_COOKIE_SECURE: "true"' in compose
    assert 'OAUTH2_PROXY_COOKIE_HTTPONLY: "true"' in compose
    # an identity header without the proxy's secret is never believed, whatever else is sent
    env = {ID.MODE_ENV: "proxy", ID.PROXY_SECRET_ENV: SECRET, ID.ROLES_FILE_ENV: _roles()}
    forged = {"X-Auth-Request-Email": "coach@club-a.example", "X-Forwarded-User": "coach",
              "Origin": "https://evil.invalid", "Cookie": "_oauth2_proxy=stolen"}
    assert _reason(ID.resolve(forged, env)) == ID.PROXY_SECRET_MISMATCH


# ------------------------------------------------------------------ fail closed in production
def test_11_production_refuses_oidc_without_an_expected_issuer_and_audience():
    for missing in (ID.OIDC_ISSUER_ENV, ID.OIDC_AUDIENCE_ENV):
        env = _oidc_env(**{ID.DEPLOYMENT_ENV: "multi_user"})
        env.pop(missing)
        assert _reason(ID.resolve({}, env, oidc_user=_claims())) \
            == ID.AUTH_PROVIDER_CONFIGURATION_REQUIRED, missing
    env = _oidc_env(**{ID.DEPLOYMENT_ENV: "multi_user"})
    assert isinstance(ID.resolve({}, env, oidc_user=_claims()), ID.Principal)


def test_12_the_gated_entry_asks_the_provider_for_the_claims_it_checks():
    source = open(os.path.join(ROOT, "streamlit_app", "dashboard", "secure_app.py"),
                  encoding="utf-8").read()
    for claim in ('"iss"', '"aud"', '"exp"', '"email_verified"'):
        assert claim in source, claim
    for code in (ID.TOKEN_ISSUER_MISMATCH, ID.TOKEN_AUDIENCE_MISMATCH, ID.TOKEN_EXPIRED,
                 ID.TOKEN_INVALID, ID.ROLE_CLAIM_MISSING, ID.ROLE_CLAIM_MISMATCH):
        assert "IDENTITY.%s" % code in source, "no page message for %s" % code


# ------------------------------------------------------------------ the configuration check
def _checker():
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import check_auth_configuration as CHECK
    return CHECK


def test_13_an_unconfigured_deployment_is_reported_as_pending_configuration():
    CHECK = _checker()
    result = CHECK.check({}, None, None, None)
    assert result["status"] == CHECK.PENDING
    assert result["reason_code"] == ID.AUTH_PROVIDER_CONFIGURATION_REQUIRED
    assert result["real_sign_in_tested"] is False and result["missing"]


def test_14_the_shipped_examples_are_never_mistaken_for_a_configuration():
    CHECK = _checker()
    example_env = os.path.join(ROOT, "deploy", "secure", "oauth2_proxy.env.example")
    example_roles = os.path.join(ROOT, "deploy", "secure", "access_roles.example.json")
    env = {ID.MODE_ENV: "proxy", ID.PROXY_SECRET_ENV: SECRET, ID.ROLES_FILE_ENV: example_roles}
    result = CHECK.check(env, example_env, None, None, probe=True)
    assert result["status"] == CHECK.PENDING
    assert "role mapping file" in result["missing"]
    assert "OAUTH2_PROXY_CLIENT_SECRET" in result["missing"]
    assert result["provider_probe"]["result"] == "SKIPPED_NO_ISSUER_CONFIGURED"


def test_15_the_check_never_prints_a_secret_and_never_claims_a_real_sign_in():
    CHECK = _checker()
    folder = tempfile.mkdtemp(prefix="auth_check_")
    env_file = os.path.join(folder, "oauth2_proxy.env")
    values = {"OAUTH2_PROXY_PROVIDER": "oidc", "OAUTH2_PROXY_OIDC_ISSUER_URL": ISSUER,
              "OAUTH2_PROXY_CLIENT_ID": CLIENT, "OAUTH2_PROXY_CLIENT_SECRET": "TOPSECRETVALUE1234",
              "OAUTH2_PROXY_COOKIE_SECRET": "COOKIESECRETVALUE5678",
              "OAUTH2_PROXY_REDIRECT_URL": "https://club.invalid/oauth2/callback"}
    open(env_file, "w", encoding="utf-8").write("\n".join("%s=%s" % kv for kv in values.items()))
    roles = os.path.join(folder, "roles.json")
    json.dump({"users": {"coach@club.org": {"role": "COACH", "tenant": "club"}}},
              open(roles, "w", encoding="utf-8"))
    for name in ("fullchain.pem", "privkey.pem"):
        open(os.path.join(folder, name), "w").write("placeholder, not a key")
    env = {ID.MODE_ENV: "proxy", ID.PROXY_SECRET_ENV: SECRET, ID.ROLES_FILE_ENV: roles}

    def unreachable(url):
        raise OSError("no route")
    result = CHECK.check(env, env_file, None, folder, probe=True, fetch=unreachable)
    text = json.dumps(result)
    for secret in ("TOPSECRETVALUE1234", "COOKIESECRETVALUE5678", SECRET):
        assert secret not in text
    assert result["status"] == CHECK.UNVERIFIED and result["real_sign_in_tested"] is False
    assert result["provider_probe"]["result"] == "PROVIDER_UNREACHABLE", \
        "an unreachable provider must never read as a pass"
    wrong = CHECK.check(env, env_file, None, folder, probe=True,
                        fetch=lambda url: {"issuer": "https://other.invalid"})
    assert wrong["status"] == CHECK.INVALID
    good = CHECK.check(env, env_file, None, folder, probe=True,
                       fetch=lambda url: {"issuer": ISSUER, "authorization_endpoint": "a",
                                          "token_endpoint": "t", "jwks_uri": "j"})
    assert good["provider_probe"]["result"] == "DISCOVERY_OK" and good["status"] == CHECK.UNVERIFIED


def test_16_no_secret_or_real_account_is_in_the_repository_files():
    for name in ("oauth2_proxy.env.example", "access_roles.example.json", "docker-compose.yml"):
        text = open(os.path.join(ROOT, "deploy", "secure", name), encoding="utf-8").read()
        assert "BEGIN PRIVATE KEY" not in text and "BEGIN RSA PRIVATE KEY" not in text
    example = open(os.path.join(ROOT, "deploy", "secure", "oauth2_proxy.env.example"),
                   encoding="utf-8").read()
    for line in example.splitlines():
        if line.startswith(("OAUTH2_PROXY_CLIENT_SECRET=", "OAUTH2_PROXY_COOKIE_SECRET=",
                            "OAUTH2_PROXY_CLIENT_ID=", "OAUTH2_PROXY_OIDC_ISSUER_URL=")):
            assert "REPLACE_" in line, line
    assert not os.path.exists(os.path.join(ROOT, "deploy", "secure", "secrets")), \
        "a secrets folder must not exist in the repository"
