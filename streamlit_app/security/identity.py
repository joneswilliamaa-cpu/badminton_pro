"""
Who is making this request. The application never checks a password itself.

THREE MODES, chosen by BADMINTON_AUTH_MODE
    proxy      An authenticating reverse proxy (oauth2-proxy, an identity-aware proxy, an
               ingress with OIDC) signs the user in and forwards who they are in request
               headers. The application accepts those headers ONLY together with a shared
               secret header the proxy adds, so a request that reaches the application
               directly cannot claim an identity.
    oidc       Streamlit's own `st.login` (OpenID Connect). Needs the `authlib` package and
               an `[auth]` block in `.streamlit/secrets.toml`.
    local      No sign-in: one local operator. Allowed only outside a production deployment
               and only for a loopback address.

FAIL CLOSED
    An unset or unknown mode, a missing proxy secret, a missing role mapping, a user absent
    from the mapping, or `local` in a production deployment all resolve to Denied. Denied
    carries a reason code for the page and the audit log, never a partial identity.

WHAT IS NOT HERE
    Password storage, password reset, login throttling and cookie flags belong to the
    identity provider and the proxy. See reports/AUTHENTICATION_AND_AUTHORIZATION_AUDIT.md.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import time
from dataclasses import dataclass
from typing import Any, Dict, Mapping, Optional

from streamlit_app.security import policy as POLICY

MODE_ENV = "BADMINTON_AUTH_MODE"
PROXY_SECRET_ENV = "BADMINTON_AUTH_PROXY_SECRET"
ROLES_FILE_ENV = "BADMINTON_ACCESS_ROLES_FILE"
DEPLOYMENT_ENV = "BADMINTON_DEPLOYMENT_MODE"
MAX_SESSION_ENV = "BADMINTON_SESSION_MAX_SECONDS"
IDLE_SESSION_ENV = "BADMINTON_SESSION_IDLE_SECONDS"
OIDC_ISSUER_ENV = "BADMINTON_OIDC_ISSUER"            # the exact `iss` the provider signs
OIDC_AUDIENCE_ENV = "BADMINTON_OIDC_AUDIENCE"        # this application's client id (`aud`)
OIDC_ROLE_CLAIM_ENV = "BADMINTON_OIDC_ROLE_CLAIM"    # optional: a claim that must carry the role

MODE_PROXY, MODE_OIDC, MODE_LOCAL = "proxy", "oidc", "local"
PRODUCTION_DEPLOYMENTS = ("commercial_production", "production", "multi_user")

HEADER_SECRET = "x-badminton-proxy-secret"
HEADER_USER = ("x-auth-request-email", "x-forwarded-email", "x-auth-request-user",
               "x-forwarded-user")

DEFAULT_MAX_SESSION = 8 * 3600
DEFAULT_IDLE_SESSION = 30 * 60
MIN_SECRET_LENGTH = 32

# reason codes
AUTH_PROVIDER_CONFIGURATION_REQUIRED = "AUTH_PROVIDER_CONFIGURATION_REQUIRED"
PROXY_SECRET_MISSING = "PROXY_SECRET_MISSING"
PROXY_SECRET_MISMATCH = "PROXY_SECRET_MISMATCH"
NO_IDENTITY_HEADER = "NO_IDENTITY_HEADER"
NOT_SIGNED_IN = "NOT_SIGNED_IN"
OIDC_NOT_AVAILABLE = "OIDC_NOT_AVAILABLE"
ROLE_MAPPING_MISSING = "ROLE_MAPPING_MISSING"
USER_NOT_AUTHORISED = "USER_NOT_AUTHORISED"
LOCAL_MODE_REFUSED = "LOCAL_MODE_REFUSED"
SESSION_EXPIRED = "SESSION_EXPIRED"
TOKEN_ISSUER_MISMATCH = "TOKEN_ISSUER_MISMATCH"
TOKEN_AUDIENCE_MISMATCH = "TOKEN_AUDIENCE_MISMATCH"
TOKEN_EXPIRED = "TOKEN_EXPIRED"
TOKEN_INVALID = "TOKEN_INVALID"
ROLE_CLAIM_MISSING = "ROLE_CLAIM_MISSING"
ROLE_CLAIM_MISMATCH = "ROLE_CLAIM_MISMATCH"


@dataclass(frozen=True)
class Principal:
    user_id: str            # opaque: a keyed hash of the provider's subject, never the email
    tenant_id: str
    role: str
    mode: str
    display: str = ""       # for the signed-in user's own screen only; untrusted text

    def can(self, permission: str) -> bool:
        return POLICY.can(self.role, permission)


@dataclass(frozen=True)
class Denied:
    reason: str
    detail: str = ""


def opaque_id(subject: str) -> str:
    """A stable identifier that does not reveal the e-mail address in a path or a log."""
    return "u_" + hashlib.sha256(("badminton-user\x00" + subject.strip().lower())
                                 .encode("utf-8")).hexdigest()[:24]


def is_production(env: Optional[Mapping[str, str]] = None) -> bool:
    env = os.environ if env is None else env
    return str(env.get(DEPLOYMENT_ENV, "")).strip().lower() in PRODUCTION_DEPLOYMENTS


def _roles(env: Mapping[str, str]) -> Optional[Dict[str, Any]]:
    path = env.get(ROLES_FILE_ENV)
    if not path or not os.path.isfile(path):
        return None
    try:
        with open(path, encoding="utf-8") as handle:
            doc = json.load(handle)
    except (OSError, ValueError):
        return None
    users = doc.get("users")
    return users if isinstance(users, dict) else None


def _proxy_secret(env: Mapping[str, str]) -> str:
    """The shared secret, from the variable or from the file a secret mount provides."""
    direct = env.get(PROXY_SECRET_ENV)
    if direct:
        return direct
    path = env.get(PROXY_SECRET_ENV + "_FILE")
    if path and os.path.isfile(path):
        try:
            with open(path, encoding="utf-8") as handle:
                return handle.read().strip()
        except OSError:
            return ""
    return ""


def _check_claims(claims: Mapping[str, Any], env: Mapping[str, str],
                  now: Optional[float] = None):
    """
    The claims Streamlit hands back after its own OpenID Connect sign-in, checked again here.

    The provider library (authlib, inside Streamlit) verifies the token's signature. This is
    a second, independent check of WHO issued it and FOR WHOM, so a token from another
    tenant of the same provider, or for another application, is refused even if the
    provider block is misconfigured. In a production deployment the expected issuer and
    audience MUST be configured: without them this returns the configuration-required code.
    Returns None when the claims are acceptable, else Denied.
    """
    issuer, audience = str(env.get(OIDC_ISSUER_ENV, "")).strip(), \
        str(env.get(OIDC_AUDIENCE_ENV, "")).strip()
    if is_production(env) and (not issuer or not audience):
        return Denied(AUTH_PROVIDER_CONFIGURATION_REQUIRED,
                      "%s and %s must be set in a production deployment"
                      % (OIDC_ISSUER_ENV, OIDC_AUDIENCE_ENV))
    if issuer:
        offered = str(claims.get("iss") or "")
        if offered.rstrip("/") != issuer.rstrip("/"):
            return Denied(TOKEN_ISSUER_MISMATCH, "the token was not issued by the configured provider")
    if audience:
        offered = claims.get("aud")
        accepted = offered if isinstance(offered, (list, tuple)) else [offered]
        if audience not in [str(a) for a in accepted if a is not None]:
            return Denied(TOKEN_AUDIENCE_MISMATCH, "the token was issued for another application")
    expires = claims.get("exp")
    if expires is not None:
        try:
            expires = float(expires)
        except (TypeError, ValueError):
            return Denied(TOKEN_INVALID, "the token's expiry is not a number")
        if expires <= (time.time() if now is None else now):
            return Denied(TOKEN_EXPIRED, "the sign-in expired; sign in again")
    elif issuer or audience:
        return Denied(TOKEN_INVALID, "the token carries no expiry")
    return None


def _check_role_claim(principal, claims: Mapping[str, Any], env: Mapping[str, str]):
    """
    Optional. When a role claim is configured, the provider must send it and it must name the
    same role the mapping file gives this account. Two sources that disagree deny access;
    neither can raise a role on its own.
    """
    name = str(env.get(OIDC_ROLE_CLAIM_ENV, "")).strip()
    if not name:
        return principal
    offered = claims.get(name)
    values = offered if isinstance(offered, (list, tuple)) else [offered]
    values = [str(v) for v in values if v not in (None, "")]
    if not values:
        return Denied(ROLE_CLAIM_MISSING, "the provider sent no %r claim" % name)
    if principal.role not in values:
        return Denied(ROLE_CLAIM_MISMATCH,
                      "the provider's role claim does not match the access mapping")
    return principal


def _authorise(subject: str, mode: str, env: Mapping[str, str]):
    users = _roles(env)
    if users is None:
        return Denied(ROLE_MAPPING_MISSING,
                      "no role mapping file is configured (%s)" % ROLES_FILE_ENV)
    entry = users.get(subject.strip().lower())
    if not isinstance(entry, dict):
        return Denied(USER_NOT_AUTHORISED, "this account has not been given access")
    role, tenant = str(entry.get("role") or ""), str(entry.get("tenant") or "")
    if role not in POLICY.ROLES or not tenant:
        return Denied(USER_NOT_AUTHORISED, "this account's role or tenant is not valid")
    return Principal(opaque_id(subject), "t_" + hashlib.sha256(
        ("badminton-tenant\x00" + tenant).encode("utf-8")).hexdigest()[:16], role, mode,
        subject)


def resolve(headers: Optional[Mapping[str, str]] = None,
            env: Optional[Mapping[str, str]] = None,
            oidc_user: Optional[Mapping[str, Any]] = None,
            server_address: Optional[str] = None):
    """A Principal, or Denied with the reason. Never raises for a bad request."""
    env = os.environ if env is None else env
    mode = str(env.get(MODE_ENV, "")).strip().lower()
    lowered = {str(k).lower(): str(v) for k, v in (headers or {}).items()}

    if mode == MODE_PROXY:
        secret = _proxy_secret(env)
        if len(secret) < MIN_SECRET_LENGTH:
            return Denied(PROXY_SECRET_MISSING,
                          "%s must be set to at least %d characters" % (PROXY_SECRET_ENV,
                                                                        MIN_SECRET_LENGTH))
        offered = lowered.get(HEADER_SECRET, "")
        if not hmac.compare_digest(offered.encode("utf-8"), secret.encode("utf-8")):
            return Denied(PROXY_SECRET_MISMATCH, "the request did not come through the proxy")
        subject = next((lowered[h] for h in HEADER_USER if lowered.get(h)), "")
        if not subject:
            return Denied(NO_IDENTITY_HEADER, "the proxy did not forward a signed-in user")
        return _authorise(subject, mode, env)

    if mode == MODE_OIDC:
        if oidc_user is None:
            return Denied(OIDC_NOT_AVAILABLE, "st.login is not available or not configured")
        if not oidc_user.get("is_logged_in"):
            return Denied(NOT_SIGNED_IN, "sign in to continue")
        subject = str(oidc_user.get("email") or oidc_user.get("sub") or "")
        if not subject:
            return Denied(NO_IDENTITY_HEADER, "the identity provider returned no subject")
        if oidc_user.get("email") and oidc_user.get("email_verified") is False:
            return Denied(USER_NOT_AUTHORISED, "the e-mail address is not verified")
        refused = _check_claims(oidc_user, env)
        if refused is not None:
            return refused
        resolved = _authorise(subject, mode, env)
        if isinstance(resolved, Principal):
            return _check_role_claim(resolved, oidc_user, env)
        return resolved

    if mode == MODE_LOCAL:
        if is_production(env):
            return Denied(LOCAL_MODE_REFUSED, "local mode is not allowed in production")
        address = (server_address or "").strip().lower()
        if address not in ("127.0.0.1", "localhost", "::1"):
            return Denied(LOCAL_MODE_REFUSED,
                          "local mode needs a loopback address, not %r" % (address or "unset"))
        return Principal("u_local_operator", "t_local", POLICY.OWNER, mode, "Local operator")

    return Denied(AUTH_PROVIDER_CONFIGURATION_REQUIRED,
                  "%s is not set to proxy, oidc or local" % MODE_ENV)


# ------------------------------------------------------------------ session lifetime
def session_limits(env: Optional[Mapping[str, str]] = None):
    env = os.environ if env is None else env

    def _number(name, default):
        try:
            value = float(env.get(name, default))
        except (TypeError, ValueError):
            return float(default)
        return value if value > 0 else float(default)
    return _number(MAX_SESSION_ENV, DEFAULT_MAX_SESSION), _number(IDLE_SESSION_ENV,
                                                                 DEFAULT_IDLE_SESSION)


def check_session(state: Dict[str, Any], principal: Principal, now: Optional[float] = None,
                  env: Optional[Mapping[str, str]] = None):
    """
    Apply the absolute and idle limits to one browser session's state.

    Returns the principal, or Denied(SESSION_EXPIRED). A session that changes user is treated
    as a new session: its state is cleared, so nothing loaded by the previous user remains.
    """
    now = time.time() if now is None else now
    longest, idle = session_limits(env)
    record = state.get("_access_session")
    if record and record.get("user_id") != principal.user_id:
        for key in list(state.keys()):
            del state[key]
        record = None
    if record is None:
        state["_access_session"] = {"user_id": principal.user_id, "started": now,
                                    "last_seen": now}
        return principal
    if now - record["started"] > longest or now - record["last_seen"] > idle:
        for key in list(state.keys()):
            del state[key]
        return Denied(SESSION_EXPIRED, "the session expired; sign in again")
    record["last_seen"] = now
    return principal
