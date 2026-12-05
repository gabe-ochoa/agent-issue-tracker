import sqlite3
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from subprocess import CalledProcessError
from support import Instance

W = "/api/v1/projects/ENG/issues"
R = "/api/v1/projects/OPS/issues"
U = "/ui/projects/ENG/issues"


class Service(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.s = Instance(self.root / "source")
        self.addCleanup(self.s.stop)
        self.s.start()
        self.cookie = self.s.login()
        self.a = self.token("ENG", "alpha")
        self.b = self.token("ENG", "beta")

    def token(self, project, name, scopes="read,create,claim,update"):
        return self.s.cli("token", project, name, "--scopes", scopes)

    def call(self, status, *args, **kw):
        got, result, _ = self.s.request(*args, **kw)
        self.assertEqual((got, result if got != status else None), (status, None))
        return result

    def test_identity_and_scope_matrix(self):
        read = self.token("ENG", "reader", "read")
        create = self.token("ENG", "writer", "create")
        reg = self.token("OPS", "operations")
        other = self.call(
            201, R, "POST", {"title": "Disposable Operations fixture"}, token=reg
        )
        own = self.call(
            201, W, "POST", {"title": "Disposable Engineering fixture"}, token=create
        )
        self.assertEqual(own, {"id": "ENG-1", "revision": 1})
        self.assertEqual([v["id"] for v in self.call(200, W, token=read)], ["ENG-1"])
        limited = self.token("ENG", "limited", "claim,update")
        self.assertEqual(
            self.call(200, W + "/ENG-1/claim", "POST", {}, token=limited),
            {"id": "ENG-1", "revision": 2},
        )
        self.assertEqual(
            self.call(
                201,
                W + "/ENG-1/notes",
                "POST",
                {"kind": "Handoff", "body": "Private fixture"},
                token=limited,
            ),
            {"id": "ENG-1", "revision": 2},
        )
        self.call(403, W, token=create)
        self.call(403, W, "POST", {"title": "Denied"}, token=read)
        for suffix, verb, data in [
            ("", "GET", None),
            ("", "PATCH", {"revision": 1}),
            ("/notes", "POST", {"kind": "Comment", "body": "Denied"}),
            ("/claim", "POST", {}),
            ("/release", "POST", {}),
        ]:
            self.call(403, R + "/" + other["id"] + suffix, verb, data, token=self.a)
            first = self.call(
                404, W + "/" + other["id"] + suffix, verb, data, token=self.a
            )
            second = self.call(404, W + "/ENG-999" + suffix, verb, data, token=self.a)
            self.assertEqual(first, second)
        for suffix, verb, data in [
            ("", "PATCH", {"revision": 1}),
            ("/notes", "POST", {}),
            ("/claim", "POST", {}),
        ]:
            self.call(403, W + "/ENG-1" + suffix, verb, data, token=read)
        self.call(401, W, cookie=self.cookie)
        self.call(401, U, token=self.a)
        self.call(401, W, token=self.a, cookie=self.cookie)
        self.call(401, U)
        self.call(
            403,
            U,
            "POST",
            {"title": "Denied"},
            cookie=self.cookie,
            origin="http://other.invalid",
        )
        self.call(400, U, cookie=self.cookie, host="other.invalid")
        self.call(
            422, W, "POST", {"title": "Denied", "assignee": "alpha"}, token=self.a
        )
        for url in (
            "javascript:void(0)",
            "https://github.com.invalid/org/repo/pull/1",
            "https://github.com/org/repo/issues/1",
        ):
            self.call(
                422,
                U,
                "POST",
                {"title": "Validation", "links": [url]},
                cookie=self.cookie,
            )
        self.call(
            422,
            U,
            "POST",
            {"title": "Validation", "decision": "Question"},
            cookie=self.cookie,
        )
        self.s.cli("revoke", "ENG", "alpha")
        self.call(401, W, token=self.a)
        code = self.s.cli("login-code")
        self.call(200, "/ui/login", "POST", {"code": code})
        self.call(401, "/ui/login", "POST", {"code": code})
        self.call(200, "/ui/logout", "POST", {}, cookie=self.cookie)
        self.call(401, U, cookie=self.cookie)

    def test_claim_contention_restart_and_handoff(self):
        for n in range(12):
            issue = self.call(
                201, W, "POST", {"title": f"Contention fixture {n}"}, token=self.a
            )
            path = W + "/" + issue["id"]
            barrier = threading.Barrier(2)

            def race(actor):
                barrier.wait(timeout=5)
                return self.s.request(path + "/claim", "POST", {}, token=actor)[0]

            with ThreadPoolExecutor(2) as pool:
                codes = list(pool.map(race, [self.a, self.b]))
            self.assertEqual(sorted(codes), [200, 409])
            won, lost = (self.a, self.b) if codes[0] == 200 else (self.b, self.a)
            saved = self.call(200, path + "/claim", "POST", {}, token=won)
            self.assertEqual(saved["revision"], 2)
            self.assertEqual(saved["assignee"], "alpha" if won == self.a else "beta")
            self.call(
                403, path, "PATCH", {"revision": 2, "title": "Denied"}, token=lost
            )
        self.s.stop()
        self.s.start()
        self.assertEqual(saved, self.call(200, path, token=won))
        self.call(200, path, "PATCH", {"revision": 2, "priority": "High"}, token=won)
        self.call(409, path, "PATCH", {"revision": 2, "priority": "Low"}, token=won)
        self.call(
            201,
            path + "/notes",
            "POST",
            {"kind": "Handoff", "body": "Disposable handoff"},
            token=won,
        )
        self.call(
            422,
            path + "/notes",
            "POST",
            {"kind": "Comment", "body": "Forgery", "author": "Owner"},
            token=won,
        )
        self.call(403, path + "/release", "POST", {}, token=lost)
        self.assertEqual(
            self.call(200, path + "/release", "POST", {}, token=won)["status"], "Todo"
        )
        reassigned = self.call(
            200,
            U + "/" + issue["id"],
            "PATCH",
            {"revision": 4, "assignee": "beta"},
            cookie=self.cookie,
        )
        self.call(
            403,
            path,
            "PATCH",
            {"revision": reassigned["revision"], "title": "Denied"},
            token=self.a,
        )
        self.call(409, path + "/claim", "POST", {}, token=self.a)
        reclaimed = self.call(200, path + "/claim", "POST", {}, token=self.b)
        done = self.call(
            200,
            path,
            "PATCH",
            {"revision": reclaimed["revision"], "status": "Done"},
            token=self.b,
        )
        self.assertEqual(done["claimed_by"], "")
        self.call(409, path + "/claim", "POST", {}, token=self.b)
        self.call(
            403,
            path,
            "PATCH",
            {"revision": done["revision"], "status": "Todo"},
            token=self.b,
        )
        self.call(
            403,
            path + "/notes",
            "POST",
            {"kind": "Comment", "body": "Closed fixture"},
            token=self.b,
        )

    def test_revocation_races_claim(self):
        issue = self.call(201, W, "POST", {"title": "Revocation fixture"}, token=self.a)
        path = W + "/" + issue["id"]
        barrier = threading.Barrier(2)

        def attempt():
            barrier.wait(timeout=5)
            return self.s.request(path + "/claim", "POST", {}, token=self.a)[0]

        def retire():
            barrier.wait(timeout=5)
            self.s.cli("revoke", "ENG", "alpha")

        with ThreadPoolExecutor(2) as pool:
            claim = pool.submit(attempt)
            revoke = pool.submit(retire)
            revoke.result()
            code = claim.result()
        self.assertIn(code, (200, 401))
        saved = self.call(200, path, token=self.b)
        self.assertEqual(saved["claimed_by"], "alpha" if code == 200 else "")
        self.call(401, path + "/claim", "POST", {}, token=self.a)

    def test_content_backup_restore_and_concurrent_ids(self):
        with ThreadPoolExecutor(4) as pool:
            ids = list(
                pool.map(
                    lambda n: self.call(
                        201, W, "POST", {"title": f"Fixture {n}"}, token=self.a
                    )["id"],
                    range(8),
                )
            )
        self.assertEqual(set(ids), {f"ENG-{i}" for i in range(1, 9)})
        issue = self.call(
            201,
            U + "/ENG-4/notes",
            "POST",
            {"kind": "Comment", "body": "Disposable recovery check"},
            cookie=self.cookie,
        )
        snap = self.root / "snapshot.db"
        self.s.cli("backup", snap)
        with self.assertRaises(CalledProcessError):
            self.s.cli("backup", snap)
        broken = self.root / "broken.db"
        broken.write_text("Invalid snapshot fixture")
        with self.assertRaises(CalledProcessError):
            self.s.cli("restore", broken, self.root / "restored")
        self.assertFalse((self.root / "restored").exists())
        self.s.cli("restore", snap, self.root / "restored")
        recovered = Instance(self.root / "restored")
        self.addCleanup(recovered.stop)
        recovered.start()
        self.assertEqual(recovered.request(W, token=self.a)[0], 401)
        self.assertEqual(recovered.request(U, cookie=self.cookie)[0], 401)
        session = recovered.login()
        self.assertEqual(recovered.request(U + "/ENG-4", cookie=session)[1], issue)
        self.assertEqual(
            recovered.request(U, "POST", {"title": "After restore"}, cookie=session)[1][
                "id"
            ],
            "ENG-9",
        )
        with sqlite3.connect(snap) as db:
            self.assertFalse(
                db.execute(
                    "SELECT name FROM sqlite_master WHERE name IN ('tokens','sessions','codes')"
                ).fetchall()
            )
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone(), ("ok",))
        with sqlite3.connect(self.root / "restored" / "issues.sqlite") as db:
            db.execute("UPDATE schema_history SET checksum='changed'")
        with self.assertRaises(CalledProcessError):
            recovered.cli("login-code")


if __name__ == "__main__":
    unittest.main(verbosity=2)
