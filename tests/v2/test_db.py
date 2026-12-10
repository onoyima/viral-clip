import os
import tempfile
import unittest
from pathlib import Path

from viral.db import Database, utcnow_iso
from viral.schema import schema_statements


class TestSchema(unittest.TestCase):
    def test_schema_has_all_tables(self):
        statements = "\n".join(schema_statements("sqlite"))
        for table in (
            "accounts",
            "sources",
            "candidates",
            "clips",
            "posts",
            "jobs",
            "metrics",
            "llm_cache",
        ):
            self.assertIn(f"CREATE TABLE IF NOT EXISTS {table}", statements)

    def test_postgres_ids_are_bigserial(self):
        statements = "\n".join(schema_statements("postgres"))
        self.assertIn("BIGSERIAL PRIMARY KEY", statements)


class TestDatabase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        path = Path(self.tmp.name) / "test.db"
        self.db = Database(f"sqlite:///{path}")
        self.db.init_schema()

    def tearDown(self):
        self.tmp.cleanup()

    def test_tables_created(self):
        names = self.db.table_names()
        self.assertIn("accounts", names)
        self.assertIn("posts", names)

    def test_insert_and_fetch(self):
        now = utcnow_iso()
        with self.db.connect() as conn:
            account_id = self.db.insert(
                conn,
                "accounts",
                {
                    "platform": "youtube",
                    "handle": "test",
                    "access_token": None,
                    "refresh_token": None,
                    "token_expires_at": None,
                    "status": "active",
                    "daily_cap": 25,
                    "created_at": now,
                },
            )
        self.assertIsInstance(account_id, int)
        with self.db.connect() as conn:
            row = self.db.fetchone(conn, "SELECT * FROM accounts WHERE id = ?", (account_id,))
        self.assertEqual(row["platform"], "youtube")


if __name__ == "__main__":
    unittest.main()
