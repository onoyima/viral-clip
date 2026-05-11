"""Unified file management for Viral Content Studio."""

import shutil
from pathlib import Path
from datetime import datetime
from loguru import logger


class FileManager:
    """Manages temporary and output files for both clip and 3D ad modes."""

    def __init__(self, temp_dir: str = "temp", output_dir: str = "output"):
        self.temp_dir = Path(temp_dir)
        self.output_dir = Path(output_dir)
        self.session_id = datetime.now().strftime("%Y%m%d_%H%M%S")
        self.session_temp = self.temp_dir / self.session_id
        self.session_output = self.output_dir / self.session_id

        self.session_temp.mkdir(parents=True, exist_ok=True)
        self.session_output.mkdir(parents=True, exist_ok=True)

        logger.info(f"Session: {self.session_id} | temp={self.session_temp} | out={self.session_output}")

    # ──────────────────────────────────────────────
    # CLIP MODE paths
    # ──────────────────────────────────────────────
    def get_video_path(self, filename: str = "video") -> Path:
        return self.session_temp / f"{filename}.mp4"

    def get_audio_path(self, filename: str = "audio") -> Path:
        return self.session_temp / f"{filename}.wav"

    def get_clip_path(self, index: int) -> Path:
        return self.session_temp / f"clip_{index:03d}.mp4"

    def get_srt_path(self, index: int) -> Path:
        return self.session_temp / f"clip_{index:03d}.srt"

    def get_final_clip_path(self, index: int) -> Path:
        return self.session_output / f"viral_clip_{index:03d}.mp4"

    def get_thumbnail_path(self, index: int) -> Path:
        return self.session_output / f"thumbnail_{index:03d}.jpg"

    # ──────────────────────────────────────────────
    # 3D AD MODE paths
    # ──────────────────────────────────────────────
    def get_transparent_path(self) -> Path:
        return self.session_temp / "product_transparent.png"

    def get_depth_path(self) -> Path:
        return self.session_temp / "depth_map.png"

    def get_mesh_path(self) -> Path:
        return self.session_temp / "product_mesh.obj"

    def get_frames_dir(self) -> Path:
        frames_dir = self.session_temp / "frames"
        frames_dir.mkdir(exist_ok=True)
        return frames_dir

    def get_raw_video_path(self) -> Path:
        return self.session_temp / "raw_video.mp4"

    def get_ad_audio_path(self) -> Path:
        return self.session_temp / "audio.mp3"

    def get_ad_output_path(self, suffix: str = "") -> Path:
        name = f"product_ad_{self.session_id}{suffix}.mp4"
        return self.session_output / name

    # ──────────────────────────────────────────────
    # CLEANUP
    # ──────────────────────────────────────────────
    def cleanup(self):
        """Remove session temp files."""
        if self.session_temp.exists():
            shutil.rmtree(self.session_temp)
            logger.info(f"Cleaned temp: {self.session_temp}")

    def cleanup_all(self):
        """Remove all session files including output."""
        if self.session_temp.exists():
            shutil.rmtree(self.session_temp)
        if self.session_output.exists():
            shutil.rmtree(self.session_output)
        logger.info("Cleaned all session files")
