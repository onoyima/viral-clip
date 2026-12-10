"""Local Whisper transcription with timestamps."""

import os
import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple
import json

import numpy as np
import torch
from loguru import logger

from src.utils.config import Config


class WhisperTranscriber:
    """Transcribes audio using local OpenAI Whisper model."""

    def __init__(self, config: Config):
        self.config = config
        self.model = None
        self._load_model()

    def _load_model(self):
        """Load Whisper model."""
        import whisper

        model_name = self.config.whisper_model
        device = self._get_device()

        logger.info(f"Loading Whisper model '{model_name}' on {device}...")

        try:
            self.model = whisper.load_model(model_name, device=device)
            logger.info(f"Model loaded successfully")
        except Exception as e:
            logger.error(f"Failed to load model: {e}")
            raise RuntimeError(f"Could not load Whisper model '{model_name}': {e}")

    def _get_device(self) -> str:
        """Determine compute device."""
        if self.config.device == "auto":
            return "cuda" if torch.cuda.is_available() else "cpu"
        return self.config.device

    def transcribe(self, audio_path: str) -> Dict:
        """Transcribe audio file.

        Returns:
            Dict with segments (start, end, text) and full text
        """
        logger.info(f"Transcribing: {audio_path}")

        if not Path(audio_path).exists():
            raise FileNotFoundError(f"Audio file not found: {audio_path}")

        # Set decode options
        decode_options = {
            "task": "transcribe",
            "verbose": False,
            "fp16": torch.cuda.is_available(),
        }

        if self.config.language != "auto":
            decode_options["language"] = self.config.language

        try:
            result = self.model.transcribe(audio_path, **decode_options)
        except Exception as e:
            logger.error(f"Transcription failed: {e}")
            raise RuntimeError(f"Transcription failed: {e}")

        # Process segments
        segments = []
        for segment in result["segments"]:
            segments.append({
                "id": segment["id"],
                "start": segment["start"],
                "end": segment["end"],
                "text": segment["text"].strip(),
                "words": segment.get("words", []),
            })

        transcription = {
            "text": result["text"],
            "segments": segments,
            "language": result.get("language", "unknown"),
            "duration": segments[-1]["end"] if segments else 0,
        }

        logger.info(f"Transcription complete: {len(segments)} segments, "
                   f"{transcription['duration']:.1f}s")

        return transcription

    def extract_segment(self, transcription: Dict, start: float, end: float) -> Dict:
        """Extract transcription segment within time range."""
        segments = []
        for seg in transcription["segments"]:
            # Check overlap
            if seg["end"] >= start and seg["start"] <= end:
                segments.append(seg)

        # Adjust timestamps relative to clip start
        adjusted_segments = []
        for seg in segments:
            adjusted_segments.append({
                "id": seg["id"],
                "start": max(0, seg["start"] - start),
                "end": min(end - start, seg["end"] - start),
                "text": seg["text"],
            })

        full_text = " ".join(s["text"] for s in adjusted_segments)

        return {
            "text": full_text,
            "segments": adjusted_segments,
            "duration": end - start,
        }

    def generate_srt(self, transcription: Dict, output_path: str) -> str:
        """Generate SRT file from transcription.

        Returns:
            Path to generated SRT file
        """
        srt_content = []

        for i, segment in enumerate(transcription["segments"], 1):
            start_time = self._format_time(segment["start"])
            end_time = self._format_time(segment["end"])

            srt_content.append(f"{i}")
            srt_content.append(f"{start_time} --> {end_time}")
            srt_content.append(segment["text"])
            srt_content.append("")

        srt_text = "\n".join(srt_content)

        with open(output_path, "w", encoding="utf-8") as f:
            f.write(srt_text)

        logger.info(f"SRT file generated: {output_path}")
        return output_path

    def _format_time(self, seconds: float) -> str:
        """Format seconds to SRT time format (HH:MM:SS,mmm)."""
        hours = int(seconds // 3600)
        minutes = int((seconds % 3600) // 60)
        secs = int(seconds % 60)
        millis = int((seconds % 1) * 1000)
        return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"
