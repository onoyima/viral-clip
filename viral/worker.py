"""Job dispatcher and worker loop.

Handlers are intentionally small and idempotent-ish. Rendering and publishing
are implemented; ingestion/transcription/selection are explicit stubs so their
jobs fail loudly instead of silently succeeding.
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
from pathlib import Path
from typing import Any, Dict, Optional

from . import queue
from .config import Config, get_config
from .db import Database, utcnow_iso
from .platforms import ClipInfo, get_client
from .render import RenderSpec, render as run_render
from .status import JobType, PostStatus
from .storage import R2Storage

log = logging.getLogger("viral.worker")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def sha256_file(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def resolve_caption(raw: Any, platform: str) -> str:
    """Resolve a caption from stored JSON or a plain string."""
    if not raw:
        return ""
    data: Any = raw
    if isinstance(raw, str):
        try:
            data = json.loads(raw)
        except (TypeError, ValueError):
            return raw
    if isinstance(data, dict):
        for key in (platform, "default", "caption", "title"):
            value = data.get(key)
            if value:
                return str(value)
        return ""
    return str(data)


# ---------------------------------------------------------------------------
# Render
# ---------------------------------------------------------------------------

def handle_render_job(db: Database, config: Config, payload: Dict[str, Any]) -> int:
    input_path = payload.get("input_path")
    if not input_path:
        raise ValueError("render job requires payload.input_path")
    if not Path(input_path).exists():
        raise FileNotFoundError(f"render input not found: {input_path}")

    start_s = float(payload.get("start_s", 0))
    end_s = float(payload.get("end_s", 0))
    if end_s <= start_s:
        raise ValueError("render job end_s must be greater than start_s")

    output_path = payload.get("output_path") or str(
        Path(config.output_dir) / f"clip_{int(time.time() * 1000)}.mp4"
    )
    spec = RenderSpec(
        input_path=input_path,
        output_path=output_path,
        start_s=start_s,
        end_s=end_s,
        subtitle_path=payload.get("subtitle_path"),
        width=int(payload.get("width", config.clip_width)),
        height=int(payload.get("height", config.clip_height)),
        fps=int(payload.get("fps", config.clip_fps)),
        preset=str(payload.get("preset", "fast")),
        crf=int(payload.get("crf", 20)),
    )
    out = run_render(spec, ffmpeg_bin=config.ffmpeg_bin)

    caption = payload.get("caption")
    caption_json = json.dumps(caption) if isinstance(caption, dict) else (caption or "")
    with db.connect() as conn:
        clip_id = db.insert(
            conn,
            "clips",
            {
                "candidate_id": payload.get("candidate_id"),
                "master_path": str(out),
                "content_hash": sha256_file(str(out)),
                "duration_s": end_s - start_s,
                "caption_json": caption_json,
                "public_url": payload.get("public_url"),
                "created_at": utcnow_iso(),
            },
        )
    log.info("rendered clip %s -> %s", clip_id, out)
    return clip_id


# ---------------------------------------------------------------------------
# Publish
# ---------------------------------------------------------------------------

def _ensure_public_url(db: Database, config: Config, clip: Dict[str, Any], platform: str) -> Optional[str]:
    if clip.get("public_url"):
        return clip["public_url"]
    if platform != "instagram":
        return None
    storage = R2Storage(config)
    if not storage.enabled:
        return None
    url = storage.upload_file(clip["master_path"])
    with db.connect() as conn:
        db.execute(conn, "UPDATE clips SET public_url = ? WHERE id = ?", (url, clip["id"]))
    return url


def publish_post(
    db: Database,
    config: Config,
    post: Dict[str, Any],
    payload: Optional[Dict[str, Any]] = None,
) -> bool:
    payload = payload or {}
    platform = post["platform"]
    with db.connect() as conn:
        clip = db.fetchone(conn, "SELECT * FROM clips WHERE id = ?", (post["clip_id"],))
        account = db.fetchone(conn, "SELECT * FROM accounts WHERE id = ?", (post["account_id"],))

    if clip is None:
        queue.mark_post_failed(db, post["id"], "clip not found")
        return False

    public_url = _ensure_public_url(db, config, clip, platform)
    caption = resolve_caption(clip.get("caption_json"), platform) or payload.get("caption") or ""
    clip_info = ClipInfo(
        path=clip["master_path"],
        public_url=public_url,
        duration_s=float(clip.get("duration_s") or 0),
        width=config.clip_width,
        height=config.clip_height,
    )

    client = get_client(platform, config)
    result = client.publish(clip_info, caption, title=payload.get("title"))
    if result.success:
        queue.mark_post_published(
            db,
            post["id"],
            platform_post_id=result.platform_post_id,
            published_url=result.published_url,
        )
        log.info("published post %s to %s (%s)", post["id"], platform, result.platform_post_id)
        return True

    queue.retry_or_fail_post(
        db, post["id"], result.error or "unknown publish error", max_attempts=config.max_attempts
    )
    log.warning("publish failed for post %s: %s", post["id"], result.error)
    return False


def handle_publish_job(db: Database, config: Config, payload: Dict[str, Any]) -> bool:
    post_id = payload.get("post_id")
    if post_id is not None:
        with db.connect() as conn:
            post = db.fetchone(conn, "SELECT * FROM posts WHERE id = ?", (post_id,))
        if post is None:
            raise ValueError(f"post {post_id} not found")
        if post["status"] == PostStatus.PENDING.value:
            with db.connect() as conn:
                db.execute(
                    conn,
                    "UPDATE posts SET status = ?, attempt_count = attempt_count + 1, updated_at = ? "
                    "WHERE id = ? AND status = ?",
                    (PostStatus.UPLOADING.value, utcnow_iso(), post_id, PostStatus.PENDING.value),
                )
            post["status"] = PostStatus.UPLOADING.value
        return publish_post(db, config, post, payload)

    post = queue.claim_due_post(db)
    if post is None:
        return False
    return publish_post(db, config, post, payload)


# ---------------------------------------------------------------------------
# Stubs (implemented in later stages)
# ---------------------------------------------------------------------------

def handle_ingest_job(db: Database, config: Config, payload: Dict[str, Any]) -> None:
    raise NotImplementedError(
        "ingest handler not implemented yet: wire yt-dlp/audio-only download here"
    )


def handle_transcribe_job(db: Database, config: Config, payload: Dict[str, Any]) -> None:
    raise NotImplementedError(
        "transcribe handler not implemented yet: prefer existing captions, then a free API"
    )


def handle_select_job(db: Database, config: Config, payload: Dict[str, Any]) -> None:
    raise NotImplementedError(
        "select handler not implemented yet: cheap features first, LLM on the top 8"
    )


def handle_metrics_job(db: Database, config: Config, payload: Dict[str, Any]) -> None:
    raise NotImplementedError("metrics handler not implemented yet")


# ---------------------------------------------------------------------------
# Dispatch + loop
# ---------------------------------------------------------------------------

def handle_job(db: Database, config: Config, job: Dict[str, Any]) -> Any:
    payload = queue.parse_job_payload(job)
    job_type = str(job["type"])
    if job_type == JobType.RENDER.value:
        return handle_render_job(db, config, payload)
    if job_type == JobType.PUBLISH.value:
        return handle_publish_job(db, config, payload)
    if job_type == JobType.INGEST.value:
        return handle_ingest_job(db, config, payload)
    if job_type == JobType.TRANSCRIBE.value:
        return handle_transcribe_job(db, config, payload)
    if job_type == JobType.SELECT.value:
        return handle_select_job(db, config, payload)
    if job_type == JobType.METRICS.value:
        return handle_metrics_job(db, config, payload)
    raise ValueError(f"Unknown job type: {job_type}")


def process_until_idle(db: Database, config: Config, max_items: int = 100) -> int:
    processed = 0
    while processed < max_items:
        job = queue.claim_next_job(db)
        if job is None:
            break
        try:
            handle_job(db, config, job)
            queue.complete_job(db, job["id"])
        except Exception as exc:  # noqa: BLE001 - recorded on the job
            log.exception("job %s (%s) failed", job["id"], job["type"])
            queue.fail_job(db, job["id"], str(exc), max_attempts=config.max_attempts)
        processed += 1

    while processed < max_items:
        post = queue.claim_due_post(db)
        if post is None:
            break
        try:
            publish_post(db, config, post)
        except Exception as exc:  # noqa: BLE001
            log.exception("post %s publish crashed", post["id"])
            queue.retry_or_fail_post(db, post["id"], str(exc), max_attempts=config.max_attempts)
        processed += 1

    return processed


def run_worker(
    config: Optional[Config] = None,
    *,
    once: bool = False,
    stop_event: Any = None,
) -> int:
    config = config or get_config()
    logging.basicConfig(level=getattr(logging, config.log_level, logging.INFO))
    db = Database(config.database_url)
    db.init_schema()

    reaped = queue.reap_stale_jobs(db, config.lease_seconds, config.max_attempts)
    reset = queue.claim_stale_uploads(db, config.lease_seconds)
    if reaped or reset:
        log.info("recovered %s stale jobs and %s stale uploads", reaped, reset)

    total = 0
    while True:
        worked = process_until_idle(db, config)
        total += worked
        if once:
            break
        if stop_event is not None and stop_event.is_set():
            break
        if worked == 0:
            time.sleep(config.poll_interval)
    return total
