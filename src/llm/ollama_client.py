"""Ollama local LLM client for clip scoring and caption generation."""

import json
import urllib.request
from typing import Optional, Dict, List

from loguru import logger

from src.utils.config import Config


class OllamaClient:
    """Client for local Ollama LLM."""

    def __init__(self, config: Config):
        self.config = config
        self.base_url = config.ollama_url
        self.model = config.ollama_model

    def is_available(self) -> bool:
        """Check if Ollama is running."""
        try:
            req = urllib.request.Request(
                f"{self.base_url}/api/tags",
                method="GET"
            )
            with urllib.request.urlopen(req, timeout=2) as response:
                return response.status == 200
        except Exception:
            return False

    def generate(self, prompt: str, temperature: float = 0.7,
                 max_tokens: int = 500) -> Optional[str]:
        """Generate text using Ollama."""
        try:
            data = json.dumps({
                "model": self.model,
                "prompt": prompt,
                "stream": False,
                "options": {
                    "temperature": temperature,
                    "num_predict": max_tokens
                }
            }).encode()

            req = urllib.request.Request(
                f"{self.base_url}/api/generate",
                data=data,
                headers={"Content-Type": "application/json"},
                method="POST"
            )

            with urllib.request.urlopen(req, timeout=60) as response:
                result = json.loads(response.read().decode())
                return result.get("response", "").strip()
        except Exception as e:
            logger.error(f"Ollama generation failed: {e}")
            return None

    def score_clip(self, clip_text: str, duration: float) -> Optional[float]:
        """Score clip viral potential using LLM."""
        prompt = f"""Rate this video clip from 0-100 for viral potential on TikTok/Instagram Reels.

Clip text: "{clip_text}"
Duration: {duration:.1f} seconds

Rate based on:
- Hook strength (first 3 seconds)
- Emotional impact
- Shareability
- Curiosity gap
- Entertainment value

Respond with ONLY a number between 0 and 100. No explanation."""

        response = self.generate(prompt, temperature=0.3, max_tokens=10)

        if response:
            import re
            numbers = re.findall(r"\b\d+(?:\.\d+)?\b", response)
            if numbers:
                return float(numbers[0])

        return None

    def generate_caption(self, clip_text: str, video_title: str) -> Optional[str]:
        """Generate engaging caption using LLM."""
        prompt = f"""Write an engaging social media caption for this video clip.

Video title: {video_title}
Clip content: {clip_text[:500]}

Requirements:
- Hook in first line
- Emoji usage
- Call to action
- Keep under 150 words
- Include relevant hashtags

Caption:"""

        return self.generate(prompt, temperature=0.8, max_tokens=300)
