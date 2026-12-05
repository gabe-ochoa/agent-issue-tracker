import tempfile
import unittest
from pathlib import Path
from support import Instance


class Reviewer(unittest.TestCase):
    def test_read_only_identity_and_revocation(self):
        with tempfile.TemporaryDirectory() as tmp:
            server = Instance(Path(tmp) / "workspace")
            server.start()
            self.addCleanup(server.stop)
            owner = server.login()
            def grant(name):
                return server.cli("review-code", name)
            def redeem(code):
                return server.request("/ui/login", "POST", {"code": code})
            def reviewer(name):
                status, _, cookie = redeem(grant(name))
                self.assertEqual(status, 200)
                return cookie.split(";")[0]

            guest = reviewer("reader-a")
            second = reviewer("reader-b")
            pending = grant("reader-a")
            issues = "/ui/projects/ENG/issues"
            item = server.request(issues, "POST", {"title": "Example"}, cookie=owner)[1]
            detail = issues + "/" + item["id"]
            server.stop()
            server.start()
            for cookie, subject, role in [(owner, "owner", "owner"), (guest, "reader-a", "reviewer")]:
                session = server.request("/ui/session", cookie=cookie)[1]
                self.assertEqual((session["name"], session["role"]), (subject, role))
            self.assertEqual(server.request(detail, cookie=guest)[1], item)
            for path, method in [(issues, "POST"), (detail, "PATCH"), (detail + "/claim", "POST"),
                                 (detail + "/release", "POST"), (detail + "/notes", "POST")]:
                self.assertEqual(server.request(path, method, {}, cookie=guest)[0], 403)
            self.assertEqual(server.request("/api/v1/projects/ENG/issues", cookie=guest)[0], 401)
            self.assertEqual(server.request(detail)[0], 401)
            server.cli("revoke-reviewer", "reader-a")
            self.assertEqual(redeem(pending)[0], 401)
            self.assertEqual(server.request(detail, cookie=guest)[0], 401)
            self.assertEqual(server.request(detail, cookie=second)[0], 200)
            self.assertEqual(server.request(detail, cookie=owner)[0], 200)
            server.cli("revoke-owner")
            self.assertEqual(server.request(detail, cookie=owner)[0], 401)
            self.assertEqual(server.request(detail, cookie=second)[0], 200)
            replacement = reviewer("reader-a")
            self.assertEqual(server.request(detail, cookie=replacement)[0], 200)
            self.assertEqual(server.request(detail, cookie=guest)[0], 401)

    def test_reserved_names_and_concurrent_redemption(self):
        from concurrent.futures import ThreadPoolExecutor
        from subprocess import CalledProcessError
        with tempfile.TemporaryDirectory() as tmp:
            server = Instance(Path(tmp) / "workspace")
            server.start()
            self.addCleanup(server.stop)
            for name in ("owner", "Owner", " owner", "", "réviewer"):
                with self.assertRaises(CalledProcessError):
                    server.cli("review-code", name)
            code = server.cli("review-code", "reader")
            with ThreadPoolExecutor(2) as pool:
                results = list(pool.map(lambda _: server.request("/ui/login", "POST", {"code": code}), range(2)))
            self.assertEqual(sorted(r[0] for r in results), [200, 401])
            cookie = next(r[2].split(";")[0] for r in results if r[0] == 200)
            self.assertEqual(server.request("/ui/session", cookie=cookie)[1]["name"], "reader")
            self.assertEqual(server.request("/ui/logout", "POST", {}, cookie=cookie)[0], 200)
            self.assertEqual(server.request("/ui/projects/OPS/issues", cookie=cookie)[0], 401)
