"""X (Twitter) publishing with OAuth 1.0a user context.

Uses the v1.1 chunked media upload endpoint and the v2 create-tweet endpoint.
Signing is implemented with the standard library so no extra dependency is
needed beyond ``requests``.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
import time
from typing import Dict, List, Optional
from urllib.parse import quote

from .base import ClipInfo, PlatformClient, PublishResult

UPLOAD_URL = "https://upload.twitter.com/1.1/media/upload.json"
TWEET_URL = "https://api.twitter.com/2/tweets"


def _enc(value: object) -> str:
    return quote(str(value), safe="~")


class XClient(PlatformClient):
    name = "x"

    # -- OAuth 1.0a -----------------------------------------------------------

    def _oauth_header(
        self, method: str, url: str, params: Optional[Dict[str, object]] = None
    ) -> str:
        consumer_key = self.config.x_client_id or ""
        consumer_secret = self.config.x_client_secret or ""
        token = self.config.x_access_token or ""
        token_secret = self.config.x_access_token_secret or ""

        oauth: Dict[str, str] = {
            "oauth_consumer_key": consumer_key,
            "oauth_nonce": secrets.token_hex(16),
            "oauth_signature_method": "HMAC-SHA1",
            "oauth_timestamp": str(int(time.time())),
            "oauth_token": token,
            "oauth_version": "1.0",
        }
        all_params: Dict[str, object] = dict(params or {})
        all_params.update(oauth)
        param_string = "&".join(
            f"{_enc(k)}={_enc(v)}" for k, v in sorted(all_params.items())
        )
        base_string = "&".join([method.upper(), _enc(url), _enc(param_string)])
        signing_key = f"{_enc(consumer_secret)}&{_enc(token_secret)}"
        signature = base64.b64encode(
            hmac.new(signing_key.encode(), base_string.encode(), hashlib.sha1).digest()
        ).decode()
        oauth["oauth_signature"] = signature
        return "OAuth " + ", ".join(
            f'{_enc(k)}="{_enc(v)}"' for k, v in sorted(oauth.items())
        )

    # -- helpers --------------------------------------------------------------

    def _upload_media(self, path: str) -> str:
        size = os.path.getsize(path)
        init_data = {
            "command": "INIT",
            "total_bytes": str(size),
            "media_type": "video/mp4",
            "media_category": "tweet_video",
        }
        init = self.session.post(
            UPLOAD_URL,
            data=init_data,
            headers={"Authorization": self._oauth_header("POST", UPLOAD_URL, init_data)},
            timeout=60,
        )
        self._raise_for_status(init)
        media_id = str(init.json()["media_id"])

        with open(path, "rb") as handle:
            append = self.session.post(
                UPLOAD_URL,
                data={"command": "APPEND", "media_id": media_id, "segment_index": "0"},
                files={"media": ("clip.mp4", handle, "video/mp4")},
                headers={"Authorization": self._oauth_header("POST", UPLOAD_URL)},
                timeout=1800,
            )
        self._raise_for_status(append)

        finalize_data = {"command": "FINALIZE", "media_id": media_id}
        finalize = self.session.post(
            UPLOAD_URL,
            data=finalize_data,
            headers={"Authorization": self._oauth_header("POST", UPLOAD_URL, finalize_data)},
            timeout=120,
        )
        self._raise_for_status(finalize)
        info = (finalize.json() or {}).get("processing_info") or {}

        for _ in range(60):
            state = info.get("state")
            if state in (None, "succeeded"):
                break
            if state == "failed":
                raise RuntimeError(f"X media processing failed: {info}")
            time.sleep(int(info.get("check_after_secs", 5)))
            status_params = {"command": "STATUS", "media_id": media_id}
            status = self.session.get(
                UPLOAD_URL,
                params=status_params,
                headers={"Authorization": self._oauth_header("GET", UPLOAD_URL, status_params)},
                timeout=60,
            )
            self._raise_for_status(status)
            info = (status.json() or {}).get("processing_info") or {}

        return media_id

    # -- publish --------------------------------------------------------------

    def publish(
        self,
        clip: ClipInfo,
        caption: str,
        title: Optional[str] = None,
        *,
        privacy: str = "public",
    ) -> PublishResult:
        try:
            self.require(
                x_client_id=self.config.x_client_id,
                x_client_secret=self.config.x_client_secret,
                x_access_token=self.config.x_access_token,
                x_access_token_secret=self.config.x_access_token_secret,
            )
            media_id = self._upload_media(clip.path)
            body = {
                "text": caption[:280],
                "media": {"media_ids": [media_id]},
            }
            response = self.session.post(
                TWEET_URL,
                json=body,
                headers={"Authorization": self._oauth_header("POST", TWEET_URL)},
                timeout=60,
            )
            self._raise_for_status(response)
            data = response.json()
            tweet_id = (data.get("data") or {}).get("id")
            return PublishResult(
                success=True,
                platform_post_id=tweet_id,
                published_url=f"https://x.com/i/web/status/{tweet_id}" if tweet_id else None,
                raw=data,
            )
        except Exception as exc:  # noqa: BLE001
            return self._fail(exc)
