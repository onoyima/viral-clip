"""YouTube Shorts publishing via the YouTube Data API v3 (resumable upload)."""

from __future__ import annotations

import os
from typing import Any, Dict, Optional

from .base import ClipInfo, PlatformClient, PublishResult

TOKEN_URL = "https://oauth2.googleapis.com/token"
UPLOAD_URL = "https://www.googleapis.com/upload/youtube/v3/videos"


class YouTubeClient(PlatformClient):
    name = "youtube"

    def _access_token(self) -> str:
        self.require(
            youtube_client_id=self.config.youtube_client_id,
            youtube_client_secret=self.config.youtube_client_secret,
            youtube_refresh_token=self.config.youtube_refresh_token,
        )
        response = self.session.post(
            TOKEN_URL,
            data={
                "client_id": self.config.youtube_client_id,
                "client_secret": self.config.youtube_client_secret,
                "refresh_token": self.config.youtube_refresh_token,
                "grant_type": "refresh_token",
            },
            timeout=30,
        )
        self._raise_for_status(response)
        return response.json()["access_token"]

    def publish(
        self,
        clip: ClipInfo,
        caption: str,
        title: Optional[str] = None,
        *,
        privacy: str = "public",
    ) -> PublishResult:
        try:
            token = self._access_token()
            size = os.path.getsize(clip.path)
            metadata: Dict[str, Any] = {
                "snippet": {
                    "title": (title or caption or "Viral clip")[:100],
                    "description": caption[:5000],
                    "categoryId": "24",
                },
                "status": {
                    "privacyStatus": privacy,
                    "selfDeclaredMadeForKids": False,
                },
            }
            init = self.session.post(
                UPLOAD_URL,
                params={"uploadType": "resumable", "part": "snippet,status"},
                headers={
                    "Authorization": f"Bearer {token}",
                    "Content-Type": "application/json; charset=UTF-8",
                    "X-Upload-Content-Length": str(size),
                    "X-Upload-Content-Type": "video/mp4",
                },
                json=metadata,
                timeout=60,
            )
            self._raise_for_status(init)
            location = init.headers.get("Location")
            if not location:
                raise RuntimeError("YouTube did not return a resumable upload URL")

            with open(clip.path, "rb") as handle:
                upload = self.session.put(
                    location,
                    data=handle,
                    headers={
                        "Content-Type": "video/mp4",
                        "Content-Length": str(size),
                    },
                    timeout=1800,
                )
            self._raise_for_status(upload)
            data = upload.json()
            video_id = data.get("id")
            return PublishResult(
                success=True,
                platform_post_id=video_id,
                published_url=f"https://youtube.com/shorts/{video_id}" if video_id else None,
                raw=data,
            )
        except Exception as exc:  # noqa: BLE001 - surfaced to the queue
            return self._fail(exc)
