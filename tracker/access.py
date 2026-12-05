"""Only independently generated opaque credentials can enter either surface."""
import hashlib
import re
import secrets
import time
from http.cookies import SimpleCookie
from .issues import PROJECTS, Problem
from .storage import transaction

ACTIONS = {"read", "create", "claim", "update"}
SESSION_AGE = 12 * 3600


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def mint(prefix):
    return prefix + secrets.token_urlsafe(32)


def reviewer_name(value):
    if value == "owner" or not re.fullmatch(r"[a-z][a-z0-9-]{0,39}", value):
        raise ValueError("Choose a lowercase reviewer name distinct from owner.")
    return value


def revoke_reviewer(db, name):
    name = reviewer_name(name)
    with transaction(db):
        db.execute("DELETE FROM codes WHERE subject=?", (name,))
        db.execute("DELETE FROM sessions WHERE subject=?", (name,))


def login_code(db, subject="owner"):
    code = mint("itc_")
    with transaction(db):
        db.execute("DELETE FROM codes WHERE expires<=?", (int(time.time()),))
        db.execute(
            "INSERT INTO codes VALUES (?,?,?)", (digest(code), int(time.time()) + 300, subject)
        )
    return code


def exchange(db, value):
    with transaction(db):
        if not isinstance(value, str) or not re.fullmatch(r"itc_[A-Za-z0-9_-]{43}", value):
            raise Problem(401, "Invalid sign-in code.")
        row = db.execute(
            "SELECT subject FROM codes WHERE hash=? AND expires>?",
            (digest(value), int(time.time())),
        ).fetchone()
        if row is None:
            raise Problem(
                401, "Code expired or already used. Generate another sign-in code."
            )
        db.execute("DELETE FROM codes WHERE hash=?", (digest(value),))
        session = mint("its_")
        db.execute("DELETE FROM sessions WHERE expires<=?", (int(time.time()),))
        db.execute(
            "INSERT INTO sessions VALUES (?,?,?)",
            (digest(session), int(time.time()) + SESSION_AGE, row["subject"]),
        )
    return session


def session_identity(db, env):
    cookie = SimpleCookie()
    cookie.load(env.get("HTTP_COOKIE", ""))
    raw = cookie["tracker_session"].value if "tracker_session" in cookie else ""
    key = digest(raw)
    row = db.execute(
        "SELECT subject FROM sessions WHERE hash=? AND expires>?", (key, int(time.time()))
    ).fetchone()
    if env.get("HTTP_AUTHORIZATION") or row is None:
        raise Problem(401, "Sign in to continue.")
    return key, row["subject"]


def token(db, project, subject, scopes):
    if (
        project not in PROJECTS
        or subject == "owner"
        or not re.fullmatch(r"[a-z][a-z0-9-]{0,39}", subject)
        or not scopes
        or set(scopes) - ACTIONS
    ):
        raise ValueError("Choose a project, lowercase agent name, and valid scopes.")
    raw = mint("ita_")
    db.execute(
        "INSERT INTO tokens VALUES (?,?,?,?)",
        (digest(raw), project, subject, ",".join(sorted(set(scopes)))),
    )
    return raw


def principal(db, env, project, action):
    auth = env.get("HTTP_AUTHORIZATION", "")
    if not auth.startswith("Bearer ita_") or env.get("HTTP_COOKIE"):
        raise Problem(401, "A scoped agent token is required.")
    row = db.execute(
        "SELECT * FROM tokens WHERE hash=?", (digest(auth[7:]),)
    ).fetchone()
    if row is None:
        raise Problem(401, "Invalid agent token.")
    if row["project"] != project or action not in row["scopes"].split(","):
        raise Problem(403, "Outside token scope.")
    return row["subject"], set(row["scopes"].split(","))
