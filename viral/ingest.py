"""Source ingestion.

Captions-first: fetch metadata and subtitles without downloading the whole
video. Media is only downloaded when explicitly requested (or for local files).

``yt-dlp`` is invoked as a subprocess. A ``runner`` can be injected for tests so
no network access or binary is required.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional, Sequence

from .captions import find_sidecar_subtitle

Runner = Callable[[Sequence[str], int], subprocess.CompletedProcess]
MEDIA_SUFFIXES = {".mp4", ".mkv", ".webm", ".mov", ".m4a", ".wav", ".mp3"}


def default_runner(cmd: Sequence[str], timeout: int = 1800) -> subprocess.CompletedProcess:
    return subprocess.run(
        list(cmd), capture_output=True, text=True, timeout=timeout, check=False
    )


def is_url(value: str) -> bool:
    return value.startswith(("http://", "https://"))


def guess_kind(value: str) -> str:
    lowered = value.lower()
    if "youtube.com" in lowered or "youtu.be" in lowered:
        return "youtube"
    if lowered.endswith((".mp3", ".wav", ".m4a")) or "podcast" in lowered:
        return "podcast"
    return "other"


def yt_dlp_available(yt_dlp_bin: str = "yt-dlp") -> bool:
    return shutil.which(yt_dlp_bin) is not None


@dataclass
class IngestResult:
    source: str
    kind: str
    title: Optional[str]
    duration_s: Optional[float]
    language: Optional[str]
    media_path: Optional[str]
    transcript_path: Optional[str]


def fetch_metadata(
    url: str,
    *,
    yt_dlp_bin: str = "yt-dlp",
    runner: Optional[Runner] = None,
) -> dict:
    runner = runner or default_runner
    proc = runner([yt_dlp_bin, "-J", "--no-playlist", "--no-warnings", url], 180)
    if proc.returncode != 0:
        raise RuntimeError(f"yt-dlp metadata failed: {(proc.stderr or '')[-2000:]}")
    data = json.loads(proc.stdout or "{}")
    if "entries" in data and data["entries"]:
        data = data["entries"][0]
    return {
        "id": data.get("id"),
        "title": data.get("title"),
        "duration": data.get("duration"),
        "language": data.get("language"),
        "webpage_url": data.get("webpage_url") or url,
    }


def _newest(directory: Path, before: set, suffixes: set) -> Optional[Path]:
    candidates = [
        path
        for path in directory.glob("*")
        if path.is_file() and path not in before and path.suffix.lower() in suffixes
    ]
    if not candidates:
        return None
    return max(candidates, key=lambda p: p.stat().st_mtime)


def download_captions(
    url: str,
    out_dir: str | Path,
    *,
    yt_dlp_bin: str = "yt-dlp",
    langs: Sequence[str] = ("en",),
    runner: Optional[Runner] = None,
) -> Optional[str]:
    """Download subtitles only (no media). Returns the caption file path."""
    runner = runner or default_runner
    directory = Path(out_dir)
    directory.mkdir(parents=True, exist_ok=True)
    before = set(directory.glob("*"))
    cmd = [
        yt_dlp_bin,
        "--skip-download",
        "--write-subs",
        "--write-auto-subs",
        "--sub-langs",
        ",".join(langs),
        "--sub-format",
        "srt/vtt/best",
        "--no-playlist",
        "--no-warnings",
        "-o",
        str(directory / "%(id)s.%(ext)s"),
        url,
    ]
    proc = runner(cmd, 1800)
    if proc.returncode != 0:
        # Missing captions is common and not fatal; fall through to media/ASR.
        return None
    found = _newest(directory, before, {".srt", ".vtt"})
    return str(found) if found else None


def download_media(
    url: str,
    out_dir: str | Path,
    *,
    yt_dlp_bin: str = "yt-dlp",
    max_height: int = 1080,
    runner: Optional[Runner] = None,
) -> Optional[str]:
    """Download video (or audio for podcasts). Returns the media path."""
    runner = runner or default_runner
    directory = Path(out_dir)
    directory.mkdir(parents=True, exist_ok=True)
    before = set(directory.glob("*"))
    fmt = f"bv*[height<={max_height}]+ba/b[height<={max_height}]/b"
    cmd = [
        yt_dlp_bin,
        "-f",
        fmt,
        "--merge-output-format",
        "mp4",
        "--no-playlist",
        "--no-warnings",
        "-o",
        str(directory / "%(id)s.%(ext)s"),
        url,
    ]
    proc = runner(cmd, 3600)
    if proc.returncode != 0:
        raise RuntimeError(f"yt-dlp download failed: {(proc.stderr or '')[-2000:]}")
    found = _newest(directory, before, MEDIA_SUFFIXES)
    return str(found) if found else None


def ingest_source(
    source: str,
    work_dir: str | Path,
    *,
    yt_dlp_bin: str = "yt-dlp",
    langs: Sequence[str] = ("en",),
    prefer_captions: bool = True,
    download_media_flag: bool = False,
    max_height: int = 1080,
    runner: Optional[Runner] = None,
) -> IngestResult:
    """Ingest a URL or local file. No media download unless requested."""
    work = Path(work_dir)
    work.mkdir(parents=True, exist_ok=True)

    # Local file: use it directly and look for a sidecar subtitle.
    local = Path(source)
    if not is_url(source):
        if not local.exists():
            raise FileNotFoundError(f"Source not found: {source}")
        sidecar = find_sidecar_subtitle(local)
        return IngestResult(
            source=str(local),
            kind=guess_kind(source),
            title=local.stem,
            duration_s=None,
            language=None,
            media_path=str(local) if local.suffix.lower() in MEDIA_SUFFIXES else None,
            transcript_path=str(sidecar) if sidecar else None,
        )

    metadata = fetch_metadata(source, yt_dlp_bin=yt_dlp_bin, runner=runner)
    transcript_path = None
    if prefer_captions:
        transcript_path = download_captions(
            source,
            work,
            yt_dlp_bin=yt_dlp_bin,
            langs=langs,
            runner=runner,
        )

    media_path = None
    if download_media_flag:
        media_path = download_media(
            source,
            work,
            yt_dlp_bin=yt_dlp_bin,
            max_height=max_height,
            runner=runner,
        )

    return IngestResult(
        source=metadata.get("webpage_url") or source,
        kind=guess_kind(source),
        title=metadata.get("title"),
        duration_s=float(metadata["duration"]) if metadata.get("duration") else None,
        language=metadata.get("language"),
        media_path=media_path,
        transcript_path=transcript_path,
    )
