"""Minimal, secure-by-default Flask dashboard for the v2 pipeline.

Runs on Render Free as a control plane only: it reads the database and enqueues
jobs. Video processing and publishing happen in the worker, never here.

Authentication uses HTTP Basic when ``DASHBOARD_PASSWORD`` is set. Always set it
in production; the dashboard is not meant to be public without auth.
"""

from __future__ import annotations

import os
from typing import Any, Dict, Optional

from flask import Flask, Response, jsonify, render_template_string, request

from . import queue
from .config import Config, get_config
from .db import Database, utcnow_iso
from .status import JobType


_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Viral v2</title>
<style>
  :root { color-scheme: dark; }
  body { font-family: -apple-system, Segoe UI, sans-serif; background:#0f172a; color:#e2e8f0; margin:0; padding:24px; }
  h1 { font-size:1.4rem; margin:0 0 16px; }
  .grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(140px,1fr)); gap:12px; margin-bottom:24px; }
  .card { background:#1e293b; border-radius:12px; padding:16px; }
  .card .n { font-size:1.8rem; font-weight:700; color:#a5b4fc; }
  .card .l { color:#94a3b8; font-size:.85rem; }
  table { width:100%; border-collapse:collapse; background:#1e293b; border-radius:12px; overflow:hidden; }
  th,td { text-align:left; padding:10px 12px; font-size:.85rem; border-bottom:1px solid #334155; }
  th { color:#94a3b8; font-weight:600; }
  code { color:#cbd5e1; }
  .muted { color:#64748b; }
</style>
</head>
<body>
  <h1>Viral Content Studio <span class="muted">v2</span></h1>
  <div class="grid">
    <div class="card"><div class="n">{{ status.sources }}</div><div class="l">Sources</div></div>
    <div class="card"><div class="n">{{ status.candidates }}</div><div class="l">Candidates</div></div>
    <div class="card"><div class="n">{{ status.clips }}</div><div class="l">Clips</div></div>
    <div class="card"><div class="n">{{ status.due }}</div><div class="l">Due posts</div></div>
    <div class="card"><div class="n">{{ status.jobs.values()|sum }}</div><div class="l">Jobs</div></div>
    <div class="card"><div class="n">{{ status.posts.values()|sum }}</div><div class="l">Posts</div></div>
  </div>

  <h2>Jobs</h2>
  <table>
    <tr><th>ID</th><th>Type</th><th>Status</th><th>Created (UTC)</th></tr>
    {% for job in status.recent_jobs %}
    <tr><td>{{ job.id }}</td><td>{{ job.type|e }}</td><td>{{ job.status|e }}</td><td class="muted">{{ job.created_at|e }}</td></tr>
    {% else %}
    <tr><td colspan="4" class="muted">No jobs yet</td></tr>
    {% endfor %}
  </table>

  <h2>Recent sources</h2>
  <table>
    <tr><th>ID</th><th>Title</th><th>Kind</th><th>URL</th></tr>
    {% for source in status.recent_sources %}
    <tr><td>{{ source.id }}</td><td>{{ source.title|e }}</td><td>{{ source.kind|e }}</td><td class="muted">{{ source.url|e }}</td></tr>
    {% else %}
    <tr><td colspan="4" class="muted">No sources yet</td></tr>
    {% endfor %}
  </table>

  <p class="muted">API: <code>GET /api/status</code>, <code>POST /api/ingest</code>,
  <code>POST /api/render</code>, <code>POST /api/publish</code></p>
</body>
</html>
"""


def collect_status(db: Database, config: Config) -> Dict[str, Any]:
    with db.connect() as conn:
        jobs = db.fetchall(conn, "SELECT status, COUNT(*) AS n FROM jobs GROUP BY status")
        posts = db.fetchall(conn, "SELECT status, COUNT(*) AS n FROM posts GROUP BY status")
        sources = db.fetchone(conn, "SELECT COUNT(*) AS n FROM sources") or {}
        candidates = db.fetchone(conn, "SELECT COUNT(*) AS n FROM candidates") or {}
        clips = db.fetchone(conn, "SELECT COUNT(*) AS n FROM clips") or {}
        due = db.fetchone(
            conn,
            "SELECT COUNT(*) AS n FROM posts WHERE status = 'pending' AND scheduled_at <= ?",
            (utcnow_iso(),),
        ) or {}
        recent_jobs = db.fetchall(
            conn,
            "SELECT id, type, status, created_at FROM jobs ORDER BY id DESC LIMIT 10",
        )
        recent_sources = db.fetchall(
            conn,
            "SELECT id, title, kind, url FROM sources ORDER BY id DESC LIMIT 10",
        )
    return {
        "jobs": {row["status"]: row["n"] for row in jobs},
        "posts": {row["status"]: row["n"] for row in posts},
        "sources": int(sources.get("n") or 0),
        "candidates": int(candidates.get("n") or 0),
        "clips": int(clips.get("n") or 0),
        "due": int(due.get("n") or 0),
        "recent_jobs": recent_jobs,
        "recent_sources": recent_sources,
        "platforms": list(config.enabled_platforms),
    }


def _authorized(config: Config) -> bool:
    if not config.dashboard_password:
        return config.app_env == "development"
    auth = request.authorization
    return bool(
        auth
        and auth.username == config.dashboard_user
        and auth.password == config.dashboard_password
    )


def create_app(config: Optional[Config] = None) -> Flask:
    config = config or get_config()
    app = Flask(__name__)
    app.config["SECRET_KEY"] = config.secret_key
    db = Database(config.database_url)
    db.init_schema()

    @app.before_request
    def _protect():
        if request.path == "/healthz":
            return None
        if not _authorized(config):
            return Response(
                "Authentication required",
                401,
                {"WWW-Authenticate": 'Basic realm="viral"'},
            )
        return None

    @app.get("/healthz")
    def healthz():
        return {"ok": True}

    @app.get("/")
    def index():
        return render_template_string(_HTML, status=collect_status(db, config))

    @app.get("/api/status")
    def api_status():
        return jsonify(collect_status(db, config))

    @app.post("/api/ingest")
    def api_ingest():
        body = request.get_json(silent=True) or request.form
        url = body.get("url") or body.get("source")
        if not url:
            return jsonify({"error": "url is required"}), 400
        payload = {
            "url": url,
            "kind": body.get("kind"),
            "rights_status": body.get("rights_status", "unknown"),
            "prefer_captions": _as_bool(body.get("prefer_captions", True)),
            "download_media": _as_bool(body.get("download_media", False)),
            "auto_render": _as_bool(body.get("auto_render", False)),
            "limit": int(body.get("limit", 6)),
        }
        job_id = queue.enqueue_job(db, JobType.INGEST, payload)
        return jsonify({"job_id": job_id}), 202

    @app.post("/api/render")
    def api_render():
        body = request.get_json(silent=True) or request.form
        required = ("input_path", "start_s", "end_s")
        missing = [key for key in required if body.get(key) in (None, "")]
        if missing:
            return jsonify({"error": f"missing: {', '.join(missing)}"}), 400
        payload = {
            "input_path": body["input_path"],
            "start_s": float(body["start_s"]),
            "end_s": float(body["end_s"]),
            "output_path": body.get("output_path"),
            "subtitle_path": body.get("subtitle_path"),
            "caption": body.get("caption"),
        }
        job_id = queue.enqueue_job(db, JobType.RENDER, payload)
        return jsonify({"job_id": job_id}), 202

    @app.post("/api/publish")
    def api_publish():
        body = request.get_json(silent=True) or request.form
        payload = {"post_id": int(body["post_id"])} if body.get("post_id") else {}
        job_id = queue.enqueue_job(db, JobType.PUBLISH, payload)
        return jsonify({"job_id": job_id}), 202

    return app


def _as_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def main() -> None:
    config = get_config()
    app = create_app(config)
    host = os.getenv("HOST", "0.0.0.0")
    app.run(host=host, port=config.port)


if __name__ == "__main__":
    main()
