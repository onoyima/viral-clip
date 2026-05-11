import sqlite3
import time
import json
import threading
from datetime import datetime, timedelta
from pathlib import Path
from typing import List, Dict, Optional
from loguru import logger

from src.utils.config import Config
from src.uploaders.social_media_uploader import SocialMediaUploader

class SocialScheduler:
    """Manages scheduled social media posts using a local SQLite database."""
    
    def __init__(self, config: Config, db_path: str = "logs/scheduler.db"):
        self.config = config
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()
        self.uploader = SocialMediaUploader(config)
        self.stop_event = threading.Event()
        self.worker_thread = None

    def _init_db(self):
        """Initialize the SQLite database."""
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS scheduled_posts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    video_path TEXT NOT NULL,
                    platform TEXT NOT NULL,
                    title TEXT,
                    caption TEXT,
                    hashtags TEXT,
                    scheduled_at DATETIME NOT NULL,
                    status TEXT DEFAULT 'pending',
                    error TEXT,
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
                )
            """)

    def schedule_post(self, video_path: str, platform: str, scheduled_at: datetime, 
                      title: str = "", caption: str = "", hashtags: List[str] = None):
        """Add a new post to the schedule."""
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                INSERT INTO scheduled_posts (video_path, platform, scheduled_at, title, caption, hashtags)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (video_path, platform, scheduled_at.isoformat(), title, caption, json.dumps(hashtags or [])))
        logger.info(f"Scheduled post to {platform} at {scheduled_at}")

    def get_pending_posts(self) -> List[Dict]:
        """Get all pending posts that are due."""
        now = datetime.now().isoformat()
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.execute("""
                SELECT * FROM scheduled_posts 
                WHERE status = 'pending' AND scheduled_at <= ?
            """, (now,))
            return [dict(row) for row in cursor.fetchall()]

    def get_all_scheduled(self) -> List[Dict]:
        """Get all scheduled posts."""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.execute("SELECT * FROM scheduled_posts ORDER BY scheduled_at ASC")
            return [dict(row) for row in cursor.fetchall()]

    def update_status(self, post_id: int, status: str, error: str = None):
        """Update the status of a post."""
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                UPDATE scheduled_posts SET status = ?, error = ? WHERE id = ?
            """, (status, error, post_id))

    def start(self):
        """Start the background worker thread."""
        if self.worker_thread and self.worker_thread.is_alive():
            return
        
        self.stop_event.clear()
        self.worker_thread = threading.Thread(target=self._worker_loop, daemon=True)
        self.worker_thread.start()
        logger.info("Social scheduler worker started")

    def stop(self):
        """Stop the background worker thread."""
        self.stop_event.set()
        if self.worker_thread:
            self.worker_thread.join()

    def _worker_loop(self):
        """Background loop to check and process scheduled posts."""
        while not self.stop_event.is_set():
            try:
                pending = self.get_pending_posts()
                for post in pending:
                    self._process_post(post)
            except Exception as e:
                logger.error(f"Error in scheduler loop: {e}")
            
            # Check every 30 seconds
            time.sleep(30)

    def _process_post(self, post: Dict):
        """Process a single scheduled post."""
        post_id = post['id']
        platform = post['platform']
        video_path = post['video_path']
        title = post['title']
        caption = post['caption']
        hashtags = json.loads(post['hashtags'])

        logger.info(f"Processing scheduled post {post_id} to {platform}")
        self.update_status(post_id, 'processing')

        try:
            result = self.uploader.upload(platform, video_path, title, caption, hashtags)
            if result.get('success'):
                self.update_status(post_id, 'completed')
                logger.info(f"Successfully posted {post_id} to {platform}")
            else:
                error_msg = result.get('error', 'Unknown error')
                self.update_status(post_id, 'failed', error_msg)
                logger.error(f"Failed to post {post_id} to {platform}: {error_msg}")
        except Exception as e:
            self.update_status(post_id, 'failed', str(e))
            logger.error(f"Exception while posting {post_id}: {e}")
