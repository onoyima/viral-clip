"""Video clipping and formatting with FFmpeg."""

import os
import subprocess
import tempfile
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from loguru import logger

from src.utils.config import Config


class VideoClipper:
    """Cuts and formats video clips for social media."""

    def __init__(self, config: Config):
        self.config = config
        self._check_ffmpeg()

    def _check_ffmpeg(self):
        """Verify FFmpeg is installed."""
        try:
            result = subprocess.run(
                ["ffmpeg", "-version"],
                capture_output=True,
                text=True,
                check=True
            )
            version_line = result.stdout.split("\n")[0]
            logger.info(f"FFmpeg found: {version_line}")
        except (subprocess.CalledProcessError, FileNotFoundError):
            raise RuntimeError(
                "FFmpeg is not installed. Install it with: "
                "sudo apt-get install ffmpeg (Linux) or brew install ffmpeg (Mac)"
            )

    def cut_clip(self, video_path: str, start: float, end: float, 
                 output_path: Path) -> str:
        """Cut a clip from video and convert to 9:16 vertical format.

        Args:
            video_path: Source video path
            start: Start time in seconds
            end: End time in seconds
            output_path: Output file path

        Returns:
            Path to generated clip
        """
        duration = end - start
        logger.info(f"Cutting clip: {start:.2f}s - {end:.2f}s ({duration:.1f}s)")

        # First, get video dimensions
        width, height = self._get_video_dimensions(video_path)
        logger.debug(f"Source dimensions: {width}x{height}")

        # Build FFmpeg filter complex for 9:16 conversion
        filter_complex = self._build_vertical_filter(width, height)

        # Build FFmpeg command
        args = [
            "ffmpeg",
            "-y",  # Overwrite output
            "-ss", str(start),  # Start time
            "-t", str(duration),  # Duration
            "-i", video_path,  # Input
            "-filter_complex", filter_complex,  # Video filter
            "-c:v", "libx264",  # Video codec
            "-preset", "fast",  # Encoding speed
            "-crf", "23",  # Quality
            "-c:a", "aac",  # Audio codec
            "-b:a", "128k",  # Audio bitrate
            "-ar", "44100",  # Audio sample rate
            "-movflags", "+faststart",  # Web optimization
            "-pix_fmt", "yuv420p",  # Pixel format for compatibility
            str(output_path)
        ]

        logger.debug(f"FFmpeg command: {' '.join(args)}")

        try:
            result = subprocess.run(
                args,
                capture_output=True,
                text=True,
                check=True
            )
            logger.info(f"Clip created: {output_path}")
            return str(output_path)
        except subprocess.CalledProcessError as e:
            logger.error(f"FFmpeg failed: {e.stderr}")
            raise RuntimeError(f"Failed to cut clip: {e.stderr}")

    def _get_video_dimensions(self, video_path: str) -> Tuple[int, int]:
        """Get video width and height using ffprobe."""
        args = [
            "ffprobe",
            "-v", "error",
            "-select_streams", "v:0",
            "-show_entries", "stream=width,height",
            "-of", "csv=s=x:p=0",
            video_path
        ]

        try:
            result = subprocess.run(
                args,
                capture_output=True,
                text=True,
                check=True
            )
            width, height = map(int, result.stdout.strip().split("x"))
            return width, height
        except (subprocess.CalledProcessError, ValueError) as e:
            logger.warning(f"Could not get dimensions, assuming 1920x1080: {e}")
            return 1920, 1080

    def _build_vertical_filter(self, src_width: int, src_height: int) -> str:
        """Build FFmpeg filter complex for resizing and formatting."""
        tw = self.config.width
        th = self.config.height
        tr = tw / th
        src_ratio = src_width / src_height

        if src_ratio <= tr:
            return (
                f"scale={tw}:{th}:force_original_aspect_ratio=decrease,"
                f"pad={tw}:{th}:(ow-iw)/2:(oh-ih)/2"
            )
        else:
            return (
                f"[0:v]scale={tw}:{th}:force_original_aspect_ratio=increase,crop={tw}:{th}[bg];"
                f"[0:v]scale={tw}:{th}:force_original_aspect_ratio=decrease[fg];"
                f"[bg][fg]overlay=(W-w)/2:(H-h)/2"
            )

    def _build_vertical_filter_blur(self, src_width: int, src_height: int) -> str:
        """Build FFmpeg filter with blurred background (alternative style)."""
        src_ratio = src_width / src_height

        if src_ratio <= self.TARGET_RATIO:
            return (
                f"scale={self.TARGET_WIDTH}:{self.TARGET_HEIGHT}:"
                f"force_original_aspect_ratio=decrease,"
                f"pad={self.TARGET_WIDTH}:{self.TARGET_HEIGHT}:(ow-iw)/2:(oh-ih)/2"
            )
        else:
            # Blurred background version
            return (
                f"split[original][copy];"
                f"[copy]scale={self.TARGET_WIDTH}:{self.TARGET_HEIGHT}:"
                f"force_original_aspect_ratio=increase,crop={self.TARGET_WIDTH}:"
                f"{self.TARGET_HEIGHT},gblur=sigma=20[blurred];"
                f"[original]scale={self.TARGET_WIDTH}:{self.TARGET_HEIGHT}:"
                f"force_original_aspect_ratio=decrease[foreground];"
                f"[blurred][foreground]overlay=(W-w)/2:(H-h)/2"
            )

    def add_padding(self, video_path: str, output_path: Path,
                    color: str = "black") -> str:
        """Add padding to make video 9:16 without cropping."""
        filter_str = (
            f"scale={self.TARGET_WIDTH}:{self.TARGET_HEIGHT}:"
            f"force_original_aspect_ratio=decrease,"
            f"pad={self.TARGET_WIDTH}:{self.TARGET_HEIGHT}:(ow-iw)/2:(oh-ih)/2:"
            f"color={color}"
        )

        args = [
            "ffmpeg",
            "-y",
            "-i", video_path,
            "-vf", filter_str,
            "-c:v", "libx264",
            "-preset", "fast",
            "-crf", "23",
            "-c:a", "copy",
            str(output_path)
        ]

        try:
            subprocess.run(args, capture_output=True, text=True, check=True)
            return str(output_path)
        except subprocess.CalledProcessError as e:
            logger.error(f"Padding failed: {e.stderr}")
            raise


if __name__ == "__main__":
    # Test
    import sys
    if len(sys.argv) > 1:
        clipper = VideoClipper(Config())
        clipper.cut_clip(sys.argv[1], 10, 40, Path("test_clip.mp4"))
