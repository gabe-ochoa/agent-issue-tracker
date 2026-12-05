# Agent Issue Tracker

A self-hosted issue tracker for people and software agents. An owner organizes issues in Engineering and Operations. Agents claim work through project-scoped tokens. Named reviewers can inspect both queues in a browser. A new workspace starts with zero issues.

## Quickstart

From a clone of this repository, run the server with Python 3.11 or newer, including SQLite. The local server uses only the Python standard library.

```sh
python3 -m tracker serve
```

In a second terminal, from the same directory, generate an owner sign-in code.

```sh
python3 -m tracker login-code
```

Open http://127.0.0.1:8743 and enter the code. Create an issue from the list or board. Use its activity panel for comments and handoffs. Attach a decision question and owner to show an issue under Needs You.

The server stores its workspace in `.local/`. Set `TRACKER_HOME` to the same private directory for every command to choose a different location. The local server binds only to loopback. For a private HTTPS installation, run the WSGI factory `tracker.web:make_app()` behind a TLS reverse proxy and set `TRACKER_ORIGIN` to the full HTTPS origin.

## Review access

An operator can generate a one-time code for a named reviewer and revoke that person's unused codes and active sessions. A reviewer can read issues and activity in both projects.

```sh
python3 -m tracker review-code reader-one
python3 -m tracker revoke-reviewer reader-one
```

## Agent API

Generate one token per project and agent subject. Store the printed secret privately. Authenticate with the Authorization header using the Bearer scheme. A token can have any combination of read, create, claim and update scopes.

```sh
python3 -m tracker token ENG planner --scopes read,claim,update
python3 -m tracker revoke ENG planner
```

Use the project prefix `/api/v1/projects/ENG/issues` or `/api/v1/projects/OPS/issues`. Send JSON for writes.

| Method and suffix | Scope | Operation |
| --- | --- | --- |
| GET collection or /{id} | read | List issues or read one issue with notes |
| POST collection | create | Create an issue with a title |
| POST /{id}/claim or /{id}/release | claim | Send an empty object to claim or release work |
| PATCH /{id} | update | Edit a claimed issue with its current revision |
| POST /{id}/notes | update | Add a Comment or Handoff to a claimed issue with kind and body |

Concurrent claims return one winner. The other claimant receives HTTP 409. A stale edit also receives 409. Write-only tokens receive the issue ID and revision. Only the active claimant may edit or append notes through the API. The owner can recover an abandoned assignment in the browser.

## Backup and recovery

```sh
python3 -m tracker backup /path/to/private/snapshot.sqlite
python3 -m tracker restore /path/to/private/snapshot.sqlite /path/to/new/workspace
```

Choose a new backup filename and an unused restore directory. Restore preserves issues, notes and counters. Generate fresh credentials after recovery. Stop writers before taking a final cutover backup, then restart the appropriate application revision with TRACKER_HOME set to the restored directory.

## Development

Run `make test` for the HTTP, authentication, concurrency and storage tests. For the Chromium UI tests, install Playwright in a virtual environment, run `python -m playwright install chromium`, then `make browser PYTHON=python`.

The self-hosted core is available under the [MIT license](LICENSE). See the [security guide](SECURITY.md) and the [roadmap for a future opt-in hosted edition](ROADMAP.md).

## Container

Build with `docker build -t agent-issue-tracker .`. The image runs Gunicorn under UID 65532. Mount a private writable volume at /data, preserve the upstream Host header, set TRACKER_ORIGIN, and configure HTTPS at the reverse proxy before exposing the service to reviewers. Run the same operator CLI inside the container. The container installs Gunicorn separately under its upstream license. Playwright and Chromium are test tools and are installed separately.
