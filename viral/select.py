"""Candidate generation and cheap scoring.

This module implements the "cheap signals first" half of the selection design.
No audio/visual analysis yet; it uses transcript structure and light lexical
heuristics. The key fix over the legacy code is the **fixed-window fallback**:
if Whisper/captions return no sentence-ending punctuation, we still produce
candidates instead of zero.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Iterable, List, Optional, Sequence

from .captions import Segment

_SENTENCE_END = (".", "!", "?", "…")
_WORD_RE = re.compile(r"[a-z0-9']+")

HOOK_WORDS = {
    "how", "why", "what", "when", "nobody", "everyone", "never", "always",
    "stop", "warning", "mistake", "secret", "truth", "actually", "literally",
    "biggest", "worst", "best", "fastest", "proven", "here's", "heres",
}

CURIOSITY_WORDS = {
    "secret", "hidden", "nobody", "truth", "mistake", "trick", "hack",
    "surprising", "shocking", "unexpected", "actually", "but", "however",
    "because", "reason", "discovered", "changed",
}


@dataclass
class Candidate:
    start_s: float
    end_s: float
    text: str
    score: float = 0.0
    features: dict = field(default_factory=dict)

    @property
    def duration(self) -> float:
        return max(0.0, self.end_s - self.start_s)


def sentence_boundaries(segments: Sequence[Segment]) -> List[float]:
    if not segments:
        return []
    boundaries = [segments[0].start]
    for segment in segments:
        if segment.text.strip().endswith(_SENTENCE_END):
            boundaries.append(segment.end)
    boundaries.append(segments[-1].end)
    # Deduplicate while preserving order, then sort.
    return sorted(set(boundaries))


def text_between(segments: Sequence[Segment], start: float, end: float) -> str:
    parts = [
        seg.text
        for seg in segments
        if seg.end > start and seg.start < end
    ]
    return " ".join(parts).strip()


def _fixed_windows(
    segments: Sequence[Segment],
    min_s: float,
    default_s: float,
    overlap_s: float,
) -> List[Candidate]:
    if not segments:
        return []
    total_start = segments[0].start
    total_end = segments[-1].end
    step = max(1.0, default_s - overlap_s)
    candidates: List[Candidate] = []
    cursor = total_start
    while cursor + min_s <= total_end:
        end = min(cursor + default_s, total_end)
        candidates.append(
            Candidate(
                start_s=cursor,
                end_s=end,
                text=text_between(segments, cursor, end),
            )
        )
        cursor += step
    return candidates


def generate_candidates(
    segments: Sequence[Segment],
    *,
    min_s: float = 15.0,
    max_s: float = 60.0,
    default_s: float = 35.0,
    overlap_s: float = 5.0,
) -> List[Candidate]:
    """Generate 15-60s candidates aligned to sentence boundaries.

    Falls back to fixed windows when there is too little punctuation to form a
    candidate (the legacy failure mode on long unpunctuated transcripts).
    """
    if not segments:
        return []

    boundaries = sentence_boundaries(segments)
    candidates: List[Candidate] = []
    for i, start in enumerate(boundaries):
        for end in boundaries[i + 1:]:
            duration = end - start
            if duration < min_s:
                continue
            if duration > max_s:
                break
            candidates.append(
                Candidate(
                    start_s=start,
                    end_s=end,
                    text=text_between(segments, start, end),
                )
            )

    if not candidates:
        candidates = _fixed_windows(segments, min_s, default_s, overlap_s)

    return candidates


def score_candidate(candidate: Candidate) -> float:
    """Assign a cheap 0..~6 score from transcript signals."""
    text = candidate.text.lower()
    first = text[:160]
    words = _WORD_RE.findall(text)
    duration = max(1.0, candidate.duration)
    words_per_second = len(words) / duration

    score = 0.0
    features = {
        "words": len(words),
        "words_per_second": round(words_per_second, 2),
        "duration": round(duration, 2),
    }

    if "?" in first:
        score += 1.2
    if "!" in first:
        score += 0.5
    if re.search(r"\b\d+\b", first):
        score += 0.8
    if first.rstrip().endswith(_SENTENCE_END):
        score += 0.2

    hook_hits = sum(1 for word in HOOK_WORDS if word in first)
    curiosity_hits = sum(1 for word in CURIOSITY_WORDS if word in text)
    score += min(1.5, 0.3 * hook_hits)
    score += min(1.2, 0.2 * curiosity_hits)

    # Prefer conversational but not frantic pacing.
    if 2.0 <= words_per_second <= 4.5:
        score += 0.5
    if 25 <= duration <= 45:
        score += 0.5

    features["hook_hits"] = hook_hits
    features["curiosity_hits"] = curiosity_hits

    candidate.score = round(score, 3)
    candidate.features = features
    return candidate.score


def rank_candidates(
    candidates: Iterable[Candidate],
    *,
    limit: Optional[int] = None,
) -> List[Candidate]:
    scored = list(candidates)
    for candidate in scored:
        score_candidate(candidate)
    scored.sort(key=lambda c: (c.score, c.duration), reverse=True)
    if limit is not None:
        return scored[:limit]
    return scored


def select_candidates(
    segments: Sequence[Segment],
    *,
    limit: int = 6,
    min_s: float = 15.0,
    max_s: float = 60.0,
    default_s: float = 35.0,
) -> List[Candidate]:
    return rank_candidates(
        generate_candidates(
            segments, min_s=min_s, max_s=max_s, default_s=default_s
        ),
        limit=limit,
    )
