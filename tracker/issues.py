"""Issue operations shared by the two independently authenticated surfaces."""
import json
import re
from datetime import datetime, timezone
from .storage import transaction

PROJECTS = {"ENG": "Engineering", "OPS": "Operations"}
STATUSES = ("Backlog", "Todo", "In progress", "Done")
PRIORITIES = ("None", "Low", "Medium", "High", "Urgent")
DEFAULTS = dict(
    title="",
    description="",
    status="Todo",
    priority="None",
    assignee="",
    labels=[],
    links=[],
    decision="",
    owner="",
)
PR = re.compile(
    r"https://github\.com/[A-Za-z0-9_-][A-Za-z0-9_.-]*/[A-Za-z0-9_-][A-Za-z0-9_.-]*/pull/[1-9][0-9]*"
)


class Problem(Exception):
    def __init__(self, status, message):
        self.status = status
        super().__init__(message)


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def string(value, limit, required=False):
    if (
        not isinstance(value, str)
        or len(value) > limit
        or (required and not value.strip())
        or "\x00" in value
    ):
        raise Problem(422, f"Enter valid text up to {limit} characters.")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise Problem(422, "Enter valid Unicode text.") from None
    return value.strip()


def fields(values, agent, current=None):
    if values.keys() - DEFAULTS.keys() or (agent and "assignee" in values):
        raise Problem(422, "Unknown or restricted field.")
    result = dict(current or DEFAULTS)
    for key, value in values.items():
        if key in ("links", "labels"):
            if not isinstance(value, list) or len(value) > 20:
                raise Problem(422, f"Use up to 20 {key}.")
            entries = [string(v, 400 if key == "links" else 40, True) for v in value]
            if key == "links" and any(not PR.fullmatch(v) for v in entries):
                raise Problem(422, "Enter a GitHub pull request URL.")
            result[key] = list(dict.fromkeys(entries))
        else:
            limit = {"title": 200, "description": 16000, "decision": 2000}.get(key, 80)
            result[key] = string(value, limit, key == "title")
    if (
        not result["title"]
        or result["status"] not in STATUSES
        or result["priority"] not in PRIORITIES
    ):
        raise Problem(422, "Check title, status and priority.")
    if bool(result["decision"]) != bool(result["owner"]):
        raise Problem(422, "A decision needs both a question and an owner.")
    return {
        key: json.dumps(result[key]) if key in ("labels", "links") else result[key]
        for key in DEFAULTS
    }


def unpack(row):
    data = dict(row)
    for key in ("labels", "links"):
        data[key] = json.loads(data[key])
    return data


def fetch(db, project, key):
    row = db.execute(
        "SELECT * FROM issues WHERE project=? AND id=?", (project, key)
    ).fetchone()
    if row is None:
        raise Problem(404, "Issue not found.")
    return unpack(row)


def detail(db, project, key):
    issue = fetch(db, project, key)
    issue["notes"] = [
        dict(row)
        for row in db.execute(
            "SELECT notes.* FROM notes JOIN issues ON issues.id=notes.issue WHERE issue=? AND issues.project=? ORDER BY notes.id",
            (key, project),
        )
    ]
    return issue


def listing(db, project):
    return [
        unpack(r)
        for r in db.execute(
            "SELECT * FROM issues WHERE project=? ORDER BY updated_at DESC,rowid DESC",
            (project,),
        )
    ]


def create(db, project, body, agent):
    props = fields(body, agent)
    with transaction(db):
        number = db.execute(
            "SELECT next_number FROM projects WHERE code=?", (project,)
        ).fetchone()[0]
        key = f"{project}-{number}"
        db.execute(
            "UPDATE projects SET next_number=next_number+1 WHERE code=?", (project,)
        )
        props.update(id=key, project=project, created_at=now(), updated_at=now())
        db.execute(
            f"INSERT INTO issues({','.join(props)}) VALUES ({','.join('?' for _ in props)})",
            tuple(props.values()),
        )
        return detail(db, project, key)


def claim(db, project, key, subject):
    with transaction(db):
        item = fetch(db, project, key)
        if item["claimed_by"] == subject and item["status"] != "Done":
            return detail(db, project, key)
        changed = db.execute(
            """UPDATE issues SET assignee=?, claimed_by=?, status='In progress',
            revision=revision+1, updated_at=? WHERE project=? AND id=? AND (assignee='' OR (assignee=? AND claimed_by='')) AND status!='Done'""",
            (subject, subject, now(), project, key, subject),
        ).rowcount
        if not changed:
            raise Problem(409, "Issue is assigned or finished.")
        return detail(db, project, key)


def check_owner(item, subject):
    if subject and item["claimed_by"] != subject:
        raise Problem(403, "Claim this issue before updating it.")


def update(db, project, key, body, subject):
    with transaction(db):
        item = fetch(db, project, key)
        check_owner(item, subject)
        revision = body.pop("revision", None)
        if type(revision) is not int or revision != item["revision"]:
            raise Problem(409, "This issue changed. Reopen it before saving.")
        props = fields(body, subject, item)
        if props["assignee"] != item["assignee"] or props["status"] == "Done":
            props["claimed_by"] = ""
        if item["decision"] and not props["decision"]:
            message = f"Resolved decision for {item['owner']}: {item['decision']}"
            db.execute(
                "INSERT INTO notes(issue,kind,author,body,created_at) VALUES (?,?,?,?,?)",
                (key, "Comment", subject or "Owner", message, now()),
            )
        assignments = ",".join(k + "=?" for k in props)
        db.execute(
            f"UPDATE issues SET {assignments},revision=revision+1,updated_at=? WHERE id=? AND project=?",
            (*props.values(), now(), key, project),
        )
        return detail(db, project, key)


def note(db, project, key, body, subject):
    if set(body) != {"kind", "body"} or body["kind"] not in ("Comment", "Handoff"):
        raise Problem(422, "Choose comment or handoff.")
    message = string(body["body"], 8000, True)
    with transaction(db):
        check_owner(fetch(db, project, key), subject)
        db.execute(
            "INSERT INTO notes(issue,kind,author,body,created_at) VALUES (?,?,?,?,?)",
            (key, body["kind"], subject or "Owner", message, now()),
        )
        db.execute(
            "UPDATE issues SET updated_at=? WHERE id=? AND project=?",
            (now(), key, project),
        )
        return detail(db, project, key)


def release(db, project, key, subject):
    with transaction(db):
        check_owner(fetch(db, project, key), subject)
        db.execute(
            """UPDATE issues SET claimed_by='',assignee='',status='Todo',revision=revision+1,updated_at=?
                    WHERE project=? AND id=?""",
            (now(), project, key),
        )
        return detail(db, project, key)
