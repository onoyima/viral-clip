"""Video rendering from animation frames."""

import subprocess
from pathlib import Path
from loguru import logger

from src.utils.config import Config


class VideoRenderer:
    """Renders frames into video using FFmpeg."""

    def __init__(self, config: Config):
        self.config = config

    def render(self, frames_dir: str, output_path: Path) -> str:
        """Render frames to video using FFmpeg.

        Args:
            frames_dir: Directory containing frame images
            output_path: Output video path

        Returns:
            Path to rendered video
        """
        logger.info(f"Rendering video from frames: {frames_dir}")

        frames_path = Path(frames_dir)

        # Build FFmpeg command
        args = [
            "ffmpeg",
            "-y",
            "-framerate", str(self.config.fps),
            "-i", str(frames_path / "frame_%05d.png"),
            "-c:v", "libx264",
            "-preset", "slow",  # Better quality
            "-crf", "18",  # High quality
            "-pix_fmt", "yuv420p",
            "-movflags", "+faststart",
            "-vf", "format=yuv420p",
            str(output_path)
        ]

        try:
            result = subprocess.run(
                args,
                capture_output=True,
                text=True,
                check=True
            )
            logger.info(f"Video rendered: {output_path}")
            return str(output_path)
        except subprocess.CalledProcessError as e:
            logger.error(f"FFmpeg failed: {e.stderr}")
            raise RuntimeError(f"Video rendering failed: {e.stderr}")

    def render_with_imageio(self, frames_dir: str, output_path: Path) -> str:
        """Alternative rendering using imageio."""
        try:
            import imageio
        except ImportError:
            logger.warning("imageio not available, using FFmpeg")
            return self.render(frames_dir, output_path)

        logger.info(f"Rendering with imageio: {output_path}")

        import glob
        frames = sorted(glob.glob(f"{frames_dir}/frame_*.png"))

        if not frames:
            raise ValueError(f"No frames found in {frames_dir}")

        writer = imageio.get_writer(
            str(output_path),
            fps=self.config.fps,
            codec='libx264',
            quality=8,
            pixelformat='yuv420p'
        )

        for frame_path in frames:
            frame = imageio.imread(frame_path)
            writer.append_data(frame)

        writer.close()
        logger.info(f"Video rendered: {output_path}")
        return str(output_path)
