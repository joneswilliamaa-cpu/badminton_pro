"""
The multi-user entry point for the coach dashboard.

    python scripts/streamlit_entry.py run streamlit_app/dashboard/secure_app.py ...

It does three things, in this order, on every script run:

  1. resolves who is calling (`streamlit_app/security/identity.py`) and stops with a plain
     message if nobody is, or if sign-in is not configured. Nothing of the dashboard is
     imported or rendered before that;
  2. installs the server-side ownership checks in front of the storage functions
     (`streamlit_app/security/guard.py`);
  3. runs the unchanged dashboard script, `app.py`.

`app.py` itself is not edited and still works for a single local operator through
`run_coach_dashboard.py`. A shared deployment must start THIS file.
"""
from __future__ import annotations

import os
import runpy
import sys

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.security import guard as GUARD                        # noqa: E402
from streamlit_app.security import identity as IDENTITY                  # noqa: E402

MESSAGES = {
    IDENTITY.AUTH_PROVIDER_CONFIGURATION_REQUIRED:
        "Sign-in is not configured for this deployment, so the dashboard is closed.",
    IDENTITY.PROXY_SECRET_MISSING:
        "Sign-in is not configured for this deployment, so the dashboard is closed.",
    IDENTITY.PROXY_SECRET_MISMATCH: "This page must be opened through the sign-in address.",
    IDENTITY.NO_IDENTITY_HEADER: "You are not signed in.",
    IDENTITY.NOT_SIGNED_IN: "Sign in to continue.",
    IDENTITY.OIDC_NOT_AVAILABLE:
        "Sign-in is not configured for this deployment, so the dashboard is closed.",
    IDENTITY.ROLE_MAPPING_MISSING:
        "Sign-in is not configured for this deployment, so the dashboard is closed.",
    IDENTITY.USER_NOT_AUTHORISED: "Your account has not been given access to this dashboard.",
    IDENTITY.LOCAL_MODE_REFUSED:
        "Sign-in is not configured for this deployment, so the dashboard is closed.",
    IDENTITY.SESSION_EXPIRED: "Your session expired. Sign in again.",
    IDENTITY.TOKEN_ISSUER_MISMATCH: "This sign-in was not issued by this deployment's provider.",
    IDENTITY.TOKEN_AUDIENCE_MISMATCH: "This sign-in was issued for another application.",
    IDENTITY.TOKEN_EXPIRED: "Your sign-in expired. Sign in again.",
    IDENTITY.TOKEN_INVALID: "This sign-in could not be accepted.",
    IDENTITY.ROLE_CLAIM_MISSING: "Your account has not been given access to this dashboard.",
    IDENTITY.ROLE_CLAIM_MISMATCH: "Your account has not been given access to this dashboard.",
}


def _headers():
    try:
        return dict(st.context.headers)
    except Exception:                                                     # noqa: BLE001
        return {}


def _oidc_user():
    """Streamlit's own signed-in user, or None when st.login cannot be used here."""
    try:
        user = st.user
        claims = {"is_logged_in": bool(user.is_logged_in)}
        wanted = ["email", "sub", "email_verified", "iss", "aud", "exp"]
        role_claim = os.environ.get(IDENTITY.OIDC_ROLE_CLAIM_ENV, "").strip()
        if role_claim:
            wanted.append(role_claim)
        for name in wanted:
            claims[name] = user.get(name)
        return claims
    except Exception:                                                     # noqa: BLE001
        return None


def _server_address():
    try:
        from streamlit import config
        return config.get_option("server.address")
    except Exception:                                                     # noqa: BLE001
        return None


def gate():
    mode = os.environ.get(IDENTITY.MODE_ENV, "").strip().lower()
    outcome = GUARD.enter(st, _headers(),
                          _oidc_user() if mode == IDENTITY.MODE_OIDC else None,
                          _server_address())
    if isinstance(outcome, IDENTITY.Denied):
        # The reason code is shown; the detail (which may name a setting) goes to the log.
        st.error("🔒 " + MESSAGES.get(outcome.reason, "Access is closed."))
        st.caption("Reference: %s" % outcome.reason)
        if outcome.reason in (IDENTITY.TOKEN_EXPIRED, IDENTITY.SESSION_EXPIRED) \
                and mode == IDENTITY.MODE_OIDC:
            try:
                st.logout()               # drop the provider cookie so the next visit signs in
            except Exception:                                             # noqa: BLE001
                pass
        if outcome.reason == IDENTITY.NOT_SIGNED_IN:
            try:
                st.button("Sign in", on_click=st.login)
            except Exception:                                             # noqa: BLE001
                pass
        st.stop()
    return outcome


gate()
GUARD.install()
runpy.run_path(os.path.join(os.path.dirname(os.path.abspath(__file__)), "app.py"),
               run_name="__main__")
