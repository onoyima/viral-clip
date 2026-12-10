"""Facebook Page video/Reels publishing via the Graph API.

This uses the Page videos endpoint, which accepts a direct file upload. For a
pure Reels flow Meta exposes ``/{page-id}/video_reels``; that can be added later
without changing the queue contract.
"""

from __future__ import annotations

import os
from typing import Optional

from .base import ClipInfo, PlatformClient, PublishResult

GRAPH_VIDEO = "https://graph-video.facebook.com/v21.0"


class FacebookClient(PlatformClient):
    name = "facebook"

    def publish(
        self,
        clip: ClipInfo,
        caption: str,
        title: Optional[str] = None,
        *,
        privacy: str = "public",
    ) -> PublishResult:
        token = self.config.fb_page_token
        try:
            self.require(fb_page_id=self.config.fb_page_id, access_token=token)
            assert token is not None
            with open(clip.path, "rb") as handle:
                response = self.session.post(
                    f"{GRAPH_VIDEO}/{self.config.fb_page_id}/videos",
                    data={
                        "description": caption,
                        "title": (title or caption or "Viral clip")[:200],
                        "access_token": token,
                    },
                    files={
                        "source": (
                            os.path.basename(clip.path),
                            handle,
                            "video/mp4",
                        )
                    },
                    timeout=1800,
                )
            self._raise_for_status(response)
            data = response.json()
            video_id = data.get("id")
            return PublishResult(
                success=True,
                platform_post_id=video_id,
                published_url=f"https://www.facebook.com/{self.config.fb_page_id}/videos/{video_id}"
                if video_id
                else None,
                raw=data,
            )
        except Exception as exc:  # noqa: BLE001
            return self._fail(exc)
