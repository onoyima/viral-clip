"""Platform client registry."""

from __future__ import annotations

from typing import Dict, Type

from ..config import Config
from .base import ClipInfo, PlatformClient, PublishError, PublishResult
from .youtube import YouTubeClient
from .instagram import InstagramClient
from .facebook import FacebookClient
from .x import XClient
from .tiktok import TikTokClient

_CLIENTS: Dict[str, Type[PlatformClient]] = {
    "youtube": YouTubeClient,
    "instagram": InstagramClient,
    "facebook": FacebookClient,
    "x": XClient,
    "tiktok": TikTokClient,
}


def get_client(platform: str, config: Config) -> PlatformClient:
    try:
        cls = _CLIENTS[platform]
    except KeyError as exc:
        raise PublishError(f"Unknown platform: {platform!r}") from exc
    return cls(config)


__all__ = [
    "ClipInfo",
    "PlatformClient",
    "PublishError",
    "PublishResult",
    "get_client",
    "YouTubeClient",
    "InstagramClient",
    "FacebookClient",
    "XClient",
    "TikTokClient",
]
