"""Tests for video downloader."""

import unittest
from src.downloaders.video_downloader import VideoDownloader
from src.utils.config import Config


class TestVideoDownloader(unittest.TestCase):
    def setUp(self):
        self.config = Config()
        self.downloader = VideoDownloader(self.config)

    def test_detect_platform_youtube(self):
        urls = [
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            "https://youtu.be/dQw4w9WgXcQ",
        ]
        for url in urls:
            self.assertEqual(self.downloader.detect_platform(url), "youtube")

    def test_detect_platform_tiktok(self):
        self.assertEqual(
            self.downloader.detect_platform("https://www.tiktok.com/@user/video/123"),
            "tiktok"
        )

    def test_detect_platform_instagram(self):
        self.assertEqual(
            self.downloader.detect_platform("https://www.instagram.com/reel/abc123"),
            "instagram"
        )


if __name__ == "__main__":
    unittest.main()
