"""Local SQLite storage, numbered migrations and content-only recovery."""
import hashlib
import os
import sqlite3
import tempfile
from contextlib import closing, contextmanager
from pathlib import Path

MIGRATIONS = Path(__file__).with_name("migrations")
AUTH_SCHEMA = (
    "CREATE TABLE IF NOT EXISTS codes(hash TEXT PRIMARY KEY, expires INTEGER NOT NULL, subject TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS sessions(hash TEXT PRIMARY KEY, expires INTEGER NOT NULL, subject TEXT NOT NULL)",
    """CREATE TABLE IF NOT EXISTS tokens(hash TEXT PRIMARY KEY, project TEXT NOT NULL,
       subject TEXT NOT NULL, scopes TEXT NOT NULL, UNIQUE(project,subject))""",
)


def connect(path):
    db = sqlite3.connect(path, timeout=8, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    return db


@contextmanager
def transaction(db):
    db.execute("BEGIN IMMEDIATE")
    try:
        yield
        db.commit()
    except BaseException:
        db.rollback()
        raise


def pending_migrations(db):
    applied = dict(db.execute("SELECT version,checksum FROM schema_history"))
    files = sorted(MIGRATIONS.glob("*.sql"))
    if not files or sorted(applied) != [p.name for p in files[: len(applied)]]:
        raise ValueError("Unknown or missing migration")
    pending = []
    for path in files:
        content = path.read_bytes()
        checksum = hashlib.sha256(content).hexdigest()
        if path.name not in applied:
            pending.append((path, content, checksum))
        elif applied[path.name] != checksum:
            raise ValueError("Changed migration " + path.name)
    return pending


def migrate(db):
    with transaction(db):
        db.execute(
            "CREATE TABLE IF NOT EXISTS schema_history(version TEXT PRIMARY KEY, checksum TEXT NOT NULL)"
        )
        for path, content, checksum in pending_migrations(db):
            statement = ""
            for line in content.decode().splitlines(True):
                statement += line
                if sqlite3.complete_statement(statement):
                    db.execute(statement)
                    statement = ""
            if statement.strip():
                raise ValueError("Incomplete migration " + path.name)
            db.execute("INSERT INTO schema_history VALUES (?,?)", (path.name, checksum))


def initialize(root):
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    for name in ("issues", "auth"):
        with closing(connect(root / (name + ".sqlite"))) as db:
            db.execute("PRAGMA journal_mode=WAL")
            if name == "issues":
                migrate(db)
            else:
                with transaction(db):
                    for statement in AUTH_SCHEMA:
                        db.execute(statement)


def copy_content(source, target):
    """Publish a consistent, verified copy without replacing existing files."""
    if not source.is_file():
        raise ValueError("Source file does not exist")
    if target.exists():
        raise FileExistsError(target)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        stage = Path(tmp) / "copy.sqlite"
        with closing(
            sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)
        ) as src, closing(connect(stage)) as dst:
            src.backup(dst)
            if dst.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise ValueError("Database integrity check failed")
            if dst.execute("PRAGMA foreign_key_check").fetchone():
                raise ValueError("Invalid references")
            if not dst.execute("SELECT version FROM schema_history LIMIT 1").fetchone():
                raise ValueError("Missing migration history")
            # A pre-upgrade backup must still open with the old binary.
            pending_migrations(dst)
            if dict(dst.execute("SELECT code,name FROM projects")) != {
                "ENG": "Engineering",
                "OPS": "Operations",
            }:
                raise ValueError("Unexpected project catalog")
            dst.execute("PRAGMA journal_mode=DELETE")
        os.chmod(stage, 0o600)
        os.link(stage, target)


def restore(source, target):
    """Stage and verify both databases, then publish to a freshly reserved home."""
    if target.exists():
        raise FileExistsError(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        stage = Path(tmp) / "home"
        stage.mkdir(mode=0o700)
        copy_content(source, stage / "issues.sqlite")
        initialize(stage)
        target.mkdir(mode=0o700)
        try:
            stage.rename(target)
        except OSError:
            target.rmdir()
            raise
