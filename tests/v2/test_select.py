import unittest

from viral.captions import Segment
from viral.select import (
    Candidate,
    generate_candidates,
    rank_candidates,
    score_candidate,
    select_candidates,
    sentence_boundaries,
)


def punctuated(n=20, step=3.0):
    return [
        Segment(i * step, (i + 1) * step, "this is a sentence.")
        for i in range(n)
    ]


def unpunctuated(n=400, step=3.0):
    return [
        Segment(i * step, (i + 1) * step, "and then he said something")
        for i in range(n)
    ]


class TestBoundaries(unittest.TestCase):
    def test_sentence_boundaries(self):
        segments = punctuated(5)
        boundaries = sentence_boundaries(segments)
        self.assertEqual(boundaries[0], 0.0)
        self.assertEqual(boundaries[-1], segments[-1].end)


class TestCandidates(unittest.TestCase):
    def test_punctuated_generates_candidates_in_range(self):
        candidates = generate_candidates(punctuated(), min_s=15, max_s=60)
        self.assertTrue(candidates)
        for c in candidates:
            self.assertGreaterEqual(c.duration, 15)
            self.assertLessEqual(c.duration, 60)

    def test_unpunctuated_falls_back_to_windows(self):
        # This is the legacy zero-candidate failure mode.
        candidates = generate_candidates(unpunctuated(), min_s=15, max_s=60)
        self.assertGreater(len(candidates), 0)
        self.assertTrue(any(c.duration >= 15 for c in candidates))

    def test_empty(self):
        self.assertEqual(generate_candidates([]), [])


class TestScoring(unittest.TestCase):
    def test_question_and_number_score_higher(self):
        boring = Candidate(0, 30, "we did some things and it was fine")
        hooky = Candidate(0, 30, "why do 3 out of 4 people fail this?")
        self.assertGreater(score_candidate(hooky), score_candidate(boring))

    def test_rank_orders_desc(self):
        candidates = [
            Candidate(0, 30, "we did some things and it was fine"),
            Candidate(30, 60, "what is the biggest mistake? here is the truth"),
        ]
        ranked = rank_candidates(candidates)
        self.assertGreaterEqual(ranked[0].score, ranked[1].score)

    def test_select_respects_limit(self):
        chosen = select_candidates(punctuated(40), limit=3)
        self.assertEqual(len(chosen), 3)


if __name__ == "__main__":
    unittest.main()
