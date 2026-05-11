"""Viral clip detection using rule-based and LLM scoring."""

import re
import json
import urllib.request
from typing import Dict, List, Tuple, Optional
from dataclasses import dataclass

from loguru import logger

from src.utils.config import Config


@dataclass
class ClipCandidate:
    """A candidate clip with scoring information."""
    start: float
    end: float
    score: float
    reasons: List[str]
    text: str


class ClipDetector:
    """Detects viral-worthy clips from transcription."""

    # Keywords that indicate engaging content
    ENGAGING_KEYWORDS = [
        # Emotional triggers
        "amazing", "incredible", "unbelievable", "shocking", "surprising",
        "wow", "omg", "insane", "crazy", "wild", "mind-blowing",
        "heartbreaking", "inspiring", "motivational", "powerful",
        "hilarious", "funny", "joke", "laugh", "lol",

        # Curiosity triggers
        "secret", "hidden", "truth", "revealed", "exposed",
        "never", "always", "everyone", "nobody", "everything",
        "mystery", "unknown", "discover", "find out", "learn",

        # Action triggers
        "watch", "look", "see", "check", "must", "need",
        "urgent", "breaking", "news", "update", "alert",

        # Value triggers
        "free", "best", "top", "worst", "ultimate", "perfect",
        "hack", "tip", "trick", "guide", "tutorial", "how to",

        # Controversy
        "controversial", "debate", "argument", "fight", "drama",
        "scandal", "lie", "fake", "real", "truth",

        # Numbers (listicles)
        "number", "reason", "way", "thing", "fact", "myth",
    ]

    # Sentence intensity indicators
    INTENSE_PUNCTUATION = ["!", "?", "..."]

    def __init__(self, config: Config):
        self.config = config
        self.llm_available = self._check_llm()

    def _check_llm(self) -> bool:
        """Check if Ollama is available."""
        if not self.config.use_llm:
            return False

        try:
            req = urllib.request.Request(
                f"{self.config.ollama_url}/api/tags",
                method="GET"
            )
            with urllib.request.urlopen(req, timeout=2) as response:
                return response.status == 200
        except Exception:
            logger.warning("Ollama not available, using rule-based scoring only")
            return False

    def detect_clips(self, transcription: Dict, video_info: Dict) -> List[Dict]:
        """Detect viral clips from transcription.

        Returns:
            List of clip dicts with start, end, score
        """
        segments = transcription["segments"]
        duration = video_info.get("duration", 0)

        if not segments:
            logger.warning("No segments found in transcription")
            return []

        logger.info(f"Analyzing {len(segments)} segments for viral clips...")

        # Generate candidate clips using sliding window
        candidates = self._generate_candidates(segments, duration)

        # Score candidates
        scored_candidates = []
        for candidate in candidates:
            score, reasons = self._score_clip(candidate, segments, video_info)
            candidate.score = score
            candidate.reasons = reasons
            scored_candidates.append(candidate)

        # Optional: LLM scoring
        if self.llm_available and self.config.use_llm:
            scored_candidates = self._llm_score_clips(scored_candidates)

        # Sort by score and select top clips
        scored_candidates.sort(key=lambda x: x.score, reverse=True)

        # Deduplicate overlapping clips
        final_clips = self._deduplicate_clips(scored_candidates)

        # Limit to requested number
        final_clips = final_clips[:self.config.num_clips]

        logger.info(f"Selected {len(final_clips)} clips")
        for i, clip in enumerate(final_clips, 1):
            logger.info(f"  Clip {i}: {clip['start']:.1f}s - {clip['end']:.1f}s "
                       f"(score: {clip['score']:.2f})")

        return final_clips

    def _generate_candidates(self, segments: List[Dict], duration: float) -> List[ClipCandidate]:
        """Generate candidate clips using sliding windows."""
        candidates = []

        target_duration = self.config.clip_duration
        min_duration = self.config.min_duration
        max_duration = self.config.max_duration

        # Use sentence boundaries for natural cuts
        sentence_boundaries = self._find_sentence_boundaries(segments)

        for i, start_boundary in enumerate(sentence_boundaries):
            # Try different durations
            for end_boundary in sentence_boundaries[i+1:]:
                clip_duration = end_boundary - start_boundary

                if clip_duration < min_duration:
                    continue
                if clip_duration > max_duration:
                    break

                # Get text for this clip
                clip_text = self._get_clip_text(segments, start_boundary, end_boundary)

                candidates.append(ClipCandidate(
                    start=start_boundary,
                    end=end_boundary,
                    score=0.0,
                    reasons=[],
                    text=clip_text
                ))

        logger.info(f"Generated {len(candidates)} candidate clips")
        return candidates

    def _find_sentence_boundaries(self, segments: List[Dict]) -> List[float]:
        """Find natural sentence boundaries from segments."""
        boundaries = [0.0]  # Start of video

        for seg in segments:
            text = seg["text"].strip()
            # Check if segment ends with sentence terminator
            if text.endswith((".", "!", "?", "...")):
                boundaries.append(seg["end"])

        # Ensure we have the end boundary
        if segments:
            last_end = segments[-1]["end"]
            if boundaries[-1] != last_end:
                boundaries.append(last_end)

        return sorted(set(boundaries))

    def _get_clip_text(self, segments: List[Dict], start: float, end: float) -> str:
        """Get concatenated text for a time range."""
        texts = []
        for seg in segments:
            if seg["start"] >= start and seg["end"] <= end:
                texts.append(seg["text"].strip())
        return " ".join(texts)

    def _score_clip(self, candidate: ClipCandidate, segments: List[Dict], 
                    video_info: Dict) -> Tuple[float, List[str]]:
        """Score a clip candidate using rule-based heuristics."""
        score = 0.0
        reasons = []
        text = candidate.text.lower()
        duration = candidate.end - candidate.start

        # 1. Keyword scoring
        keyword_score = 0
        matched_keywords = []
        for keyword in self.ENGAGING_KEYWORDS:
            if keyword in text:
                keyword_score += 1
                matched_keywords.append(keyword)

        if keyword_score > 0:
            score += min(keyword_score * 2, 15)
            reasons.append(f"Keywords: {', '.join(matched_keywords[:3])}")

        # 2. Punctuation intensity
        intense_count = sum(text.count(p) for p in self.INTENSE_PUNCTUATION)
        if intense_count > 0:
            score += min(intense_count * 1.5, 10)
            reasons.append(f"High intensity punctuation ({intense_count})")

        # 3. Duration optimization (prefer 30-45s)
        optimal_duration = 35
        duration_diff = abs(duration - optimal_duration)
        duration_score = max(0, 10 - duration_diff * 0.5)
        score += duration_score
        if duration_score > 5:
            reasons.append(f"Optimal duration ({duration:.1f}s)")

        # 4. Text density (words per second)
        word_count = len(text.split())
        wps = word_count / duration if duration > 0 else 0
        if 2.0 <= wps <= 4.0:
            score += 5
            reasons.append(f"Good speaking pace ({wps:.1f} wps)")

        # 5. Question hooks
        question_count = text.count("?")
        if question_count > 0:
            score += question_count * 3
            reasons.append(f"Questions hook ({question_count})")

        # 6. Numbers (listicles, stats)
        number_pattern = r"\b\d+\b"
        numbers = re.findall(number_pattern, text)
        if numbers:
            score += min(len(numbers) * 2, 8)
            reasons.append(f"Contains numbers ({len(numbers)})")

        # 7. First sentence hook
        first_sentence = text.split(".")[0] if "." in text else text
        if any(kw in first_sentence for kw in ["you", "watch", "look", "this", "here"]):
            score += 5
            reasons.append("Strong opening hook")

        # 8. Emotional words
        emotional_words = ["love", "hate", "angry", "happy", "sad", "excited", 
                          "scared", "worried", "hope", "dream", "fear"]
        emotional_count = sum(1 for word in emotional_words if word in text)
        if emotional_count > 0:
            score += emotional_count * 2
            reasons.append(f"Emotional language ({emotional_count})")

        # 9. Call to action
        cta_phrases = ["follow", "subscribe", "like", "comment", "share", 
                      "check out", "link in", "swipe up", "tap"]
        cta_count = sum(1 for phrase in cta_phrases if phrase in text)
        if cta_count > 0:
            score += cta_count * 1.5
            reasons.append(f"Call to action ({cta_count})")

        # Normalize score to 0-100
        score = min(score, 100)

        return score, reasons

    def _llm_score_clips(self, candidates: List[ClipCandidate]) -> List[ClipCandidate]:
        """Use local LLM to score clips."""
        logger.info("Using LLM for clip scoring...")

        for candidate in candidates[:20]:  # Score top 20 to save time
            try:
                prompt = f"""Rate this video clip from 0-100 for viral potential on TikTok/Instagram.

Clip text: "{candidate.text}"
Duration: {candidate.end - candidate.start:.1f} seconds

Consider: hook strength, emotional impact, shareability, curiosity gap.
Respond with ONLY a number between 0 and 100."""

                score = self._query_ollama(prompt)
                if score is not None:
                    # Combine rule-based and LLM scores (weighted average)
                    candidate.score = candidate.score * 0.6 + score * 0.4
                    candidate.reasons.append(f"LLM score: {score:.1f}")
            except Exception as e:
                logger.warning(f"LLM scoring failed for clip: {e}")

        return candidates

    def _query_ollama(self, prompt: str) -> Optional[float]:
        """Query Ollama for scoring."""
        try:
            data = json.dumps({
                "model": self.config.ollama_model,
                "prompt": prompt,
                "stream": False,
                "options": {"temperature": 0.3}
            }).encode()

            req = urllib.request.Request(
                f"{self.config.ollama_url}/api/generate",
                data=data,
                headers={"Content-Type": "application/json"},
                method="POST"
            )

            with urllib.request.urlopen(req, timeout=30) as response:
                result = json.loads(response.read().decode())
                text = result.get("response", "").strip()

                # Extract number from response
                numbers = re.findall(r"\b\d+(?:\.\d+)?\b", text)
                if numbers:
                    return float(numbers[0])
        except Exception as e:
            logger.debug(f"Ollama query failed: {e}")

        return None

    def _deduplicate_clips(self, candidates: List[ClipCandidate], 
                          overlap_threshold: float = 0.5) -> List[Dict]:
        """Remove overlapping clips, keeping highest scored."""
        final = []

        for candidate in candidates:
            # Check overlap with already selected clips
            overlapping = False
            for selected in final:
                overlap_start = max(candidate.start, selected["start"])
                overlap_end = min(candidate.end, selected["end"])
                overlap_duration = max(0, overlap_end - overlap_start)

                candidate_duration = candidate.end - candidate.start
                selected_duration = selected["end"] - selected["start"]

                if overlap_duration > overlap_threshold * min(candidate_duration, selected_duration):
                    overlapping = True
                    break

            if not overlapping:
                final.append({
                    "start": candidate.start,
                    "end": candidate.end,
                    "score": candidate.score,
                    "reasons": candidate.reasons,
                    "text": candidate.text,
                })

        return final
