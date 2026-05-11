"""Video downloader supporting YouTube, TikTok, Instagram, Facebook."""

import os
import re
import subprocess
import json
from pathlib import Path
from typing import Dict, Optional, Tuple
from urllib.parse import urlparse

from loguru import logger

from src.utils.config import Config
from src.utils.file_manager import FileManager


class VideoDownloader:
    """Downloads videos from various platforms using yt-dlp."""

    SUPPORTED_PLATFORMS = {
        "youtube": ["youtube.com", "youtu.be", "youtube-nocookie.com"],
        "tiktok": ["tiktok.com", "vm.tiktok.com"],
        "instagram": ["instagram.com", "instagr.am"],
        "facebook": ["facebook.com", "fb.watch", "fb.com"],
    }

    def __init__(self, config: Config):
        self.config = config
        self._check_yt_dlp()

    def _check_yt_dlp(self):
        """Verify yt-dlp is installed."""
        try:
            result = subprocess.run(
                ["yt-dlp", "--version"],
                capture_output=True,
                text=True,
                check=True
            )
            logger.info(f"yt-dlp version: {result.stdout.strip()}")
        except (subprocess.CalledProcessError, FileNotFoundError):
            raise RuntimeError(
                "yt-dlp is not installed. Install it with: pip install yt-dlp"
            )

    def detect_platform(self, url: str) -> str:
        """Detect platform from URL."""
        parsed = urlparse(url)
        domain = parsed.netloc.lower()

        for platform, domains in self.SUPPORTED_PLATFORMS.items():
            if any(d in domain for d in domains):
                return platform

        # Try to detect from path patterns
        if "/reel/" in url or "/p/" in url:
            return "instagram"
        elif "/video/" in url or "@" in url:
            return "tiktok"

        logger.warning(f"Could not detect platform for URL: {url}, defaulting to generic")
        return "generic"

    def _build_yt_dlp_args(self, url: str, output_path: Path) -> list:
        """Build yt-dlp command arguments."""
        args = [
            "yt-dlp",
            "--no-warnings",
            "--no-check-certificates",
            "--retries", "10",
            "--fragment-retries", "10",
            "--buffer-size", "16K",
            "--no-part",
            "--newline",
        ]

        # Add cookies if specified
        if self.config.cookies_from_browser:
            args.extend(["--cookies-from-browser", self.config.cookies_from_browser])
        elif Path("cookies/cookies.txt").exists():
            args.extend(["--cookies", "cookies/cookies.txt"])

        # Format selection - best quality up to 1080p for efficiency
        args.extend([
            "-f", "bestvideo[height<=1080][ext=mp4]+bestaudio[ext=m4a]/best[height<=1080][ext=mp4]/best",
            "--merge-output-format", "mp4",
        ])

        # Output template
        args.extend(["-o", str(output_path)])

        # Add URL
        args.append(url)

        return args

    def download(self, url: str, file_manager: FileManager) -> Dict:
        """Download video and extract audio.

        Returns:
            Dict with video_path, audio_path, title, duration, platform, etc.
        """
        platform = self.detect_platform(url)
        logger.info(f"Detected platform: {platform}")

        video_path = file_manager.get_video_path("video")
        audio_path = file_manager.get_audio_path("audio")

        # Download video
        args = self._build_yt_dlp_args(url, video_path)

        logger.info(f"Downloading video from {platform}...")
        logger.debug(f"Command: {' '.join(args)}")

        try:
            process = subprocess.run(
                args,
                capture_output=True,
                text=True,
                check=True
            )
            logger.info("Video download completed")
        except subprocess.CalledProcessError as e:
            logger.error(f"Download failed: {e.stderr}")
            raise RuntimeError(f"Failed to download video: {e.stderr}")

        # Get video info
        info = self._get_video_info(url)

        # Extract audio for Whisper
        self._extract_audio(video_path, audio_path)

        return {
            "video_path": str(video_path),
            "audio_path": str(audio_path),
            "title": info.get("title", "Unknown"),
            "description": info.get("description", ""),
            "duration": info.get("duration", 0),
            "uploader": info.get("uploader", "Unknown"),
            "platform": platform,
            "url": url,
            "thumbnail": info.get("thumbnail", ""),
        }

    def _get_video_info(self, url: str) -> Dict:
        """Get video metadata without downloading."""
        args = [
            "yt-dlp",
            "--no-warnings",
            "--dump-json",
            "--no-download",
            "--skip-download",
        ]

        if self.config.cookies_from_browser:
            args.extend(["--cookies-from-browser", self.config.cookies_from_browser])

        args.append(url)

        try:
            result = subprocess.run(
                args,
                capture_output=True,
                text=True,
                check=True
            )
            return json.loads(result.stdout)
        except (subprocess.CalledProcessError, json.JSONDecodeError) as e:
            logger.warning(f"Could not get video info: {e}")
            return {}

    def _extract_audio(self, video_path: Path, audio_path: Path):
        """Extract audio from video using FFmpeg."""
        args = [
            "ffmpeg",
            "-y",
            "-i", str(video_path),
            "-vn",  # No video
            "-acodec", "pcm_s16le",  # PCM 16-bit little-endian
            "-ar", "16000",  # 16kHz (Whisper optimal)
            "-ac", "1",  # Mono
            "-f", "wav",
            str(audio_path)
        ]

        logger.info("Extracting audio with FFmpeg...")

        try:
            subprocess.run(args, capture_output=True, text=True, check=True)
            logger.info(f"Audio extracted to: {audio_path}")
        except subprocess.CalledProcessError as e:
            logger.error(f"Audio extraction failed: {e.stderr}")
            raise RuntimeError(f"Failed to extract audio: {e.stderr}")
