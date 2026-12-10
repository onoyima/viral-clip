"""Portable database schema for the v2 pipeline.

Generates SQLite- or Postgres-compatible DDL. Timestamps are stored as ISO-8601
UTC strings in ``TEXT`` columns so both dialects behave identically and ordering
stays lexicographic. Application code must always write UTC.

Never mix naive and timezone-aware datetimes: use
:func:`viral.db.utcnow_iso` to produce values.
"""

from __future__ import annotations

from typing import List


def schema_statements(dialect: str = "sqlite") -> List[str]:
    if dialect not in {"sqlite", "postgres"}:
        raise ValueError(f"Unsupported dialect: {dialect}")

    id_col = "BIGSERIAL PRIMARY KEY" if dialect == "postgres" else "INTEGER PRIMARY KEY AUTOINCREMENT"

    return [
        f"""
        CREATE TABLE IF NOT EXISTS accounts (
            id {id_col},
            platform TEXT NOT NULL,
            handle TEXT NOT NULL,
            access_token TEXT,
            refresh_token TEXT,
            token_expires_at TEXT,
            status TEXT NOT NULL DEFAULT 'active',
            daily_cap INTEGER NOT NULL DEFAULT 25,
            meta_json TEXT,
            created_at TEXT NOT NULL,
            UNIQUE (platform, handle)
        );
        """,
        f"""
        CREATE TABLE IF NOT EXISTS sources (
            id {id_col},
            url TEXT NOT NULL,
            kind TEXT NOT NULL DEFAULT 'other',
            rights_status TEXT NOT NULL DEFAULT 'unknown',
            duration_s REAL,
            language TEXT,
            title TEXT,
            media_path TEXT,
            raw_transcript_path TEXT,
            transcript_path TEXT,
            created_at TEXT NOT NULL
        );
        """,
        f"""
        CREATE TABLE IF NOT EXISTS candidates (
            id {id_col},
            source_id INTEGER NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
            start_s REAL NOT NULL,
            end_s REAL NOT NULL,
            transcript_excerpt TEXT,
            features_json TEXT,
            llm_score REAL,
            status TEXT NOT NULL DEFAULT 'new',
            created_at TEXT NOT NULL
        );
        """,
        f"""
        CREATE TABLE IF NOT EXISTS clips (
            id {id_col},
            candidate_id INTEGER REFERENCES candidates(id) ON DELETE SET NULL,
            master_path TEXT NOT NULL,
            content_hash TEXT NOT NULL,
            duration_s REAL,
            caption_json TEXT,
            public_url TEXT,
            created_at TEXT NOT NULL
        );
        """,
        f"""
        CREATE TABLE IF NOT EXISTS posts (
            id {id_col},
            clip_id INTEGER NOT NULL REFERENCES clips(id) ON DELETE CASCADE,
            platform TEXT NOT NULL,
            account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
            status TEXT NOT NULL DEFAULT 'pending',
            scheduled_at TEXT NOT NULL,
            attempt_count INTEGER NOT NULL DEFAULT 0,
            last_error TEXT,
            platform_post_id TEXT,
            published_url TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT,
            UNIQUE (clip_id, platform, account_id)
        );
        """,
        f"""
        CREATE TABLE IF NOT EXISTS jobs (
            id {id_col},
            type TEXT NOT NULL,
            payload_json TEXT,
            status TEXT NOT NULL DEFAULT 'pending',
            run_after TEXT NOT NULL,
            attempts INTEGER NOT NULL DEFAULT 0,
            locked_at TEXT,
            last_error TEXT,
            created_at TEXT NOT NULL
        );
        """,
        f"""
        CREATE TABLE IF NOT EXISTS metrics (
            id {id_col},
            post_id INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
            views INTEGER NOT NULL DEFAULT 0,
            watch_time_s REAL NOT NULL DEFAULT 0,
            likes INTEGER NOT NULL DEFAULT 0,
            comments INTEGER NOT NULL DEFAULT 0,
            shares INTEGER NOT NULL DEFAULT 0,
            fetched_at TEXT NOT NULL
        );
        """,
        f"""
        CREATE TABLE IF NOT EXISTS llm_cache (
            id {id_col},
            prompt_hash TEXT NOT NULL UNIQUE,
            model TEXT NOT NULL,
            response_json TEXT,
            created_at TEXT NOT NULL
        );
        """,
        "CREATE INDEX IF NOT EXISTS idx_posts_due ON posts (status, scheduled_at);",
        "CREATE INDEX IF NOT EXISTS idx_jobs_ready ON jobs (status, run_after);",
        "CREATE INDEX IF NOT EXISTS idx_candidates_source ON candidates (source_id);",
        "CREATE INDEX IF NOT EXISTS idx_clips_hash ON clips (content_hash);",
    ]
