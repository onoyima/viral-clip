import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from viral import queue
from viral.db import Database, utcnow_iso
from viral.status import JobStatus, PostStatus


def make_db() -> Database:
    tmp = tempfile.TemporaryDirectory()
    db = Database(f"sqlite:///{Path(tmp.name) / 'q.db'}")
    db.init_schema()
    db._tmp = tmp  # keep alive
    return db


class TestJobQueue(unittest.TestCase):
    def setUp(self):
        self.db = make_db()

    def tearDown(self):
        self.db._tmp.cleanup()

    def test_enqueue_and_claim(self):
        job_id = queue.enqueue_job(self.db, "render", {"input_path": "x"})
        job = queue.claim_next_job(self.db)
        self.assertIsNotNone(job)
        self.assertEqual(job["id"], job_id)
        self.assertEqual(job["status"], JobStatus.PROCESSING.value)
        self.assertIsNone(queue.claim_next_job(self.db))

    def test_complete(self):
        job_id = queue.enqueue_job(self.db, "render")
        queue.claim_next_job(self.db)
        queue.complete_job(self.db, job_id)
        row = self._job(job_id)
        self.assertEqual(row["status"], JobStatus.DONE.value)

    def test_fail_retries_then_fails(self):
        job_id = queue.enqueue_job(self.db, "render")
        queue.claim_next_job(self.db)
        status = queue.fail_job(self.db, job_id, "boom", max_attempts=2, base_delay_seconds=0)
        self.assertEqual(status, JobStatus.PENDING.value)

        queue.claim_next_job(self.db)
        status = queue.fail_job(self.db, job_id, "boom again", max_attempts=2, base_delay_seconds=0)
        self.assertEqual(status, JobStatus.FAILED.value)

    def test_future_job_not_claimed(self):
        future = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
        queue.enqueue_job(self.db, "render", run_after=future)
        self.assertIsNone(queue.claim_next_job(self.db))

    def _job(self, job_id):
        with self.db.connect() as conn:
            return self.db.fetchone(conn, "SELECT * FROM jobs WHERE id = ?", (job_id,))


class TestPosts(unittest.TestCase):
    def setUp(self):
        self.db = make_db()

    def tearDown(self):
        self.db._tmp.cleanup()

    def _seed(self, scheduled_at):
        now = utcnow_iso()
        tag = scheduled_at
        with self.db.connect() as conn:
            account_id = self.db.insert(
                conn,
                "accounts",
                {
                    "platform": "youtube",
                    "handle": tag,
                    "access_token": None,
                    "refresh_token": None,
                    "token_expires_at": None,
                    "status": "active",
                    "daily_cap": 25,
                    "created_at": now,
                },
            )
            clip_id = self.db.insert(
                conn,
                "clips",
                {
                    "candidate_id": None,
                    "master_path": "/tmp/clip.mp4",
                    "content_hash": "abc",
                    "duration_s": 30,
                    "caption_json": "",
                    "public_url": None,
                    "created_at": now,
                },
            )
            post_id = self.db.insert(
                conn,
                "posts",
                {
                    "clip_id": clip_id,
                    "platform": "youtube",
                    "account_id": account_id,
                    "status": "pending",
                    "scheduled_at": scheduled_at,
                    "attempt_count": 0,
                    "last_error": None,
                    "platform_post_id": None,
                    "published_url": None,
                    "created_at": now,
                    "updated_at": None,
                },
            )
        return post_id

    def test_claim_due_post_only_when_due(self):
        future = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
        past = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
        self._seed(future)
        post_id = self._seed(past)
        claimed = queue.claim_due_post(self.db)
        self.assertIsNotNone(claimed)
        self.assertEqual(claimed["id"], post_id)
        self.assertEqual(claimed["status"], PostStatus.UPLOADING.value)

    def test_retry_or_fail(self):
        past = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
        post_id = self._seed(past)
        queue.claim_due_post(self.db)
        status = queue.retry_or_fail_post(self.db, post_id, "nope", max_attempts=3)
        self.assertEqual(status, PostStatus.PENDING.value)


if __name__ == "__main__":
    unittest.main()
