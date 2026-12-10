import os
import tempfile
import unittest

from viral.config import Config
from viral.platforms.base import ClipInfo
from viral.platforms.youtube import YouTubeClient, TOKEN_URL, UPLOAD_URL
from viral.platforms.instagram import InstagramClient, GRAPH
from viral.platforms.tiktok import TikTokClient, INBOX_INIT, STATUS_FETCH
from viral.platforms.x import XClient, TWEET_URL


class FakeResponse:
    def __init__(self, status_code=200, json_data=None, headers=None, text=""):
        self.status_code = status_code
        self._json = json_data or {}
        self.headers = headers or {}
        self.text = text

    def json(self):
        return self._json


class TestYouTube(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(suffix=".mp4", delete=False)
        self.tmp.write(b"fake-video-bytes")
        self.tmp.close()

    def tearDown(self):
        os.unlink(self.tmp.name)

    def test_publish_success(self):
        calls = []

        class Session:
            def post(self, url, **kwargs):
                calls.append(url)
                if url == TOKEN_URL:
                    return FakeResponse(json_data={"access_token": "tok"})
                return FakeResponse(headers={"Location": "https://upload.example/session"})

            def put(self, url, **kwargs):
                calls.append(url)
                return FakeResponse(json_data={"id": "vid123"})

        cfg = Config(
            youtube_client_id="id",
            youtube_client_secret="secret",
            youtube_refresh_token="refresh",
        )
        result = YouTubeClient(cfg, session=Session()).publish(
            ClipInfo(path=self.tmp.name), "hello world"
        )
        self.assertTrue(result.success, result.error)
        self.assertEqual(result.platform_post_id, "vid123")
        self.assertIn(TOKEN_URL, calls)
        self.assertIn(UPLOAD_URL, calls)

    def test_missing_config_fails_gracefully(self):
        result = YouTubeClient(Config(), session=object()).publish(
            ClipInfo(path=self.tmp.name), "x"
        )
        self.assertFalse(result.success)
        self.assertIn("missing required configuration", result.error or "")


class TestTikTok(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(suffix=".mp4", delete=False)
        self.tmp.write(b"fake-video-bytes")
        self.tmp.close()

    def tearDown(self):
        os.unlink(self.tmp.name)

    def test_inbox_upload_success(self):
        class Session:
            def post(self, url, **kwargs):
                if url == INBOX_INIT:
                    return FakeResponse(
                        json_data={
                            "data": {
                                "publish_id": "p1",
                                "upload_url": "https://up.example/video",
                            },
                            "error": {"code": "ok"},
                        }
                    )
                if url == STATUS_FETCH:
                    return FakeResponse(json_data={"data": {"status": "SEND_TO_USER_INBOX"}})
                raise AssertionError(f"unexpected url {url}")

            def put(self, url, **kwargs):
                return FakeResponse()

        cfg = Config(tiktok_access_token="tok")
        result = TikTokClient(cfg, session=Session()).publish(
            ClipInfo(path=self.tmp.name), "caption"
        )
        self.assertTrue(result.success, result.error)
        self.assertEqual(result.platform_post_id, "p1")


class TestInstagram(unittest.TestCase):
    def test_reels_publish_success(self):
        class Session:
            def post(self, url, **kwargs):
                if url.endswith("/media_publish"):
                    return FakeResponse(json_data={"id": "media1"})
                return FakeResponse(json_data={"id": "container1"})

            def get(self, url, **kwargs):
                return FakeResponse(json_data={"status_code": "FINISHED"})

        cfg = Config(ig_user_id="ig1", meta_user_token="token")
        clip = ClipInfo(path="/tmp/x.mp4", public_url="https://r2.example/x.mp4")
        result = InstagramClient(cfg, session=Session()).publish(clip, "cap")
        self.assertTrue(result.success, result.error)
        self.assertEqual(result.platform_post_id, "media1")

    def test_requires_public_url(self):
        cfg = Config(ig_user_id="ig1", meta_user_token="token")
        result = InstagramClient(cfg, session=object()).publish(
            ClipInfo(path="/tmp/x.mp4"), "cap"
        )
        self.assertFalse(result.success)
        self.assertIn("public_url", result.error or "")


class TestX(unittest.TestCase):
    def test_oauth_header_shape(self):
        cfg = Config(
            x_client_id="ck",
            x_client_secret="cs",
            x_access_token="tok",
            x_access_token_secret="ts",
        )
        client = XClient(cfg, session=object())
        header = client._oauth_header("POST", TWEET_URL)
        self.assertTrue(header.startswith("OAuth "))
        self.assertIn("oauth_signature=", header)
        self.assertIn('oauth_consumer_key="ck"', header)
        self.assertIn('oauth_signature_method="HMAC-SHA1"', header)

    def test_missing_config_fails_gracefully(self):
        result = XClient(Config(), session=object()).publish(
            ClipInfo(path="/tmp/x.mp4"), "x"
        )
        self.assertFalse(result.success)


if __name__ == "__main__":
    unittest.main()
