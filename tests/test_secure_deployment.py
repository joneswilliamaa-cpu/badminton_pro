"""
Deployment boundary, checked statically (BADMINTON-PRODUCTION-HARDENING-002, phase A7).

Docker was not available, so nothing here builds or runs an image. These tests read the
Dockerfile and the files in deploy/secure/ and assert the properties the architecture
depends on. They cannot show that the deployment works.
"""
from __future__ import annotations

import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

DEPLOY = os.path.join(ROOT, "deploy", "secure")


def _read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as handle:
        return handle.read()


def _service(compose: str, name: str) -> str:
    """The text of one top-level service block of the compose file."""
    block = re.search(r"^  %s:\n(.*?)(?=^  [a-z0-9\-]+:\n|^[a-z]+:\n)" % re.escape(name),
                      compose, re.S | re.M)
    assert block, name
    return block.group(1)


def test_01_the_container_starts_the_gated_entry_not_the_bare_dashboard():
    dockerfile = _read("Dockerfile")
    command = dockerfile[dockerfile.rindex("\nCMD "):]
    assert "streamlit_app/dashboard/secure_app.py" in command
    assert "streamlit_app/dashboard/app.py" not in command
    assert '"--server.enableXsrfProtection", "true"' in command
    assert '"--global.developmentMode", "false"' in command
    assert '"--client.showErrorDetails", "false"' in command


def test_02_the_image_sets_no_auth_mode_so_it_is_closed_until_configured():
    dockerfile = _read("Dockerfile")
    assert "BADMINTON_AUTH_MODE" not in re.sub(r"(?m)^#.*$", "", dockerfile)
    assert "BADMINTON_DEPLOYMENT_MODE=commercial_production" in dockerfile
    from streamlit_app.security import identity as ID
    outcome = ID.resolve({}, {ID.DEPLOYMENT_ENV: "commercial_production"})
    assert isinstance(outcome, ID.Denied)
    local = ID.resolve({}, {ID.DEPLOYMENT_ENV: "commercial_production", ID.MODE_ENV: "local"},
                       server_address="127.0.0.1")
    assert isinstance(local, ID.Denied), "local mode must not open a production image"


def test_03_the_image_runs_as_a_non_root_user_with_a_healthcheck_and_one_port():
    dockerfile = _read("Dockerfile")
    assert re.search(r"(?m)^USER coach$", dockerfile)
    assert re.findall(r"(?m)^EXPOSE (.+)$", dockerfile) == ["8502"]
    assert "HEALTHCHECK" in dockerfile


def test_04_only_the_proxy_publishes_a_port_and_the_app_network_is_internal():
    compose = _read("deploy", "secure", "docker-compose.yml")
    app, proxy, oauth = (_service(compose, n) for n in ("app", "proxy", "oauth2-proxy"))
    assert "ports:" not in app and "ports:" not in oauth
    assert re.search(r'ports:\n\s+- "443:8443"', proxy)
    assert "networks: [backend]" in app, "the app is on the private network only"
    assert re.search(r"backend:\n\s+internal: true", compose)
    assert "network_mode: host" not in compose


def test_05_the_app_container_is_hardened_and_configured_for_proxy_auth():
    app = _service(_read("deploy", "secure", "docker-compose.yml"), "app")
    for needle in ("read_only: true", "cap_drop: [ALL]", "no-new-privileges:true",
                   "BADMINTON_AUTH_MODE: proxy", "BADMINTON_AUTH_PROXY_SECRET_FILE",
                   "BADMINTON_ACCESS_ROLES_FILE"):
        assert needle in app, needle
    assert "privileged" not in app


def test_06_no_secret_value_is_written_in_any_deployment_file_or_the_dockerfile():
    for name in os.listdir(DEPLOY):
        text = _read("deploy", "secure", name)
        assert not re.search(r"(?i)(client_secret|cookie_secret|password)\s*[:=]\s*\S+", text), name
        assert "BEGIN PRIVATE KEY" not in text and "BEGIN RSA" not in text, name
    compose = _read("deploy", "secure", "docker-compose.yml")
    assert "BADMINTON_AUTH_PROXY_SECRET:" not in compose, "the secret is mounted, not inlined"
    assert "file: ./secrets/proxy_shared_secret" in compose
    dockerfile = _read("Dockerfile")
    assert not re.search(r"(?i)(secret|token|password)\s*=\s*\S+", dockerfile)
    ignore = _read(".dockerignore")
    assert "!deploy" not in ignore, "deployment files and secrets stay out of the image"


def test_07_image_tags_must_be_supplied_and_are_never_latest():
    compose = _read("deploy", "secure", "docker-compose.yml")
    images = re.findall(r"(?m)^\s+image:\s*(\S.*)$", compose)
    assert len(images) == 3
    for image in images:
        assert ":latest" not in image and "${" in image and ":?" in image, image


def test_08_the_proxy_replaces_client_identity_headers_and_adds_the_secret():
    conf = _read("deploy", "secure", "nginx.conf.template")
    location = conf[conf.index("location / {"):conf.index("location @signin")]
    assert "auth_request /oauth2/auth;" in location
    assert re.search(r"proxy_set_header X-Auth-Request-Email\s+\$auth_email;", location)
    for header in ("X-Auth-Request-User", "X-Forwarded-Email", "X-Forwarded-User"):
        assert re.search(r'proxy_set_header %s\s+"";' % header, location), header
    assert "include /etc/nginx/conf.d/proxy_secret.inc;" in location
    assert "X-Badminton-Proxy-Secret" not in re.sub(r"(?m)^\s*#.*$", "", conf), \
        "the secret header line is generated at start-up, not stored in the template"
    assert "$http_x_auth_request_email" not in conf and "$http_x_forwarded_user" not in conf


def test_09_the_proxy_header_names_match_the_ones_the_application_reads():
    from streamlit_app.security import identity as ID
    conf = _read("deploy", "secure", "nginx.conf.template").lower()
    assert "x-auth-request-email" in ID.HEADER_USER and "x-auth-request-email" in conf
    readme = _read("deploy", "secure", "README.md").lower()
    assert ID.HEADER_SECRET in readme


def test_10_tls_security_headers_rate_limits_and_websocket_upgrade_are_configured():
    conf = _read("deploy", "secure", "nginx.conf.template")
    for needle in ("listen 8443 ssl;", "ssl_protocols       TLSv1.2 TLSv1.3;",
                   "Strict-Transport-Security", "X-Content-Type-Options", "X-Frame-Options",
                   "Content-Security-Policy", "frame-ancestors 'none'", "server_tokens off;",
                   "limit_req_zone", "limit_req zone=signin", "limit_req zone=general",
                   "proxy_set_header Upgrade $http_upgrade;"):
        assert needle in conf, needle
    assert "listen 80" not in conf and "TLSv1.1" not in conf and "SSLv3" not in conf


def test_11_the_session_cookie_is_secure_httponly_and_expires():
    oauth = _service(_read("deploy", "secure", "docker-compose.yml"), "oauth2-proxy")
    for needle in ('OAUTH2_PROXY_COOKIE_SECURE: "true"', 'OAUTH2_PROXY_COOKIE_HTTPONLY: "true"',
                   "OAUTH2_PROXY_COOKIE_SAMESITE: lax", "OAUTH2_PROXY_COOKIE_EXPIRE: 8h"):
        assert needle in oauth, needle


def test_12_the_example_role_file_is_marked_as_an_example_and_uses_reserved_domains():
    doc = json.loads(_read("deploy", "secure", "access_roles.example.json"))
    assert "EXAMPLE ONLY" in doc["_comment"]
    from streamlit_app.security import policy as POLICY
    for address, entry in doc["users"].items():
        assert address.endswith(".example"), "RFC 2606 reserved domain only"
        assert entry["role"] in POLICY.ROLES and entry["tenant"]
    assert not os.path.exists(os.path.join(DEPLOY, "secrets")), "no secrets folder is shipped"


def test_13_the_local_launch_configuration_still_binds_loopback():
    config = _read(".streamlit", "config.toml")
    assert re.search(r'(?m)^address = "127\.0\.0\.1"$', config)
    assert "enableXsrfProtection = false" not in config and "enableCORS = false" not in config


def test_14_the_secret_can_come_from_a_mounted_file_and_a_short_one_is_refused():
    import tempfile
    from streamlit_app.security import identity as ID
    folder = tempfile.mkdtemp()
    roles = os.path.join(folder, "roles.json")
    with open(roles, "w", encoding="utf-8") as handle:
        json.dump({"users": {"a@x.example": {"role": "VIEWER", "tenant": "x"}}}, handle)
    secret_file = os.path.join(folder, "secret")
    with open(secret_file, "w", encoding="utf-8") as handle:
        handle.write("z" * 48 + "\n")
    env = {ID.MODE_ENV: "proxy", ID.PROXY_SECRET_ENV + "_FILE": secret_file,
           ID.ROLES_FILE_ENV: roles}
    good = ID.resolve({"x-badminton-proxy-secret": "z" * 48,
                       "x-auth-request-email": "a@x.example"}, env)
    assert isinstance(good, ID.Principal)
    with open(secret_file, "w", encoding="utf-8") as handle:
        handle.write("short")
    assert ID.resolve({"x-badminton-proxy-secret": "short",
                       "x-auth-request-email": "a@x.example"}, env).reason \
        == ID.PROXY_SECRET_MISSING
