import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from viral.ingest import (
    download_captions,
    download_media,
    fetch_metadata,
    ingest_source,
)

SRT = """1
00:00:00,000 --> 00:00:05,000
Hello world.
"""


def completed(cmd, code=0, stdout="", stderr=""):
    return subprocess.CompletedProcess(cmd, code, stdout=stdout, stderr=stderr)


class TestIngest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_fetch_metadata(self):
        def runner(cmd, timeout):
            return completed(
                cmd,
                stdout=json.dumps(
                    {
                        "id": "abc",
                        "title": "My Video",
                        "duration": 321.5,
                        "language": "en",
                        "webpage_url": "https://youtube.com/watch?v=abc",
                    }
                ),
            )

        meta = fetch_metadata("https://youtube.com/watch?v=abc", runner=runner)
        self.assertEqual(meta["id"], "abc")
        self.assertEqual(meta["duration"], 321.5)

    def test_download_captions_finds_file(self):
        out = self.dir / "caps"
        out.mkdir()

        def runner(cmd, timeout):
            (out / "abc.en.srt").write_text(SRT)
            return completed(cmd)

        path = download_captions(
            "https://youtube.com/watch?v=abc", out, runner=runner
        )
        self.assertIsNotNone(path)
        self.assertTrue(Path(path).exists())

    def test_download_captions_missing_returns_none(self):
        def runner(cmd, timeout):
            return completed(cmd, code=1, stderr="no subtitles")

        self.assertIsNone(
            download_captions("https://x/y", self.dir / "caps", runner=runner)
        )

    def test_download_media_failure_raises(self):
        def runner(cmd, timeout):
            return completed(cmd, code=1, stderr="boom")

        with self.assertRaises(RuntimeError):
            download_media("https://x/y", self.dir, runner=runner)

    def test_local_file_with_sidecar(self):
        media = self.dir / "local.mp4"
        media.write_bytes(b"x")
        (self.dir / "local.srt").write_text(SRT)

        result = ingest_source(str(media), self.dir / "work")
        self.assertEqual(result.kind, "other")
        self.assertEqual(result.media_path, str(media))
        self.assertEqual(result.transcript_path, str(self.dir / "local.srt"))

    def test_ingest_url_with_captions(self):
        work = self.dir / "work"
        work.mkdir()

        def runner(cmd, timeout):
            if "-J" in cmd:
                return completed(
                    cmd,
                    stdout=json.dumps(
                        {
                            "id": "abc",
                            "title": "T",
                            "duration": 100,
                            "language": "en",
                            "webpage_url": "https://youtu.be/abc",
                        }
                    ),
                )
            if "--skip-download" in cmd:
                (work / "abc.en.srt").write_text(SRT)
                return completed(cmd)
            return completed(cmd, code=1)

        result = ingest_source("https://youtu.be/abc", work, runner=runner)
        self.assertEqual(result.kind, "youtube")
        self.assertEqual(result.duration_s, 100.0)
        self.assertIsNotNone(result.transcript_path)
        self.assertIsNone(result.media_path)


if __name__ == "__main__":
    unittest.main()
