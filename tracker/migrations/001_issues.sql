CREATE TABLE projects (code TEXT PRIMARY KEY, name TEXT NOT NULL, next_number INTEGER NOT NULL DEFAULT 1);
INSERT INTO projects(code,name) VALUES ('ENG','Engineering'), ('OPS','Operations');
CREATE TABLE issues (
 id TEXT PRIMARY KEY, project TEXT NOT NULL REFERENCES projects(code),
 title TEXT NOT NULL, description TEXT NOT NULL DEFAULT '',
 status TEXT NOT NULL CHECK(status IN ('Backlog','Todo','In progress','Done')),
 priority TEXT NOT NULL CHECK(priority IN ('None','Low','Medium','High','Urgent')),
 assignee TEXT NOT NULL DEFAULT '', claimed_by TEXT NOT NULL DEFAULT '',
 labels TEXT NOT NULL DEFAULT '[]', links TEXT NOT NULL DEFAULT '[]',
 decision TEXT NOT NULL DEFAULT '', owner TEXT NOT NULL DEFAULT '',
 revision INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
 CHECK((decision='')=(owner='')), CHECK(claimed_by='' OR claimed_by=assignee)
);
CREATE INDEX issues_queue ON issues(project, updated_at);
CREATE TABLE notes (
 id INTEGER PRIMARY KEY, issue TEXT NOT NULL REFERENCES issues(id), kind TEXT NOT NULL CHECK(kind IN ('Comment','Handoff')),
 author TEXT NOT NULL, body TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE INDEX notes_issue ON notes(issue,id);
