"""Tests for clip detector."""

import unittest
from src.clippers.clip_detector import ClipDetector, ClipCandidate
from src.utils.config import Config


class TestClipDetector(unittest.TestCase):
    def setUp(self):
        self.config = Config()
        self.detector = ClipDetector(self.config)

    def test_score_clip_keywords(self):
        candidate = ClipCandidate(
            start=0, end=30, score=0, reasons=[],
            text="This is absolutely amazing and incredible! Secret revealed!"
        )
        segments = [{"start": 0, "end": 30, "text": candidate.text}]
        video_info = {"duration": 120}

        score, reasons = self.detector._score_clip(candidate, segments, video_info)
        self.assertGreater(score, 0)


if __name__ == "__main__":
    unittest.main()
