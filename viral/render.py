"""Single-pass FFmpeg rendering.

One encode does trim + 9:16 reframe + optional burned subtitles + loudness
normalization. No intermediate PNG frames, no second re-encode.

The command is built as a list (no shell) so paths with spaces are safe.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import List, Sequence


@dataclass(frozen=True)
class RenderSpec:
    input_path: str
    output_path: str
    start_s: float
    end_s: float
    subtitle_path: str | None = None
    width: int = 1080
    height: int = 1920
    fps: int = 30
    preset: str = "fast"
    crf: int = 20
    audio_bitrate: str = "128k"
    watermark_path: str | None = None
    watermark_position: str = "top-right"


def duration(spec: RenderSpec) -> float:
    return max(0.0, spec.end_s - spec.start_s)


def escape_filter_path(path: str) -> str:
    """Escape a path for use inside an FFmpeg ``subtitles=`` filter.

    FFmpeg's filter parser treats ``,``, ``:``, ``'``, ``[`` and ``]`` as
    special and needs Windows backslashes turned into forward slashes.
    """
    p = str(Path(path).resolve()).replace("\\", "/")
    replacements = {
        "\\": "\\\\",
        ":": "\\:",
        "'": "\\'",
        "[": "\\[",
        "]": "\\]",
        ",": "\\,",
    }
    for old, new in replacements.items():
        p = p.replace(old, new)
    return p


def build_video_filter(spec: RenderSpec) -> str:
    w, h = spec.width, spec.height
    filters = [
        # Fill the 9:16 frame, cropping the overflow. Keeps aspect ratio.
        f"scale={w}:{h}:force_original_aspect_ratio=increase",
        f"crop={w}:{h}",
        "setsar=1",
    ]
    if spec.subtitle_path:
        filters.append(f"subtitles='{escape_filter_path(spec.subtitle_path)}'")
    return ",".join(filters)


def build_audio_filter(spec: RenderSpec) -> str:
    # EBU R128 loudness normalization suitable for social platforms.
    return "loudnorm=I=-14:TP=-1.5:LRA=11"


def build_command(spec: RenderSpec, ffmpeg_bin: str = "ffmpeg") -> List[str]:
    cmd: List[str] = [
        ffmpeg_bin,
        "-hide_banner",
        "-y",
        "-ss",
        f"{spec.start_s:.3f}",
        "-i",
        spec.input_path,
        "-t",
        f"{duration(spec):.3f}",
        "-vf",
        build_video_filter(spec),
        "-af",
        build_audio_filter(spec),
        "-c:v",
        "libx264",
        "-preset",
        spec.preset,
        "-crf",
        str(spec.crf),
        "-pix_fmt",
        "yuv420p",
        "-r",
        str(spec.fps),
        "-c:a",
        "aac",
        "-b:a",
        spec.audio_bitrate,
        "-movflags",
        "+faststart",
        spec.output_path,
    ]
    return cmd


def render(spec: RenderSpec, ffmpeg_bin: str = "ffmpeg", timeout: int = 1800) -> Path:
    """Run FFmpeg and return the output path. Raises on failure."""
    if shutil.which(ffmpeg_bin) is None and not Path(ffmpeg_bin).exists():
        raise FileNotFoundError(
            f"FFmpeg binary not found: {ffmpeg_bin!r}. Install ffmpeg or set FFMPEG_BIN."
        )
    out = Path(spec.output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = build_command(spec, ffmpeg_bin=ffmpeg_bin)
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"FFmpeg failed (exit {proc.returncode}):\n{proc.stderr[-4000:]}"
        )
    if not out.exists() or out.stat().st_size == 0:
        raise RuntimeError(f"FFmpeg produced no output at {out}")
    return out


def probe_duration(path: str, ffprobe_bin: str = "ffprobe") -> float:
    """Return media duration in seconds using ffprobe."""
    cmd = [
        ffprobe_bin,
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "json",
        path,
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"ffprobe failed: {proc.stderr[-2000:]}")
    data = json.loads(proc.stdout or "{}")
    return float((data.get("format") or {}).get("duration") or 0.0)
