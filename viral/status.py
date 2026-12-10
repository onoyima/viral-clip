"""Status and type constants used across the pipeline."""

from __future__ import annotations

from enum import StrEnum


class PostStatus(StrEnum):
    PENDING = "pending"
    UPLOADING = "uploading"
    PROCESSING = "processing"
    PUBLISHED = "published"
    FAILED = "failed"


class JobStatus(StrEnum):
    PENDING = "pending"
    PROCESSING = "processing"
    DONE = "done"
    FAILED = "failed"


class JobType(StrEnum):
    INGEST = "ingest"
    TRANSCRIBE = "transcribe"
    SELECT = "select"
    RENDER = "render"
    PUBLISH = "publish"
    METRICS = "metrics"


class CandidateStatus(StrEnum):
    NEW = "new"
    SELECTED = "selected"
    REJECTED = "rejected"


PLATFORMS = ("youtube", "instagram", "facebook", "x", "tiktok")
