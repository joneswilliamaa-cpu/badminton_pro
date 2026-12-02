"""
Access enforcement at the service boundary, whatever started the process.

Until round 004 the ownership checks in `guard.py` were attached only by the gated entry
`streamlit_app/dashboard/secure_app.py`. A process started another way (the legacy multi-page
dashboard, `run_coach_dashboard.py`, the COURTSIDE app, a script importing a service) read and
wrote every analysis with no check at all.

This module decides, once per process, which of two modes applies, and attaches the guard in the
enforced one. It is called from `streamlit_app/services/__init__.py` and
`src/scoreboard/__init__.py`, so importing ANY service, or the scoreboard store, settles the mode
before the first storage function can run.

    ENFORCED     the guard wraps every storage function. A caller with no signed-in principal
                 is refused (reads return what "not found" returns, writes raise). Selected when
                   * BADMINTON_DEPLOYMENT_MODE names a production deployment, or
                   * BADMINTON_AUTH_MODE is `proxy` or `oidc` (a multi-user sign-in), or
                   * BADMINTON_ENFORCE_ACCESS is 1/true/yes.
    DEVELOPMENT  nothing is wrapped: the single local operator, as before. Selected only when
                 none of the above holds. It cannot be selected in a production deployment:
                 BADMINTON_ENFORCE_ACCESS=0 there is ignored and recorded as refused.

Deny by default: an unreadable or unexpected setting resolves to ENFORCED, never to DEVELOPMENT.
"""
from __future__ import annotations

import os
import threading
from typing import Any, Dict, Mapping, Optional

ENFORCE_ENV = "BADMINTON_ENFORCE_ACCESS"
ENFORCED, DEVELOPMENT = "ENFORCED", "DEVELOPMENT"
_TRUE, _FALSE = ("1", "true", "yes", "on"), ("0", "false", "no", "off", "")

_LOCK = threading.RLock()
_STATE: Dict[str, Any] = {"mode": None, "reasons": [], "activating": False, "refused": []}


def decide(env: Optional[Mapping[str, str]] = None) -> Dict[str, Any]:
    """Which mode this environment selects, and why. Pure: changes nothing."""
    env = os.environ if env is None else env
    from streamlit_app.security import identity as IDENTITY
    reasons, refused = [], []
    deployment = str(env.get(IDENTITY.DEPLOYMENT_ENV, "")).strip().lower()
    auth = str(env.get(IDENTITY.MODE_ENV, "")).strip().lower()
    force = str(env.get(ENFORCE_ENV, "")).strip().lower()
    if IDENTITY.is_production(env):
        reasons.append("%s=%s is a production deployment" % (IDENTITY.DEPLOYMENT_ENV, deployment))
        if force in _FALSE and force:
            refused.append("%s=%s ignored: enforcement cannot be switched off in production"
                           % (ENFORCE_ENV, force))
    if auth in (IDENTITY.MODE_PROXY, IDENTITY.MODE_OIDC):
        reasons.append("%s=%s is a multi-user sign-in" % (IDENTITY.MODE_ENV, auth))
    if force in _TRUE:
        reasons.append("%s=%s" % (ENFORCE_ENV, force))
    elif force not in _FALSE:
        reasons.append("%s=%r is not a recognised value: enforcing" % (ENFORCE_ENV, force))
    if auth and auth not in (IDENTITY.MODE_PROXY, IDENTITY.MODE_OIDC, IDENTITY.MODE_LOCAL):
        reasons.append("%s=%r is not a recognised mode: enforcing" % (IDENTITY.MODE_ENV, auth))
    if deployment and not IDENTITY.is_production(env) and deployment not in (
            "development", "dev", "local", "research", "test"):
        reasons.append("%s=%r is not a recognised deployment: enforcing"
                       % (IDENTITY.DEPLOYMENT_ENV, deployment))
    return {"mode": ENFORCED if reasons else DEVELOPMENT, "reasons": reasons, "refused": refused}


def activate(env: Optional[Mapping[str, str]] = None) -> str:
    """Settle the mode for this process and, when enforced, attach the guard. Idempotent."""
    with _LOCK:
        if _STATE["activating"]:
            return _STATE["mode"] or ENFORCED          # re-entered while the guard imports
        try:
            decision = decide(env)
        except Exception as exc:                                          # noqa: BLE001
            decision = {"mode": ENFORCED, "refused": [],
                        "reasons": ["the access settings could not be read (%s): enforcing"
                                    % type(exc).__name__]}
        _STATE.update(mode=decision["mode"], reasons=decision["reasons"],
                      refused=decision["refused"])
        if decision["mode"] == ENFORCED:
            _STATE["activating"] = True
            try:
                from streamlit_app.security import guard as GUARD
                if not GUARD.installed():
                    GUARD.install()
            finally:
                _STATE["activating"] = False
        return decision["mode"]


def status() -> Dict[str, Any]:
    """The settled mode, for the release gate and diagnostics."""
    from streamlit_app.security import guard as GUARD
    return {"mode": _STATE["mode"], "reasons": list(_STATE["reasons"]),
            "refused_overrides": list(_STATE["refused"]), "guard_installed": GUARD.installed()}
