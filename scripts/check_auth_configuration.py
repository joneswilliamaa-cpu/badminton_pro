"""
Is sign-in configured for this deployment? Reports what is present and what is missing.

    python scripts/check_auth_configuration.py [--oauth2-proxy-env FILE] [--secrets-toml FILE]
                                               [--certs DIR] [--probe] [--out FILE]

It never prints a secret: every sensitive value is reported as present or absent, with its
length. It creates nothing. Without owner-supplied provider details the answer is
PENDING_CONFIGURATION; with them it is CONFIGURED_UNVERIFIED until a person has signed in through
the running deployment (this script cannot do that). `--probe` fetches the configured issuer's
public discovery document and checks that the issuer it names is the configured one; it is
skipped when no issuer is configured, and a provider that cannot be reached is reported as such,
never as a pass.

Exit code: 0 configured (unverified), 2 pending configuration, 3 configuration invalid.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.security import identity as ID                        # noqa: E402
from streamlit_app.security import policy as POLICY                      # noqa: E402

PENDING, UNVERIFIED, INVALID = "PENDING_CONFIGURATION", "CONFIGURED_UNVERIFIED", "INVALID"
OAUTH2_PROXY_REQUIRED = ("OAUTH2_PROXY_PROVIDER", "OAUTH2_PROXY_OIDC_ISSUER_URL",
                         "OAUTH2_PROXY_CLIENT_ID", "OAUTH2_PROXY_CLIENT_SECRET",
                         "OAUTH2_PROXY_COOKIE_SECRET", "OAUTH2_PROXY_REDIRECT_URL")
SECRET_NAMES = ("SECRET", "PASSWORD", "TOKEN", "KEY")
STREAMLIT_AUTH_REQUIRED = ("redirect_uri", "cookie_secret", "client_id", "client_secret",
                           "server_metadata_url")


def _item(name, ok, detail, required=True):
    return {"item": name, "ok": bool(ok), "required": required, "detail": detail}


def _redact(name, value):
    if value in (None, ""):
        return "absent"
    if any(part in name.upper() for part in SECRET_NAMES):
        return "present (%d characters)" % len(str(value))
    return str(value)


def read_env_file(path):
    values = {}
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def _roles(env):
    path = env.get(ID.ROLES_FILE_ENV)
    if not path:
        return _item("role mapping file", False, "%s is not set" % ID.ROLES_FILE_ENV)
    if not os.path.isfile(path):
        return _item("role mapping file", False, "the file named by %s does not exist"
                     % ID.ROLES_FILE_ENV)
    try:
        users = json.load(open(path, encoding="utf-8")).get("users")
    except (OSError, ValueError):
        return _item("role mapping file", False, "not valid JSON")
    if not isinstance(users, dict) or not users:
        return _item("role mapping file", False, "no users are listed")
    bad = [1 for entry in users.values() if not isinstance(entry, dict)
           or entry.get("role") not in POLICY.ROLES or not entry.get("tenant")]
    placeholder = [u for u in users if u.endswith((".example", ".invalid", ".test"))]
    if bad:
        return _item("role mapping file", False, "%d of %d entries have an invalid role or no "
                     "tenant" % (len(bad), len(users)))
    if placeholder:
        return _item("role mapping file", False, "%d of %d accounts use a placeholder domain: "
                     "this is the example file, not a real mapping" % (len(placeholder),
                                                                       len(users)))
    return _item("role mapping file", True, "%d accounts, all with a valid role and tenant"
                 % len(users))


def check(env=None, oauth2_proxy_env=None, secrets_toml=None, certs=None, probe=False,
          fetch=None):
    env = dict(os.environ if env is None else env)
    mode = str(env.get(ID.MODE_ENV, "")).strip().lower()
    items = [_item("sign-in mode", mode in (ID.MODE_PROXY, ID.MODE_OIDC),
                   "%s = %r (proxy or oidc is needed for a shared deployment)"
                   % (ID.MODE_ENV, mode or "unset"))]
    issuer = ""
    if mode == ID.MODE_PROXY or not mode:
        secret = ID._proxy_secret(env)
        items.append(_item("proxy shared secret", len(secret) >= ID.MIN_SECRET_LENGTH,
                           "present (%d characters)" % len(secret) if secret else "absent"))
        items.append(_roles(env))
        if oauth2_proxy_env and os.path.isfile(oauth2_proxy_env):
            values = read_env_file(oauth2_proxy_env)
            for name in OAUTH2_PROXY_REQUIRED:
                value = values.get(name, "")
                filled = bool(value) and "REPLACE" not in value.upper() \
                    and not value.startswith("<")
                items.append(_item(name, filled, _redact(name, value) if filled
                                   else "absent or still a placeholder"))
            redirect = values.get("OAUTH2_PROXY_REDIRECT_URL", "")
            items.append(_item("redirect URL uses TLS", redirect.startswith("https://"),
                               "https required" if not redirect.startswith("https://") else "https"))
            issuer = values.get("OAUTH2_PROXY_OIDC_ISSUER_URL", "")
            if "REPLACE" in issuer.upper() or issuer.startswith("<"):
                issuer = ""
        else:
            items.append(_item("oauth2-proxy provider settings", False,
                               "no settings file was given or found (issuer, client id, client "
                               "secret, cookie secret, redirect URL)"))
        if certs:
            for name in ("fullchain.pem", "privkey.pem"):
                items.append(_item("TLS " + name, os.path.isfile(os.path.join(certs, name)),
                                   "present" if os.path.isfile(os.path.join(certs, name))
                                   else "absent"))
        else:
            items.append(_item("TLS certificate", False, "no certificate folder was given"))
    if mode == ID.MODE_OIDC:
        try:
            import authlib                                                # noqa: F401
            items.append(_item("authlib package", True, "importable"))
        except Exception:                                                 # noqa: BLE001
            items.append(_item("authlib package", False, "not installed: Streamlit's st.login "
                               "cannot run; it is not in requirements/runtime.lock.txt"))
        auth = {}
        if secrets_toml and os.path.isfile(secrets_toml):
            import tomllib
            with open(secrets_toml, "rb") as handle:
                auth = tomllib.load(handle).get("auth") or {}
        for name in STREAMLIT_AUTH_REQUIRED:
            items.append(_item("[auth] " + name, bool(auth.get(name)), _redact(name, auth.get(name))))
        items.append(_item("[auth] redirect_uri uses TLS",
                           str(auth.get("redirect_uri", "")).startswith("https://"),
                           "https required"))
        issuer = str(env.get(ID.OIDC_ISSUER_ENV, "")).strip()
        items.append(_item(ID.OIDC_ISSUER_ENV, bool(issuer), issuer or "absent"))
        items.append(_item(ID.OIDC_AUDIENCE_ENV, bool(env.get(ID.OIDC_AUDIENCE_ENV)),
                           env.get(ID.OIDC_AUDIENCE_ENV) or "absent"))
        items.append(_roles(env))

    probe_result = {"attempted": False, "result": "NOT_RUN"}
    if probe:
        if not issuer:
            probe_result = {"attempted": False, "result": "SKIPPED_NO_ISSUER_CONFIGURED"}
        else:
            probe_result = _probe(issuer, fetch)
    missing = [i for i in items if i["required"] and not i["ok"]]
    status = PENDING if missing else UNVERIFIED
    if probe_result.get("result") == "ISSUER_MISMATCH":
        status = INVALID
    return {"schema": "auth_configuration_check/1",
            "checked_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "status": status, "reason_code": ID.AUTH_PROVIDER_CONFIGURATION_REQUIRED
            if status == PENDING else None,
            "mode": mode or None, "items": items,
            "missing": [i["item"] for i in missing], "provider_probe": probe_result,
            "real_sign_in_tested": False,
            "note": "A real sign-in can only be verified by a person signing in through the "
                    "running deployment. This check never reports that as done."}


def _probe(issuer, fetch=None):
    url = issuer.rstrip("/") + "/.well-known/openid-configuration"
    if not url.startswith("https://"):
        return {"attempted": False, "result": "REFUSED_ISSUER_NOT_HTTPS"}
    try:
        if fetch is None:
            import urllib.request
            with urllib.request.urlopen(url, timeout=10) as response:   # noqa: S310 (https only)
                document = json.loads(response.read().decode("utf-8"))
        else:
            document = fetch(url)
    except Exception as exc:                                              # noqa: BLE001
        return {"attempted": True, "result": "PROVIDER_UNREACHABLE", "error": type(exc).__name__}
    named = str(document.get("issuer", ""))
    if named.rstrip("/") != issuer.rstrip("/"):
        return {"attempted": True, "result": "ISSUER_MISMATCH", "document_issuer": named}
    wanted = ("authorization_endpoint", "token_endpoint", "jwks_uri")
    return {"attempted": True, "result": "DISCOVERY_OK",
            "endpoints_present": {k: bool(document.get(k)) for k in wanted},
            "end_session_endpoint": bool(document.get("end_session_endpoint"))}


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--oauth2-proxy-env", default=os.path.join(ROOT, "deploy", "secure",
                                                                   "secrets", "oauth2_proxy.env"))
    parser.add_argument("--secrets-toml", default=os.path.join(ROOT, ".streamlit", "secrets.toml"))
    parser.add_argument("--certs", default=os.path.join(ROOT, "deploy", "secure", "certs"))
    parser.add_argument("--probe", action="store_true")
    parser.add_argument("--out")
    args = parser.parse_args(argv)
    result = check(None, args.oauth2_proxy_env, args.secrets_toml,
                   args.certs if os.path.isdir(args.certs) else None, args.probe)
    text = json.dumps(result, indent=1)
    if args.out:
        with open(args.out, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text + "\n")
    print(text)
    return {UNVERIFIED: 0, PENDING: 2, INVALID: 3}[result["status"]]


if __name__ == "__main__":
    sys.exit(main())
