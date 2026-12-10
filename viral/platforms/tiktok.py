"""TikTok publishing via the Content Posting API (inbox upload path).

At $0 an unaudited app can only publish ``SELF_ONLY``. The inbox endpoint
uploads a draft the creator finishes on their phone, which is the compliant
path for a personal tool. Direct public posting requires an approved app.
"""

from __future__ import annotations

import os
import time
from typing import Optional

from .base import ClipInfo, PlatformClient, PublishResult

API = "https://open.tiktokapis.com/v2"
INBOX_INIT = f"{API}/post/publish/inbox/video/init/"
STATUS_FETCH = f"{API}/post/publish/status/fetch/"


class TikTokClient(PlatformClient):
    name = "tiktok"

    def _headers(self) -> dict:
        return {
            "Authorization": f"Bearer {self.config.tiktok_access_token}",
            "Content-Type": "application/json; charset=UTF-8",
        }

    def publish(
        self,
        clip: ClipInfo,
        caption: str,
        title: Optional[str] = None,
        *,
        privacy: str = "public",
    ) -> PublishResult:
        try:
            self.require(tiktok_access_token=self.config.tiktok_access_token)
            size = os.path.getsize(clip.path)
            init = self.session.post(
                INBOX_INIT,
                headers=self._headers(),
                json={
                    "source_info": {
                        "source": "FILE_UPLOAD",
                        "video_size": size,
                        "chunk_size": size,
                        "total_chunk_count": 1,
                    }
                },
                timeout=60,
            )
            self._raise_for_status(init)
            payload = init.json()
            error = payload.get("error") or {}
            if error.get("code") not in (None, "", "ok"):
                raise RuntimeError(f"TikTok init error: {error}")
            data = payload.get("data") or {}
            publish_id = data.get("publish_id")
            upload_url = data.get("upload_url")
            if not upload_url:
                raise RuntimeError(f"TikTok did not return an upload URL: {payload}")

            with open(clip.path, "rb") as handle:
                upload = self.session.put(
                    upload_url,
                    data=handle,
                    headers={
                        "Content-Type": "video/mp4",
                        "Content-Length": str(size),
                        "Content-Range": f"bytes 0-{size - 1}/{size}",
                    },
                    timeout=1800,
                )
            self._raise_for_status(upload)

            status = "PROCESSING_UPLOAD"
            for _ in range(60):
                poll = self.session.post(
                    STATUS_FETCH,
                    headers=self._headers(),
                    json={"publish_id": publish_id},
                    timeout=30,
                )
                self._raise_for_status(poll)
                body = poll.json()
                status = (body.get("data") or {}).get("status", status)
                if status in ("PUBLISH_COMPLETE", "SEND_TO_USER_INBOX"):
                    break
                if status == "FAILED":
                    raise RuntimeError(f"TikTok upload failed: {body}")
                time.sleep(5)

            return PublishResult(
                success=True,
                platform_post_id=publish_id,
                published_url=None,
                raw={"publish_id": publish_id, "status": status},
            )
        except Exception as exc:  # noqa: BLE001
            return self._fail(exc)
