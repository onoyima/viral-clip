"""
Viral Content Studio - Web Interface
Flask app that provides a browser UI for the unified pipeline.
"""

import os
import sys
import json
import uuid
import threading
import subprocess
from pathlib import Path
from datetime import datetime, timedelta
from typing import Dict

from flask import (
    Flask, render_template, request, jsonify,
    send_from_directory, Response, stream_with_context, session, redirect, url_for
)
from functools import wraps

from src.utils.config import Config
from src.scheduler.social_scheduler import SocialScheduler
from src.utils.oauth_manager import OAuthManager
from src.utils.token_store import TokenStore

# Hardcoded credentials
USER_DB = {
    "admin": "admin123"
}

app = Flask(__name__)
app.secret_key = "viral-content-studio-2026-secure-key"

# Ensure local ffmpeg (downloaded) is discoverable
_ffmpeg_local = Path("tools/ffmpeg_extracted2/ffmpeg-7.1-essentials_build/bin")
if _ffmpeg_local.exists():
    os.environ["PATH"] = str(_ffmpeg_local.resolve()) + os.pathsep + os.environ.get("PATH", "")

def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user' not in session:
            # Check if it's an AJAX/Fetch request
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest' or request.path.startswith('/api/'):
                return jsonify({"error": "Unauthorized"}), 401
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated_function

# Initialize scheduler
config = Config()
scheduler = SocialScheduler(config)
scheduler.start()
token_store = TokenStore()
oauth_manager = OAuthManager(config, token_store)

# In-memory job store
JOBS: Dict[str, dict] = {}

OUTPUT_DIR = Path("output")
UPLOAD_DIR = Path("uploads")
UPLOAD_DIR.mkdir(exist_ok=True)
OUTPUT_DIR.mkdir(exist_ok=True)


# ══════════════════════════════════════════════════════════════════════════════
# HELPERS
# ══════════════════════════════════════════════════════════════════════════════

def new_job() -> str:
    jid = str(uuid.uuid4())[:8]
    JOBS[jid] = {
        "id": jid,
        "status": "queued",
        "logs": [],
        "output_files": [],
        "error": None,
        "started": datetime.now().isoformat(),
    }
    return jid


def job_log(jid: str, msg: str):
    if jid in JOBS:
        JOBS[jid]["logs"].append(msg)
        try:
            print(f"[{jid}] {msg}")
        except UnicodeEncodeError:
            print(f"[{jid}] {msg.encode('ascii', 'replace').decode('ascii')}")


def run_clip_job(jid: str, url: str, opts: dict):
    """Run the clip pipeline in a background thread via subprocess."""
    JOBS[jid]["status"] = "running"
    job_log(jid, f"Starting clip pipeline for: {url}")

    cmd = [
        sys.executable, "-u", "main.py", "clip", url,
        "--output-dir", str(OUTPUT_DIR / jid),
        "--whisper-model", opts.get("whisper_model", "base"),
        "--num-clips",     str(opts.get("num_clips", 3)),
        "--resolution",    opts.get("aspect_ratio", "1080x1920"),
        "--clip-duration", str(opts.get("clip_duration", 30)),
        "--caption-style", opts.get("caption_style", "modern"),
        "--skip-upload",
    ]
    if opts.get("skip_subtitles"):
        cmd.append("--skip-subtitles")
    if opts.get("auto_upload"):
        if "--skip-upload" in cmd:
            cmd.remove("--skip-upload")
        platforms = opts.get("platforms") or ["youtube"]
        cmd.extend(["--platforms", *platforms])

    _run_subprocess(jid, cmd)


def run_ad_job(jid: str, image_path: str, opts: dict):
    """Run the 3D ad pipeline in a background thread via subprocess."""
    JOBS[jid]["status"] = "running"
    job_log(jid, f"Starting 3D ad pipeline for: {image_path}")

    out_dir = OUTPUT_DIR / jid
    out_dir.mkdir(parents=True, exist_ok=True)

    cmd = [
        sys.executable, "-u", "main.py", "ad", image_path,
        "--output",     str(out_dir / "product_ad.mp4"),
        "--style",      opts.get("style", "cinematic"),
        "--animation",  opts.get("animation", "rotate_zoom"),
        "--duration",   str(opts.get("duration", 10)),
        "--bg-color",   opts.get("bg_color", "#1a1a1a"),
        "--skip-upload",
    ]
    if opts.get("bg_gradient"):
        cmd.append("--bg-gradient")
    if opts.get("auto_upload"):
        if "--skip-upload" in cmd:
            cmd.remove("--skip-upload")
        platforms = opts.get("platforms") or ["youtube"]
        cmd.extend(["--platforms", *platforms])
    if opts.get("no_3d"):
        cmd.append("--no-3d")
    if opts.get("add_text"):
        cmd.extend(["--add-text", opts["add_text"]])
    if opts.get("music") and opts["music"] != "none":
        cmd.extend(["--music", opts["music"]])

    _run_subprocess(jid, cmd)


def _run_subprocess(jid: str, cmd: list):
    """Run a subprocess, stream its output to job logs, collect output files."""
    try:
        import os
        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"

        process = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
            encoding="utf-8",
            errors="replace",
            env=env
        )

        for line in process.stdout:
            line = line.rstrip()
            if line:
                # Strip rich/ANSI codes for clean display
                clean = _strip_ansi(line)
                job_log(jid, clean)

        process.wait()

        if process.returncode == 0:
            # Collect output mp4 files
            out_dir = OUTPUT_DIR / jid
            if out_dir.exists():
                out_files = []
                for mp4 in out_dir.rglob("*.mp4"):
                    file_info = {"path": f"output/{mp4.relative_to(OUTPUT_DIR).as_posix()}"}
                    # Try to load metadata
                    json_path = mp4.with_suffix(".json")
                    if json_path.exists():
                        try:
                            with open(json_path, "r", encoding="utf-8") as f:
                                file_info.update(json.load(f))
                        except Exception: pass
                    out_files.append(file_info)
                JOBS[jid]["output_files"] = out_files
            JOBS[jid]["status"] = "done"
            job_log(jid, "SUCCESS: Pipeline complete!")
        else:
            JOBS[jid]["status"] = "error"
            JOBS[jid]["error"] = f"Process exited with code {process.returncode}"
            job_log(jid, f"FAILED (exit code {process.returncode})")

    except Exception as e:
        JOBS[jid]["status"] = "error"
        JOBS[jid]["error"] = str(e)
        job_log(jid, f"FAILED Exception: {e}")


def _strip_ansi(text: str) -> str:
    """Remove ANSI escape codes."""
    import re
    return re.sub(r'\x1b\[[0-9;]*m', '', text)


# ══════════════════════════════════════════════════════════════════════════════
# ROUTES
# ══════════════════════════════════════════════════════════════════════════════

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username")
        password = request.form.get("password")
        if USER_DB.get(username) == password:
            session['user'] = username
            return redirect(url_for('index'))
        return render_template("login.html", error="Invalid credentials")
    return render_template("login.html")

@app.route("/logout")
def logout():
    session.pop('user', None)
    return redirect(url_for('login'))

@app.route("/")
@login_required
def index():
    return render_template("index.html")


@app.route("/api/job/<jid>")
@login_required
def job_status(jid):
    job = JOBS.get(jid)
    if not job:
        return jsonify({"error": "Job not found"}), 404
    return jsonify(job)


@app.route("/api/jobs")
@login_required
def list_jobs():
    return jsonify(list(JOBS.values()))


@app.route("/api/clip", methods=["POST"])
@login_required
def start_clip():
    data = request.json or {}
    url = data.get("url", "").strip()
    if not url:
        return jsonify({"error": "URL is required"}), 400

    jid = new_job()
    JOBS[jid]["mode"] = "clip"
    JOBS[jid]["url"] = url
    thread = threading.Thread(target=run_clip_job, args=(jid, url, data), daemon=True)
    thread.start()
    return jsonify({"job_id": jid})


@app.route("/api/ad", methods=["POST"])
@login_required
def start_ad():
    file = request.files.get("image")
    if not file:
        return jsonify({"error": "Image file is required"}), 400

    # Save uploaded file
    filename = f"{uuid.uuid4().hex[:8]}_{file.filename}"
    save_path = UPLOAD_DIR / filename
    file.save(save_path)

    opts = {
        "style":      request.form.get("style", "cinematic"),
        "animation":  request.form.get("animation", "rotate_zoom"),
        "duration":   int(request.form.get("duration", 10)),
        "bg_color":   request.form.get("bg_color", "#1a1a1a"),
        "bg_gradient": request.form.get("bg_gradient") == "true",
        "no_3d":      request.form.get("no_3d") == "true",
        "add_text":   request.form.get("add_text", ""),
        "music":      request.form.get("music", "none"),
    }

    jid = new_job()
    JOBS[jid]["mode"] = "ad"
    JOBS[jid]["image"] = filename
    thread = threading.Thread(target=run_ad_job, args=(jid, str(save_path), opts), daemon=True)
    thread.start()
    return jsonify({"job_id": jid})


@app.route("/output/<path:filename>")
@login_required
def serve_output(filename):
    return send_from_directory(str(OUTPUT_DIR), filename)


@app.route("/api/check-deps")

def check_deps():
    """Check which heavy dependencies are installed."""
    deps = {}
    checks = {
        "yt-dlp": ["yt-dlp", "--version"],
        "ffmpeg":  ["ffmpeg", "-version"],
        "whisper": None,
        "torch":   None,
        "rembg":   None,
    }
    for name, cmd in checks.items():
        if cmd:
            try:
                subprocess.run(cmd, capture_output=True, check=True, timeout=5)
                deps[name] = True
            except Exception:
                deps[name] = False
        else:
            try:
                __import__(name.replace("-", "_"))
                deps[name] = True
            except ImportError:
                deps[name] = False
    return jsonify(deps)

@app.route("/api/history")
@login_required
def get_history():
    """Scan the output directory and return a list of all created media."""
    history = {"clips": [], "ads": []}
    if not OUTPUT_DIR.exists():
        return jsonify(history)

    for job_dir in OUTPUT_DIR.iterdir():
        if job_dir.is_dir():
            for mp4 in job_dir.rglob("*.mp4"):
                file_info = {"path": f"output/{mp4.relative_to(OUTPUT_DIR).as_posix()}"}
                # Try to load metadata
                json_path = mp4.with_suffix(".json")
                if json_path.exists():
                    try:
                        with open(json_path, "r", encoding="utf-8") as f:
                            file_info.update(json.load(f))
                    except Exception: pass

                # Determine if clip or ad based on file name or parent
                if "clip" in mp4.name.lower() or "clip" in str(job_dir).lower():
                    history["clips"].append(file_info)
                else:
                    history["ads"].append(file_info)

    # Sort so newest are first (using directory mtime as approximation)
    history["clips"].reverse()
    history["ads"].reverse()
    
    return jsonify(history)


@app.route("/api/schedule", methods=["POST"])
@login_required
def schedule_post():
    """Schedule a single post."""
    data = request.json or {}
    video_path = data.get("video_path")
    platform = data.get("platform")
    scheduled_at_str = data.get("scheduled_at") # ISO string
    title = data.get("title", "")
    caption = data.get("caption", "")
    hashtags = data.get("hashtags", [])

    if not video_path or not platform or not scheduled_at_str:
        return jsonify({"error": "Missing required fields"}), 400

    try:
        scheduled_at = datetime.fromisoformat(scheduled_at_str.replace('Z', '+00:00'))
        # Adjust for local path if needed (frontend sends output/...)
        real_video_path = video_path
        if video_path.startswith('output/'):
            real_video_path = str(OUTPUT_DIR / video_path[7:])

        scheduler.schedule_post(real_video_path, platform, scheduled_at, title, caption, hashtags)
        return jsonify({"message": "Successfully scheduled"})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/schedule/bulk", methods=["POST"])
@login_required
def bulk_schedule():
    """Schedule multiple posts with a 24-hour interval between each."""
    data = request.json or {}
    items = data.get("items", []) # List of {video_path, platforms: [], ...}
    start_time_str = data.get("start_time")
    interval_hours = int(data.get("interval", 24))

    if not items or not start_time_str:
        return jsonify({"error": "Missing items or start_time"}), 400

    try:
        current_time = datetime.fromisoformat(start_time_str.replace('Z', '+00:00'))
        count = 0
        for item in items:
            for platform in item.get("platforms", []):
                real_video_path = item["video_path"]
                if real_video_path.startswith('output/'):
                    real_video_path = str(OUTPUT_DIR / real_video_path[7:])

                scheduler.schedule_post(
                    real_video_path, 
                    platform, 
                    current_time,
                    item.get("title", ""),
                    item.get("caption", ""),
                    item.get("hashtags", [])
                )
                count += 1
                # Increment time for the NEXT platform/item
                current_time += timedelta(hours=interval_hours)

        return jsonify({"message": f"Successfully scheduled {count} posts"})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/scheduled")
@login_required
def get_scheduled():
    """Get all scheduled posts."""
    return jsonify(scheduler.get_all_scheduled())


@app.route("/api/accounts/status")
@login_required
def get_accounts_status():
    """Check which social accounts are connected (OAuth tokens or legacy browser profiles)."""
    platforms = ["tiktok", "instagram", "facebook", "youtube"]
    status = oauth_manager.status()
    base_path = Path(__file__).parent / "temp"
    for p in platforms:
        profile_path = base_path / f"chrome_profile_{p}"
        has_cookies = False
        if profile_path.exists():
            cookie_paths = [
                profile_path / "Cookies",
                profile_path / "Default" / "Cookies",
                profile_path / "Network" / "Cookies",
                profile_path / "Default" / "Network" / "Cookies"
            ]
            has_cookies = any(cp.exists() for cp in cookie_paths)
        status[p] = bool(status.get(p)) or has_cookies
    return jsonify(status)


@app.route("/api/accounts/disconnect", methods=["POST"])
@login_required
def disconnect_account():
    """Disconnect OAuth token and/or remove legacy browser profile."""
    platform = (request.json or {}).get("platform")
    if not platform:
        return jsonify({"error": "Missing platform"}), 400
    oauth_manager.disconnect(platform)
    base_path = Path(__file__).parent / "temp"
    profile_path = base_path / f"chrome_profile_{platform}"
    if profile_path.exists():
        try:
            import shutil, stat
            def remove_readonly(func, path, excinfo):
                os.chmod(path, stat.S_IWRITE)
                func(path)
            shutil.rmtree(profile_path, onerror=remove_readonly)
        except Exception as e:
            return jsonify({"error": f"Token removed but failed to remove browser profile: {e}"}), 500
    return jsonify({"message": f"Disconnected {platform}"})


@app.route("/api/oauth/start/<platform>")
@login_required
def oauth_start(platform):
    try:
        url = oauth_manager.get_auth_url(platform)
        return redirect(url)
    except Exception as e:
        return jsonify({"error": str(e)}), 400


@app.route("/oauth/<platform>/callback")
def oauth_callback(platform):
    code = request.args.get("code")
    state = request.args.get("state")
    error = request.args.get("error")
    if error:
        return f"OAuth error: {error}", 400
    if not code or not state:
        return "Missing code/state", 400
    try:
        oauth_manager.exchange_code(platform, code, state)
        return redirect(url_for('index'))
    except Exception as e:
        return f"OAuth exchange failed: {e}", 400


@app.route("/api/login", methods=["POST"])
@login_required
def social_login():
    """Start OAuth2 connection (API) for a platform."""
    platform = (request.json or {}).get("platform")
    if not platform:
        return jsonify({"error": "Missing platform"}), 400
    try:
        url = oauth_manager.get_auth_url(platform)
        return jsonify({"auth_url": url})
    except Exception as e:
        hints = {
            "youtube": "Set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in .env (Google Cloud Console: enable YouTube Data API v3, create OAuth Web client, add redirect URI http://localhost:5050/oauth/youtube/callback).",
            "facebook": "Set META_APP_ID and META_APP_SECRET in .env (Meta Developer app, add redirect URI http://localhost:5050/oauth/facebook/callback).",
            "instagram": "Set META_APP_ID and META_APP_SECRET in .env (Meta app + Instagram Business/Creator linked to Page, add redirect URI http://localhost:5050/oauth/instagram/callback).",
            "tiktok": "Set TIKTOK_CLIENT_KEY and TIKTOK_CLIENT_SECRET in .env (TikTok Developer app, add redirect URI http://localhost:5050/oauth/tiktok/callback).",
        }
        return jsonify({"error": f"OAuth not configured for {platform}: {e}. {hints.get(platform,'')}"}), 400


if __name__ == "__main__":
    print("Viral Content Studio -- starting on http://localhost:5050")
    app.run(host="0.0.0.0", port=5050, threaded=True, debug=False)
