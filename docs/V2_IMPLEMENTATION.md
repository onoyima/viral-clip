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
| Caption/subtitle parsing (SRT/VTT) | `viral/captions.py` | ✅ |
| Source ingestion (yt-dlp, captions-first) | `viral/ingest.py` | ✅ |
| Candidate generation + cheap scoring | `viral/select.py` | ✅ |
| Flask dashboard + JSON API | `viral/web.py` | ✅ |
| CLI | `viral/cli.py` | ✅ |
| Tests | `tests/v2/` | ✅ 58 passing |
| Metrics ingestion handler | `viral/worker.py` | 🚧 stub |
| LLM ranking / word-level ASS | — | ⏳ next |
| Multi-account token routing | — | ⏳ next |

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

# Or queue a render job and let the worker pick it up
.venv/bin/python -m viral.cli enqueue-render \
  --input source.mp4 --start 12 --end 48 --output output/clip1.mp4
.venv/bin/python -m viral.cli worker --once

# Full source pipeline: ingest -> captions -> select (add --download-media to
# also fetch the video and --auto-render to queue renders for selections)
.venv/bin/python -m viral.cli ingest --url https://youtu.be/EXAMPLE \
  --download-media --auto-render --limit 6
.venv/bin/python -m viral.cli worker --once

# Dashboard (Render Free control plane; set DASHBOARD_PASSWORD in production)
DASHBOARD_PASSWORD=change-me .venv/bin/python -m viral.web
# open http://localhost:8000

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

49 tests now cover all of the above plus SRT/VTT parsing, ingestion with an
injected subprocess runner, candidate generation (including the unpunctuated
fallback), ranking, and the ingest → transcribe → select handler chain.

58 tests also cover the dashboard: health check, status API, ingest/render/
publish enqueue endpoints, request validation, and HTTP Basic auth in
production mode.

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

1. **LLM ranking** — send only the top 8 candidates per source to a free LLM.
2. **Caption/subtitle generation** — word-level ASS for the burn-in step.
3. **Flask dashboard** — status, approve/reject, manual enqueue, with auth.
4. **Metrics ingestion** — close the feedback loop.
5. **Multi-account routing** — clients currently read credentials from config;
   the `accounts` table exists but per-account tokens are not yet wired into
   the clients.
6. **Schema migrations** — adding columns currently requires re-running
   `init-db` on a fresh database; add Alembic or a small migration runner.
7. **Audio transcription fallback** — when a source has no captions, the
   transcribe job fails loudly instead of calling a free Whisper API.

## Deployment (free tier)

| Piece | Runtime | Notes |
|---|---|---|
| Dashboard | Render Free (`render.yaml`) | Control plane only; auth via `DASHBOARD_PASSWORD` |
| Database | Neon Free | Set `DATABASE_URL` (pooled) |
| Worker | GitHub Actions (`.github/workflows/worker.yml`) | Every 15 min, `worker --once`, installs FFmpeg |
| Media | Cloudflare R2 | Optional `boto3`; needed for Instagram public URLs |

Add the repository secrets referenced in the workflow before enabling it.

## Security notes

- `.env` is git-ignored; never commit tokens.
- The legacy templates still inject a remote script with an embedded API key.
  Do not deploy the old `app.py` publicly before removing it.
- The new package has no hardcoded credentials.
