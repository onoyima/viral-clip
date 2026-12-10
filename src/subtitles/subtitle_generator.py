"""Subtitle generation and burning with FFmpeg."""

import os
import re
import subprocess
import random
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from loguru import logger

from src.utils.config import Config


class SubtitleGenerator:
    """Generates and burns subtitles into video clips."""

    # Style configurations for different caption styles
    STYLES = {
        "modern": {
            "font": "Arial",
            "fontsize": 18,
            "primary_color": "&H00FFFFFF",  # White
            "outline_color": "&H00000000",  # Black
            "back_color": "&H00000000",
            "outline": 1,
            "shadow": 0.5,
            "alignment": 2,  # Bottom center
            "margin_v": 150,
        },
        "minimal": {
            "font": "Helvetica",
            "fontsize": 14,
            "primary_color": "&H00FFFFFF",
            "outline_color": "&H00000000",
            "back_color": "&H00000000",
            "outline": 0.5,
            "shadow": 0,
            "alignment": 2,
            "margin_v": 180,
        },
        "bold": {
            "font": "Impact",
            "fontsize": 22,
            "primary_color": "&H00FFFFFF",
            "outline_color": "&H00000000",
            "back_color": "&H00000000",
            "outline": 1.5,
            "shadow": 1,
            "alignment": 2,
            "margin_v": 120,
        },
        "tiktok": {
            "font": "Arial Black",
            "fontsize": 18,
            "primary_color": "&H00FFFFFF",
            "outline_color": "&H00000000",
            "back_color": "&H00000000",
            "outline": 1,
            "shadow": 1,
            "alignment": 2,
            "margin_v": 140,
        }
    }

    # Viral hashtag pools by category
    HASHTAG_POOLS = {
        "general": [
            "#viral", "#trending", "#fyp", "#foryou", "#foryoupage",
            "#viralvideo", "#trend", "#explore", "#explorepage", "#reels",
        ],
        "motivation": [
            "#motivation", "#inspiration", "#mindset", "#success", "#goals",
            "#hustle", "#grind", "#nevergiveup", "#dreambig", "#believe",
        ],
        "funny": [
            "#funny", "#comedy", "#lol", "#humor", "#meme",
            "#funnyvideos", "#laugh", "#jokes", "#hilarious", "#entertainment",
        ],
        "education": [
            "#learn", "#education", "#facts", "#didyouknow", "#knowledge",
            "#science", "#history", "#interesting", "#mindblown", "#wow",
        ],
        "tech": [
            "#tech", "#technology", "#ai", "#coding", "#programming",
            "#developer", "#software", "#innovation", "#future", "#digital",
        ],
    }

    def __init__(self, config: Config):
        self.config = config
        self.style = self.STYLES.get(config.caption_style, self.STYLES["modern"])

    def generate_srt(self, transcription: Dict, output_path: str) -> str:
        """Generate SRT file from transcription segments.

        Returns:
            Path to generated SRT file
        """
        srt_lines = []

        for i, segment in enumerate(transcription.get("segments", []), 1):
            start_time = self._format_srt_time(segment["start"])
            end_time = self._format_srt_time(segment["end"])
            text = segment["text"].strip()

            # Break long lines for readability
            text = self._break_lines(text, max_chars=32)

            srt_lines.extend([
                str(i),
                f"{start_time} --> {end_time}",
                text,
                ""
            ])

        srt_content = "\n".join(srt_lines)

        with open(output_path, "w", encoding="utf-8") as f:
            f.write(srt_content)

        logger.info(f"SRT generated: {output_path} ({len(transcription.get('segments', []))} segments)")
        return output_path

    def _format_srt_time(self, seconds: float) -> str:
        """Format seconds to SRT time format."""
        hours = int(seconds // 3600)
        minutes = int((seconds % 3600) // 60)
        secs = int(seconds % 60)
        millis = int((seconds % 1) * 1000)
        return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"

    def _break_lines(self, text: str, max_chars: int = 32) -> str:
        """Break text into multiple lines for better readability."""
        words = text.split()
        lines = []
        current_line = []
        current_length = 0

        for word in words:
            if current_length + len(word) + 1 <= max_chars:
                current_line.append(word)
                current_length += len(word) + 1
            else:
                if current_line:
                    lines.append(" ".join(current_line))
                current_line = [word]
                current_length = len(word)

        if current_line:
            lines.append(" ".join(current_line))

        return "\n".join(lines)

    def burn_subtitles(self, video_path: str, srt_path: str, 
                       output_path: Path) -> str:
        """Burn subtitles into video using FFmpeg.

        Uses the subtitles filter with ASS styling for best quality.

        Returns:
            Path to video with burned subtitles
        """
        logger.info(f"Burning subtitles into video...")

        # Convert SRT to ASS for better styling control
        ass_path = self._srt_to_ass(srt_path)

        # On Windows, FFmpeg's -vf ass= filter strips backslashes.
        # Convert to forward slashes to avoid path corruption.
        ass_path_ffmpeg = ass_path.replace("\\", "/")

        # Build FFmpeg command with ASS filter
        args = [
            "ffmpeg",
            "-y",
            "-i", video_path,
            "-vf", f"ass={ass_path_ffmpeg}",
            "-c:v", "libx264",
            "-preset", "fast",
            "-crf", "23",
            "-c:a", "copy",  # Copy audio without re-encoding
            "-movflags", "+faststart",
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
            logger.info(f"Subtitles burned: {output_path}")

            # Clean up ASS file
            if Path(ass_path).exists():
                os.remove(ass_path)

            return str(output_path)
        except subprocess.CalledProcessError as e:
            logger.error(f"Subtitle burning failed: {e.stderr}")
            # Fallback: return original video without subtitles
            logger.warning("Returning video without subtitles")
            return video_path

    def _srt_to_ass(self, srt_path: str) -> str:
        """Convert SRT to ASS with custom styling."""
        ass_path = srt_path.replace(".srt", ".ass")

        # Generate ASS header with style
        ass_header = f"""[Script Info]
Title: Viral Clip Subtitles
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
ScaledBorderAndShadow: yes
PlayDepth: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{self.style['font']},{self.style['fontsize']},{self.style['primary_color']},{self.style['primary_color']},{self.style['outline_color']},{self.style['back_color']},0,0,0,0,100,100,0,0,1,{self.style['outline']},{self.style['shadow']},{self.style['alignment']},10,10,{self.style['margin_v']},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

        # Read SRT and convert to ASS events
        with open(srt_path, "r", encoding="utf-8") as f:
            srt_content = f.read()

        ass_events = []
        blocks = srt_content.strip().split("\n\n")

        for block in blocks:
            lines = block.strip().split("\n")
            if len(lines) >= 3:
                time_line = lines[1]
                text = "\\N".join(lines[2:])  # Join multi-line with ASS newline

                # Parse time
                start_str, end_str = time_line.split(" --> ")
                start_ass = self._srt_time_to_ass(start_str)
                end_ass = self._srt_time_to_ass(end_str)

                # Escape ASS special characters
                text = text.replace("{", "\\{").replace("}", "\\}")

                ass_events.append(
                    f"Dialogue: 0,{start_ass},{end_ass},Default,,0,0,0,,{text}"
                )

        # Write ASS file
        with open(ass_path, "w", encoding="utf-8") as f:
            f.write(ass_header)
            f.write("\n".join(ass_events))

        return ass_path

    def _srt_time_to_ass(self, srt_time: str) -> str:
        """Convert SRT time format to ASS time format."""
        # SRT: HH:MM:SS,mmm
        # ASS: H:MM:SS.mm
        parts = srt_time.replace(",", ".").split(":")
        hours = int(parts[0])
        minutes = int(parts[1])
        seconds = float(parts[2])
        return f"{hours}:{minutes:02d}:{seconds:05.2f}"

    def generate_metadata(self, transcription: Dict, 
                         video_info: Dict) -> Tuple[str, str, List[str]]:
        """Generate title, caption, and hashtags for a clip.

        Returns:
            Tuple of (title, caption, hashtags)
        """
        text = transcription.get("text", "")
        full_title = video_info.get("title", "")

        # Generate title from first sentence or clip text
        title = self._generate_title(text, full_title)

        # Generate caption
        caption = self._generate_caption(text, video_info)

        # Generate hashtags
        hashtags = self._generate_hashtags(text, video_info)

        return title, caption, hashtags

    def _generate_title(self, clip_text: str, video_title: str) -> str:
        """Generate a catchy title for the clip."""
        # Use first sentence or first 50 chars
        sentences = re.split(r'[.!?]+', clip_text)
        first_sentence = sentences[0].strip() if sentences else clip_text

        if len(first_sentence) > 60:
            first_sentence = first_sentence[:57] + "..."

        # If too short, use video title
        if len(first_sentence) < 10 and video_title:
            return video_title[:60]

        return first_sentence or "Viral Clip"

    def _generate_caption(self, clip_text: str, video_info: Dict) -> str:
        """Generate engaging caption."""
        lines = []

        # Hook line
        hooks = [
            "This is wild 🔥",
            "You need to see this 👀",
            "Mind = blown 🤯",
            "This changed everything for me",
            "Wait for it...",
            "POV: You just learned something new",
            "The truth about this will shock you",
        ]
        lines.append(random.choice(hooks))
        lines.append("")

        # Summary of clip
        sentences = re.split(r'[.!?]+', clip_text)
        if len(sentences) > 2:
            summary = " ".join(s.strip() for s in sentences[:2] if s.strip())
            if summary:
                lines.append(summary[:200])
                lines.append("")

        # CTA
        ctas = [
            "Follow for more! ✅",
            "Save this for later 📌",
            "Tag someone who needs to see this 👇",
            "Double tap if you agree ❤️",
            "Which part hit different? 🤔",
        ]
        lines.append(random.choice(ctas))

        return "\n".join(lines)

    def _generate_hashtags(self, clip_text: str, video_info: Dict) -> List[str]:
        """Generate relevant hashtags."""
        hashtags = []
        text_lower = clip_text.lower()

        # Detect category
        category = "general"
        category_keywords = {
            "motivation": ["motivation", "inspire", "success", "goal", "dream", "hustle"],
            "funny": ["funny", "laugh", "joke", "hilarious", "comedy", "lol"],
            "education": ["learn", "fact", "science", "history", "knowledge", "did you know"],
            "tech": ["tech", "code", "ai", "software", "app", "digital"],
        }

        for cat, keywords in category_keywords.items():
            if any(kw in text_lower for kw in keywords):
                category = cat
                break

        # Add category hashtags
        hashtags.extend(self.HASHTAG_POOLS.get(category, self.HASHTAG_POOLS["general"])[:5])

        # Add general viral hashtags
        hashtags.extend(random.sample(self.HASHTAG_POOLS["general"], 3))

        # Add platform-specific
        hashtags.extend(["#shorts", "#reels", "#tiktok"])

        # Remove duplicates while preserving order
        seen = set()
        unique = []
        for h in hashtags:
            if h.lower() not in seen:
                seen.add(h.lower())
                unique.append(h)

        return unique[:15]  # Limit to 15 hashtags
