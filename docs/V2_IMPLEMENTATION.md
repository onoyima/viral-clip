# Viral v2 — Implementation Status

This branch (`feat/v2-pipeline`) starts the rebuild described in
[`PROJECT_PLAN.md`](../PROJECT_PLAN.md). It does **not** touch the legacy
`main.py` / `app.py` / `src/` prototype, so both can coexist while the new
pipeline matures.

## What is implemented

| Area | Module | Status |
|---|---|---|
| Config + `.env` loading | `viral/config.py` | ✅ |
| Portable schema (SQLite + Postgres/Neon) | `viral/schema.py` | ✅ |
| DB layer (insert/fetch, UTC helpers) | `viral/db.py` | ✅ |
| Durable job queue + leases + backoff | `viral/queue.py` | ✅ |
| Due-post claiming (atomic) | `viral/queue.py` | ✅ |
| Single-pass FFmpeg render builder/runner | `viral/render.py` | ✅ |
| Worker dispatcher + recovery | `viral/worker.py` | ✅ |
| YouTube client (resumable upload) | `viral/platforms/youtube.py` | ✅ |
| Instagram Reels client (container → publish) | `viral/platforms/instagram.py` | ✅ |
| Facebook Page video client | `viral/platforms/facebook.py` | ✅ |
| X client (OAuth 1.0a media + post) | `viral/platforms/x.py` | ✅ |
| TikTok inbox-draft client | `viral/platforms/tiktok.py` | ✅ |
| R2/S3 storage helper (optional boto3) | `viral/storage.py` | ✅ |
| CLI | `viral/cli.py` | ✅ |
| Tests | `tests/v2/` | ✅ 26 passing |
| Ingest / transcribe / select / metrics handlers | `viral/worker.py` | 🚧 stubs (fail loudly) |
| Flask dashboard | — | ⏳ next |
| Scheduler UI / auth | — | ⏳ next |

## Quick start

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-v2.txt

cp .env.v2.example .env      # or export DATABASE_URL=sqlite:///viral.db
.venv/bin/python -m viral.cli init-db
.venv/bin/python -m viral.cli status

# Register one account per platform
.venv/bin/python -m viral.cli seed-account --platform youtube --handle demo

# Render a clip directly (needs ffmpeg installed)
.venv/bin/python -m viral.cli render \
  --input source.mp4 --start 12 --end 48 --output output/clip1.mp4

# Or queue it and let the worker pick it up
.venv/bin/python -m viral.cli enqueue-render \
  --input source.mp4 --start 12 --end 48 --output output/clip1.mp4
.venv/bin/python -m viral.cli worker --once

# Schedule the clip to the enabled platforms (staggered)
.venv/bin/python -m viral.cli create-posts --clip-id 1 \
  --start 2026-12-10T09:00:00+00:00 --interval 30

# Publish anything due
.venv/bin/python -m viral.cli enqueue-publish
.venv/bin/python -m viral.cli worker --once
```

## Tests

```bash
.venv/bin/python -m pytest tests/v2 -q
```

26 tests cover schema creation, insert/fetch, job claim/complete/retry,
due-post claiming, render command construction and subtitle escaping, caption
resolution, and each platform client against a scripted session.

## Key design decisions (already enforced)

- **Timestamps are ISO-8601 UTC strings** in `TEXT` columns on both dialects.
  `viral.db.parse_ts` normalizes anything read back. This removes the legacy
  aware-vs-naive scheduler bug.
- **Atomic claiming**: SQLite uses `BEGIN IMMEDIATE`; Postgres uses
  `FOR UPDATE SKIP LOCKED`.
- **Idempotent posts**: `UNIQUE (clip_id, platform, account_id)` prevents
  duplicate rows; retries use exponential backoff.
- **Single FFmpeg pass**: trim + 9:16 reframe + optional burned subtitles +
  loudness normalization, no intermediate frames.
- **Path-safe**: FFmpeg is executed as an argument list; subtitle paths are
  escaped for the filter parser.
- **Publishing is verified** by using the platform's response ID; failures are
  recorded and retried, never reported as success.

## Intentionally not done yet

1. **Ingest handler** — wire `yt-dlp` (metadata + audio-only first).
2. **Transcription** — prefer existing captions; then a free API; local
   faster-whisper only as a fallback.
3. **Candidate selection** — cheap audio/visual features first, LLM on the
   top 8 per source.
4. **Caption/subtitle generation** — word-level ASS.
5. **Flask dashboard** — status, approve/reject, manual enqueue, with auth.
6. **Metrics ingestion** — close the feedback loop.
7. **Multi-account routing** — clients currently read credentials from config;
   the `accounts` table exists but per-account tokens are not yet wired into
   the clients.

## Security notes

- `.env` is git-ignored; never commit tokens.
- The legacy templates still inject a remote script with an embedded API key.
  Do not deploy the old `app.py` publicly before removing it.
- The new package has no hardcoded credentials.
