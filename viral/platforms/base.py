"""Shared types for platform publishing clients."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, Optional

import requests

from ..config import Config


class PublishError(RuntimeError):
    """Raised when a configuration or API precondition is not met."""


@dataclass
class ClipInfo:
    path: str
    public_url: Optional[str] = None
    duration_s: float = 0.0
    width: int = 1080
    height: int = 1920


@dataclass
class PublishResult:
    success: bool
    platform_post_id: Optional[str] = None
    published_url: Optional[str] = None
    error: Optional[str] = None
    raw: Dict[str, Any] = field(default_factory=dict)


class PlatformClient(ABC):
    name: str = "base"

    def __init__(self, config: Config, session: Optional[requests.Session] = None):
        self.config = config
        self.session = session or requests.Session()

    # -- helpers --------------------------------------------------------------

    def require(self, **values: Any) -> None:
        missing = [name for name, value in values.items() if not value]
        if missing:
            raise PublishError(
                f"{self.name}: missing required configuration: {', '.join(missing)}"
            )

    @staticmethod
    def _raise_for_status(response: requests.Response) -> None:
        if response.status_code >= 400:
            raise PublishError(
                f"HTTP {response.status_code}: {response.text[:1000]}"
            )

    def _fail(self, error: Exception | str) -> PublishResult:
        return PublishResult(success=False, error=str(error))

    # -- contract -------------------------------------------------------------

    @abstractmethod
    def publish(
        self,
        clip: ClipInfo,
        caption: str,
        title: Optional[str] = None,
        *,
        privacy: str = "public",
    ) -> PublishResult:
        """Publish one clip. Return a :class:`PublishResult`."""
