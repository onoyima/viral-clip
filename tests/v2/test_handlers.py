import tempfile
import unittest
from pathlib import Path

from viral import queue
from viral.config import Config
from viral.db import Database, utcnow_iso
from viral.worker import handle_select_job, handle_transcribe_job

SRT = """1
00:00:00,000 --> 00:00:20,000
Why do most people fail at this? Here is the truth.

2
00:00:20,000 --> 00:00:40,000
The biggest mistake is 3 things that nobody tells you.

3
00:00:40,000 --> 00:01:00,000
Do this instead and you will see the difference.
"""


class TestHandlers(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.db = Database(f"sqlite:///{self.root / 'h.db'}")
        self.db.init_schema()
        self.config = Config(
            database_url=f"sqlite:///{self.root / 'h.db'}",
            temp_dir=str(self.root / "temp"),
            output_dir=str(self.root / "output"),
        )
        self.srt = self.root / "raw.srt"
        self.srt.write_text(SRT)
        with self.db.connect() as conn:
            self.source_id = self.db.insert(
                conn,
                "sources",
                {
                    "url": "file:///raw.mp4",
                    "kind": "upload",
                    "rights_status": "owned",
                    "duration_s": 60,
                    "language": "en",
                    "title": "Test",
                    "media_path": None,
                    "raw_transcript_path": str(self.srt),
                    "transcript_path": None,
                    "created_at": utcnow_iso(),
                },
            )

    def tearDown(self):
        self.tmp.cleanup()

    def test_transcribe_creates_normalized_json_and_queues_select(self):
        count = handle_transcribe_job(
            self.db, self.config, {"source_id": self.source_id}
        )
        self.assertEqual(count, 3)
        with self.db.connect() as conn:
            source = self.db.fetchone(
                conn, "SELECT * FROM sources WHERE id = ?", (self.source_id,)
            )
            jobs = self.db.fetchall(conn, "SELECT * FROM jobs WHERE type = 'select'")
        self.assertTrue(Path(source["transcript_path"]).exists())
        self.assertEqual(len(jobs), 1)

    def test_transcribe_without_captions_fails_loudly(self):
        with self.db.connect() as conn:
            db_source = self.db.insert(
                conn,
                "sources",
                {
                    "url": "file:///raw2.mp4",
                    "kind": "upload",
                    "rights_status": "owned",
                    "duration_s": 10,
                    "language": None,
                    "title": "No captions",
                    "media_path": None,
                    "raw_transcript_path": None,
                    "transcript_path": None,
                    "created_at": utcnow_iso(),
                },
            )
        with self.assertRaises(NotImplementedError):
            handle_transcribe_job(self.db, self.config, {"source_id": db_source})

    def test_select_inserts_candidates(self):
        handle_transcribe_job(self.db, self.config, {"source_id": self.source_id})
        ids = handle_select_job(
            self.db, self.config, {"source_id": self.source_id, "limit": 2}
        )
        self.assertLessEqual(len(ids), 2)
        self.assertGreater(len(ids), 0)
        with self.db.connect() as conn:
            rows = self.db.fetchall(conn, "SELECT * FROM candidates")
        self.assertEqual(len(rows), len(ids))
        self.assertEqual(rows[0]["status"], "selected")

    def test_select_auto_render_queues_jobs_when_media_present(self):
        with self.db.connect() as conn:
            self.db.execute(
                conn,
                "UPDATE sources SET media_path = ? WHERE id = ?",
                (str(self.root / "media.mp4"), self.source_id),
            )
        handle_transcribe_job(self.db, self.config, {"source_id": self.source_id})
        handle_select_job(
            self.db,
            self.config,
            {"source_id": self.source_id, "limit": 2, "auto_render": True},
        )
        with self.db.connect() as conn:
            jobs = self.db.fetchall(conn, "SELECT * FROM jobs WHERE type = 'render'")
        self.assertGreater(len(jobs), 0)


if __name__ == "__main__":
    unittest.main()
