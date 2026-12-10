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
from . import captions
from . import ingest
from . import select as selection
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
# Ingest / transcribe / select
# ---------------------------------------------------------------------------

def _passthrough_options(payload: Dict[str, Any]) -> Dict[str, Any]:
    keys = ("limit", "min_s", "max_s", "auto_render")
    return {key: payload[key] for key in keys if key in payload}


def handle_ingest_job(db: Database, config: Config, payload: Dict[str, Any]) -> int:
    source = payload.get("url") or payload.get("source")
    if not source:
        raise ValueError("ingest job requires payload.url or payload.source")

    result = ingest.ingest_source(
        source,
        work_dir=Path(config.temp_dir) / "sources",
        yt_dlp_bin=config.yt_dlp_bin,
        langs=config.caption_langs,
        prefer_captions=bool(payload.get("prefer_captions", True)),
        download_media_flag=bool(payload.get("download_media", False)),
    )

    with db.connect() as conn:
        source_id = db.insert(
            conn,
            "sources",
            {
                "url": result.source,
                "kind": payload.get("kind") or result.kind,
                "rights_status": payload.get("rights_status", "unknown"),
                "duration_s": result.duration_s,
                "language": result.language,
                "title": result.title,
                "media_path": result.media_path,
                "raw_transcript_path": result.transcript_path,
                "transcript_path": None,
                "created_at": utcnow_iso(),
            },
        )

    queue.enqueue_job(
        db,
        JobType.TRANSCRIBE,
        {"source_id": source_id, **_passthrough_options(payload)},
    )
    log.info("ingested source %s (%s)", source_id, result.source)
    return source_id


def handle_transcribe_job(db: Database, config: Config, payload: Dict[str, Any]) -> int:
    source_id = int(payload["source_id"])
    with db.connect() as conn:
        source = db.fetchone(conn, "SELECT * FROM sources WHERE id = ?", (source_id,))
    if source is None:
        raise ValueError(f"source {source_id} not found")

    raw = source.get("raw_transcript_path")
    if not raw or not Path(raw).exists():
        raise NotImplementedError(
            "no captions available for this source; audio transcription "
            "(free API / faster-whisper) is not implemented yet"
        )

    segments = captions.parse_subtitles_file(raw)
    if not segments:
        raise ValueError(f"caption file produced no segments: {raw}")

    out = Path(config.temp_dir) / "transcripts" / f"source_{source_id}.json"
    captions.write_segments_json(segments, out)

    with db.connect() as conn:
        db.execute(
            conn,
            "UPDATE sources SET transcript_path = ?, language = COALESCE(language, ?) WHERE id = ?",
            (str(out), source.get("language"), source_id),
        )

    queue.enqueue_job(
        db, JobType.SELECT, {"source_id": source_id, **_passthrough_options(payload)}
    )
    log.info("transcribed source %s: %s segments", source_id, len(segments))
    return len(segments)


def handle_select_job(db: Database, config: Config, payload: Dict[str, Any]) -> List[int]:
    source_id = int(payload["source_id"])
    with db.connect() as conn:
        source = db.fetchone(conn, "SELECT * FROM sources WHERE id = ?", (source_id,))
    if source is None:
        raise ValueError(f"source {source_id} not found")

    transcript_path = source.get("transcript_path")
    if not transcript_path or not Path(transcript_path).exists():
        raise ValueError(f"source {source_id} has no normalized transcript")

    segments = captions.load_segments_file(transcript_path)
    candidates = selection.select_candidates(
        segments,
        limit=int(payload.get("limit", 6)),
        min_s=float(payload.get("min_s", 15)),
        max_s=float(payload.get("max_s", 60)),
    )

    created: List[tuple[int, Any]] = []
    with db.connect() as conn:
        for candidate in candidates:
            candidate_id = db.insert(
                conn,
                "candidates",
                {
                    "source_id": source_id,
                    "start_s": candidate.start_s,
                    "end_s": candidate.end_s,
                    "transcript_excerpt": candidate.text[:2000],
                    "features_json": json.dumps(candidate.features),
                    "llm_score": None,
                    "status": "selected",
                    "created_at": utcnow_iso(),
                },
            )
            created.append((candidate_id, candidate))

    auto_render = bool(payload.get("auto_render"))
    media_path = source.get("media_path")
    if auto_render and media_path:
        for candidate_id, candidate in created:
            output = Path(config.output_dir) / f"source{source_id}_c{candidate_id}.mp4"
            queue.enqueue_job(
                db,
                JobType.RENDER,
                {
                    "input_path": media_path,
                    "start_s": candidate.start_s,
                    "end_s": candidate.end_s,
                    "output_path": str(output),
                    "candidate_id": candidate_id,
                    "caption": {"default": candidate.text[:200]},
                },
            )
    if auto_render and not media_path:
        log.warning(
            "auto_render requested for source %s but no media was downloaded", source_id
        )

    ids = [candidate_id for candidate_id, _ in created]
    log.info("selected %s candidates for source %s", len(ids), source_id)
    return ids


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
