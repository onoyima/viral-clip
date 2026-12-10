import unittest

from viral.captions import (
    Segment,
    load_segments_file,
    parse_subtitles,
    segments_from_json,
    segments_to_json,
    to_srt,
    write_segments_json,
)

SRT = """1
00:00:01,000 --> 00:00:04,500
Hello <b>world</b>

2
00:00:04,500 --> 00:00:08,000
This is a second line.
"""

VTT = """WEBVTT

NOTE this is a comment

cue-1
00:01.000 --> 00:04.000 align:start position:0%
Hello <i>there</i>

00:00:04.000 --> 00:00:07.000
General <c>Kenobi</c>
"""


class TestParse(unittest.TestCase):
    def test_srt(self):
        segments = parse_subtitles(SRT)
        self.assertEqual(len(segments), 2)
        self.assertAlmostEqual(segments[0].start, 1.0)
        self.assertAlmostEqual(segments[0].end, 4.5)
        self.assertEqual(segments[0].text, "Hello world")
        self.assertEqual(segments[1].text, "This is a second line.")

    def test_vtt(self):
        segments = parse_subtitles(VTT)
        self.assertEqual(len(segments), 2)
        self.assertAlmostEqual(segments[0].start, 1.0)
        self.assertEqual(segments[0].text, "Hello there")
        self.assertEqual(segments[1].text, "General Kenobi")

    def test_garbage_is_ignored(self):
        self.assertEqual(parse_subtitles("not a subtitle file"), [])

    def test_empty(self):
        self.assertEqual(parse_subtitles(""), [])


class TestSerialize(unittest.TestCase):
    def test_json_roundtrip(self):
        segments = [Segment(1.0, 2.5, "a"), Segment(2.5, 4.0, "b")]
        restored = segments_from_json(segments_to_json(segments))
        self.assertEqual(restored, segments)

    def test_srt_output(self):
        out = to_srt([Segment(0.0, 1.5, "hi")])
        self.assertIn("00:00:00,000 --> 00:00:01,500", out)
        self.assertIn("hi", out)


if __name__ == "__main__":
    unittest.main()
