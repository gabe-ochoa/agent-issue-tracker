import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from tracker import storage


class Migrations(unittest.TestCase):
    def test_pre_upgrade_snapshot_and_failed_upgrade_rollback(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "home"
            storage.initialize(home)
            future = root / "migrations"
            shutil.copytree(storage.MIGRATIONS, future)
            extra = future / "002_future.sql"
            extra.write_text("CREATE TABLE future_data(id INTEGER);\n")
            with patch.object(storage, "MIGRATIONS", future):
                snapshot = root / "pre-upgrade.sqlite"
                storage.copy_content(home / "issues.sqlite", snapshot)
                with closing(storage.connect(snapshot)) as check:
                    self.assertEqual(
                        check.execute("SELECT COUNT(*) FROM schema_history").fetchone()[
                            0
                        ],
                        1,
                    )
                storage.initialize(home)
                extra = future / "003_bad.sql"
                extra.write_text(
                    "CREATE TABLE interim(id INTEGER);\nSELECT * FROM missing_table;\n"
                )
                with self.assertRaises(sqlite3.OperationalError):
                    storage.initialize(home)
                with closing(storage.connect(home / "issues.sqlite")) as check:
                    self.assertEqual(
                        check.execute("SELECT COUNT(*) FROM schema_history").fetchone()[
                            0
                        ],
                        2,
                    )
                    self.assertIsNone(
                        check.execute(
                            "SELECT name FROM sqlite_master WHERE name='interim'"
                        ).fetchone()
                    )
            with closing(storage.connect(snapshot)) as check:
                storage.migrate(check)
                self.assertIsNone(
                    check.execute(
                        "SELECT name FROM sqlite_master WHERE name='future_data'"
                    ).fetchone()
                )
