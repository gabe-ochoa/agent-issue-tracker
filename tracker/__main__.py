import argparse
import os
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from socketserver import ThreadingMixIn
from wsgiref.simple_server import WSGIServer, make_server
from . import access
from .issues import PROJECTS
from .storage import connect, copy_content, initialize, restore as restore_home
from .web import App


class LocalServer(ThreadingMixIn, WSGIServer):
    daemon_threads = True

    def get_request(self):
        connection, address = super().get_request()
        connection.settimeout(15)
        return connection, address


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(prog="python3 -m tracker")
    commands = parser.add_subparsers(dest="cmd", required=True)
    serve = commands.add_parser("serve")
    serve.add_argument("--port", type=int, default=8743)
    commands.add_parser(
        "init", help="Apply migrations and initialize credentials storage."
    )
    commands.add_parser("login-code")
    commands.add_parser("revoke-owner")
    for action in ("review-code", "revoke-reviewer"):
        commands.add_parser(action).add_argument("name", type=access.reviewer_name)
    issue = commands.add_parser("token")
    revoke = commands.add_parser("revoke")
    for command in (issue, revoke):
        command.add_argument("project", choices=PROJECTS)
        command.add_argument("subject")
    issue.add_argument(
        "--scopes", required=True, help="Comma-separated read,create,claim,update"
    )
    commands.add_parser("backup").add_argument("destination", type=Path)
    restore = commands.add_parser("restore")
    restore.add_argument("source", type=Path)
    restore.add_argument("new_home", type=Path)
    args = parser.parse_args()
    root = Path(os.environ.get("TRACKER_HOME", ".local")).resolve()
    if args.cmd == "restore":
        restore_home(args.source, args.new_home)
    elif args.cmd == "backup":
        copy_content(root / "issues.sqlite", args.destination)
    elif args.cmd == "serve":
        origin = os.environ.get("TRACKER_ORIGIN", f"http://127.0.0.1:{args.port}")
        app = App(root, origin)
        with make_server(
            "127.0.0.1", args.port, app, server_class=LocalServer
        ) as server:
            print(f"Agent Issue Tracker listening on 127.0.0.1:{args.port}", flush=True)
            server.serve_forever()
    else:
        initialize(root)
        if args.cmd == "init":
            return
        with closing(connect(root / "auth.sqlite")) as db:
            if args.cmd == "login-code":
                print(access.login_code(db))
            elif args.cmd == "review-code":
                print(access.login_code(db, args.name))
            elif args.cmd == "revoke-reviewer":
                access.revoke_browser_access(db, args.name)
            elif args.cmd == "revoke-owner":
                access.revoke_browser_access(db, "owner")
            elif args.cmd == "token":
                print(
                    access.token(db, args.project, args.subject, args.scopes.split(","))
                )
            else:
                if not db.execute(
                    "DELETE FROM tokens WHERE project=? AND subject=?",
                    (args.project, args.subject),
                ).rowcount:
                    raise ValueError("No such token.")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, sqlite3.Error) as exc:
        sys.exit(str(exc))
