"""Configuration for the Viral v2 pipeline.

Unlike the legacy code, this module actually loads ``.env`` (via python-dotenv)
and exposes a single frozen :class:`Config` object built from the environment.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import List

from dotenv import load_dotenv

# Load .env once, from the current working directory (if present).
load_dotenv()


def _env(name: str, default: str | None = None) -> str | None:
    value = os.getenv(name)
    return value if value not in (None, "") else default


def _env_int(name: str, default: int) -> int:
    try:
        return int(_env(name, str(default)))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default


def _env_bool(name: str, default: bool = False) -> bool:
    value = _env(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _env_list(name: str, default: List[str] | None = None) -> List[str]:
    value = _env(name)
    if not value:
        return list(default or [])
    return [item.strip() for item in value.split(",") if item.strip()]


@dataclass(frozen=True)
class Config:
    """All runtime configuration in one place."""

    # Application
    app_env: str = "development"
    log_level: str = "INFO"
    secret_key: str = "change-me"
    dashboard_user: str = "admin"
    dashboard_password: str = ""
    port: int = 8000

    # Database: sqlite:///relative.db  or  postgresql://user:pass@host/db
    database_url: str = "sqlite:///viral.db"

    # Storage / media
    output_dir: str = "output"
    temp_dir: str = "temp"
    ffmpeg_bin: str = "ffmpeg"
    ffprobe_bin: str = "ffprobe"
    yt_dlp_bin: str = "yt-dlp"
    caption_langs: tuple[str, ...] = ("en",)

    # Cloudflare R2 (S3-compatible) for public video URLs
    r2_endpoint: str | None = None
    r2_bucket: str | None = None
    r2_access_key: str | None = None
    r2_secret_key: str | None = None
    r2_public_base_url: str | None = None

    # Worker / queue
    poll_interval: int = 15
    lease_seconds: int = 600
    max_attempts: int = 3

    # Render defaults
    clip_width: int = 1080
    clip_height: int = 1920
    clip_fps: int = 30

    # Source ingestion
    max_source_seconds: int = 0  # 0 = unlimited
    default_daily_clip_target: int = 25

    # Transcription fallback (used only when a source has no captions)
    groq_api_key: str | None = None
    transcription_api_key: str | None = None
    transcription_base_url: str = "https://api.openai.com/v1"
    transcription_model: str = "whisper-1"

    # LLM ranking / captions
    llm_api_key: str | None = None
    llm_base_url: str = "https://api.groq.com/openai/v1"
    llm_model: str = "llama-3.1-8b-instant"

    # YouTube
    youtube_client_id: str | None = None
    youtube_client_secret: str | None = None
    youtube_refresh_token: str | None = None

    # Meta (Instagram + Facebook)
    meta_app_id: str | None = None
    meta_app_secret: str | None = None
    meta_user_token: str | None = None
    ig_user_id: str | None = None
    fb_page_id: str | None = None
    fb_page_token: str | None = None

    # X / Twitter (OAuth 1.0a user context for media + post)
    x_client_id: str | None = None
    x_client_secret: str | None = None
    x_access_token: str | None = None
    x_access_token_secret: str | None = None

    # TikTok
    tiktok_client_key: str | None = None
    tiktok_client_secret: str | None = None
    tiktok_access_token: str | None = None
    tiktok_refresh_token: str | None = None

    # Enabled platforms for publishing
    enabled_platforms: tuple[str, ...] = ("youtube", "instagram", "facebook")

    @classmethod
    def load(cls) -> "Config":
        return cls(
            app_env=_env("APP_ENV", "development") or "development",
            log_level=(_env("LOG_LEVEL", "INFO") or "INFO").upper(),
            secret_key=_env("SECRET_KEY", "change-me") or "change-me",
            dashboard_user=_env("DASHBOARD_USER", "admin") or "admin",
            dashboard_password=_env("DASHBOARD_PASSWORD", "") or "",
            port=_env_int("PORT", 8000),
            database_url=_env("DATABASE_URL", "sqlite:///viral.db") or "sqlite:///viral.db",
            output_dir=_env("OUTPUT_DIR", "output") or "output",
            temp_dir=_env("TEMP_DIR", "temp") or "temp",
            ffmpeg_bin=_env("FFMPEG_BIN", "ffmpeg") or "ffmpeg",
            ffprobe_bin=_env("FFPROBE_BIN", "ffprobe") or "ffprobe",
            yt_dlp_bin=_env("YTDLP_BIN", "yt-dlp") or "yt-dlp",
            caption_langs=tuple(_env_list("CAPTION_LANGS", ["en"])),
            r2_endpoint=_env("R2_ENDPOINT"),
            r2_bucket=_env("R2_BUCKET"),
            r2_access_key=_env("R2_ACCESS_KEY_ID"),
            r2_secret_key=_env("R2_SECRET_ACCESS_KEY"),
            r2_public_base_url=_env("R2_PUBLIC_BASE_URL"),
            poll_interval=_env_int("WORKER_POLL_INTERVAL", 15),
            lease_seconds=_env_int("WORKER_LEASE_SECONDS", 600),
            max_attempts=_env_int("WORKER_MAX_ATTEMPTS", 3),
            clip_width=_env_int("CLIP_WIDTH", 1080),
            clip_height=_env_int("CLIP_HEIGHT", 1920),
            clip_fps=_env_int("CLIP_FPS", 30),
            max_source_seconds=_env_int("MAX_SOURCE_SECONDS", 0),
            default_daily_clip_target=_env_int("DAILY_CLIP_TARGET", 25),
            groq_api_key=_env("GROQ_API_KEY"),
            transcription_api_key=_env("TRANSCRIBE_API_KEY"),
            transcription_base_url=_env(
                "TRANSCRIBE_BASE_URL", "https://api.openai.com/v1"
            )
            or "https://api.openai.com/v1",
            transcription_model=_env("TRANSCRIBE_MODEL", "whisper-1") or "whisper-1",
            llm_api_key=_env("LLM_API_KEY") or _env("GROQ_API_KEY"),
            llm_base_url=_env("LLM_BASE_URL", "https://api.groq.com/openai/v1")
            or "https://api.groq.com/openai/v1",
            llm_model=_env("LLM_MODEL", "llama-3.1-8b-instant") or "llama-3.1-8b-instant",
            youtube_client_id=_env("YOUTUBE_CLIENT_ID"),
            youtube_client_secret=_env("YOUTUBE_CLIENT_SECRET"),
            youtube_refresh_token=_env("YOUTUBE_REFRESH_TOKEN"),
            meta_app_id=_env("META_APP_ID"),
            meta_app_secret=_env("META_APP_SECRET"),
            meta_user_token=_env("META_USER_TOKEN"),
            ig_user_id=_env("IG_USER_ID"),
            fb_page_id=_env("FB_PAGE_ID"),
            fb_page_token=_env("FB_PAGE_TOKEN"),
            x_client_id=_env("X_CLIENT_ID"),
            x_client_secret=_env("X_CLIENT_SECRET"),
            x_access_token=_env("X_ACCESS_TOKEN"),
            x_access_token_secret=_env("X_ACCESS_TOKEN_SECRET"),
            tiktok_client_key=_env("TIKTOK_CLIENT_KEY"),
            tiktok_client_secret=_env("TIKTOK_CLIENT_SECRET"),
            tiktok_access_token=_env("TIKTOK_ACCESS_TOKEN"),
            tiktok_refresh_token=_env("TIKTOK_REFRESH_TOKEN"),
            enabled_platforms=tuple(
                _env_list(
                    "ENABLED_PLATFORMS",
                    ["youtube", "instagram", "facebook"],
                )
            ),
        )


_settings: Config | None = None


def get_config(refresh: bool = False) -> Config:
    """Return a process-wide config singleton."""
    global _settings
    if _settings is None or refresh:
        _settings = Config.load()
    return _settings


def set_config(config: Config) -> None:
    """Override the config singleton (mainly for tests)."""
    global _settings
    _settings = config
