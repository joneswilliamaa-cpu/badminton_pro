# Secure deployment files

For whoever deploys the coach dashboard for more than one person. Read
`reports/SECURE_DEPLOYMENT_ARCHITECTURE.md` first; it has the checklist.

**Status: not run.** Docker was not available when these were written. They were checked
statically by `tests/test_secure_deployment.py`. Treat them as a starting configuration to
build, test and adjust, not as a verified deployment.

| File | What it is |
| --- | --- |
| `docker-compose.yml` | the app on a private network, oauth2-proxy for sign-in, nginx for TLS and headers; only port 443 is published |
| `nginx.conf.template` | TLS, security headers, rate limits and the identity-header boundary |
| `access_roles.example.json` | the shape of the role mapping; an example, not real accounts |

## What you must supply (none of it is in the repository)

1. `secrets/proxy_shared_secret`: at least 32 random characters, for example from
   `python -c "import secrets; print(secrets.token_urlsafe(48))"`.
2. `secrets/oauth2_proxy.env`: your identity provider's client id, client secret and issuer
   URL, and a cookie secret.
3. `secrets/access_roles.json`: who may sign in, each with a role and a tenant.
4. `certs/fullchain.pem` and `certs/privkey.pem`.
5. Exact, digest-pinned tags for the three images (`APP_TAG`, `OAUTH2_PROXY_TAG`, `NGINX_TAG`).
6. `conf.d/proxy_secret.inc` for nginx, generated at start-up from the secret file. It holds
   one line: `proxy_set_header X-Badminton-Proxy-Secret "<the secret>";`. Do not write the
   secret into the template.

Until all of these exist the application shows only a "closed" page, by design.
