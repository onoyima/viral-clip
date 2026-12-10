"""Optional object storage (Cloudflare R2 / S3-compatible).

Instagram requires a public HTTPS video URL, so renders must be uploaded
somewhere fetchable. R2's free tier (10 GB, free egress) is the recommended
target. ``boto3`` is an optional dependency; if it or the R2 credentials are
missing, :class:`R2Storage` reports ``enabled = False``.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

from .config import Config


class R2Storage:
    def __init__(self, config: Config):
        self.config = config
        self._client = None

    @property
    def enabled(self) -> bool:
        return all(
            [
                self.config.r2_endpoint,
                self.config.r2_bucket,
                self.config.r2_access_key,
                self.config.r2_secret_key,
                self.config.r2_public_base_url,
            ]
        )

    def _get_client(self):
        if self._client is not None:
            return self._client
        try:
            import boto3
            from botocore.config import Config as BotoConfig
        except ImportError as exc:  # pragma: no cover - optional dependency
            raise RuntimeError(
                "boto3 is required for R2 uploads; install requirements-v2.txt"
            ) from exc
        self._client = boto3.client(
            "s3",
            endpoint_url=self.config.r2_endpoint,
            aws_access_key_id=self.config.r2_access_key,
            aws_secret_access_key=self.config.r2_secret_key,
            config=BotoConfig(signature_version="s3v4"),
            region_name="auto",
        )
        return self._client

    def upload_file(self, path: str, key: Optional[str] = None) -> str:
        if not self.enabled:
            raise RuntimeError("R2 storage is not configured")
        key = key or f"clips/{Path(path).name}"
        client = self._get_client()
        with open(path, "rb") as handle:
            client.upload_fileobj(
                handle,
                self.config.r2_bucket,
                key,
                ExtraArgs={"ContentType": "video/mp4"},
            )
        base = (self.config.r2_public_base_url or "").rstrip("/")
        return f"{base}/{key}"

    def upload_path(self, path: str) -> str:
        return self.upload_file(path)
