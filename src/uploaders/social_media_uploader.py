"""Social media uploader with OAuth/API-first flow and browser fallback."""

import os
import time
from pathlib import Path
from typing import Dict, List

import requests
from loguru import logger

from src.utils.config import Config
from src.utils.token_store import TokenStore


class SocialMediaUploader:
    UPLOAD_URLS = {
        "tiktok": "https://www.tiktok.com/upload",
        "instagram": "https://www.instagram.com/",
        "facebook": "https://www.facebook.com/reels/create",
        "youtube": "https://studio.youtube.com/",
    }

    def __init__(self, config: Config):
        self.config = config
        self.tokens = TokenStore()

    def upload(self, platform: str, video_path: str, title: str, caption: str, hashtags: List[str]) -> Dict:
        if not Path(video_path).exists():
            return {"platform": platform, "success": False, "error": f"Video file not found: {video_path}"}
        text = self._compose_text(title, caption, hashtags)
        token = self.tokens.get(platform) or {}
        try:
            if platform == "youtube" and token.get("access_token"):
                return self._upload_youtube_api(video_path, title, text, token)
            if platform == "facebook" and (token.get("page_access_token") or token.get("access_token")):
                return self._upload_facebook_api(video_path, text, token)
            if platform == "instagram" and token.get("ig_user_id"):
                return self._upload_instagram_api(video_path, text, token)
            if platform == "tiktok" and token.get("access_token"):
                return self._upload_tiktok_api(video_path, title, token)
        except Exception as e:
            logger.exception(f"API upload failed for {platform}")
            return {"platform": platform, "success": False, "error": f"API upload failed: {e}"}

        if platform in ("tiktok", "instagram", "facebook"):
            return self._legacy_browser_upload(platform, video_path, title, caption, hashtags)
        if platform == "youtube":
            return {"platform": "youtube", "success": False, "error": "YouTube requires OAuth2 connection. Connect account in UI."}
        return {"platform": platform, "success": False, "error": f"Unsupported platform: {platform}"}

    def _compose_text(self, title: str, caption: str, hashtags: List[str]) -> str:
        tags = " ".join(h if str(h).startswith("#") else f"#{h}" for h in (hashtags or []))
        parts = [p for p in [title or "", caption or "", tags] if p]
        return "\n\n".join(parts).strip()

    def _google_access_token(self, token: Dict) -> str:
        access = token.get("access_token")
        rt = token.get("refresh_token")
        if rt and self.config.google_client_id and self.config.google_client_secret:
            r = requests.post("https://oauth2.googleapis.com/token", data={
                "client_id": self.config.google_client_id,
                "client_secret": self.config.google_client_secret,
                "refresh_token": rt,
                "grant_type": "refresh_token",
            }, timeout=30)
            if r.ok:
                data = r.json()
                token.update(data)
                self.tokens.set("youtube", token)
                return token.get("access_token", access)
        return access

    def _upload_youtube_api(self, video_path: str, title: str, description: str, token: Dict) -> Dict:
        access = self._google_access_token(token)
        if not access:
            return {"platform": "youtube", "success": False, "error": "Missing YouTube access token"}
        size = os.path.getsize(video_path)
        headers = {
            "Authorization": f"Bearer {access}",
            "X-Upload-Content-Type": "video/mp4",
            "X-Upload-Content-Length": str(size),
            "Content-Type": "application/json; charset=UTF-8",
        }
        meta = {
            "snippet": {"title": (title or "Viral Clip")[:100], "description": (description or "")[:5000], "categoryId": "22"},
            "status": {"privacyStatus": self.config.youtube_privacy_status or "private"},
        }
        init = requests.post("https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status",
                             headers=headers, json=meta, timeout=30)
        if not init.ok:
            return {"platform": "youtube", "success": False, "error": f"Init failed: {init.text[:300]}"}
        upload_url = init.headers.get("Location")
        if not upload_url:
            return {"platform": "youtube", "success": False, "error": "Missing resumable upload URL"}
        with open(video_path, "rb") as f:
            up = requests.put(upload_url, data=f, headers={"Content-Type": "video/mp4", "Content-Length": str(size)}, timeout=600)
        if not up.ok:
            return {"platform": "youtube", "success": False, "error": f"Upload failed: {up.text[:300]}"}
        data = up.json() if up.content else {}
        vid = data.get("id")
        return {"platform": "youtube", "success": True, "url": f"https://www.youtube.com/watch?v={vid}" if vid else None, "id": vid}

    def _upload_facebook_api(self, video_path: str, description: str, token: Dict) -> Dict:
        page_id = token.get("page_id")
        access = token.get("page_access_token") or token.get("access_token")
        if not page_id or not access:
            return {"platform": "facebook", "success": False, "error": "Missing Facebook Page token/page_id. Reconnect account."}
        with open(video_path, "rb") as f:
            r = requests.post(f"https://graph.facebook.com/v20.0/{page_id}/videos",
                              data={"description": description, "access_token": access}, files={"source": f}, timeout=600)
        if not r.ok:
            return {"platform": "facebook", "success": False, "error": r.text[:300]}
        data = r.json()
        return {"platform": "facebook", "success": True, "id": data.get("id"), "url": f"https://www.facebook.com/{data.get('id')}" if data.get("id") else None}

    def _upload_instagram_api(self, video_path: str, caption: str, token: Dict) -> Dict:
        public_base = os.getenv("PUBLIC_MEDIA_BASE_URL")
        if not public_base:
            return {"platform": "instagram", "success": False, "error": "Instagram Graph API requires PUBLIC_MEDIA_BASE_URL hosting the video file (public HTTPS)."}
        ig_user_id = token.get("ig_user_id")
        access = token.get("page_access_token") or token.get("access_token")
        if not ig_user_id or not access:
            return {"platform": "instagram", "success": False, "error": "Missing Instagram business account token. Reconnect account."}
        video_url = public_base.rstrip("/") + "/" + Path(video_path).name
        create = requests.post(f"https://graph.facebook.com/v20.0/{ig_user_id}/media", data={
            "media_type": "REELS", "video_url": video_url, "caption": caption, "access_token": access
        }, timeout=60)
        if not create.ok:
            return {"platform": "instagram", "success": False, "error": create.text[:300]}
        container_id = create.json().get("id")
        for _ in range(30):
            st = requests.get(f"https://graph.facebook.com/v20.0/{container_id}", params={"fields": "status_code", "access_token": access}, timeout=30)
            if st.ok and st.json().get("status_code") == "FINISHED":
                break
            if st.ok and st.json().get("status_code") == "ERROR":
                return {"platform": "instagram", "success": False, "error": f"Instagram media processing error: {st.text[:300]}"}
            time.sleep(5)
        pub = requests.post(f"https://graph.facebook.com/v20.0/{ig_user_id}/media_publish", data={"creation_id": container_id, "access_token": access}, timeout=60)
        if not pub.ok:
            return {"platform": "instagram", "success": False, "error": pub.text[:300]}
        return {"platform": "instagram", "success": True, "id": pub.json().get("id")}

    def _upload_tiktok_api(self, video_path: str, title: str, token: Dict) -> Dict:
        access = token.get("access_token")
        if not access:
            return {"platform": "tiktok", "success": False, "error": "Missing TikTok access token"}
        size = os.path.getsize(video_path)
        init = requests.post(
            "https://open.tiktokapis.com/v2/post/publish/video/init/",
            headers={"Authorization": f"Bearer {access}", "Content-Type": "application/json; charset=UTF-8"},
            json={
                "post_info": {"title": (title or "Viral clip")[:150], "privacy_level": "SELF_ONLY", "disable_duet": False, "disable_comment": False, "disable_stitch": False},
                "source_info": {"source": "FILE_UPLOAD", "video_size": size, "chunk_size": size, "total_chunk_count": 1},
            },
            timeout=60,
        )
        if not init.ok:
            return {"platform": "tiktok", "success": False, "error": f"TikTok init failed (app may lack approved scopes/audit): {init.text[:300]}"}
        data = init.json().get("data", {})
        upload_url = data.get("upload_url")
        publish_id = data.get("publish_id")
        if not upload_url:
            return {"platform": "tiktok", "success": False, "error": f"No upload_url returned: {init.text[:300]}"}
        with open(video_path, "rb") as f:
            up = requests.put(upload_url, data=f, headers={"Content-Type": "video/mp4", "Content-Length": str(size), "Content-Range": f"bytes 0-{size-1}/{size}"}, timeout=600)
        if not up.ok:
            return {"platform": "tiktok", "success": False, "error": f"TikTok upload failed: {up.text[:300]}"}
        return {"platform": "tiktok", "success": True, "id": publish_id, "message": "Uploaded to TikTok (processing may take time)."}

    def open_login_window(self, platform: str):
        from selenium import webdriver
        from selenium.webdriver.chrome.options import Options
        from selenium.webdriver.chrome.service import Service
        from webdriver_manager.chrome import ChromeDriverManager
        chrome_options = Options()
        chrome_options.add_argument("--no-sandbox")
        chrome_options.add_argument("--disable-dev-shm-usage")
        chrome_options.add_argument("--window-size=1200,800")
        profile_dir = Path(f"temp/chrome_profile_{platform}")
        profile_dir.mkdir(parents=True, exist_ok=True)
        chrome_options.add_argument(f"--user-data-dir={profile_dir.absolute()}")
        driver = webdriver.Chrome(service=Service(ChromeDriverManager().install()), options=chrome_options)
        driver.get(self.UPLOAD_URLS.get(platform, "https://www.google.com"))
        logger.info(f"Opened login window for {platform}. Please log in manually.")
        return driver

    def _legacy_browser_upload(self, platform, video_path, title, caption, hashtags):
        try:
            self.open_login_window(platform)
            return {"platform": platform, "success": False, "error": f"No OAuth token for {platform}. Browser opened for manual login/upload; connect OAuth for API posting."}
        except Exception as e:
            return {"platform": platform, "success": False, "error": f"No OAuth token and browser fallback unavailable: {e}"}
