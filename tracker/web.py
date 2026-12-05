import json
import os
import re
import sqlite3
import sys
from contextlib import closing
from http import HTTPStatus
from http.cookies import CookieError
from pathlib import Path
from urllib.parse import urlsplit
from . import access, issues
from .issues import Problem
from .storage import connect, initialize, transaction

STATIC = Path(__file__).with_name("static")
ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript"),
    "/style.css": ("style.css", "text/css"),
    "/mark.svg": ("mark.svg", "image/svg+xml"),
}
ROUTE = re.compile(
    r"/(ui|api/v1)/projects/([A-Z]+)/issues(?:/([A-Z]+-[1-9][0-9]*)(?:/(claim|release|notes))?)?"
)
GUARDS = [
    ("X-Content-Type-Options", "nosniff"),
    ("Referrer-Policy", "no-referrer"),
    ("Cache-Control", "no-store"),
    (
        "Content-Security-Policy",
        "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
    ),
]


def body(env):
    if env.get("CONTENT_TYPE", "").split(";")[0] != "application/json":
        raise Problem(415, "Send application/json.")
    try:
        size = int(env.get("CONTENT_LENGTH") or 0)
    except (ValueError, TypeError):
        raise Problem(400, "Invalid content length.") from None
    if not 0 < size <= 120000:
        raise Problem(413, "Invalid request size.")
    try:
        value = json.loads(env["wsgi.input"].read(size))
    except (ValueError, RecursionError):
        raise Problem(400, "Invalid JSON.") from None
    if not isinstance(value, dict):
        raise Problem(400, "Expected a JSON object.")
    return value


def cookie(value, origin, age):
    flags = "; Secure" if origin.startswith("https://") else ""
    return (
        "Set-Cookie",
        f"tracker_session={value}; HttpOnly; SameSite=Strict; Path=/ui; Max-Age={age}{flags}",
    )


class App:
    def __init__(self, root, origin):
        parts = urlsplit(origin)
        if (
            origin != f"{parts.scheme}://{parts.netloc}"
            or parts.username
            or parts.password
            or not parts.hostname
            or not (
                parts.scheme == "https"
                or parts.scheme == "http"
                and parts.hostname in ("127.0.0.1", "localhost", "::1")
            )
        ):
            raise ValueError("Use a loopback HTTP origin or private HTTPS origin.")
        self.root, self.origin, self.host = root, origin, parts.netloc
        initialize(root)

    def __call__(self, env, start_response):
        headers = list(GUARDS)
        mime = "application/json"
        try:
            if env.get("HTTP_HOST", "") != self.host:
                raise Problem(400, "Invalid host.")
            method, path = env["REQUEST_METHOD"], env["PATH_INFO"]
            if method == "GET" and path in ASSETS:
                filename, mime = ASSETS[path]
                status, payload = 200, (STATIC / filename).read_bytes()
            else:
                status, result = self.api(env, method, path, headers)
                payload = json.dumps(result).encode()
        except Problem as exc:
            status, payload = exc.status, json.dumps({"error": str(exc)}).encode()
        except CookieError:
            status, payload = 401, b'{"error":"Invalid session."}'
        except sqlite3.OperationalError as exc:
            busy = getattr(exc, "sqlite_errorcode", 0) & 255 in (5, 6)
            status = 503 if busy else 500
            payload = b'{"error":"Storage unavailable."}'
            if busy:
                headers.append(("Retry-After", "1"))
            print("Database error:", type(exc).__name__, file=sys.stderr)
        except TimeoutError:
            status, payload = 408, b'{"error":"Request timed out."}'
        except Exception as exc:
            print("Request failed:", type(exc).__name__, file=sys.stderr)
            status, payload = 500, b'{"error":"Internal service error."}'
        start_response(
            f"{status} {HTTPStatus(status).phrase}",
            headers + [("Content-Type", mime), ("Content-Length", str(len(payload)))],
        )
        return [payload]

    def api(self, env, method, path, headers):
        browser = path.startswith("/ui/")
        if browser and method != "GET" and env.get("HTTP_ORIGIN") != self.origin:
            raise Problem(403, "Unexpected origin.")
        with closing(connect(self.root / "auth.sqlite")) as auth:
            if path == "/ui/login" and method == "POST":
                if env.get("HTTP_AUTHORIZATION"):
                    raise Problem(401, "Use a browser sign-in code.")
                key = access.exchange(auth, body(env).get("code"))
                headers.append(cookie(key, self.origin, access.SESSION_AGE))
                return 200, {"signed_in": True}
            if (
                path == "/ui/session"
                and method == "GET"
                and not (env.get("HTTP_COOKIE") or env.get("HTTP_AUTHORIZATION"))
            ):
                return 200, {"signed_in": False}
            if browser:
                session, name = access.session_identity(auth, env)
                if path == "/ui/logout" and method == "POST":
                    auth.execute("DELETE FROM sessions WHERE hash=?", (session,))
                    headers.append(cookie("", self.origin, 0))
                    return 200, {"signed_in": False}
                if path == "/ui/session" and method == "GET":
                    return 200, {
                        "signed_in": True,
                        "name": name,
                        "role": "owner" if name == "owner" else "reviewer",
                        "projects": issues.PROJECTS,
                    }
                if name != "owner" and method != "GET":
                    raise Problem(403, "Reviewer access is read-only.")
            match = ROUTE.fullmatch(path)
            if not match:
                raise Problem(404, "Unknown route.")
            _, project, key, sub = match.groups()
            action = {
                (False, None, "GET"): "read",
                (True, None, "GET"): "read",
                (False, None, "POST"): "create",
                (True, None, "PATCH"): "update",
                (True, "notes", "POST"): "update",
                (True, "release", "POST"): "claim",
                (True, "claim", "POST"): "claim",
            }.get((bool(key), sub, method))
            if not action:
                raise Problem(405, "Unsupported method.")
            if not browser:
                access.principal(auth, env, project, action)
            if project not in issues.PROJECTS:
                raise Problem(404, "Unknown project.")
            with closing(connect(self.root / "issues.sqlite")) as db:
                if action == "read":
                    if key:
                        return 200, issues.detail(db, project, key)
                    return 200, issues.listing(db, project)
                # Read only after preflight. No database lock spans request input.
                data = body(env)
                with transaction(auth):
                    if browser:
                        _, name = access.session_identity(auth, env)
                        if name != "owner":
                            raise Problem(403, "Reviewer access is read-only.")
                        subject, scopes = None, access.ACTIONS
                    else:
                        subject, scopes = access.principal(auth, env, project, action)
                    if action == "create":
                        result = issues.create(db, project, data, subject)
                    elif action == "claim":
                        if not subject or data:
                            raise Problem(
                                422, "Agent claim and release take an empty object."
                            )
                        op = issues.claim if sub == "claim" else issues.release
                        result = op(db, project, key, subject)
                    elif sub == "notes":
                        result = issues.note(db, project, key, data, subject)
                    else:
                        result = issues.update(db, project, key, data, subject)
                    if "read" not in scopes:
                        result = {field: result[field] for field in ("id", "revision")}
                    return 201 if action == "create" or sub == "notes" else 200, result


def make_app():
    os.umask(0o077)
    origin = os.environ.get("TRACKER_ORIGIN", "")
    if not origin.startswith("https://"):
        raise ValueError("Set TRACKER_ORIGIN to the external HTTPS origin.")
    return App(Path(os.environ.get("TRACKER_HOME", ".local")), origin)
