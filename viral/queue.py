"""Durable job queue and due-post claiming.

Both SQLite and Postgres are supported. Claiming is atomic:
- SQLite: ``BEGIN IMMEDIATE`` takes the write lock before selecting.
- Postgres: ``SELECT ... FOR UPDATE SKIP LOCKED``.

Jobs are leased via ``locked_at``. :func:`reap_stale_jobs` returns expired
leases to the pool (or fails them after ``max_attempts``).
"""

from __future__ import annotations

import json
from datetime import timedelta
from typing import Any, Dict, List

from .db import Database, parse_ts, utcnow, utcnow_iso
from .status import JobStatus, JobType, PostStatus


# ---------------------------------------------------------------------------
# Jobs
# ---------------------------------------------------------------------------

def enqueue_job(
    db: Database,
    job_type: str | JobType,
    payload: Dict[str, Any] | None = None,
    run_after: str | None = None,
) -> int:
    now = utcnow_iso()
    with db.connect() as conn:
        return db.insert(
            conn,
            "jobs",
            {
                "type": str(job_type),
                "payload_json": json.dumps(payload or {}),
                "status": JobStatus.PENDING.value,
                "run_after": run_after or now,
                "attempts": 0,
                "locked_at": None,
                "last_error": None,
                "created_at": now,
            },
        )


def claim_next_job(db: Database) -> Dict[str, Any] | None:
    """Atomically claim one due job, or return ``None``."""
    now = utcnow_iso()
    with db.connect() as conn:
        if db.dialect == "sqlite":
            conn.execute("BEGIN IMMEDIATE")
            row = db.fetchone(
                conn,
                "SELECT * FROM jobs WHERE status = ? AND run_after <= ? "
                "ORDER BY run_after, id LIMIT 1",
                (JobStatus.PENDING.value, now),
            )
        else:
            row = db.fetchone(
                conn,
                "SELECT * FROM jobs WHERE status = ? AND run_after <= ? "
                "ORDER BY run_after, id LIMIT 1 FOR UPDATE SKIP LOCKED",
                (JobStatus.PENDING.value, now),
            )

        if row is None:
            return None

        db.execute(
            conn,
            "UPDATE jobs SET status = ?, attempts = attempts + 1, locked_at = ? "
            "WHERE id = ? AND status = ?",
            (JobStatus.PROCESSING.value, now, row["id"], JobStatus.PENDING.value),
        )
        row["status"] = JobStatus.PROCESSING.value
        row["attempts"] = int(row.get("attempts") or 0) + 1
        row["locked_at"] = now
        return row


def complete_job(db: Database, job_id: int) -> None:
    with db.connect() as conn:
        db.execute(
            conn,
            "UPDATE jobs SET status = ?, locked_at = NULL, last_error = NULL WHERE id = ?",
            (JobStatus.DONE.value, job_id),
        )


def fail_job(
    db: Database,
    job_id: int,
    error: str,
    *,
    max_attempts: int = 3,
    base_delay_seconds: int = 60,
) -> str:
    """Retry with exponential backoff, or mark failed after ``max_attempts``.

    Returns the resulting status.
    """
    with db.connect() as conn:
        row = db.fetchone(conn, "SELECT attempts FROM jobs WHERE id = ?", (job_id,))
        attempts = int((row or {}).get("attempts") or 0)
        if attempts >= max_attempts:
            db.execute(
                conn,
                "UPDATE jobs SET status = ?, locked_at = NULL, last_error = ? WHERE id = ?",
                (JobStatus.FAILED.value, error[:2000], job_id),
            )
            return JobStatus.FAILED.value

        delay = min(base_delay_seconds * (2 ** max(0, attempts - 1)), 3600)
        run_after = (utcnow() + timedelta(seconds=delay)).isoformat()
        db.execute(
            conn,
            "UPDATE jobs SET status = ?, locked_at = NULL, last_error = ?, run_after = ? WHERE id = ?",
            (JobStatus.PENDING.value, error[:2000], run_after, job_id),
        )
        return JobStatus.PENDING.value


def reap_stale_jobs(db: Database, lease_seconds: int, max_attempts: int = 3) -> int:
    """Return expired ``processing`` jobs to the queue (or fail them)."""
    cutoff = (utcnow() - timedelta(seconds=lease_seconds)).isoformat()
    reaped = 0
    with db.connect() as conn:
        stale = db.fetchall(
            conn,
            "SELECT id, attempts FROM jobs WHERE status = ? AND locked_at IS NOT NULL AND locked_at < ?",
            (JobStatus.PROCESSING.value, cutoff),
        )
        for row in stale:
            if int(row.get("attempts") or 0) >= max_attempts:
                new_status = JobStatus.FAILED.value
            else:
                new_status = JobStatus.PENDING.value
            db.execute(
                conn,
                "UPDATE jobs SET status = ?, locked_at = NULL WHERE id = ?",
                (new_status, row["id"]),
            )
            reaped += 1
    return reaped


# ---------------------------------------------------------------------------
# Due posts
# ---------------------------------------------------------------------------

def claim_due_post(db: Database) -> Dict[str, Any] | None:
    """Atomically claim one post whose ``scheduled_at`` has passed."""
    now = utcnow_iso()
    with db.connect() as conn:
        if db.dialect == "sqlite":
            conn.execute("BEGIN IMMEDIATE")
            row = db.fetchone(
                conn,
                "SELECT * FROM posts WHERE status = ? AND scheduled_at <= ? "
                "ORDER BY scheduled_at, id LIMIT 1",
                (PostStatus.PENDING.value, now),
            )
        else:
            row = db.fetchone(
                conn,
                "SELECT * FROM posts WHERE status = ? AND scheduled_at <= ? "
                "ORDER BY scheduled_at, id LIMIT 1 FOR UPDATE SKIP LOCKED",
                (PostStatus.PENDING.value, now),
            )

        if row is None:
            return None

        db.execute(
            conn,
            "UPDATE posts SET status = ?, attempt_count = attempt_count + 1, updated_at = ? "
            "WHERE id = ? AND status = ?",
            (PostStatus.UPLOADING.value, now, row["id"], PostStatus.PENDING.value),
        )
        row["status"] = PostStatus.UPLOADING.value
        return row


def mark_post_published(
    db: Database,
    post_id: int,
    *,
    platform_post_id: str | None,
    published_url: str | None,
) -> None:
    with db.connect() as conn:
        db.execute(
            conn,
            "UPDATE posts SET status = ?, platform_post_id = ?, published_url = ?, "
            "last_error = NULL, updated_at = ? WHERE id = ?",
            (PostStatus.PUBLISHED.value, platform_post_id, published_url, utcnow_iso(), post_id),
        )


def mark_post_failed(db: Database, post_id: int, error: str) -> None:
    with db.connect() as conn:
        db.execute(
            conn,
            "UPDATE posts SET status = ?, last_error = ?, updated_at = ? WHERE id = ?",
            (PostStatus.FAILED.value, error[:2000], utcnow_iso(), post_id),
        )


def retry_or_fail_post(
    db: Database,
    post_id: int,
    error: str,
    *,
    max_attempts: int = 3,
    base_delay_seconds: int = 300,
) -> str:
    """Retry a failed publish with backoff, or mark it failed at the limit."""
    with db.connect() as conn:
        row = db.fetchone(conn, "SELECT attempt_count FROM posts WHERE id = ?", (post_id,))
        attempts = int((row or {}).get("attempt_count") or 0)
        if attempts >= max_attempts:
            db.execute(
                conn,
                "UPDATE posts SET status = ?, last_error = ?, updated_at = ? WHERE id = ?",
                (PostStatus.FAILED.value, error[:2000], utcnow_iso(), post_id),
            )
            return PostStatus.FAILED.value
        delay = min(base_delay_seconds * (2 ** max(0, attempts - 1)), 3600)
        scheduled = (utcnow() + timedelta(seconds=delay)).isoformat()
        db.execute(
            conn,
            "UPDATE posts SET status = ?, last_error = ?, scheduled_at = ?, updated_at = ? WHERE id = ?",
            (PostStatus.PENDING.value, error[:2000], scheduled, utcnow_iso(), post_id),
        )
        return PostStatus.PENDING.value


def claim_stale_uploads(db: Database, lease_seconds: int) -> int:
    """Reset posts stuck in ``uploading`` past the lease back to ``pending``.

    Publishing is idempotent at the platform boundary only for YouTube
    (resumable session) and TikTok (init/status); for others a duplicate may
    occur, so keep leases comfortably longer than a normal upload.
    """
    cutoff = (utcnow() - timedelta(seconds=lease_seconds)).isoformat()
    with db.connect() as conn:
        rows = db.fetchall(
            conn,
            "SELECT id FROM posts WHERE status = ? AND (updated_at IS NULL OR updated_at < ?)",
            (PostStatus.UPLOADING.value, cutoff),
        )
        for row in rows:
            db.execute(
                conn,
                "UPDATE posts SET status = ?, updated_at = ? WHERE id = ?",
                (PostStatus.PENDING.value, utcnow_iso(), row["id"]),
            )
    return len(rows)


def due_post_count(db: Database) -> int:
    with db.connect() as conn:
        row = db.fetchone(
            conn,
            "SELECT COUNT(*) AS n FROM posts WHERE status = ? AND scheduled_at <= ?",
            (PostStatus.PENDING.value, utcnow_iso()),
        )
    return int((row or {}).get("n") or 0)


def parse_job_payload(job: Dict[str, Any]) -> Dict[str, Any]:
    raw = job.get("payload_json")
    if not raw:
        return {}
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return {}
