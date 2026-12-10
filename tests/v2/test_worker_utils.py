import unittest

from viral.worker import resolve_caption


class TestResolveCaption(unittest.TestCase):
    def test_platform_specific_wins(self):
        raw = '{"youtube": "yt cap", "default": "general"}'
        self.assertEqual(resolve_caption(raw, "youtube"), "yt cap")
        self.assertEqual(resolve_caption(raw, "tiktok"), "general")

    def test_plain_string(self):
        self.assertEqual(resolve_caption("hello", "x"), "hello")

    def test_empty(self):
        self.assertEqual(resolve_caption(None, "x"), "")
        self.assertEqual(resolve_caption("", "x"), "")

    def test_dict_with_caption_key(self):
        self.assertEqual(resolve_caption({"caption": "cap"}, "x"), "cap")


if __name__ == "__main__":
    unittest.main()
