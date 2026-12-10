"""Instagram Reels publishing via the Instagram Graph API.

Publishing requires a publicly reachable HTTPS video URL (e.g. Cloudflare R2).
"""

from __future__ import annotations

import time
from typing import Optional

from .base import ClipInfo, PlatformClient, PublishResult

GRAPH = "https://graph.facebook.com/v21.0"


class InstagramClient(PlatformClient):
    name = "instagram"

    def _token(self) -> Optional[str]:
        return self.config.fb_page_token or self.config.meta_user_token

    def publish(
        self,
        clip: ClipInfo,
        caption: str,
        title: Optional[str] = None,
        *,
        privacy: str = "public",
    ) -> PublishResult:
        token = self._token()
        try:
            self.require(
                ig_user_id=self.config.ig_user_id,
                access_token=token,
                public_url=clip.public_url,
            )
            assert token is not None

            create = self.session.post(
                f"{GRAPH}/{self.config.ig_user_id}/media",
                data={
                    "media_type": "REELS",
                    "video_url": clip.public_url,
                    "caption": caption,
                    "share_to_feed": "true",
                    "access_token": token,
                },
                timeout=60,
            )
            self._raise_for_status(create)
            creation_id = create.json()["id"]

            # Poll the container until Meta finishes ingesting the video.
            status = "IN_PROGRESS"
            for _ in range(60):
                poll = self.session.get(
                    f"{GRAPH}/{creation_id}",
                    params={"fields": "status_code", "access_token": token},
                    timeout=30,
                )
                self._raise_for_status(poll)
                status = poll.json().get("status_code", "IN_PROGRESS")
                if status == "FINISHED":
                    break
                if status == "ERROR":
                    raise RuntimeError("Instagram reported container status ERROR")
                time.sleep(5)
            if status != "FINISHED":
                raise RuntimeError(f"Instagram container did not finish (status={status})")

            publish = self.session.post(
                f"{GRAPH}/{self.config.ig_user_id}/media_publish",
                data={"creation_id": creation_id, "access_token": token},
                timeout=60,
            )
            self._raise_for_status(publish)
            media_id = publish.json().get("id")
            return PublishResult(
                success=True,
                platform_post_id=media_id,
                published_url=f"https://www.instagram.com/reel/{media_id}/" if media_id else None,
                raw={"creation_id": creation_id, "media_id": media_id},
            )
        except Exception as exc:  # noqa: BLE001
            return self._fail(exc)
