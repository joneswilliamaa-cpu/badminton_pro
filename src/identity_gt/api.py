"""
WSGI JSON API over IdentityGTService (stdlib only; `scripts/identity_gt.py serve-api` binds it to
127.0.0.1). It decides nothing: every rule is in the service.

* Identity comes from `Authorization: Bearer <token>` only. A token in the query string is
  refused (URLs end up in logs and browser history).
* Every reviewer_id / assignment_id / session_id / role in the URL path, query string or body is
  a CLAIM checked against the authenticated principal (FORGED_IDENTITY on mismatch), except on
  ADMIN routes, where a session id in the path names the session being managed.
* Unknown query parameters are refused, so no hidden switch (?debug=1, ?include=...) can exist.
* Every response, error or not, carries Cache-Control: no-store, private and
  Vary: Authorization, so no shared cache can hand one reviewer's response to another.
* There is no debug, export-all or listing route for primary reviewers.
"""
from __future__ import annotations

import base64
import json
import re
import traceback
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import parse_qs

from src.identity_gt import schema as S
from src.identity_gt.service import IdentityGTService

CLAIM_KEYS = ("reviewer_id", "assignment_id", "session_id", "role")
MAX_BODY = 1 << 20
SECURITY_HEADERS = [
    ("Cache-Control", "no-store, private, max-age=0"),
    ("Pragma", "no-cache"),
    ("Vary", "Authorization"),
    ("X-Content-Type-Options", "nosniff"),
    ("Referrer-Policy", "no-referrer"),
]


class API:
    def __init__(self, service: IdentityGTService):
        self.svc = service
        R = self._route
        self.routes: List[Tuple[str, re.Pattern, Callable, Tuple[str, ...]]] = [
            R("GET", r"/api/v1/me", self.me),
            R("POST", r"/api/v1/start", self.start),
            R("GET", r"/api/v1/items", self.items),
            R("GET", r"/api/v1/items/(?P<item_id>[^/]+)", self.item),
            R("GET", r"/api/v1/items/(?P<item_id>[^/]+)/frames/(?P<frame>\d+)", self.frame,
              ("kind",)),
            R("GET", r"/api/v1/submissions", self.my_submissions),
            R("POST", r"/api/v1/submissions", self.submit),
            R("POST", r"/api/v1/lock", self.lock),
            R("GET", r"/api/v1/export", self.export),
            # resource-addressed forms of the same reads: the ids in the path are claims
            R("GET", r"/api/v1/sessions/(?P<session_id>[^/]+)/items", self.items),
            R("GET", r"/api/v1/assignments/(?P<assignment_id>[^/]+)/submissions",
              self.my_submissions),
            R("GET", r"/api/v1/reviewers/(?P<reviewer_id>[^/]+)/submissions",
              self.my_submissions),
            R("GET", r"/api/v1/adjudication/disagreements", self.disagreements),
            R("POST", r"/api/v1/adjudication/decisions", self.adjudicate),
            R("GET", r"/api/v1/admin/sessions", self.admin_sessions),
            R("GET", r"/api/v1/admin/sessions/(?P<session_id>[^/]+)", self.admin_session),
            R("POST", r"/api/v1/admin/sessions/(?P<session_id>[^/]+)/assignments",
              self.admin_assign),
            R("POST", r"/api/v1/admin/sessions/(?P<session_id>[^/]+)/start-adjudication",
              self.admin_start_adjudication),
            R("POST", r"/api/v1/admin/sessions/(?P<session_id>[^/]+)/freeze", self.admin_freeze),
            R("POST", r"/api/v1/admin/sessions/(?P<session_id>[^/]+)/invalidate",
              self.admin_invalidate),
            R("GET", r"/api/v1/admin/sessions/(?P<session_id>[^/]+)/export",
              self.admin_export),
        ]

    @staticmethod
    def _route(method, pattern, fn, extra_query=()):
        return method, re.compile("^" + pattern + "$"), fn, tuple(extra_query)

    # --------------------------------------------------------------------------- WSGI
    def __call__(self, environ, start_response):
        status, body, ctype = self.handle(environ)
        headers = [("Content-Type", ctype), ("Content-Length", str(len(body)))] + \
            SECURITY_HEADERS
        start_response(status, headers)
        return [body]

    def handle(self, environ) -> Tuple[str, bytes, str]:
        method = environ.get("REQUEST_METHOD", "GET").upper()
        path = environ.get("PATH_INFO", "") or "/"
        query = {k: v[-1] for k, v in parse_qs(environ.get("QUERY_STRING", ""),
                                                 keep_blank_values=True).items()}
        try:
            if "token" in query or "access_token" in query:
                raise S.ValidationError("TOKEN_IN_URL_REFUSED: send the token in the "
                                        "Authorization header")
            for m, rx, fn, extra in self.routes:
                mt = rx.match(path)
                if mt and m == method:
                    unknown = set(query) - set(CLAIM_KEYS) - set(extra)
                    if unknown:
                        raise S.ValidationError(f"unknown query parameter(s) {sorted(unknown)}")
                    token = self._token(environ)
                    body = self._body(environ) if method == "POST" else {}
                    out = fn(token=token, path=mt.groupdict(), query=query, body=body)
                    if isinstance(out, tuple) and out and out[0] == "PNG":
                        return "200 OK", out[1], "image/png"
                    return "200 OK", _json({"ok": True, "data": out}), "application/json"
            if any(rx.match(path) for _, rx, _, _ in self.routes):
                raise _MethodNotAllowed()
            raise S.NotFound("no such route")
        except _MethodNotAllowed:
            return "405 Method Not Allowed", _json({"ok": False, "error": "METHOD_NOT_ALLOWED"}), \
                "application/json"
        except S.IdentityGTError as exc:
            return f"{exc.status} {_REASON.get(exc.status, 'Error')}", _json(
                {"ok": False, "error": exc.code, "message": str(exc)}), "application/json"
        except Exception:                                              # noqa: BLE001
            traceback.print_exc()
            return "500 Internal Server Error", _json({"ok": False, "error": "INTERNAL"}), \
                "application/json"

    @staticmethod
    def _token(environ) -> Optional[str]:
        h = environ.get("HTTP_AUTHORIZATION", "")
        if h.startswith("Bearer "):
            return h[len("Bearer "):].strip()
        return None

    @staticmethod
    def _body(environ) -> Dict[str, Any]:
        try:
            n = int(environ.get("CONTENT_LENGTH") or 0)
        except ValueError:
            n = 0
        if n > MAX_BODY:
            raise S.ValidationError("request body too large")
        raw = environ["wsgi.input"].read(n) if n else b""
        if not raw:
            return {}
        try:
            body = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise S.ValidationError("the body must be JSON") from None
        if not isinstance(body, dict):
            raise S.ValidationError("the body must be a JSON object")
        return body

    @staticmethod
    def _claims(path: Dict[str, Any], query: Dict[str, Any], body: Dict[str, Any]
                ) -> Dict[str, Any]:
        """Every place a client can name an identity. Conflicting values are themselves a
        forgery: the same key may not say two different things."""
        claims: Dict[str, Any] = {}
        for src in (path, query, body):
            for k in CLAIM_KEYS:
                if k in src and src[k] is not None:
                    if k in claims and str(claims[k]) != str(src[k]):
                        raise S.Forbidden(f"FORGED_IDENTITY: conflicting {k} values")
                    claims[k] = src[k]
        return claims

    @staticmethod
    def _strict(body: Dict[str, Any], allowed: Tuple[str, ...]) -> None:
        unknown = set(body) - set(allowed) - set(CLAIM_KEYS)
        if unknown:
            raise S.ValidationError(f"unknown field(s) {sorted(unknown)}")

    # --------------------------------------------------------------------- primaries
    def me(self, token, path, query, body):
        return self.svc.whoami(token, claims=self._claims(path, query, body))

    def start(self, token, path, query, body):
        self._strict(body, ())
        return self.svc.start(token, claims=self._claims(path, query, body))

    def items(self, token, path, query, body):
        return self.svc.work_items(token, claims=self._claims(path, query, body))

    def item(self, token, path, query, body):
        return self.svc.work_item(token, path["item_id"],
                                  claims=self._claims(path, query, body))

    def frame(self, token, path, query, body):
        out = self.svc.frame_image(token, path["item_id"], int(path["frame"]),
                                   kind=query.get("kind", "full"),
                                   claims=self._claims(path, query, body))
        return ("PNG", out["png"])

    def my_submissions(self, token, path, query, body):
        return self.svc.my_submissions(token, claims=self._claims(path, query, body))

    def submit(self, token, path, query, body):
        self._strict(body, ("item_id", "identity_segments"))
        return self.svc.submit(token, body.get("item_id"), body.get("identity_segments"),
                               claims=self._claims(path, query, body))

    def lock(self, token, path, query, body):
        self._strict(body, ("confirm",))
        return self.svc.lock(token, confirm=body.get("confirm") is True,
                             claims=self._claims(path, query, body))

    def export(self, token, path, query, body):
        """The one export route a reviewer can reach: their own submissions. There is no
        parameter that widens it."""
        return self.svc.export_mine(token, claims=self._claims(path, query, body))

    # ------------------------------------------------------------------ adjudicator
    def disagreements(self, token, path, query, body):
        return self.svc.disagreements(token, claims=self._claims(path, query, body))

    def adjudicate(self, token, path, query, body):
        self._strict(body, ("disagreement_id", "disagreement_ids", "final_identity",
                            "final_uncertainty", "rationale"))
        ids = body.get("disagreement_ids") or [body.get("disagreement_id")]
        return self.svc.adjudicate_many(token, ids, body.get("final_identity"),
                                        body.get("final_uncertainty"), body.get("rationale"),
                                        claims=self._claims(path, query, body))

    # ------------------------------------------------------------------------ admin
    def admin_sessions(self, token, path, query, body):
        return self.svc.sessions(token)

    def admin_session(self, token, path, query, body):
        return self.svc.session(token, path["session_id"])

    def admin_assign(self, token, path, query, body):
        self._strict(body, ("reviewer", "assign_role"))
        return self.svc.assign(token, path["session_id"], body.get("reviewer"),
                               body.get("assign_role"))

    def admin_start_adjudication(self, token, path, query, body):
        return self.svc.start_adjudication(token, path["session_id"])

    def admin_freeze(self, token, path, query, body):
        self._strict(body, ("ground_truth_version",))
        return self.svc.freeze(token, path["session_id"], body.get("ground_truth_version"))

    def admin_invalidate(self, token, path, query, body):
        self._strict(body, ("reason",))
        return self.svc.invalidate(token, path["session_id"], body.get("reason"))

    def admin_export(self, token, path, query, body):
        return self.svc.export_final(token, path["session_id"])


class _MethodNotAllowed(Exception):
    pass


_REASON = {400: "Bad Request", 401: "Unauthorized", 403: "Forbidden", 404: "Not Found",
           409: "Conflict", 500: "Internal Server Error"}


def _json(obj: Any) -> bytes:
    def default(o):
        if isinstance(o, (bytes, bytearray)):
            return base64.b64encode(o).decode("ascii")
        return str(o)
    return json.dumps(obj, ensure_ascii=False, default=default).encode("utf-8")


def serve(service: IdentityGTService, port: int = 8535, host: str = "127.0.0.1") -> None:
    from wsgiref.simple_server import make_server
    if host not in ("127.0.0.1", "localhost", "::1"):
        raise SystemExit("the identity GT API binds to loopback only")
    with make_server(host, port, API(service)) as httpd:
        print(f"identity GT API on http://{host}:{port}/api/v1/ (loopback only)")
        httpd.serve_forever()
