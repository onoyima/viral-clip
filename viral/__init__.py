"""Viral Content Studio — v2 pipeline package.

This package is the rebuilt, queue-based core described in ``PROJECT_PLAN.md``.
It is intentionally small and dependency-light so it can run on free tiers.

Modules
-------
config    Environment/config loading (with ``.env`` support)
schema    Portable SQL schema (SQLite + Postgres/Neon)
db        Thin database layer
queue     Durable job queue helpers
render    Single-pass FFmpeg command builder + runner
platforms Official-API publishing clients
worker    Job dispatcher loop
cli       Command-line entry point
"""

__version__ = "2.0.0"
