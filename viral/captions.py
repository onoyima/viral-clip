"""Subtitle/caption parsing and normalization.

Supports SRT and WebVTT. This is the "captions first" path from the plan: most
YouTube/podcast sources already ship subtitles, so paying to transcribe them
again is unnecessary.

All times are seconds (float). Text is stripped of markup and cue settings.
"""

from __future__ import annotations

import html
import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Iterable, List, Optional

_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")


@dataclass
class Segment:
    start: float
    end: float
    text: str

    @property
    def duration(self) -> float:
        return max(0.0, self.end - self.start)


def _parse_timestamp(value: str) -> float:
    value = value.strip()
    parts = value.split(":")
    if len(parts) == 3:
        hours, minutes, rest = parts
    elif len(parts) == 2:
        hours, minutes, rest = "0", parts[0], parts[1]
    else:
        raise ValueError(f"Invalid timestamp: {value!r}")
    seconds, _, millis = rest.replace(",", ".").partition(".")
    millis = (millis + "000")[:3]
    return int(hours) * 3600 + int(minutes) * 60 + int(seconds) + int(millis) / 1000


def _clean_text(text: str) -> str:
    text = _TAG_RE.sub("", text)
    text = html.unescape(text)
    return _WS_RE.sub(" ", text).strip()


def parse_subtitles(text: str) -> List[Segment]:
    """Parse SRT or WebVTT text into ordered segments."""
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    blocks = re.split(r"\n\s*\n", normalized.strip())
    segments: List[Segment] = []

    for block in blocks:
        lines = [line for line in block.split("\n") if line.strip()]
        if not lines:
            continue
        if lines[0].strip().upper().startswith("WEBVTT"):
            # Header block; may still contain a cue on later lines, so drop the
            # header line and continue.
            lines = lines[1:]
            if not lines:
                continue
        if lines[0].strip().upper().startswith("NOTE"):
            continue

        arrow_index = next((i for i, line in enumerate(lines) if "-->" in line), None)
        if arrow_index is None:
            continue

        timing = lines[arrow_index]
        left, right = timing.split("-->", 1)
        try:
            start = _parse_timestamp(left.strip().split()[0])
            end = _parse_timestamp(right.strip().split()[0])
        except (ValueError, IndexError):
            continue

        body = _clean_text(" ".join(lines[arrow_index + 1:]))
        if not body:
            continue
        segments.append(Segment(start=start, end=end, text=body))

    segments.sort(key=lambda seg: seg.start)
    return segments


def parse_subtitles_file(path: str | Path) -> List[Segment]:
    raw = Path(path).read_text(encoding="utf-8", errors="replace")
    return parse_subtitles(raw)


def to_srt(segments: Iterable[Segment]) -> str:
    def _ts(seconds: float) -> str:
        ms = int(round(seconds * 1000))
        hours, ms = divmod(ms, 3_600_000)
        minutes, ms = divmod(ms, 60_000)
        secs, ms = divmod(ms, 1000)
        return f"{hours:02d}:{minutes:02d}:{secs:02d},{ms:03d}"

    lines: List[str] = []
    for index, segment in enumerate(segments, start=1):
        lines.append(str(index))
        lines.append(f"{_ts(segment.start)} --> {_ts(segment.end)}")
        lines.append(segment.text)
        lines.append("")
    return "\n".join(lines)


def segments_to_json(segments: Iterable[Segment]) -> str:
    return json.dumps([asdict(seg) for seg in segments], ensure_ascii=False)


def segments_from_json(raw: str) -> List[Segment]:
    data: Any = json.loads(raw)
    return [
        Segment(start=float(item["start"]), end=float(item["end"]), text=str(item["text"]))
        for item in data
    ]


def write_segments_json(segments: Iterable[Segment], path: str | Path) -> Path:
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(segments_to_json(segments), encoding="utf-8")
    return out


def load_segments_file(path: str | Path) -> List[Segment]:
    return segments_from_json(Path(path).read_text(encoding="utf-8"))


def full_text(segments: Iterable[Segment]) -> str:
    return " ".join(seg.text for seg in segments).strip()


def find_sidecar_subtitle(media_path: str | Path) -> Optional[Path]:
    """Return a sibling ``.srt``/``.vtt`` for a local media file, if any."""
    media = Path(media_path)
    for ext in (".srt", ".vtt"):
        candidate = media.with_suffix(ext)
        if candidate.exists():
            return candidate
    return None
