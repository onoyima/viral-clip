"""Unified configuration for Viral Content Studio (Viral Clip Generator + 3D Ad Generator)."""

from dataclasses import dataclass, field
from typing import List, Optional
from pathlib import Path
import os

try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:
    pass


@dataclass
class Config:
    """Unified application configuration for both clip generation and 3D ad generation."""

    # ──────────────────────────────────────────────
    # MODE
    # ──────────────────────────────────────────────
    mode: str = "clip"          # "clip" | "ad" | "both"

    # ──────────────────────────────────────────────
    # WHISPER (clip mode)
    # ──────────────────────────────────────────────
    whisper_model: str = "base"
    device: str = "auto"
    language: str = "auto"

    # ──────────────────────────────────────────────
    # CLIP DETECTION (clip mode)
    # ──────────────────────────────────────────────
    num_clips: int = 5
    clip_duration: int = 30
    min_duration: int = 15
    max_duration: int = 60
    use_llm: bool = False
    ollama_model: str = "llama3"
    ollama_url: str = "http://localhost:11434"

    # ──────────────────────────────────────────────
    # VIDEO OUTPUT (clip mode)
    # ──────────────────────────────────────────────
    skip_upload: bool = False
    skip_subtitles: bool = False
    generate_thumbnail: bool = False
    caption_style: str = "modern"
    platforms: List[str] = field(default_factory=lambda: ["tiktok", "instagram", "facebook"])
    dry_run: bool = False
    cookies_from_browser: Optional[str] = None

    # ──────────────────────────────────────────────
    # 3D AD GENERATION (ad mode)
    # ──────────────────────────────────────────────
    style: str = "cinematic"           # cinematic | minimal | dynamic | elegant | tech
    duration: int = 10                 # seconds
    fps: int = 30
    width: int = 1080
    height: int = 1920
    animation_type: str = "rotate_zoom"
    bg_color: str = "#1a1a1a"
    bg_gradient: bool = False
    add_text: Optional[str] = None
    text_position: str = "bottom"
    music: Optional[str] = None
    music_file: Optional[str] = None
    logo: Optional[str] = None
    watermark: Optional[str] = None
    no_3d: bool = False
    mesh_quality: str = "medium"
    seed: Optional[int] = None
    preview: bool = False

    # ──────────────────────────────────────────────
    # SHARED PATHS
    # ──────────────────────────────────────────────
    output_dir: str = "output"
    temp_dir: str = "temp"
    keep_temp: bool = False

    # ──────────────────────────────────────────────
    # SOCIAL MEDIA CREDENTIALS
    # ──────────────────────────────────────────────
    tiktok_username: Optional[str] = None
    tiktok_password: Optional[str] = None
    instagram_username: Optional[str] = None
    instagram_password: Optional[str] = None
    facebook_username: Optional[str] = None
    facebook_password: Optional[str] = None

    # --------------------------------------------------
    # OAUTH2 / API CONFIG
    # --------------------------------------------------
    oauth_redirect_base: str = "http://localhost:5050"
    google_client_id: Optional[str] = None
    google_client_secret: Optional[str] = None
    meta_app_id: Optional[str] = None
    meta_app_secret: Optional[str] = None
    tiktok_client_key: Optional[str] = None
    tiktok_client_secret: Optional[str] = None
    youtube_privacy_status: str = "private"

    def __post_init__(self):
        """Load env credentials and seed, ensure directories exist."""
        self.tiktok_username = os.getenv("TIKTOK_USERNAME", self.tiktok_username)
        self.tiktok_password = os.getenv("TIKTOK_PASSWORD", self.tiktok_password)
        self.instagram_username = os.getenv("INSTAGRAM_USERNAME", self.instagram_username)
        self.instagram_password = os.getenv("INSTAGRAM_PASSWORD", self.instagram_password)
        self.facebook_username = os.getenv("FACEBOOK_USERNAME", self.facebook_username)
        self.facebook_password = os.getenv("FACEBOOK_PASSWORD", self.facebook_password)

        self.oauth_redirect_base = os.getenv("OAUTH_REDIRECT_BASE", self.oauth_redirect_base)
        self.google_client_id = os.getenv("GOOGLE_CLIENT_ID", self.google_client_id)
        self.google_client_secret = os.getenv("GOOGLE_CLIENT_SECRET", self.google_client_secret)
        self.meta_app_id = os.getenv("META_APP_ID", self.meta_app_id)
        self.meta_app_secret = os.getenv("META_APP_SECRET", self.meta_app_secret)
        self.tiktok_client_key = os.getenv("TIKTOK_CLIENT_KEY", self.tiktok_client_key)
        self.tiktok_client_secret = os.getenv("TIKTOK_CLIENT_SECRET", self.tiktok_client_secret)
        self.youtube_privacy_status = os.getenv("YOUTUBE_PRIVACY_STATUS", self.youtube_privacy_status)

        # Reproducibility seed for 3D generation
        if self.seed is not None:
            import random
            random.seed(self.seed)
            import numpy as np
            np.random.seed(self.seed)
            try:
                import torch
                torch.manual_seed(self.seed)
            except ImportError:
                pass

        Path(self.output_dir).mkdir(parents=True, exist_ok=True)
        Path(self.temp_dir).mkdir(parents=True, exist_ok=True)
