"""Final video compositing with text, logo, and effects."""

import subprocess
from pathlib import Path
from loguru import logger

from src.utils.config import Config


class VideoCompositor:
    """Composites final video with overlays and audio."""

    def __init__(self, config: Config):
        self.config = config

    def compose(self, video_path: str, audio_path: str = None,
                output_path: Path = None, text: str = None,
                logo: str = None, watermark: str = None) -> str:
        """Compose final video with all elements.

        Args:
            video_path: Input video path
            audio_path: Audio track path (optional)
            output_path: Output path
            text: Overlay text
            logo: Logo image path
            watermark: Watermark text

        Returns:
            Path to final video
        """
        logger.info("Compositing final video...")

        # Build FFmpeg filter complex
        filters = []

        # Add text overlay
        if text:
            text_filter = self._build_text_filter(text)
            filters.append(text_filter)

        # Add watermark
        if watermark:
            watermark_filter = self._build_watermark_filter(watermark)
            filters.append(watermark_filter)

        # Build command
        if audio_path and Path(audio_path).exists():
            # Video + audio
            args = [
                "ffmpeg",
                "-y",
                "-i", video_path,
                "-i", audio_path,
                "-c:v", "libx264",
                "-preset", "slow",
                "-crf", "18",
                "-c:a", "aac",
                "-b:a", "192k",
                "-shortest",  # Match shortest input
            ]
        else:
            # Video only
            args = [
                "ffmpeg",
                "-y",
                "-i", video_path,
                "-c:v", "libx264",
                "-preset", "slow",
                "-crf", "18",
                "-an",  # No audio
            ]

        # Add filters
        if filters:
            filter_str = ",".join(filters)
            args.extend(["-vf", filter_str])

        args.append(str(output_path))

        try:
            result = subprocess.run(
                args,
                capture_output=True,
                text=True,
                check=True
            )
            logger.info(f"Final video: {output_path}")
            return str(output_path)
        except subprocess.CalledProcessError as e:
            logger.error(f"Composition failed: {e.stderr}")
            # Fallback: copy original video
            import shutil
            shutil.copy(video_path, output_path)
            return str(output_path)

    def _build_text_filter(self, text: str) -> str:
        """Build FFmpeg text overlay filter."""
        position = self.config.text_position

        if position == "top":
            y_pos = "h*0.1"
        elif position == "center":
            y_pos = "h*0.45"
        else:  # bottom
            y_pos = "h*0.85"

        # Escape special characters
        escaped_text = text.replace("'", "\'").replace(":", "\:")

        return (
            f"drawtext=text='{escaped_text}':"
            f"fontcolor=white:fontsize=48:"
            f"x=(w-text_w)/2:y={y_pos}:"
            f"box=1:boxcolor=black@0.5:boxborderw=10:"
            f"fontfile=/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
        )

    def _build_watermark_filter(self, watermark: str) -> str:
        """Build FFmpeg watermark filter."""
        escaped = watermark.replace("'", "\'")
        return (
            f"drawtext=text='{escaped}':"
            f"fontcolor=white@0.5:fontsize=24:"
            f"x=w-text_w-20:y=h-text_h-20"
        )

    def compose_with_python(self, video_path: str, output_path: Path,
                           text: str = None, logo: str = None) -> str:
        """Alternative composition using Python libraries."""
        try:
            from moviepy.editor import VideoFileClip, TextClip, CompositeVideoClip
            from moviepy.editor import ImageClip
        except ImportError:
            logger.warning("moviepy not available, using FFmpeg")
            return self.compose(video_path, None, output_path, text, logo)

        logger.info("Compositing with MoviePy...")

        # Load video
        video = VideoFileClip(video_path)

        clips = [video]

        # Add text
        if text:
            txt_clip = TextClip(
                text,
                fontsize=50,
                color='white',
                font='Arial-Bold',
                stroke_color='black',
                stroke_width=2
            )
            txt_clip = txt_clip.set_position('bottom').set_duration(video.duration)
            clips.append(txt_clip)

        # Add logo
        if logo and Path(logo).exists():
            logo_clip = ImageClip(logo).set_duration(video.duration)
            logo_clip = logo_clip.set_position(("right", "top")).resize(height=80)
            clips.append(logo_clip)

        # Composite
        final = CompositeVideoClip(clips)
        final.write_videofile(str(output_path), codec='libx264', fps=self.config.fps)

        return str(output_path)
