"""Exercise the ordering between credential checks, request decoding and commit."""
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from tracker import access
from tracker.storage import connect
from tracker.web import App, body, make_app, cookie
from tracker.issues import Problem


class Authorization(unittest.TestCase):
    def test_check_again_after_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            app = App(root, "http://127.0.0.1:8743")
            with closing(connect(root / "auth.sqlite")) as admin:
                secret = access.token(admin, "ENG", "planner", ["create"])

                def revoke_before_commit(env):
                    admin.execute("DELETE FROM tokens WHERE subject='planner'")
                    return {"title": "Must remain absent"}

                env = {"HTTP_AUTHORIZATION": "Bearer " + secret}
                with patch(
                    "tracker.web.body", side_effect=revoke_before_commit
                ), self.assertRaises(Problem) as exc:
                    app.api(env, "POST", "/api/v1/projects/ENG/issues", [])
                self.assertEqual(exc.exception.status, 401)
            with closing(connect(root / "issues.sqlite")) as db:
                self.assertEqual(
                    db.execute("SELECT COUNT(*) FROM issues").fetchone()[0], 0
                )

    def test_bad_length_and_reserved_subject(self):
        with self.assertRaises(Problem) as exc:
            body({"CONTENT_TYPE": "application/json", "CONTENT_LENGTH": "invalid"})
        self.assertEqual(exc.exception.status, 400)
        with self.assertRaises(ValueError):
            access.token(None, "ENG", "owner", ["read"])

    def test_network_worker_requires_https(self):
        with tempfile.TemporaryDirectory() as tmp:
            for origin in ("", "http://127.0.0.1:8743", "https://user@host.invalid"):
                with patch.dict("os.environ", TRACKER_HOME=tmp, TRACKER_ORIGIN=origin), self.assertRaises(ValueError):
                    make_app()
            with patch.dict("os.environ", TRACKER_HOME=tmp, TRACKER_ORIGIN="https://tracker.invalid"):
                app = make_app()
                self.assertIn("; Secure", cookie("example", app.origin, 1)[1])
        for env, status in [({}, 415), ({"CONTENT_TYPE": "application/json", "CONTENT_LENGTH": "120001"}, 413)]:
            with self.assertRaises(Problem) as ex:
                body(env)
            self.assertEqual(ex.exception.status, status)
