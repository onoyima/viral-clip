"""Command-line interface for the v2 pipeline.

Examples
--------
  python -m viral.cli init-db
  python -m viral.cli status
  python -m viral.cli seed-account --platform youtube --handle mychannel
  python -m viral.cli render --input src.mp4 --start 12 --end 48 --output output/clip1.mp4
  python -m viral.cli create-posts --clip-id 1 --start 2026-12-10T09:00:00+00:00
  python -m viral.cli worker --once
"""

from __future__ import annotations

import argparse
import json
import logging
import signal
import sys
import threading
from datetime import datetime, timedelta, timezone
from typing import List, Optional

from . import queue
from .config import get_config
from .db import Database, utcnow_iso
from .render import RenderSpec, render as run_render
from .status import JobType, PLATFORMS
from .worker import handle_render_job, run_worker, sha256_file

log = logging.getLogger("viral.cli")


def _db() -> Database:
    return Database(get_config().database_url)


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------

def cmd_init_db(args: argparse.Namespace) -> int:
    db = _db()
    db.init_schema()
    print(f"initialized schema on {db.dialect}: {', '.join(db.table_names())}")
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    db = _db()
    with db.connect() as conn:
        jobs = db.fetchall(
            conn, "SELECT status, COUNT(*) AS n FROM jobs GROUP BY status ORDER BY status"
        )
        posts = db.fetchall(
            conn, "SELECT status, COUNT(*) AS n FROM posts GROUP BY status ORDER BY status"
        )
        clips = db.fetchone(conn, "SELECT COUNT(*) AS n FROM clips")
        sources = db.fetchone(conn, "SELECT COUNT(*) AS n FROM sources")
        candidates = db.fetchone(conn, "SELECT COUNT(*) AS n FROM candidates")
        due = db.fetchone(
            conn,
            "SELECT COUNT(*) AS n FROM posts WHERE status = ? AND scheduled_at <= ?",
            ("pending", utcnow_iso()),
        )
    print("jobs:  ", {r["status"]: r["n"] for r in jobs} or "{}")
    print("posts: ", {r["status"]: r["n"] for r in posts} or "{}")
    print("sources:", (sources or {}).get("n", 0))
    print("candidates:", (candidates or {}).get("n", 0))
    print("clips: ", (clips or {}).get("n", 0))
    print("due now:", (due or {}).get("n", 0))
    return 0


def cmd_seed_account(args: argparse.Namespace) -> int:
    db = _db()
    db.init_schema()
    with db.connect() as conn:
        existing = db.fetchone(
            conn,
            "SELECT id FROM accounts WHERE platform = ? AND handle = ?",
            (args.platform, args.handle),
        )
        if existing:
            print(f"account already exists: id={existing['id']}")
            return 0
        account_id = db.insert(
            conn,
            "accounts",
            {
                "platform": args.platform,
                "handle": args.handle,
                "access_token": None,
                "refresh_token": None,
                "token_expires_at": None,
                "status": "active",
                "daily_cap": args.daily_cap,
                "created_at": utcnow_iso(),
            },
        )
    print(f"created account id={account_id}")
    return 0


def _render_from_args(args: argparse.Namespace, db: Database) -> int:
    config = get_config()
    payload = {
        "input_path": args.input,
        "start_s": args.start,
        "end_s": args.end,
        "output_path": args.output,
        "subtitle_path": args.subtitle,
        "caption": args.caption,
    }
    clip_id = handle_render_job(db, config, payload)
    print(clip_id)
    return 0


def cmd_render(args: argparse.Namespace) -> int:
    db = _db()
    db.init_schema()
    return _render_from_args(args, db)


def cmd_enqueue_render(args: argparse.Namespace) -> int:
    db = _db()
    db.init_schema()
    payload = {
        "input_path": args.input,
        "start_s": args.start,
        "end_s": args.end,
        "output_path": args.output,
        "subtitle_path": args.subtitle,
        "caption": args.caption,
    }
    job_id = queue.enqueue_job(db, JobType.RENDER, payload)
    print(f"enqueued render job id={job_id}")
    return 0


def _parse_start(value: Optional[str]) -> datetime:
    if not value:
        return datetime.now(timezone.utc)
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def cmd_create_posts(args: argparse.Namespace) -> int:
    db = _db()
    db.init_schema()
    platforms = args.platforms.split(",") if args.platforms else list(get_config().enabled_platforms)
    start = _parse_start(args.start)
    created = 0
    with db.connect() as conn:
        clip = db.fetchone(conn, "SELECT * FROM clips WHERE id = ?", (args.clip_id,))
        if clip is None:
            print(f"error: clip {args.clip_id} not found", file=sys.stderr)
            return 1
        for index, platform in enumerate(platforms):
            platform = platform.strip()
            if platform not in PLATFORMS:
                print(f"skip unknown platform {platform!r}", file=sys.stderr)
                continue
            account = db.fetchone(
                conn,
                "SELECT * FROM accounts WHERE platform = ? AND status = 'active' "
                "ORDER BY id LIMIT 1",
                (platform,),
            )
            if account is None:
                print(f"skip {platform}: no active account", file=sys.stderr)
                continue
            scheduled = (start + timedelta(minutes=args.interval * index)).isoformat()
            existing = db.fetchone(
                conn,
                "SELECT id FROM posts WHERE clip_id = ? AND platform = ? AND account_id = ?",
                (args.clip_id, platform, account["id"]),
            )
            if existing:
                print(f"exists {platform}: post id={existing['id']}")
                continue
            post_id = db.insert(
                conn,
                "posts",
                {
                    "clip_id": args.clip_id,
                    "platform": platform,
                    "account_id": account["id"],
                    "status": "pending",
                    "scheduled_at": scheduled,
                    "attempt_count": 0,
                    "last_error": None,
                    "platform_post_id": None,
                    "published_url": None,
                    "created_at": utcnow_iso(),
                    "updated_at": None,
                },
            )
            created += 1
            print(f"created {platform} post id={post_id} at {scheduled}")
    print(f"created {created} post(s)")
    return 0


def cmd_enqueue_publish(args: argparse.Namespace) -> int:
    db = _db()
    db.init_schema()
    payload = {"post_id": args.post_id} if args.post_id else {}
    job_id = queue.enqueue_job(db, JobType.PUBLISH, payload)
    print(f"enqueued publish job id={job_id}")
    return 0


def cmd_ingest(args: argparse.Namespace) -> int:
    db = _db()
    db.init_schema()
    payload = {
        "url": args.url,
        "kind": args.kind,
        "rights_status": args.rights,
        "prefer_captions": not args.no_captions,
        "download_media": args.download_media,
        "limit": args.limit,
        "auto_render": args.auto_render,
    }
    job_id = queue.enqueue_job(db, JobType.INGEST, payload)
    print(f"enqueued ingest job id={job_id}")
    return 0


def cmd_worker(args: argparse.Namespace) -> int:
    config = get_config()
    stop = threading.Event()

    def _handle(signum, frame):  # noqa: ANN001
        log.info("received signal %s, stopping", signum)
        stop.set()

    signal.signal(signal.SIGINT, _handle)
    signal.signal(signal.SIGTERM, _handle)
    total = run_worker(config, once=args.once, stop_event=stop)
    print(f"processed {total} item(s)")
    return 0


# ---------------------------------------------------------------------------
# Parser
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="viral", description="Viral v2 pipeline")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("init-db", help="create tables").set_defaults(func=cmd_init_db)
    sub.add_parser("status", help="show queue/clip counts").set_defaults(func=cmd_status)

    seed = sub.add_parser("seed-account", help="register an account for a platform")
    seed.add_argument("--platform", required=True, choices=PLATFORMS)
    seed.add_argument("--handle", required=True)
    seed.add_argument("--daily-cap", type=int, default=25)
    seed.set_defaults(func=cmd_seed_account)

    for name, func, help_text in (
        ("render", cmd_render, "render a clip directly"),
        ("enqueue-render", cmd_enqueue_render, "queue a render job"),
    ):
        p = sub.add_parser(name, help=help_text)
        p.add_argument("--input", required=True)
        p.add_argument("--start", type=float, required=True)
        p.add_argument("--end", type=float, required=True)
        p.add_argument("--output", default=None)
        p.add_argument("--subtitle", default=None)
        p.add_argument("--caption", default=None)
        p.set_defaults(func=func)

    posts = sub.add_parser("create-posts", help="create scheduled posts for a clip")
    posts.add_argument("--clip-id", type=int, required=True)
    posts.add_argument("--platforms", default=None, help="comma list; default from config")
    posts.add_argument("--start", default=None, help="ISO start time (UTC); default now")
    posts.add_argument("--interval", type=int, default=30, help="minutes between platforms")
    posts.set_defaults(func=cmd_create_posts)

    pub = sub.add_parser("enqueue-publish", help="queue a publish job")
    pub.add_argument("--post-id", type=int, default=None)
    pub.set_defaults(func=cmd_enqueue_publish)

    ing = sub.add_parser("ingest", help="queue source ingestion (URL or file)")
    ing.add_argument("--url", required=True, help="source URL or local file path")
    ing.add_argument("--kind", default=None, choices=["youtube", "podcast", "upload", "other"])
    ing.add_argument("--rights", default="unknown", help="rights status, e.g. owned/licensed")
    ing.add_argument("--no-captions", action="store_true", help="skip caption download")
    ing.add_argument("--download-media", action="store_true", help="download the media file")
    ing.add_argument("--limit", type=int, default=6, help="candidates to select")
    ing.add_argument("--auto-render", action="store_true", help="queue renders for selections")
    ing.set_defaults(func=cmd_ingest)

    worker = sub.add_parser("worker", help="run the job worker")
    worker.add_argument("--once", action="store_true", help="process available work then exit")
    worker.set_defaults(func=cmd_worker)

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    logging.basicConfig(level=logging.INFO)
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
